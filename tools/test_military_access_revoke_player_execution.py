"""Full H2 frozen player chain with real native receipt shape, no DLL or RPC."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import native_military_access_revoke_actions as dip
from native_capture import capture
from native_information import IDENTITY,frozen_query
from native_observation import merge_proposal_candidates,to_native_plan
from native_proposals import build_player_proposals
from native_proposal_audit import audit_proposal_revision
from native_turn import NativeTurn,validate_plan
from native_rpc import NativeRpcError
from test_trade_player_execution import TradeGame
from verify_campaign import Audit
from verify_native_campaign import audit_native_execution

class RevokeGame(TradeGame):
    def __init__(self,folder):
        super().__init__(folder);self.active=True;self.post_count=0;self.can=True;self.unknown_post=False;self.access_target="GER"
    def call(self,op,payload='',*,request_id):
        if op==dip.IDENTITY_OPERATION and payload.startswith('country_identity '):
            self.calls.append((op,payload,request_id));tag=payload.split()[2]
            result=dict(ok=True,kind='public_country_identity',requested_tag=tag,tag=tag,tag_known=True,index=self.index[tag],date_raw=self.date,private_inbox_read=False)
            row=dict(intent=dict(pid=self.pid,creation_time=self.creation_time,operation=op,payload=payload,request_id=request_id),status='received',receipt=dict(ok=True,id=request_id,thread_id=4,main_thread_id=4,result=result))
            (self.journal/(request_id+'.json')).write_text(json.dumps(row),encoding='utf-8');return result
        if op!=dip.OPERATION:return super().call(op,payload,request_id=request_id)
        self.calls.append((op,payload,request_id));w=payload.split()
        if w[0]=='status':
            r=dict(ok=True,operation=op,experimental=False,action='renounce_own_military_access',supported_actions=['renounce_own_military_access'],ready=True,abi_ready=True,live_validated=True,live_effect_verified=True,normal_command_queue=True)
        else:
            actor,target=w[2:4];a,b=self.index[actor],self.index[target]
            rows=[]
            if self.active and set((actor,target))==set(("AUS",self.access_target)):
                for owner in (self.index['AUS'],self.index[self.access_target]):
                    rows.append(dict(handle='0x123',vtable_rva='0x29dcd88',owner_index=owner,first_index=self.index['AUS'],second_index=self.index[self.access_target],start_date_raw=1))
            snapshot=dict(date_raw=self.date,paused=True,played_index=self.index[self.played],actor_index=a,recipient_index=b,bilateral_inventory_complete=True,relations=rows)
            if w[0]=='read_access':r=dict(ok=True,kind='native_military_access_revoke_read',snapshot=snapshot)
            else:
                posted=w[0]=='post_revoke'
                r=dict(ok=True,kind='native_military_access_revoke_attempt',action='renounce_own_military_access',normal_ui_available=True,can_execute=self.can,post_attempted=posted,queue_accepted=posted,effect_verified=False,cost_raw=None,cooldown_raw=None,before=snapshot)
                if posted:
                    self.post_count+=1
                    if self.unknown_post:raise NativeRpcError('unknown revoke',request_id=request_id,outcome='unknown')
                    self.active=False
        record={'intent':dict(pid=self.pid,creation_time=self.creation_time,operation=op,payload=payload,request_id=request_id),'status':'received','receipt':dict(ok=True,id=request_id,thread_id=4,main_thread_id=4,result=r)}
        (self.journal/(request_id+'.json')).write_text(json.dumps(record),encoding='utf-8');return copy.deepcopy(r)

def collect(game,root,kind):
    world=dict(source={},countries={'AUS':{},'GER':{}},states={},provinces={},public_wars=[])
    with patch('native_capture.read_world',return_value=world),patch('native_events.read_pending',return_value={'pending':[]}):
        return capture(game,['AUS','GER'],root,'renounce-test',1,map_context={},native_military_access_revoke=True)

def player_chain(game,root,kind,tag,target):
    frozen=collect(game,root/'capture',kind);own=frozen['observations'][tag];raw=frozen['snapshots'][tag]
    query=dip.FLAG
    assert frozen_query(own,{k:own[k] for k in IDENTITY},{'collection':query})['total']==int(game.access_target=='GER')
    game.control(game.played,tag,request_id='fixture.control.'+tag)
    proposals=[dict(type=kind,args=target)]
    record=build_player_proposals(game,root,tag,proposals,own,request_prefix='prop.diplomacy.'+tag,audit_context={'base_observation':own,'native_snapshot':raw})
    assert record['status']=='built',record
    revised=merge_proposal_candidates(own,record)
    record.update(proposed_observation=revised,proposed_identity={k:revised[k] for k in IDENTITY},
        revision=dict(base_observation_id=own['observation_id'],proposed_observation_id=revised['observation_id'],added_candidate_ids=revised['proposal_revision']['added_candidate_ids']))
    for name,value in [(f'native_proposals/{tag}.json',record),(f'native_proposals/base/{tag}.json',own),(f'model_calls/native_request_{tag}.json',{'response':{'proposals':proposals}})]:
        p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(value),encoding='utf-8')
    journals=lambda:{p.stem:json.loads(p.read_text()) for p in game.journal.glob('*.json')}
    identity=dict(pid=game.pid,creation_time=game.creation_time)
    audit=Audit(root);audit_proposal_revision(audit,root,revised,raw,journals(),identity,'proposal')
    assert all(r['status']=='passed' for r in audit.checks),audit.checks
    frozen['observations'][tag]=revised
    requests={t:{**{k:o[k] for k in IDENTITY},'actions':record['accepted_candidates'] if t==tag else [],'reason':'fixture'} for t,o in frozen['observations'].items()}
    plan=to_native_plan(requests,frozen['observations'],step_hours=1)
    output=root/'turn';native=NativeTurn(game,plan,output,save_dir=game.save_dir,poll_interval=0).run()
    assert native['effects'][0]['effect_observed_after_clock']
    facts=[json.loads(r) for r in (output/'audience_facts.jsonl').read_text().splitlines()]
    effect=next(r for r in facts if r['event']=='action_effect')
    from native_campaign import adapt_result
    for country,request in requests.items():
        path=root/'requests'/(country+'.json');path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(request),encoding='utf-8')
    after=collect(game,root/'after',kind)
    compatibility=adapt_result(native,output,root,frozen['observations'],after)
    assert compatibility['actions'][0]['status']=='applied'
    assert compatibility['actions'][0]['effect_status']=='full'
    audit=Audit(root);audit_native_execution(audit,root,output,plan,native,compatibility,journals(),identity,'diplomacy',skip_save_bytes=True)
    assert all(r['status']=='passed' for r in audit.checks),[r for r in audit.checks if r['status']!='passed']
    return record,plan,native

class Tests(unittest.TestCase):
    def test_full_player_chain(self):
        with tempfile.TemporaryDirectory() as folder:
            game=RevokeGame(folder)
            record,plan,native=player_chain(game,Path(folder)/'chain',dip.KIND,'AUS',{'recipient':'GER'})
            self.assertEqual(game.post_count,1);self.assertFalse(game.active)
            self.assertTrue(plan[dip.FLAG]);self.assertTrue(native['effects'][0]['effect_observed_after_clock'])
    def test_nonparticipant_target_full_chain_and_own_followup_query(self):
        with tempfile.TemporaryDirectory() as folder:
            game=RevokeGame(folder);game.access_target='FRA';game.ai['FRA']=True;root=Path(folder)/'chain'
            record,plan,native=player_chain(game,root,dip.KIND,'AUS',{'recipient':'FRA'})
            self.assertEqual({r['tag']for r in plan['countries']},{'AUS','GER'})
            self.assertEqual(game.post_count,1);self.assertTrue(game.ai['FRA'])
            baseline=record['base_observation'][dip.BLOCK]
            self.assertNotIn('FRA',baseline['pairs'])
            revised=record['proposed_observation'];self.assertIn('FRA',revised[dip.BLOCK]['pairs'])
            self.assertIn('renounce_target_baseline',record['results'][0])
            later=json.loads((root/'after/observations.json').read_text())
            own=later['AUS'];foreign=later['GER']
            rows=frozen_query(own,{k:own[k]for k in IDENTITY},{'collection':dip.FLAG})
            self.assertEqual(rows['total'],1)
            self.assertFalse(own[dip.BLOCK]['pairs']['FRA']['snapshot']['relations'])
            self.assertNotIn('FRA',foreign[dip.BLOCK]['pairs'])
            self.assertFalse(any('inbox' in wire for op,wire,_ in game.calls if op in {dip.OPERATION,dip.IDENTITY_OPERATION}))
            self.assertFalse(any(op=='native_control_v1' and ('FRA' in wire.split())for op,wire,_ in game.calls))
            from native_army_ef_acceptance import proposal_request_ids
            self.assertTrue(set(record['results'][0]['renounce_target_request_ids'].values())<=proposal_request_ids(record))

    def test_external_no_permission_rejects_without_probe_or_post_and_replays(self):
        from native_proposals import rebuild_proposed_observation
        with tempfile.TemporaryDirectory() as folder:
            game=RevokeGame(folder);game.access_target='FRA';game.active=False;root=Path(folder)/'negative'
            frozen=collect(game,root/'capture',dip.KIND);own=frozen['observations']['AUS'];raw=frozen['snapshots']['AUS']
            game.control(game.played,'AUS',request_id='negative.control')
            proposals=[dict(type=dip.KIND,args={'recipient':'FRA'})]
            record=build_player_proposals(game,root,'AUS',proposals,own,request_prefix='negative.external',audit_context={'base_observation':own,'native_snapshot':raw})
            self.assertEqual(record['status'],'rejected');self.assertIn('renounce_target_baseline',record['results'][0])
            self.assertFalse(any(w.startswith(('probe_revoke','post_revoke'))for _,w,_ in game.calls))
            revised=merge_proposal_candidates(own,record)
            record.update(proposed_observation=revised,proposed_identity={k:revised[k]for k in IDENTITY},revision=dict(base_observation_id=own["observation_id"],proposed_observation_id=revised["observation_id"],added_candidate_ids=revised.get("proposal_revision",{}).get("added_candidate_ids")))
            (root/"native_proposals/AUS.json").write_text(json.dumps(record),encoding="utf-8")
            for relative,value in [('native_proposals/base/AUS.json',own),('model_calls/native_request_AUS.json',{'response':{'proposals':proposals}})]:
                path=root/relative;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(value),encoding='utf-8')
            journals={p.stem:json.loads(p.read_text())for p in game.journal.glob('*.json')}
            audit=Audit(root);audit_proposal_revision(audit,root,revised,raw,journals,dict(pid=game.pid,creation_time=game.creation_time),'negative')
            self.assertTrue(all(c['status']=='passed'for c in audit.checks),audit.checks)

    def test_proposal_only_cli_runner_rejects_external_without_execution(self):
        import native_military_access_revoke_acceptance as fixture
        with tempfile.TemporaryDirectory()as folder:
            game=RevokeGame(folder);game.access_target='FRA';game.active=False;root=Path(folder)
            frozen=collect(game,root/'initial',dip.KIND)
            with patch('native_capture.capture',return_value=frozen):
                report=fixture.run_proposal_only(game,root/'negative',['AUS','GER'],dict(country='AUS',type=dip.KIND,args={'recipient':'FRA'}),'matching')
            self.assertTrue(report['refusal_verified']);self.assertFalse(report['post_attempted']);self.assertFalse(report['clock_advanced'])
            self.assertEqual(game.post_count,0)
            self.assertFalse(any(op=='native_clock_v1'and w.startswith('step ')for op,w,_ in game.calls))

    def test_same_pair_lock_is_global_only_for_diplomacy(self):
        import native_diplomacy_actions as send
        with tempfile.TemporaryDirectory() as folder:
            game=RevokeGame(folder);root=Path(folder)
            frozen=collect(game,root/'capture',dip.KIND);b=frozen['observations']['AUS'][dip.BLOCK]
            h=dict(id='h',kind=dip.KIND,**dip.bind(dip.KIND,{'recipient':'GER'},b,country='AUS',date_raw=game.date,own_index=game.index['AUS']))
            a=dict(id='s',kind=send.SEND,process_identity=dict(pid=game.pid,creation_time=game.creation_time),own_native_index=1,
                   expected_date=game.date,actor='GER',recipient='AUS',actor_index=1,recipient_index=game.index['AUS'],
                   expected_requested_matches=0,expected_reverse_matches=1,expected_local_post_date_raw=None)
            plan=dict(schema='iron.native-turn.v1',step_hours=1,native_military_access_revoke=True,native_diplomacy_send=True,
                      countries=[dict(tag='AUS',actions=[h]),dict(tag='GER',actions=[a])])
            with self.assertRaisesRegex(ValueError,'same guarded field'):validate_plan(plan)
            a['recipient']='FRA';a['recipient_index']=2
            validate_plan(plan)
            plan[dip.FLAG]=False
            with self.assertRaises(ValueError):validate_plan(plan)

    def test_refusal_and_unknown_no_repost(self):
        for target in ('GER','FRA'):
            for unknown in (False,True):
                with self.subTest(target=target,unknown=unknown),tempfile.TemporaryDirectory() as folder:
                    game=RevokeGame(folder);game.access_target=target;game.can=unknown;game.unknown_post=unknown
                    with self.assertRaises((AssertionError,RuntimeError,NativeRpcError)):
                        player_chain(game,Path(folder)/'chain',dip.KIND,'AUS',{'recipient':target})
                    self.assertEqual(game.post_count,1 if unknown else 0)

if __name__=='__main__':unittest.main()
