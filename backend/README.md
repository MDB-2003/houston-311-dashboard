# H311 assistant backend

A local FastAPI service over the existing versioned Houston 311 snapshot. **Default mode is `mock`: no live AI, API key, or paid calls.** Mock mode translates supported wording into analytical queries and actually calculates the answers; it is not an exact-question answer dictionary.

## Setup and run

Run these commands from `city-signals-houston-311-template` (Python 3.11+ recommended):

```sh
python3 -m venv backend/.venv
backend/.venv/bin/python -m pip install -r backend/requirements.lock
cp backend/.env.example backend/.env
backend/.venv/bin/python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

In another terminal:

```sh
npm run dev
```

Vite proxies `/api/*` to `http://127.0.0.1:8000/*`. No frontend environment file is needed for local development. `/health` reports the actual provider mode and loaded snapshot ID; the UI displays this state and also labels each answer. A stopped backend produces an explicit error, never a fallback to fabricated or prepared answers. Open `http://127.0.0.1:8000/docs` for the generated OpenAPI contract.

For a production frontend build, configure a same-origin `/api` reverse proxy or set public `VITE_API_BASE_URL` to your backend origin before building. Vite's development proxy is not part of production hosting or `vite preview`. `ALLOWED_ORIGINS` is an explicit comma-separated CORS allowlist. It is not authentication.

## Request and response

`POST /assistant` accepts:

```json
{
  "question": "Count Water Leak records for Public Works in June with status Service Completed",
  "history": [],
  "snapshotId": "<the 64-character snapshot ID bundled in the frontend>"
}
```

History entries contain only `role` (`user` or `assistant`) and `text`. History is accepted for contract compatibility but **neither provider infers filters from earlier messages** in this milestone. Ask complete questions; dashboard selections are not implicitly applied. `snapshotId` is optional for non-browser clients, and is always sent by the frontend; mismatches return HTTP 409.

The response includes `answer`, `source`, `mode` (`mock` or `openai`), `supported`, `sampleCount` (nullable), `evidence`, `caveats`, explicit `filters`, numerical `results`, and `snapshotId`. Exact numbers are retained in `results`; answer text formats median hours to six decimal places. Ranking sample counts describe all selected records, not just displayed top categories. Median sample counts describe only usable nonnegative intervals. Unsupported queries have no result or sample count and explicitly say no calculation was executed.

The Pydantic models in `app/models.py` generate the API schema. Matching TypeScript interfaces and runtime response validation live in `src/types/index.ts` and `src/services/assistant.ts`.

## Grounding and supported questions

The backend loads `src/data/summary.json` and its referenced `public/data/snapshots/<snapshotId>.json` once at startup, checks their equality and the content checksum, validates row structure and resolution samples, and reconciles counts. It never modifies the snapshots or reads individual case identities. Restart after regeneration; rebuild the frontend to use the same version.

`app/analytics.py` is the read-only execution layer. Providers can request only:

- Record counts, including combined month/department/incident/status/channel filters.
- Counts of empty closure dates, with selected-record denominator.
- Exact medians of the existing individual valid intervals, with valid-sample denominator.
- Top/bottom counts grouped by a single supported dimension, with a limit of 1–10.
- Methodology/document retrieval, or an explicit unsupported result.

Filter values must exactly match the snapshot catalog, and all filters are AND. There is no SQL executor, generated code, shell tool, database, or write capability exposed to providers. Missing/negative resolution intervals are excluded, zero intervals retained, and timezone/business-hour definitions are unchanged.

Example questions in mock mode:

- “Count all records”
- “How many records in June for Public Works?”
- “Count Water Leak records for Public Works in June with status Service Completed”
- “What is the median resolution time for Public Works?”
- “Show top 3 departments by count”
- “How many records have no closure date?”
- “Explain missing closure dates and SLA limitations”

Mock mode uses conservative token parsing, not a general language model. It rejects unknown scope terms, multiple values for one filter, other creation years, prediction/causality, averages, percentages, comparisons, unique cases, and unvalidated SLA claims. Use full catalog category names. Some valid paraphrases may be rejected rather than silently widened to full-year data. The OpenAI provider can interpret more wording but is subject to the same query operations and catalog validation; users should still review the returned scope because language interpretation can be wrong.

## Actual document retrieval

`app/retrieval.py` indexes paragraph-level passages from `backend/docs/data-definitions.md` and selected analytical sections of the project README. It scores query-word overlap with inverse document frequency and title weighting, then returns up to three matching passages with file/section references and excerpt SHA-256 hashes. No match produces an unsupported result. Methodology answers are **extractive retrieved text**, not an invented explanation or an LLM-generated synthesis. This is tested local lexical retrieval; no vector database or embeddings are used.

## Enable OpenAI later

Edit only the ignored `backend/.env`:

```dotenv
ASSISTANT_PROVIDER=openai
OPENAI_API_KEY=your-real-key-kept-only-on-the-server
OPENAI_MODEL=your-supported-model-id
```

Choose a model available to your account that supports strict structured outputs in the Responses API. Restart FastAPI. Do not put these values in `VITE_` variables, frontend code, Git, or screenshots.

`Provider` in `app/providers.py` is the replaceable asynchronous interface. The OpenAI implementation sends the question and public dimension catalog to `https://api.openai.com/v1/responses`, asks for a strict `QueryPlan` JSON schema, disables response storage, and caps output tokens. It does **not** send raw records, interval arrays, case notes, the API key in the body, or conversation history. A model plans the query; trusted functions produce the answer and evidence. No second freeform model answer is used.

Implementation reference: [OpenAI structured outputs documentation](https://developers.openai.com/api/docs/guides/structured-outputs). The API request, parsing, refusals/incomplete responses, and failures are tested with a fake HTTP transport. **No live OpenAI request has been verified in this milestone.** Enabling it may incur API charges.

## Limits and failures

- Maximum 2,000 characters per question and per history message; 12 history entries; actual streamed body limited to 32 KiB.
- Four concurrent requests and 60 requests/minute **globally per process**, not a distributed rate limiter.
- Provider HTTP timeout 20 seconds; planning deadline 22 seconds; browser deadline 25 seconds; no automatic paid-call retries.
- Typed validation errors: 422; oversized body: 413; mismatched snapshots: 409; rate/concurrency limits: 429; provider failure: 502; timeout: 504.
- Upstream errors and credentials are never echoed in API responses. Failed requests do not become successful-looking demo responses.
- Intended for loopback/local development. No authentication or multi-user production deployment is implemented; add authenticated access and shared rate limiting before exposing a paid provider publicly.
- No ingestion, snapshot refresh, automatic document updates, database, LLM SQL execution, embeddings, or vector store is added.

## Tests

From the project root:

```sh
npm test                 # Existing pipeline/analytics + frontend assistant service tests
npm run test:backend     # Backend HTTP/analytics/retrieval/provider tests
npm run test:integration # Actual TypeScript service -> temporary loopback FastAPI, mock only
npm run typecheck
npm run build
```

The integration test starts and stops its own backend on an ephemeral loopback port, explicitly forces mock mode, and makes no paid calls. Backend tests use HTTPX's in-process ASGI transport, synthetic CSV fixtures, and checked-in snapshot known totals. OpenAI tests use fake credentials and `httpx.MockTransport`, never the network. Requirements are bounded in `requirements.txt`; the tested exact dependency set is in `requirements.lock`.
