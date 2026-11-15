"""Military lifecycle execution, frozen proposal binding and instance tracking."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

import native_production_actions as lc
from native_game import management_snapshot
from native_turn import NativeTurn, validate_plan
from native_rpc import NativeRpcError
from test_management_execution import ManagementGame
from test_native_turn import plan


class LifecycleGame(ManagementGame):
    pid, creation_time = 123, 7
    def __init__(self, *, unknown=False, replace_instance=False):
        super().__init__(); self.unknown = unknown; self.replace_instance = replace_instance
        self.lines[0].update(native_type=56, equipment_variant={'handle': '0x6800000046'})
        self.lines[1].update(native_type=57, equipment_variant=None)
        self.models = [{'handle': key, 'factory_category': category, 'factory_category_known': True}
                       for key, category in [('0x6800000046', 'military'), ('0x6900000046', 'military'), ('0x6b000000046', 'naval')]]

    def state(self):
        return {'country': 'AUS', 'date_raw': self.date, 'paused': True, 'played': True,
                'queue_count': len(self.lines), 'lines': copy.deepcopy(self.lines), 'models': copy.deepcopy(self.models)}

    def raw(self):
        s = self.state(); s.pop('models')
        return {'snapshot': s, 'catalog': {'ok': True, 'country': 'AUS', 'date_raw': self.date, 'paused': True,
                                           'complete_for_native_pool': True, 'models': copy.deepcopy(self.models)}}

    def capabilities(self):
        return {'operation': lc.OPERATION, 'ready': True, 'abi_ready': True, 'live_validated': True,
                'normal_command_queue': True, **{key: True for key in lc.FEATURES.values()}}

    def country_status(self, tag, *, request_id):
        result = self.call('native_control_v1', 'status ' + tag, request_id=request_id)
        result['state']['tag'] = tag
        return result

    def call(self, op, payload='', *, request_id):
        if op != lc.OPERATION:
            result = super().call(op, payload, request_id=request_id)
            if self.replace_instance and op == 'native_clock_v1' and payload.startswith('step '):
                self.lines[-1]['handle'] = '0x400000038'
            return result
        self.calls.append((op, payload, request_id)); w = payload.split()
        if w[0] == 'status': return self.capabilities()
        if w[0] == 'list': return {'snapshot': self.raw()['snapshot']}
        if w[0] == 'models': return self.raw()['catalog']
        posted = w[0].endswith('_post')
        if posted and self.unknown: raise NativeRpcError('lost receipt', request_id=request_id, outcome='unknown')
        if posted:
            if w[0] == 'line_add_post':
                self.lines.append({'handle': '0x300000038', 'native_type': 56, 'priority': len(self.lines),
                                   'requested_factories': 1, 'active_factories': 0, 'equipment_variant': {'handle': w[4]}})
            elif w[0] == 'line_model_post':
                next(row for row in self.lines if row['handle'] == w[3])['equipment_variant'] = {'handle': w[7]}
            else:
                self.lines = [row for row in self.lines if row['handle'] != w[3]]
                for i, row in enumerate(self.lines): row['priority'] = i
        return {'constructed_verified': True, 'can_execute': True, 'posted': posted, 'queue_accepted': posted}


def lifecycle_plan(game, kind, target):
    p = plan(); p['enable_management_actions'] = True
    p['countries'][0]['actions'] = [{'id': 'lifecycle', 'kind': kind, **lc.bind(kind, target, game.state())}]
    return p


class LifecycleExecutionTests(unittest.TestCase):
    def test_add_model_remove_observe_structure_and_track_created_instance(self):
        cases = [(lc.ADD, {'target_variant_handle': '0x6900000046', 'manufacturer_selection': 'none'}),
                 (lc.MODEL, {'line_handle': '0x100000038', 'target_variant_handle': '0x6900000046'}),
                 (lc.REMOVE, {'line_handle': '0x100000038'})]
        for kind, target in cases:
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as folder:
                game = LifecycleGame(); p = lifecycle_plan(game, kind, target)
                result = NativeTurn(game, p, Path(folder)/'turn', poll_interval=0).run()
                self.assertEqual(result['status'], 'completed')
                self.assertTrue(result['effects'][0]['effect_observed_after_clock'])
                facts = [json.loads(row) for row in (Path(folder)/'turn/audience_facts.jsonl').read_text().splitlines()]
                effect = next(row for row in facts if row['event'] == 'action_effect')
                self.assertTrue(effect['effect_verified'])
                if kind == lc.ADD: self.assertEqual(effect['created_line_handle'], '0x300000038')
        game = LifecycleGame(replace_instance=True)
        with tempfile.TemporaryDirectory() as folder:
            result = NativeTurn(game, lifecycle_plan(game, *cases[0]), Path(folder)/'turn', poll_interval=0).run()
        self.assertFalse(result['effects'][0]['effect_observed_after_clock'])

    def test_stale_naval_and_batch_conflicts_reject_before_post(self):
        game = LifecycleGame()
        with self.assertRaises(ValueError): lc.bind(lc.ADD, {'target_variant_handle': '0x6b000000046', 'manufacturer_selection': 'none'}, game.state())
        with self.assertRaises(ValueError): lc.bind(lc.REMOVE, {'line_handle': '0x200000039'}, game.state())
        p = lifecycle_plan(game, lc.REMOVE, {'line_handle': '0x100000038'})
        p['countries'][0]['actions'].append({'id': 'other', 'kind': 'production.factories', 'line_handle': '0x200000039',
            'expected_requested': 4, 'delta': 1, 'expected_date': game.date})
        with self.assertRaises(ValueError): validate_plan(p)
        args = lc.bind(lc.REMOVE, {'line_handle': '0x100000038'}, game.state()); game.lines[0]['requested_factories'] += 1
        with self.assertRaises(ValueError): lc.baseline(lc.REMOVE, args, game.state())

    def test_unknown_post_never_repeats_or_advances(self):
        game = LifecycleGame(unknown=True)
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder)/'turn'; p = lifecycle_plan(game, lc.REMOVE, {'line_handle': '0x100000038'})
            with self.assertRaises(NativeRpcError): NativeTurn(game, p, output, poll_interval=0).run()
            with self.assertRaises(FileExistsError): NativeTurn(game, p, output, poll_interval=0).run()
        self.assertEqual(sum(payload.startswith('line_remove_post') for _, payload, _ in game.calls), 1)
        self.assertFalse(any(payload.startswith('step ') for _, payload, _ in game.calls))

    def test_proposals_queries_and_labels_bind_only_native_qualified_models(self):
        from test_native_proposals import proposal_snapshot
        from test_native_observation import observe
        from native_proposals import build_player_proposals
        from native_information import frozen_query
        from native_observation import IDENTITY
        game = LifecycleGame(); game.date = 100
        raw = proposal_snapshot(); raw['management_native'][lc.MODULE] = {'state': game.raw(), 'capabilities': game.capabilities(),
            'candidates': [], 'coverage': {'mode': 'explicit_proposal_subset', 'exhaustive': False}}
        own = observe(snapshots=raw, enable_management_actions=True)
        with tempfile.TemporaryDirectory() as folder:
            game.journal = Path(folder)/'native_requests'
            result = build_player_proposals(game, Path(folder)/'proposals', 'AUS',
                                           [{'type': lc.ADD, 'args': {'target_variant_handle': '0x6900000046', 'manufacturer_selection': 'none'}}], own,
                                           request_prefix='test.lifecycle', audit_context={'base_observation': own, 'native_snapshot': raw})
        self.assertEqual(len(result['accepted_candidates']), 1)
        query = frozen_query(own, {key: own[key] for key in IDENTITY}, {'collection': 'native_production_models'})
        self.assertEqual(query['total'], 3)
        labels = lc.model_labels({'equipments': {'own': {'id': {'id': 105, 'type': 70}}, 'foreign': {'id': {'id': 999, 'type': 70}}}}, game.state(), {'own': 'Own model'})
        self.assertEqual(labels, [{'id': '0x6900000046', 'type_id': 'own', 'name': 'Own model'}])
        self.assertEqual(management_snapshot(lc.MODULE, game.raw())['models'], game.models)


if __name__ == '__main__': unittest.main()
