# Phase 2 — staged official download

Date: **2026-10-22**. Overall workflow verdict: **PASS — VALIDATED_WITH_DIFFERENCES**.
Exact equivalence with the trusted dataset: **FAIL**, with investigated source changes
described below. A valid newer export is not authorization to publish it. Trusted data,
published snapshots, dashboard, assistant, and Phase 1 implementation/tests remain unchanged.

## Implementation and execution

Added `ingestion/staged_download.py` and `tests/test_staged_download.py`; extended
`ingestion/README.md` with usage and failure semantics. No dependency or package-script
change was needed. The installed pandas 3.0.6 and system curl were used.

Executed from the project root:

```sh
python3 -m unittest discover -s tests -p test_staged_download.py -v
python3 -m ingestion.staged_download --staging-dir /tmp/city-signals-phase2-live1
npm test
npm run test:backend
npm run test:integration
npm run typecheck
npm run build -- --outDir /tmp/city-signals-phase2-build
```

The downloader verifies the index link and a bounded prefix before requesting the
full file. It writes only to a new external staging directory, rejects redirects and
schema changes, verifies response sizes/validators, and renames a flushed `.part`
file only after successful transport validation. It then calls the unchanged Phase 1
adapter and read-only comparator. It never calls the publishing function or CLI.
Failures produce sanitized reports; caught interruptions remove partial files.
Hard kills may leave `.part` files, which never count as valid input for a new run.

Connect, total, low-speed, maximum-size and retry limits are documented in
`ingestion/README.md`. A later small hardening change makes long/date-form Retry-After
responses stop for a later manual run rather than retrying too early; that branch was
verified with mocked responses, not by causing a live server error.

## Verified source and HTTP metadata

The [official City download index](https://www.houstontx.gov/311/servicerequestdata.html)
linked the exact [2025 export URL](https://hfdapp.houstontx.gov/311/311-CRIS-Public-Data-Extract-D365-YTD-compressed-2025.txt)
specified in `INGESTION_DESIGN.md`. The workflow itself verified this link. A preliminary
bounded curl request also confirmed the expected preamble/header. No GIS service was accessed.

| Observed metadata | Value |
| --- | --- |
| Run started (UTC) | 2026-10-22T18:07:31.653487+00:00 |
| Download completed (UTC) | 2026-10-22T18:08:19.269285+00:00 |
| Validation/comparison completed (UTC) | 2026-10-22T18:09:05.688041+00:00 |
| Index / preflight / full response | HTTP 200 / 206 / 200 |
| File size | 382,027,670 bytes |
| Content type | text/plain |
| ETag | `"c379c59d1562dd1:0"` |
| Last-Modified | Thu, 22 Oct 2026 11:08:07 GMT |
| Accept-Ranges | bytes |
| Source preamble extract label | 2026-10-22 06:00:01.99; timezone unspecified |
| Raw schema | Exact match: 49 columns, same order and spelling |
| Retries / failed requests | 0 / 0 |

The preflight total, full Content-Length and actual downloaded size matched. ETag and
Last-Modified matched between preflight and download. The full request included
`If-Match` with the observed ETag. There were no credentials or API keys.

Raw SHA-256:

```text
9ccfdd36006dfc1b4fe4328148623db6ce89e9a089d85d76354345bca3416432
```

Staged cleaned CSV SHA-256:

```text
6415cd04b08441de7654f40b504b6dc1a13ded55ef0f581883c1b0c2568a750f
```

## Adapter validation

| Measure | Staged result |
| --- | ---: |
| Source service-record rows before exact deduplication | 445,479 |
| Repeated full headers excluded | 11 |
| Terminal SUB marker excluded | 1 |
| Blank lines skipped | 0 |
| Exact duplicate extras removed | 4 |
| Malformed/rejected service rows | 0 |
| Invalid closures normalized | 0 |
| SLA-start placeholders normalized | 5 |
| Cleaned rows / columns | 445,475 / 54 |
| Schema differences | 0 |

Every record was processed under the existing adapter rules. Repeated case numbers
were retained. The original four duplicate line numbers remained 353799, 391221,
391228 and 433300. There was no permissive malformed-row skipping.

| Date field | Staged minimum | Staged maximum |
| --- | --- | --- |
| Created Date Local | 2025-01-01 00:19:50 | 2025-12-31 23:57:14 |
| Closed Date | 2025-01-01 01:08:06 | 2026-10-21 16:13:34 |
| Extract Date | 2026-10-22 11:00:03 | 2026-10-22 11:05:31 |
| Resolve By Time | 2025-01-02 08:27:36 | 2027-06-22 16:59:53 |
| SLA Start Time | 2025-01-01 06:25:02 | 2026-06-09 18:51:25 |

These are naive source/compatibility strings, not timezone-converted timestamps.
The preamble and row-extract times are recorded separately; no offset was guessed.

## Comparison findings and investigation

The Phase 1 comparator correctly reports **FAIL for exact equivalence**. Source
freshness changed all 445,475 `Extract Date` cells, and some observations changed
status/closure fields. The workflow therefore reports `VALIDATED_WITH_DIFFERENCES`,
not download failure or approval to overwrite trusted data.

| Metric | Trusted | Staged | Difference |
| --- | ---: | ---: | ---: |
| Rows | 445,475 | 445,475 | 0 |
| Unique case numbers | 445,428 | 445,428 | 0 |
| Repeated case groups | 47 | 47 | 0 |
| Missing closure dates | 30,238 | 30,219 | -19 |
| Valid resolution intervals | 415,235 | 415,254 | +19 |
| Negative resolution intervals | 2 | 2 | 0 |
| Service Completed records | 390,698 | 390,715 | +17 |
| Routed records | 9,188 | 9,171 | -17 |
| Exact median resolution hours | 136.91194444444446 | 136.93833333333333 | +0.02638888888887 |

All monthly, incident, department and channel aggregate totals remained equal. The
candidate's historical reconciliation checks for Service Completed and missing
closures are now false, as expected when those values change. Neither the historical
expectations nor current published values were edited to conceal this.

The initial positional comparison includes ordering changes among existing records:
it reports 45 differing closure cells and 41 differing status cells. These positional
counts are **not** the number of updated observations. To investigate, a read-only
multiset comparison canceled identical complete observations while excluding only
`Extract Date`. It retained multiplicities and found:

- 445,456 unchanged observations;
- 19 removed-or-changed observations and 19 added-or-changed observations.

A second diagnostic paired residual observations only where the pair of case-number
fields had exactly one residual row on each side. All 19 residual associations met
that condition; none were ambiguous. This diagnostic did not upsert, deduplicate or
mutate data. It found:

- **19 missing-to-present closure dates**;
- **17 Routed → Service Completed transitions**;
- two other observations gaining closure dates without a status change;
- associated changes to state code/name, case/resolution notes and derived durations.

The diagnostic changed-field counts were: Status 17, Closed Date 19, State Code 17,
State Code Name 17, Latest Case Notes 17, Resolution Notes 19, and both derived
duration columns 19 each. This supports changes in the newer source representation;
it does not establish durable source identity or prove physical work completion.
No case IDs, addresses, note contents or credentials were copied into this report.

## Acceptance verdicts

| Criterion | Verdict | Evidence |
| --- | --- | --- |
| Official URL and expected format verified before full download | PASS | Live index link, range preflight, exact raw header |
| Complete staging-only download and HTTP metadata | PASS | Actual live transfer, byte counts, validators and SHA-256 |
| Existing Phase 1 adapter validates remote file | PASS | Actual run; no adapter changes or rejected rows |
| Counts/schema/date ranges reported | PASS | Adapter and full comparison reports |
| Exact equivalence with trusted data | FAIL | Investigated newer-source changes; not a workflow failure |
| Differences treated as findings without overwriting | PASS | Separate workflow status; read-only investigation |
| HTTP/timeout/interruption/empty/HTML/type/schema/size failures | PASS | Mocked HTTP/transport tests; no live failures induced |
| Preserve observations and avoid case-number upsert | PASS | Existing adapter unchanged; multiset comparison |
| Phase 1 tests and behavior intact | PASS | All 23 Phase 1 tests; protected source/test hashes unchanged |
| Complete frontend/pipeline/ingestion test suite | PASS | 60 Python + 20 Node tests |
| Backend tests | PASS | 16 tests |
| Mock frontend/backend HTTP integration | PASS | 2 tests |
| Typecheck / production build | PASS | Successful; build written to `/tmp` |
| Trusted/application/published files unchanged | PASS | 39 protected before/after hashes; zero changes |
| Long-running source stability / upstream atomic generation | NOT TESTED | One live full export; validators are not a publisher transaction guarantee |
| Real network outage / live throttling / machine crash | NOT TESTED | Failure paths tested with mocks and KeyboardInterrupt, not live disruption or SIGKILL |
| GIS, scheduler, database, publishing | NOT TESTED | Intentionally absent and not accessed |

**98 automated tests passed** (75 prior + 23 Phase 2). A path-guard test initially
needed its temporary fixture root resolved from `/var` to `/private/var` on macOS;
the fixture was corrected, and all tests passed. No expected dataset totals or
existing tests were changed. The production build's notice that an external output
directory would not be emptied was expected; existing `dist` was preserved.

## Artifacts and remaining limitations

Staging root: `/private/tmp/city-signals-phase2-live1` (`/tmp` resolves to
`/private/tmp` on this machine).

- `download-report.json`: source metadata, validation and comparison status.
- `raw/downloaded.txt`: complete official export, staged only.
- `cleaned/candidate.csv`: validated candidate, not the application input.
- `cleaned/adapter-report.json`: cleanup counts and rejection/normalization results.
- `cleaned/comparison.json`: every column's null counts, date ranges, metrics, exact
  comparison checks and positional difference counts.
- `investigation.json`: additional read-only residual multiset investigation counts.
- `protected-files-check.json`: unchanged protected-file evidence.
- `/private/tmp/city-signals-phase2-build`: separate production build.

Temporary artifacts contain private source fields and are not public assets. Use a
new directory for each future manual run; do not overwrite these results. The tool
does not prove source completeness merely from a matching length, nor does it prove
future schema/cadence guarantees. It intentionally stops if the pinned link or format
changes. Runtime needs working system curl/TLS trust and enough memory/disk for the
existing in-memory adapter and comparisons. No production deployment or scheduled
ingestion has been enabled.
