"""H4 complete shared fake chain. No process, bridge DLL, or live game access."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import native_justification_actions as a
from native_capture import capture
from native_information import IDENTITY,frozen_query
from native_observation import merge_proposal_candidates,to_native_plan
from native_proposals import build_player_proposals
from native_proposal_audit import audit_proposal_revision
from native_turn import NativeTurn,validate_plan
from native_rpc import NativeRpcError
from test_trade_player_execution import TradeGame
from test_native_justification_v4 import block as sample_block,read as sample_read,row as sample_row
from verify_campaign import Audit
from verify_native_campaign import audit_native_execution

class JustificationGame(TradeGame):
    def __init__(self,folder):
        super().__init__(folder);self.index.update(ITA=16,SWI=20);self.ai.update(ITA=False,SWI=True);self.played='ITA'
        self.rows={};self.pp={tag:9000000 for tag in self.index};self.posts=0;self.can=True;self.unknown_post=False
    def own(self,tag):
        old=dict(handle='0x100'+str(self.index[tag]),vtable_rva='0x29c1f08',type=13424)
        tasks=[old]+copy.deepcopy(self.rows.get(tag,[]))
        for t in tasks:
            if t.get('vtable_rva')==a.sdk.TASK_VTABLE:t.update(ui_estimated_end_date_raw=self.date+480)
        r=sample_read(tasks,date=self.date,pp=self.pp[tag]);r['snapshot'].update(actor_index=self.index[tag],played_index=self.index[self.played]);r['snapshot']['goals']=[]
        r['baseline_token']=json.dumps(r['snapshot'],separators=(',',':')).encode().hex();return r
    def call(self,op,payload='',*,request_id):
        w=payload.split()
        existing=self.journal/(request_id+'.json')
        if op==a.OPERATION and existing.exists():
            saved=json.loads(existing.read_text(encoding='utf-8'))
            if saved['intent']!=dict(pid=self.pid,creation_time=self.creation_time,operation=op,payload=payload,request_id=request_id):raise ValueError('same request ID changed payload')
            if 'receipt'not in saved:raise NativeRpcError('original request remains unknown',request_id=request_id,outcome='unknown')
            return copy.deepcopy(saved['receipt']['result'])
        if op==a.IDENTITY_OPERATION and w[0]=='country_identity':
            tag=w[2];r=dict(ok=True,kind='public_country_identity',requested_tag=tag,tag=tag,tag_known=True,index=self.index[tag],date_raw=self.date,private_inbox_read=False)
        elif op==a.OPERATION:
            if w[0]=='status':r=sample_block(sample_read())['capabilities']
            else:
                tag=w[2];before=self.own(tag)
                if w[0]=='list':r=before
                elif w[0]=='types':r=dict(ok=True,date_raw=self.date,types=[dict(index=1,key='take_state')])
                elif w[0]=='states':r=dict(ok=True,date_raw=self.date,recipient_index=self.index[w[3]],states=[3])
                else:
                    target=w[3];cancel=w[0].endswith('cancel');post=w[0].startswith('post_')
                    cb=int(w[6]if cancel else w[4]);state=int(w[7]if cancel else w[5])
                    if w[0]!='quote_create':assert w[-1]==before['baseline_token'],'native complete fresh guard'
                    r=dict(ok=True,kind='native_justification_attempt',operation=w[0],actor=tag,recipient=target,recipient_index=self.index[target],cb_type_index=cb,state_id=state,constructed_verified=True,normal_ui_available=True,can_execute=self.can,posted=post and self.can,queue_accepted=post and self.can,effect_verified=False,cost_raw=None if cancel else 400000,cost_semantics='unknown_cancel_refund'if cancel else'normal_engine_dynamic_create_quote',estimated_duration_days=None if cancel else 20,long_term_completion='unknown',before=before['snapshot'],before_token=before['baseline_token'])
                    if post and self.can:
                        self.posts+=1
                        if self.unknown_post:
                            self.calls.append((op,payload,request_id));(self.journal/(request_id+'.json')).write_text(json.dumps(dict(status='sent',intent=dict(pid=self.pid,creation_time=self.creation_time,operation=op,payload=payload,request_id=request_id))),encoding='utf-8')
                            raise NativeRpcError('unknown H4 Post',request_id=request_id,outcome='unknown')
                        if cancel:self.rows[tag]=[t for t in self.rows.get(tag,[])if t['handle']!=w[4]]
                        else:
                            t=sample_row();t.update(handle='0x4000',actor_index=self.index[tag],recipient_index=self.index[target],cb_type_index=cb,states=[state],ui_estimated_end_date_raw=self.date+480)
                            self.rows[tag]=[t];self.pp[tag]-=400000
        else:return super().call(op,payload,request_id=request_id)
        self.calls.append((op,payload,request_id));record=dict(status='received',intent=dict(pid=self.pid,creation_time=self.creation_time,operation=op,payload=payload,request_id=request_id),receipt=dict(ok=True,id=request_id,thread_id=4,main_thread_id=4,result=r))
        (self.journal/(request_id+'.json')).write_text(json.dumps(record),encoding='utf-8');return copy.deepcopy(r)

def collect(game,path,enabled=True):
    world=dict(source={},countries={'GER':{},'ITA':{}},states={},provinces={},public_wars=[])
    with patch('native_capture.read_world',return_value=world),patch('native_events.read_pending',return_value={'pending':[]}):
        return capture(game,['GER','ITA'],path,'H4-test',1,map_context={},native_justification=enabled)

def chain(game,root,kind):
    frozen=collect(game,root/'capture');own=frozen['observations']['ITA'];raw=frozen['snapshots']['ITA']
    initial_status=frozen_query(own,{k:own[k]for k in IDENTITY},{'collection':'native_justification_target_status'})
    assert isinstance(initial_status['rows'],list)
    target=dict(recipient='SWI',cb_type_index=1,state_id=3)if kind==a.CREATE else dict(recipient='SWI',handle='0x4000')
    game.control(game.played,'ITA',request_id='fixture.control')
    proposals=[dict(type=kind,args=target)]
    record=build_player_proposals(game,root,'ITA',proposals,own,request_prefix='H4.proposal.'+root.name,audit_context={'base_observation':own,'native_snapshot':raw})
    assert record['status']=='built',record
    revised=merge_proposal_candidates(own,record)
    record.update(proposed_observation=revised,proposed_identity={k:revised[k]for k in IDENTITY},revision=dict(base_observation_id=own['observation_id'],proposed_observation_id=revised['observation_id'],added_candidate_ids=revised['proposal_revision']['added_candidate_ids']))
    for name,value in [('native_proposals/ITA.json',record),('native_proposals/base/ITA.json',own),('model_calls/native_request_ITA.json',{'response':{'proposals':proposals}})]:
        p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(value),encoding='utf-8')
    journals=lambda:{p.stem:json.loads(p.read_text(encoding='utf-8'))for p in game.journal.glob('*.json')}
    identity=dict(pid=game.pid,creation_time=game.creation_time)
    audit=Audit(root);audit_proposal_revision(audit,root,revised,raw,journals(),identity,'H4.proposal')
    assert all(c['status']=='passed'for c in audit.checks),audit.checks
    frozen['observations']['ITA']=revised
    requests={tag:{**{k:o[k]for k in IDENTITY},'actions':record['accepted_candidates']if tag=='ITA'else[],'reason':'H4 fake'}for tag,o in frozen['observations'].items()}
    plan=to_native_plan(requests,frozen['observations'],step_hours=1)
    output=root/'execution';native=NativeTurn(game,plan,output,save_dir=game.save_dir,poll_interval=0).run()
    assert native['effects'][0]['effect_observed_after_clock'],native
    from native_campaign import adapt_result
    for tag,request in requests.items():
        p=root/'requests'/(tag+'.json');p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(request),encoding='utf-8')
    after=collect(game,root/'after');compatibility=adapt_result(native,output,root,frozen['observations'],after)
    audit=Audit(root);audit_native_execution(audit,root,output,plan,native,compatibility,journals(),identity,'H4.execution',skip_save_bytes=True)
    assert all(c['status']=='passed'for c in audit.checks),[c for c in audit.checks if c['status']!='passed']
    return record,plan,native,after,audit

class Tests(unittest.TestCase):
    def test_external_create_then_fresh_cancel_player_chains_and_two_audits(self):
        with tempfile.TemporaryDirectory()as folder:
            root=Path(folder);game=JustificationGame(folder)
            first=chain(game,root/'create',a.CREATE)
            self.assertEqual(game.posts,1);self.assertEqual(game.rows['ITA'][0]['handle'],'0x4000')
            self.assertNotIn('SWI',first[3]['observations']);self.assertNotIn('SWI',first[3]['observations']['GER'][a.BLOCK]['recipients'])
            second=chain(game,root/'cancel',a.CANCEL)
            self.assertEqual(game.posts,2);self.assertFalse(game.rows['ITA']);self.assertTrue(game.ai['SWI']);self.assertEqual(game.played,'ITA')
            self.assertEqual(a.target_state(second[3]['observations']['ITA'][a.BLOCK],'ITA','SWI')['status'],'known_empty')
            self.assertFalse(any('inbox'in wire for op,wire,_ in game.calls))
            self.assertFalse(any(op=='native_control_v1'and 'SWI'in wire.split()for op,wire,_ in game.calls))
            from native_army_ef_acceptance import proposal_request_ids
            self.assertTrue(set(first[0]['results'][0]['justification_revision_request_ids'].values())<=proposal_request_ids(first[0]))
            # No clock validation can fabricate an effect from an absent actual receipt.
            facts=[json.loads(r)for r in(root/'create/execution/audience_facts.jsonl').read_text(encoding='utf-8').splitlines()]
            effect=next(r for r in facts if r['event']=='action_effect');action=effect['action']
            self.assertFalse(NativeTurn.effect(action,effect['observed']))
            self.assertFalse(NativeTurn.effect(action,first[2]['effects'][0]['observed'],after_clock=True,receipt=effect['justification_post_receipt']))
    def test_default_false_zero_domain_reads(self):
        with tempfile.TemporaryDirectory()as folder:
            game=JustificationGame(folder);out=collect(game,Path(folder)/'capture',False)
            self.assertNotIn(a.BLOCK,out['observations']['ITA']);self.assertFalse(any(op==a.OPERATION for op,_,_ in game.calls))

    def test_real_shared_pp_locks_same_actor_and_distinct_actor_for_four_domains(self):
        from test_native_justification_v4 import create_args
        from test_native_advisor_actions import FIXTURE,args_for
        import native_advisor_actions as advisor
        args=create_args();action=dict(id='justify',kind=a.CREATE,**args)
        date=args['expected_date']
        others=[dict(id='advisor',kind=advisor.KIND,**args_for(FIXTURE['phases'][0])),
                dict(id='law',kind='politics.law',expected_date=date,expected_idea='old_law',idea='new_law',expected_pp_raw=1,expected_cost_raw=0),
                dict(id='decision',kind='decision.select',expected_date=date,decision='target',expected_pp_raw=1,expected_cost_raw=0),
                dict(id='cf',kind='focus.continuous.select',expected_date=date,expected_regular_focus='-',expected_continuous_focus='-',focus='continuous_repair',expected_pp_raw=1)]
        for other in others:
            with self.subTest(kind=other['kind']):
                plan=dict(schema='iron.native-turn.v1',step_hours=1,native_justification=True,native_advisors=True,enable_management_actions=True,countries=[dict(tag='ITA',actions=[action,other]),dict(tag='GER',actions=[])])
                with self.assertRaisesRegex(ValueError,'resource|guarded'):validate_plan(plan)
                plan['countries'][0]['actions']=[action];plan['countries'][1]['actions']=[other]
                validate_plan(plan)
    def test_shared_pair_global_but_pp_not_global(self):
        from test_native_justification_v4 import create_args
        x=create_args();y=copy.deepcopy(x);y.update(actor='FIN',recipient='ITA',own_native_index=28,recipient_index=16)
        sy=y['before']['snapshot'];sy.update(actor_index=28,played_index=28)
        y['before']['baseline_token']=json.dumps(sy,separators=(',',':')).encode().hex()
        y['quote'].update(actor='FIN',recipient='ITA',recipient_index=16,before=copy.deepcopy(sy),before_token=y['before']['baseline_token'])
        p=dict(schema='iron.native-turn.v1',step_hours=1,native_justification=True,countries=[dict(tag='ITA',actions=[dict(id='a',kind=a.CREATE,**x)]),dict(tag='FIN',actions=[dict(id='b',kind=a.CREATE,**y)])])
        with self.assertRaisesRegex(ValueError,'resource|guarded'):validate_plan(p)
        y['recipient']='SWI';y['recipient_index']=20;y['quote'].update(recipient='SWI',recipient_index=20)
        p['countries'][1]['actions']=[dict(id='b',kind=a.CREATE,**y)]
        validate_plan(p)
    def test_unknown_post_no_replay_or_clock_and_can_false_no_post(self):
        with tempfile.TemporaryDirectory()as folder:
            game=JustificationGame(folder);game.unknown_post=True;root=Path(folder)/'unknown'
            with self.assertRaises(NativeRpcError):chain(game,root,a.CREATE)
            self.assertEqual(game.posts,1)
            op,wire,rid=next((op,wire,rid)for op,wire,rid in game.calls if op==a.OPERATION and wire.startswith('post_create'))
            with self.assertRaises(NativeRpcError):game.call(op,wire,request_id=rid)
            self.assertEqual(game.posts,1)
            self.assertFalse(any(op=='native_clock_v1'and wire.startswith('step ')for op,wire,_ in game.calls))
            plan=json.loads((root/'execution/plan.json').read_text(encoding='utf-8'))
            with self.assertRaises(FileExistsError):NativeTurn(game,plan,root/'execution').run()
            self.assertEqual(game.posts,1)
        with tempfile.TemporaryDirectory()as folder:
            root=Path(folder);game=JustificationGame(folder);game.can=False;frozen=collect(game,root/'capture')
            own=frozen['observations']['ITA'];record=build_player_proposals(game,root,'ITA',[dict(type=a.CREATE,args=dict(recipient='SWI',cb_type_index=1,state_id=3))],own,request_prefix='reject',audit_context={'base_observation':own,'native_snapshot':frozen['snapshots']['ITA']})
            self.assertEqual(record['status'],'rejected');self.assertEqual(game.posts,0)
    def test_missing_quote_journal_fails_original_replay_and_cancel_source_uses_real_handle(self):
        with tempfile.TemporaryDirectory()as folder:
            root=Path(folder);game=JustificationGame(folder);record,plan,native,after,audit=chain(game,root/'create',a.CREATE)
            journals={p.stem:json.loads(p.read_text(encoding='utf-8'))for p in game.journal.glob('*.json')}
            journals.pop(record['results'][0]['justification_revision_request_ids']['quote'])
            bad=Audit(root);audit_proposal_revision(bad,root/'create',record['proposed_observation'],record['native_snapshot'],journals,dict(pid=game.pid,creation_time=game.creation_time),'missing-quote')
            self.assertTrue(any(c['status']!='passed'for c in bad.checks))
            from native_justification_acceptance import cancel_proposal_from_run
            (root/'create/live_acceptance.json').write_text(json.dumps(dict(accepted=True,kind=a.CREATE)),encoding='utf-8')
            self.assertEqual(cancel_proposal_from_run(root/'create'),dict(country='ITA',type=a.CANCEL,args=dict(recipient='SWI',handle='0x4000')))

    def test_completed_create_cancel_allows_new_same_input_create_and_original_id_returns_receipt(self):
        with tempfile.TemporaryDirectory()as folder:
            root=Path(folder);game=JustificationGame(folder)
            first=chain(game,root/'create',a.CREATE);chain(game,root/'cancel',a.CANCEL)
            third=chain(game,root/'create_again',a.CREATE)
            self.assertEqual(game.posts,3);self.assertEqual(game.rows['ITA'][0]['states'],[3])
            post=next((op,wire,rid)for op,wire,rid in game.calls if op==a.OPERATION and wire.startswith('post_create'))
            op,wire,rid=post;original=json.loads((game.journal/(rid+'.json')).read_text(encoding='utf-8'))['receipt']['result']
            self.assertEqual(game.call(op,wire,request_id=rid),original);self.assertEqual(game.posts,3)
            with self.assertRaises(ValueError):game.call(op,wire+' changed',request_id=rid)

if __name__=='__main__':unittest.main()
