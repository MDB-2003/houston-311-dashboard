"""Version-pinned local worker processes and loopback HTTP gateway for the lab."""
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import socket
import subprocess
import threading
import time
from urllib.parse import unquote, urlsplit
import uuid
from .manager import PROJECT, digest, encoded, identifier

PYTHON = PROJECT / 'backend/.venv/bin/python'


def runtime_identity():
    # No mutable runtime is silently accepted after a dependency/code change.
    files = [PYTHON.resolve()]
    for site in (PROJECT / 'backend/.venv/lib').glob('python*/site-packages'):
        files.extend(p for p in site.rglob('*') if p.is_file() and p.suffix in ('.py', '.so'))
    return {'launcher': digest(RUNNER.encode()), 'python': digest(PYTHON.read_bytes()), 'dependencies': digest(encoded({str(p.relative_to(PROJECT)) if p.is_relative_to(PROJECT) else str(p): digest(p.read_bytes()) for p in sorted(files)}))}


class UnixHTTP(http.client.HTTPConnection):
    def __init__(self, path):
        super().__init__('localhost', timeout=10)
        self.path = str(path)

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.path)


# This launcher belongs to the harness, not to the application. It imports the
# backend only from the validated physical release root and adds routing identity.
RUNNER = '''import sys, json, pathlib
root=pathlib.Path(sys.argv[1]).resolve()
sys.path.insert(0,str(root/'app'))
from backend.app.main import app
import uvicorn
release=sys.argv[3]; manifest=sys.argv[4]
@app.middleware('http')
async def identity(request,call_next):
    response=await call_next(request)
    response.headers['X-Lab-Release']=release
    response.headers['X-Lab-Manifest']=manifest
    return response
uvicorn.run(app,uds=sys.argv[2],log_level='error')
'''


class Workers:
    def __init__(self, manager):
        self.manager = manager
        self.workers = {}
        self.lock = threading.RLock()

    def start(self, ref):
        with self.lock:
            release = ref['releaseId']
            if self.manager.validate(release) != ref:
                raise ValueError('Wrong worker bundle')
            tree = self.manager.root / 'releases' / release
            if json.loads((tree / 'runtime.json').read_bytes()) != runtime_identity():
                raise ValueError('Runtime changed')
            existing = self.workers.get(release)
            if existing and existing[0].poll() is None:
                self.ready(ref); return
            # Short UDS pathname avoids macOS sockaddr_un limits. Unique per process.
            sock = Path('/tmp') / ('cs-lab-' + uuid.uuid4().hex + '.sock')
            env = {'PATH': os.environ.get('PATH', ''), 'ASSISTANT_PROVIDER': 'mock',
                   'OPENAI_API_KEY': '', 'OPENAI_MODEL': '', 'PYTHONDONTWRITEBYTECODE': '1'}
            process = subprocess.Popen([str(PYTHON), '-I', '-c', RUNNER, str(tree), str(sock), release, ref['manifestHash']],
                                       cwd=tree / 'app', env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.workers[release] = (process, sock)
            for _ in range(200):
                try:
                    self.ready(ref); return
                except (OSError, http.client.HTTPException):
                    if process.poll() is not None:
                        break
                    time.sleep(.025)
            self.stop(release)
            raise ValueError('Worker failed readiness')

    def request(self, release, method, path, body=None):
        # Capture process/socket once. A restart uses a NEW socket, never fallback.
        with self.lock:
            worker = self.workers.get(release)
        if not worker or worker[0].poll() is not None:
            raise OSError('Worker unavailable')
        ref = self.manager.validate(release)
        connection = UnixHTTP(worker[1])
        try:
            connection.request(method, path, body=body, headers={'Content-Type': 'application/json'})
            response = connection.getresponse(); data = response.read()
            if (response.getheader('X-Lab-Release') != release or
                response.getheader('X-Lab-Manifest') != ref['manifestHash']):
                raise ValueError('Worker identity mismatch')
            return response.status, data
        finally:
            connection.close()

    def ready(self, ref):
        status, data = self.request(ref['releaseId'], 'GET', '/health')
        health = json.loads(data)
        if status != 200 or health.get('snapshotId') != ref['snapshotId'] or health.get('mode') != 'mock':
            raise ValueError('Worker health mismatch')

    def preflight(self, ref):
        self.ready(ref)
        tree = self.manager.root / 'releases' / ref['releaseId']
        summary = json.loads((tree / 'app/src/data/summary.json').read_bytes())
        for question, expected in [('How many records have no closure date?', summary['missingClosure']),
                                   ('What is the median resolution time?', summary['medianHours']),
                                   ('Explain resolution time', None)]:
            status, data = self.request(ref['releaseId'], 'POST', '/assistant',
                                       encoded({'question': question, 'snapshotId': ref['snapshotId']}))
            answer = json.loads(data)
            if status != 200 or answer.get('snapshotId') != ref['snapshotId'] or not answer.get('supported'):
                raise ValueError('Worker analytical readiness failed')
            if expected is None:
                if not any(e['kind'] == 'document' for e in answer['evidence']):
                    raise ValueError('Missing document evidence')
            elif answer['results'][0]['value'] != expected:
                raise ValueError('Worker calculation mismatch')

    def stop(self, release):
        with self.lock:
            worker = self.workers.get(release)
            if worker:
                worker[0].kill(); worker[0].wait(timeout=10)
                worker[1].unlink(missing_ok=True)
                del self.workers[release]

    def close(self):
        for release in list(self.workers):
            self.stop(release)


class Gateway:
    def __init__(self, manager, workers, legacy='a', admission=None):
        self.manager, self.workers = manager, workers
        self.legacy = legacy
        self.admission = admission or (lambda release, path: None)
        # Refuse incomplete recovered state before opening the listening socket.
        manager.recover(workers.start)
        owner = self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                self.dispatch()

            def do_POST(self):
                self.dispatch()

            def dispatch(self):
                try:
                    status, headers, body = owner.route(self.command, self.path, self)
                except (OSError, ValueError, KeyError, http.client.HTTPException):
                    status, headers, body = 503, {}, b'Release unavailable'
                self.send_response(status)
                for key, value in headers.items(): self.send_header(key, value)
                self.send_header('Content-Length', str(len(body)))
                self.send_header('Cache-Control', 'no-store')
                self.end_headers(); self.wfile.write(body)
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f'http://127.0.0.1:{self.server.server_port}'

    def route(self, method, url, request):
        path = unquote(urlsplit(url).path)
        if '..' in path.split('/') or '\\' in path or '\x00' in path:
            return 404, {}, b'Not found'
        if path == '/' and method == 'GET':
            record = self.manager.state()
            if not record: return 503, {}, b'No active release'
            self.workers.ready(record['active'])
            return 302, {'Location': '/releases/' + record['active']['releaseId'] + '/'}, b''
        if path.startswith('/api/'):
            release, tail = self.legacy, path[1:]
        elif path.startswith('/releases/'):
            parts = path.split('/', 3)
            if len(parts) != 4: return 404, {}, b'Not found'
            release, tail = parts[2:]
        elif path.startswith(('/assets/', '/data/')) or path == '/favicon.svg':
            release, tail = self.legacy, path[1:]
        else:
            return 404, {}, b'Not found'
        identifier(release)
        if not (self.manager.root / 'releases' / release).exists(): return 404, {}, b'Unknown release'
        ref = self.manager.validate(release)
        self.admission(release, tail)  # test barrier AFTER release pinning
        if tail in ('api/health', 'api/assistant'):
            if (tail == 'api/health' and method != 'GET') or (tail == 'api/assistant' and method != 'POST'):
                return 405, {}, b'Method not allowed'
            size = int(request.headers.get('Content-Length', '0'))
            if size < 0 or size > 32768: return 413, {}, b'Too large'
            body = request.rfile.read(size) if size else None
            status, data = self.workers.request(release, method, '/' + tail[4:], body)
            if status == 200 and json.loads(data).get('snapshotId') != ref['snapshotId']:
                raise ValueError('Response snapshot mismatch')
            return status, {'Content-Type': 'application/json'}, data
        if method != 'GET': return 405, {}, b'Method not allowed'
        name = 'app/dist/' + (tail or 'index.html')
        tree = self.manager.root / 'releases' / release
        manifest = json.loads((tree / 'manifest.json').read_bytes())
        if name not in manifest['files']: return 404, {}, b'Not found'
        data = (tree / name).read_bytes()
        if digest(data) != manifest['files'][name]: raise ValueError('Changed asset')
        import mimetypes
        mime = mimetypes.guess_type(name)[0] or 'application/octet-stream'
        return 200, {'Content-Type': mime}, data

    def close(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join(timeout=5)
