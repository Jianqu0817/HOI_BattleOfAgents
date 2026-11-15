import json
from pathlib import Path
import tempfile
import unittest

from native_sandbox import prepare_sandbox


class NativeSandboxTests(unittest.TestCase):
    def fixture(self, root):
        user = root / 'original'
        (user / 'mod/content').mkdir(parents=True)
        (user / 'mod/local.mod').write_text('name="local"\npath="mod/content"\nsupported_version="1.19.*"\n')
        (user / 'dlc_load.json').write_text(json.dumps({'enabled_mods': ['mod/local.mod'], 'disabled_dlcs': []}))
        (user / 'settings.txt').write_text('save_as_binary=no\n')
        (user / 'dlc_signature').write_text('DO_NOT_COPY_ACCOUNT_SIGNATURE')
        save = user / 'source.hoi4'; save.write_bytes(b'HOI4txt\ndate="1939.11.21.14"')
        return user, save

    def test_copy_rebases_mods_and_does_not_copy_runtime_or_account_state(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); user, save = self.fixture(root)
            before = save.read_bytes()
            destination = root / 'runs/test/userdata'
            result = prepare_sandbox(destination, user, save, workspace=root)
            self.assertEqual(save.read_bytes(), before)
            self.assertEqual(Path(result['save']).read_bytes(), before)
            descriptor = (destination / 'mod/000_local.mod').read_text()
            self.assertIn((user / 'mod/content').resolve().as_posix(), descriptor)
            self.assertIn('\nsupported_version=', descriptor)
            self.assertFalse((destination / 'dlc_signature').exists())
            self.assertFalse(result['launched']); self.assertFalse(result['isolation_verified'])
            self.assertEqual(json.loads((destination / 'continue_game.json').read_text())['filename'], 'IRON_sandbox_start.hoi4')
            with self.assertRaises(FileExistsError): prepare_sandbox(destination, user, save, workspace=root)

    def test_rejects_original_outside_workspace_missing_mod_and_binary_before_copy(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); user, save = self.fixture(root)
            for destination in (user / 'private', root / 'outside', root / 'runs'):
                with self.assertRaises(ValueError): prepare_sandbox(destination, user, save, workspace=root)
            (user / 'mod/local.mod').write_text('path="mod/absent"')
            destination = root / 'runs/test/userdata'
            with self.assertRaises(ValueError): prepare_sandbox(destination, user, save, workspace=root)
            self.assertFalse(destination.exists())
            save.write_bytes(b'HOI4bin\x00')
            with self.assertRaises(ValueError): prepare_sandbox(destination, user, save, workspace=root)
            self.assertFalse(destination.exists())


if __name__ == '__main__': unittest.main()
