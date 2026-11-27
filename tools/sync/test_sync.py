"""Deployment safety checks; uses only isolated temporary skill directories."""
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location('skill_sync', Path(__file__).with_name('sync.py'))
sync = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sync)


class DeploymentSafety(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='agent-home-sync-test-')
        self.root = Path(self.temp.name).resolve()
        self.assertEqual(self.root.parent, Path(tempfile.gettempdir()).resolve())
        self.source = self.root / "source's & canonical" / 'example'
        self.source.mkdir(parents=True)
        (self.source / 'SKILL.md').write_text('canonical', encoding='utf-8')
        self.destination = self.root / "deployed's & skills" / 'example'
        self.destination.parent.mkdir()
        self.mode = 'junction' if os.name == 'nt' else 'symlink'

    def tearDown(self):
        # Unlink only our known test link before recursively cleaning the test root.
        if sync.linked_directory(self.destination):
            if self.destination.is_symlink():
                self.destination.unlink()
            else:
                self.destination.rmdir()
        self.assertEqual(self.root.parent, Path(tempfile.gettempdir()).resolve())
        self.temp.cleanup()

    def test_replaces_real_directory_and_preserves_original(self):
        self.destination.mkdir()
        (self.destination / 'SKILL.md').write_text('local original', encoding='utf-8')
        sync.apply_link(self.destination, self.source, self.mode)
        self.assertTrue(sync.linked_directory(self.destination))
        self.assertEqual((self.destination / 'SKILL.md').read_text(), 'canonical')
        backups = list(self.root.glob("deployed's & skills.bak-*/example/SKILL.md"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_text(), 'local original')
        entry = sync.local_entries(self.destination.parent)['example']
        expected = str(self.source).replace('\\', '/')
        if os.name == 'nt':
            expected = expected.upper()
        self.assertEqual(sync.state(entry, {}, expected, local=True)[0], 'LINK-OK')

    def test_failure_restores_original(self):
        self.destination.mkdir()
        (self.destination / 'SKILL.md').write_text('keep me', encoding='utf-8')
        with patch.object(sync, 'create_link', side_effect=OSError('fixture failure')):
            with self.assertRaises(OSError):
                sync.apply_link(self.destination, self.source, self.mode)
        self.assertFalse(sync.linked_directory(self.destination))
        self.assertEqual((self.destination / 'SKILL.md').read_text(), 'keep me')

    def test_foreign_link_is_detected_and_never_replaced(self):
        other = self.root / 'other'
        other.mkdir()
        (other / 'SKILL.md').write_text('external', encoding='utf-8')
        sync.apply_link(self.destination, other, self.mode)
        entry = sync.local_entries(self.destination.parent)['example']
        self.assertEqual(sync.state(entry, {}, str(self.source), local=True)[0], 'LINK-OTHER')
        with self.assertRaises(RuntimeError):
            sync.apply_link(self.destination, self.source, self.mode)
        self.assertEqual((other / 'SKILL.md').read_text(), 'external')

    def test_partial_link_failure_restores_original_without_removing_source(self):
        self.destination.mkdir()
        (self.destination / 'SKILL.md').write_text('keep me', encoding='utf-8')
        create = sync.create_link
        def create_then_fail(destination, source, mode):
            create(destination, source, mode)
            raise OSError('fixture failure after link creation')
        with patch.object(sync, 'create_link', side_effect=create_then_fail):
            with self.assertRaisesRegex(OSError, 'after link creation'):
                sync.apply_link(self.destination, self.source, self.mode)
        self.assertFalse(sync.linked_directory(self.destination))
        self.assertEqual((self.destination / 'SKILL.md').read_text(), 'keep me')
        self.assertEqual((self.source / 'SKILL.md').read_text(), 'canonical')

    def test_unexpected_destination_is_preserved_and_backup_is_reported(self):
        self.destination.mkdir()
        (self.destination / 'SKILL.md').write_text('keep me', encoding='utf-8')
        def collision(destination, source, mode):
            destination.mkdir()
            (destination / 'unexpected.txt').write_text('other writer', encoding='utf-8')
            raise OSError('fixture collision')
        with patch.object(sync, 'create_link', side_effect=collision):
            with self.assertRaisesRegex(RuntimeError, '元データ: .*skills.bak-'):
                sync.apply_link(self.destination, self.source, self.mode)
        self.assertEqual((self.destination / 'unexpected.txt').read_text(), 'other writer')
        backups = list(self.root.glob("deployed's & skills.bak-*/example/SKILL.md"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_text(), 'keep me')

    def test_missing_source_does_not_move_original(self):
        self.destination.mkdir()
        (self.destination / 'SKILL.md').write_text('keep me', encoding='utf-8')
        with self.assertRaises(FileNotFoundError):
            sync.apply_link(self.destination, self.root / 'missing', self.mode)
        self.assertEqual((self.destination / 'SKILL.md').read_text(), 'keep me')

    def test_broken_link_is_reported(self):
        sync.apply_link(self.destination, self.source, self.mode)
        (self.source / 'SKILL.md').unlink()
        self.source.rmdir()
        entry = sync.local_entries(self.destination.parent)['example']
        self.assertEqual(sync.state(entry, {}, str(self.source), local=True)[0], 'BROKEN-LINK')

    def test_remote_paths_remain_case_sensitive(self):
        entry = ('L', '/Users/me/skills/example', 'remote')
        self.assertEqual(sync.state(entry, {}, '/users/me/skills/example')[0], 'LINK-OTHER')


if __name__ == '__main__':
    unittest.main()
