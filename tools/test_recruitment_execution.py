"""Recruitment player-chain tests using the established NativeTurn fake game."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

import native_recruitment_actions as a
from native_observation import IDENTITY, merge_proposal_candidates, validate_request, to_native_plan
from native_proposals import build_player_proposals
from native_turn import NativeTurn, validate_plan
from native_rpc import NativeRpcError
from test_native_turn import FakeGame
from test_native_observation import observe, snapshot
from test_native_recruitment_actions import block, parsed, equipment, T, C, U, DATE, quote, add_foreign_controlled_units


class RecruitmentGame(FakeGame):
    def __init__(self, kind, folder, *, unknown=False):
        super().__init__(unknown=unknown)
        self.kind = kind; self.posted = False; self.played = 'ITA'; self.date = DATE
        self.ai = {'ITA': False, 'GER': False}; self.index = {'ITA': 16, 'GER': 1}
        self.folder = Path(folder); self.journal = self.folder / 'rpc_requests'
        self.target = {'template_handle': T} if kind == a.CREATE else dict(conveyor_handle=C, **({'province_id': 3} if kind == a.LOCATION else {}))
        self.initial = block(kind != a.CREATE)
        self.final = block(kind not in (a.REMOVE, a.DEPLOY))
        if kind == a.LOCATION:
            self.final['state']['conveyors'][0]['location'] = 3
            self.final['saved']['deployment']['military_deployment_conveyor']['location'] = 3
        if kind == a.DEPLOY:
            self.final['state']['units'] = [U]; self.final['state']['unit_templates'] = {U: T}
            self.final['saved']['production']['equipments'] = equipment(90)
            self.final['saved']['units'] = {'9:4713': {'id': {'id': 9, 'type': 4713},
                'division_template_id': {'id': 1, 'type': 52}, 'location': 2, 'equipment': equipment(10)}}
        add_foreign_controlled_units(self.initial)
        add_foreign_controlled_units(self.final)
        self.build_quote = quote(kind, self.target, self.initial)

    def block(self):
        value = copy.deepcopy(self.final if self.posted else self.initial)
        value['state']['date_raw'] = self.date; value['saved_date_raw'] = self.date
        value['saved']['date'] = f'1939.12.13.{22+self.date-DATE}'
        return value

    def parsed(self):
        saved = self.block()['saved']
        own = {key: copy.deepcopy(saved[key]) for key in ('deployment', 'production', 'manpower', 'experience_status')}
        own['units'] = {'division': copy.deepcopy(list(saved['units'].values()))}
        return {'date': saved['date'], 'division_templates': {'division_template': copy.deepcopy(list(saved['templates'].values()))},
                'countries': {'ITA': own}}

    def call(self, op, payload='', *, request_id):
        words = payload.split()
        if op == a.OPERATION:
            self.calls.append((op, payload, request_id))
            if words[0] == 'status': return self.block()['capabilities']
            if words[0] == 'list': return self.block()['state']
            receipt = copy.deepcopy(self.build_quote)
            if words[0].startswith('post_'):
                if self.unknown: raise NativeRpcError('unknown', request_id=request_id, outcome='unknown')
                self.posted = True; receipt['posted'] = True
            return receipt
        if op == 'native_control_v1' and words[0] == 'save':
            self.calls.append((op, payload, request_id))
            (self.folder / (words[1]+'.hoi4')).write_text(json.dumps(self.parsed()), encoding='utf-8')
            return {'ok': True, 'message': 'Saved'}
        result = super().call(op, payload, request_id=request_id)
        if op == 'native_control_v1' and words[0] == 'status':
            result['state'].update(country=words[1], date=f'1939-12-13T{21+self.date-DATE:02d}:00:00')
        return result

    def country_status(self, tag, *, request_id):
        return self.call('native_control_v1', 'status '+tag, request_id=request_id)


def own_snapshot(game, tag='ITA'):
    raw = snapshot(tag, game.date); raw['date'] = f'1939.12.13.{22+game.date-DATE}'
    raw['control']['state'].update(country=tag, country_index=game.index[tag], played_index=game.index[tag])
    if tag == 'ITA': raw[a.BLOCK] = game.block()
    return raw


class RecruitmentExecutionTests(unittest.TestCase):
    def build(self, game, folder):
        raw = own_snapshot(game); own = observe('ITA', snapshots=raw)
        target = {'type': game.kind, 'args': game.target}
        record = build_player_proposals(game, folder, 'ITA', [target], own, request_prefix='recruit.fixture',
            audit_context={'base_observation': own, 'native_snapshot': raw})
        self.assertEqual(len(record['accepted_candidates']), 1, record['results'])
        revised = merge_proposal_candidates(own, record)
        request = {k: revised[k] for k in IDENTITY}; request.update(actions=record['accepted_candidates'], reason='fixture')
        validate_request(request, revised)
        other = observe('GER', snapshots=own_snapshot(game, 'GER'))
        empty = {k: other[k] for k in IDENTITY}; empty.update(actions=[], reason='none')
        plan = to_native_plan({'ITA': request, 'GER': empty}, {'ITA': revised, 'GER': other}, step_hours=1)
        return plan, own, raw, record, revised, target

    def test_all_four_player_quote_revision_seal_turn_save_retention(self):
        from native_information import frozen_query
        from verify_native_campaign import audit_native_posts
        from verify_campaign import Audit
        for kind in a.FIELDS:
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as temp:
                folder = Path(temp); game = RecruitmentGame(kind, folder)
                plan, own, raw, record, revised, target = self.build(game, folder)
                self.assertTrue(plan[a.FLAG]); closed = copy.deepcopy(plan); closed.pop(a.FLAG)
                with self.assertRaises(ValueError): validate_plan(closed)
                response = frozen_query(own, {k: own[k] for k in IDENTITY}, {'collection': 'native_recruitment', 'limit': 50})
                self.assertEqual(response['total'], len(game.initial['state']['conveyors']))
                runner = NativeTurn(game, plan, folder / 'turn', save_dir=folder,
                    save_parser=lambda path, tags, **kwargs: json.loads(path.read_text(encoding='utf-8')), poll_interval=0)
                result = runner.run()
                self.assertTrue(result['effects'][0]['effect_observed_after_clock'])
                actual = next(r for r in runner.events if r['event'] == 'action_effect')
                self.assertTrue(actual['effect_verified']); self.assertTrue(actual['recruitment_impact']['verified'])
                self.assertEqual(sum(op == a.OPERATION and p.startswith('post_') for op, p, _ in game.calls), 1)
                self.assertEqual(sum(r['event'] == 'template_inventory_save' for r in runner.events), 2)
                intents = [r for r in runner.events if r['event'] == 'intent']
                receipts = {r['request_id']: r for r in runner.events if r['event'] == 'receipt'}
                audit = Audit(folder)
                audit_native_posts(audit, intents, receipts, [('ITA', plan['countries'][0]['actions'][0])], runner.events, 'recruitment')
                self.assertTrue(all(c['status'] == 'passed' for c in audit.checks), audit.checks)
                from native_campaign import adapt_result
                from verify_native_campaign import audit_native_execution
                observations={'ITA':revised,'GER':observe('GER',snapshots=own_snapshot(game,'GER'))}
                (folder/'requests').mkdir()
                for tag, observation in observations.items():
                    request={k:observation[k] for k in IDENTITY}
                    request.update(actions=record['accepted_candidates'] if tag=='ITA' else [],reason='fixture')
                    (folder/'requests'/(tag+'.json')).write_text(json.dumps(request),encoding='utf-8')
                after_snapshots={tag:own_snapshot(game,tag) for tag in observations}
                after={'snapshots':after_snapshots,'observations':{tag:observe(tag,snapshots=value) for tag,value in after_snapshots.items()}}
                compatibility=adapt_result(result,folder/'turn',folder,observations,after)
                identity={'pid':100,'creation_time':200}
                journals={row['request_id']:{'intent':dict(**identity,operation=row['operation'],payload=row['payload'],request_id=row['request_id']),
                    'receipt':{'ok':True,'id':row['request_id'],'thread_id':10,'main_thread_id':10,'result':receipts[row['request_id']]['result']}} for row in intents}
                audit=Audit(folder)
                audit_native_execution(audit,folder,folder/'turn',plan,result,compatibility,journals,identity,'recruitment',skip_save_bytes=False)
                self.assertTrue(all(c['status']=='passed' for c in audit.checks),[c for c in audit.checks if c['status']!='passed'])


    def test_capture_matching_complete_parse_once_and_scoped_capabilities(self):
        from unittest.mock import patch
        from native_capture import capture
        from native_capabilities import capability_report
        from test_native_capture import NativeCaptureTests
        base=NativeCaptureTests();base.setUp()
        try:
            calls=[]
            def call(op,wire,**kwargs):
                calls.append((op,wire));self.assertEqual(op,a.OPERATION)
                if wire=='status':return block(False)['capabilities']
                tag=wire.split()[1]
                return dict(ok=True,schema=a.SCHEMA,operation=a.OPERATION,experimental=False,
                    country=tag,date_raw=60762795,paused=True,training_scale=100000,
                    templates=[],conveyors=[],units=[],unit_templates={})
            base.game.call=call
            own=dict(units={'division':[]},production={'equipments':{}},manpower={'ratio':0},
                experience_status={'army_experience':0},deployment={})
            saved=dict(date='1936.5.24.4',division_templates={'division_template':[]},
                countries={'AUS':copy.deepcopy(own),'ITA':copy.deepcopy(own)},provinces={},states={})
            with tempfile.TemporaryDirectory() as temp:
                root=Path(temp);save=root/'matching.hoi4';save.write_text('source',encoding='utf-8')
                with patch('native_capture.read_world',return_value=base.world()),patch('parse_save.load_save',side_effect=AssertionError('cache reparsed')):
                    result=capture(base.game,['AUS','ITA'],root/'capture','recruitment',1,map_context={},native_recruitment=True,
                        matching_save_path=save,matching_parsed_save={'source_path':str(save),'parsed':saved})
                for tag in ('AUS','ITA'):
                    observation=result['observations'][tag]
                    self.assertTrue(capability_report(observation)['runtime_recruitment']['enabled'])
                    self.assertIn(a.BLOCK,observation);self.assertNotIn('management_native',result['snapshots'][tag])
                    self.assertNotIn('registered_army_native',result['snapshots'][tag])
                self.assertEqual(len(calls),3)
        finally:base.doCleanups()

    def test_proposal_audit_replays_quote_and_build(self):
        from native_proposal_audit import audit_proposal_revision
        from native_army_ef_acceptance import proposal_request_ids
        from verify_campaign import Audit
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp); game = RecruitmentGame(a.CREATE, folder)
            _, own, raw, record, revised, target = self.build(game, folder)
            record.update(proposed_observation=revised, proposed_identity={k: revised[k] for k in IDENTITY},
                revision={'base_observation_id': own['observation_id'], 'proposed_observation_id': revised['observation_id'],
                          'added_candidate_ids': revised['proposal_revision']['added_candidate_ids']})
            (folder/'native_proposals/ITA.json').write_text(json.dumps(record), encoding='utf-8')
            (folder/'native_proposals/base').mkdir(); (folder/'native_proposals/base/ITA.json').write_text(json.dumps(own), encoding='utf-8')
            (folder/'model_calls').mkdir(); (folder/'model_calls/native_request_ITA.json').write_text(json.dumps({'response': {'proposals': [target]}}), encoding='utf-8')
            identity = {'pid': 100, 'creation_time': 200}; journals = {}
            for op, payload, rid in game.calls:
                if rid in proposal_request_ids(record):
                    receipt = record['results'][0]['quote_receipt' if rid.endswith('.quote') else 'build_receipt']
                    journals[rid] = {'intent': dict(**identity, operation=op, payload=payload, request_id=rid),
                        'receipt': {'ok': True, 'id': rid, 'thread_id': 10, 'main_thread_id': 10, 'result': receipt}}
            audit = Audit(folder); audit_proposal_revision(audit, folder, revised, raw, journals, identity, 'recruitment')
            self.assertEqual(audit.checks[-1]['status'], 'passed', audit.checks)
            journals['recruit.fixture.p01.quote']['intent']['payload'] += ' 0'
            audit = Audit(folder); audit_proposal_revision(audit, folder, revised, raw, journals, identity, 'recruitment')
            self.assertEqual(audit.checks[-1]['status'], 'failed')

    def test_unknown_post_stops_without_new_action_or_clock(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp); game = RecruitmentGame(a.CREATE, folder, unknown=True)
            plan, *_ = self.build(game, folder)
            runner = NativeTurn(game, plan, folder/'turn', save_dir=folder,
                save_parser=lambda path, tags, **kw: json.loads(path.read_text(encoding='utf-8')), poll_interval=0)
            with self.assertRaises(NativeRpcError): runner.run()
            self.assertTrue(any(e.get('event')=='stopped' and e.get('unknown_outcome') for e in runner.events))
            self.assertEqual(sum(op == a.OPERATION and p.startswith('post_') for op, p, _ in game.calls), 1)
            self.assertFalse(any(op == 'native_clock_v1' and p.startswith('step') for op, p, _ in game.calls))


if __name__ == '__main__': unittest.main()
