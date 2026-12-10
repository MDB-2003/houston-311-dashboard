# Isolated release lab (Phase 3B)

This is a **synthetic test harness, not a production publisher**. It has no ingestion
import, source URL, dataset argument, deployment directory argument, scheduler or
promotion command. `Manager.create()` allocates a marked OS temporary directory;
reopening requires that marker, the generated name and a location outside the
project/data tree. Symlinks are rejected. Bundle validation caps fixtures at 100
records. The only supplied builder uses the existing eight-row test fixture.

Components:

- `fixtures.py`: builds A and B from synthetic CSVs, preserving repeated case IDs;
  B adds a closure and changes one Routed observation to Service Completed. Copies
  backend code/docs and optionally builds the actual React frontend privately with
  release-specific Vite/API paths. Never copies production analytics into bundles.
- `manager.py`: verifies hashes and regenerates expected analytics from the fixture,
  seals versioned files read-only, serializes writers with flock, generation-checks
  activation, replaces one active record, syncs the control directory, writes an
  audit receipt, recovers missing receipts and rolls back through a new activation.
  Unknown acknowledgement after replacement must be resolved by `recover`, not by
  assuming failure means the pointer stayed old. Accepted releases cannot be deleted.
- `runtime.py`: starts independent mock FastAPI workers from physical release roots
  on unique private sockets. Numerical/median/document preflight is separate from
  health. Release+manifest response headers distinguish code/doc releases even when
  snapshot IDs match. The loopback gateway serves only release `dist` files and
  pinned APIs. It never falls back to active for old release requests. Legacy
  unversioned API/assets remain pinned to synthetic baseline A.
- `demo.py`: disposable stdin-controlled process for browser acceptance. Always
  creates fresh fixtures and removes its own lab on orderly exit. No input path
  can select real data. Do not deploy this HTTP server publicly.

## Tests

Run from the project root using the existing environments; no new package required
for the Python/HTTP tests:

```sh
npm test
npm run test:backend
npm run test:integration
npm run typecheck
npm run build -- --outDir /tmp/city-signals-phase3b-build
```

The new protocol suite is discovered by `npm test`; new real HTTP/worker tests by
`test:backend`. Local socket binding must be permitted. Backend tests build two
synthetic React releases with installed Vite; they do not use network services.
Fault tests fork short-lived child processes and intentionally SIGKILL them. All
mutations and teardown are inside freshly generated temporary lab directories.

Optional real browser acceptance (requires an existing Playwright installation and
browser, no install performed by these commands):

```sh
# Set to the installed package's index.mjs if not resolvable as 'playwright'.
PLAYWRIGHT_MODULE=/absolute/path/to/playwright/index.mjs \
  PLAYWRIGHT_CHANNEL=chrome node tests/release-browser.mjs
```

Omit `PLAYWRIGHT_CHANNEL` to use Playwright's installed default Chromium. The test
launches a fresh headless browser profile, blocks requests outside its loopback
origin, creates two tabs and tests delayed lazy loading, fixture answers, version
rejection, worker restart, rollback and pinned reload. No user browser state is used.

For interactive local inspection only:

```sh
backend/.venv/bin/python -m release_lab.demo
```

The first stdout JSON line gives a temporary URL and release identities. Send one
JSON command per stdin line: `{"action":"activate","release":"b"}`,
`{"action":"rollback"}`, `{"action":"stop","release":"a"}`,
`{"action":"restart","release":"a"}`, or `{"action":"exit"}`. This control
channel is not exposed over HTTP. EOF also closes the demo. Use orderly shutdown;
an abrupt demo supervisor kill can leave temporary files or worker processes and
is not a supported deployment supervisor.

## Scope of guarantees

The tested local protocol keeps complete bundles on either side of a selector
replacement and fails closed on inconsistent content or worker identity. New
visits select a release; existing tabs remain pinned. No all-client simultaneous
switch is promised. Backend absence returns 503; it never routes a request to a
newer dataset. Tests use a readiness stub for exhaustive filesystem injection and
actual subprocess preflight in HTTP/browser tests; these are distinct evidence.

Files are read-only and checked, not protected from their owner's deliberate chmod
or privileged mutation. The existing local Python binary, dependency code and
harness launcher are fingerprinted and checked at worker startup; this is **not a
self-contained immutable runtime distribution**. The runtime must remain unchanged
through a test. Standard-library/OS integrity and mutation of runtime dependencies
while workers are running are outside this lab's contract. Production runtime
packaging remains a deployment gate.

Tests exercise ordinary OSError, real writer SIGKILL, independent backend process
kill/restart and gateway object restart. They do not establish machine power-loss,
NFS, multi-host, CDN, hardware corruption or production supervisor recovery safety.
`fsync` calls succeeding on the local test filesystem do not prove power-loss
persistence; there is no macOS F_FULLFSYNC guarantee. All accepted releases are
retained, so disk use grows; no TTL/old-tab expiration policy is silently introduced.
No directory age cleanup or deletion fallback is provided.
