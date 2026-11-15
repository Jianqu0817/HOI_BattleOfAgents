"""Stateful construction queue integration without a game or a model call."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

from native_game import management_payload
from native_turn import NativeTurn, validate_plan
from native_rpc import NativeRpcError
from management_candidates import capture_management
from test_management_execution import ManagementGame
from test_native_turn import plan


class ConstructionGame(ManagementGame):
    def __init__(self, *, unknown=False):
        super().__init__(); self.unknown = unknown
        self.construction = [
            {'handle': '0x10000003b', 'kind': 'building_construction', 'priority': 0, 'amount_raw': 1},
            {'handle': '0x20000003b', 'kind': 'building_construction', 'priority': 1, 'amount_raw': 3}]

    def call(self, op, payload='', *, request_id):
        if op != 'native_construction_v2': return super().call(op, payload, request_id=request_id)
        self.calls.append((op, payload, request_id)); words = payload.split()
        if words[0] == 'status':
            return {'operation': op, 'ready': True, 'abi_ready': True, 'live_validated': True,
                    'normal_command_queue': True, 'construction_priority': True, 'construction_remove': True}
        assert words[1] == self.played
        before = {'country': words[1], 'date_raw': self.date, 'paused': True, 'lines': copy.deepcopy(self.construction)}
        if words[0] == 'list': return {'snapshot': before}
        line = next(r for r in self.construction if r['handle'] == words[3])
        build = words[0].endswith('_build'); value = int(words[5])
        field = 'priority' if 'priority' in words[0] else 'amount_raw'
        assert line[field] == int(words[4])
        if not build:
            if self.unknown and field == 'amount_raw':
                raise NativeRpcError('unknown', request_id=request_id, outcome='unknown')
            if field == 'priority':
                self.construction.remove(line); self.construction.insert(value, line)
            else:
                line['amount_raw'] -= value
                if line['amount_raw'] == 0: self.construction.remove(line)
            for i, row in enumerate(self.construction): row['priority'] = i
        return {'constructed_verified': True, 'can_execute': True, 'posted': not build, 'queue_accepted': not build}


def construction_plan(*, full_remove=False):
    p = plan(); p['enable_management_actions'] = True
    p['countries'][0]['actions'] = [
        {'id': 'reorder', 'kind': 'construction.priority', 'line_handle': '0x10000003b',
         'expected_priority': 0, 'priority': 1, 'expected_date': 60762746},
        {'id': 'remove', 'kind': 'construction.remove', 'line_handle': '0x20000003b',
         'expected_amount': 3, 'amount': 3 if full_remove else 1, 'expected_date': 60762746}]
    return p


class ConstructionExecutionTests(unittest.TestCase):
    def test_partial_and_full_removal_reorder_effects_and_whole_queue_diff(self):
        for full in (False, True):
            game = ConstructionGame()
            with tempfile.TemporaryDirectory() as td:
                out = Path(td) / 'turn'
                result = NativeTurn(game, construction_plan(full_remove=full), out, poll_interval=0).run()
                facts = [json.loads(s) for s in (out / 'audience_facts.jsonl').read_text().splitlines()]
            # The removed line renumbers the priority of the retained line after a full removal.
            self.assertTrue(next(r for r in result['effects'] if r['kind'] == 'construction.remove')['effect_observed_after_clock'])
            changed = [r for r in facts if r['event'] == 'action_effect']
            self.assertTrue(all(r['effect_verified'] for r in changed))
            self.assertTrue(all(r['construction_completed'] is False for r in changed))
            self.assertEqual(len(changed[0]['construction_before']['lines']), 2)
            if full: self.assertEqual(len(game.construction), 1)
            else: self.assertEqual(next(r for r in game.construction if r['handle'] == '0x20000003b')['amount_raw'], 2)

    def test_order_stale_and_unknown_do_not_dispatch_new_orders_or_advance(self):
        p = construction_plan(); p['countries'][0]['actions'].reverse()
        with self.assertRaisesRegex(ValueError, 'must precede'): validate_plan(p)
        p = construction_plan(); p['countries'][0]['actions'][1]['expected_amount'] = 4
        game = ConstructionGame()
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaisesRegex(RuntimeError, 'baseline'): NativeTurn(game, p, Path(td)/'turn').run()
        self.assertFalse(any(q.startswith('construction_priority_post') for _, q, _ in game.calls))
        game = ConstructionGame(unknown=True)
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)/'turn'
            with self.assertRaises(NativeRpcError): NativeTurn(game, construction_plan(), out).run()
            with self.assertRaises(FileExistsError): NativeTurn(game, construction_plan(), out).run()
        self.assertFalse(any(q.startswith('step ') for _, q, _ in game.calls))

    def test_default_capture_does_not_require_new_backend_and_explicit_proposals_bind_current_state(self):
        game = ConstructionGame()
        def call(method, *args):
            assert method == 'call'
            return game.call(*args, request_id='offline')
        legacy = capture_management(call, 'AUS', game.date, [], 1)
        self.assertNotIn('construction', legacy)
        proposals = [{'type': 'construction.remove', 'args': {'line_handle': '0x20000003b', 'amount': 1}}]
        blocks = capture_management(call, 'AUS', game.date, proposals, 1)
        candidate = blocks['construction']['candidates'][0]
        self.assertEqual(candidate['args']['expected_amount'], 3)
        self.assertEqual(candidate['args']['expected_date'], game.date)
        operation, payload = management_payload('AUS', candidate['type'], candidate['args'], build=True)
        self.assertEqual(operation, 'native_construction_v2')
        self.assertIn('construction_remove_build', payload)
        self.assertEqual(game.construction[1]['amount_raw'], 3)


if __name__ == '__main__': unittest.main()
