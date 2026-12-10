"""Local assistant API. Start with uvicorn backend.app.main:app on loopback."""
import asyncio
import os
import time
from collections import deque
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from starlette.responses import JSONResponse
from .analytics import Analytics, ROOT
from .models import AssistantRequest, AssistantResponse, Evidence, empty_filters
from .providers import MockProvider, OpenAIProvider, ProviderError
from .retrieval import DocumentIndex


@dataclass
class Settings:
    provider: str = 'mock'
    api_key: str = ''
    model: str = ''
    origins: tuple[str, ...] = ('http://localhost:5173', 'http://127.0.0.1:5173', 'http://localhost:5174', 'http://127.0.0.1:5174')
    requests_per_minute: int = 60
    timeout: float = 22

    @classmethod
    def from_env(cls):
        load_dotenv(ROOT / 'backend/.env', override=False)
        return cls(provider=os.getenv('ASSISTANT_PROVIDER','mock'),
                   api_key=os.getenv('OPENAI_API_KEY',''), model=os.getenv('OPENAI_MODEL',''),
                   origins=tuple(v.strip() for v in os.getenv('ALLOWED_ORIGINS',','.join(cls.origins)).split(',') if v.strip()))


class BodyLimit:
    """Bound actual streamed bytes, not just the optional Content-Length header."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http' or scope['method'] != 'POST':
            return await self.app(scope, receive, send)
        chunks, size = [], 0
        while True:
            event = await receive()
            if event['type'] == 'http.disconnect':
                return
            chunk = event.get('body',b'')
            size += len(chunk)
            if size > 32768:
                return await JSONResponse({'detail':'Request body exceeds 32 KiB'},status_code=413)(scope,receive,send)
            chunks.append(chunk)
            if not event.get('more_body',False):
                break
        sent = False
        async def replay():
            nonlocal sent
            if not sent:
                sent = True
                return {'type':'http.request','body':b''.join(chunks),'more_body':False}
            return await receive()
        await self.app(scope,replay,send)


BASE_CAVEATS = ['Counts describe records; repeated case IDs are retained.',
                'Static snapshot of requests created in 2025; some closures extend into 2026.']


def meta_source(data):
    # Multi-year gold summaries publish sourceSha256, not a path `source`.
    return data.meta.get('source') or f"Houston 311 {data.meta.get('year', 'snapshot')}"


def unsupported(data, mode, filters=None):
    return AssistantResponse(answer='I cannot answer that reliably from the available data or supported query operations. Restate one question about record counts, a single-dimension ranking, missing closure dates, median resolution, or methodology. Include the full scope in the question.',
        source=meta_source(data), mode=mode, supported=False, sampleCount=None, evidence=[],
        caveats=['No calculation was executed. Dashboard selections and conversation history are not implicitly applied.'],
        filters=filters or empty_filters(), results=[], snapshotId=data.meta['snapshotId'])


def answer_plan(data, documents, plan, question, mode):
    if plan.operation == 'unsupported':
        return unsupported(data,mode)
    if plan.operation == 'methodology':
        evidence = documents.search(question)
        if not evidence:
            return unsupported(data,mode)
        # Extractive response: no invented text, documents actually retrieved per question.
        answer = '\n\n'.join(e.detail.split('\n[excerpt sha256:')[0] for e in evidence)
        return AssistantResponse(answer=answer, source='Local project documentation',mode=mode,
            supported=True,sampleCount=None,evidence=evidence,caveats=['Documentation explains definitions; it is not a new numerical calculation.'],
            filters=empty_filters(),results=[],snapshotId=data.meta['snapshotId'])
    try:
        results, sample_count, calculation = data.calculate(plan)
    except ValueError:
        return unsupported(data,mode,plan.filters)
    if plan.operation == 'median_resolution' and not results:
        answer = 'No valid resolution data matches the requested filters.'
    elif not results:
        answer = 'No records match the requested filters.'
    else:
        answer = '\n'.join(f'{item.label}: {item.value:,.6f}'.rstrip('0').rstrip('.') if isinstance(item.value,float)
                           else f'{item.label}: {item.value:,}' for item in results)
    caveats = list(BASE_CAVEATS)
    if plan.operation == 'median_resolution':
        caveats.append('Sample count includes only valid nonnegative intervals, including zero. Naive local clock subtraction; no DST, timezone, or business-hour adjustment.')
    if plan.operation == 'missing_closure':
        caveats.append('A missing closure date does not establish that a request is open or overdue.')
    return AssistantResponse(answer=answer,source=meta_source(data),mode=mode,supported=True,
        sampleCount=sample_count, evidence=[Evidence(kind='calculation',source=f"snapshot:{data.meta['snapshotId']}",detail=calculation)],
        caveats=caveats,filters=plan.filters,results=results,snapshotId=data.meta['snapshotId'])


def create_app(settings=None, data=None, provider=None, documents=None):
    settings = settings or Settings.from_env()
    if settings.provider not in ('mock','openai'):
        raise ValueError('ASSISTANT_PROVIDER must be mock or openai')
    provider = provider or (MockProvider() if settings.provider=='mock' else OpenAIProvider(settings.api_key,settings.model))

    @asynccontextmanager
    async def lifespan(app):
        app.state.data = data or Analytics.load()
        app.state.documents = documents or DocumentIndex()
        app.state.limiter = deque()
        app.state.slots = asyncio.Semaphore(4)
        yield

    app = FastAPI(title='H311 assistant',version='1.0.0',lifespan=lifespan)
    app.add_middleware(BodyLimit)
    app.add_middleware(CORSMiddleware,allow_origins=list(settings.origins),allow_methods=['GET','POST'],allow_headers=['Content-Type'])

    @app.get('/health')
    async def health():
        return {'status':'ok','mode':provider.mode,'snapshotId':app.state.data.meta['snapshotId']}

    @app.post('/assistant',response_model=AssistantResponse)
    async def assistant(request: AssistantRequest):
        now = time.monotonic()
        recent = app.state.limiter
        while recent and now-recent[0] >= 60:
            recent.popleft()
        if len(recent) >= settings.requests_per_minute:
            raise HTTPException(429,'Request limit reached. Try again later.',headers={'Retry-After':'60'})
        recent.append(now)
        data = app.state.data
        if request.snapshotId is not None and request.snapshotId != data.meta['snapshotId']:
            raise HTTPException(409,'Frontend and backend snapshots differ. Rebuild the frontend or restart the backend with matching data.')
        try:
            await asyncio.wait_for(app.state.slots.acquire(),timeout=.1)
        except asyncio.TimeoutError:
            raise HTTPException(429,'Assistant is busy. Try again shortly.') from None
        try:
            plan = await asyncio.wait_for(provider.plan(request,data.catalog),timeout=settings.timeout)
            return await asyncio.to_thread(answer_plan,data,app.state.documents,plan,request.question,provider.mode)
        except asyncio.TimeoutError:
            raise HTTPException(504,'Assistant provider timed out. Please retry.') from None
        except ProviderError:
            raise HTTPException(502,'Assistant provider failed. Please retry or check server configuration.') from None
        except Exception:
            # No raw upstream response, exception strings, credentials, or tracebacks reach clients.
            raise HTTPException(500,'Assistant could not complete the request.') from None
        finally:
            app.state.slots.release()
    return app


app = create_app()
