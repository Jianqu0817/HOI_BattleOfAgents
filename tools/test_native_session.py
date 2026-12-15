import copy
import hashlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from native_session import (campaign_process_epochs, completed_campaign_checkpoint, completed_turn_checkpoint,
                            prepare_players, reattach_completed_turn)
from native_turn import SCHEMA, action_commands


class Game:
    def __init__(self):
        self.states = {tag: {'tag': tag, 'date_raw': 100, 'date': '1939-11-15T13:00:00',
                           'country_index': i, 'played_index': 2, 'paused': True,
                           'ai_enabled': True, 'global_ai': True}
                       for i, tag in enumerate(('GER', 'ITA', 'FRA'), 1)}
        self.mutations = []

    def country_status(self, tag, **_):
        return {'state': copy.deepcopy(self.states[tag])}

    def set_ai(self, tag, expected, enabled, **_):
        assert self.states[tag]['ai_enabled'] == expected
        self.mutations.append((tag, enabled))
        self.states[tag]['ai_enabled'] = enabled
        return {'effect_verified': True}


class NativeSessionTests(unittest.TestCase):
    def test_restart_ai_is_disabled_only_for_players_without_advancing(self):
        game = Game()
        result = prepare_players(game, ['GER', 'ITA'], expected_date='1939.11.15.14', observer_countries=['FRA'])
        self.assertEqual(game.mutations, [('GER', False), ('ITA', False)])
        self.assertTrue(result['after']['FRA']['ai_enabled'])
        self.assertEqual(result['date_raw'], 100)
        self.assertEqual(result['after']['GER']['played_index'], 2)
        game.mutations.clear()
        prepare_players(game, ['GER', 'ITA'], expected_date='1939.11.15.14')
        self.assertEqual(game.mutations, [])

    def test_wrong_date_or_running_clock_is_rejected_before_mutations(self):
        for running in (False, True):
            game = Game()
            if running:
                game.states['ITA']['paused'] = False
            with self.assertRaises(ValueError):
                prepare_players(game, ['GER', 'ITA'], expected_date='1939.11.15.14' if running else '1939.11.16.14')
            self.assertEqual(game.mutations, [])

    def test_unverified_override_stops_the_session(self):
        game = Game()
        game.set_ai = lambda *args, **kwargs: {'effect_verified': False}
        with self.assertRaisesRegex(RuntimeError, 'not observed'):
            prepare_players(game, ['GER', 'ITA'], expected_date='1939.11.15.14')


class CampaignProcessEpochTests(unittest.TestCase):
    def test_transitions_keep_the_opening_identity_and_follow_completed_turns(self):
        original = {'pid': 7, 'creation_time': 100}
        second = {'pid': 8, 'creation_time': 200}
        third = {'pid': 7, 'creation_time': 300}
        manifest = {'game_identity': original, 'turns': [
            {'index': 1, 'status': 'completed', 'final_date_raw': 127},
            {'index': 2, 'status': 'completed', 'final_date_raw': 128},
        ], 'game_process_epochs': [
            {'before_turn': 2, 'old_process': original, 'new_process': second, 'date_raw': 127},
            {'before_turn': 3, 'old_process': second, 'new_process': third, 'date_raw': 128},
        ]}
        result = campaign_process_epochs(manifest)
        self.assertEqual({key: row['new_process'] for key, row in result.items()}, {2: second, 3: third})
        self.assertEqual(manifest['game_identity'], original)
        for mutation in ({'before_turn': 2}, {'new_process': original}, {'old_process': original}, {'date_raw': 127}):
            with self.subTest(mutation=mutation):
                wrong = copy.deepcopy(manifest)
                wrong['game_process_epochs'][1].update(mutation)
                with self.assertRaises(ValueError):
                    campaign_process_epochs(wrong)
        manifest['turns'][1]['status'] = 'executing'
        with self.assertRaisesRegex(ValueError, 'no committed turn'):
            campaign_process_epochs(manifest)


class CompletedTurnReattachmentTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.execution = root / 'old_execution'
        self.execution.mkdir()
        userdir = root / 'private'
        saves = userdir / 'save games'
        saves.mkdir(parents=True)
        raw = b'HOI4txt\nplayer="ITA"\ndate="1939.12.7.2"\n'
        self.copy = saves / 'iron_turn_0123456789abcdef.hoi4'
        self.copy.write_bytes(raw)
        self.action = {'id': 'move-one', 'kind': 'division.move', 'unit_id': 1090, 'source': 770, 'target': 662}
        self.save = {'basename': self.copy.stem, 'handler_ack': {'ok': True}, 'file_verified': True,
                     'path': str(root / 'old_copy' / self.copy.name), 'bytes': len(raw),
                     'sha256': hashlib.sha256(raw).hexdigest()}
        identity = {'run_id': '0123456789abcdef', 'pid': 20, 'creation_time': 100}
        self.date_raw = 60793801
        state = {'tag': 'ITA', 'date': '1939-12-07T01:00:00', 'date_raw': self.date_raw,
                 'paused': True, 'country_index': 16, 'played_index': 16}
        effect = {'country': 'ITA', 'action_id': self.action['id'], 'kind': self.action['kind'],
                  'effect_observed_after_clock': True}
        self.plan = {'schema': SCHEMA, 'step_hours': 1,
                     'countries': [{'tag': 'ITA', 'actions': [self.action]}, {'tag': 'GER', 'actions': []}]}
        self.result = {'schema': SCHEMA, 'status': 'completed', 'date_raw': self.date_raw,
                       'remaining_budget_hours': 0, 'step_hours': 1, 'requested_step_hours': 1,
                       'initial_country_restored': 'ITA', 'effects': [effect], 'save': self.save, **identity}
        (op, wire), = action_commands('ITA', self.action)
        self.facts = [{'event': 'session', **identity},
                      {'event': 'intent', 'request_id': 'old.post', 'operation': op, 'payload': wire, 'mutation': True},
                      {'event': 'receipt', 'request_id': 'old.post', 'operation': op,
                       'result': {'ok': True, 'posted': True, 'queue_accepted': True}},
                      {'event': 'clock_effect', 'observed_hour_delta': 1, 'state': state},
                      {'event': 'after_clock_effect', **effect},
                      {'event': 'intent', 'request_id': 'old.save', 'operation': 'native_control_v1',
                       'payload': 'save ' + self.copy.stem, 'mutation': True},
                      {'event': 'receipt', 'request_id': 'old.save', 'operation': 'native_control_v1',
                       'result': self.save['handler_ack']},
                      {'event': 'save_observation', **self.save}]
        game = SimpleNamespace(pid=21, creation_time=101, journal=root / 'new_transport',
            call=Mock(return_value={'country': 'ITA', 'ok': True, 'units': [
                {'unit_id': 1090, 'handle': '0x44200000054', 'province': 770, 'path': [662]}]}),
            clock=Mock(return_value={'state': {'paused': True, 'remaining_hours': 0}}),
            country_status=Mock(return_value={'state': state}))
        loaded = {'effect_verified': True, 'loaded_setup': {'country_index': 16}}
        self.frontend = SimpleNamespace(game=game, userdir=userdir.resolve(), load_and_start=Mock(return_value=loaded))
        self.write_original()

    def write_original(self):
        for name, value in [('plan', self.plan), ('result', self.result)]:
            (self.execution / (name + '.json')).write_text(json.dumps(value), encoding='utf-8')
        (self.execution / 'audience_facts.jsonl').write_text(
            '\n'.join(json.dumps(row) for row in self.facts), encoding='utf-8')

    def test_committed_private_schedule_uses_the_last_settled_save(self):
        from private_review_clock import PLAN, completed_summary, wake

        root = self.execution.parent
        self.execution = root / 'native_turns' / 'turn_001'
        self.execution.mkdir(parents=True)
        start, midpoint, end = self.date_raw - 1, self.date_raw, self.date_raw + 1
        self.plan[PLAN] = {'start_raw': start, 'end_raw': end, 'players': {
            'ITA': {'deadline_raw': midpoint, 'wait': None}, 'GER': {'deadline_raw': None, 'wait': None},
        }}
        self.write_original()
        with self.assertRaisesRegex(ValueError, 'requires its completed campaign timeline'):
            completed_campaign_checkpoint(self.execution)

        follow = self.execution / 'private_reviews' / 'review_001'
        follow.mkdir(parents=True)
        plan = copy.deepcopy(self.plan)
        plan[PLAN]['start_raw'] = midpoint
        plan[PLAN]['players']['ITA']['deadline_raw'] = end
        plan['countries'][0]['actions'] = []
        native = copy.deepcopy(self.result)
        native.update(run_id='123456789abcdef0', date_raw=end, effects=[])
        native['save'] = {**self.save, 'basename': 'iron_turn_' + native['run_id']}
        old_clock = self.facts[3]
        facts = [
            {'event': 'session', **{key: native[key] for key in ('run_id', 'pid', 'creation_time')}},
            {**old_clock, 'state': {**old_clock['state'], 'date_raw': end, 'date': '1939-12-07T02:00:00'}},
            {**self.facts[-3], 'payload': 'save ' + native['save']['basename']},
            self.facts[-2], {'event': 'save_observation', **native['save']},
        ]
        for filename, value in (('plan', plan), ('result', native)):
            (follow / (filename + '.json')).write_text(json.dumps(value))
        (follow / 'audience_facts.jsonl').write_text('\n'.join(map(json.dumps, facts)))
        request = {'country': 'ITA', 'reason': 'hold', 'actions': []}
        requests = root / 'trials' / 'turn_001' / 'private_reviews' / 'review_001' / 'requests'
        requests.mkdir(parents=True)
        (requests / 'ITA.json').write_text(json.dumps(request))
        due = wake(self.plan[PLAN], self.result)
        summary = completed_summary(self.result, native, start, end)
        summary.update(opening_effects_date_raw=midpoint, private_review_batches={'ITA': [{
            'start_raw': midpoint, 'end_raw': end, 'reason': 'hold', 'decision': request,
            'actions': [], 'segment': 1, 'wake': due['ITA'],
        }]})
        timeline = [
            {'number': 0, 'start_raw': start, 'end_raw': midpoint, 'players_called': ['ITA', 'GER'],
             'wake': {}, 'boundary_reason': None, 'native_run_id': self.result['run_id']},
            {'number': 1, 'start_raw': midpoint, 'end_raw': end, 'players_called': ['ITA'],
             'wake': due, 'boundary_reason': None, 'native_run_id': native['run_id']},
        ]
        (self.execution / 'campaign_result.json').write_text(json.dumps(summary))
        path = self.execution / 'private_review_timeline.json'
        path.write_text(json.dumps(timeline))
        actual = completed_campaign_checkpoint(self.execution)
        self.assertEqual(actual['save'], native['save'])
        self.assertEqual(actual['date_raw'], end)
        self.assertEqual(actual['private_review_segments'], 2)
        self.assertEqual([row['action_id'] for row in actual['orders']], ['move-one'])
        timeline[1]['start_raw'] = start
        path.write_text(json.dumps(timeline))
        with self.assertRaisesRegex(ValueError, 'timeline differs'):
            completed_campaign_checkpoint(self.execution)

    def test_campaign_terminal_save_uses_its_named_base_and_original_unique_suffix(self):
        self.plan['save_basename'] = 'iron_campaign_t1'
        basename = 'iron_campaign_t1_' + self.result['run_id']
        self.save['basename'] = basename
        self.save['path'] = str(Path(self.save['path']).with_name(basename + '.hoi4'))
        self.facts[-3]['payload'] = 'save ' + basename
        self.facts[-1].update(self.save)
        self.write_original()
        self.assertEqual(completed_turn_checkpoint(self.execution)['save']['basename'], basename)
        self.plan['save_basename'] = 'iron_unrelated_t1'
        self.write_original()
        with self.assertRaisesRegex(ValueError, 'terminal save does not match'):
            completed_turn_checkpoint(self.execution)

    def test_reloads_exact_checkpoint_and_reads_fresh_handles_without_replaying(self):
        with patch('parse_save.load_save', return_value={'date': '1939.12.7.2', 'player': 'ITA'}), \
                patch('army_actions.army_observation', return_value={
                    'divisions': [{'id': 1090, 'location': 770, 'path': [662]}]}):
            report = reattach_completed_turn(self.frontend, self.execution)
            with self.assertRaises(FileExistsError):
                reattach_completed_turn(self.frontend, self.execution)
        self.assertEqual(report['status'], 'verified')
        self.assertFalse(report['old_orders_replayed'])
        self.assertEqual(report['fresh_divisions'][0]['handle'], '0x44200000054')
        self.assertEqual(report['previous_turn']['orders'][0]['action_id'], 'move-one')
        self.frontend.load_and_start.assert_called_once()
        self.assertEqual(self.frontend.load_and_start.call_args.args, (self.copy.name, 'ITA', '1939.12.7.2'))
        self.assertEqual(self.frontend.game.call.call_args.args, ('native_move', 'units ITA'))

    def test_same_date_different_save_refused_before_using_frontend(self):
        self.copy.write_bytes(self.copy.read_bytes().replace(b'ITA', b'GER'))
        with self.assertRaisesRegex(ValueError, 'exact original terminal checkpoint'):
            reattach_completed_turn(self.frontend, self.execution)
        self.frontend.load_and_start.assert_not_called()

    def test_missing_old_order_receipt_cannot_be_reconciled_as_complete(self):
        self.facts = [row for row in self.facts if not (row['event'] == 'receipt' and row['request_id'] == 'old.post')]
        self.write_original()
        with self.assertRaisesRegex(ValueError, 'no acknowledged outcome'):
            completed_turn_checkpoint(self.execution)
        self.frontend.load_and_start.assert_not_called()


if __name__ == '__main__':
    unittest.main()
