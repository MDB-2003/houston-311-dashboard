"""Public API and the only query language providers may produce."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class HistoryMessage(StrictModel):
    role: Literal['user', 'assistant']
    text: str = Field(max_length=2000)


class AssistantRequest(StrictModel):
    question: str = Field(min_length=1, max_length=2000)
    history: list[HistoryMessage] = Field(default_factory=list, max_length=12)
    snapshotId: str | None = Field(default=None, pattern=r'^[a-f0-9]{64}$')

    @field_validator('question')
    @classmethod
    def nonblank(cls, value):
        value = value.strip()
        if not value:
            raise ValueError('Question must not be blank')
        return value


class QueryFilters(StrictModel):
    # Required nullable fields also satisfy OpenAI strict JSON Schema.
    month: str | None
    department: str | None
    incident: str | None
    status: str | None
    channel: str | None


class QueryPlan(StrictModel):
    operation: Literal['count', 'missing_closure', 'median_resolution', 'breakdown', 'methodology', 'unsupported']
    filters: QueryFilters
    dimension: Literal['month', 'department', 'incident', 'status', 'channel'] | None
    limit: int = Field(ge=1, le=10)
    order: Literal['asc', 'desc']


class Evidence(StrictModel):
    kind: Literal['calculation', 'document']
    source: str
    detail: str


class ResultItem(StrictModel):
    label: str
    value: int | float


class AssistantResponse(StrictModel):
    answer: str
    source: str
    mode: Literal['mock', 'openai']
    supported: bool
    sampleCount: int | None
    evidence: list[Evidence]
    caveats: list[str]
    filters: QueryFilters
    results: list[ResultItem]
    snapshotId: str


def empty_filters():
    return QueryFilters(month=None, department=None, incident=None, status=None, channel=None)


def unsupported_plan():
    return QueryPlan(operation='unsupported', filters=empty_filters(), dimension=None, limit=5, order='desc')
