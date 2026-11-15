import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from native_checkpoint import checkpoint_date, save_checkpoint


class CheckpointTests(unittest.TestCase):
    def fixture(self, root, date='1939.9.1.12'):
        calls = []
        def save(name, *, request_id):
            calls.append(request_id)
            (root / (name + '.hoi4')).write_text('HOI4txt\ndate="' + date + '"\n', encoding='utf-8')
            return {'ok': True}
        return SimpleNamespace(pid=1, creation_time=2, save=save), calls

    def test_matching_save_and_recovery_do_not_dispatch_again(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); game, calls = self.fixture(root)
            first = save_checkpoint(game, root / 'record', root, '1939.9.1.12')
            second = save_checkpoint(game, root / 'record', root, '1939.9.1.12')
            self.assertEqual(first, second)
            self.assertEqual(len(calls), 1)
            self.assertEqual(checkpoint_date(first['path']), '1939.9.1.12')

    def test_unknown_save_recovers_with_original_id_not_a_fresh_save(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); game, calls = self.fixture(root)
            real = game.save
            def timeout(name, *, request_id):
                calls.append(request_id)
                raise TimeoutError('transport unknown')
            game.save = timeout
            with self.assertRaises(TimeoutError):
                save_checkpoint(game, root / 'record', root, '1939.9.1.12')
            game.save = real
            save_checkpoint(game, root / 'record', root, '1939.9.1.12')
            self.assertEqual(calls[0], calls[1])

    def test_wrong_date_and_new_process_are_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); game, calls = self.fixture(root, '1939.9.2.12')
            with self.assertRaisesRegex(ValueError, 'another paused date'):
                save_checkpoint(game, root / 'record', root, '1939.9.1.12')
            game.creation_time = 3
            with self.assertRaisesRegex(ValueError, 'recovery process'):
                save_checkpoint(game, root / 'record', root, '1939.9.1.12')
            self.assertEqual(len(calls), 1)

    def test_missing_or_binary_header_is_not_a_matching_text_save(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'save.hoi4'
            for value in ['HOI4bin', 'HOI4txt\nno_date=1']:
                path.write_text(value)
                with self.assertRaises(ValueError):
                    checkpoint_date(path)


if __name__ == '__main__':
    unittest.main()
