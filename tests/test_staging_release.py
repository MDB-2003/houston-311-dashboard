"""Raw adapter -> sealed release -> pinned HTTP, only synthetic staging roots."""
import concurrent.futures
import http.client
import json
import os
from pathlib import Path
import signal
import tempfile
import unittest
from release_lab.manager import encoded
from release_lab.staging import StagingManager,prepare,build
from release_lab.runtime import Workers,Gateway
from ingestion.local_adapter import RAW_FIELDS


def raw_fixture(path,changed=False,malformed=False,months=12):
    preamble='\n'.join(['-'*44,'----- 311 Public Data D365 - YTD - 2025 ----','-'*44,
                         'Extract date-time: [2026-10-21 06:00:02.25]','-'*44])+'\n'
    rows=[]
    for month in range(1,months+1):
        row=dict.fromkeys(RAW_FIELDS,'')
        row.update({'365 Case Number':str(month),'Case Number':str(month),
                    'Created Date Local':f'2025-{month:02}-01 00:00:00',
                    'Closed Date':f'2025-{month:02}-02 00:00:00','Status':'Service Completed',
                    'Department':'A','Incident Case Type':'Water Leak','Channel':'Phone'})
        rows.append('|'.join(row[k] for k in RAW_FIELDS))
    repeated=dict(zip(RAW_FIELDS,rows[0].split('|')))
    repeated.update({'Status':'Service Completed' if changed else 'Routed',
                     'Closed Date':'2025-01-03 00:00:00' if changed else ''})
    text=preamble+'|'.join(RAW_FIELDS)+'\n'+'\n'.join(rows+[rows[0],'|'.join(RAW_FIELDS),'|'.join(repeated[k] for k in RAW_FIELDS)])+'\n'
    path.write_text(text+('bad|row\n' if malformed else '\x1a\n'))


class StagingReleaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manager=StagingManager.create();cls.raw=cls.manager.root/'inputs';cls.raw.mkdir()
        for r in ['a','b']:raw_fixture(cls.raw/(r+'.txt'),changed=r=='b')
        cls.pa=prepare(cls.manager,cls.raw/'a.txt');cls.pb=prepare(cls.manager,cls.raw/'b.txt')
        cls.a=build(cls.manager,'a',cls.pa);cls.b=build(cls.manager,'b',cls.pb)
        cls.workers=Workers(cls.manager);cls.workers.start(cls.a);cls.workers.start(cls.b)
        cls.manager.activate('a',0,cls.workers.preflight)
        cls.gateway=Gateway(cls.manager,cls.workers)

    @classmethod
    def tearDownClass(cls):
        cls.gateway.close();cls.workers.close()
        print('RETAINED_STAGING_TEST_ROOT',cls.manager.root,flush=True)

    def request(self,r):
        c=http.client.HTTPConnection('127.0.0.1',self.gateway.server.server_port,timeout=20)
        c.request('POST',f'/releases/{r}/api/assistant',body=encoded({'question':'How many records have no closure date?',
                    'snapshotId':getattr(self,r)['snapshotId']}),headers={'Content-Type':'application/json'})
        response=c.getresponse();body=json.loads(response.read());c.close()
        self.assertEqual(response.status,200);return body

    def test_real_adapter_outputs_and_explicit_activation(self):
        a=json.loads((self.pa/'cleaned/adapter-report.json').read_bytes())
        self.assertEqual((a['output_records'],a['exact_duplicates_removed'],a['repeated_headers'],a['terminal_markers']),(13,1,1,1))
        before=self.manager.state()
        # Building an additional release cannot change selection.
        build(self.manager,'unselected',self.pb)
        self.assertEqual(self.manager.state(),before)
        self.assertEqual(self.request('a')['results'][0]['value'],1)
        self.assertEqual(self.request('b')['results'][0]['value'],0)

    def test_rejected_candidates_leave_active_usable(self):
        before=self.manager.state()
        for name,args in [('malformed',{'malformed':True}),('partial-year',{'months':1})]:
            path=self.raw/(name+'.txt');raw_fixture(path,**args)
            with self.assertRaises(ValueError):prepare(self.manager,path)
            self.assertEqual(self.manager.state(),before)
            self.assertEqual(self.request('a')['results'][0]['value'],1)
        report=self.raw/'false-download.json';report.write_text('{"status":"FAILED"}')
        with self.assertRaises(ValueError):prepare(self.manager,self.raw/'a.txt',report)
        self.assertEqual(self.manager.state(),before)

    def test_concurrent_pinned_reads_activation_and_rollback(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            futures=[pool.submit(self.request,r) for r in ['a','b']*4]
            self.manager.activate('b',self.manager.state()['generation'],self.workers.preflight)
            for index,future in enumerate(futures):
                r='a' if index%2==0 else 'b'
                self.assertEqual(future.result()['snapshotId'],getattr(self,r)['snapshotId'])
        state=self.manager.rollback(self.manager.state()['generation'],self.workers.preflight)
        self.assertEqual(state['active']['releaseId'],'a')
        self.workers.stop('b');self.workers.start(self.b)
        self.assertEqual(self.request('b')['snapshotId'],self.b['snapshotId'])

    def test_interrupted_bundle_and_failed_activation(self):
        before=self.manager.state()
        def fail(point):
            if point=='file.0.partial':raise OSError('injected staged bundle write')
        self.manager.hook=fail
        try:
            with self.assertRaises(OSError):build(self.manager,'interrupted',self.pb)
        finally:self.manager.hook=lambda point:None
        self.assertEqual(self.manager.state(),before)
        self.assertFalse((self.manager.root/'releases/interrupted').exists())
        def fail_commit(point):
            if point=='activation.replace.before':raise OSError('injected selector failure')
        self.manager.hook=fail_commit
        try:
            with self.assertRaises(OSError):self.manager.activate('b',before['generation'],self.workers.preflight)
        finally:self.manager.hook=lambda point:None
        self.assertEqual(self.manager.state(),before);self.assertEqual(self.request('a')['sampleCount'],13)

    def test_stale_generation_rejected(self):
        with self.assertRaisesRegex(ValueError,'Stale'):
            self.manager.activate('b',0,self.workers.preflight)
        self.assertEqual(self.request('a')['results'][0]['value'],1)
