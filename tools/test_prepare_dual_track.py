"""Offline fixtures: no real userdir, game process, native RPC or provider."""
import json
from pathlib import Path
import tempfile
import unittest

from prepare_dual_track import prepare, save_date


class PreparationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.source, self.recording = self.base / 'dev', self.base / 'recording'
        for directory in ['tools', 'configs', 'mod/local', '.deps/hoi4-live-tools/hoi4_live', 'runs/build']:
            (self.source / directory).mkdir(parents=True)
        (self.source / 'AGENTS.md').write_text('# Existing rules\n')
        (self.source / 'tools/current.py').write_text('UNCOMMITTED = True\n')
        (self.source / 'mod/local/descriptor.mod').write_text('name="local"\n')
        (self.source / 'configs/campaign.native.example.json').write_text(json.dumps({
            'execution_backend': 'native', 'countries': ['GER', 'ITA'],
            'show': {'profiles': {}}, 'production': {'assignments': {}}}))
        (self.source / 'configs/private.local.json').write_text('must not copy')
        (self.source / 'configs/tts.minimax.cast.json').write_text('must not copy')
        (self.source / '.env').write_text('must not copy')
        (self.source / '.deps/hoi4-live-tools/config.json').write_text('must not copy')
        (self.source / '.deps/hoi4-live-tools/hoi4_live/__init__.py').write_text('')
        (self.source / 'runs/build/native.dll').write_bytes(b'dummy fixture')
        (self.source / 'runs/old.py').write_text('must not copy')
        self.userdir = self.base / 'original'
        (self.userdir / 'mod').mkdir(parents=True)
        (self.userdir / 'dlc_load.json').write_text(json.dumps({'enabled_mods': ['mod/local.mod']}))
        (self.userdir / 'mod/local.mod').write_text('path="' + (self.source / 'mod/local').as_posix() + '"\n')
        (self.userdir / 'continue_game.json').write_text(json.dumps({'date': 'fixture metadata'}))
        self.save = self.userdir / 'start.hoi4'
        self.save.write_text('HOI4txt\ndate="1939.11.21.14"\n')
        self.python = self.base / 'python.exe'; self.python.write_bytes(b'fixture')
        self.game = self.base / 'game'; self.game.mkdir()
        (self.game / 'hoi4.exe').write_bytes(b'fixture')

    def run_prepare(self, **updates):
        args = dict(source=self.source, recording=self.recording,
                    recording_userdir=self.userdir, recording_save=self.save,
                    development_userdir=self.userdir, development_save=self.save,
                    game_dir=self.game, python=self.python, name='dual_test',
                    approved_modules=['runs/build/native.dll'])
        args.update(updates)
        return prepare(**args)

    def test_independent_sources_userdirs_env_and_local_mods(self):
        result = self.run_prepare()
        rec, dev = result['tracks']['recording'], result['tracks']['development']
        self.assertEqual('offline_prepared_not_launched', result['status'])
        self.assertEqual('1939.11.21.14', rec['expected_save_date'])
        self.assertNotEqual(rec['userdir'], dev['userdir'])
        for track in [rec, dev]:
            self.assertIsNone(track['pid'])
            self.assertFalse(track['native_ready'])
            self.assertFalse(track['isolation_verified_live'])
            self.assertEqual(track['userdir'], track['environment']['HOI4_LIVE_USER_DIR'])
            self.assertEqual('1939.11.21.14', save_date(track['initial_save']))
            config = json.loads(Path(track['campaign_candidate']).read_text(encoding='utf-8'))
            self.assertEqual('iron.native-brief.v6', config['show']['native_projection_version'])
            self.assertEqual(['GER', 'ITA'], config['countries'])
        rec_mod = next((Path(rec['userdir']) / 'mod').glob('*.mod')).read_text()
        self.assertIn((self.recording / 'mod/local').resolve().as_posix(), rec_mod)
        self.assertNotIn(self.source.resolve().as_posix(), rec_mod)
        # Physical copies, not source links: subsequent development stays private.
        (self.source / 'tools/current.py').write_text('DEVELOPMENT_CHANGED = True\n')
        self.assertEqual('UNCOMMITTED = True\n', (self.recording / 'tools/current.py').read_text())
        self.assertEqual('path="' + (self.source / 'mod/local').as_posix() + '"\n',
                         (self.userdir / 'mod/local.mod').read_text())
        self.assertFalse((self.userdir / 'IRON_sandbox_start.hoi4').exists())

    def test_credentials_and_historical_scripts_are_not_copied(self):
        self.run_prepare()
        for path in ['.env', 'configs/private.local.json', 'configs/tts.minimax.cast.json',
                     '.deps/hoi4-live-tools/config.json', 'runs/old.py', '.git']:
            self.assertFalse((self.recording / path).exists(), path)
        self.assertTrue((self.recording / 'runs/build/native.dll').is_file())
        self.assertTrue((self.recording / '.deps/hoi4-live-tools/hoi4_live/__init__.py').is_file())

    def test_existing_and_overlapping_destinations_refused(self):
        with self.assertRaises(ValueError):
            self.run_prepare(recording=self.source / 'nested')
        self.recording.mkdir()
        (self.recording / 'user-work.txt').write_text('preserve')
        with self.assertRaises(FileExistsError):
            self.run_prepare()
        self.assertEqual('preserve', (self.recording / 'user-work.txt').read_text())

    def test_missing_required_binary_fails_before_copying(self):
        with self.assertRaises(FileNotFoundError):
            self.run_prepare(approved_modules=['runs/missing.dll'])
        self.assertFalse(self.recording.exists())
        self.assertFalse((self.source / 'runs/dual_test').exists())


if __name__ == '__main__':
    unittest.main()
