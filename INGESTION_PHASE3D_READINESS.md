# Phase 3D — operational readiness review

Review date: **2026-10-23 (America/Chicago)**.

**Controlled production deployment: BLOCKED.** The repository demonstrates a
working, version-consistent staging workflow. It does not yet provide durable
production storage, a managed gateway/worker lifecycle, complete disaster recovery,
or operational monitoring. Passing the test suite does not close those gaps.

**Recommendation: proceed to a separate, non-public deployment rehearsal**, with
an explicit scope to resolve the prerequisites below. Do not promote the official
candidate, expose the lab server publicly, or treat that rehearsal as permission
to deploy. Production approval requires evidence from the intended host, runtime,
proxy and recovery process.

This phase changed only this document. No download, activation or rollback was
performed against retained full-data staging or production. The requested existing
tests create and exercise their own isolated synthetic stores. No scheduled work,
application refactor or new feature was added.

## Evidence and baseline

Reviewed `INGESTION_DESIGN.md`, Phase 1, 2, 3, 3A, 3B and 3C documents;
`ingestion/README.md`; `release_lab/README.md` and `STAGING.md`; adapter, downloader,
comparator, aggregator, release manager, staging interfaces, gateway/worker runtime;
frontend data/assistant loading; backend data loading, health and limits; package
scripts, Vite configuration, backend setup, lockfiles and environment examples.
No production supervisor, reverse-proxy, TLS, durable-storage or backup deployment
configuration was found in the inspected repository. Actual external hosting
configuration, if any, was not supplied and was not inspected.

Evidence labels used here:

- **Current test:** executed during this audit.
- **Code:** behavior verified by inspection; operational consequence is identified
  explicitly where no new failure experiment was run.
- **Prior acceptance:** recorded Phase 1–3C evidence, not rerun as a live deployment.
- **Required:** a proposed operator/deployment requirement, not implemented tooling.

Current baseline from the project root:

```sh
npm test
npm run test:backend
npm run test:integration
npm run typecheck
npm run build -- --outDir "$AUDIT_DIR/build"
```

`AUDIT_DIR` was
`/private/var/folders/sy/z36qy6d96y13jc3w6tktg7k40000gn/T/city-signals-phase3d-aqakz3rz`.
Logs are `tests.log`, `backend.log`, `integration.log` and `build.log` there.

**PASS: 120 tests** — 76 Python pipeline/ingestion/release/staging, 20 Node frontend,
22 backend/HTTP and two frontend-to-backend real-HTTP integration tests. The 724
exception/SIGKILL injections are subcases within those tests: 278 sealing plus 28
each activation, rollback and first-activation boundaries, each in two failure
modes. Typecheck and production build passed; build output was isolated from
existing `dist`. Loopback binding was permitted for the test processes. Tests use
mock providers and no paid API calls.

Before/after SHA-256 verification passed for all 60 recorded application,
pipeline, test, trusted-data and existing build files: zero changes. The file
inventory and result are saved as `before.json` and `protected-check.json` in
the audit directory.

The Phase 3C full-data browser rehearsal was **not rerun**: its browser script
explicitly activates retained releases and would violate this phase's audit scope.
Its recorded results are prior acceptance evidence, not browser verification today.

## Documentation versus implementation

The documented separation is accurate: downloader produces artifacts and a receipt;
`staging.prepare` copies and validates an input, reruns the adapter and generates
analytics; `build` seals a bundle; only an explicit stdin command selects it.
Neither ingestion nor preparation invokes activation. The following qualifications
are necessary for operational use.

| Area | Verified implementation and qualification | Evidence |
| --- | --- | --- |
| Source acquisition | Pinned index/export URLs; normal TLS; bounded curl requests, retries and sizes; `.part` handling; allowlisted HTTP metadata. Phase 3C consumes a saved receipt and checks URL/status/transport flag/size/hash; it does not make a fresh source check. | `ingestion/staged_download.py`, `release_lab/staging.py`; current mocked tests |
| Cleaning | Exact 49-column raw contract, repeated-header and terminal-marker handling, deterministic pandas 3.0.6 cleanup, exact duplicates only, conflicting case observations retained. | `local_adapter.py`; current tests; Phase 1 byte-equivalence evidence |
| Quality | Staging requires 54 cleaned columns, all 12 months, row/duplicate/sample reconciliation, no rejections and no invalid-closure normalizations. All-month coverage does not prove source completeness. | `staging.quality`; current rejection tests |
| Metrics | Counts remain observations; exact medians use individual nonnegative creation-to-closure intervals, including zero; no timezone/business-hour conversion. | Aggregator and backend/frontend calculations; current tests |
| Bundle integrity | Manifest hashes, candidate regeneration, matching summary/aliases/versioned snapshots, sample arrays, asset dependencies and backend code/docs. Stage validation cache invalidates on normal file identity/size/mtime/ctime changes. | `Manager.validate_tree`, `StagingManager.validate`; current tests |
| Selection | Locked, generation-checked single control-record replacement; immutable release URLs and distinct manifest identity; failures after replacement can mean committed-but-unacknowledged. | Manager/runtime; current fault and HTTP tests |
| Old tabs | Release-prefixed tabs retain their assets and API. Legacy unversioned routes use one configured baseline. Backend restart recovery covers only current active and rollback references automatically. | Runtime and CLI; prior browser evidence and current HTTP tests |
| Audit | Transaction receipts link selected manifest/snapshot IDs. Staging source and validation reports are bound into manifests. However, not all failure paths produce complete durable events. | Manager/staging/CLI inspection; retained Phase 3C events |
| Retention | No accepted-release deletion is allowed by the manager. No bounded storage policy, free-space preflight or safe production garbage collector exists. | `cleanup` and build/preparation code |

The original `scripts/aggregate.py` CLI still publishes sequential files in the
working tree. It is **not** the complete-release deployment command and must not
be used as an operational refresh shortcut. Existing local setup instructions for
Vite plus one FastAPI process are valid development instructions, not production
release orchestration.

### Operational findings requiring resolution

**B1 — durable location and runtime are absent.** `Manager.create` allocates an OS
temporary directory, and reopening requires the temporary-directory prefix/marker
and rejects project paths. Those safeguards must not be bypassed to simulate a
production install. Runtime launch depends on the current checkout's
`backend/.venv/bin/python`; the fingerprint covers that executable, selected
installed dependency files and launcher, not a self-contained OS/stdlib/runtime.
Validation also uses the current checkout's aggregation/ingestion implementation.
A future upgrade or relocated checkout can prevent an old release from validating
or restarting. Pin and retain the release-management toolchain as well as workers.

**B2 — no production process ownership.** The gateway is `ThreadingHTTPServer` on
an ephemeral loopback port. Workers are in an in-memory map with unique `/tmp`
sockets. There is no service manager, durable PID/socket registry, automatic
restart policy or orphan reconciliation. EOF stops the CLI; malformed stdin JSON
is parsed outside its action handler and can terminate the session. Worker stdout
and stderr go to `DEVNULL`; gateway access logging is disabled. These are code
findings, not new crash experiments. A hardened service boundary is required.

**B3 — rollback is not disaster recovery.** `Manager.state` validates **both**
active and rollback bundles. `activate`, `rollback` and startup recovery call it.
Consequently, a corrupt/missing active bundle, corrupt rollback bundle or malformed
control record can block normal rollback and fresh gateway startup. Existing
pinned requests to an intact bundle may still work in a running gateway, but this
is not a restart plan. Missing `active.json` instead returns `None`, indistinguishable
from a fresh store to initial activation: operators must not reset an established
store with generation 0. A tested offline restore procedure is required.

**B4 — reselecting the active release can lose the previous rollback reference.**
`activate` always sets `rollback` to the former active reference, even when the
requested release is already active. Such a command changes the previous target
to the same release. This follows directly from code; it was not newly injected
in this audit. Never reissue an activation blindly after an uncertain result.
A rehearsal must test retry/idempotency policy and preserve an independent known-
good reference. Retained files alone are not a usable rollback procedure.

**B5 — a file lock is not gateway leadership.** Concurrent writers are serialized
and stale generations rejected in tests. Multiple `serve` processes can nevertheless
have different worker maps and ports; an activation by one does not start the new
worker in another. The other can return 503 on the new default. Require one owning
supervisor/gateway until multi-process routing is explicitly designed and tested.

**B6 — audit and change approval are incomplete.** Staging events generally omit
timestamps/operator identity and are written directly to final `.json` names;
interruption may leave partial events. Some source-path/build prerequisite errors
occur before their audited try blocks. Audit writing can itself fail and mask the
original error. Action errors often record only exception class, and an audit
failure after selection can leave a committed release despite a failed command.
The selector and embedded transaction ID are authoritative. Phase 3C does not
require a signed/reviewer-bound difference approval; manual selection is the only
approval boundary. Operators must retain reviewed comparisons against the **active
release**, not only the original trusted CSV used by the Phase 2 comparator.

**B7 — old-client availability has a restart limit.** After three or more releases,
a retained old/legacy release may be neither active nor rollback. Startup will not
start its worker automatically; explicit `restart` is required. In addition, CLI
startup validates every release directory while producing its inventory, so a
corrupt unused release can abort that startup. Define and test the supported old-tab
window and all required worker recovery, including legacy baseline routes.

**B8 — public ingress and capacity are not qualified.** Development proxy settings
are not production proxy settings. No TLS/authentication/edge request limits or
production route configuration is provided. Gateway client-body reading has no
explicit read deadline, and its upstream socket timeout is 10 seconds versus the
backend's 22-second planning deadline and browser's 25 seconds. Thread-per-request,
per-process global rate limits and retained worker memory need a measured capacity
budget. Mock mode reduces cost risk, not the need for controlled ingress.

## Readiness verdicts

PASS is scoped to the evidence stated; BLOCKED means a prerequisite is missing or
inadequate; NOT TESTED means the required target-environment evidence does not exist.

| Criterion | Verdict | Evidence / required closure |
| --- | --- | --- |
| Deterministic local cleaning and observation preservation | PASS | Current tests; Phase 1 actual CSV equivalence |
| Bounded official acquisition and rejection handling | PASS | Current fixture/mocked tests; Phase 2 recorded live receipt |
| Source currently available/latest on deployment host | NOT TESTED | No network access in this audit; reverify during authorized acquisition |
| Explicit preparation/build/activation separation | PASS | Code and current staging tests |
| Versioned frontend/API/data/sample consistency | PASS | Current isolated HTTP tests; prior Phase 3C full-data browser rehearsal |
| Caught exceptions and process SIGKILL around selector | PASS | Current 724 fault subcases; not power-loss evidence |
| Ordinary backend failure and healthy-target rollback | PASS | Current isolated tests |
| Concurrent writer generation control | PASS | Current forked-writer tests, scoped to one local store |
| Single production supervisor and worker ownership | BLOCKED | B2/B5; no deployment service configuration |
| Durable release storage and immutable runtime/toolchain | BLOCKED | B1; temporary roots and checkout dependencies |
| Recovery from corrupt/missing selector or bundle | BLOCKED | B3; no tested offline disaster recovery command/runbook implementation |
| Retry/idempotency without losing rollback target | BLOCKED | B4; require a rehearsed policy/fix before operation |
| Old tabs and legacy baseline across full supervisor restart | BLOCKED | B7; only two referenced workers recover automatically |
| Prevent accidental accepted-release cleanup | PASS | Code refuses deletion; current tests |
| Storage capacity, backup and retention operations | BLOCKED | No capacity gate, verified backup or restore drill |
| Monitoring, failure diagnostics and operator alerting | BLOCKED | B6; logs suppressed, alerts absent |
| Real DNS/TLS/proxy/cache/origin deployment behavior | NOT TESTED | Needs selected host/ingress and actual browser checks |
| Machine power loss, reboot and filesystem guarantees | NOT TESTED | fsync/SIGKILL tests are insufficient |
| Load, latency, memory and timeout alignment | NOT TESTED | No production workload/capacity evidence |
| Approved privacy/access/source-reuse policy | BLOCKED | Private raw/notes exist; source terms were unresolved in original discovery |
| Current tests, typecheck, production build | PASS | 120 tests and checks rerun during this audit |
| Controlled production deployment overall | BLOCKED | Operational prerequisites above remain open |

## Deployment prerequisites and configuration

Before any production release window, an owner must approve and record:

1. **Host and storage:** intended OS, local filesystem, mount and persistence
   semantics, service user and private permissions, durable release/control/backup
   locations, free-space and memory reserve. No OS temporary root as production
   storage; no untested network filesystem or multi-host writer.
2. **Runtime and toolchain:** reproducible Python/runtime and exact dependencies,
   pandas 3.0.6 for compatibility, Node/npm lockfile build environment, system curl
   and working TLS trust. Archive adapter, aggregator and manager versions needed
   to validate/restore each generation. Validate installs in a clean environment.
3. **Service management:** fixed internal gateway endpoint, owned worker sockets,
   startup readiness, restart/backoff/drain policy, single-controller enforcement,
   stdout/stderr capture, and known behavior on EOF, crash, reboot and upgrades.
4. **Ingress:** same-origin HTTPS; static and API release prefixes preserved;
   `/releases/R/api/*` goes only to R; private paths never served; no fallback to
   current when R fails. Define cache headers/keys, root redirect behavior and
   legacy baseline mapping. Bind workers privately. Test request size, read,
   upstream and browser timeouts as one chain.
5. **Configuration:** keep `ASSISTANT_PROVIDER=mock`; no API key required. Staging
   launcher already forces mock and clears model/key variables. Build with the
   release-specific `--base /releases/R/` and
   `VITE_API_BASE_URL=/releases/R/api`. Never use secret `VITE_` values. If using
   separate origins later, explicit CORS is required but is not authentication.
6. **Ownership and acceptance:** named operator, rollback authority, incident
   contact, freshness policy, support window for old clients, documented difference
   approval, backup retention, recovery objectives and rehearsal exit criteria.
   Leave scheduling and live-provider enablement outside this deployment scope.

The retained Phase 3C store was read-only inspected at generation 3: active A,
rollback B, transaction `4439bbcded8d4b88a2942cbc44d4fc16`. It remains staging,
not a production pointer. Logical file sizes measured here were **3,225,998,262
bytes** for the whole store, **818,988,056** for A and **818,999,054** for B.
These are logical sizes, not allocated storage, peak build usage or RAM measurements.
Preparation copies, future retained generations, backups and temporary build space
require additional capacity. The code reads large files into memory; do not infer
a production budget from input size alone.

## Manual deployment and rollback runbook

**Required future runbook, not executed here and not a production-ready command
sequence today.** Resolve the BLOCKED prerequisites first. Current staging command
syntax is in [STAGING.md](release_lab/STAGING.md); do not remove its safety guards
or run `scripts/aggregate.py` to bypass the release boundary.

### Before the release window

1. Confirm the approved environment, operator, immutable runtime/toolchain and
   backup location. Obtain a restore-tested backup of active, rollback and legacy
   dependencies plus control state. Freeze concurrent operational changes.
2. Record the current generation, transaction, active/rollback release IDs,
   manifest/snapshot hashes and baseline numerical responses. Confirm target differs
   from active and rollback remains usable. Check all required old-version workers.
3. Acquire input in a new private directory using the reviewed source. Require a
   complete successful acquisition receipt or explicitly approved local-source
   provenance. Retain source timestamp/HTTP metadata and content hashes.
4. Prepare and build separately. Review schema, period/coverage, nulls, duplicates,
   record counts, closure/status changes, exact medians and sample counts against
   the current accepted release. Do not edit historical totals to make it pass.
   Record reviewer/decision externally until a binding approval record exists.
5. Run tests/typecheck/build and full bundle validation. Confirm no selector changed.
   Start candidate worker privately and check its release/manifest and snapshot
   identities, mode, numerical answers and relevant document evidence.
6. Check rollback worker readiness, disk/memory reserve, monitoring and backup
   success. Abort on any missing prerequisite; keep the current release selected.

### Selection and verification

7. Issue **one explicit activation** with the observed generation through the
   approved controller. Current staging protocol shape is
   `{"action":"activate","release":"CANDIDATE","generation":CURRENT}`;
   this is documentation, not an instruction to run it against current stores.
8. Read authoritative control state and correlate its transaction with the receipt.
   A timeout/error does not prove no commit. Do not retry with a new generation
   until state is inspected, and do not activate an already-active target.
9. Through the actual ingress, check root redirect and cache policy, HTML/assets and
   delayed chunks, snapshot ID and exact samples, release health, numeric result
   and sample count, methodology evidence, a mismatched request rejection, and
   old/new tabs concurrently. Confirm mock labeling and no private-file exposure.
10. Observe the agreed monitoring window; save acceptance evidence and take a
    post-commit backup. Keep old releases and required workers available. Do not
    clean up merely because the new root page loads.

### Ordinary rollback (intact control and bundles)

1. Record the failure and inspect current generation/target; do not infer state from
   the failed activation command. Verify the retained rollback manifest, runtime,
   numerical health and supporting artifacts.
2. Use the approved explicit rollback with the **current** generation. It creates a
   new activation transaction; it does not undo files or force old tabs to move.
3. Verify control and receipt, root/new-tab selection, old/new pinned API behavior,
   metrics and evidence. Unhealthy old pinned workers may still return 503 until
   restarted. Retain both bundles and the incident evidence; take a backup.
4. If control validation or a bundle hash fails, stop this procedure and use offline
   disaster recovery below. Do not weaken validation or rewrite checksums.

## Monitoring and alerting requirements

No alerts are configured by this phase. The following are required operator checks
and future monitoring requirements; they must never trigger automatic promotion.

| Condition | Existing evidence to inspect | Required alert/action |
| --- | --- | --- |
| Download failed or interrupted | Exit status; `download-report.json` status/error/requests/failures; `.part` files or absent receipt | Alert on failure of an attempted refresh; absence/invalid JSON means incomplete, not success; retry manually into a new directory |
| Invalid dataset | Adapter status/rejections and line/field reasons; quality validation; preparation failure event | Stop candidate processing, retain private evidence, notify data owner; active release must stay unchanged |
| Build/manifest/readiness failure | CLI stderr/exit, bundle event when available, hashes, worker health | Block activation; collect original error because some early failures have no event |
| Failed/uncertain activation | `active.json` generation/transaction, matching transaction receipt, manual action output | Immediate operator review; distinguish unchanged, committed-unacknowledged and corrupt state before any retry |
| Unavailable/mismatched serving | Root and versioned health; 409/503/5xx; worker release/manifest identity; numerical probe | Any integrity mismatch stops rollout; repeated availability failures page the owning operator under an agreed threshold |
| Rollback | New transaction whose active reference is the approved older target; manual-rollback event | Notify operator, link incident and before/after generations; verify old tabs and back up recovered state |
| Stale data | Acquisition UTC timestamps and source extract labels; active release's source receipt and activation time | Use an agreed freshness budget; warn without fetching or promoting automatically |
| Capacity/runtime drift | Free bytes/inodes, peak memory, process/socket inventory, runtime fingerprint failures | Refuse new work below measured peak-plus-reserve; investigate drift, do not delete protected releases |
| Lost diagnostics/backup | Missing/truncated receipts, disabled logs, backup age and restore drill result | Treat monitoring/backup loss as a release blocker |

Health alone verifies mode and snapshot ID, not the full application's readiness.
Use a count, exact median with valid denominator and document-evidence check, plus
static assets and old-client routing. Budget probes against the backend's global
60 requests/minute per worker and four-request concurrency; aggressive probes can
cause their own 429s. Root, API health and probe results need external collection
because this gateway suppresses access logs and worker output.

Record separately last attempted check, last successful download, source extract,
validation, active-release activation and last successful rollback. Do not call an
old source fresh because it was rebuilt today. The data covers creation year 2025;
closure updates can be much later. Source timezones and cadence remain as documented
limitations. Agree freshness, availability, backup-age and capacity thresholds
before rehearsal; there is currently no automatic stale-data display or alert.

## Backup and failure recovery

**Required backup scope:** complete active, rollback, legacy and supported old
release directories with manifests, private raw/cleaned inputs, acquisition and
validation reports, public builds, backend/docs; `LAB_ONLY`/store identity, complete
control record and event history; release-management/ingestion code and exact runtime
needed to validate/restart them. Store private source backups with restricted access
and encryption as appropriate to the chosen storage. Keep at least one independent
failure-domain copy. A copied snapshot JSON or a list of hashes is not a backup.

Back up under a consistent control view: quiesce writers or acquire the same
operational lock, record the generation, copy the referenced immutable dependencies
and control/audit state, then verify the generation and backup checksums. Do not
back up a `.part` artifact as a completed candidate. Do not restore onto or edit the
only surviving release. Recovery-point and recovery-time objectives must be agreed
and measured; none are currently demonstrated.

| Failure | Recovery expectation and current limitation |
| --- | --- |
| Candidate download/validation/build fails | Leave selector alone; preserve original evidence; repeat only in a new directory after diagnosis |
| Worker fails but artifacts are valid | Restart the **same** physical release/runtime; return unavailable while it is down; never route to another release to hide the failure |
| Gateway exits, state intact | Approved supervisor restarts it and restores every supported worker mapping; lab CLI restores only active/rollback automatically; inspect owned processes/sockets for orphans, never kill by an unverified broad pattern |
| Activation response/audit receipt missing | Read control state first; validate selected dependencies. Current recovery can recreate the current transaction receipt if state and workers are valid; absence of a receipt does not authorize reactivation |
| Corrupt or missing control reference | Freeze writers, preserve incident evidence and remove public entry traffic. Determine the last acknowledged generation from verified backups/receipts, not filenames or newest directory. Restore a complete matching store to a separate location and verify offline before reconnecting |
| Corrupt active or rollback bundle | Normal rollback/startup may fail because both are validated. Restore exact known-good bytes and matching control state from backup to a separate recovery store. Never patch the manifest to accept corrupt bytes |
| Lost activation tool/runtime | Restore the retained matching toolchain/runtime; current path-bound runtime and temporary-root guards constrain relocation. Rehearse that restoration before depending on it |
| No verified complete backup/receipt | Stay unavailable or maintain an already verified separate deployment under operator control; do not guess which candidate was accepted |

Offline restoration is a **deployment requirement, not an implemented break-glass
command**. No restore, pointer editing, backup copying or supervisor kill was
performed in this audit. Because lab stores are restricted to the current OS temp
location and runtime fingerprints can be path-sensitive, a production recovery
location/process must be engineered and rehearsed rather than invented in an
incident. Merely deleting `active.json` to make generation 0 work is not recovery.

## Separate rehearsal: scope and exit criteria

Isolated tests can establish parsing/quality contracts, exact metric calculations,
manifest binding, stale-generation rejection, controlled process interruptions,
ordinary rollback and deterministic old/new routing. Current tests already provide
much of that evidence. Additional isolated cases should cover same-release retry,
three-plus retained releases and legacy-worker restart, malformed control input,
failed audit storage, corrupt active versus corrupt rollback dependencies and
multi-controller ownership. These new cases were identified by inspection, not
silently counted as passing tests.

The intended deployment environment must establish persistent storage and lock/
rename behavior, reboot/power-loss assumptions, clean-host runtime restoration,
gateway crash/orphan reconciliation, real TLS/proxy/cache/origin handling, browser
old-tab behavior through that ingress, private-file isolation, capacity/timeout
behavior and backup restoration with measured recovery objectives. No abstract
model or localhost test substitutes for those checks.

A separately authorized rehearsal should use a non-public endpoint, fresh durable
rehearsal storage and copies of approved artifacts; keep trusted production paths
out of scope. Capture named operator approval, configuration/runtime identities,
complete logs, manifest/transaction IDs, before/after metrics and restore evidence.
Require all BLOCKED prerequisites closed, host-specific tests completed (or an
explicitly accepted bounded risk with a tested recovery plan), and a separate
production go/no-go decision. **Do not proceed directly to production from the
current PASS results.**
