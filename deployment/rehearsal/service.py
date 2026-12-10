"""One owning controller; explicit UDS commands, no HTTP mutation endpoint."""
import http.client
import json
import os
from pathlib import Path
import signal
import socket
import socketserver
import sys
import threading
import time
from datetime import datetime, timezone
from release_lab.manager import encoded
from release_lab.runtime import Workers, Gateway
from .manager import DockerManager, ownership, initialize, backup, restore

SOCK='/tmp/rehearsal-control.sock'

def event(name, **fields):
    print(json.dumps({'time':datetime.now(timezone.utc).isoformat(),'event':name,**fields}),flush=True)

def serve():
    with ownership():
        m=DockerManager();w=Workers(m);g=None;server=None;stop=threading.Event()
        signal.signal(signal.SIGTERM, lambda *args:stop.set())
        try:
            # Recover ALL retained synthetic versions, including old legacy tabs.
            for r in ('a','b','c'):w.start(m.validate(r))
            g=Gateway(m,w)
            Path('/tmp/gateway.json').write_text(json.dumps({'url':g.url,'pid':os.getpid()}))
            class Handler(socketserver.StreamRequestHandler):
                def handle(self):
                    try:
                        self.connection.settimeout(30)
                        command=json.loads(self.rfile.readline(4097))
                        action=command['action']
                        if action=='state':result=m.state()
                        elif action=='health':
                            result=m.state()
                            if not result:raise ValueError('No active selection')
                            for r in ('a','b','c'):w.ready(m.validate(r))
                        elif action=='activate':result=m.activate(command['release'],command['generation'],w.preflight)
                        elif action=='rollback':result=m.rollback(command['generation'],w.preflight)
                        else:raise ValueError('Unknown action')
                        if action in ('activate','rollback'):event(action,generation=result['generation'],release=result['active']['releaseId'])
                        response={'ok':True,'result':result}
                    except Exception as error:
                        event('command-rejected',error=type(error).__name__)
                        response={'ok':False,'error':type(error).__name__}
                    self.wfile.write(encoded(response)+b'\n')
            Path(SOCK).unlink(missing_ok=True)
            server=socketserver.ThreadingUnixStreamServer(SOCK,Handler)
            os.chmod(SOCK,0o600)
            t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
            event('controller-ready')
            while not stop.wait(1):
                if any(p.poll() is not None for p,sock in w.workers.values()):
                    raise RuntimeError('Worker exited; restart entire container')
        finally:
            if server:server.shutdown();server.server_close()
            if g:g.close()
            w.close()

def control(command):
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as s:
        s.settimeout(30);s.connect(SOCK);s.sendall(encoded(command)+b'\n')
        return json.loads(s.makefile('rb').readline())

def relay():
    # HTTP-only, method/path/body forwarded to the isolated gateway. Never control.
    import base64
    from urllib.parse import urlsplit
    data=json.load(sys.stdin)
    if data['method'] not in ('GET','POST'):raise ValueError('Invalid method')
    target=urlsplit(json.loads(Path('/tmp/gateway.json').read_text())['url'])
    conn=http.client.HTTPConnection('127.0.0.1',target.port,timeout=30)
    body=base64.b64decode(data.get('body',''))
    if len(body)>32768:raise ValueError('Too large')
    conn.request(data['method'],data['path'],body=body,headers={'Content-Type':'application/json'})
    res=conn.getresponse()
    print(json.dumps({'status':res.status,'headers':dict(res.getheaders()),'body':base64.b64encode(res.read()).decode()}))
    conn.close()

if __name__=='__main__':
    try:
        action=sys.argv[1]
        if action=='serve':serve()
        elif action=='init':print(json.dumps(initialize()))
        elif action=='backup':print(json.dumps(backup()))
        elif action=='restore':print(json.dumps(restore(sys.argv[2])))
        elif action=='relay':relay()
        else:
            response=control(json.loads(sys.argv[2]) if action=='command' else {'action':'health'})
            print(json.dumps(response));sys.exit(0 if response['ok'] else 1)
    except Exception as error:
        event('fatal',error=type(error).__name__);sys.exit(1)
