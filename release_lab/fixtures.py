"""Build synthetic bundles from the existing test fixture and application code only."""
import csv
import io
import os
from pathlib import Path
import subprocess
import tempfile
from .manager import PROJECT, digest, encoded, identifier
from scripts.aggregate import build_snapshot


def bundle(release, changed=False, real_frontend=False):
    identifier(release)
    reader = csv.DictReader((PROJECT / 'tests/fixtures/requests.csv').read_text().splitlines())
    rows = list(reader)
    if changed:
        rows[5]['Closed Date'] = '2025-03-04 00:00:00'
        rows[5]['Status'] = 'Service Completed'
    stream = io.StringIO(newline='')
    writer = csv.DictWriter(stream, fieldnames=reader.fieldnames)
    writer.writeheader(); writer.writerows(rows)
    data = stream.getvalue().encode()
    with tempfile.TemporaryDirectory(prefix='release-fixture-') as temp:
        root = Path(temp); source = root / 'fixture.csv'; source.write_bytes(data)
        snapshot = build_snapshot(source)
        sid = snapshot['meta']['snapshotId']
        files = {'private/fixture.csv': data,
                 'private/validation.json': encoded({'syntheticOnly': True, 'passed': True, 'csvHash': digest(data), 'snapshotId': sid}),
                 'private/review.json': encoded({'fixtureOnly': True, 'closureAdded': int(changed), 'caseUpsert': False}),
                 'app/src/data/summary.json': encoded(snapshot['meta']),
                 'app/public/data/analytics.json': encoded(snapshot),
                 f'app/public/data/snapshots/{sid}.json': encoded(snapshot),
                 'app/README.md': (PROJECT / 'README.md').read_bytes(),
                 'app/backend/docs/data-definitions.md': (PROJECT / 'backend/docs/data-definitions.md').read_bytes(),
                 'app/backend/requirements.txt': (PROJECT / 'backend/requirements.txt').read_bytes()}
        for path in (PROJECT / 'backend/app').glob('*.py'):
            files['app/backend/app/' + path.name] = path.read_bytes()
        if real_frontend:
            # Isolated Vite build: never copy the real summary or public analytics.
            import shutil
            shutil.copytree(PROJECT / 'src', root / 'src')
            (root / 'src/data/summary.json').write_bytes(files['app/src/data/summary.json'])
            for name in ('index.html', 'vite.config.ts', 'package.json', 'package-lock.json'):
                shutil.copyfile(PROJECT / name, root / name)
            (root / 'node_modules').symlink_to(PROJECT / 'node_modules', target_is_directory=True)
            env = {**os.environ, 'VITE_API_BASE_URL': f'/releases/{release}/api'}
            subprocess.run([str(PROJECT / 'node_modules/.bin/vite'), 'build', '--base', f'/releases/{release}/'],
                           cwd=root, env=env, check=True, capture_output=True)
            for path in (root / 'dist').rglob('*'):
                if path.is_file():
                    files['app/dist/' + str(path.relative_to(root / 'dist'))] = path.read_bytes()
            files['app/dist/favicon.svg'] = (PROJECT / 'public/favicon.svg').read_bytes()
        else:
            files['app/dist/index.html'] = f'<script src="/releases/{release}/assets/main.js"></script>'.encode()
            files['app/dist/assets/main.js'] = encoded({'snapshotId': sid, 'api': f'/releases/{release}/api'})
        for name in ['analytics.json', f'snapshots/{sid}.json']:
            files['app/dist/data/' + name] = encoded(snapshot)
        # Runtime identity of the fixed local test environment, checked at startup.
        from .runtime import runtime_identity
        files['runtime.json'] = encoded(runtime_identity())
        return files
