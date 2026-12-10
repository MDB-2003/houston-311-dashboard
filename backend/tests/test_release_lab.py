"""Real HTTP and independent FastAPI subprocesses, synthetic immutable releases."""
import concurrent.futures
import http.client
import json
import threading
import unittest
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from release_lab.manager import Manager, encoded
from release_lab.fixtures import bundle
from release_lab.runtime import Gateway, Workers
import shutil


class ReleaseHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manager=Manager.create()
        cls.a=cls.manager.seal('a',bundle('a',real_frontend=True))
        cls.b=cls.manager.seal('b',bundle('b',changed=True,real_frontend=True))
        cls.workers=Workers(cls.manager)
        cls.workers.start(cls.a);cls.workers.start(cls.b)
        cls.manager.activate('a',0,cls.workers.preflight)
        cls.gateway=Gateway(cls.manager,cls.workers)

    @classmethod
    def tearDownClass(cls):
        cls.gateway.close();cls.workers.close()
        for p in cls.manager.root.rglob('*'):
            if p.is_dir():p.chmod(0o700)
        shutil.rmtree(cls.manager.root)

    def request(self,path,body=None):
        c=http.client.HTTPConnection('127.0.0.1',self.gateway.server.server_port,timeout=20)
        c.request('GET' if body is None else 'POST',path,body=None if body is None else encoded(body),headers={'Content-Type':'application/json'})
        r=c.getresponse();data=r.read();headers=dict(r.getheaders());c.close()
        return r.status,data,headers

    def select(self,release):
        return self.manager.activate(release,self.manager.state()['generation'],self.workers.preflight)

    def answer(self,release,sid=None):
        ref=getattr(self,release)
        return self.request(f'/releases/{release}/api/assistant',{'question':'How many records have no closure date?','history':[],'snapshotId':sid or ref['snapshotId']})

    def test_old_tabs_cached_assets_stale_requests_and_rollback(self):
        self.select('a')
        status,old_html,_=self.request('/releases/a/');self.assertEqual(status,200)
        self.select('b')
        self.assertEqual(self.request('/')[2]['Location'],'/releases/b/')
        self.assertEqual(self.request('/releases/a/')[1],old_html)
        for release,expected in [('a',1),('b',0)]:
            status,data,_=self.answer(release);self.assertEqual(status,200)
            answer=json.loads(data);self.assertEqual(answer['results'][0]['value'],expected)
            self.assertEqual(answer['snapshotId'],getattr(self,release)['snapshotId'])
            tree=self.manager.root/'releases'/release/'app/dist'
            for path in (tree/'assets').glob('*.js'):
                response=self.request('/releases/'+release+'/assets/'+path.name)
                self.assertEqual(response[0],200);self.assertEqual(response[1],path.read_bytes())
            status,data,_=self.request(f'/releases/{release}/api/assistant',{'question':'Explain resolution time','snapshotId':getattr(self,release)['snapshotId']})
            self.assertEqual(status,200);self.assertTrue(any(e['kind']=='document' for e in json.loads(data)['evidence']))
        status,_,_=self.answer('a',self.b['snapshotId']);self.assertEqual(status,409)
        state=self.manager.rollback(self.manager.state()['generation'],self.workers.preflight)
        self.assertEqual(state['active']['releaseId'],'a')
        self.assertEqual(self.answer('b')[0],200)
        self.assertEqual(json.loads(self.request('/api/health')[1])['snapshotId'],self.a['snapshotId'])

    def test_inflight_request_pinned_across_activation(self):
        entered=threading.Event();resume=threading.Event()
        def barrier(release,path):
            if release=='a' and path=='api/assistant':entered.set();resume.wait(10)
        self.gateway.admission=barrier
        try:
            with concurrent.futures.ThreadPoolExecutor() as pool:
                future=pool.submit(self.answer,'a');self.assertTrue(entered.wait(5))
                self.select('b');resume.set()
                status,data,_=future.result(timeout=15)
            self.assertEqual(status,200);self.assertEqual(json.loads(data)['snapshotId'],self.a['snapshotId'])
        finally:
            resume.set();self.gateway.admission=lambda release,path:None

    def test_worker_kill_restart_and_gateway_recovery(self):
        self.select('b');self.workers.stop('a')
        self.assertEqual(self.answer('a')[0],503)
        self.assertEqual(self.answer('b')[0],200)
        self.workers.start(self.a)
        self.assertEqual(json.loads(self.answer('a')[1])['snapshotId'],self.a['snapshotId'])
        self.gateway.close();self.gateway=Gateway(Manager(self.manager.root),self.workers)
        type(self).gateway=self.gateway
        self.assertEqual(self.request('/')[2]['Location'],'/releases/b/')
        self.assertEqual(self.answer('a')[0],200)

    def test_worker_dies_after_readiness_before_commit(self):
        self.select('a')
        def dies(ref):
            self.workers.preflight(ref)
            self.workers.stop(ref['releaseId'])
        self.manager.activate('b',self.manager.state()['generation'],dies)
        self.assertEqual(self.request('/')[0],503)
        self.assertEqual(self.answer('b')[0],503)
        self.assertEqual(self.answer('a')[0],200)
        self.manager.rollback(self.manager.state()['generation'],self.workers.preflight)
        self.assertEqual(self.request('/')[2]['Location'],'/releases/a/')
        self.workers.start(self.b)

    def test_same_snapshot_different_release_identity(self):
        files=bundle('c')
        files['app/backend/docs/data-definitions.md']+=b'\n## Synthetic identity\n\nRelease C documentation only.\n'
        c=self.manager.seal('c',files)
        self.assertEqual(c['snapshotId'],self.a['snapshotId'])
        self.assertNotEqual(c['manifestHash'],self.a['manifestHash'])
        self.workers.start(c)
        with self.workers.lock:
            old=self.workers.workers['a'];self.workers.workers['a']=self.workers.workers['c']
        try:self.assertEqual(self.answer('a')[0],503)
        finally:self.workers.workers['a']=old

    def test_wrong_worker_and_private_path_fail_closed(self):
        with self.workers.lock:
            old=self.workers.workers['a'];self.workers.workers['a']=self.workers.workers['b']
        try:self.assertEqual(self.answer('a')[0],503)
        finally:self.workers.workers['a']=old
        for path in ['/releases/a/../private/fixture.csv','/releases/a/%2e%2e/private/fixture.csv','/releases/a/private/fixture.csv','/releases/missing/','/releases/a/api/nope']:
            self.assertEqual(self.request(path)[0],404,path)
