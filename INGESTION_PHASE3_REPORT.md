# Phase 3 — publication blocked by release activation boundary

Date: 2026-10-22. **Overall: FAIL / BLOCKED; Phase 3 is not implemented.**
No trusted CSV, published snapshot, application source, assistant behavior, or
existing build was changed. Only this report is added. No downloads, GIS access,
live model calls, or scheduling occurred.

The requested stop condition applies: the current architecture cannot guarantee
consistent publication and rollback across its data files, compiled frontend and
running backend. This report does not relabel the existing file publisher as an
atomic release mechanism. No production promotion was attempted.

## Inspected architecture and verified limitation

Read `INGESTION_DESIGN.md`, both previous phase reports, `ingestion/README.md`, the
adapter/comparison documentation, and the aggregation and snapshot consumers.

- `scripts/aggregate.py:publish_snapshot` stages and flushes three files, then
  replaces the immutable snapshot, compatibility alias and bundled summary in
  that order. Backups restore prior files on caught exceptions. Separate
  `os.replace` calls are not a transaction. Abrupt process exit bypasses recovery;
  a failure during rollback can also prevent completion of that recovery.
- `src/data/analytics.ts` imports `src/data/summary.json` into the frontend build
  and fetches the matching immutable snapshot. Retaining old snapshots protects
  an existing dashboard build even when the alias differs. This safeguard works
  and must be retained; an alias mismatch alone does not corrupt that dashboard.
- `backend/app/main.py` loads `Analytics` once in its lifespan startup. Updating
  files does not update the running process. Requests with another snapshot ID
  return HTTP 409. `backend/app/analytics.py` checks summary/snapshot equality and
  content identity on load. These checks prevent silent mixed-version answers,
  but cannot coordinate activation or keep the assistant available across a
  frontend/backend version transition.
- The cleaned CSV is outside the application tree. The existing publisher does
  not include it, the raw artifact, a validation manifest, a frontend build, or a
  backend process in its replacement sequence. The aggregation CLI does not
  require a Phase 2 validation receipt.
- `vite.config.ts` proxies local API requests to one backend address. There is no
  implemented complete-release activation/rollback mechanism for these consumers.
  A symlink swap alone would not update an already running backend or old tabs.

### Actual abrupt-exit probe (synthetic data only)

Ran `/tmp/city-signals-phase3-audit/crash_probe.py`. It uses the existing eight-row
fixture to publish an old snapshot into an isolated temporary release directory,
changes one department in a separate candidate, and starts a child publisher.
The child wraps `os.replace` and calls `os._exit(73)` immediately after the alias
replacement. It never calls the publisher with the real project as output root.

Verified assertions, saved in `crash-result.json`:

- Child exited 73 without executing Python exception/finally recovery.
- Bundled summary remained the old version.
- Compatibility alias contained the new version.
- Summary and alias metadata differed.
- Old immutable snapshot remained byte-equivalent as parsed JSON and usable by
  its pinned frontend.

This demonstrates a process-interruption window, not a machine power-loss test.
It does not assert that existing pinned dashboard requests read the alias.
Existing automated tests separately passed caught-error rollback at each of the
three replacement steps. They do not prove crash-safe full-release rollback.

## Candidate comparison; no published before/after change

Reused the existing official Phase 2 artifact; no new download was made:

- Source: `https://hfdapp.houstontx.gov/311/311-CRIS-Public-Data-Extract-D365-YTD-compressed-2025.txt`
- Local raw: `/private/tmp/city-signals-phase2-live1/raw/downloaded.txt`
- Candidate: `/private/tmp/city-signals-phase2-live1/cleaned/candidate.csv`
- Prior validation: `VALIDATED_WITH_DIFFERENCES`, with zero rejected rows, 11
  repeated headers, one terminal marker, and four exact duplicate extras removed.
  This is the Phase 2 validation result, not a new publication approval.
- Raw SHA-256 rechecked:
  `9ccfdd36006dfc1b4fe4328148623db6ce89e9a089d85d76354345bca3416432`.
- Candidate CSV SHA-256 recomputed by aggregation:
  `6415cd04b08441de7654f40b504b6dc1a13ded55ef0f581883c1b0c2568a750f`.

Executed the pure `build_snapshot(candidate)` again, without `publish_snapshot`.
The resulting metrics agree with the Phase 2 findings:

| Metric | Current published | Staged candidate |
| --- | ---: | ---: |
| Records | 445,475 | 445,475 |
| Unique case numbers | 445,428 | 445,428 |
| Repeated case-number groups | 47 | 47 |
| Missing closures | 30,238 | 30,219 |
| Valid resolution intervals | 415,235 | 415,254 |
| Negative intervals | 2 | 2 |
| Service Completed | 390,698 | 390,715 |
| Routed | 9,188 | 9,171 |
| Exact median hours | 136.91194444444446 | 136.93833333333333 |

Monthly, incident, department and channel totals remain equal. Published values
after this task still equal the **current published** column.

Current snapshot ID:
`cfe3e61a19e0df1bb56d186d43a8d6478f6a3d962f484bf4231b9da0c31f698f`.
Recomputed candidate snapshot ID:
`7e22f74345acb603b76ee4b78e48a36e06d9fa68a3f3b6b02067051f893f8ee7`.
The candidate filename is part of provenance and therefore affects identity.

Reviewed the retained Phase 2 `investigation.json`: it canceled identical
observations as multisets excluding only Extract Date, then diagnostically paired
only residual associations with one observation on each side. It found 19 newly
populated closures, including 17 Routed → Service Completed transitions; two
closures appeared without a status change. There were no ambiguous residual
associations in that investigation. The row-level investigation was not rerun in
this phase; aggregate changes were independently recomputed.

A future publisher must activate the entire validated annual cohort, retaining
all legitimate repeated observations within it. It must not append the newer
export to the old one or upsert by either case number. The Phase 2 diagnostic
association is not a durable record identity rule. Historical reconciliation
constants and metric definitions were not changed to hide these updates.

## Commands and verification results

From the project root:

```sh
npm test
npm run test:backend
npm run test:integration
npm run typecheck
npm run build -- --outDir /tmp/city-signals-phase3-build
python3 /tmp/city-signals-phase3-audit/crash_probe.py
python3 /tmp/city-signals-phase3-audit/compare_candidate.py
```

All **98 existing automated tests passed**: 60 Python pipeline/ingestion, 20 Node
frontend, 16 backend, and two real-HTTP mock integration tests. The first HTTP
integration attempt failed because the sandbox prohibited loopback socket binding.
The permitted rerun passed both tests. No application fix was needed. Typecheck
and production build passed; output was redirected to `/tmp`, preserving `dist`.
Vite's external-output-directory notice was expected.

Logs and local diagnostic scripts/results are in
`/private/tmp/city-signals-phase3-audit/`. The build is in
`/private/tmp/city-signals-phase3-build/`. These temporary artifacts are local audit
evidence, not a supported publication command or permanent artifact store.
`protected-check.json` confirms all 47 inventoried files remained unchanged,
including application sources, snapshots, ingestion/aggregation code and tests,
existing dist files and trusted datasets. No browser verification was performed.

## Acceptance verdicts

| Criterion | Verdict | Evidence / limitation |
| --- | --- | --- |
| Inspect design, previous phases and actual publisher | PASS | Code and documents inspected |
| Separate validated ingestion and pure analytics generation | PASS | Existing stages retained; pure candidate aggregation rerun |
| New validation-gated publication workflow | NOT TESTED | Not implemented after architecture blocker |
| Trusted inputs and last good snapshots preserved | PASS | Protected hashes unchanged; no real publication |
| Full-release consistent publication under interruption | FAIL | Existing architecture lacks activation boundary; isolated abrupt exit leaves mixed alias/summary |
| Existing caught-error rollback and version safeguards | PASS | Existing automated tests pass; safeguards unchanged |
| Full-release activation and rollback | NOT TESTED | No coordinated frontend/backend/data release mechanism |
| Account for 19 closures and 17 status transitions | PASS | Recomputed aggregate deltas and reviewed prior row-level evidence |
| Preserve legitimate repeated observations | PASS | Existing duplicate tests pass; candidate retains 47 repeated groups; no upsert added |
| Audit source, validation, counts, metrics, version and result | PASS | This report and candidate-metrics.json; result BLOCKED_NOT_ATTEMPTED |
| Supported Phase 3 dry-run command | NOT TESTED | No new command; isolated read-only candidate calculation only |
| Successful Phase 3 publication / rejected candidate / duplicate and changed-status promotion tests | NOT TESTED | No new publisher exists; prior adapter tests do not establish promotion safety |
| Process interruption diagnostic | PASS | Synthetic child exits between replacements; limitation reproduced |
| Machine crash / power-loss recovery | NOT TESTED | No such experiment or durability guarantee |
| Complete existing tests, typecheck, production build | PASS | 98 tests plus checks above |
| No UI/assistant changes, GIS, scheduling or live calls | PASS | Scope preserved |

## Required next implementation boundary

Recommendation, **not implemented**: establish a local complete-release contract
before enabling promotion. Each immutable private release should bind raw/candidate
hashes, a successful validation receipt, reviewed differences, matching summary and
snapshot, frontend build, and backend configuration to one release ID. Keep raw
and cleaned source fields outside publicly served paths. Recheck hashes and
arithmetic before activation under a single-writer lock.

The deployment mechanism must own frontend serving and backend process routing
together. Start and health-check the candidate backend against its release before
switching traffic, preserve the old release/backend for rollback, and define how
old browser tabs continue to reach their matching version. Retaining the 409 check
is required but is insufficient for uninterrupted assistant service. Activation
must have an explicit durable commit point, startup recovery and tested rollback;
do not replace independent files and call the operation atomic.

Once that boundary exists, test failure before and after every activation step,
hard process exit and restart recovery, validation/hash tampering, duplicate and
changed-status fixtures, concurrent publishers, old tabs and real HTTP version
agreement. Then exercise the official staged candidate in dry-run mode and an
isolated release rehearsal. No publication or scheduler should be enabled on the
strength of the current file-level rollback tests alone.
