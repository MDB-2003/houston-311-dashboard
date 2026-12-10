# Phase 3A — complete-release architecture

2026-10-22. **Design only; activation remains unimplemented and unproven on a
deployment host.** No publisher was implemented or run for this design, no staged
official export was promoted, and no application code or behavior was changed.
Existing tests exercise the existing publisher on temporary fixtures only.

Evidence labels: **Verified** means inspected local code or a check actually run
below. **Proposed** means a future contract, not an existing capability.
**Unverified** means deployment evidence or a test is still required.

## 1. Current readers and identities

**Verified:** inspected `INGESTION_DESIGN.md`, `INGESTION_PHASE3_REPORT.md`,
`scripts/aggregate.py`, `src/data/analytics.ts`, `src/services/assistant.ts`,
`src/App.tsx`, `vite.config.ts`, and backend analytics, main, models and retrieval.

| Artifact / reader | Identity and lifetime | Current protection / gap |
| --- | --- | --- |
| Cleaned CSV → `build_snapshot` | SHA-256 of bytes parsed; source basename also enters metadata | Pure generation; creation year enforced; no publication receipt required |
| Snapshot | `snapshotId` hashes canonical `{meta, rows}` before adding that ID | Includes dimensions, counts, exact samples and provenance; not an entire application release ID |
| `src/data/summary.json` | Compiled into JS; fixed for the life of that build | No runtime summary fetch; rebuilding changes the bundled version |
| Frontend snapshot load | `BASE_URL + data/snapshots/<bundled ID>.json` | Checks ID and row structure; does not independently recompute the content hash or compare all metadata with summary |
| `public/data/analytics.json` | Mutable compatibility alias | Current dashboard does not request it; independent callers have no cross-request version pin |
| Exact resolution samples | Cube row index 15, inside the snapshot identity | Both dashboard and API filter rows then median individual samples; no separate sample file or histogram estimate |
| FastAPI `Analytics.load` | Reads summary then immutable snapshot, verifies metadata equality and canonical hash | Startup-only `app.state.data`; existing process does not follow file changes |
| API health and requests | Health returns snapshot ID; frontend includes ID in POST and checks replies | Backend rejects supplied mismatched ID with 409; ID is optional for other API clients |
| Assistant endpoint | Browser build uses `VITE_API_BASE_URL` or `/api` | Default dev proxy has one fixed backend; health request itself carries no snapshot selector |
| Methodology evidence | `DocumentIndex` loads backend definitions and selected README sections at startup | Must pin documents and code as well as data; matching snapshot IDs alone cannot detect mismatched documentation |

Resolution remains naive closure minus creation time, with missing/invalid and
negative pairs excluded and zero retained. The full-year summary median and
filtered medians must derive from the same snapshot. Preserve legacy serialization
and duplicate policy; do not change metrics or historical reconciliation constants.

## 2. Failure analysis

**Verified from code; interruption outcome also recorded in Phase 3:**

1. The existing publisher replaces version, alias and summary separately. Abrupt
   exit between replacements bypasses exception rollback. Old pinned snapshots
   protect old dashboard builds, but aliases and summaries can disagree.
2. A caught failure restores backups only if recovery writes succeed. No journal
   coordinates CSV, frontend build, backend process and snapshots. Concurrent
   publishers could interleave writes and restore each other's outputs.
3. A new summary does not update an old compiled frontend or cached backend.
   Rebuilding or restarting only one side creates 409s; restarting workers at
   different times can mix old/new processes behind a single unversioned API.
4. Backend startup reads multiple files. A retained immutable snapshot makes an
   old-summary read valid, but deletion, in-place mutation, or concurrent rollback
   can make startup fail. Documentation loading is another independent read.
5. An old tab can fetch a lazy JS chunk or issue an assistant request long after
   activation. Keeping JSON alone does not retain its chunks or matching API.
6. Cached HTML/redirects, a service worker introduced later, CDN keys that omit
   release prefixes, or proxy fallback to “current” can defeat version selection.
   The current repository has no configured CDN consistency contract.
7. Mutable symlinks resolved separately for each file or process are insufficient.
   A request begun before a switch can resolve later paths through a new target.
8. The browser checks claimed snapshot ID, not cryptographic content identity.
   Overwriting content beneath a retained ID can evade its check; release
   validation and write protection must prevent this. Privileged tampering is
   outside a crash-consistency guarantee.

## 3. Proposed immutable bundle

Use an opaque unique `releaseId` allocated **before** the frontend build, distinct
from `snapshotId`. This avoids a circular hash when release URLs appear in JS.
Seal the bundle with a separate manifest hash; never reuse a release ID, even if
the data snapshot is unchanged but code/documents differ.

```text
deployment/                         # outside the existing working tree
  control/active.json               # one authoritative activation record
  control/activation.lock
  control/events/                   # audit receipts, not a second active pointer
  staging/<runId>/                  # inaccessible to public routing
  releases/<releaseId>/             # immutable after validation
    manifest.json                  # release + snapshot IDs, file hashes, schemas
    private/raw.txt                 # or immutable content-addressed reference
    private/cleaned.csv
    private/download-report.json
    private/validation.json
    private/change-review.json
    app/src/data/summary.json
    app/public/data/snapshots/<snapshotId>.json
    app/public/data/analytics.json   # equals the above within THIS release
    app/backend/app/...
    app/backend/docs/data-definitions.md
    app/README.md
    app/dist/...                   # only this subtree is publicly served
    runtime-manifest.json           # interpreter/dependencies and launch contract
```

**Proposed:** hash every dependent artifact, including built HTML/JS/CSS, public
snapshot copies, summary, backend code, retrieval documents, validation reports,
lockfiles and runtime identity. Bind source URL/hash, adapter version, period,
counts, before/after metrics, reviewed differences and exact sample reconciliation
to the manifest. Recheck all referenced hashes before readiness. Protect shared
raw blobs from cleanup while any retained release references them. Exclude secrets,
`.env`, source notes and private manifests from public routes and build inputs.
Use an isolated pinned runtime, or a retained immutable shared runtime addressed
by its manifest; no editable dependency environment shared across releases.

Generate and validate all artifacts privately. A validation receipt must identify
the actual bytes and policy, not merely contain a success flag. Phase 2's
`VALIDATED_WITH_DIFFERENCES` requires explicit change review, not forced equality.
The 19 new closures and 17 Routed → Service Completed transitions belong in that
review. Replace the full annual cohort; preserve repeated observations and never
upsert by case number. Existing trusted manual files stay as baseline evidence;
future runtime readers use release-specific paths, not synchronized copies into
those legacy locations.

## 4. Single activation mechanism and consistent routing

**Proposed: one same-origin release gateway, immutable versioned routes, and one
activation record for new visits.** No cookie-based version selection: two tabs
can require different versions at once.

| Request | Resolution rule |
| --- | --- |
| `/` | Read active record once, then issue a temporary redirect to `/releases/R/`; `Cache-Control: no-store` |
| `/releases/R/` and its assets | Serve only R's validated `app/dist`, never fall back to active |
| `/releases/R/data/snapshots/S.json` | Serve R's immutable snapshot; reject unrelated paths |
| `/releases/R/data/analytics.json` | R's alias, permanently pinned to R |
| `/releases/R/api/health` and `/assistant` | Proxy to R's dedicated backend, stripping only the release API prefix |
| Missing, invalid or retired R | Explicit 404/410; never redirect API/data requests to a different release |

Build each future bundle with the existing Vite `--base /releases/R/` and
`VITE_API_BASE_URL=/releases/R/api` options. Hash navigation already preserves the
path. This requires deployment configuration, not a redesign or changed analytical
behavior. Verify all built URLs, including favicon and lazy chunks. External Google
fonts remain an availability dependency outside the data-consistency boundary.

Run each backend from the **physical** release directory with its own import root
and process identity. Existing `ROOT = Path(__file__).resolve().parents[2]` then
loads that release's summary, snapshot and documentation. Do not launch via an
editable checkout, mutable `current` import path, or inherited `PYTHONPATH` pointing
elsewhere. Set mock mode explicitly; no release `.env` or model keys. Verify mode
and snapshot through health, plus supervisor-side release/code identity: health
alone cannot distinguish two releases with the same snapshot but different code.
Use unique private sockets/ports and never recycle a live route to another release.

Neither frontend nor worker independently re-resolves “active.” Only the gateway's
entry redirect chooses it. Every dependent request carries R in its URL; the
worker's root is fixed to R. Snapshot checks remain in place. An optional API
snapshot field does not authorize routing to a different release: the URL selects
the worker; supplied mismatches still receive 409.

**Proposed activation protocol, not executable code:**

1. Prepare, validate and seal R, keeping the current release A untouched. Flush
   bundle files/directories according to the eventual host durability contract.
2. Register immutable R routes in the single gateway; start and health-check R's
   backend. Internal readiness must cover HTML, lazy assets, exact sample identity,
   a numerical API request and retrieved documentation. R can be addressable by
   its explicit URL before becoming the default; this is not an access-control
   boundary. No private files are exposed.
3. Acquire the single-writer control lock shared with retention. Recheck readiness,
   hashes and the expected prior generation; stale preparations must not overwrite
   a more recent activation. Hold A and R as retention roots.
4. Stage one activation record containing schema version, monotonically increasing
   generation, transaction ID, active R + manifest hash, rollback A + manifest
   hash, validation/review references and activation timestamp. Flush it; replace
   `control/active.json` on the same filesystem; flush its parent directory.
5. New root requests read that record once, using a complete old or new value if
   the host supplies the required replacement semantics. The replace is the
   proposed visibility point. Successful durable acknowledgement occurs only
   after the directory flush. These are distinct events.
6. Verify the visible record and routes, then write the audit receipt. The record
   embeds the transaction ID so restart can reconcile a missing receipt. Never
   infer commit success from a log line or exit code alone.

No independent frontend switch, backend “current” pointer or alias switch occurs.
The gateway is already able to serve both R and A before step 4. A gateway restart
must reconstruct retained release routes and verify active/rollback dependencies
before accepting entry requests. It must not serve a partial startup configuration.

**Atomicity status: UNVERIFIED.** Single-file replacement is the intended selector
boundary, not proof of crash durability, host-wide availability, or a multi-file
transaction. Directory sync, locking, rename behavior and power-loss recovery must
be tested on the chosen local filesystem. No NFS/object-store/multi-host guarantee
is proposed. If the host cannot support this boundary, stop implementation and
select a different deployment architecture; do not approximate it with file copies.

## 5. Concurrency, rollback and restarts

**Proposed invariants:**

- A successful page/API/data interaction is pinned to exactly one R and S.
- Requests acquire a release/process reference at admission and keep it through
  completion. Never re-resolve active after an await, retry, lazy load or stream.
- A request started before activation can finish on A after new visits select R.
  This is correct old-version service, not a mixed response. Existing tabs keep A.
- If A's worker dies, an in-flight request may fail with a sanitized unavailable
  response. Restart only A from A's verified root; do not retry against R. During
  restart, return 503. Consistency is favored over inventing availability.
- If R fails readiness before selection, A remains default. If failure occurs
  after selection, recovery inspects the authoritative record; do not label the
  transaction uncommitted just because its receipt is absent.
- Rollback is a new serialized activation of verified A with a new generation,
  not an in-place undo of R's artifacts. Health-check A first. Keep R for requests
  already pinned to it; unhealthy R may return 503 even after rollback. Rollback
  restores new-visit service, not guaranteed completion of every in-flight request.
- A backend restart never reads active. A gateway restart verifies control state
  and release manifests. Missing/corrupt state fails closed; an operator may
  explicitly recover from a verified retained release. Never select “newest” by
  directory timestamp or silently fall back after integrity failure.

For interruption after replace but before durable acknowledgement, recovery may
observe A or R under the intended filesystem model. Both must be complete and
retained. If state is missing or malformed, serve no new entry selection until
recovery. No promise that an unacknowledged activation survives power loss.

### Legacy builds

Existing already-open builds use unversioned `/api` and `/data/...`, so release
prefixing cannot retroactively change them. At first adoption retain a verified
baseline release and pin legacy `/api` (including health), legacy assets and
snapshots to it. Do not route that legacy API to active. Legacy health has no
snapshot ID selector, making POST-only dispatch insufficient. New entry visits
can then move to release-prefixed builds without breaking that baseline.
Older unknown legacy builds may still get the existing mismatch error. Inventory
actual deployed versions before migration; seamless support for every historical
unversioned client cannot be guaranteed. No legacy routing is changed in this task.

## 6. Retention and cleanup

**Proposed first implementation: no deletion of accepted releases.** Keep active,
rollback, legacy baseline, all release URLs that have been made public, their
backends/runtimes (restartable if not running), and referenced raw/candidate blobs.
If storage is insufficient, refuse preparation/activation rather than deleting a
rollback dependency. This is conservative and has an explicit growing storage cost.

Later, deletion requires a separately approved finite old-client support window.
Old tabs cannot reliably be enumerated and HTTP cache expiry does not expire a
running tab. Unlimited old-tab support and bounded retention are incompatible.
After retirement, return 410; never alias the old URL to active. Under the shared
control/retention lock, exclude active, rollback, baseline, pending transactions,
and admitted request/process references; re-read the generation before removal.
Drain workers, tombstone routes, then reclaim files only after all references have
released. A crash during cleanup must leave all protected roots intact. Shared
blobs need reference tracking. Failed private staging may be reclaimed after its
run is recorded and confirmed inactive, never by an unchecked age glob.

## 7. Failure-injection test matrix

All future tests below use synthetic releases A/B, distinct snapshot IDs, documents
and exact duration arrays, isolated temporary roots and mock providers. No official
staged candidate, trusted CSV or published path may be writable by the harness.
Instrument each boundary with barriers and subprocess termination; distinguish
caught exceptions, hard process exit, and real machine/power failures.

| Boundary / scenario | Required oracle | Status in this task |
| --- | --- | --- |
| Partial download/parse/clean or failed validation receipt | No selectable release; A unchanged | Existing adapter tests PASS; new release gate NOT TESTED |
| Missing/mutated file, stale receipt, modified docs or sample array | Hash/semantic gate rejects before registration | NOT TESTED for release bundle |
| Between every artifact write, build, seal and directory flush | Private incomplete bundle never selected | NOT TESTED |
| Backend start failure, wrong import root, wrong same-snapshot code | Readiness rejects wrong process identity | NOT TESTED |
| Route registration before/after readiness; missing lazy asset | A stays default; failed candidate not eligible | NOT TESTED |
| Before lock, stale generation, two competing activators | Serialized commit; stale writer rejected | NOT TESTED |
| During control temp write / before fsync / before replacement | A selected; partial control file ignored | NOT TESTED |
| Immediately after replacement / before directory fsync | Complete A or B after recovery, never hybrid; uncertain acknowledgement recorded | NOT TESTED |
| After directory fsync / before audit receipt / after receipt | Selected transaction recovered from control record; no duplicate activation | NOT TESTED |
| A request spans activation and rollback | Same release throughout, or explicit failure | Abstract model PASS; real HTTP NOT TESTED |
| Cached old JS/HTML, delayed chunks, two tabs A/B | Each tab loads its own assets/data/API/docs | NOT TESTED in browser |
| Worker caches A while default becomes B | A route remains A; B route only B | Abstract model PASS; real processes NOT TESTED |
| Worker killed mid-request; restart after default changes | 503 during loss; same release/code after restart | Abstract model covers availability flag only; real restart NOT TESTED |
| Gateway restart at each commit boundary | Reconstruct complete version routes before admission | NOT TESTED |
| Explicit wrong snapshot ID; bad health; response version mismatch | 409/rejection, never fallback | Existing API/client tests PASS; gateway routing NOT TESTED |
| Same snapshot in different code/doc releases | Release ID keeps them separate despite matching health ID | NOT TESTED |
| Legacy unversioned health/POST and new pinned client concurrently | Legacy baseline and new release both consistent | NOT TESTED |
| Rollback backend unhealthy; interruption during rollback | No invalid target selected; acknowledged state recoverable | NOT TESTED |
| Concurrent cleanup/admission/activation; referenced shared blob | Protected release cannot be deleted; retired request 410 | NOT TESTED |
| Malicious path traversal, prefix stripping, proxy fallback/cache keys | Private paths blocked; explicit release never rewritten to active | NOT TESTED |
| Host power loss, full disk, fsync failure, filesystem corruption | Document actual persistence; fail closed if invariants unprovable | NOT TESTED |

Add golden fixtures for duplicate records versus repeated case numbers and for
status/closure changes. Validate full-cohort replacement, all cube sums, exact odd/
even medians including zero, missing/negative exclusion and evidence denominators.
Test historical comparison differences as reviewed changes, not fabricated matches.

## 8. Validation actually performed

**Verified:** an isolated in-memory protocol model enumerated 2,520 legal event
orders for activation, rollback, two tab lifetimes, and old-worker stop/restart.
There were 3,920 consistent modeled successful responses and 1,120 explicit
unavailable responses; none silently changed release. An unversioned API
counterexample was also detected. This checks the proposed pinning rule under
assumed selection semantics. It does **not** implement a publisher or test real
locks, filesystem replacement/durability, HTTP routing, process identity or caches.

Baseline commands from the project root:

```sh
npm test
npm run test:backend
npm run test:integration
npm run typecheck
npm run build -- --outDir "$AUDIT_DIR/build"
VITE_API_BASE_URL=/releases/fixture-r/api npm run build -- \
  --base /releases/fixture-r/ --outDir "$AUDIT_DIR/prefix-build"
```

`AUDIT_DIR` for this run:
`/private/var/folders/sy/z36qy6d96y13jc3w6tktg7k40000gn/T/city-signals-phase3a-qfjtlyxu`.
The protocol model and logs are there, outside the repository. This is temporary
evidence, not a permanent test suite or a release store.

Results: **98 existing tests PASS** (60 Python pipeline/ingestion, 20 Node
frontend, 16 backend, two real-HTTP mock integration). Typecheck and baseline
production build PASS. Integration used permitted loopback binding; no paid model
calls. The additional fixture-prefix build checks existing build configuration
without changing source or activating anything. Actual gateway/browser activation,
rollback and power-loss behavior remain **NOT TESTED**. No new application tests
or publisher code were added; the matrix is the future implementation gate.

The fixture-prefix build also **passed**. Inspection of its output confirmed the
release prefix in HTML asset and favicon URLs and compiled API/snapshot paths.
This is build-output verification, not a browser routing test. Before/after hashes
of 47 protected application, ingestion, test, published, existing build and trusted
data files matched; `verification.json` records these checks. Only this design
document was added to the repository. Existing `dist` was not overwritten.

## 9. Guarantees, deployment constraints and next sequence

**Conditional design guarantee:** if sealed bundles are immutable, version routes
never change identity, workers start from their specified physical roots, and
entry selection observes one complete control record, successful readers cannot
combine artifacts from different releases. Activation changes only new-visit
selection. Failure can reduce availability without returning another version's
answer. This is an architectural argument plus an abstract model, not a verified
production atomicity claim.

**Unavailable today:** coordinated activation, durable restart recovery, release
routing, multi-version backend supervision and retention management. The current
Vite development server and single backend proxy do not implement this design.
Strict simultaneous switchover of all existing clients is neither promised nor
necessary for consistent results. Source completeness, malicious administrator
changes, arbitrary hardware corruption and upstream export atomicity are outside
this contract. Multi-host linearizability would need a different coordination
mechanism; adding it is not part of this proposal.

**Unresolved before implementation:** deployment host and filesystem, durable sync
semantics, one gateway/supervisor technology, resource budget for retained workers,
reproducible runtime packaging, legacy versions actually in use, and future finite
retention policy. Proposed default scope is one local host/filesystem, same-origin
gateway, mock provider, manually initiated activation and no accepted-release
cleanup. No paid service, database or scheduler is required.

Recommended sequence:

1. Choose and test the local host's control-record durability and lock semantics
   using disposable fixtures. Stop if the required boundary cannot be established.
2. Implement isolated bundle validation and manifest contracts, with tamper and
   duplicate/status-change fixtures. Keep publication disabled.
3. Implement immutable version routing and physical-root backend supervision in a
   disposable harness. Test two real frontends, old tabs, restarts, documentation
   identity and wrong-version responses; retain existing validation checks.
4. Implement the control-record protocol and recovery only after those tests pass;
   execute every boundary in the matrix, including rollback and cleanup races.
5. Rehearse migration of the legacy baseline and dry-run release generation. Review
   the official candidate's changes separately. Only a later authorized phase may
   enable promotion. Scheduling remains out of scope.

**Decision:** a consistent version-pinned architecture can be specified without
pretending all readers switch simultaneously. Proceed only to isolated architecture
tests in a subsequent implementation task. Production activation remains blocked
until the host assumptions and real failure-injection gates above are proven.
