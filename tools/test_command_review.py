"""Exercise private command receipt history and the real next-decision prompt offline."""
import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from battle_review_brief import build as battle_brief
from command_review import FIELD, own_review
from maneuver_review import route_notes
from model_trial import NATIVE_BRIEF_V6, call_country, own_history
from native_campaign import compact_history
from native_information import IDENTITY, information_brief
from native_observation import _digest
from native_turn import STOP_KIND
from showrunner import settings
from story_channels import public_commentary_messages
from test_native_information import observed
from test_showrunner import CONFIG


def action(id, kind, **args):
    return dict(id=id, type=kind, args=args)


def receipt(order, *, country='AUS', status='applied', readback=None, **details):
    return {'country': country, 'action': order, 'status': status,
            'effect_status': 'full' if status == 'applied' else 'unknown',
            'verification': {'verified': status == 'applied', 'observations': readback or {}}, **details}


def terminal(order, **fields):
    return {'action_id': order['id'], 'kind': order['type'], 'country': 'AUS', **fields}


def summaries(entries, effects=(), actions=None):
    actions = actions if actions is not None else [r['action'] for r in entries]
    return own_review({'actions': entries, 'native_result': {'date_raw': 40, 'opening_effects_date_raw': 30,
                                                            'effects': effects}},
                      {'country': 'AUS', 'actions': actions}, 20)['execution']


class CommandReviewTests(unittest.TestCase):
    def test_air_scope_and_different_order_lifecycle_states(self):
        a = action('move', 'division.replace', unit_id=8, source=10, target=20, expected_path=[])
        b = action('wing', 'air.region', wing_id=102, target_region=225, expected_region=0)
        c = action('access', 'diplomacy.access.send', recipient='ITA')
        d = action('missing', 'division.move', unit_id=9, source=10, target=20)
        e = action('unread', 'division.move', unit_id=9, source=10, target=20)
        own = [receipt(a, readback={'province': 10, 'path': [20]}),
               receipt(b, readback={'region': 225, 'current': 2, 'handle': 'native-pointer'}),
               receipt(c, status='submitted', submission_verified=True),
               receipt(e, status='unknown')]
        results = summaries(own + [receipt(d, country='ITA')], actions=[a, b, c, d, e])
        self.assertEqual([r['state'] for r in results], ['ordered', 'region_set', 'submitted', 'unknown', 'unknown'])
        self.assertEqual([r['status'] for r in results], ['applied', 'applied', 'submitted', 'unknown', 'unknown'])
        self.assertEqual(results[1]['args'], {'wing_id': 102, 'target_region': 225})
        self.assertEqual(results[1]['evidence'], {'phase': 'dispatch', 'date_raw': 20, 'region': 225})
        self.assertIn('是否提供支援未知', results[1]['meaning'])
        self.assertNotIn('native-pointer', json.dumps(results))
        self.assertEqual(results[2]['evidence']['delivery_status'], 'unknown')
        self.assertFalse(results[2]['evidence']['access_effect_verified'])

    def test_position_or_witness_not_order_is_arrival(self):
        order = action('move', 'division.move', unit_id=8, source=10, target=20)
        applied = [receipt(order, readback={'province': 10, 'path': [20]})]
        for value, expected_state, date in [
            (terminal(order, observed={'province': 10, 'path': [20]}), 'ordered', 30),
            (terminal(order, observed={'province': 20, 'path': []}), 'arrived', 30),
            (terminal(order, arrival_observed_during_clock=True,
                      first_arrival={'date_raw': 25, 'observed': {'province': 20}},
                      observed={'province': 21, 'path': []}), 'arrived', 25),
            (terminal(order, effect_observed_after_clock=True), 'ordered', 20),
        ]:
            row = summaries(applied, [value])[0]
            self.assertEqual((row['state'], row['evidence']['date_raw']), (expected_state, date))
            if expected_state == 'arrived':
                self.assertIn('占领', row['meaning'])

        group = action('group', 'army.redeploy', units=[{'unit_id': 8, 'source': 10}, {'unit_id': 9, 'source': 10}], target=20)
        partial = terminal(group, observed={'units': [{'unit_id': 8, 'province': 20}]})
        row = summaries([receipt(group)], [partial])[0]
        self.assertEqual((row['state'], row['evidence']['phase']), ('ordered', 'dispatch'))

    def test_selected_stop_reports_each_path_and_current_own_combat_separately(self):
        order = action('stop-roster', STOP_KIND, expected_date=20,
                       units=[{'unit_id': i, 'source': i + 100, 'expected_path': [321]}
                              for i in (7, 8, 9)])
        at_dispatch = {'units': [{'unit_id': 7, 'province': 107, 'path': [], 'handle': 'native-pointer'},
                                 {'unit_id': 8, 'province': 108, 'path': [321]},
                                 {'unit_id': 9, 'available': False},
                                 {'unit_id': 999, 'province': 32, 'path': [32]}]}
        at_clock = {'units': [{'unit_id': 7, 'province': 107, 'path': [322]},
                              {'unit_id': 8, 'province': 108, 'path': []}]}
        effect = terminal(order, observed=at_clock, effect_observed_after_clock=False)
        entry = receipt(order, status='unknown', readback=at_dispatch)
        entry.update(effect_status='partial', queue_acknowledged=True, dispatch_date_raw=20,
                     last_segment_effect=effect, segment_date_raw=30)
        turn = {'actions': [entry], 'native_result': {'date_raw': 30, 'effects': [effect]}}
        decision = {'country': 'AUS', 'actions': [order], 'reason': '止住原路径'}
        frozen = own_review(turn, decision, 20)
        frozen_order, = frozen['execution']
        dispatch = frozen_order['stop_result']
        self.assertEqual((frozen_order['status'], frozen_order['effect_status'], frozen_order['state']),
                         ('unknown', 'partial', 'partial'))
        self.assertTrue(dispatch['queue_acknowledged'])
        self.assertEqual((dispatch['dispatch_date_raw'], dispatch['after_clock_date_raw']), (20, 30))
        self.assertEqual([r['unit_id'] for r in dispatch['members']], [7, 8, 9])
        self.assertEqual([r['dispatch']['path_status'] for r in dispatch['members']],
                         ['cleared', 'not_cleared', 'unknown'])
        self.assertEqual([r['after_clock']['path_status'] for r in dispatch['members']],
                         ['not_cleared', 'cleared', 'unknown'])
        self.assertNotIn('expected_path', json.dumps(frozen))
        self.assertNotIn('native-pointer', json.dumps(frozen))
        self.assertNotIn('combat_now', json.dumps(frozen))

        current = {**observed(), 'country': 'AUS', 'date_raw': 31, 'information_context': {},
                   'action_options': {}, 'divisions': [
                       {'id': 7, 'location': 107, 'path': []},
                       {'id': 8, 'location': 108, 'path': [], 'combat_status': 'no_active_battle'},
                       {'id': 9, 'location': 109, 'country': 'ITA', 'combat_status': 'no_active_battle'}]}
        current['army'].update(combat_observation_available=True, active_battles=[
            {'battle_id': 99, 'province_id': 321, 'role': 'attacker', 'own_division_ids': [7]},
            {'battle_id': 88, 'province_id': 12, 'role': 'defender', 'own_division_ids': [9]}])
        current['recent_history'] = [{'turn_id': 1, 'private_decision': decision,
                                      'execution': [entry], FIELD: frozen,
                                      'own_private_reviews': [{'start_raw': 20, 'reason': decision['reason'],
                                                               'decision': decision, 'actions': [entry]}]}]
        route, = route_notes(current, [order])
        self.assertIsNone(route['target'])
        self.assertEqual(route['purpose'], 'stop_current_order')
        self.assertEqual([r['source']['province'] for r in route['member_sources']], [107, 108, 109])
        for phase in ('intent', 'decision'):
            info = information_brief(current, phase, maneuver_review=True)
            battle = battle_brief(current, phase)
            results = [info['recent_outcomes'][0]['execution'][0],
                       info['own_private_reviews'][0]['execution'][0],
                       info['maneuver_review']['last_maneuver']['orders'][0]['receipt'],
                       battle['own_orders'][0]]
            for result in results:
                members = result['stop_result']['members']
                self.assertEqual(result['stop_result']['combat_date_raw'], 31)
                self.assertEqual([m['combat_now'] for m in members], [
                    {'status': 'attacking', 'battle_ids': [99]},
                    {'status': 'no_active_battle', 'battle_ids': []},
                    {'status': 'unknown', 'battle_ids': None}])
                self.assertEqual(members[0]['dispatch']['path_status'], 'cleared')
        self.assertNotIn('stop-roster', json.dumps(information_brief(current, 'diplomacy', maneuver_review=True)))
        current['army']['combat_observation_available'] = False
        battle = battle_brief(current, 'decision')
        self.assertEqual(battle['engagements'], [])
        self.assertEqual([r['combat_now']['status'] for r in battle['own_orders'][0]['stop_result']['members']],
                         ['unknown'] * 3)
        self.assertNotIn('combat_now', json.dumps(frozen))

    def test_selected_stop_with_no_dispatch_does_not_infer_effect_from_terminal(self):
        order = action('stop-roster', STOP_KIND, expected_date=20,
                       units=[{'unit_id': i, 'source': 10, 'expected_path': [11]} for i in (7, 8)])
        after = terminal(order, observed={'units': [
            {'unit_id': 7, 'province': 10, 'path': []}, {'unit_id': 8, 'province': 10, 'path': []}]})
        row = summaries([], [after], actions=[order])[0]
        self.assertEqual((row['status'], row['state']), ('unknown', 'unknown'))
        self.assertEqual([r['dispatch']['path_status'] for r in row['stop_result']['members']],
                         ['unknown', 'unknown'])
        self.assertEqual([r['after_clock']['path_status'] for r in row['stop_result']['members']],
                         ['cleared', 'cleared'])

    def test_railway_completion_needs_verified_final_level(self):
        order = action('rail', 'logistics.railway.upgrade', province_a=375, province_b=6521,
                       before={'native': 'private evidence'}, quote={'target_level': 3})
        applied = [receipt(order)]
        for proof, expected in [
            ({'status': 'completed', 'verified': True, 'completed': True, 'target_level': 3, 'actual_level': 3}, 'completed'),
            ({'status': 'in_progress', 'verified': True, 'completed': False, 'target_level': 3}, 'in_progress'),
            ({'status': 'completed', 'verified': True, 'completed': True, 'target_level': 3, 'actual_level': 2}, 'queued'),
            ({'status': 'completed', 'verified': False, 'completed': True, 'target_level': 3, 'actual_level': 3}, 'queued'),
            ({'status': 'unknown', 'verified': False}, 'queued'),
        ]:
            row = summaries(applied, [terminal(order, logistics_terminal=proof)])[0]
            self.assertEqual(row['args'], {'province_a': 375, 'province_b': 6521})
            self.assertEqual(row['state'], expected)
            if expected == 'completed':
                self.assertEqual(row['evidence'], {'phase': 'after_clock', 'date_raw': 30,
                                                   'target_level': 3, 'actual_level': 3})

    def test_next_prompt_uses_only_own_receipts_and_old_history_is_unchanged(self):
        tags = ['AUS', 'ITA']
        choices, state = {}, {}
        own_order = action('own-wing', 'air.region', wing_id=102, target_region=225)
        other_order = action('other-secret-wing', 'air.region', wing_id=999, target_region=101)
        show = settings({'native_projection_version': NATIVE_BRIEF_V6,
                         'command_review_version': 'v2', 'strict_public_context': True}, tags)
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'observations').mkdir()
            (root / 'private_decisions').mkdir()
            (root / 'public_diplomacy.json').write_text('[]', encoding='utf-8')
            for tag, order in zip(tags, (own_order, other_order)):
                state[tag] = {**observed(), 'country': tag, 'information_context': {}}
                choices[tag] = {k: state[tag][k] for k in IDENTITY} | {'actions': [order], 'reason': tag + '-secret'}
                for dirname, data in [('observations', state[tag]), ('private_decisions', choices[tag])]:
                    (root / dirname / (tag + '.json')).write_text(json.dumps(data), encoding='utf-8')
            turn = {'match_id': state['AUS']['match_id'], 'turn_id': state['AUS']['turn_id'], 'requests': choices,
                    'final_save': {'parsed_date': 'later'}, 'actions': [
                        receipt(own_order, readback={'region': 225}),
                        receipt(other_order, country='ITA', readback={'region': 101})]}
            result = root / 'decision_result.json'
            result.write_text('{}', encoding='utf-8')
            old = own_history(root, turn, 'AUS')
            self.assertNotIn(FIELD, old[-1])
            self.assertEqual(information_brief({**state['AUS'], 'recent_history': old})['recent_outcomes'][-1]['execution'][0]['effect_status'], 'full')

            result.write_text(json.dumps({'show': {'command_review_version': 'v2'}}), encoding='utf-8')
            carried = compact_history(root, turn, tags)
            future = {tag: {**state[tag], 'turn_id': state[tag]['turn_id'] + 1, 'action_options': {},
                            'recent_history': carried[tag]} for tag in tags}
            for snapshot in future.values():
                snapshot['observation_id'] = _digest({k: v for k, v in snapshot.items() if k != 'observation_id'})
            seen = {}
            def fake(config, messages):
                data = json.loads(messages[1]['content'])
                own = data['own_observation']
                tag = own['identity']['country']
                seen.setdefault(tag, []).append(data)
                if tag == 'AUS' and len(seen[tag]) == 1:
                    return {'queries': [{'collection': 'units', 'limit': 1}]}, {'requested_model': config['model']}
                return {'identity': own['identity'], 'actions': [], 'reason': '维持部署'}, {'requested_model': config['model']}
            with patch('model_trial.complete', side_effect=fake):
                for tag in tags:
                    call_country(root / 'next', CONFIG, future[tag], 'decision', [], tags=tags, show_config=show)
            self.assertEqual([p['own_observation']['recent_outcomes'][-1]['execution'][0]['state'] for p in seen['AUS']],
                             ['region_set', 'region_set'])
            self.assertNotIn('other-secret-wing', json.dumps(seen['AUS']))
            self.assertNotIn('own-wing', json.dumps(seen['ITA']))
            self.assertNotIn('own-wing', json.dumps(information_brief(future['AUS'], 'diplomacy')))
            self.assertNotIn('own-wing', public_commentary_messages(future['AUS'], [])[1]['content'])
            forged = copy.deepcopy(future['AUS'])
            forged['recent_history'][-1][FIELD]['country'] = 'ITA'
            with self.assertRaisesRegex(ValueError, 'another country'):
                information_brief(forged)


if __name__ == '__main__':
    unittest.main()
