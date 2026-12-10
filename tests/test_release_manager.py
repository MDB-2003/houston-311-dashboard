"""Protocol fault injection uses only generated temporary roots and eight-row CSVs."""
import json
import os
from pathlib import Path
import shutil
import signal
import unittest
from unittest.mock import patch
from release_lab.fixtures import bundle
from release_lab.manager import Manager, encoded, digest


def dispose(root):
    for path in root.rglob('*'):
        if path.is_dir(): path.chmod(0o700)
    root.chmod(0o700)
    shutil.rmtree(root)


class ReleaseProtocolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a = bundle('a')
        cls.b = bundle('b', changed=True)

    def new(self):
        manager = Manager.create()
        self.addCleanup(dispose, manager.root)
        return manager

    def prepared(self):
        manager = self.new()
        manager.seal('a', self.a)
        manager.activate('a', 0, lambda ref: None)
        return manager

    def assert_consistent(self, manager):
        manager.hook = lambda point: None
        state = manager.recover(lambda ref: None)
        self.assertIn(state['active']['releaseId'], ('a', 'b'))
        self.assertEqual(manager.validate(state['active']['releaseId']), state['active'])
        self.assertTrue((manager.root/'control/events'/f"{state['transaction']}.json").exists())
        self.assertEqual(manager.validate('a')['releaseId'], 'a')
        if (manager.root/'releases/b').exists(): manager.validate('b')

    def test_activation_rollback_retention_and_observations(self):
        manager = self.prepared(); manager.seal('b', self.b)
        state = manager.activate('b', 1, lambda ref: None)
        self.assertEqual(state['rollback']['releaseId'], 'a')
        self.assertEqual(manager.rollback(2, lambda ref: None)['active']['releaseId'], 'a')
        for release in ('a','b'):
            with self.assertRaisesRegex(ValueError, 'retained'):
                manager.cleanup(release)
        a = json.loads(self.a['app/src/data/summary.json'])
        b = json.loads(self.b['app/src/data/summary.json'])
        self.assertEqual((a['records'], b['records'], b['repeatedCaseIds']), (8,8,1))
        self.assertEqual((a['missingClosure'],b['missingClosure']), (1,0))
        self.assertEqual((a['validResolution'],b['validResolution']), (6,7))
        self.assertEqual(b['statuses']['Service Completed'],8)
        with self.assertRaisesRegex(ValueError,'reused'): manager.seal('a',self.a)
        with self.assertRaisesRegex(ValueError,'Stale'): manager.activate('b',1,lambda ref:None)

    def test_invalid_receipt_samples_hashes_and_paths(self):
        manager = self.prepared()
        for key in ['private/validation.json','app/src/data/summary.json','app/public/data/analytics.json']:
            with self.subTest(key=key):
                bad = dict(self.b); bad[key] = b'{}'
                with self.assertRaises((ValueError,KeyError)): manager.seal('b',bad)
                self.assertEqual(manager.state()['active']['releaseId'],'a')
        bad=dict(self.b);bad['app/dist/assets/main.js']=b'import("./missing.js")'
        with self.assertRaisesRegex(ValueError,'dependency'):manager.seal('b',bad)
        bad=dict(self.b); bad['../escape']=b'x'
        with self.assertRaises(ValueError): manager.seal('b',bad)
        with self.assertRaises(ValueError): manager.validate('../a')
        manager.seal('b',self.b)
        target=manager.root/'releases/b/app/dist/index.html'
        target.chmod(0o644); target.write_text('tamper')
        with self.assertRaisesRegex(ValueError,'content'): manager.activate('b',1,lambda ref:None)
        self.assertEqual(manager.state()['active']['releaseId'],'a')

    def test_bad_readiness_and_corrupt_control_fail_closed(self):
        manager=self.prepared(); manager.seal('b',self.b)
        def fail(ref): raise OSError('unavailable')
        with self.assertRaises(OSError): manager.activate('b',1,fail)
        self.assertEqual(manager.state()['active']['releaseId'],'a')
        (manager.root/'control/active.json').write_text('{')
        with self.assertRaises(ValueError): manager.recover(lambda ref:None)

    def test_concurrent_activators_use_generation_lock(self):
        manager=self.prepared(); manager.seal('b',self.b)
        children=[]
        for _ in range(2):
            child=os.fork()
            if child==0:
                try: Manager(manager.root).activate('b',1,lambda ref:None)
                except ValueError: os._exit(12)
                os._exit(0)
            children.append(child)
        codes=sorted(os.waitstatus_to_exitcode(os.waitpid(pid,0)[1]) for pid in children)
        self.assertEqual(codes,[0,12]); self.assertEqual(manager.state()['generation'],2)

    def test_all_seal_boundaries_exceptions_and_sigkill(self):
        probe=self.new(); points=[]; probe.hook=points.append; probe.seal('b',self.b)
        self.exercise(points,'seal')

    def test_all_activation_boundaries_exceptions_and_sigkill(self):
        probe=self.prepared(); probe.seal('b',self.b)
        points=[]; probe.hook=points.append; probe.activate('b',1,lambda ref:None)
        self.exercise(points,'activate')

    def test_all_rollback_boundaries_exceptions_and_sigkill(self):
        probe=self.prepared(); probe.seal('b',self.b); probe.activate('b',1,lambda ref:None)
        points=[]; probe.hook=points.append; probe.rollback(2,lambda ref:None)
        self.exercise(points,'rollback')

    def exercise(self, points, action):
        # Each observed boundary is tested both as an ordinary exception and an
        # uncatchable child SIGKILL. No fake "crash" that executes finally blocks.
        self.assertEqual(len(points),len(set(points)))
        baseline=self.prepared()
        if action!='seal': baseline.seal('b',self.b)
        if action=='rollback': baseline.activate('b',1,lambda ref:None)
        for mode in ['exception','sigkill']:
            for point in points:
                with self.subTest(action=action,mode=mode,point=point):
                    root=Manager.create().root
                    shutil.copytree(baseline.root,root,dirs_exist_ok=True)
                    def fault(observed):
                        if observed==point:
                            if mode=='sigkill': os.kill(os.getpid(),signal.SIGKILL)
                            raise OSError('injected')
                    manager=Manager(root,hook=fault)
                    def run():
                        if action=='seal': manager.seal('b',self.b)
                        elif action=='activate': manager.activate('b',1,lambda ref:None)
                        else: manager.rollback(2,lambda ref:None)
                    try:
                        if mode=='exception':
                            with self.assertRaises(OSError): run()
                        else:
                            pid=os.fork()
                            if pid==0:
                                try: run()
                                except BaseException: os._exit(97)
                                os._exit(98)
                            self.assertEqual(os.waitstatus_to_exitcode(os.waitpid(pid,0)[1]),-signal.SIGKILL)
                        self.assert_consistent(Manager(root))
                        if action=='seal': self.assertEqual(Manager(root).state()['active']['releaseId'],'a')
                    finally: dispose(root)
        print(f'FAULT_MATRIX {action}: {len(points)} boundaries x 2 failure modes',flush=True)

    def test_first_activation_failures_leave_empty_or_complete_state(self):
        probe=self.new();probe.seal('a',self.a)
        points=[];probe.hook=points.append;probe.activate('a',0,lambda ref:None)
        for mode in ('exception','sigkill'):
            for point in points:
                with self.subTest(mode=mode,point=point):
                    manager=self.new();manager.seal('a',self.a)
                    def fault(observed):
                        if observed==point:
                            if mode=='sigkill':os.kill(os.getpid(),signal.SIGKILL)
                            raise OSError('injected')
                    manager.hook=fault
                    if mode=='exception':
                        with self.assertRaises(OSError):manager.activate('a',0,lambda ref:None)
                    else:
                        pid=os.fork()
                        if pid==0:
                            try:manager.activate('a',0,lambda ref:None)
                            except BaseException:os._exit(97)
                            os._exit(98)
                        self.assertEqual(os.waitstatus_to_exitcode(os.waitpid(pid,0)[1]),-signal.SIGKILL)
                    state=Manager(manager.root).recover(lambda ref:None)
                    if state:self.assertEqual(state['active'],manager.validate('a'))
        print(f'FAULT_MATRIX first_activation: {len(points)} boundaries x 2 failure modes',flush=True)

    def test_fixture_build_failure_never_enters_release_store(self):
        manager=self.prepared()
        with patch('subprocess.run',side_effect=OSError('build failed')):
            with self.assertRaises(OSError):bundle('b',changed=True,real_frontend=True)
        self.assertEqual(manager.state()['active']['releaseId'],'a')
        self.assertFalse((manager.root/'releases/b').exists())

    def test_os_errors_during_write_sync_replace(self):
        for operation in ('fsync','replace'):
            manager=self.prepared(); manager.seal('b',self.b)
            with patch('release_lab.manager.os.'+operation,side_effect=OSError('disk failure')):
                with self.assertRaises(OSError): manager.activate('b',1,lambda ref:None)
            self.assert_consistent(manager)
            self.assertEqual(manager.state()['active']['releaseId'],'a')

    def test_symlink_roots_and_real_project_rejected(self):
        from release_lab.manager import PROJECT
        with self.assertRaises((ValueError,FileNotFoundError)): Manager(PROJECT)
        manager=self.new(); (manager.root/'escape').symlink_to(PROJECT)
        with self.assertRaises(ValueError): Manager(manager.root)
        (manager.root/'escape').unlink()
