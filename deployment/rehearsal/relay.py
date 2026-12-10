"""Host loopback HTTP transport into a network-none container. No control API."""
import base64
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import json
import re
import subprocess
import sys

name=sys.argv[1]
if not re.fullmatch(r'city-signals-rehearsal-[a-z0-9-]+',name):raise ValueError('Rehearsal container required')
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def do_GET(self):self.forward()
    def do_POST(self):self.forward()
    def forward(self):
        self.connection.settimeout(35)
        try:
            size=int(self.headers.get('Content-Length','0'))
            if not 0<=size<=32768:raise ValueError('Invalid size')
            req={'method':self.command,'path':self.path,'body':base64.b64encode(self.rfile.read(size)).decode()}
            p=subprocess.run(['docker','exec','-i',name,'/opt/city/backend/.venv/bin/python','-m','deployment.rehearsal.service','relay'],input=json.dumps(req),capture_output=True,text=True,timeout=35)
            if p.returncode:raise ValueError('Unavailable')
            result=json.loads(p.stdout);body=base64.b64decode(result['body'])
            self.send_response(result['status'])
            for k in ('Content-Type','Location','Cache-Control'):
                if k in result['headers']:self.send_header(k,result['headers'][k])
        except Exception:
            body=b'Rehearsal unavailable';self.send_response(503)
        self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
server=ThreadingHTTPServer(('127.0.0.1',int(sys.argv[2])),Handler)
print(json.dumps({'url':f'http://127.0.0.1:{server.server_port}','container':name}),flush=True)
server.serve_forever()
