# Ingestion staging tools — Phases 1 and 2

This adapter reads a local 2025 D365 pipe export. It has no network client, scheduler,
database, assistant integration, or publication path. It never invokes the aggregation
CLI (which publishes); the comparison tool uses only `build_snapshot()` in memory.
The separate Phase 2 downloader below can fetch the pinned official export; the
Phase 1 adapter and its behavior remain unchanged.

## Environment and execution

Use Python with **pandas 3.0.6** available; this is pinned separately in
`ingestion/requirements.txt`, not added to the backend. The tested environment already
contained this version, so no dependency download was performed. Provision this
dependency from your existing environment or approved offline package cache before
running on another machine. A different pandas version fails explicitly because
period/date/float serialization is part of compatibility with the notebook.

From the project root, choose a **new** staging directory outside both the application
and source dataset directories:

```sh
python3 -m ingestion.local_adapter '../data/2025YTD(piped).txt' \
  --staging-dir /tmp/city-signals-phase1-example
python3 -m ingestion.compare /tmp/city-signals-phase1-example/candidate.csv
npm test
```

Omit `--staging-dir` to allocate a fresh OS temporary directory. Existing directories
are rejected; symlinks are resolved before checking protected paths. The successful
CLI prints the output directory. Explicit staging is preferable when diagnosing a
failed run, since the report is written there. The comparison report is also created
exclusively and is never overwritten.

## Outputs and rejection policy

- `candidate.csv`: compatibility CSV, exposed only after the whole input succeeds.
- `adapter-report.json`: deterministic counts, duplicate source-line numbers,
  normalization/rejection reasons, schema and content hashes. No wall clock, file
  paths, case IDs, addresses or notes are included.
- `comparison.json`: exact cell, profile and aggregate checks against trusted inputs;
  mismatch locations contain line/column names without private cell contents.

The adapter validates UTF-8, the observed five-line 2025 YTD preamble and the exact
49-column header (including the trailing space in `Resolution Notes `). It preserves
source order. It removes complete repeated header rows, permits whitespace-only
lines, and permits a standalone SUB (`0x1A`) marker strictly at EOF. Even another blank
line after that marker is rejected. Pipes are literal separators with quoting
disabled, as in the notebook; an embedded pipe therefore causes a width failure.

Structural errors, absent identifiers, missing/invalid or non-2025 creation dates,
timezone-bearing timestamps, and malformed nonempty deadline/extract/SLA timestamps
abort the entire run at the first offending record. Reports include its physical
line and field where applicable, never raw values. No successful candidate or partial
CSV remains. Input with no service records also fails. There is no silent
`on_bad_lines=skip` behavior or partial-cohort success.

Frozen notebook null tokens are applied without trimming other text. Optional empty
fields are retained. An invalid nonempty closure becomes null and is recorded as a
normalization, matching the notebook policy; it is not a rejected service record.
The SLA-start `1900-01-01` sentinel becomes null. Duplicate removal occurs after date
and null normalization, using every column, retaining the first observation. Case
IDs are strings and are **not** an upsert key. Different statuses, closures, or other
fields preserve repeated observations. Normalized missing and invalid closures can
make otherwise identical rows duplicates; this behavior is explicitly tested.

Derived duration columns use original parsed precision, exclude negative intervals,
and preserve zero. Exported timestamp strings use the notebook's second precision;
the existing aggregator subsequently recomputes durations from those strings.
`created_month` is a pandas monthly period serialized as month-end under the pinned
version, while `Created Month` is month-start. Both are intentionally preserved.
No timezone or business-hour adjustment is added. The real-file comparison confirms
these compatibility choices, rather than asserting them from the notebook alone.

## Comparison and limits

The comparator checks every CSV cell in order, all column names, all per-column empty
counts, five date ranges, three identifier profiles, exact duplicate counts, all
aggregate metadata except provenance, and every cube row including each individual
duration sample. Provenance fields `source`, `sha256`, and `snapshotId` are reported
but excluded from analytical metadata equivalence because candidate filenames can
differ. The trusted CSV's hash must still match its published summary. A non-analytic
cell difference fails equivalence even if all metrics match. A mismatch exits 1.

This is a strict adapter for the observed format, not a generic CSV repair tool.
It holds the cleaned DataFrame and duplicate state in memory, so full-file execution
requires sufficient memory and temporary disk space. No guarantees are made for
unseen source revisions or other pandas versions. Staging contains the source's
private fields and must not be copied to public assets. OS temporary directories may
be cleaned later; retain reports privately if needed. Tests use synthetic records and
do not require the production export; the separate acceptance run uses the real file.

## Phase 2: official download into staging

Prerequisites: the same Python/pandas environment as Phase 1, system `curl` with a
working TLS trust store, network access to the two pinned City URLs, and sufficient
temporary storage/memory for the raw export, candidate, and comparison. No API key or
new Python package is needed. Nothing is added to the backend or frontend.

```sh
python3 -m ingestion.staged_download --staging-dir /tmp/city-signals-phase2-example
python3 -m unittest discover -s tests -p test_staged_download.py -v
```

The run directory must not exist and must be outside the application and trusted
data directories. Symlinks are resolved for these checks. Do not rerun using an old
directory; use a fresh one. There is no publishing command or scheduling option.

The workflow:

1. Reads the official download index and requires an exact link to the pinned 2025
   export from `INGESTION_DESIGN.md`. Neither URL is caller-configurable.
2. Requests bytes 0–4095, requires a consistent HTTP 206 range response, `text/plain`,
   the observed 2025 YTD preamble and the exact 49-field header. A material format or
   source-link change stops the run for review before the full download.
3. Downloads to `raw/export.part`, using an ETag condition when available or
   Last-Modified otherwise. Redirects are rejected. TLS verification remains on;
   curl configuration files are disabled. Limits are 20 seconds to connect,
   600 seconds total per request, a 60-second low-speed threshold of 1 KiB/s, and a
   1 GiB export cap. Transient transport/408/429/5xx failures get at most three
   attempts, restarting from zero with bounded backoff. HTTP error bodies and raw
   transport errors are never logged.
   Numeric Retry-After delays up to 60 seconds are honored; longer or date-form
   delays stop for a later manual run instead of retrying prematurely.
4. Checks HTTP status, content type/encoding, complete byte count against response
   Content-Length when available and the preflight total, unchanged available
   validators, preamble and schema. Flushes complete bytes before renaming to
   `raw/downloaded.txt`. This name means transport-validated, not yet analytics-valid.
5. Runs the unchanged Phase 1 adapter into the sibling `cleaned/` directory, then
   compares its candidate with the trusted CSV and published analytics, read-only.
   Adds an order-independent multiset comparison excluding only `Extract Date`;
   this retains multiplicity and does not assume case-number uniqueness.

Outputs:

- `download-report.json`: overall status, source/index URL, UTC start/download/finish
  times, actual file size/hash, allowlisted HTTP metadata and attempt/failure counts,
  schema check, adapter counts, comparison checks, and change findings.
- `raw/downloaded.txt`: complete staged remote export. If its structural/semantic
  validation fails, it remains only as rejected evidence; the manifest says `FAILED`.
- `cleaned/candidate.csv`, `cleaned/adapter-report.json`, and
  `cleaned/comparison.json`: existing Phase 1 outputs in staging only.

`VALIDATED_IDENTICAL` and `VALIDATED_WITH_DIFFERENCES` both exit zero: they describe a
valid staged run, not permission to replace trusted data. The Phase 1 comparison's
`FAIL` verdict means exact equivalence failed, and is a finding when a newer dataset
is valid. Inspect individual checks, metrics, per-column differences, null counts
and date ranges before drawing conclusions. Inconsistent trusted baseline hashes or
summary/snapshot pairs still fail the workflow. Source/format/adapter failures exit
nonzero and stop; no unsupported schema is guessed.

Caught failures and interrupts remove `.part` files and write a failed manifest.
A hard process kill or machine crash can leave `.part` files, which never count as
completed data and are not resumed. New runs refuse an existing directory. Complete
download evidence may remain after an adapter failure, but no successful candidate
is produced by that failed adapter. Manifest replacement is atomic within staging.
The final manifest is written when the run exits; while it is running, absence of a
manifest does not indicate success.

HTTP metadata is restricted to content type/length/range/encoding, ETag,
Last-Modified, Date, Accept-Ranges and Retry-After. Authorization, cookies, environment
variables and error response bodies are not put in reports. These staging files
contain the source's private fields and must never be served as public assets.

The automated Phase 2 tests use synthetic exports and mocked HTTP replies/transport;
they never call the live website. They also exercise the real adapter and comparison
against a synthetic trusted baseline. There is no GIS access. Server validators and
matching lengths cannot prove an upstream atomic export transaction; actual snapshot
quality remains subject to the validation and comparison findings. No claim of a
durable incremental update feed is made.
