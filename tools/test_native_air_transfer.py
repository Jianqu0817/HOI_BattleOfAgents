import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import native_air_transfer as transfer
import native_air_navy_actions as actions
from test_air_navy_execution import SeaAirGame, make_case
from test_native_air_navy_actions import capabilities
from native_turn import NativeTurn
from native_information import frozen_query
from native_observation import IDENTITY


class TransferGame(SeaAirGame):
    def __init__(self, *, arrive=False, unknown=False):
        super().__init__(actions.TRANSFER)
        self.arrive = arrive
        self.unknown = unknown
        self.posts = 0
        self.parsed['states'] = {
            '1': dict(owner='AUS', buildings=dict(air_base=dict(healthy_levels=1))),
            '2': dict(owner='AUS', buildings=dict(air_base=dict(healthy_levels=2))),
            '3': dict(owner='ENG', buildings=dict(air_base=dict(healthy_levels=99)))}
        self.parsed['strategic_air']['air_base'] = [dict(id=dict(id=1), state=1), dict(id=dict(id=2), state=2)]

    def raw_policy(self, tag, kind):
        wings = copy.deepcopy(self.air_rows)
        for wing in wings:
            wing['aircraft_count'] = wing.pop('split_basis')
        return dict(ok=True, operation=transfer.OPERATION, country=tag, date_raw=self.date,
                    paused=True, played=True, wings=wings)

    def catalog(self):
        return dict(ok=True, bases=[dict(handle=f'0x{i}00000041', state_id=i, kind='ground') for i in (1, 2, 3)])

    def projection(self):
        bases, labels = transfer.project(self.parsed, self.raw_policy('AUS', actions.TRANSFER), self.catalog(), 'AUS')
        return dict(bases=bases, wing_labels=labels)

    def _dispatch(self, op, payload, request_id):
        if op != transfer.OPERATION:
            result = super()._dispatch(op, payload, request_id)
            if op == 'native_clock_v1' and payload.startswith('step ') and self.arrive:
                for wing in self.air_rows:
                    if wing['destination_handle'] != '0x0':
                        wing['base_handle'] = wing['destination_handle']
                        wing['destination_handle'] = '0x0'
            return result
        self.calls.append((op, payload, request_id))
        words = payload.split()
        if words[0] == 'status':
            return capabilities(actions.TRANSFER)
        if words[0] == 'list':
            return self.raw_policy(words[1], actions.TRANSFER)
        if words[0] == 'bases':
            return self.catalog()
        assert words[0] in ('build_transfer', 'post_transfer')
        wing = self.air_rows[0]
        assert (words[3], words[4], words[5]) == (wing['handle'], wing['base_handle'], wing['destination_handle'])
        posted = words[0] == 'post_transfer'
        if posted:
            self.posts += 1
            wing['destination_handle'] = words[6]
            if self.unknown:
                from native_rpc import NativeRpcError
                raise NativeRpcError('unknown original transfer Post', request_id=request_id, outcome='unknown')
        return dict(constructed_verified=True, can_execute=True, posted=posted, queue_accepted=posted,
                    scope='wing', effect_status='unknown', target_base_handle=words[6])


class TransferTests(unittest.TestCase):
    def test_own_facilities_filtered_before_query_and_count_identity_bound(self):
        game = TransferGame()
        values = game.projection()
        self.assertEqual([r['state_id'] for r in values['bases']], [1, 2])
        self.assertNotIn('99', json.dumps(values))
        raw = game.raw_policy('AUS', actions.TRANSFER)
        raw['wings'][0]['aircraft_count'] = 79
        with self.assertRaisesRegex(ValueError, 'count'):
            transfer.project(game.parsed, raw, game.catalog(), 'AUS')

    def test_mission_ready_binding_requires_landed_nonempty_wing_at_known_own_airport(self):
        game = TransferGame()
        block = dict(state=game.raw_policy('AUS', actions.TRANSFER), **game.projection())
        binding = transfer.stationary_ground_wing(block, 'AUS', 100, 1)
        self.assertEqual(binding, {'wing_handle': '0x100000045', 'base_handle': '0x100000041'})
        self.assertTrue(transfer.verify_stationary_ground_wing(block['state'], 'AUS', 100, 1, binding))

        for field, changed_value, error in (
                ('destination_handle', '0x200000041', 'arrive'),
                ('base_handle', '0x200000041', 'changed'),
                ('aircraft_count', 0, 'nonempty')):
            fresh = copy.deepcopy(block['state'])
            fresh['wings'][0][field] = changed_value
            with self.assertRaisesRegex(ValueError, error):
                transfer.verify_stationary_ground_wing(fresh, 'AUS', 100, 1, binding)
        with self.assertRaisesRegex(ValueError, 'paused own'):
            transfer.verify_stationary_ground_wing(block['state'], 'AUS', 101, 1, binding)

        no_operational_airport = copy.deepcopy(block)
        no_operational_airport['bases'][0]['healthy_levels'] = 0
        with self.assertRaisesRegex(ValueError, 'healthy own'):
            transfer.stationary_ground_wing(no_operational_airport, 'AUS', 100, 1)
        unconfirmed_arrival = copy.deepcopy(block)
        unconfirmed_arrival['wing_labels']['0x100000045']['destination_state'] = 2
        with self.assertRaisesRegex(ValueError, 'matching save'):
            transfer.stationary_ground_wing(unconfirmed_arrival, 'AUS', 100, 1)

    def test_player_choice_needs_only_wing_and_state_and_rejects_unrequested_foreign_base(self):
        game = TransferGame()
        block = dict(state=game.raw_policy('AUS', actions.TRANSFER), capabilities=capabilities(actions.TRANSFER), **game.projection())
        args = actions.bind(actions.TRANSFER, dict(wing_handle='0x100000045', target_state_id=2), block, 'AUS', 100)
        self.assertEqual(actions.payload('AUS', actions.TRANSFER, args, build=True),
            (transfer.OPERATION, 'build_transfer AUS 100 0x100000045 0x100000041 0x0 0x200000041 normal'))
        with self.assertRaises(ValueError):
            actions.bind(actions.TRANSFER, dict(wing_handle='0x100000045', target_state_id=3), block, 'AUS', 100)
        changed = copy.deepcopy(args)
        changed['target_base']['owner'] = 'ENG'
        with self.assertRaises(ValueError):
            actions.payload('AUS', actions.TRANSFER, changed)

    def test_native_capacity_enriches_an_operational_destination_without_making_load_a_veto(self):
        game = TransferGame()
        raw = game.raw_policy('AUS', actions.TRANSFER)
        game.parsed['states']['2']['buildings']['air_base'] = {'level': 2, 'healthy_levels': 0}
        later = {'state_id':2, 'base_handle':'0x200000041', 'operational':True,
                 'capacity_aircraft':200, 'assigned_aircraft':170, 'own_inbound_aircraft':0}
        load = {'ok':True, 'operation':transfer.OPERATION, 'country':'AUS', 'date_raw':100,
                'basis':transfer.LOAD_BASIS, 'bases':[later]}
        bases, _ = transfer.project(game.parsed, raw, game.catalog(), 'AUS', load=load)
        target = {'wing_handle':'0x100000045', 'target_state_id':2}
        args = transfer.bind(target, {'state':raw, 'bases':bases}, 'AUS', 100)
        result = transfer.forecast(args)
        self.assertEqual(result['projected_over_capacity_aircraft'],
                         170 + raw['wings'][0]['aircraft_count'] - 200)
        self.assertTrue(result['capacity_is_advisory'])
        receipt = dict(ok=True, constructed_verified=True, can_execute=True, posted=False, queue_accepted=False,
                       scope='wing', before=raw['wings'][0], target_base_handle=later['base_handle'],
                       target_airport_load=later)
        self.assertTrue(transfer.matches_receipt(args, receipt, posted=False))
        receipt['target_airport_load'] = {**later, 'state_id':3}
        self.assertFalse(transfer.matches_receipt(args, receipt, posted=False))
        args['target_base']['operational'] = False
        with self.assertRaises(ValueError):
            transfer.payload('AUS', args)

    def test_player_chain_distinguishes_in_transit_from_arrival_and_replays_both_audits(self):
        from native_proposal_audit import audit_proposal_revision
        from verify_native_campaign import audit_native_execution
        from verify_campaign import Audit
        for arrive in (False, True):
            with self.subTest(arrive=arrive), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                game = TransferGame(arrive=arrive)
                target = dict(wing_handle='0x100000045', target_state_id=2)
                raw, own, record, revised, plan, _, _ = make_case(game, actions.TRANSFER, root, target=target, block_extra=game.projection())
                record.update(proposed_observation=revised, proposed_identity={k: revised[k] for k in IDENTITY},
                    revision=dict(base_observation_id=own['observation_id'], proposed_observation_id=revised['observation_id'],
                                  added_candidate_ids=revised['proposal_revision']['added_candidate_ids']))
                query = frozen_query(own, {k: own[k] for k in IDENTITY}, dict(collection='native_air_transfer_bases', limit=50))
                self.assertEqual(query['total'], 2)
                for name, value in [('native_proposals/AUS.json', record), ('native_proposals/base/AUS.json', own),
                                    ('model_calls/native_request_AUS.json', dict(response=dict(proposals=[dict(type=actions.TRANSFER, args=target)])))]:
                    path = root / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(json.dumps(value), encoding='utf-8')
                identity = dict(pid=game.pid, creation_time=game.creation_time)
                rid = 'sea.fake.p01.build'
                op, wire = actions.payload('AUS', actions.TRANSFER, record['accepted_candidates'][0]['args'], build=True)
                journals = {rid: dict(intent={**identity, 'operation': op, 'payload': wire, 'request_id': rid},
                    receipt=dict(ok=True, id=rid, thread_id=10, main_thread_id=10, result=record['results'][0]['build_receipt']))}
                audit = Audit(root)
                audit_proposal_revision(audit, root, revised, raw, journals, identity, 'transfer')
                self.assertTrue(all(c['status'] == 'passed' for c in audit.checks), audit.checks)
                result = NativeTurn(game, plan, root / 'turn', poll_interval=0).run()
                self.assertEqual(game.posts, 1)
                self.assertEqual(result['status'], 'completed')
                self.assertEqual(result['effects'][0]['arrival_status'], 'arrived' if arrive else 'in_transit')
                self.assertEqual(result['effects'][0]['arrival_verified'], arrive)
                facts = [json.loads(line) for line in (root / 'turn/audience_facts.jsonl').read_text(encoding='utf-8').splitlines()]
                immediate = next(r for r in facts if r['event'] == 'action_effect')
                self.assertEqual(immediate['arrival_status'], 'in_transit')
                self.assertFalse(immediate['stock_save_verified'])
                self.assertTrue(immediate['transfer_order_verified'])
                intents = [r for r in facts if r['event'] == 'intent']
                receipts = {r['request_id']: r for r in facts if r['event'] == 'receipt'}
                journals = {r['request_id']: dict(intent={**identity, 'operation': r['operation'], 'payload': r['payload'], 'request_id': r['request_id']},
                    receipt=dict(ok=True, id=r['request_id'], thread_id=10, main_thread_id=10, result=receipts[r['request_id']]['result'])) for r in intents}
                audited = copy.deepcopy(result)
                audited['save'].update(file_verified=True, path='synthetic.hoi4', sha256='synthetic')
                compat = dict(actions=[dict(country='AUS', action=record['accepted_candidates'][0], status='applied', effect_status='full', verification=dict(observations=immediate['observed']),
                    native_receipt=immediate['sea_air_post_receipt'],affected_resources=[list(x)for x in actions.resources(actions.TRANSFER,immediate['action'])],
                    cost_status='unknown',support_status='unknown',arrival_status='arrived'if arrive else'in_transit',arrival_verified=arrive,transfer_order_verified=True)], final_save=dict(sha256='synthetic'))
                audit = Audit(root)
                audit_native_execution(audit, root, root / 'turn', plan, audited, compat, journals, identity, 'transfer', skip_save_bytes=True)
                self.assertTrue(all(c['status'] == 'passed' for c in audit.checks), audit.checks)
                audited['effects'][0]['arrival_status'] = 'arrived' if not arrive else 'in_transit'
                audit = Audit(root)
                audit_native_execution(audit, root, root / 'turn', plan, audited, compat, journals, identity, 'transfer', skip_save_bytes=True)
                self.assertTrue(any(c['status'] == 'failed' for c in audit.checks))

    def test_unknown_post_never_retries_or_advances_time(self):
        with tempfile.TemporaryDirectory() as folder:
            game = TransferGame(unknown=True)
            _, _, _, _, plan, _, _ = make_case(game, actions.TRANSFER, Path(folder),
                target=dict(wing_handle='0x100000045', target_state_id=2), block_extra=game.projection())
            with self.assertRaises(Exception):
                NativeTurn(game, plan, Path(folder) / 'turn', poll_interval=0).run()
            self.assertEqual(game.posts, 1)
            self.assertFalse(any(op == 'native_clock_v1' and payload.startswith('step ') for op, payload, _ in game.calls))

    def test_capture_is_optin_filters_before_freezing_and_parses_once(self):
        from native_capture import capture, _save_date
        from test_native_capture import NativeCaptureTests
        fixture = NativeCaptureTests()
        fixture.setUp()
        try:
            game = TransferGame()
            game.date = 60762795
            calls = []
            def call(op, wire, **kwargs):
                calls.append((op, wire))
                if wire == 'status':
                    return capabilities(actions.TRANSFER)
                if wire.startswith('list '):
                    return game.raw_policy(wire.split()[1], actions.TRANSFER)
                if wire.startswith('bases '):
                    return game.catalog()
                raise AssertionError((op, wire))
            fixture.game.call = call
            material = copy.deepcopy(game.parsed)
            material['date'] = _save_date(fixture.game.country_status('AUS')['state'])
            material['countries']['ITA'] = copy.deepcopy(material['countries']['AUS'])
            material['strategic_air']['ITA'] = copy.deepcopy(material['strategic_air']['AUS'])
            with tempfile.TemporaryDirectory() as folder, patch('native_capture.read_world', return_value=fixture.world()), patch('parse_save.load_save', return_value=material) as parse:
                default = capture(fixture.game, ['AUS', 'ITA'], Path(folder) / 'off', 'm', 1, map_context={})
                self.assertEqual(calls, [])
                self.assertNotIn('air_transfer_native', default['snapshots']['AUS'])
                enabled = capture(fixture.game, ['AUS', 'ITA'], Path(folder) / 'on', 'm', 1,
                    map_context={}, matching_save_path=Path(folder) / 'explicit.hoi4', native_air_transfer=True)
                self.assertEqual(parse.call_count, 1)
                block = enabled['observations']['AUS']['air_transfer_native']
                self.assertEqual([b['state_id'] for b in block['bases']], [1, 2])
                self.assertNotIn('base_catalog_private', json.dumps(enabled['snapshots']))
                self.assertEqual(enabled['observations']['ITA']['air_transfer_native']['bases'], [])
        finally:
            fixture.doCleanups()
