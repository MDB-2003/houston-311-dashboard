"""Single-host release protocol, deliberately restricted to disposable lab roots.

Accepted bundles are never deleted. Hooks expose every mutation boundary to tests.
No CLI takes a source dataset, deployment path, or official ingestion candidate.
"""
import contextlib
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import threading
import uuid

PROJECT = Path(__file__).resolve().parents[1]
MARKER = 'CITY_SIGNALS_SYNTHETIC_RELEASE_LAB_V1'


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':')).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r'[a-z0-9_-]{1,64}', value):
        raise ValueError('Invalid release identifier')
    return value


def blob(value):
    return value.read_bytes() if isinstance(value, Path) else value


class Manager:
    root_prefix = 'city-signals-release-lab-'
    marker = MARKER
    manifest_flag = 'syntheticOnly'
    csv_name = 'private/fixture.csv'
    record_limit = 100

    @classmethod
    def create(cls):
        root = Path(tempfile.mkdtemp(prefix=cls.root_prefix)).resolve()
        (root / 'LAB_ONLY').write_text(cls.marker)
        for name in ('control', 'staging', 'releases', 'runtime'):
            (root / name).mkdir()
        (root / 'control/events').mkdir()
        return cls(root)

    def __init__(self, root, hook=None):
        original = Path(root)
        self.root = original.resolve()
        temp = Path(tempfile.gettempdir()).resolve()
        if (original.is_symlink() or not self.root.is_relative_to(temp)
            or self.root.is_relative_to(PROJECT.parent)
            or not self.root.name.startswith(self.root_prefix)
            or (self.root / 'LAB_ONLY').read_text() != self.marker):
            raise ValueError('Only generated temporary lab roots are supported')
        if any(p.is_symlink() for p in self.root.rglob('*')):
            raise ValueError('Lab symlinks are forbidden')
        self.hook = hook or (lambda point: None)
        self.mutex = threading.RLock()

    @contextlib.contextmanager
    def lock(self):
        # flock is cross-process; RLock also serializes threads in this instance.
        with self.mutex, (self.root / 'control/lock').open('a') as handle:
            self.hook('lock.before')
            fcntl.flock(handle, fcntl.LOCK_EX)
            try:
                self.hook('lock.after')
                yield
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)

    def write(self, path, data, label):
        self.hook(label + '.open.before')
        with path.open('xb') as handle:
            self.hook(label + '.open.after')
            # Deliberately expose a partial write boundary.
            middle = len(data) // 2
            handle.write(data[:middle]); handle.flush()
            self.hook(label + '.partial')
            handle.write(data[middle:]); handle.flush()
            self.hook(label + '.write.after')
            self.hook(label + '.fsync.before')
            os.fsync(handle.fileno())
            self.hook(label + '.fsync.after')

    def dirsync(self, path, label):
        self.hook(label + '.before')
        sync_dir(path)
        self.hook(label + '.after')

    def seal(self, release, files):
        """Install an internally generated synthetic bundle; never select it."""
        identifier(release)
        with self.lock():
            destination = self.root / 'releases' / release
            if destination.exists():
                raise ValueError('Release IDs cannot be reused')
            stage = self.root / 'staging' / uuid.uuid4().hex
            self.hook('stage.mkdir.before'); stage.mkdir(); self.hook('stage.mkdir.after')
            for index, (name, data) in enumerate(sorted(files.items())):
                relative = Path(name)
                if relative.is_absolute() or '..' in relative.parts or name == 'manifest.json':
                    raise ValueError('Invalid bundle path')
                path = stage / relative
                self.hook(f'file.{index}.mkdir.before')
                path.parent.mkdir(parents=True, exist_ok=True)
                self.hook(f'file.{index}.mkdir.after')
                self.write(path, blob(data), f'file.{index}')
            manifest = {'schema': 1, 'releaseId': release, self.manifest_flag: True,
                        'files': {name: digest(blob(data)) for name, data in sorted(files.items())}}
            self.write(stage / 'manifest.json', encoded(manifest), 'manifest')
            self.hook('seal.validate.before'); self.validate_tree(stage, release)
            self.hook('seal.validate.after')
            for index, path in enumerate(sorted(stage.rglob('*'), reverse=True)):
                self.hook(f'seal.chmod.{index}.before')
                path.chmod(0o555 if path.is_dir() else 0o444)
                self.hook(f'seal.chmod.{index}.after')
                if path.is_dir():
                    self.dirsync(path, f'seal.dir.{index}')
            self.dirsync(stage, 'seal.root.sync')
            self.hook('seal.rename.before'); os.rename(stage, destination)
            self.hook('seal.rename.after')
            self.hook('seal.root.chmod.before')
            destination.chmod(0o555)
            self.hook('seal.root.chmod.after')
            self.dirsync(destination.parent, 'seal.parent.sync')
            return self.validate(release)

    def validate_tree(self, tree, release):
        if tree.is_symlink() or any(p.is_symlink() for p in tree.rglob('*')):
            raise ValueError('Symlink in release')
        manifest = json.loads((tree / 'manifest.json').read_bytes())
        if (manifest.get('schema') != 1 or manifest.get('releaseId') != release
            or manifest.get(self.manifest_flag) is not True):
            raise ValueError('Invalid manifest')
        actual = {str(p.relative_to(tree)): digest(p.read_bytes()) for p in tree.rglob('*')
                  if p.is_file() and p != tree / 'manifest.json'}
        if actual != manifest['files']:
            raise ValueError('Release content mismatch')
        from scripts.aggregate import build_snapshot
        receipt = json.loads((tree / 'private/validation.json').read_bytes())
        csv_path = tree / self.csv_name
        snapshot = build_snapshot(csv_path)
        if self.record_limit is not None and snapshot['meta']['records'] > self.record_limit:
            raise ValueError('Only small synthetic lab fixtures are supported')
        sid = snapshot['meta']['snapshotId']
        summary = json.loads((tree / 'app/src/data/summary.json').read_bytes())
        self.validate_receipt(tree, receipt, snapshot)
        if summary != snapshot['meta']:
            raise ValueError('Summary differs from candidate calculations')
        for name in [f'app/public/data/snapshots/{sid}.json', 'app/public/data/analytics.json',
                     f'app/dist/data/snapshots/{sid}.json', 'app/dist/data/analytics.json']:
            if json.loads((tree / name).read_bytes()) != snapshot:
                raise ValueError('Snapshot or resolution samples differ')
        prefix = f'/releases/{release}/'
        html = (tree / 'app/dist/index.html').read_text()
        if prefix not in html or not (tree / 'app/backend/app/main.py').exists():
            raise ValueError('Missing versioned frontend/backend')
        for asset in re.findall(r'(?:src|href)="(/releases/[^"]+)"', html):
            if not asset.startswith(prefix) or 'app/dist/' + asset[len(prefix):] not in manifest['files']:
                raise ValueError('Missing or cross-release HTML asset')
        # Validate Vite's local static/dynamic chunk and preload references.
        for name in manifest['files']:
            if name.startswith('app/dist/assets/') and name.endswith('.js'):
                source = (tree / name).read_text()
                for link in re.findall(r"[\"']((?:\./|assets/)[^\"']+\.(?:js|css))[\"']", source):
                    linked = str(Path(name).parent / link) if link.startswith('./') else 'app/dist/' + link
                    if linked not in manifest['files']:
                        raise ValueError('Missing frontend dependency')
        return {'releaseId': release, 'manifestHash': digest((tree / 'manifest.json').read_bytes()), 'snapshotId': sid}

    def validate_receipt(self, tree, receipt, snapshot):
        if receipt != {'syntheticOnly': True, 'passed': True,
                       'csvHash': digest((tree / self.csv_name).read_bytes()),
                       'snapshotId': snapshot['meta']['snapshotId']}:
            raise ValueError('Invalid validation receipt')

    def validate(self, release):
        return self.validate_tree(self.root / 'releases' / identifier(release), release)

    def state(self):
        path = self.root / 'control/active.json'
        if not path.exists():
            return None
        value = json.loads(path.read_bytes())
        if value.get('schema') != 1 or type(value.get('generation')) is not int or value['generation'] < 1:
            raise ValueError('Invalid activation record')
        identifier(value['transaction'])
        for key in ('active', 'rollback'):
            if value[key] is not None and self.validate(value[key]['releaseId']) != value[key]:
                raise ValueError('Activation references different bundle')
        if value['active'] is None:
            raise ValueError('Missing active release')
        return value

    def activate(self, release, expected_generation, ready):
        """ready must verify a version-pinned worker; never a mutable active alias."""
        with self.lock():
            before = self.state()
            if (before['generation'] if before else 0) != expected_generation:
                raise ValueError('Stale activation generation')
            self.hook('activation.validate.before'); ref = self.validate(release)
            self.hook('activation.validate.after')
            self.hook('activation.ready.before'); ready(ref)
            self.hook('activation.ready.after')
            tx = uuid.uuid4().hex
            record = {'schema': 1, 'generation': expected_generation + 1, 'transaction': tx,
                      'activatedAt': datetime.now(timezone.utc).isoformat(),
                      'active': ref, 'rollback': before['active'] if before else None}
            temp = self.root / 'control' / (tx + '.part')
            self.write(temp, encoded(record), 'control')
            self.hook('activation.replace.before')
            os.replace(temp, self.root / 'control/active.json')
            self.hook('activation.replace.after')
            self.dirsync(self.root / 'control', 'control.dir.sync')
            # Once replacement happened an exception means unknown acknowledgement,
            # NOT "no commit". Recovery reads the authoritative record.
            self.hook('activation.verify.before')
            if self.state() != record:
                raise ValueError('Activation verification failed')
            self.hook('activation.verify.after')
            self.receipt(record)
            return record

    def receipt(self, record):
        target = self.root / 'control/events' / (record['transaction'] + '.json')
        if target.exists():
            if json.loads(target.read_bytes()) != record:
                raise ValueError('Invalid audit receipt')
            return
        temp = target.with_name(uuid.uuid4().hex + '.part')
        self.write(temp, encoded(record), 'receipt')
        self.hook('receipt.replace.before'); os.replace(temp, target)
        self.hook('receipt.replace.after')
        self.dirsync(target.parent, 'receipt.dir.sync')

    def recover(self, ready):
        with self.lock():
            record = self.state()
            if record:
                for ref in [record['active'], record['rollback']]:
                    if ref:
                        ready(ref)
                self.receipt(record)
            return record

    def rollback(self, expected_generation, ready):
        state = self.state()
        if not state or not state['rollback']:
            raise ValueError('No rollback target')
        return self.activate(state['rollback']['releaseId'], expected_generation, ready)

    def cleanup(self, release):
        # Deliberately no deletion API, including inactive accepted releases.
        with self.lock():
            self.validate(release)
            raise ValueError('Accepted releases retained for old clients; cleanup forbidden')
