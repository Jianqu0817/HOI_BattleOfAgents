import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import native_division_template_actions as a
from native_observation import IDENTITY, merge_proposal_candidates, validate_request, to_native_plan
from native_proposals import build_player_proposals
from native_turn import NativeTurn, validate_plan
from test_native_turn import FakeGame
from test_native_observation import observe, snapshot


FIXTURE = Path(__file__).parent / 'fixtures/native_division_template_v3.json'


def parsed_ledger(ledger, tag='ITA'):
    own = {'units': {'division': []}, 'production': {'equipments': copy.deepcopy(ledger['stockpile'])},
           'manpower': copy.deepcopy(ledger['manpower']), 'deployment': copy.deepcopy(ledger['deployment']),
           'experience_status': copy.deepcopy(ledger['experience'])}
    for key, row in ledger['units'].items():
        uid, typ = map(int, key.split(':'))
        own['units']['division'].append(dict(id={'id': uid, 'type': typ}, **copy.deepcopy(row)))
    return {'date': ledger['date'], 'division_templates': {'division_template': copy.deepcopy(list(ledger['templates'].values()))}, 'countries': {tag: own}}


class TemplateGame(FakeGame):
    def __init__(self, kind, folder):
        super().__init__(); self.fixture = json.loads(FIXTURE.read_text(encoding='utf-8'))
        self.kind = kind; self.posted = False; self.played = 'ITA'; self.date = 60793850
        self.ai = {'ITA': False, 'GER': False}; self.index = {'ITA': 16, 'GER': 1}
        self.folder = Path(folder); self.journal = self.folder / 'rpc_requests'
        self.mutate_stock = False

    def block(self):
        key = ('after_duplicate' if self.posted else 'before') if self.kind == a.DUPLICATE else ('after_delete' if self.posted else 'before_delete')
        block = copy.deepcopy(self.fixture[key]); block['state']['date_raw'] = self.date
        block['saved_date_raw'] = self.date
        hour = self.date - 60793850 + 3; block['saved']['date'] = f'1939.12.9.{hour}'
        if self.date > 60793850:
            block['state']['army_xp_raw'] += 100
            block['saved']['experience']['army_experience'] += .001
        if self.mutate_stock:
            block['saved']['stockpile'] = {'equipment': []}
        return block

    def call(self, op, payload='', *, request_id):
        words = payload.split()
        if op == a.OPERATION:
            self.calls.append((op, payload, request_id))
            if words[0] == 'status': return self.block()['capabilities']
            if words[0] == 'list': return self.block()['state']
            quote = copy.deepcopy(self.fixture['duplicate_quote' if self.kind == a.DUPLICATE else 'delete_quote'])
            if words[0].startswith('post_'):
                self.posted = True; quote['posted'] = True
            return quote
        if op == 'native_control_v1' and words[0] == 'save':
            self.calls.append((op, payload, request_id))
            (self.folder / (words[1] + '.hoi4')).write_text(json.dumps(parsed_ledger(self.block()['saved'])), encoding='utf-8')
            return {'ok': True, 'message': 'Saved'}
        result = super().call(op, payload, request_id=request_id)
        if op == 'native_control_v1' and words[0] == 'status':
            result['state']['country'] = words[1]
            result['state']['date'] = f'1939-12-09T{self.date-60793850+2:02d}:00:00'
        return result

    def country_status(self, tag, *, request_id):
        return self.call('native_control_v1', 'status ' + tag, request_id=request_id)


def own_snapshot(game, tag='ITA'):
    raw = snapshot(tag, game.date); raw['date'] = '1939.12.9.3'
    raw['control']['state'].update(country=tag, country_index=game.index[tag], played_index=game.index[tag])
    if tag == 'ITA': raw[a.BLOCK] = game.block()
    return raw


class TemplateExecutionTests(unittest.TestCase):
    def build(self, game, folder, kind):
        raw = own_snapshot(game); own = observe('ITA', snapshots=raw)
        target = {'type': kind, 'args': {'template_handle': '0x3c00000034' if kind == a.DUPLICATE else '0x45000000034'}}
        record = build_player_proposals(game, folder, 'ITA', [target], own, request_prefix='template.fixture',
                                       audit_context={'base_observation': own, 'native_snapshot': raw})
        self.assertEqual(len(record['accepted_candidates']), 1, record['results'])
        revised = merge_proposal_candidates(own, record)
        request = {k: revised[k] for k in IDENTITY}; request.update(actions=record['accepted_candidates'], reason='fixture')
        validate_request(request, revised)
        other = observe('GER', snapshots=own_snapshot(game, 'GER')); empty = {k: other[k] for k in IDENTITY}; empty.update(actions=[], reason='none')
        plan = to_native_plan({'ITA': request, 'GER': empty}, {'ITA': revised, 'GER': other}, step_hours=1)
        return plan, own, raw, record, revised, target

    def test_full_quote_build_revision_seal_turn_save_effect_clock_and_post_once(self):
        from native_information import frozen_query
        from verify_native_campaign import audit_native_posts
        from verify_campaign import Audit
        for kind in (a.DUPLICATE, a.DELETE):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as temp:
                root = Path(temp); game = TemplateGame(kind, root)
                plan, own, raw, record, revised, target = self.build(game, root, kind)
                self.assertTrue(plan[a.FLAG]); closed = copy.deepcopy(plan); closed.pop(a.FLAG)
                with self.assertRaises(ValueError): validate_plan(closed)
                query = frozen_query(own, {k: own[k] for k in IDENTITY}, {'collection': 'native_division_templates', 'limit': 50})
                self.assertEqual(query['total'], 15 if kind == a.DUPLICATE else 16)
                from native_capabilities import capability_report
                self.assertTrue(capability_report(own)['runtime_division_templates']['enabled'])
                runner = NativeTurn(game, plan, root / 'turn', save_dir=root,
                    save_parser=lambda path, tags, **kwargs: json.loads(path.read_text(encoding='utf-8')), poll_interval=0)
                result = runner.run()
                self.assertTrue(result['effects'][0]['effect_observed_after_clock'])
                facts = runner.events; actual = next(r for r in facts if r['event'] == 'action_effect')
                self.assertTrue(actual['effect_verified']); self.assertTrue(actual['template_impact']['verified'])
                self.assertEqual(sum(op == a.OPERATION and p.startswith('post_') for op, p, _ in game.calls), 1)
                # Before-save is reused by execute only when no intervening gameplay
                # mutation and full native inventory changed. Post forces a new one.
                self.assertEqual(sum(r['event'] == 'template_inventory_save' for r in facts), 2)
                intents = [r for r in facts if r['event'] == 'intent']; receipts = {r['request_id']: r for r in facts if r['event'] == 'receipt'}
                audit = Audit(root)
                audit_native_posts(audit, intents, receipts, [('ITA', plan['countries'][0]['actions'][0])], facts, 'template')
                self.assertTrue(all(c['status'] == 'passed' for c in audit.checks), audit.checks)

    def test_proposal_audit_replays_exact_quote_and_build_without_process(self):
        from native_proposal_audit import audit_proposal_revision
        from verify_campaign import Audit
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); game = TemplateGame(a.DUPLICATE, root)
            _, own, raw, record, revised, target = self.build(game, root, a.DUPLICATE)
            record.update(proposed_observation=revised, proposed_identity={k: revised[k] for k in IDENTITY},
                revision={'base_observation_id': own['observation_id'], 'proposed_observation_id': revised['observation_id'],
                          'added_candidate_ids': revised['proposal_revision']['added_candidate_ids']})
            (root / 'native_proposals/ITA.json').write_text(json.dumps(record), encoding='utf-8')
            (root / 'native_proposals/base').mkdir(); (root / 'native_proposals/base/ITA.json').write_text(json.dumps(own), encoding='utf-8')
            (root / 'model_calls').mkdir(); (root / 'model_calls/native_request_ITA.json').write_text(json.dumps({'response': {'proposals': [target]}}), encoding='utf-8')
            identity = {'pid': 100, 'creation_time': 200}; journals = {}
            from native_army_ef_acceptance import proposal_request_ids
            selected = proposal_request_ids(record)
            for op, payload, rid in game.calls:
                if rid in selected:
                    receipt = record['results'][0]['quote_receipt' if rid.endswith('.quote') else 'build_receipt']
                    journals[rid] = {'intent': dict(**identity, operation=op, payload=payload, request_id=rid),
                        'receipt': {'ok': True, 'id': rid, 'thread_id': 10, 'main_thread_id': 10, 'result': receipt}}
            audit = Audit(root); audit_proposal_revision(audit, root, revised, raw, journals, identity, 'template')
            self.assertEqual(audit.checks[-1]['status'], 'passed', audit.checks)
            journals['template.fixture.p01.quote']['intent']['payload'] += ' 0'
            audit = Audit(root); audit_proposal_revision(audit, root, revised, raw, journals, identity, 'template')
            self.assertEqual(audit.checks[-1]['status'], 'failed')

    def test_acceptance_collects_original_quote_and_build_real_record_shape(self):
        from native_army_ef_acceptance import proposal_request_ids
        actual = json.loads((Path(__file__).parent / 'fixtures/native_division_template_quote_journal_ids.json').read_text(encoding='utf-8'))
        self.assertEqual(proposal_request_ids(actual['record']), set(actual['expected_ids']))

    def test_intervening_mutation_invalidates_same_date_save_cache(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); game = TemplateGame(a.DUPLICATE, root); plan, *_ = self.build(game, root, a.DUPLICATE)
            runner = NativeTurn(game, plan, root / 'turn', save_dir=root,
                save_parser=lambda path, tags, **kw: json.loads(path.read_text(encoding='utf-8')))
            runner.output.mkdir(); runner.current = runner.initial = 'ITA'; runner.date_raw = game.date
            action = plan['countries'][0]['actions'][0]
            first = runner.observe('ITA', action)
            game.mutate_stock = True; runner.template_mutation_epoch += 1
            second = runner.observe('ITA', action)
            self.assertNotEqual(first['saved']['stockpile'], second['saved']['stockpile'])
            with self.assertRaises(RuntimeError): runner.check_baseline(action, second)
            self.assertEqual(sum(r['event'] == 'template_inventory_save' for r in runner.events), 2)

    def test_capture_reuses_matching_parsed_once_without_management_or_army_modules(self):
        from native_capture import capture
        from test_native_capture import NativeCaptureTests
        base = NativeCaptureTests(); base.setUp()
        try:
            caps = json.loads(FIXTURE.read_text(encoding='utf-8'))['before']['capabilities']; calls = []
            def call(op, wire, **kwargs):
                calls.append((op, wire)); self.assertEqual(op, a.OPERATION)
                if wire == 'status': return copy.deepcopy(caps)
                tag = wire.split()[1]
                return dict(ok=True, schema=a.SCHEMA, operation=a.OPERATION, experimental=False,
                            country=tag, date_raw=60762795, paused=True, army_xp_raw=0,
                            fixed_point_scale=100000, unit_count=0, templates=[])
            base.game.call = call
            own = dict(units={'division': []}, production={'equipments': {}}, manpower={'ratio': 0},
                       experience_status={'army_experience': 0}, deployment={})
            parsed = dict(date='1936.5.24.4', division_templates={'division_template': []},
                          countries={'AUS': copy.deepcopy(own), 'ITA': copy.deepcopy(own)}, provinces={}, states={})
            with tempfile.TemporaryDirectory() as temp:
                root = Path(temp); save = root / 'matching.hoi4'; save.write_text('source', encoding='utf-8')
                with patch('native_capture.read_world', return_value=base.world()), patch('parse_save.load_save', side_effect=AssertionError('cache was reparsed')):
                    result = capture(base.game, ['AUS', 'ITA'], root / 'capture', 'template', 1,
                        map_context={}, native_division_templates=True, matching_save_path=save,
                        matching_parsed_save={'source_path': str(save), 'parsed': parsed})
                for tag in ('AUS', 'ITA'):
                    self.assertIn(a.BLOCK, result['observations'][tag]); self.assertNotIn('management_native', result['snapshots'][tag])
                    self.assertNotIn('registered_army_native', result['snapshots'][tag])
                self.assertEqual(len(calls), 3)
        finally:
            base.doCleanups()


if __name__ == '__main__': unittest.main()
