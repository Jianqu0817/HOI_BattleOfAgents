"""Formal17 full player chain, both journal audits, and legacy isolation."""
import copy,json,tempfile,unittest
from pathlib import Path
from native_production_active_naval_actions import collect,FLAG
import native_production_active_naval_actions as a
from test_production_lifecycle_execution import LifecycleGame
from test_native_proposals import proposal_snapshot
from test_native_observation import observe
from native_observation import IDENTITY,merge_proposal_candidates,to_native_plan
from native_proposals import build_player_proposals
from native_turn import NativeTurn,validate_plan
from native_rpc import NativeRpcError
from native_information import frozen_query,information_brief
from native_proposal_audit import audit_proposal_revision
from verify_native_campaign import audit_native_execution
from verify_campaign import Audit

from test_production_extended_execution import ExtendedGame
class ActiveGame(ExtendedGame):
    def __init__(self,root,**kwargs):
        super().__init__(root,**kwargs)
        self.lines[1].update(active_factories=1,manufacturer_assignment=dict(known=True,handle=None),naval_work=dict(known=True,produced_raw=0,unit_cost_raw=7000000,cached_speed_raw=323007,reserved_manpower=0,amount=-1))
    def call(self,op,payload='',*,request_id):
        if op!=a.OPERATION:return super().call(op,payload,request_id=request_id)
        self.calls.append((op,payload,request_id));w=payload.split();verb=w[0]
        if verb=='status':r={**self.capabilities(),'operation':a.OPERATION,**{v:True for v in a.FEATURES.values()},'active_naval_write_live_validated_at_build':False}
        elif verb=='list':r={'ok':True,'snapshot':self.raw()['snapshot']}
        elif verb=='models':r=self.raw()['catalog']
        else:
            posted=verb.endswith('_post')
            if posted and self.unknown:raise NativeRpcError('lost receipt',request_id=request_id,outcome='unknown')
            if posted:
                if verb=='naval_model_post':
                    line=next(l for l in self.lines if l['handle']==w[3]);line['equipment_variant']={'handle':w[8]};line['naval_work'].update(produced_raw=0,unit_cost_raw=93150000,reserved_manpower=250)
                else:
                    self.lines=[l for l in self.lines if l['handle']!=w[3]]
                    for i,l in enumerate(self.lines):l['priority']=i
            r=dict(constructed_verified=True,can_execute=True,posted=posted,queue_accepted=posted)
        record={'intent':dict(pid=self.pid,creation_time=self.creation_time,operation=op,payload=payload,request_id=request_id),'status':'received','receipt':dict(ok=True,id=request_id,thread_id=10,main_thread_id=10,result=r)}
        (self.journal/(request_id+'.json')).write_text(json.dumps(record));return copy.deepcopy(r)

def setup(game):
    raw=proposal_snapshot();raw['management_native'][a.MODULE]=dict(capabilities=game.call(a.OPERATION,'status',request_id='caps'),state=collect(lambda op,w:game.call(op,w,request_id='read.'+w.split()[0]),'AUS'),candidates=[])
    return raw,observe(snapshots=raw,enable_management_actions=True)

class ActiveProductionTests(unittest.TestCase):
    def test_full_two_actions_and_double_audit(self):
        for kind,target in [(a.MODEL,dict(line_handle='0x200000039',target_variant_handle='0x6b200000046')),(a.REMOVE,dict(line_handle='0x200000039'))]:
            with self.subTest(kind=kind),tempfile.TemporaryDirectory()as f:
                root=Path(f);g=ActiveGame(root);raw,own=setup(g)
                self.assertEqual(frozen_query(own,{k:own[k]for k in IDENTITY},{'collection':'native_active_naval_work','limit':1})['total'],1)
                self.assertIn('active_naval_production',information_brief(own))
                proposal=[dict(type=kind,args=target)]
                record=build_player_proposals(g,root,'AUS',proposal,own,request_prefix='prod.test',audit_context=dict(base_observation=own,native_snapshot=raw))
                self.assertEqual(record['status'],'built',record['results'])
                revised=merge_proposal_candidates(own,record)
                record.update(proposed_observation=revised,proposed_identity={k:revised[k]for k in IDENTITY},revision=dict(base_observation_id=own['observation_id'],proposed_observation_id=revised['observation_id'],added_candidate_ids=revised['proposal_revision']['added_candidate_ids']))
                for name,value in [('native_proposals/AUS.json',record),('native_proposals/base/AUS.json',own),('model_calls/native_request_AUS.json',{'response':{'proposals':proposal}})]:
                    p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(value))
                req={**{k:revised[k]for k in IDENTITY},'actions':record['accepted_candidates'],'reason':'production'}
                other=observe('GER');empty={**{k:other[k]for k in IDENTITY},'actions':[],'reason':'none'}
                plan=to_native_plan({'AUS':req,'GER':empty},{'AUS':revised,'GER':other},step_hours=1);self.assertTrue(plan[FLAG])
                if True:
                    bad=copy.deepcopy(plan);bad.pop(FLAG)
                    with self.assertRaises(ValueError):validate_plan(bad)
                journals=lambda:{p.stem:json.loads(p.read_text())for p in g.journal.glob('*.json')}
                identity=dict(pid=g.pid,creation_time=g.creation_time)
                audit=Audit(root);audit_proposal_revision(audit,root,revised,raw,journals(),identity,'production')
                self.assertTrue(all(x['status']=='passed'for x in audit.checks),audit.checks)
                out=root/'turn';native=NativeTurn(g,plan,out,save_dir=g.save_dir,poll_interval=0).run()
                self.assertTrue(native['effects'][0]['effect_observed_after_clock'])
                facts=[json.loads(x)for x in(out/'audience_facts.jsonl').read_text().splitlines()];effect=next(x for x in facts if x['event']=='action_effect')
                compat=dict(actions=[dict(country='AUS',action=record['accepted_candidates'][0],status='applied',effect_status='full',verification={'observations':effect['observed']})],final_save={'sha256':native['save']['sha256']})
                audit=Audit(root);audit_native_execution(audit,root,out,plan,native,compat,journals(),identity,'production',skip_save_bytes=True)
                self.assertTrue(all(x['status']=='passed'for x in audit.checks),[x for x in audit.checks if x['status']!='passed'])
                self.assertEqual({op for op,w,_ in g.calls if w.startswith(('naval_model_','naval_remove_'))},{a.OPERATION})
    def test_manual_acceptance_entry_without_models_or_injection(self):
        from unittest.mock import patch
        from native_production_active_naval_acceptance import run_fixture
        def capture_fake(game,tags,output,matchid,turnid,**kwargs):
            self.assertTrue(kwargs[a.FLAG]);self.assertTrue(kwargs['enable_management_actions'])
            raw,own=setup(game)
            raw['control']['state']['date_raw']=game.date;raw['state_date_raw']=game.date
            own=observe(snapshots=raw,enable_management_actions=True)
            from test_native_observation import snapshot as ordinary
            other_raw=ordinary('GER',date=game.date);other=observe('GER',snapshots=other_raw)
            cache=kwargs.get('parsed_save_output')
            if cache:cache.parent.mkdir(parents=True,exist_ok=True);cache.write_text(json.dumps({'source_path':str(kwargs['matching_save_path']),'parsed':{}}))
            return dict(observations={'AUS':own,'GER':other},snapshots={'AUS':raw,'GER':other_raw},manifest={'restored_country':'AUS'},map_context={})
        def adapted(native,execution,output,observations,after):
            facts=[json.loads(x)for x in(Path(execution)/'audience_facts.jsonl').read_text().splitlines()];e=next(x for x in facts if x['event']=='action_effect')
            return dict(actions=[dict(country='AUS',action={k:v for k,v in e['action'].items()if k not in ('kind',)}|{'type':e['action']['kind']},status='applied',effect_status='full',verification={'observations':e['observed']})],final_save={'sha256':native['save']['sha256']})
        with tempfile.TemporaryDirectory()as f:
            root=Path(f);g=ActiveGame(root)
            with patch('native_capture.capture',side_effect=capture_fake),patch('native_campaign.adapt_result',side_effect=adapted):
                report=run_fixture(g,root/'acceptance',['AUS','GER'],{'country':'AUS','type':a.MODEL,'args':{'line_handle':'0x200000039','target_variant_handle':'0x6b200000046'}},root/'before.hoi4',g.save_dir,map_context={})
            self.assertTrue(report['accepted'],[r for r in report['audit_checks']if r['status']!='passed'])
            self.assertEqual(report['provider_calls'],0)

    def test_stale_exact_guards_and_no_post_clock(self):
        from test_native_turn import plan as base_plan
        for field in ('active_factories','requested_factories','produced_raw','reserved_manpower'):
            with self.subTest(field=field),tempfile.TemporaryDirectory()as f:
                g=ActiveGame(f);raw,_=setup(g);state=a.snapshot(raw['management_native'][a.MODULE]['state'])
                args=a.bind(a.REMOVE,dict(line_handle='0x200000039'),state)
                container=g.lines[1]if field.endswith('factories')else g.lines[1]['naval_work'];container[field]+=1
                plan=base_plan();plan.update(enable_management_actions=True,native_production_active_naval=True);plan['countries'][0]['actions']=[dict(id='remove',kind=a.REMOVE,**args)]
                with self.assertRaises(RuntimeError):NativeTurn(g,plan,Path(f)/'turn',poll_interval=0).run()
                self.assertFalse(any(w.startswith(('naval_remove_post','step '))for _,w,_ in g.calls))
    def test_unknown_post_never_replays_or_clocks(self):
        from test_native_turn import plan as base_plan
        with tempfile.TemporaryDirectory()as f:
            g=ActiveGame(f,unknown=True);raw,_=setup(g);state=a.snapshot(raw['management_native'][a.MODULE]['state']);args=a.bind(a.REMOVE,dict(line_handle='0x200000039'),state)
            p=base_plan();p.update(enable_management_actions=True,native_production_active_naval=True);p['countries'][0]['actions']=[dict(id='remove',kind=a.REMOVE,**args)]
            with self.assertRaises(NativeRpcError):NativeTurn(g,p,Path(f)/'turn',poll_interval=0).run()
            self.assertEqual(sum(w.startswith('naval_remove_post')for _,w,_ in g.calls),1)
            self.assertFalse(any(w.startswith('step ')for _,w,_ in g.calls))
    def test_full_queue_PP_and_partial_effect_rejected(self):
        with tempfile.TemporaryDirectory()as f:
            g=ActiveGame(f);raw,_=setup(g);state=a.snapshot(raw['management_native'][a.MODULE]['state']);args=a.bind(a.MODEL,dict(line_handle='0x200000039',target_variant_handle='0x6b200000046'),state)
            after=copy.deepcopy(state);after['lines'][1]['equipment_variant']['handle']=args['target_variant'];after['lines'][1]['naval_work'].update(unit_cost_raw=93150000,reserved_manpower=250)
            self.assertTrue(a.effect(a.MODEL,args,after,before=state))
            for key in ('political_power_raw','unrelated','partial'):
                bad=copy.deepcopy(after)
                if key=='political_power_raw':bad[key]=123
                elif key=='unrelated':bad['lines'][0]['active_factories']=99
                else:bad['lines'][1]['naval_work']['produced_raw']=1
                self.assertFalse(a.effect(a.MODEL,args,bad,before=state))
            after['lines'][1]['naval_work']['produced_raw']=123
            self.assertTrue(a.effect(a.MODEL,args,after,after_clock=True))
            after['lines'][1]['handle']='0x300000039'
            self.assertFalse(a.effect(a.MODEL,args,after,after_clock=True))
    def test_two_phase_prepared_source_chains_exact_handle_and_cache(self):
        from unittest.mock import patch
        from native_production_active_naval_acceptance import run_active_naval_lifecycle
        with tempfile.TemporaryDirectory()as f:
            root=Path(f);cache=root/'cache.json';cache.write_text(json.dumps(dict(source_path='next.hoi4',parsed={})))
            report=dict(accepted=True,save={'path':'next.hoi4'},parsed_cache=str(cache),effects=[])
            with patch('native_production_active_naval_acceptance.run_fixture',return_value=report)as fixture:
                result=run_active_naval_lifecycle(None,root/'accept',['AUS','GER'],'0x200000039','0x6b200000046','before.hoi4',root,player='AUS')
            self.assertTrue(result['accepted']);self.assertEqual(fixture.call_count,2)
            first,second=[c.args[3]for c in fixture.call_args_list]
            self.assertEqual([first['type'],second['type']],[a.MODEL,a.REMOVE]);self.assertEqual(first['args']['line_handle'],second['args']['line_handle'])
            self.assertEqual(fixture.call_args_list[1].kwargs['matching_parsed_save']['source_path'],'next.hoi4')
    def test_cannot_mix_production_or_gain_optin_by_capture(self):
        from native_game import validate_management_order
        from native_production_backend import for_plan,legacy
        self.assertIs(for_plan({a.FLAG:True}),legacy)
        with self.assertRaises(ValueError):validate_management_order([a.MODEL,'production.factories'])
        with tempfile.TemporaryDirectory()as f:
            g=ActiveGame(f);_,own=setup(g);other=observe('GER');observations={'AUS':own,'GER':other}
            requests={tag:{**{k:o[k]for k in IDENTITY},'actions':[],'reason':'hold'}for tag,o in observations.items()}
            self.assertNotIn(a.FLAG,to_native_plan(requests,observations,step_hours=1))

if __name__=='__main__':unittest.main()
