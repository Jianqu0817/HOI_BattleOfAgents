import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import native_division_template_edit_actions as a
from native_observation import IDENTITY, merge_proposal_candidates, validate_request, to_native_plan
from native_proposals import build_player_proposals
from native_turn import NativeTurn, validate_plan
from test_division_template_execution import TemplateGame, parsed_ledger
from test_native_observation import observe, snapshot

FIXTURE = Path(__file__).parent / 'fixtures/native_division_template_edit_v5.json'


class EditGame(TemplateGame):
    def __init__(self, folder):
        super().__init__('edit', folder)
        self.fixture = json.loads(FIXTURE.read_text(encoding='utf-8')); self.date = 60793855
    def block(self):
        result = copy.deepcopy(self.fixture['after' if self.posted else 'before'])
        result['state']['date_raw'] = self.date; result['saved_date_raw'] = self.date
        result['saved']['date'] = f'1939.12.9.{self.date - 60793850 + 3}'
        if self.date > 60793855:
            result['state']['army_xp_raw'] += 100; result['saved']['experience']['army_experience'] += .001
        return result
    def call(self, op, payload='', *, request_id):
        if op != a.OPERATION: return super().call(op, payload, request_id=request_id)
        self.calls.append((op, payload, request_id)); words = payload.split()
        if words[0] == 'status': return self.block()['capabilities']
        if words[0] == 'list': return self.block()['state']
        result = copy.deepcopy(self.fixture['quote'])
        if words[0].startswith('post_'): self.posted = True; result['posted'] = True
        return result


def own(game, tag='ITA'):
    raw = snapshot(tag, game.date); raw['date'] = game.block()['saved']['date']
    raw['control']['state'].update(country=tag, country_index=game.index[tag], played_index=game.index[tag])
    if tag == 'ITA': raw[a.BLOCK] = game.block()
    return raw


class SupportEditExecutionTests(unittest.TestCase):
    def build(self, game, directory):
        raw = own(game); observed = observe('ITA', snapshots=raw); proposal = {'type': a.REMOVE, 'args': game.fixture['target']}
        record = build_player_proposals(game, directory, 'ITA', [proposal], observed, request_prefix='edit.fixture',
                                       audit_context={'base_observation': observed, 'native_snapshot': raw})
        self.assertEqual(len(record['accepted_candidates']), 1, record['results'])
        revised = merge_proposal_candidates(observed, record)
        request = {k: revised[k] for k in IDENTITY}; request.update(actions=record['accepted_candidates'], reason='fixture'); validate_request(request, revised)
        other = observe('GER', snapshots=own(game, 'GER')); empty = {k: other[k] for k in IDENTITY}; empty.update(actions=[], reason='none')
        plan = to_native_plan({'ITA': request, 'GER': empty}, {'ITA': revised, 'GER': other}, step_hours=1)
        return plan, observed, raw, record, revised, proposal

    def test_full_formal_edit_chain_exact_positive_quote_two_saves_clock_and_one_post(self):
        from native_information import frozen_query
        from native_capabilities import capability_report
        from verify_native_campaign import audit_native_posts
        from verify_campaign import Audit
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary); game = EditGame(root); plan, observed, raw, record, *_ = self.build(game, root)
            self.assertTrue(plan[a.FLAG]); self.assertNotIn('native_division_templates', plan)
            closed = copy.deepcopy(plan); closed.pop(a.FLAG)
            with self.assertRaises(ValueError): validate_plan(closed)
            query = frozen_query(observed, {k: observed[k] for k in IDENTITY}, {'collection': 'native_division_template_edit', 'limit': 50})
            self.assertEqual(query['total'], 16); self.assertTrue(capability_report(observed)['runtime_division_template_edit']['enabled'])
            runner = NativeTurn(game, plan, root / 'turn', save_dir=root,
                save_parser=lambda p, tags, **kw: json.loads(p.read_text(encoding='utf-8')), poll_interval=0)
            result = runner.run(); self.assertTrue(result['effects'][0]['effect_observed_after_clock'])
            self.assertEqual(result['effects'][0]['updated_template_handle'], '0x45300000034')
            fact = next(r for r in runner.events if r['event'] == 'action_effect')
            self.assertTrue(fact['template_impact']['verified']); self.assertEqual(fact['template_impact']['saved_effect']['army_xp_debit_q15'], 327680)
            self.assertEqual(sum(op == a.OPERATION and wire.startswith('post_') for op, wire, _ in game.calls), 1)
            self.assertEqual(sum(row['event'] == 'template_inventory_save' for row in runner.events), 2)
            intents = [row for row in runner.events if row['event'] == 'intent']; receipts = {row['request_id']: row for row in runner.events if row['event'] == 'receipt'}
            audit = Audit(root); audit_native_posts(audit, intents, receipts, [('ITA', plan['countries'][0]['actions'][0])], runner.events, 'edit')
            self.assertTrue(all(c['status'] == 'passed' for c in audit.checks), audit.checks)

    def test_original_quote_and_build_reconstruct_and_tampering_is_rejected(self):
        from native_army_ef_acceptance import proposal_request_ids
        from native_proposal_audit import audit_proposal_revision
        from verify_campaign import Audit
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary); game = EditGame(root); _, observed, raw, record, revised, proposal = self.build(game, root)
            record.update(proposed_observation=revised, proposed_identity={k: revised[k] for k in IDENTITY}, revision={
                'base_observation_id': observed['observation_id'], 'proposed_observation_id': revised['observation_id'],
                'added_candidate_ids': revised['proposal_revision']['added_candidate_ids']})
            (root / 'native_proposals/ITA.json').write_text(json.dumps(record), encoding='utf-8')
            (root / 'native_proposals/base').mkdir(); (root / 'native_proposals/base/ITA.json').write_text(json.dumps(observed), encoding='utf-8')
            (root / 'model_calls').mkdir(); (root / 'model_calls/native_request_ITA.json').write_text(json.dumps({'response': {'proposals': [proposal]}}), encoding='utf-8')
            journals = {}; identity = {'pid': 100, 'creation_time': 200}
            for op, wire, rid in game.calls:
                if rid in proposal_request_ids(record):
                    receipt = record['results'][0]['quote_receipt' if rid.endswith('.quote') else 'build_receipt']
                    journals[rid] = {'intent': dict(**identity, operation=op, payload=wire, request_id=rid),
                                    'receipt': dict(ok=True, id=rid, thread_id=10, main_thread_id=10, result=receipt)}
            audit = Audit(root); audit_proposal_revision(audit, root, revised, raw, journals, identity, 'edit')
            self.assertEqual(audit.checks[-1]['status'], 'passed', audit.checks)
            journals['edit.fixture.p01.quote']['intent']['payload'] += ' 0'
            audit = Audit(root); audit_proposal_revision(audit, root, revised, raw, journals, identity, 'edit')
            self.assertEqual(audit.checks[-1]['status'], 'failed')

    def test_capture_default_off_edit_optin_uses_no_e3_or_management_backend(self):
        from native_capture import capture
        from test_native_capture import NativeCaptureTests
        base = NativeCaptureTests(); base.setUp()
        try:
            caps = json.loads(FIXTURE.read_text(encoding='utf-8'))['before']['capabilities']; calls = []
            def call(op, wire, **kwargs):
                calls.append((op, wire)); self.assertEqual(op, a.OPERATION)
                if wire == 'status': return caps
                return dict(ok=True, operation=a.OPERATION, schema=a.SCHEMA, country=wire.split()[1],
                    date_raw=60762795, paused=True, army_xp_raw=0, fixed_point_scale=100000, unit_count=0, templates=[])
            base.game.call = call
            own_country = dict(units={'division': []}, production={'equipments': {}}, manpower={'ratio': 0},
                               experience_status={'army_experience': 0}, deployment={})
            parsed = dict(date='1936.5.24.4', division_templates={'division_template': []},
                countries={'AUS': copy.deepcopy(own_country), 'ITA': copy.deepcopy(own_country)}, provinces={}, states={})
            with tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary); save = root / 'matching.hoi4'; save.write_text('source', encoding='utf-8')
                with patch('native_capture.read_world', return_value=base.world()), patch('parse_save.load_save', side_effect=AssertionError('matching cache reparsed')):
                    result = capture(base.game, ['AUS', 'ITA'], root / 'capture', 'edit', 1, map_context={},
                        native_division_template_edit=True, matching_save_path=save,
                        matching_parsed_save={'source_path': str(save), 'parsed': parsed})
                for tag in ('AUS', 'ITA'):
                    self.assertIn(a.BLOCK, result['observations'][tag]); self.assertNotIn('division_templates_native', result['snapshots'][tag])
                    self.assertNotIn('management_native', result['snapshots'][tag]); self.assertNotIn('registered_army_native', result['snapshots'][tag])
                self.assertEqual(len(calls), 3)
        finally: base.doCleanups()


if __name__ == '__main__': unittest.main()
