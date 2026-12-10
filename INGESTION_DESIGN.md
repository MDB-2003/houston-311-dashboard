# Official Houston 311 ingestion discovery and design

Discovery date: **2026-10-22**. Scope: preserve the current 2025 dashboard, CSV-derived calculations, versioned snapshots, and mock assistant. This document proposes future implementation; it does not enable ingestion.

## Evidence labels

- **Verified — repository/local data:** inspected code or measured local files in this workspace. Notebook output is identified separately from independently measured results.
- **Verified — official:** an official page, linked endpoint, response header, or public service metadata was read during discovery. Observations are point-in-time, not availability guarantees.
- **Inferred — recommendation:** an engineering proposal based on the evidence, not an existing capability or City commitment.
- **Unverified:** not established by the inspected material. Do not build a dependency on it until resolved.

## Recommendation

**Inferred — recommendation:** begin with a deterministic, non-publishing adapter for the City's **complete 2025 pipe-delimited export**. Reproduce the existing cleaned cohort and aggregate results from the local raw file, then validate a newly fetched annual export in isolation. Replace a validated full-year dataset as a unit; do not append each download and do not deduplicate by case number. Add scheduled fetching and coordinated snapshot deployment only after the adapter and rollback tests pass.

**Verified — repository:** `scripts/aggregate.py` accepts only requests created during 2025. Its monthly keys omit the year. It consumes a cleaned CSV, not the City's raw export. Switching to current-month 2026 records or a mixed-year map feed would violate the current data contract.

## 1. Current provenance and data contract

| Status | Finding | Local evidence |
| --- | --- | --- |
| Verified | Default aggregation input is `../data/houston_311_2025_cleaned.csv`. | `scripts/aggregate.py`, `README.md` |
| Verified | `../Untitled.ipynb` reads `data/2025YTD(piped).txt` with pipe separator, five skipped preamble lines, quoting disabled, and the Python pandas parser. It exports the cleaned CSV. | Notebook code, inspected without executing it |
| Verified | Raw local file size is 382,025,467 bytes. Its preamble says 2025 YTD and extract time `2026-10-21 06:00:02.25` with no timezone annotation. It has 49 source columns. | Local raw file |
| Verified | The cleaned file contains 445,475 rows and 54 columns; 445,428 distinct nonmissing case numbers. | Direct CSV scan and bundled summary |
| Verified | Creation timestamps span `2025-01-01 00:19:50` through `2025-12-31 23:57:14`. Nonempty closure timestamps span `2025-01-01 01:08:06` through `2026-10-20 16:45:45`. Row extract timestamps span `2026-10-21 11:00:05` through `11:06:05`. These are the strings in the cleaned file, not converted times. | Direct CSV scan |
| Verified | There are 47 repeated `Case Number` groups, 53 repeated `365 Case Number` groups, and 47 repeated pairs of those columns. All 47 repeated case groups differ in status and/or closure date. | Direct CSV scan; no addresses/notes printed in the design |
| Verified | Notebook cleanup removes repeated header records and exact duplicate rows; retained repeated case IDs are not collapsed. Saved notebook outputs show 11 repeated headers removed, 445,479 remaining rows, then four exact duplicates removed. A separate raw scan confirmed 11 repeated headers, four duplicate extras, and 445,479 non-header records with 49 fields, plus a terminal one-field `0x1A` (SUB) control marker at raw record line 445497. This marker is not a service request. | Notebook code/output and independent raw scan |
| Verified | The notebook converts four dates with `errors="coerce"`, replaces the `1900-01-01` SLA-start placeholder, creates five derived columns, and exports dates at second precision. | Notebook code |
| Inferred | The City-linked 2025 endpoint below is the upstream source family for this local file: title, header, shape, and filename role agree. | Local file and official endpoint sample |
| Unverified | The exact URL used for the original manual download, its HTTP headers, and the downloader's timestamp were not recorded in the inspected notebook. A filename match is not byte-level proof of provenance. | Missing historical fetch manifest |

**Verified — repository:** aggregation requires `Case Number`, `Created Date Local`, `Closed Date`, `Resolve By Time`, `Extract Date`, `Department`, `Incident Case Type`, `Status`, and `Channel`. Missing dimension values become `Unknown`; missing/invalid creation dates and non-2025 creation dates fail. Resolution is closure minus creation in naive local hours, excluding invalid/missing and negative intervals and retaining zero. Exact medians use individual duration samples. Aggregation preserves every input row, including duplicate IDs. Its `reconciliation` compares against supplied historical totals but does **not** fail merely because a future input differs from them.

**Verified — repository:** outputs are `public/data/snapshots/<snapshotId>.json`, the compatibility alias `public/data/analytics.json`, and **`src/data/summary.json`**. There is no `public/data/summary.json`. The frontend bundles the summary and requests its matching immutable snapshot. FastAPI loads the same version at startup; the assistant sends its bundled snapshot ID and rejects mismatches. Existing publishing stages files, installs the immutable version first and summary last, and restores backups on handled errors. This is not an atomic deployment of a frontend build and backend process together.

## 2. Official sources examined

### 2.1 Annual and month-to-date bulk exports — preferred

**Verified — official:** the [City download index](https://www.houstontx.gov/311/servicerequestdata.html) links MTD, 2025 YTD, 2024–2022, split 2021, older annual downloads through 2011, and Harvey files. It describes the data as updated monthly. These labels establish advertised coverage, not the completeness of every file.

| Status | Endpoint | Observed format/access/coverage |
| --- | --- | --- |
| Verified | [2025 YTD export](https://hfdapp.houstontx.gov/311/311-CRIS-Public-Data-Extract-D365-YTD-compressed-2025.txt) | Anonymous HTTPS HEAD 200 and Range GET 206; `text/plain`; 49 pipe-delimited fields after five preamble lines. Despite `compressed` in the filename, sampled content is readable text, not a ZIP archive. Current total length 382,027,670 bytes; preamble extract `2026-10-22 06:00:01.99`. Full current remote file was not downloaded. |
| Verified | [MTD export](https://hfdapp.houstontx.gov/311/311-CRIS-Public-Data-Extract-D365-MTD-compressed.txt) | Anonymous Range GET 206; `text/plain`; same 49-field header in sampled prefix. Total length 20,108,198 bytes; preamble says MTD 2026 and extract `2026-10-22 11:45:01.69`. Only first 4,096 bytes inspected, so full row date bounds and completeness remain unverified. |
| Verified | [2024 export](https://hfdapp.houstontx.gov/311/311-CRIS-Public-Data-Extract-D365-YTD-compressed-2024.txt) | Official index link; web fetch reported a 421,506,781-byte response too large for that tool. Full schema and actual date coverage not inspected. |
| Verified | [2021 Jul–Dec link](https://hfdapp.houstontx.gov/311/311-CRIS-Public-Data-Extract-D365-compressed.txt) | Official index target; web fetch reported a 156,802,260-byte response too large for that tool. Do not infer modern schema compatibility. |
| Verified | [2021 Jan–Jun link](https://hfdapp.houstontx.gov/311/311-Public-Data-Extract-2021-clean.txt) | Returned 404 through the web tool during this discovery. Historical links can be broken. |

**Verified — official transport observations:** the 2025 endpoint returned `Last-Modified: Thu, 22 Oct 2026 11:08:07 GMT`, `Accept-Ranges: bytes`, and ETag `"c379c59d1562dd1:0"`. A conditional HEAD with that ETag returned **304 Not Modified**. MTD returned last-modified `Thu, 22 Oct 2026 16:45:21 GMT` and ETag `"ec1027ba4462dd1:0"`. These validators belong to these specific representations; do not hardcode them.

**Verified / inferred:** the local October 21 export and remote October 22 prefix have different extract timestamps, and file length changed by 2,203 bytes. Thus an annual-labelled file is regenerated after its creation year. This does **not** prove daily cadence, changed statuses, or a complete revision history. The index's monthly statement and more recent observed timestamps should both be recorded. **Unverified:** actual publishing schedule, generation atomicity, backfill/deletion rules, and whether annual historical files are guaranteed to keep updating.

**Unverified:** the full newly fetched 2025 cohort's date bounds, row count, schema consistency beyond the sampled prefix, and status/closure changes relative to October 21. No current-year annual 2026 link was established from the inspected download index. Do not synthesize an unlisted URL or relabel the 2025 dashboard as current-year data.

### 2.2 Current City-linked GIS service — recent coverage, different contract

**Verified — official:** the [current Houston 311 site](https://311.houstontx.gov/) links an [ArcGIS Experience](https://experience.arcgis.com/experience/cf006ed734814cee9f5b9bcf7abc839f). Its public [configuration JSON](https://www.arcgis.com/sharing/rest/content/items/cf006ed734814cee9f5b9bcf7abc839f/data?f=json) references the following service. This link chain establishes City provenance; a generic ArcGIS search result alone would not.

- **Verified — official:** [service](https://mycity2.houstontx.gov/gisweb01/rest/services/311/HOUSTON311_RECENT_SR_SNOW/FeatureServer?f=pjson) and [layer 0 metadata](https://mycity2.houstontx.gov/gisweb01/rest/services/311/HOUSTON311_RECENT_SR_SNOW/FeatureServer/0?f=pjson) are anonymously accessible. Description: Houston 311 Recent Service Request - SNOW. Capabilities: Query; max record count 2,000; pagination, ordering and statistics advertised; sync disabled. Layer formats: JSON, geoJSON, PBF.
- **Verified — official:** 33 fields, including `OBJECTID` (OID), `UID` (integer), `CASE_NUMBER` (string), `CASE_TYPE`, `DEPARTMENT`, `STATE_CODE`, `STATUS`, `CREATED_ON`, `RESOLVE_BY`, `CLOSED_ON`, and `SLA`. The three timestamp fields are ArcGIS Date types. No `Channel`, `Extract Date`, last-edit field, or nonempty global ID is exposed in the inspected field contract. `editFieldsInfo` is null. Date reference declares America/Chicago, respects DST; this is not the existing CSV's unqualified string representation.
- **Verified — official:** a read-only statistics query returned **51,417** features. Epoch results rendered in UTC for reporting: creation min `2021-07-06T18:20:54Z`, max `2026-10-22T07:16:41Z`; non-null closure min `2026-10-15T04:54:56Z`, max `2026-10-22T10:52:52Z`. These are observed extrema, not guaranteed retention boundaries. Query details below make the observation reproducible; values will change.
- **Verified — official:** the older [City explanation of closure](https://www.houstontx.gov/311/whywasmyservicerequestclosed.html) describes a map showing most open requests and requests closed within seven days. Departments close requests for several reasons, including referrals and duplicates; closure does not always mean completed physical work. **Inferred:** the observed recent closure window is compatible with that description. **Unverified:** whether this older description is the formal retention contract for the newer SNOW endpoint.
- **Inferred — recommendation:** do not replace annual analytics with this layer. Old creation dates in a recent/open inventory do not imply complete history. It lacks required analytics fields and uses a different timestamp contract. A future recent-activity adapter needs separate schema, timezone, identity, and completeness validation.

**Verified — query used:** GET the [layer query endpoint](https://mycity2.houstontx.gov/gisweb01/rest/services/311/HOUSTON311_RECENT_SR_SNOW/FeatureServer/0/query) with `f=json`, `where=1=1`, and URL-encoded `outStatistics`:

```json
[
  {"statisticType":"count","onStatisticField":"OBJECTID","outStatisticFieldName":"n"},
  {"statisticType":"min","onStatisticField":"CREATED_ON","outStatisticFieldName":"min_created"},
  {"statisticType":"max","onStatisticField":"CREATED_ON","outStatisticFieldName":"max_created"},
  {"statisticType":"min","onStatisticField":"CLOSED_ON","outStatisticFieldName":"min_closed"},
  {"statisticType":"max","onStatisticField":"CLOSED_ON","outStatisticFieldName":"max_closed"}
]
```

**Unverified:** sustained GIS request quotas, uptime SLA, refresh interval, durable identity across reloads, deletes, pagination consistency during refresh, full pagination behavior, and modified-since/change-feed support. Advertised capability is not an acceptance test of an entire paginated extraction. If later adopted, inspect both HTTP status and JSON `error`, honor the 2,000-feature cap, request stable ordered pages/ID batches, test transfer-limit flags, reconcile counts, and reject incomplete captures. These safeguards are **inferred recommendations**, not implemented functionality.

### 2.3 Other official alternatives and access failures

- **Verified — official:** the old map item [278ec211ab53471d950ed224540c00c7](https://mycity.maps.arcgis.com/sharing/rest/content/items/278ec211ab53471d950ed224540c00c7/data?f=json) returned a JSON permission error (403 code). The old [RecentServiceRequests MapServer](https://mycity2.houstontx.gov/pubgis01/rest/services/311/Houston311_RecentServiceRequests/MapServer?f=pjson) returned a JSON 500 “not started” error despite a successful HTTP transfer. Do not implement against these legacy endpoints.
- **Verified — access observation:** [data.houstontx.gov](https://data.houstontx.gov/) returned 403 in the web tool. **Unverified:** its current dataset catalog, licenses, and APIs; this failure does not prove the portal is unavailable to all clients.
- **Verified — official:** [Top25.txt](https://www.houstontx.gov/311/Top25.txt) provides preaggregated comparisons of recent periods against prior-year periods, with October 21, 2026 timestamps in the inspected response. **Inferred:** useful as context only; it cannot recreate record-level filters or medians, and its rolling windows differ from calendar-year totals.
- **Unverified:** a supported anonymous Houston Open311/Socrata API providing complete history and durable update cursors was not established. Do not borrow another city's API, schema, limits, or license. No endpoint requiring a login/token was accessed.

## 3. Source schema and normalization boundary

**Verified — official sample and local raw header:** the 49 columns, in order, are:

```text
365 Case Number | Case Number | Incident Address | Latitude | Longitude
Status | Created Date Local | Closed Date | Title | Incident Case Type
SLA Time | Resolve By Time | Service Area | Council District | Key Map
Department | Division | AVA Case Type | State Code | State Code Name
SLA Start Time | X | Y | Incident Street | Incident City | Incident State
Zip Code | TaxID | Created Date UTC | Customer SuperNeighborhood
Management District | Garbage Route | Garbage Day | SWM Quadrant
Recycling Route | Recycling Day | Recycling Quadrant | Recycling Areas
Heavy Trash Day | Heavy Trash Quadrant | Queue | ETJ | SLA Name | Channel
Extract Date | Latest Case Notes | Sample Case Conflicts Notes | Description
Resolution Notes<one trailing space>
```

**Verified — local:** cleaned output additionally has `resolution_hours`, `created_month`, `Created Month`, `Created Month Label`, and `Resolution Hours`. The aggregation recomputes durations from timestamps instead of trusting those derived columns. Raw timestamps can contain fractional seconds, while the existing exported timestamps have seconds precision. The raw preamble time and row extract times differ; their timezone relationship is **unverified**. Do not apply an inferred offset.

**Inferred — recommendation:** implement a separate adapter with a versioned schema manifest, exact header matching and explicit aliases, string-preserved identifiers, strict decoding, and classified rejection counts. Locate the expected header after validating the preamble instead of blindly skipping five lines forever. Drop a repeated header only when the entire row matches the known header. Skip verified whitespace-only lines explicitly; permit the observed standalone `0x1A` marker only at end of file, with an audit count. Reject it inside the data and reject other wrong-width records. Never silently discard malformed data with `on_bad_lines="skip"`.

**Inferred — recommendation:** freeze and test the legacy normalization policy before enabling live refresh: pandas default null parsing, invalid-date coercion, placeholder handling, exact-duplicate timing, and second-precision date serialization can all affect results. Preserve raw values in a private staging store, classify blank versus unparseable values, and produce a compatibility CSV matching the existing 54-column contract. Tests must prove agreement with current totals and duration samples on the existing raw file. Do not silently adopt more timestamp precision, timezone conversions, case-ID deduplication, or a new denominator as part of ingestion. Those would be separate analytical policy changes.

## 4. Proposed architecture and data flow

**Inferred — recommendation (all steps below are future work):** a single local Python batch job, using filesystem storage and an OS scheduler, is sufficient initially. No database server, paid storage, API key, LLM call, or browser automation is needed for ingestion.

```text
Pinned official annual URL + source contract
  → conditional check / bounded full download to .part
  → immutable private raw artifact + fetch manifest + SHA-256
  → structural validation + deterministic compatibility adapter
  → candidate cleaned CSV + validation/difference report
  → existing build_snapshot(candidate_csv), in isolation
  → existing publish_snapshot(snapshot, staging_release_root)
  → candidate frontend build + candidate FastAPI validation/tests
  → activate complete matching release, or retain last known-good release
```

**Inferred — recommendation:** store private artifacts outside `public/`: `ingestion/raw/<sha256>.txt`, `ingestion/runs/<runId>/manifest.json`, candidate CSV, validation report, and staged release. Record source URL, final URL, request/check/fetch times in UTC, HTTP validators/length, raw hash, declared extract time as an uninterpreted string, row extract min/max, creation coverage, schema/adapter version, code version, row classifications, snapshot ID and deployment result. Restrict raw storage because source descriptions, addresses and notes can contain sensitive information. Log counts and hashes, not row contents.

**Inferred — recommendation:** isolate a run under a lock. Use streamed downloads, explicit connect/read/total timeouts, a bounded byte limit (initially 1 GiB for this ~382 MB source), free-space checks, and a small retry budget. Validate HTTPS normally and allowlist redirects to reviewed City hosts. Retry transient network failures/429/5xx up to three times with exponential backoff, jitter and `Retry-After`; do not repeatedly retry 401/403/404 or schema failures. Start a new download after a failed partial transfer unless the same validator and byte-range contract are confirmed. Never parse or publish a `.part` file.

**Verified — discovery environment:** the system Python HTTPS client initially failed certificate verification because it could not establish a local issuer chain. System `curl` succeeded with normal verification; no insecure TLS flags were used. **Inferred — operational dependency:** configure and test the intended runner's CA trust store before scheduling. Do not solve this by disabling verification.

## 5. Record identity, duplicates and updates

**Verified — local data:** neither of the two case identifiers nor their pair is unique. Multiple status/closure representations for a case are already part of the shipped record-level analytics. **Unverified:** whether these are revisions, workflow events, migration collisions, or another source behavior. The source does not provide a verified row-version key or modified-at cursor in the bulk schema.

**Inferred — recommended identity strategy:** distinguish three identities:

1. **Artifact identity:** raw SHA-256. Downloading identical bytes is an idempotent no-op; never append the file to prior input.
2. **Observation identity:** artifact SHA + original record ordinal, with normalized row fingerprint and multiplicity for comparison. This provides provenance, not a claimed durable service-request version key. Preserve conflicting rows sharing a case number. Apply only the validated legacy exact-duplicate cleanup within a single artifact; record how many rows it removed.
3. **Case association:** retain both case-number strings as nonunique association fields. For between-run diagnostics, group by these values and compare multisets of row fingerprints excluding the volatile extract timestamp. Report added, removed and changed associations; do not use this diagnostic grouping to collapse the dataset or claim authoritative event history.

**Inferred — update policy:** for the selected year, each complete accepted export replaces the prior candidate dataset wholesale. Never union successive full exports or union MTD with YTD: both would double count observations, and a changed status could appear as a new row. This replacement naturally permits status and closure corrections without inventing a row-upsert key. Keep the prior raw artifact and release for reproducibility. Missing rows trigger a difference report and review; do not interpret disappearance as a closed/deleted case without City confirmation.

**Verified / unverified:** later closure dates in the existing 2025 cohort and recurring historical export generation establish that creation-year data can contain much later outcomes. They do not establish exactly which fields changed between two remote versions. **Inferred:** full annual replacement is safer than a watermark on creation time; confirm actual changes by comparing two fully captured exports before claiming an update feed works.

## 6. Validation gates and recovery

**Inferred — recommended gates:** reject publication on any structural/semantic failure. Keep the downloaded artifact and machine-readable rejection report privately for diagnosis.

| Gate | Proposed rule and failure behavior |
| --- | --- |
| Transport | Require a complete successful body, allowed origin, plausible content type/preamble, byte cap and length consistency when provided. Detect HTML/error bodies even with HTTP 200. Hash only the completed artifact. Compare validators before/after acquisition where available; retry if the representation changed during capture. No claim that ETag proves transactional source generation. |
| Schema | Require expected fields once, preserve the trailing-space alias deliberately, reject unexpected duplicate names, renamed required columns, field-count errors, and invalid encoding. Quarantine unexpected schema additions pending review instead of guessing mappings. |
| Period | Require every creation timestamp valid and in `[2025-01-01, 2026-01-01)`. Require expected annual month coverage and compare month counts; do not silently drop other years. A file ending early in the year does not become a valid full-year replacement. |
| Nulls and dates | Missing closure is allowed and separately counted; malformed closure is classified, then normalized only under the explicitly tested legacy policy. Missing/invalid creation blocks publication. Malformed nonempty deadlines/extract timestamps must be surfaced and held for review because routed-review calculations depend on them. Missing dimensions use the existing `Unknown` rule with an alert on changed rates. |
| Identity | Count empty IDs, exact duplicates and conflicting duplicate IDs. Do not repair or deduplicate by a guessed primary key. New missing-ID behavior blocks first-phase acceptance until reviewed. |
| Arithmetic | Reconcile input rows to all cube totals and summary; valid-duration arrays to valid counts and bins; missing/negative counts; exact median to a direct record-level calculation. Preserve zero durations and the naive timestamp convention. |
| Change review | Compare totals, monthly cohorts, missingness, statuses, duplicates, date extrema and duration distribution with the last accepted run. In phase one, every changed dataset requires a reviewed difference report. Later thresholds must be calibrated; no unmeasured percentage is a completeness guarantee. Any lost month or unexpected schema blocks publication. |
| Release | Verify content checksum, all referenced immutable files, frontend build/typecheck, tests, backend startup and matching `/health` ID. Fail before activation if any check fails. |

**Inferred — recommendation:** keep historical reconciliation constants as a golden fixture for the original dataset. A legitimate newer export may change counts and medians. Do not force new data to equal 445,475 or edit constants to suppress failures; review the actual differences and distinguish baseline tests from freshness validation.

**Inferred — last known-good recovery:** run aggregation and existing publishing against an isolated release tree, never active output paths. Build a frontend bundling that tree's summary and start a backend reading that release's data. Only after both pass checks, atomically switch a local release-directory pointer (or equivalent complete deployment release). Keep at least the previous release and its backend available for rollback; serialize activations. On download, parsing, validation, build, backend-startup, or smoke-test failure, leave the active pointer and its success timestamp unchanged. An interrupted run is marked failed/incomplete on next startup and its staging files are never treated as current.

**Inferred — deployment caveat:** the current backend reads snapshots at startup, so copying JSON files alone does not refresh the assistant. Older browser sessions still send an older snapshot ID; retain their old immutable static file and let the existing 409 mismatch handling reject mixed-version assistant requests with reload guidance. Supporting both assistant versions concurrently would require a separate future change. Never temporarily weaken checksum/version checks to complete a deployment. True source-level atomicity cannot be proven from current endpoint metadata; compare repeated captures or obtain a publisher guarantee if this becomes material.

## 7. Schedule, freshness and monitoring

**Inferred — recommendation:** phase one is manual dry-run only. After acceptance, check the pinned 2025 endpoint once daily around 09:00 America/Chicago using conditional HEAD, with jitter and no overlapping runs. The time is a proposed operational choice after the observed morning generation, not a guaranteed City schedule. Initially fetch at most one changed full export per week; retain the monthly published-cadence expectation until several weeks of observations establish useful cadence. Daily full refresh can be considered later if measured changes justify ~382 MB per run and disk/network budgets permit it.

**Inferred — recommendation:** distinguish `lastCheckedAt`, `lastFetchedAt`, `lastValidatedAt`, `lastPublishedAt`, and source extract time. A 304 updates only the check timestamp. A failed run never advances successful publication. A source timestamp change alone may change bytes without changing analytical content; report this distinction. Metadata-only changes must not be presented as new service activity.

**Inferred — future display proposal, no UI change now:** add an additive release metadata sidecar keyed by `snapshotId`, then a small line in the existing snapshot/source context: “Last successful update: …; source extract: …; requests created Jan–Dec 2025.” If the sidecar does not match the bundled version, show freshness unavailable rather than another release's timestamp. Label stale data explicitly and keep the last successful value visible. Do not call the dataset live or confuse publication time with the date of the newest request.

**Inferred — monitoring:** emit structured local logs and nonzero failure exits. Record stage durations, downloaded bytes, HTTP status, validator changes, retries, parse rejects, duplicates, cohort/count differences, source date ranges, candidate version and final activation status. Alert locally on repeated check failures, any validation failure, disk pressure, and snapshot mismatch; start with three consecutive daily failures and over 40 days without a successful source check as operational thresholds, then calibrate. Track successful checks separately from unchanged old historical content. No emails/messages or paid alerting services are configured by this task.

**Inferred — retention:** keep raw/candidate artifacts for accepted releases plus recent failed runs, with a documented disk budget (for example, 90 days and at least two accepted generations). Retain public immutable snapshots needed by existing releases; clean temporary downloads only after their failure is recorded. A laptop scheduler requires the machine awake and connected; an existing always-on host is preferable once unattended ingestion is expected. Hosting availability and CI storage/network budgets are **unverified** for this repository.

## 8. Licensing, access and unresolved decisions

- **Verified — official:** the GIS [item metadata](https://www.arcgis.com/sharing/rest/content/items/743c5da7ee9b408a89557501e8d097c8?f=json) says the GIS data is public domain and may be copied without permission, while disclaiming accuracy/completeness and suitability for specialized uses. Its item modification timestamp is not a data-refresh timestamp. Cite the City and preserve the applicable disclaimer if that layer is used.
- **Unverified:** an explicit bulk-export reuse license, machine-access quota, guaranteed update frequency, or service-level agreement was not found in the inspected download page. The [City privacy policy](https://www.houstontx.gov/privacy.html) concerns website information handling; it is not a blanket dataset license. Do not apply the GIS item's terms automatically to the bulk text exports or assume unrestricted redistribution of descriptions/notes.
- **Verified:** bounded bulk requests, GIS metadata and aggregate queries worked without API keys. The 2,000 ArcGIS feature cap is a response limit, not a verified requests-per-minute quota. **Inferred:** keep concurrency at one, respect 429/Retry-After, and record access failures rather than bypassing controls.
- **Unverified:** stable identity/version semantics for D365 identifiers, the SNOW migration/crosswalk, reopenings, deletion rules, historical backfill completeness, source timestamp timezones, and literal delimiter/newline escaping in free text. Inspect and fixture these before any alternate-source integration.
- **Unverified:** a 2026 full-history source compatible with the current annual contract. Multi-year support is a separate milestone requiring explicit year-aware groups and coverage labels.
- **Inferred — follow-up:** obtain publisher clarification on cadence, stable identifiers, timestamp definitions, full-export completeness and bulk reuse terms through the contact listed on the official page. This task did not contact anyone.

## 9. Implementation phases and acceptance criteria

1. **Inferred — Phase 1: reproducible offline adapter, no publication.** Turn the notebook's relevant cleanup into a tested adapter in a future change. Use small synthetic raw-export fixtures plus the existing local raw file. Cover preambles/repeated headers, whitespace lines, the terminal `0x1A` marker versus a misplaced marker, wrong-width rows, embedded delimiters, invalid encoding/dates, null policies, exact duplicates versus conflicting case IDs, year boundaries and second-precision compatibility. Produce a candidate CSV and report in a temporary run directory. Exit criterion: current cleaned cohort, all aggregate counts and exact duration samples reconcile; unresolved malformed rows have explicit classifications. No network schedule or active snapshot changes.
2. **Inferred — Phase 2: read-only fetch and comparison.** Add a pinned allowlisted annual URL, TLS/conditional requests, streamed artifact capture, retries and manifests. Compare at least two complete remote exports, verify actual changed fields and test truncation/HTTP-200 error bodies/source changes mid-fetch. Review new totals; never silently overwrite the manual baseline. Exit criterion: complete reproducible candidate and human-readable difference report, no automatic publication.
3. **Inferred — Phase 3: release activation and rollback.** Reuse aggregation/publishing in a staging tree, exercise crash/failure injection, build matching frontend/backend artifacts, and prove the old release remains usable for every failed stage. Validate API/frontend version behavior and rollback. Add freshness metadata tied to the actual published version.
4. **Inferred — Phase 4: scheduling.** Enable the measured daily-check/weekly-fetch policy, retention and monitoring only after successful manual runs. Evaluate a separate current-year or recent-map adapter only after its coverage and semantics are established; do not merge it into the 2025 cohort.

## 10. Baseline and change scope

**Verified — executed during discovery:** `npm test` passed 14 Python pipeline tests and 20 Node analytics/client tests; `npm run test:backend` passed 16 tests; `npm run test:integration` passed two real-HTTP mock-provider tests. **Total: 52 passed.** The integration suite starts/stops its own local server. No API key or live model call was used.

**Verified — task scope:** application code, the notebook, source datasets, and existing analytics outputs were not edited. Only this design document is intentionally added. Remote discovery used small public samples/metadata and one aggregate GIS query; full annual refresh and production ingestion were not implemented or tested. No production build was run in this discovery task, to avoid regenerating existing build outputs.
