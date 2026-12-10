"""Synthetic-only Docker volume adapter. Does not relax the original lab manager."""
import contextlib
import fcntl
import json
import os
from pathlib import Path
import shutil
import sys
import threading
import uuid
from release_lab.manager import Manager, encoded, digest, sync_dir

MOUNT = Path('/rehearsal')
ROOT = MOUNT/'store'
MARKER = 'CITY_SIGNALS_DOCKER_SYNTHETIC_V1'

def volume_check():
    if sys.platform != 'linux' or not Path('/.dockerenv').is_file():
        raise ValueError('Docker Linux environment required')
    if MOUNT.is_symlink() or not os.path.ismount(MOUNT):
        raise ValueError('Dedicated mounted volume required')
    if (MOUNT/'REHEARSAL_ONLY').read_text() != MARKER:
        raise ValueError('Wrong rehearsal marker')

def reject_links(root):
    if root.is_symlink() or root.resolve() != root:
        raise ValueError('Canonical root required')
    for p in root.rglob('*'):
        if p.is_symlink() or (p.is_file() and p.stat().st_nlink != 1):
            raise ValueError('Symlinks and hardlinks forbidden')

@contextlib.contextmanager
def ownership():
    volume_check()
    with (MOUNT/'owner.lock').open('a') as f:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try: yield
        finally: fcntl.flock(f, fcntl.LOCK_UN)

class DockerManager(Manager):
    @classmethod
    def create(cls):
        raise ValueError('Use explicit fixture initialization')

    def __init__(self, root=ROOT, hook=None):
        volume_check()
        if Path(root) != ROOT or not ROOT.is_dir():
            raise ValueError('Only fixed isolated store allowed')
        reject_links(ROOT)
        if (ROOT/'LAB_ONLY').read_text() != MARKER:
            raise ValueError('Wrong store marker')
        self.root = ROOT
        self.hook = hook or (lambda point: None)
        self.mutex = threading.RLock()

    def validate_receipt(self, tree, receipt, snapshot):
        super().validate_receipt(tree, receipt, snapshot)
        allowed = json.loads(Path('/opt/city/synthetic-hashes.json').read_text())
        if digest((tree/self.csv_name).read_bytes()) not in allowed:
            raise ValueError('Only image-bound synthetic fixture allowed')

    def state(self):
        if not (self.root/'control/active.json').exists() and (self.root/'control/selection-intent').exists():
            raise ValueError('Previously selected state missing; offline restore required')
        return super().state()

    def activate(self, release, expected_generation, ready):
        def guarded(ref):
            before = self.state()
            if before and before['active']['releaseId'] == release:
                raise ValueError('Already active; inspect state rather than retry')
            ready(ref)
            intent = self.root/'control/selection-intent'
            if not intent.exists():
                self.write(intent, b'explicit-selection-attempted', 'intent')
                sync_dir(intent.parent)
        return super().activate(release, expected_generation, guarded)


def initialize():
    if sys.platform != 'linux' or not Path('/.dockerenv').exists() or not os.path.ismount(MOUNT) or MOUNT.is_symlink():
        raise ValueError('Dedicated Docker mount required')
    if list(MOUNT.iterdir()): raise ValueError('Initialization requires empty volume')
    (MOUNT/'REHEARSAL_ONLY').write_text(MARKER)
    with ownership():
        ROOT.mkdir()
        (ROOT/'LAB_ONLY').write_text(MARKER)
        for name in ['control/events','staging','releases','runtime']:
            (ROOT/name).mkdir(parents=True)
        m = DockerManager()
        for release in ('a','b','c'):
            source = Path('/opt/city/bundles')/release
            files = {str(p.relative_to(source)):p for p in source.rglob('*') if p.is_file()}
            m.seal(release, files)
        sync_dir(MOUNT)
        return {'initialized': True, 'activated': False}


def inventory(tree):
    reject_links(tree)
    return {str(p.relative_to(tree)):digest(p.read_bytes()) for p in tree.rglob('*') if p.is_file()}


def backup():
    with ownership():
        m = DockerManager(); state = m.state()
        if not state: raise ValueError('No selected state to back up')
        for p in (ROOT/'releases').iterdir(): m.validate(p.name)
        ident = uuid.uuid4().hex
        target = MOUNT/'backups'/ident
        target.mkdir(parents=True)
        shutil.copytree(ROOT, target/'store')
        hashes = inventory(target/'store')
        (target/'inventory.json').write_bytes(encoded(hashes))
        for p in target.rglob('*'):
            if p.is_file():
                with p.open('rb') as f: os.fsync(f.fileno())
        sync_dir(target)
        return {'backup':ident,'generation':state['generation'],'files':len(hashes)}


def restore(ident):
    if len(ident)!=32 or any(c not in '0123456789abcdef' for c in ident): raise ValueError('Invalid backup ID')
    with ownership():
        source=MOUNT/'backups'/ident
        if inventory(source/'store') != json.loads((source/'inventory.json').read_bytes()):
            raise ValueError('Backup checksum mismatch')
        # Validate copied backup without opening or trusting a damaged active store.
        verifier = object.__new__(DockerManager)
        state=json.loads((source/'store/control/active.json').read_bytes())
        refs={p.name:verifier.validate_tree(p,p.name) for p in (source/'store/releases').iterdir()}
        if state['schema']!=1 or type(state['generation']) is not int or state['generation']<1:
            raise ValueError('Invalid backup selector')
        for key in ('active','rollback'):
            if state[key] and refs[state[key]['releaseId']]!=state[key]: raise ValueError('Backup reference mismatch')
        if not state['active']: raise ValueError('No active backup')
        temp=MOUNT/('restore-'+uuid.uuid4().hex)
        shutil.copytree(source/'store',temp)
        if inventory(temp)!=inventory(source/'store'): raise ValueError('Restore copy mismatch')
        for p in temp.rglob('*'):
            if p.is_file():
                with p.open('rb') as f: os.fsync(f.fileno())
        quarantine=MOUNT/('quarantine-'+uuid.uuid4().hex)
        if ROOT.exists(): os.rename(ROOT,quarantine)
        os.rename(temp,ROOT);sync_dir(MOUNT)
        result=DockerManager().state()
        return {'restored':ident,'state':result,'quarantine':str(quarantine)}
