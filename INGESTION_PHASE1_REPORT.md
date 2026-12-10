# Phase 1 local ingestion report

Date: 2026-10-22. **Overall verdict: PASS.** The adapter reproduced the trusted cleaned
CSV byte-for-byte, and derived analytics matched the published data. No live download,
GIS access, ingestion schedule, publication, or application change was performed.

## Implementation and commands

Added `ingestion/local_adapter.py`, `ingestion/compare.py`, the separate pinned
`ingestion/requirements.txt`, `ingestion/README.md`, and
`tests/test_local_adapter.py`. The existing `npm test` command automatically discovers
the new tests; no package configuration or backend dependency change was needed.
The installed pandas 3.0.6 was used without downloading packages.

Executed from `city-signals-houston-311-template`:

```sh
python3 -m ingestion.local_adapter '../data/2025YTD(piped).txt' --staging-dir /tmp/city-signals-phase1-run1
python3 -m ingestion.local_adapter '../data/2025YTD(piped).txt' --staging-dir /tmp/city-signals-phase1-run2
python3 -m ingestion.compare /tmp/city-signals-phase1-run1/candidate.csv
npm test
npm run test:backend
npm run test:integration
npm run typecheck
npm run build -- --outDir /tmp/city-signals-phase1-build
```

The production build passed with its output redirected to staging. Vite noted that
an external output directory would not be automatically emptied; that was expected.
The existing `dist` directory was not overwritten. The integration suite uses a
temporary local mock backend; it makes no model calls or external data requests.

## Actual cleanup results

| Measure | Observed result |
| --- | ---: |
| Raw service-record rows before exact deduplication | 445,479 |
| Repeated full header rows excluded | 11 |
| Terminal SUB control marker excluded | 1 |
| Whitespace-only lines skipped | 0 |
| Exact normalized duplicate extras removed | 4 |
| SLA-start placeholders normalized to null | 5 |
| Invalid closures normalized to null | 0 |
| Rejected data records | 0 |
| Candidate rows / columns | 445,475 / 54 |
| Distinct case numbers / repeated case groups | 445,428 / 47 |
| Distinct D365 numbers / repeated D365 groups | 445,422 / 53 |

Duplicate source lines were 353799, 391221, 391228 and 433300. Legitimate repeated
case observations remain. Structural or semantic rejection aborts the entire run,
records the first offending line/reason in `adapter-report.json`, and removes the
candidate/partial output. No malformed rows were silently skipped in this run.

## Equivalence evidence and discrepancies

Both candidates and the trusted cleaned CSV have SHA-256:

```text
ee980cf8c1e4025a8d7ea0176250a169f4115eb5b7eebd05acaf2a019220e186
```

The input raw SHA-256 is:

```text
b630a7843d3be47ffbdb7e9af385eca73ab11bbc36e2e3c8df7b4741b4ceb2d8
```

**No data-cell discrepancies:** schema/order, every cell, null counts for all 54
columns, five date ranges, identifier profiles, duplicate counts, all analytical
metadata, and every cube row/duration sample matched. Both full runs also generated
byte-identical adapter reports. Candidate provenance uses the name `candidate.csv`,
so its calculated snapshot ID differs from the published one; this is reported and
excluded only from analytical metadata comparison. The CSV hashes themselves match.
No published snapshot was rewritten to obtain agreement.

| Metric | Candidate and trusted |
| --- | ---: |
| Records | 445,475 |
| Missing closures | 30,238 |
| Valid resolution samples | 415,235 |
| Negative intervals excluded | 2 |
| Exact median hours | 136.91194444444446 |

Creation range: `2025-01-01 00:19:50`–`2025-12-31 23:57:14`.
Closure range: `2025-01-01 01:08:06`–`2026-10-20 16:45:45`.
Extract range: `2026-10-21 11:00:05`–`2026-10-21 11:06:05`.
The full comparison includes deadline/SLA-start ranges, all null counts, all monthly
and categorical totals, reconciliation fields and the complete cube equality result.

A compatibility detail was investigated before implementation: the notebook's monthly
period column `created_month` serializes to month-end with pandas 3.0.6, while
`Created Month` serializes to month-start. A small local reproduction confirmed the
behavior. The adapter preserves it; it does not adjust expected values. It also
preserves the original second-precision date export and pre-export duration columns.

## Acceptance verdicts

| Criterion | Verdict | Evidence |
| --- | --- | --- |
| Inspect actual design, raw input, notebook and aggregator | PASS | Local read-only inspection; explicit observed schema/policy |
| Staging-only implementation | PASS | New-directory/path guards, symlink test, no publisher call |
| Repeated headers / terminal marker | PASS | Synthetic tests and real-file counts |
| Exact duplicates / legitimate repeated observations | PASS | Tests plus matching real-file identity profiles |
| Malformed rows, missing fields and empty input | PASS | Fail-closed synthetic tests; no partial candidate remains |
| Determinism | PASS | Two complete real runs; identical CSV and report hashes |
| Reproduce cleaned dataset | PASS | Byte hash and independent exact cell comparison |
| Reproduce trusted analytics | PASS | All metadata except provenance and every cube/duration entry equal |
| Null counts, date ranges and duplicate behavior | PASS | Complete profile equality, not sampled comparisons |
| Frontend/pipeline/adapter tests | PASS | `npm test`: 37 Python tests (14 existing + 23 new), 20 Node tests |
| Backend tests | PASS | 16 tests |
| Real HTTP frontend/backend integration | PASS | 2 existing mock tests |
| Typecheck and production build | PASS | Both commands succeeded; build output in `/tmp` |
| Preserve application, datasets and published artifacts | PASS | Before/after SHA-256 checks on 36 protected files; zero changes |
| Live downloads, GIS, scheduling and publication | NOT TESTED | Deliberately not implemented or attempted |
| New browser visual acceptance | NOT TESTED | Frontend unchanged; automated integration/build checked |

**75 automated tests passed.** No existing tests or expected totals were changed.
Protected hashes cover the existing frontend sources, public outputs, backend app
sources, existing `dist`, both trusted datasets and `scripts/aggregate.py`.

## Output locations and limitations

- `/private/tmp/city-signals-phase1-run1/candidate.csv`
- `/private/tmp/city-signals-phase1-run1/adapter-report.json`
- `/private/tmp/city-signals-phase1-run1/comparison.json`
- `/private/tmp/city-signals-phase1-run1/verification.json` — full-run determinism and protected-file check results
- `/private/tmp/city-signals-phase1-run2/` — second candidate and report
- `/private/tmp/city-signals-phase1-build/` — staged production build

On this Mac, `/tmp` resolves to `/private/tmp`. Directories must be new when rerunning;
choose new names rather than overwriting these artifacts. They contain private source
fields and are not served by the application. Temporary storage is not durable.

The adapter is intentionally limited to the observed 2025 format and pinned pandas
version. It loads the candidate DataFrame in memory. Unseen schema changes and
timezone-bearing timestamps fail instead of being guessed. Missing optional fields
and invalid closures follow the documented normalization policy; other malformed
nonempty dates block the run. See `ingestion/README.md` for precise behavior.

Phase 1 is complete. No Phase 2/live-fetch or publishing work was performed.
