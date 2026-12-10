# H311 — Houston

## Why I built this

There's a road near my home that I take to the gym every day. I noticed a water leak there, and it stayed for almost two weeks.

That got me wondering: how many leaks like this are happening, which kinds of work need more attention, and what do people in Houston complain about most across all city services?

That's how I found Houston 311. 311 is the number you call in Houston to report a complaint, and this project looks at those requests to answer my questions.

## About the project

A React, TypeScript, and Vite analytics frontend for Houston service requests across **2021–2025** (year selector). Overview includes an attention ranking (volume × median close time). The dashboard and data-grounded assistant share a restrained visual system. Recharts and Lucide remain the existing visualization dependencies; no UI libraries were added.

Multi-year data is a **manual one-time ingest** (DuckDB silver/gold). There is no automatic City scrape. See [PIPELINE.md](PIPELINE.md) and [DEPLOY.md](DEPLOY.md).

## Run

```sh
npm install
# once, before running tests:
python3 -m venv ingestion/.venv && ingestion/.venv/bin/pip install -r ingestion/requirements.txt
python3 -m venv backend/.venv && backend/.venv/bin/pip install -r backend/requirements.lock
npm run dev
npm test      # Python pipeline + Node/TypeScript aggregation tests
npm run typecheck
npm run build # TypeScript check + production assets
npm run preview
```

## Data provenance

The cleaned CSV **was found** at `../data/houston_311_2025_cleaned.csv`. The dashboard uses a static CSV-derived snapshot, not synthetic fixtures or a live API. All 445,475 records are represented in 8,920 groups by local creation month, department, incident, status, and intake channel. Combined filters operate on those groups and update every dashboard chart and KPI. Chart tables expose exact numbers and full category names.

Regenerate from the project directory:

```sh
python3 scripts/aggregate.py
# Or supply a different source explicitly:
python3 scripts/aggregate.py /path/to/cleaned.csv
```

Outputs: `public/data/snapshots/<snapshotId>.json` (versioned filterable groups), `public/data/analytics.json` (compatibility copy), and `src/data/summary.json` (full-year findings, source SHA-256, reconciliation, and version pointer). There is no `public/data/summary.json`; the summary is bundled from `src/data`. The original CSV is not modified or copied into public assets. Addresses, case IDs, descriptions, and case notes are not published.

All supplied counts reconcile exactly: 445,475 rows, 54 columns, 445,428 unique nonmissing case numbers, 47 repeated IDs, June 45,538, November 28,623, Missed Garbage Pickup 39,289, Public Works 204,586, Solid Waste Management 192,311, Phone 315,793, Service Completed 390,698, and missing closures 30,238.

Resolution is recalculated from `Closed Date - Created Date Local` in elapsed hours. 415,235 nonnegative valid pairs yield a median of 136.911944 hours, consistent with the supplied approximately 136.9 hours. Two negative intervals are excluded. No business-hour or timezone/DST correction is inferred. Distribution intervals are [0,24), [24,72), [72,168), [168,720), and [720,infinity) hours. The overview retains the full-year median; the assistant calculates it from the same intervals. The dashboard also calculates the exact median of individual valid intervals matching all active filters, with its selected sample count; it never averages group medians or estimates from histogram bins.

Repeated IDs are retained. Missing closure dates are not equivalent to open cases. The routed review cohort requires status `Routed`, a missing closure date, and `Resolve By Time < Extract Date` for that row. This is **not an SLA violation count**; validate workflow semantics and timestamp timezones first. Requests were created in 2025 but closures can extend into 2026.

## Architecture

- `src/pages/`: overview, dashboard, assistant
- `src/components/Analytics.tsx`: KPI, panel, chart/table, methodology components
- `src/data/analytics.ts`: filtering, aggregation, source notes, formatting
- `src/data/summary.json`: reproducible source-derived findings
- `src/services/assistant.ts`: typed HTTP client with evidence and version validation
- `src/types/`: shared contracts
- `scripts/aggregate.py`: standard-library CSV pipeline

Hash navigation supports deep links and browser back/forward. Assistant history stays in React memory during page navigation and clears on refresh or explicit clear. It is never persisted to disk. Dashboard summaries load on entry with loading/error/retry states.

## Assistant backend

The assistant now calls a separate FastAPI service. **Mock provider mode is the default and is clearly labeled; it does not make live AI calls.** Supported numerical questions execute controlled read-only analytical functions over the same versioned snapshot. Methodology questions retrieve local project documentation. Answers include calculation/document evidence, sample counts, explicit filters, and caveats. There is no unrestricted SQL, exact-question answer lookup, or silent offline demo fallback.

See [backend/README.md](backend/README.md) for setup, the contract, supported questions, limits, and server-side OpenAI configuration. Quick local start, from this directory:

```sh
python3 -m venv backend/.venv
backend/.venv/bin/python -m pip install -r backend/requirements.lock
cp backend/.env.example backend/.env
backend/.venv/bin/python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
# In another terminal:
npm run dev
```

Vite proxies `/api` to port 8000 during development. Production hosting needs a reverse proxy or public `VITE_API_BASE_URL`. API keys belong only in ignored backend environment configuration. Never put them in frontend variables.

Additional checks: `npm run test:backend` and `npm run test:integration`. The latter exercises the actual TypeScript client against a temporary mock-mode HTTP server. Live OpenAI behavior has not been tested; the provider's API contract and error handling are tested with a fake transport.

## Design and accessibility

Neutral light surfaces, readable text, a muted green accent, compact metrics, and familiar native filters prioritize the data. Charts include tooltips, accessible data tables, and reduced-motion-friendly static rendering. Keyboard focus is visible; forms have labels and error/loading states. Layouts adapt to desktop, tablet, and mobile. Original branding and reference-site assets were not copied.

## Verification performed

- TypeScript and production build.
- Source reconciliation and aggregate count / duration-bin integrity checks.
- Browser navigation, a four-filter intersection (June / Public Works / Water Leak / Service Completed = 2,141), and reset to 445,475.
- Earlier frontend milestone: prepared median answer and session history. The new backend replaces the prepared-answer mechanism with calculated results and retrieved evidence.
- All three pages checked for horizontal overflow at 375, 768, and 1440 CSS pixels; desktop and mobile overview screenshots visually reviewed.

The FastAPI backend is implemented and tested in mock mode. Live OpenAI model calls remain unverified.

## Reliability policy

### Expected period and timestamps

Aggregation is all-or-nothing for local creation dates in `[2025-01-01 00:00:00, 2026-01-01 00:00:00)`. Out-of-period, missing, or invalid creation timestamps cause a nonzero exit with a CSV row number before publishing anything. English month labels are fixed, independent of machine locale. Closure dates in 2026 remain allowed. Required-column and incomplete-record checks run before aggregation.

Resolution remains naive local `Closed Date - Created Date Local`, divided by 3,600 seconds. Zero durations are valid; negative durations are counted separately and excluded. Missing or unparseable closure timestamps are excluded from valid durations. Only empty closure fields count as missing closures; an invalid nonempty timestamp is not silently reclassified as missing. If no valid intervals remain (including an empty file), publication fails rather than inventing a median.

Timezone-aware input is rejected explicitly; no timezone conversion, DST normalization, or business-hour adjustment occurs. Thus intervals crossing DST changes describe local clock differences, not necessarily exact real elapsed time. Deadline comparisons retain the same naive convention and remain review candidates, not confirmed SLA violations. Duplicate nonempty case IDs remain separate records; unique and repeated-ID counts are summary-only measures.

### Publishing and loading snapshots

The generator hashes the exact CSV byte stream it parses. It also assigns a deterministic `snapshotId` from the generated metadata and rows. The `{meta, rows}` envelope and original positional group fields are retained. Each row now appends its unrounded record-level duration array at index 15; the snapshot ID covers this data too.

All output bytes are serialized and staged in sibling temporary files, flushed and fsynced before replacement. The immutable version is installed first, the compatibility alias next, and the bundled summary/version pointer last, using atomic file replacements. Catchable staging/replacement failures roll back prior outputs; tests inject failures at each replacement. All input validation occurs before publication.

A frontend build requests the version named by its bundled summary, checks the response ID and row schema, and shows the existing error/retry state on missing or mismatched data. Old version files are retained for older builds. A hard interruption between replacements may leave the compatibility alias newer than the summary, but the current frontend never reads that alias: both old and new builds request their own matching immutable version. This is version consistency, not a claim of a filesystem-wide transaction or power-loss durability.

Rebuild and deploy after regeneration. Include the complete `public/data/snapshots/` directory in deployments; do not prune versions still referenced by deployed clients. Run one publisher at a time. There is no automatic ingestion, snapshot cleanup, or deployment coordination. Supplied finding comparisons remain recorded as reconciliation flags; legitimate changed data is not forced to match historical totals. `npm test` checks the shipped summary, alias, and version for agreement.

### Automated tests

`npm test` uses Python's standard-library `unittest`, Node's built-in test runner, and the already-installed TypeScript compiler; no test dependencies were added. Use Node 20+ and Python 3.10+ with `python3` on PATH.

`tests/fixtures/requests.csv` is a small, explicitly synthetic fixture used only by tests, never by the app. It includes duplicate IDs, multiple months/departments/incidents/statuses/channels, zero and boundary durations, a negative interval, a missing closure, and a 2026 closure. Python tests cover generation, input policy, reconciliation, version retention, and failed publication. Node tests execute the actual TypeScript aggregation/loader through in-memory transpilation and cover individual/combined filters, empty results, reset, filtered missing closures, duration bins, version mismatch, malformed rows, and loader failures. One additional test reconciles the shipped JSON artifacts without requiring the production CSV.

Reliability milestone verification: the full production CSV was regenerated once and compared with the prior artifacts. All prior summary fields and all 8,920 groups were identical; only snapshot version metadata and the versioned file were added. Browser interaction checks listed above belong to the earlier frontend milestone; this milestone's new checks are automated pipeline/aggregation/loader tests, TypeScript, and production build.

## Exact selected-scope resolution median

The CSV pipeline retains each valid record's naive local creation-to-closure interval (hours, without rounding) in its existing month/department/incident/status/channel group. Each `CubeRow` has its original 15 fields followed by an array of valid duration hours. Missing/unparseable closures and negative intervals contribute no duration; zero-duration records are retained. Duplicate case IDs remain separate observations. No case IDs, addresses, or source timestamps are added to public snapshots.

After applying all dashboard filters, `aggregate()` pools the selected duration values, sorts a copy numerically, and returns `medianResolution: { medianHours, sampleCount }`. Odd sample sizes select the middle record; even sizes average the two middle records. Empty valid samples return `null`, never zero. The metric displays hours rounded to one decimal for readability, while calculation and returned values remain unrounded. The selected valid count remains visible in the KPI note and resolution distribution. The interface shows “No valid resolution data” when no valid intervals remain, including selections with records but only missing/negative intervals.

This keeps exact selection medians entirely in the existing static frontend architecture. The tradeoff is a larger dashboard snapshot containing all 415,235 valid interval values and a client-side numeric sort on filter changes (O(n log n), O(n) temporary memory). Nothing is inferred from histogram bins. Version validation also checks that every duration is finite and nonnegative and each group's sample length matches its valid count. Prior version files remain available for older builds.

Tests cover odd/even and uneven group sizes, all filter dimensions and intersections, zero/fractional durations, missing/invalid dates, negative intervals, empty selections, nonmutation of input arrays, sample-count validation, and equality between the unfiltered exact median and the preserved full-year summary. Timestamp/DST and single-publisher limitations above remain unchanged.
