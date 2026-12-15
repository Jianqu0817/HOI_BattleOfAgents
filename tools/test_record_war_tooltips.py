"""Opt-in recording suppression is reconciled before OBS and restored after it."""
import contextlib
import io
import unittest
from unittest.mock import Mock, patch

from record_war import main, suppress_recording_tooltips


class FakeTooltipGame:
    def __init__(self, *, enabled=True, visible=True, paused=True, hud_hidden=False):
        self.state = dict(tooltip_enabled=enabled, tooltip_window_visible=visible,
                          paused=paused, hud_hidden=hud_hidden, date_raw=123)
        self.calls = []
        self.fail_disable = False
        self.fail_restore = False
        self.no_hide = False
        self.missing = False

    def call(self, operation, payload, *, request_id):
        self.calls.append((operation, payload, request_id))
        if self.missing:
            raise RuntimeError('unknown operation')
        if payload != 'status':
            _, expected, desired = payload.split()
            if expected != str(int(self.state['tooltip_enabled'])):
                raise RuntimeError('expected state mismatch')
            if request_id.endswith('-restore') and self.fail_restore:
                raise RuntimeError('restore refused')
            self.state['tooltip_enabled'] = desired == '1'
            if desired == '0' and not self.no_hide:
                self.state['tooltip_window_visible'] = False
            if request_id.endswith('-disable') and self.fail_disable:
                raise RuntimeError('receipt lost after toggle')
        return {'ok': True, 'state': self.state.copy()}


class TooltipRecordingTests(unittest.TestCase):
    def scope(self, game, **kwargs):
        return suppress_recording_tooltips(game, enabled=True, request_prefix='test', **kwargs)

    def test_disable_clears_existing_and_restores_original_flag_only(self):
        game = FakeTooltipGame()
        with self.scope(game):
            self.assertFalse(game.state['tooltip_enabled'])
            self.assertFalse(game.state['tooltip_window_visible'])
            self.assertFalse(game.state['hud_hidden'])
        self.assertTrue(game.state['tooltip_enabled'])
        self.assertFalse(game.state['tooltip_window_visible'])
        self.assertEqual([row[1] for row in game.calls], ['status', 'set 1 0', 'status', 'set 0 1'])
        self.assertEqual({row[0] for row in game.calls}, {'native_tooltip_v2'})
        self.assertEqual(len({row[2] for row in game.calls}), len(game.calls))

    def test_originally_disabled_stays_disabled_and_clears_residue(self):
        game = FakeTooltipGame(enabled=False)
        with self.scope(game):
            self.assertFalse(game.state['tooltip_window_visible'])
        self.assertFalse(game.state['tooltip_enabled'])
        self.assertEqual([row[1] for row in game.calls], ['status', 'set 0 0', 'status', 'set 0 0'])

    def test_campaign_failure_still_restores(self):
        game = FakeTooltipGame()
        with self.assertRaisesRegex(RuntimeError, 'campaign failed'):
            with self.scope(game):
                raise RuntimeError('campaign failed')
        self.assertTrue(game.state['tooltip_enabled'])

    def test_uncertain_disable_reconciles_and_restores_without_starting_record(self):
        game = FakeTooltipGame()
        game.fail_disable = True
        with self.assertRaisesRegex(RuntimeError, 'receipt lost after toggle'):
            with self.scope(game):
                self.fail('Recording must not start after failed disable')
        self.assertTrue(game.state['tooltip_enabled'])
        self.assertEqual([row[1] for row in game.calls], ['status', 'set 1 0', 'status', 'set 0 1'])

    def test_preflight_missing_module_pause_and_hud_fail_before_any_set(self):
        for kind in ('missing', 'running', 'hidden'):
            with self.subTest(kind=kind):
                game = FakeTooltipGame(paused=kind != 'running', hud_hidden=kind == 'hidden')
                game.missing = kind == 'missing'
                with self.assertRaises(RuntimeError):
                    with self.scope(game):
                        self.fail('Preflight must stop recording')
                self.assertEqual([row[1] for row in game.calls], ['status'])

    def test_no_hide_readback_stops_recording_and_restores(self):
        game = FakeTooltipGame()
        game.no_hide = True
        with self.assertRaisesRegex(RuntimeError, 'suppression was not observed'):
            with self.scope(game):
                self.fail('A stale visible window must stop recording')
        self.assertTrue(game.state['tooltip_enabled'])

    def test_failed_or_incomplete_preflight_receipts_stop_before_recording(self):
        for receipt in ({'ok': False, 'error': 'unknown operation'}, {'ok': True, 'state': None}):
            with self.subTest(receipt=receipt):
                game = Mock()
                game.call.return_value = receipt
                with self.assertRaisesRegex(RuntimeError, 'failed|incomplete v2 state'):
                    with self.scope(game):
                        self.fail('Invalid receipt must stop recording')
                game.call.assert_called_once()

    def test_restore_failure_is_explicit(self):
        game = FakeTooltipGame()
        game.fail_restore = True
        with self.assertRaisesRegex(RuntimeError, 'enabled=True as unknown'):
            with self.scope(game):
                pass
        self.assertFalse(game.state['tooltip_enabled'])

    def test_restore_failure_does_not_mask_recording_error(self):
        game = FakeTooltipGame()
        game.fail_restore = True
        with self.assertRaisesRegex(RuntimeError, 'campaign failed') as caught:
            with self.scope(game):
                raise RuntimeError('campaign failed')
        self.assertIn('restore', str(caught.exception.__cause__))

    def test_unpaused_failure_requires_native_reconciliation_not_fallback(self):
        game = FakeTooltipGame()
        with self.assertRaisesRegex(RuntimeError, 'restore-status requires a paused game'):
            with self.scope(game):
                game.state['paused'] = False
        self.assertEqual([row[1] for row in game.calls], ['status', 'set 1 0', 'status'])

    def test_default_path_does_not_call_new_module(self):
        game = Mock()
        with suppress_recording_tooltips(game):
            pass
        game.call.assert_not_called()

    def test_cli_option_gates_calls_and_wraps_the_complete_record_contract(self):
        for opt_in, failure in ((False, False), (True, False), (True, True)):
            with self.subTest(opt_in=opt_in, failure=failure):
                game = FakeTooltipGame()
                shots = Mock(game=game)
                def recording(*args, **kwargs):
                    self.assertEqual(game.state['tooltip_enabled'], not opt_in)
                    self.assertIs(kwargs['before_turn'], shots)
                    kwargs['after_campaign']({'turns': [1, 2]})
                    if failure:
                        raise RuntimeError('record stopped after OBS cleanup')
                    return {'status': 'completed', 'turns': [1, 2]}
                args = ['--name', 'test', '--config', 'config', '--pid', '1',
                        '--save-dir', 'saves', '--obs-config', 'obs']
                if opt_in:
                    args += ['--suppress-tooltips']
                with patch('record_war.BattlefieldShots', return_value=shots), \
                        patch('record_war.record', side_effect=recording), \
                        contextlib.redirect_stdout(io.StringIO()):
                    if failure:
                        with self.assertRaisesRegex(RuntimeError, 'record stopped'):
                            main(args)
                    else:
                        main(args)
                shots.capture.assert_called_once_with(2, final=True)
                self.assertTrue(game.state['tooltip_enabled'])
                if not opt_in:
                    self.assertEqual(game.calls, [])

    def test_cli_missing_module_never_starts_obs_record_wrapper(self):
        game = FakeTooltipGame()
        game.missing = True
        with patch('record_war.BattlefieldShots', return_value=Mock(game=game)), \
                patch('record_war.record') as record:
            with self.assertRaisesRegex(RuntimeError, 'native_tooltip_v2 required'):
                main(['--name', 'test', '--config', 'config', '--pid', '1',
                      '--save-dir', 'saves', '--obs-config', 'obs', '--suppress-tooltips'])
            record.assert_not_called()


if __name__ == '__main__':
    unittest.main()
