"""Normal decisions: owned native pool, quoted fee, exact seal and independent status."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

from management_candidates import capture_management, native_query_collections
from native_game import MANAGEMENT_MODULES, management_snapshot, DECISION_ORDER_CONSTRAINT
from native_observation import merge_proposal_candidates, validate_request
from native_proposals import build_player_proposals
from native_rpc import NativeRpcError
from native_turn import NativeTurn, validate_plan
from test_management_execution import ManagementGame
from test_native_turn import plan
from test_native_proposals import proposal_snapshot
from test_native_observation import observe, request


def decision_row():
    return {'id': 'ordinary.decision', 'country_candidate': True, 'targeted': False,
            'mission': False, 'visible': True, 'can_execute': True, 'taken': False, 'timed': False,
            'cost_raw': 5000000, 'cost_known': True}


def wire(tag, date, pp, row, *, inspect=False):
    result = {'snapshot': {'tag': tag, 'date_raw': date, 'paused': True, 'political_power_raw': pp}}
    result['decision' if inspect else 'decisions'] = copy.deepcopy(row) if inspect else [copy.deepcopy(row)]
    return result


class DecisionGame(ManagementGame):
    def __init__(self, *, unknown=False):
        super().__init__(); self.row = decision_row(); self.decision_unknown = unknown
        self.journal = Path(tempfile.gettempdir()) / 'iron-decision-test-unused-journal'

    def country_status(self, tag, *, request_id):
        return {'state': {'tag': tag, 'country_index': self.index[tag], 'played_index': self.index[self.played],
                          'date_raw': self.date, 'paused': True}}

    def call(self, op, payload='', *, request_id):
        if op != MANAGEMENT_MODULES['decisions']:
            return super().call(op, payload, request_id=request_id)
        self.calls.append((op, payload, request_id)); words = payload.split()
        if payload == 'status':
            return {'operation': op, 'ready': True, 'abi_ready': True, 'live_validated': True,
                    'normal_command_queue': True, 'ordinary_decision_select': True}
        assert words[1] == self.played
        if words[0] in ('list', 'inspect'):
            return wire(words[1], self.date, self.pp, self.row, inspect=words[0] == 'inspect')
        self.assert_guard(words)
        post = words[0] == 'post'
        if post and self.decision_unknown:
            raise NativeRpcError('unknown selection', request_id=request_id, outcome='unknown')
        if post:
            self.pp -= self.row['cost_raw']; self.row.update(taken=True, can_execute=False)
        return {'constructed_verified': True, 'can_execute': True, 'posted': post, 'queue_accepted': post}

    def assert_guard(self, words):
        assert int(words[2]) == self.date and int(words[3]) == self.pp
        assert int(words[4]) == self.row['cost_raw'] and words[5] == self.row['id']
        assert self.row['country_candidate'] and not self.row['targeted'] and not self.row['mission']


def selection(date=60762746):
    return {'id': 'decision', 'kind': 'decision.select', 'decision': 'ordinary.decision',
            'expected_date': date, 'expected_pp_raw': 30000000, 'expected_cost_raw': 5000000}


class DecisionExecutionTests(unittest.TestCase):
    def test_native_turn_records_selection_not_arbitrary_script_completion(self):
        game = DecisionGame(); candidate = plan(); candidate['enable_management_actions'] = True
        candidate['countries'][0]['actions'] = [selection()]
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / 'turn'
            result = NativeTurn(game, candidate, out, poll_interval=0).run()
            facts = [json.loads(line) for line in (out / 'audience_facts.jsonl').read_text().splitlines()]
        self.assertEqual(game.pp, 25000000)
        self.assertTrue(result['effects'][0]['effect_observed_after_clock'])
        effect = next(row for row in facts if row['event'] == 'action_effect')
        self.assertFalse(effect['script_effects_verified'])
        self.assertEqual(effect['verified_field'], 'native_decision_status_and_immediate_political_power')
        payloads = [payload for op, payload, _ in game.calls if op == MANAGEMENT_MODULES['decisions']]
        self.assertEqual(sum(p.startswith('post ') for p in payloads), 1)
        self.assertLess(next(i for i,p in enumerate(payloads) if p.startswith('build ')), next(i for i,p in enumerate(payloads) if p.startswith('post ')))

    def test_no_pool_targeted_unknown_fee_and_stale_guards_never_post_or_advance(self):
        for field, value in [('country_candidate', False), ('targeted', True), ('mission', True),
                             ('cost_known', False), ('cost_raw', 5000001), ('taken', True)]:
            game = DecisionGame(); game.row[field] = value
            candidate = plan(); candidate['enable_management_actions'] = True; candidate['countries'][0]['actions'] = [selection()]
            with tempfile.TemporaryDirectory() as folder, self.assertRaises(RuntimeError):
                NativeTurn(game, candidate, Path(folder) / 'turn', poll_interval=0).run()
            self.assertFalse(any(p.startswith(('post ', 'step ')) for _,p,_ in game.calls))
        game = DecisionGame(unknown=True); candidate = plan(); candidate['enable_management_actions'] = True
        candidate['countries'][0]['actions'] = [selection()]
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(NativeRpcError): NativeTurn(game, candidate, Path(folder) / 'turn', poll_interval=0).run()
        self.assertEqual(sum(p.startswith('post ') for _,p,_ in game.calls), 1)
        self.assertFalse(any(p.startswith('step ') for _,p,_ in game.calls))

    def test_capture_proposals_quote_from_frozen_pool_and_query_exact_inventory(self):
        game = DecisionGame(); game.date = 100
        def call(method, *args): return getattr(game, method)(*args, request_id='capture')
        blocks = capture_management(call, 'AUS', 100,
            [{'type': 'decision.select', 'args': {'decision': 'ordinary.decision'}}], 1)
        candidate = blocks['decisions']['candidates'][0]
        self.assertEqual(candidate['args']['expected_cost_raw'], 5000000)
        self.assertEqual(native_query_collections(blocks)['native_decisions'][0]['id'], 'ordinary.decision')
        self.assertFalse(any(p.startswith('post ') for _,p,_ in game.calls))

    def test_v6_native_target_is_sealed_with_fee_and_shared_pp_conflicts(self):
        game = DecisionGame(); game.date = 100; raw = proposal_snapshot()
        capability = game.call(MANAGEMENT_MODULES['decisions'], 'status', request_id='cap')
        raw['management_native']['decisions'] = {'capabilities': capability,
            'state': wire('AUS', 100, game.pp, game.row), 'candidates': [], 'coverage': {}}
        own = observe(snapshots=raw, enable_management_actions=True)
        targets = [{'type': 'decision.select', 'args': {'decision': 'ordinary.decision'}},
                   {'type': 'politics.law', 'args': {'idea': 'new_law'}}]
        with tempfile.TemporaryDirectory() as folder:
            game.journal = Path(folder) / 'journals'
            record = build_player_proposals(game, folder, 'AUS', targets, own,
                request_prefix='prop.t001.AUS', audit_context={'base_observation': own, 'native_snapshot': raw})
        self.assertEqual([r['status'] for r in record['results']], ['built', 'rejected'])
        proposed = merge_proposal_candidates(own, record)
        self.assertIn(DECISION_ORDER_CONSTRAINT, proposed['management_order_constraints'])
        chosen = record['accepted_candidates'][0]
        self.assertEqual(validate_request(request(proposed, [chosen]), proposed), [chosen])
        candidate = plan(); candidate['enable_management_actions'] = True
        law = {'id':'law','kind':'politics.law','expected_idea':'old_law','idea':'new_law',
               'expected_date':60762746,'expected_pp_raw':30000000,'expected_cost_raw':15000000}
        candidate['countries'][0]['actions'] = [selection(), law]
        with self.assertRaises(ValueError): validate_plan(candidate)
        with self.assertRaises(ValueError): management_snapshot('decisions', {'snapshot': {'tag': 'ITA', 'country': 'GER'}, 'decisions': []})


if __name__ == '__main__': unittest.main()
