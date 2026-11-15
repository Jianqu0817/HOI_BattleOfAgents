"""Normal player entry, frozen target, exact receipt and both journal audits."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import native_plan_chain_assignment_actions as a
import native_army_ef_actions as ef
from test_army_ef_execution import EFGame, snapshot
from test_native_offensive_actions import row
from test_native_plan_chain_assignment_actions import Game as NativeFixture
from test_native_observation import observe
from native_information import frozen_query
from native_proposals import build_player_proposals
from native_observation import IDENTITY, merge_proposal_candidates, validate_request, to_native_plan
from native_turn import NativeTurn, validate_plan
from native_proposal_audit import audit_proposal_revision
from verify_native_campaign import audit_native_execution
from verify_campaign import Audit


class ChainGame(EFGame):
    def __init__(self, kind, *, initially_assigned=True, unknown=False):
        super().__init__(kind)
        self.selected = {'0x700000033', '0x800001269'} if initially_assigned else set()
        self.unknown = unknown
        self.posts = 0

    def caps(self):
        return copy.deepcopy(NativeFixture().block['capabilities'])

    def domain_raw(self, tag):
        groups = []
        for i, group in enumerate(self.hierarchy(tag)['groups']):
            nodes = []
            if i == 0:
                assigned = sorted(self.selected, key=lambda h: int(h, 16))
                nodes = [row(3, 2, assigned=assigned, front='0x100000042', section=1,
                             children=[103], secondary=[19]),
                         row(19, 2, aux=True, provinces=[282], aux_parents=[3], aux_targets=[77]),
                         row(77, 2, provinces=[282], parents=[103], assigned=assigned, source=19),
                         row(103, 1, provinces=[281], parents=[3], children=[77], assigned=assigned)]
                for node in nodes:
                    node['execution_activation_date_raw'] = 43808760
            groups.append(dict(army_handle=group['army_handle'], root_ids_98=[3] if i == 0 else [],
                               root_ids_b0=[], root_ids_c8=[], orders=nodes))
        return dict(ok=True, operation=a.OPERATION, country=tag, date_raw=self.date, paused=True,
                    source='own_registered_group_arrays_98_b0_c8_then_order_children_1f8_2d0',
                    front_reference_and_range_known=True, groups=groups)

    def ef_block(self, tag):
        return dict(capabilities=self.caps(), state=self.domain_raw(tag),
                    army_state=dict(membership=self.raw(tag), hierarchy=self.hierarchy(tag)),
                    units=self.movement(tag))

    def call(self, op, payload='', *, request_id):
        if op != a.OPERATION:
            return super().call(op, payload, request_id=request_id)
        self.calls.append((op, payload, request_id))
        words = payload.split()
        if words[0] == 'status':
            return self.caps()
        if words[0] == 'list':
            return self.domain_raw(words[1])
        assert words[-1] == a.source_wire(self.domain_raw(words[2]))
        posted = words[0] == 'post_chain'
        if posted:
            self.posts += 1
            selected = set(words[10:10 + int(words[9])])
            self.selected = self.selected | selected if words[8] == 'assign' else self.selected - selected
            if self.unknown:
                raise RuntimeError('pipe closed after original Post')
        return dict(ok=True, operation=a.OPERATION, experimental=False,
                    constructed_verified=True, can_execute=True, posted=posted, queue_accepted=posted,
                    requested_target_order_id=int(words[7]),
                    effect_scope='whole_normal_chain_assignment_not_single_node_remove', effect_verified=False)


class ChainExecutionTests(unittest.TestCase):
    def test_player_targets_revision_clock_same_instances_and_both_audits(self):
        # Source, arrow and endpoint are real existing non-contiguous IDs.
        for kind, target_id, units in ((a.UNASSIGN, None, ['0x700000033']),
                                       (a.UNASSIGN, None, ['0x700000033', '0x800001269']),
                                       (a.ASSIGN, 103, ['0x700000033']),
                                       (a.ASSIGN, 77, ['0x700000033', '0x800001269'])):
            with self.subTest(kind=kind, target=target_id), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                game = ChainGame(kind, initially_assigned=kind == a.UNASSIGN)
                game.journal = root / 'journal'
                raw = snapshot(game, 'AUS')
                own = observe(snapshots=raw)
                answer = frozen_query(own, {k: own[k] for k in IDENTITY},
                                      dict(collection='native_army_plan_chain_assignment_targets', limit=50))
                self.assertEqual(answer['total'], 1)
                options = a.targets(a.state(game.ef_block('AUS'), 'AUS'))[0]
                self.assertEqual([t['role'] for t in options['assignment_targets']],
                                 ['source_front', 'offensive_arrow', 'endpoint_front'])
                self.assertEqual(len(options['unit_options']), 2)
                self.assertTrue(all(type(u['unit_id']) is int for u in options['unit_options']))
                target = dict(group_handle='0x100000035', root_order_id=3, unit_handles=units)
                if target_id is not None:
                    target['target_order_id'] = target_id
                proposals = [dict(type=kind, args=target)]
                record = build_player_proposals(game, root, 'AUS', proposals, own, request_prefix='chain.fake',
                    audit_context=dict(base_observation=own, native_snapshot=raw))
                self.assertEqual(len(record['accepted_candidates']), 1, record['results'])
                revised = merge_proposal_candidates(own, record)
                request = {k: revised[k] for k in IDENTITY}
                request.update(actions=record['accepted_candidates'], reason='fixture')
                validate_request(request, revised)
                record.update(proposed_observation=revised, proposed_identity={k: revised[k] for k in IDENTITY},
                    revision=dict(base_observation_id=own['observation_id'], proposed_observation_id=revised['observation_id'],
                                  added_candidate_ids=revised['proposal_revision']['added_candidate_ids']))
                for name, value in [('native_proposals/AUS.json', record), ('native_proposals/base/AUS.json', own),
                                    ('model_calls/native_request_AUS.json', dict(response=dict(proposals=proposals)))]:
                    path = root / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(json.dumps(value), encoding='utf-8')
                identity = dict(pid=game.pid, creation_time=game.creation_time)
                rid = 'chain.fake.p01.build'
                op, wire = ef.payload('AUS', kind, record['accepted_candidates'][0]['args'], build=True)
                journal = {rid: dict(intent={**identity, 'request_id': rid, 'operation': op, 'payload': wire},
                    receipt=dict(ok=True, id=rid, thread_id=10, main_thread_id=10, result=record['results'][0]['build_receipt']))}
                audit = Audit(root)
                audit_proposal_revision(audit, root, revised, raw, journal, identity, 'chain')
                self.assertTrue(all(c['status'] == 'passed' for c in audit.checks), audit.checks)
                bad = copy.deepcopy(journal)
                bad[rid]['receipt']['result']['requested_target_order_id'] = 999
                with self.assertRaises(ValueError):
                    merge_proposal_candidates(own, dict(record, results=[dict(record['results'][0], build_receipt=bad[rid]['receipt']['result'])]))
                other = observe('ITA', snapshots=snapshot(game, 'ITA'))
                empty = {k: other[k] for k in IDENTITY}
                empty.update(actions=[], reason='none')
                plan = to_native_plan(dict(AUS=request, ITA=empty), dict(AUS=revised, ITA=other), step_hours=1)
                self.assertTrue(plan['native_army_plan_chain_assignment'])
                closed = copy.deepcopy(plan)
                closed.pop('native_army_plan_chain_assignment')
                with self.assertRaises(ValueError):
                    validate_plan(closed)
                result = NativeTurn(game, plan, root / 'turn', poll_interval=0).run()
                self.assertEqual(result['status'], 'completed')
                self.assertEqual(game.posts, 1)
                self.assertTrue(result['effects'][0]['effect_observed_after_clock'])
                facts = [json.loads(line) for line in (root / 'turn/audience_facts.jsonl').read_text(encoding='utf-8').splitlines()]
                immediate = next(r for r in facts if r['event'] == 'action_effect')
                expected = a.retention_target(kind, plan['countries'][0]['actions'][0])
                self.assertEqual(immediate['verified_plan_management_target'], expected)
                intents = [r for r in facts if r['event'] == 'intent']
                receipts = {r['request_id']: r for r in facts if r['event'] == 'receipt'}
                journals = {r['request_id']: dict(intent={**identity, 'operation': r['operation'], 'payload': r['payload'], 'request_id': r['request_id']},
                    receipt=dict(ok=True, id=r['request_id'], thread_id=10, main_thread_id=10, result=receipts[r['request_id']]['result'])) for r in intents}
                audited = copy.deepcopy(result)
                audited['save'].update(file_verified=True, path='synthetic.hoi4', sha256='synthetic')
                compat = dict(actions=[dict(country='AUS', action=record['accepted_candidates'][0], status='applied',
                    effect_status='full', verification=dict(observations=immediate['observed']))], final_save=dict(sha256='synthetic'))
                audit = Audit(root)
                audit_native_execution(audit, root, root / 'turn', plan, audited, compat, journals, identity, 'chain', skip_save_bytes=True)
                self.assertTrue(all(c['status'] == 'passed' for c in audit.checks), audit.checks)
                audited['effects'][0]['verified_plan_management_target']['orders'][0]['assigned_unit_handles'] = ['0xdeadbeef00000033']
                audit = Audit(root)
                audit_native_execution(audit, root, root / 'turn', plan, audited, compat, journals, identity, 'chain', skip_save_bytes=True)
                self.assertTrue(any(c['status'] == 'failed' for c in audit.checks))

    def test_new_capture_flag_has_no_dependency_on_old_management_or_org_flags(self):
        from native_capture import capture
        from test_native_capture import NativeCaptureTests
        fixture = NativeCaptureTests()
        fixture.setUp()
        try:
            game = ChainGame(a.UNASSIGN)
            game.date = 60762795
            game.members = []
            game.refresh()
            fixture.game.call = game.call
            fixture.game.units = lambda tag, **kw: dict(ok=True, country=tag, units=[])
            with tempfile.TemporaryDirectory() as folder, patch('native_capture.read_world', return_value=fixture.world()):
                captured = capture(fixture.game, ['AUS', 'ITA'], folder, 'chain', 1, map_context={}, native_army_plan_chain_assignment=True)
            own = captured['snapshots']['AUS']
            self.assertIn('army_plan_chain_assignment_native', own)
            self.assertNotIn('army_plan_management_native', own)
            self.assertNotIn('organization_native', own)
            self.assertFalse(any(op in ('native_management_v1', 'native_army_organization_exp_v1') for op, _, _ in game.calls))
        finally:
            fixture.doCleanups()
