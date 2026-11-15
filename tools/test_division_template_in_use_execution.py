"""Formal10 full proposal/guard/save/clock chain using real9 frozen effects."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import native_division_template_in_use_actions as a
from native_observation import IDENTITY,merge_proposal_candidates,validate_request,to_native_plan
from native_proposals import build_player_proposals
from native_turn import NativeTurn,validate_plan
from test_division_template_execution import TemplateGame
from test_native_observation import observe,snapshot

FIXTURE=Path(__file__).parent/'fixtures/native_division_template_in_use_v10.json'

class InUseGame(TemplateGame):
    def __init__(self,folder,phase='remove'):
        super().__init__('in_use',folder);self.fixture=json.loads(FIXTURE.read_text(encoding='utf-8'));self.date=60793963;self.phase=phase
    def block(self):
        key=('removed' if self.posted else 'before') if self.phase=='remove' else ('restored' if self.posted else 'removed')
        b=copy.deepcopy(self.fixture[key]);b['state']['date_raw']=self.date;b['saved_date_raw']=self.date;b['saved']['date']=f'1939.12.13.{20+self.date-60793963}'
        if self.date>60793963:b['state']['army_xp_raw']+=100;b['saved']['experience']['army_experience']+=.001
        return b
    def call(self,op,payload='',*,request_id):
        if op==a.OPERATION:
            self.calls.append((op,payload,request_id));stage=payload.split()[0]
            if stage=='status':return self.block()['capabilities']
            if stage=='list':return self.block()['state']
            if stage=='catalog':return copy.deepcopy(self.fixture['restore_catalog'])
            result=copy.deepcopy(self.fixture['remove_quote' if self.phase=='remove' else 'restore_quote'])
            if stage=='post':self.posted=True;result['posted']=True
            return result
        result=super().call(op,payload,request_id=request_id)
        if op=='native_control_v1' and payload.startswith('status '):result['state']['date']=f'1939-12-13T{19+self.date-60793963:02d}:00:00'
        return result

def own(game,tag='ITA'):
    raw=snapshot(tag,game.date);raw['date']=game.block()['saved']['date'];raw['control']['state'].update(country=tag,country_index=game.index[tag],played_index=game.index[tag])
    if tag=='ITA':raw[a.BLOCK]=game.block()
    return raw

class InUseExecutionTests(unittest.TestCase):
    def build(self,game,root):
        kind=a.PREFIX+'regiment.'+('remove' if game.phase=='remove' else 'add')
        target=dict(template_handle='0x3d00000034',x=0,y=2)
        if game.phase=='restore':target.update(definition_id=13806,key='mountaineers')
        raw=own(game);observed=observe('ITA',snapshots=raw);proposal=dict(type=kind,args=target)
        record=build_player_proposals(game,root,'ITA',[proposal],observed,request_prefix='inuse.fixture',audit_context=dict(base_observation=observed,native_snapshot=raw))
        self.assertEqual(len(record['accepted_candidates']),1,record['results'])
        revised=merge_proposal_candidates(observed,record);request={k:revised[k] for k in IDENTITY};request.update(actions=record['accepted_candidates'],reason='fixture');validate_request(request,revised)
        other=observe('GER',snapshots=own(game,'GER'));empty={k:other[k] for k in IDENTITY};empty.update(actions=[],reason='none')
        return to_native_plan({'ITA':request,'GER':empty},{'ITA':revised,'GER':other},step_hours=1),observed,raw,record,revised,proposal
    def test_both_phases_formal_chain_core_exact_resource_results_honest(self):
        from native_information import frozen_query,execution_summary
        from native_capabilities import capability_report
        from verify_native_campaign import audit_native_posts
        from verify_campaign import Audit
        for phase in ('remove','restore'):
            with self.subTest(phase=phase),tempfile.TemporaryDirectory() as temp:
                root=Path(temp);game=InUseGame(root,phase);plan,observed,raw,record,*_=self.build(game,root)
                self.assertTrue(plan[a.FLAG]);self.assertNotIn('native_division_template_edit',plan)
                closed=copy.deepcopy(plan);closed.pop(a.FLAG)
                with self.assertRaises(ValueError):validate_plan(closed)
                query=frozen_query(observed,{k:observed[k] for k in IDENTITY},dict(collection='native_division_template_in_use',limit=50))
                self.assertEqual(query['total'],15);self.assertEqual(frozen_query(observed,{k:observed[k] for k in IDENTITY},dict(collection='native_division_template_in_use_units',limit=50))['total'],71);self.assertTrue(capability_report(observed)['runtime_division_template_in_use']['enabled'])
                runner=NativeTurn(game,plan,root/'turn',save_dir=root,save_parser=lambda p,tags,**kw:json.loads(p.read_text(encoding='utf-8')),poll_interval=0)
                result=runner.run();self.assertTrue(result['effects'][0]['effect_observed_after_clock'])
                fact=next(r for r in runner.events if r['event']=='action_effect');self.assertTrue(fact['effect_verified']);self.assertFalse(fact['resource_effects_verified'])
                self.assertEqual(fact['equipment_ledger']['exact_conservation'],phase=='restore')
                self.assertEqual(fact['manpower_ledger']['full_manpower_balance'],'unknown')
                from native_campaign import adapt_result
                trial=root/'trial';(trial/'requests').mkdir(parents=True)
                (trial/'requests/ITA.json').write_text(json.dumps(dict(actions=record['accepted_candidates'])),encoding='utf-8')
                after=dict(snapshots={'ITA':dict(date=game.block()['saved']['date'])},observations={'ITA':observed})
                adapted=adapt_result(result,root/'turn',trial,{'ITA':observed},after)
                summary=execution_summary(adapted['actions'][0])
                self.assertFalse(summary['resource_effects_verified']);self.assertEqual(summary['equipment_exact_conservation'],phase=='restore')
                self.assertNotIn('before',summary['args']);self.assertNotIn('quote',summary['args'])

                self.assertEqual(sum(op==a.OPERATION and wire.startswith('post ') for op,wire,rid in game.calls),1)
                intents=[r for r in runner.events if r['event']=='intent'];receipts={r['request_id']:r for r in runner.events if r['event']=='receipt'}
                audit=Audit(root);audit_native_posts(audit,intents,receipts,[('ITA',plan['countries'][0]['actions'][0])],runner.events,'in_use')
                self.assertTrue(all(r['status']=='passed' for r in audit.checks),audit.checks)
    def test_actual_catalog_is_read_on_demand_and_proposal_audit_replays_it(self):
        from native_army_ef_acceptance import proposal_request_ids
        from native_proposal_audit import audit_proposal_revision
        from verify_campaign import Audit
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);game=InUseGame(root,'restore');plan,observed,raw,record,revised,proposal=self.build(game,root)
            self.assertTrue(any(wire.startswith('catalog ') for op,wire,rid in game.calls if op==a.OPERATION))
            self.assertEqual(record['results'][0]['catalog_receipt'],game.fixture['restore_catalog'])
            record.update(proposed_observation=revised,proposed_identity={k:revised[k] for k in IDENTITY},revision=dict(base_observation_id=observed['observation_id'],proposed_observation_id=revised['observation_id'],added_candidate_ids=revised['proposal_revision']['added_candidate_ids']))
            (root/'native_proposals/ITA.json').write_text(json.dumps(record),encoding='utf-8');(root/'native_proposals/base').mkdir();(root/'native_proposals/base/ITA.json').write_text(json.dumps(observed),encoding='utf-8')
            (root/'model_calls').mkdir();(root/'model_calls/native_request_ITA.json').write_text(json.dumps(dict(response=dict(proposals=[proposal]))),encoding='utf-8')
            journals={};identity=dict(pid=100,creation_time=200)
            for op,wire,rid in game.calls:
                if rid in proposal_request_ids(record):
                    key='catalog_receipt' if rid.endswith('.catalog') else 'quote_receipt' if rid.endswith('.quote') else 'build_receipt'
                    journals[rid]=dict(intent=dict(**identity,operation=op,payload=wire,request_id=rid),receipt=dict(ok=True,id=rid,thread_id=10,main_thread_id=10,result=record['results'][0][key]))
            audit=Audit(root);audit_proposal_revision(audit,root,revised,raw,journals,identity,'in_use');self.assertEqual(audit.checks[-1]['status'],'passed',audit.checks)
            journals['inuse.fixture.p01.catalog']['receipt']['result']['offered']=[]
            audit=Audit(root);audit_proposal_revision(audit,root,revised,raw,journals,identity,'in_use');self.assertEqual(audit.checks[-1]['status'],'failed')
    def test_capture_optin_collects_only_new_domain_and_complete_save(self):
        from native_capture import capture
        from test_native_capture import NativeCaptureTests
        base=NativeCaptureTests();base.setUp()
        try:
            caps=json.loads(FIXTURE.read_text(encoding='utf-8'))['before']['capabilities'];calls=[]
            def call(op,wire,**kwargs):
                calls.append((op,wire));self.assertEqual(op,a.OPERATION)
                if wire=='status':return caps
                return dict(ok=True,operation=a.OPERATION,schema=a.SCHEMA,country=wire.split()[1],date_raw=60762795,paused=True,army_xp_raw=0,fixed_point_scale=100000,unit_count=0,templates=[],units=[],snapshot_guard='tu')
            base.game.call=call
            country=dict(units={'division':[]},production={'equipments':{}},manpower={'ratio':0},experience_status={'army_experience':0},deployment={})
            parsed=dict(date='1936.5.24.4',division_templates={'division_template':[]},countries={'AUS':copy.deepcopy(country),'ITA':copy.deepcopy(country)},provinces={},states={})
            with tempfile.TemporaryDirectory() as temp:
                root=Path(temp);save=root/'matching.hoi4';save.write_text('source',encoding='utf-8')
                with patch('native_capture.read_world',return_value=base.world()),patch('parse_save.load_save',side_effect=AssertionError('matching full cache reparsed')):
                    result=capture(base.game,['AUS','ITA'],root/'capture','inuse',1,map_context={},native_division_template_in_use=True,matching_save_path=save,matching_parsed_save=dict(source_path=str(save),parsed=parsed))
                self.assertEqual(len(calls),3)
                for tag in ('AUS','ITA'):
                    self.assertIn(a.BLOCK,result['observations'][tag]);self.assertNotIn('division_template_edit_native',result['observations'][tag])
        finally:base.doCleanups()
    def test_default_off_and_explicit_bounded_slot_queries(self):
        from native_information_requests import validate_queries
        slot=dict(template_handle='0x3d00000034',kind=0,x=0,y=2)
        self.assertEqual(validate_queries({'ITA':dict(division_template_slots=[slot])},['ITA'])['ITA']['division_template_slots'],[slot])
        with self.assertRaises(ValueError):validate_queries({'ITA':dict(division_template_slots=[slot,slot])},['ITA'])
        fixture=json.loads(FIXTURE.read_text(encoding='utf-8'));block=fixture['before'];block['enabled']=False
        with self.assertRaises(ValueError):a.quote_payload('ITA',a.PREFIX+'regiment.remove',dict(template_handle='0x3d00000034',x=0,y=2),block,60793963)

if __name__=='__main__':unittest.main()
