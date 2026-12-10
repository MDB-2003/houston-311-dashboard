# Phase 3C — explicit staging integration

This interface uses a **new marked OS-temporary staging root**, never a production
path. It retains its raw copies, preparations, releases and audit records. It does
not download data, schedule work, alter the manual baseline, or select a release
as a side effect of preparation/building. It uses the existing adapter and pure
`build_snapshot`, not the publishing aggregation CLI.

Use system Python with the Phase 1 pinned pandas 3.0.6, installed Vite dependencies,
and the existing backend virtual environment. No additional service/API key is
required. Example commands below use placeholders: copy the actual paths returned
by each command.

```sh
python3 -m release_lab.staging_cli init
python3 -m release_lab.staging_cli prepare STAGING_ROOT LOCAL_RAW
python3 -m release_lab.staging_cli prepare STAGING_ROOT DOWNLOADED_RAW \
  --download-report PHASE2_RUN/download-report.json
python3 -m release_lab.staging_cli build STAGING_ROOT a PREPARATION_A
python3 -m release_lab.staging_cli build STAGING_ROOT b PREPARATION_B
python3 -m release_lab.staging_cli serve STAGING_ROOT --legacy a
```

The source file is copied into a fresh preparation directory. A Phase 2 download
receipt must match the pinned URL, successful status, transport validation, size
and raw hash. This consumes the previously verified acquisition evidence; it does
not recontact the City or establish the latest source version. Without that option,
provenance explicitly says **local-export**, not verified official download.

The adapter is rerun against the copy. Structural/period/ID checks stay unchanged.
Staging additionally requires all 12 creation-month groups, 54 cleaned columns,
input/output/duplicate reconciliation, sample-count reconciliation, no rejections
and no invalid-closure normalizations. Missing closure dates and negative intervals
remain allowed under the existing metric definition. The stricter normalization
review gate does not change adapter output or discard rows. These quality gates
cannot prove upstream completeness. Repeated case IDs are preserved.

Build regenerates analytics from the prepared CSV and constructs an actual Vite
build using the release prefix and API URL. The sealed manifest binds raw/cleaned
bytes, adapter/source/quality reports, summary, analytics aliases and immutable
snapshots, resolution samples, frontend assets, backend code and documentation,
runtime fingerprint and frontend build configuration/lockfile. Every validation
receipt must still match these bytes before selection.

## Manual selection

`serve` only starts the isolated loopback gateway and recovers an already selected
release if one exists. It prints the current state and release IDs. No candidate
becomes active until an explicit JSON command is supplied on stdin:

```json
{"action":"activate","release":"a","generation":0}
{"action":"activate","release":"b","generation":1}
{"action":"rollback","generation":2}
{"action":"stop","release":"a"}
{"action":"restart","release":"a"}
{"action":"exit"}
```

Generation values above apply only to a fresh store. On reuse, use the actual
returned generation; stale commands fail. `activate` starts the specified worker,
checks health plus numerical/document evidence, then invokes the existing locked
selector protocol. There is no activation HTTP endpoint. EOF/exit stops isolated
processes but preserves artifacts. Both releases remain available for old pinned
clients until the server exits. Restarting `serve` restores active/rollback workers;
other retained releases may need an explicit `restart` command to serve their API.

Private files are outside the served `app/dist` subtree. Do not expose the test
server publicly or copy private raw/source files into a public directory.

## Validation and audit

`control/events/` records preparation successes/rejections, validated/rejected
bundles, activation transaction receipts, explicit manual actions and errors.
The transaction record remains authoritative after interrupted acknowledgement.
A failed/incomplete preparation has no valid release manifest and cannot activate.
Old accepted releases cannot be cleaned up; there is no deletion command.

Full dataset validation occurs on sealing, first use and when any tracked file's
identity, size, mtime or ctime changes. Verified immutable releases use a stat-based
cache for requests so each HTTP call does not reread hundreds of megabytes. This
assumes owner-controlled, immutable local files; privileged metadata spoofing and
hostile concurrent mutation are not supported. Symlink roots are rejected.

The lab's runtime fingerprint and local fsync assumptions still apply. This is not
immutable runtime packaging, a durable production supervisor, or evidence of
machine power-loss persistence. No production readiness claim is made.

## Verification

`npm test` now also runs five synthetic raw-ingestion/staging HTTP tests and needs
loopback binding permission. Full existing backend/integration tests remain in
their existing commands. Browser checks use installed Playwright/Chrome:

```sh
STAGING_ROOT=ACTUAL_ISOLATED_ROOT \
PLAYWRIGHT_MODULE=/absolute/path/to/playwright/index.mjs \
PLAYWRIGHT_CHANNEL=chrome node tests/staging-browser.mjs
```

This command **explicitly activates A, then B, then rolls back to A in that staging
root**. It is an acceptance test, not a read-only command. It retains both bundles
and the resulting audit trail. It requires existing A/B releases, blocks external
browser requests, and uses a fresh browser profile. The older
`tests/release-browser.mjs` continues to test the Phase 3B synthetic-only default.
