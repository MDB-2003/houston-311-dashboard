"""Providers plan queries only. They never execute SQL or author numerical results."""
import json
import re
from typing import Protocol
import httpx
from .models import AssistantRequest, QueryPlan, empty_filters, unsupported_plan


class ProviderError(Exception):
    pass


class Provider(Protocol):
    mode: str
    async def plan(self, request: AssistantRequest, catalog: dict[str, list[str]]) -> QueryPlan: ...


class MockProvider:
    """Conservative token/rule parser for repeatable, unpaid integration tests."""
    mode = 'mock'

    async def plan(self, request, catalog):
        q = request.question.lower()
        # Never silently reinterpret unsupported analyses as global record counts.
        if re.search(r'\b(predict|forecast|next|average|mean|percent|percentage|rate|unique|resident|neighborhood|address|cost|why|compare|versus|vs|between|before|after|except|not|excluding|overdue|violation|violations|sql|delete|drop)\b', q):
            if re.search(r'\b(meaning|methodology|limitations|caveats|definition|explain)\b', q):
                return QueryPlan(operation='methodology', filters=empty_filters(), dimension=None, limit=3, order='desc')
            return unsupported_plan()
        if any(year != '2025' for year in re.findall(r'\b20\d\d\b', q)) and not re.search(r'methodology|limitations|caveats|window',q):
            return unsupported_plan()
        filters = empty_filters()
        residue = q
        month_aliases = dict(zip(['january','february','march','april','may','june','july','august','september','october','november','december'],
                                ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec']))
        for key, values in catalog.items():
            found = []
            candidates = [(v.lower(),v) for v in values]
            if key == 'month':
                candidates += list(month_aliases.items())
            for phrase, value in sorted(candidates, key=lambda item: -len(item[0])):
                pattern = r'\b'+re.escape(phrase)+r'\b'
                if re.search(pattern, residue):
                    found.append(value)
                    residue = re.sub(pattern, ' ', residue)
            if len(set(found)) > 1:
                return unsupported_plan()
            if found:
                setattr(filters,key,found[0])
        if re.search(r'\b(methodology|limitations|caveats|definition|definitions|explain|calculated|interpret|interpreting|careful)\b', q):
            return QueryPlan(operation='methodology', filters=empty_filters(), dimension=None, limit=3, order='desc')
        requested_limit = re.search(r'\b(?:top|bottom)\s+(\d+)\b', residue)
        if requested_limit and not 1 <= int(requested_limit[1]) <= 10:
            return unsupported_plan()
        if requested_limit:
            residue = residue.replace(requested_limit[0], 'top')
        allowed = set('which month months had has have the most least fewest highest lowest busiest common service requests request records record incidents incident types type issues reported often departments department handle handles workload channels channel intake status statuses distribution breakdown by what is are was were how many total count number of median resolution time hours long did take typically close closed closure missing no date dates for in during from all show give tell me please could you houston 311 2025 and with top bottom volume'.split())
        remaining = set(re.findall(r'[a-z0-9]+',residue)) - allowed
        if remaining:
            return unsupported_plan()
        operation = None
        dimension = None
        if 'median' in q and re.search(r'resolution|close|hours',q):
            operation = 'median_resolution'
        elif re.search(r'(missing|no) (closure|closed|date)',q):
            operation = 'missing_closure'
        elif 'missing' in residue or 'no' in residue:
            return unsupported_plan()
        else:
            for word, key in [('month','month'),('department','department'),('incident','incident'),('issue','incident'),('channel','channel'),('status','status')]:
                if word in residue and re.search(r'most|least|fewest|highest|lowest|busiest|common|top|bottom|by |distribution|breakdown',residue):
                    operation, dimension = 'breakdown',key
                    break
            if operation is None and re.search(r'how many|total|count|number of',residue):
                operation = 'count'
        if operation is None:
            return unsupported_plan()
        return QueryPlan(operation=operation, filters=filters, dimension=dimension,
                         limit=int(requested_limit[1]) if requested_limit else 1 if dimension=='month' and re.search(r'most|least|fewest|highest|lowest|busiest',q) else 5,
                         order='asc' if re.search(r'least|fewest|lowest|bottom',q) else 'desc')


class OpenAIProvider:
    mode = 'openai'

    def __init__(self, api_key, model, transport=None):
        if not api_key or not model:
            raise ValueError('OpenAI mode requires OPENAI_API_KEY and OPENAI_MODEL')
        self.api_key, self.model, self.transport = api_key, model, transport

    async def plan(self, request, catalog):
        try:
            async with httpx.AsyncClient(timeout=20, transport=self.transport) as client:
                response = await client.post('https://api.openai.com/v1/responses',
                    headers={'Authorization':f'Bearer {self.api_key}'},
                    json={'model':self.model,'store':False,
                          'input':json.dumps({'question':request.question,'catalog':catalog}),
                          'max_output_tokens':1200,
                          'text':{'format':{'type':'json_schema','name':'analytics_query','strict':True,
                                            'schema':QueryPlan.model_json_schema()}}})
                response.raise_for_status()
                data = response.json()
            if data.get('status') != 'completed':
                raise ProviderError('Incomplete provider response')
            texts = [part['text'] for output in data.get('output',[]) if output.get('type')=='message'
                     for part in output.get('content',[]) if part.get('type')=='output_text']
            if len(texts) != 1:
                raise ProviderError('Provider did not return one query plan')
            return QueryPlan.model_validate_json(texts[0])
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as error:
            raise ProviderError('Provider request failed') from error
