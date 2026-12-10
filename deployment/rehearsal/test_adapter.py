"""Path/selection guard tests. Host fixtures mock only Docker mount discovery."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from deployment.rehearsal import manager as mod
from release_lab.manager import Manager

class AdapterGuards(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.mount=Path(self.temp.name).resolve();self.root=self.mount/'store';self.root.mkdir()
        (self.root/'LAB_ONLY').write_text(mod.MARKER)
        (self.root/'control').mkdir();(self.root/'releases').mkdir()
        for name,value in [('MOUNT',self.mount),('ROOT',self.root)]:
            p=patch.object(mod,name,value);p.start();self.addCleanup(p.stop)
        p=patch.object(mod,'volume_check');p.start();self.addCleanup(p.stop)
    def test_original_manager_still_rejects_persistent_root(self):
        with self.assertRaises(ValueError):Manager(self.root)
    def test_wrong_path_rejected(self):
        with self.assertRaises(ValueError):mod.DockerManager(self.mount)
    def test_wrong_marker_rejected(self):
        (self.root/'LAB_ONLY').write_text('wrong')
        with self.assertRaises(ValueError):mod.DockerManager(self.root)
    def test_symlink_rejected(self):
        (self.root/'link').symlink_to(self.root/'LAB_ONLY')
        with self.assertRaises(ValueError):mod.DockerManager(self.root)
    def test_hardlink_rejected(self):
        (self.root/'link').hardlink_to(self.root/'LAB_ONLY')
        with self.assertRaises(ValueError):mod.DockerManager(self.root)
    def test_missing_selected_state_rejected(self):
        (self.root/'control/selection-intent').write_text('attempted')
        with self.assertRaises(ValueError):mod.DockerManager(self.root).state()
    def test_empty_state_never_automatically_activates(self):
        self.assertIsNone(mod.DockerManager(self.root).state())
        self.assertFalse((self.root/'control/active.json').exists())
    def test_create_disabled(self):
        with self.assertRaises(ValueError):mod.DockerManager.create()
    def test_backup_id_traversal_rejected(self):
        with self.assertRaises(ValueError):mod.restore('../store')
    def test_corrupt_state_rejected(self):
        (self.root/'control/active.json').write_text('{')
        with self.assertRaises(ValueError):mod.DockerManager(self.root).state()

if __name__=='__main__':unittest.main()
