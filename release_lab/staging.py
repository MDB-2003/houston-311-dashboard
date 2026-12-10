"""Explicit ingestion -> preparation interface. No download or activation calls."""
import csv
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import uuid
from ingestion.local_adapter import adapt, sha256, RAW_FIELDS
from ingestion.staged_download import SOURCE
from scripts.aggregate import build_snapshot, MONTHS
from .manager import Manager, PROJECT, encoded, digest, identifier
from .runtime import runtime_identity


def quality(snapshot, adapter):
    meta=snapshot['meta']; rows=snapshot['rows']
    if (adapter['status']!='PASS' or adapter['rejections'] or adapter['normalizations']
        or adapter['output_records']!=meta['records'] or meta['columns']!=54
        or adapter['input_records']-adapter['exact_duplicates_removed']!=meta['records']
        or set(meta['months'])!=set(MONTHS)
        or sum(row[5] for row in rows)!=meta['records']
        or sum(len(row[15]) for row in rows)!=meta['validResolution']):
        raise ValueError('Staging quality gate failed; review incomplete coverage or normalizations')
    return {'passed':True,'policy':'complete-2025-no-invalid-closure-v1',
            'records':meta['records'],'validResolution':meta['validResolution'],
            'missingClosure':meta['missingClosure'],'negativeResolution':meta['negativeResolution']}


class StagingManager(Manager):
    root_prefix='city-signals-ingestion-staging-'
    marker='CITY_SIGNALS_INGESTION_STAGING_V1'
    manifest_flag='stagingOnly'
    csv_name='private/candidate.csv'
    record_limit=None

    def validate_receipt(self,tree,receipt,snapshot):
        adapter=json.loads((tree/'private/adapter-report.json').read_bytes())
        source=json.loads((tree/'private/source.json').read_bytes())
        rawhash=sha256(tree/'private/raw.txt')
        if (receipt.get('passed') is not True or receipt.get('stagingOnly') is not True
            or receipt['rawHash']!=rawhash or source['rawHash']!=rawhash
            or adapter['raw_sha256']!=rawhash
            or receipt['csvHash']!=snapshot['meta']['sha256']
            or adapter['candidate_sha256']!=receipt['csvHash']
            or receipt['snapshotId']!=snapshot['meta']['snapshotId']
            or receipt['adapterHash']!=sha256(tree/'private/adapter-report.json')
            or receipt['quality']!=quality(snapshot,adapter)):
            raise ValueError('Staging provenance/validation mismatch')
        if source['kind']=='phase2-download':
            if source.get('downloadReportHash')!=sha256(tree/'private/download-report.json'):
                raise ValueError('Download receipt hash mismatch')
            verify_download(json.loads((tree/'private/download-report.json').read_bytes()),tree/'private/raw.txt')
        elif source['kind']!='local-export':
            raise ValueError('Unknown source validation kind')

    def validate(self,release):
        # Sealed immutable artifacts: remember a full validation, invalidate on any
        # file identity/size/mtime/ctime change. Privileged stat spoofing is excluded.
        tree=self.root/'releases'/identifier(release)
        if tree.is_symlink():raise ValueError('Symlink release forbidden')
        stamp=tuple((str(p.relative_to(tree)),p.lstat().st_ino,p.lstat().st_size,
                     p.lstat().st_mtime_ns,p.lstat().st_ctime_ns,p.is_symlink())
                    for p in sorted(tree.rglob('*')))
        cache=getattr(self,'_verified',{})
        if release in cache and cache[release][0]==stamp:return cache[release][1]
        ref=super().validate(release)
        cache[release]=(stamp,ref);self._verified=cache
        return ref

    def audit(self,event,**details):
        path=self.root/'control/events'/('staging-'+uuid.uuid4().hex+'.json')
        self.write(path,encoded({'event':event,**details}),'audit')
        return path


def verify_download(report,raw):
    if (report.get('status') not in ('VALIDATED_IDENTICAL','VALIDATED_WITH_DIFFERENCES')
        or report.get('source_url')!=SOURCE or report.get('transport_validated') is not True
        or report.get('raw_sha256')!=sha256(raw) or report.get('file_size')!=raw.stat().st_size):
        raise ValueError('Phase 2 transport receipt does not validate this artifact')


def prepare(manager,raw,download_report=None):
    """Copy source once, rerun the unchanged adapter, validate and generate privately."""
    if not isinstance(manager,StagingManager):raise ValueError('Dedicated staging manager required')
    raw=Path(raw).resolve(strict=True)
    run=manager.root/'staging'/('input-'+uuid.uuid4().hex)
    run.mkdir(mode=0o700);(run/'raw').mkdir()
    copied=run/'raw/source.txt'
    try:
        with raw.open('rb') as src,copied.open('xb') as dst:
            shutil.copyfileobj(src,dst);dst.flush();os.fsync(dst.fileno())
        source={'kind':'local-export','rawHash':sha256(copied),'sourcePath':str(raw)}
        if download_report:
            content=Path(download_report).read_bytes();report=json.loads(content)
            verify_download(report,copied)
            (run/'download-report.json').write_bytes(content)
            source.update(kind='phase2-download',sourceURL=SOURCE,downloadReportHash=digest(content))
        (run/'source.json').write_bytes(encoded(source))
        adapt(copied,run/'cleaned')
        adapter=json.loads((run/'cleaned/adapter-report.json').read_bytes())
        snapshot=build_snapshot(run/'cleaned/candidate.csv')
        receipt={'stagingOnly':True,'passed':True,'rawHash':source['rawHash'],
                 'csvHash':snapshot['meta']['sha256'],'snapshotId':snapshot['meta']['snapshotId'],
                 'adapterHash':sha256(run/'cleaned/adapter-report.json'), 'quality':quality(snapshot,adapter)}
        (run/'snapshot.json').write_bytes(encoded(snapshot))
        (run/'validation.json').write_bytes(encoded(receipt))
        manager.audit('prepared',run=str(run),source=source,validation=receipt)
        return run
    except BaseException as error:
        manager.audit('preparation-rejected',run=str(run),error=type(error).__name__)
        raise


def build(manager,release,run):
    """Build/seal only. The returned reference never changes active selection."""
    identifier(release);run=Path(run).resolve(strict=True)
    if not run.is_relative_to(manager.root/'staging'):raise ValueError('Foreign preparation')
    receipt=json.loads((run/'validation.json').read_bytes())
    snapshot=build_snapshot(run/'cleaned/candidate.csv')
    if receipt['snapshotId']!=snapshot['meta']['snapshotId']:raise ValueError('Prepared candidate changed')
    sid=snapshot['meta']['snapshotId']
    files={'private/raw.txt':run/'raw/source.txt','private/candidate.csv':run/'cleaned/candidate.csv',
           'private/adapter-report.json':run/'cleaned/adapter-report.json',
           'private/source.json':run/'source.json','private/validation.json':run/'validation.json',
           'app/src/data/summary.json':encoded(snapshot['meta']),
           'app/public/data/analytics.json':encoded(snapshot),
           f'app/public/data/snapshots/{sid}.json':encoded(snapshot),
           'app/README.md':(PROJECT/'README.md').read_bytes(),
           'app/backend/docs/data-definitions.md':(PROJECT/'backend/docs/data-definitions.md').read_bytes(),
           'app/backend/requirements.txt':(PROJECT/'backend/requirements.txt').read_bytes(),
           'runtime.json':encoded(runtime_identity())}
    if (run/'download-report.json').exists():files['private/download-report.json']=run/'download-report.json'
    for path in (PROJECT/'backend/app').glob('*.py'):files['app/backend/app/'+path.name]=path.read_bytes()
    try:
        with tempfile.TemporaryDirectory(prefix='city-signals-staging-build-') as temp:
            root=Path(temp);shutil.copytree(PROJECT/'src',root/'src')
            (root/'src/data/summary.json').write_bytes(files['app/src/data/summary.json'])
            for name in ['index.html','vite.config.ts','package.json','package-lock.json']:
                shutil.copyfile(PROJECT/name,root/name)
                files['private/build-'+name]=(PROJECT/name).read_bytes()
            (root/'node_modules').symlink_to(PROJECT/'node_modules',target_is_directory=True)
            subprocess.run([str(PROJECT/'node_modules/.bin/vite'),'build','--base',f'/releases/{release}/'],cwd=root,
                           env={**os.environ,'VITE_API_BASE_URL':f'/releases/{release}/api'},check=True,capture_output=True)
            for path in (root/'dist').rglob('*'):
                if path.is_file():files['app/dist/'+str(path.relative_to(root/'dist'))]=path.read_bytes()
            files['app/dist/favicon.svg']=(PROJECT/'public/favicon.svg').read_bytes()
        for name in ['analytics.json',f'snapshots/{sid}.json']:files['app/dist/data/'+name]=encoded(snapshot)
        ref=manager.seal(release,files)
        manager.audit('bundle-validated',release=ref,preparation=str(run),validation=receipt)
        return ref
    except BaseException as error:
        manager.audit('bundle-rejected',releaseId=release,preparation=str(run),error=type(error).__name__)
        raise
