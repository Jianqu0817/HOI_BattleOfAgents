import copy,json,tempfile,unittest
from pathlib import Path
import native_offensive_actions as lifecycle
import native_army_ef_actions as ef
from test_army_ef_execution import EFGame,snapshot
from test_native_offensive_actions import fixture,row
def status():return fixture()[0]['capabilities']
from test_native_observation import observe
from native_proposals import build_player_proposals
from native_observation import IDENTITY,merge_proposal_candidates,validate_request,to_native_plan
from native_turn import NativeTurn,validate_plan
class LifecycleGame(EFGame):
    def __init__(self,kind):super().__init__(kind);self.present=kind==lifecycle.DELETE
    def caps(self):return status()
    def fronts(self,tag):return dict(ok=True,operation='native_army_fronts_read_exp_v26',country=tag,date_raw=self.date,paused=True,fronts=[dict(front_handle='0x100000042',theatre_handle='0x100000043',province_ids=[281],sections=[dict(section_id=1,province_ids=[281])])])
    def domain_raw(self,tag):
        groups=[]
        for i,g in enumerate(self.hierarchy(tag)['groups']):
            orders=[]
            if i==0:
                members=g['member_handles'];p=row(3,2,assigned=copy.deepcopy(members),front='0x100000042',section=1);orders=[p]
                if self.present:
                    p.update(child_order_ids=[88],secondary_child_order_ids=[66]);orders.extend([row(66,2,aux=True,provinces=[282],aux_parents=[3],aux_targets=[101]),row(88,1,provinces=[281],assigned=copy.deepcopy(members),parents=[3],children=[101]),row(101,2,provinces=[282],assigned=copy.deepcopy(members),parents=[88],source=66)])
            groups.append(dict(army_handle=g['army_handle'],root_ids_98=[3]if i==0 else[],root_ids_b0=[],root_ids_c8=[],orders=orders))
        return dict(ok=True,operation=lifecycle.OPERATION,country=tag,date_raw=self.date,paused=True,groups=groups)
    def target_reply(self,tag):return dict(ok=True,operation=lifecycle.OPERATION,country=tag,date_raw=self.date,army_handle='0x100000035',parent_order_id=3,targets=[dict(province_ids=[282],normal_segment_count=1)])
    def ef_block(self,tag):
        block=dict(capabilities=self.caps(),state=self.domain_raw(tag),army_state={'membership':self.raw(tag),'hierarchy':self.hierarchy(tag)},units=self.movement(tag))
        return lifecycle.qualify_targets(block,tag,lambda wire:self.target_reply(tag))

    def call(self,op,payload='',*,request_id):
        if op=='native_army_fronts_read_exp_v26':return self.fronts(payload.split()[1])
        if op!=lifecycle.OPERATION:return super().call(op,payload,request_id=request_id)
        self.calls.append((op,payload,request_id));w=payload.split()
        if w[0]=='status':return self.caps()
        if w[0]=='list':return self.domain_raw(w[1])
        if w[0]=='targets':return self.target_reply(w[2])
        if w[0].startswith('post_'):self.present=w[0]=='post_offensive'
        return dict(ok=True,operation=lifecycle.OPERATION,constructed_verified=True,can_execute=True,queue_accepted=w[0].startswith('post_'),posted=w[0].startswith('post_'),effect_verified=False,created_order_id=0)
class LifecycleExecutionTests(unittest.TestCase):
    def test_create_delete_full_player_chain_queries_clock_and_instance(self):
        from native_information import frozen_query
        targets={lifecycle.CREATE:dict(group_handle='0x100000035',parent_order_id=3,province_ids=[282]),lifecycle.DELETE:dict(group_handle='0x100000035',parent_order_id=3,auxiliary_order_id=66)}
        for kind,target in targets.items():
            with self.subTest(kind=kind),tempfile.TemporaryDirectory()as f:
                game=LifecycleGame(kind);raw=snapshot(game,'AUS');own=observe(snapshots=raw);game.journal=Path(f)/'journal'
                for collection in ('native_army_offensive','native_army_offensive_targets'):self.assertGreaterEqual(frozen_query(own,{k:own[k]for k in IDENTITY},{'collection':collection,'limit':50})['total'],0)
                record=build_player_proposals(game,f,'AUS',[dict(type=kind,args=target)],own,request_prefix='plan.fixture',audit_context={'base_observation':own,'native_snapshot':raw});self.assertEqual(len(record['accepted_candidates']),1,record['results'])
                revised=merge_proposal_candidates(own,record);request={k:revised[k]for k in IDENTITY};request.update(actions=record['accepted_candidates'],reason='fixture');validate_request(request,revised)
                other=observe('ITA',snapshots=snapshot(game,'ITA'));empty={k:other[k]for k in IDENTITY};empty.update(actions=[],reason='none')
                plan=to_native_plan({'AUS':request,'ITA':empty},{'AUS':revised,'ITA':other},step_hours=1);self.assertTrue(plan['native_army_offensive'])
                closed=copy.deepcopy(plan);closed.pop('native_army_offensive')
                with self.assertRaises(ValueError):validate_plan(closed)
                result=NativeTurn(game,plan,Path(f)/'turn',poll_interval=0).run();self.assertEqual(result['status'],'completed');self.assertTrue(result['effects'][0]['effect_observed_after_clock'])
                if kind==lifecycle.CREATE:self.assertEqual(result['effects'][0]['created_order_ids'],dict(auxiliary_order_id=66,arrow_order_id=88,endpoint_order_id=101))
                facts=[json.loads(x)for x in(Path(f)/'turn/audience_facts.jsonl').read_text().splitlines()];fact=next(x for x in facts if x['event']=='action_effect');self.assertTrue(fact['effect_verified'])
                if kind==lifecycle.CREATE:self.assertEqual(fact['created_order_ids'],dict(auxiliary_order_id=66,arrow_order_id=88,endpoint_order_id=101))
                from verify_native_campaign import audit_native_posts
                from verify_campaign import Audit
                intents=[r for r in facts if r['event']=='intent'];receipts={r['request_id']:r for r in facts if r['event']=='receipt'};audit=Audit(Path(f))
                audit_native_posts(audit,intents,receipts,[(row['tag'],a)for row in plan['countries']for a in row['actions']],facts,'plan')
                self.assertTrue(all(c['status']=='passed'for c in audit.checks),audit.checks)
                from verify_native_campaign import audit_native_execution
                identity=dict(pid=game.pid,creation_time=game.creation_time)
                journals={r['request_id']:dict(intent={**identity,'operation':r['operation'],'payload':r['payload'],'request_id':r['request_id']},receipt=dict(ok=True,id=r['request_id'],thread_id=10,main_thread_id=10,result=receipts[r['request_id']]['result']))for r in intents}
                audited=copy.deepcopy(result);audited['save'].update(file_verified=True,path='synthetic.hoi4',sha256='synthetic')
                compat=dict(actions=[dict(country='AUS',action=record['accepted_candidates'][0],status='applied',effect_status='full',verification=dict(observations=fact['observed']))],final_save=dict(sha256='synthetic'))
                audit=Audit(Path(f));audit_native_execution(audit,Path(f),Path(f)/'turn',plan,audited,compat,journals,identity,'offensive',skip_save_bytes=True)
                self.assertTrue(all(c['status']=='passed'for c in audit.checks),audit.checks)
                # The final ledger cannot replace any one of the actual three IDs.
                bad=copy.deepcopy(audited);bad['effects'][0]['created_order_ids']['arrow_order_id']=999
                audit=Audit(Path(f));audit_native_execution(audit,Path(f),Path(f)/'turn',plan,bad,compat,journals,identity,'offensive',skip_save_bytes=True)
                self.assertTrue(any(c['status']=='failed'for c in audit.checks),audit.checks)
                post=next(r for r in intents if r['payload'].startswith('post_'));receipts[post['request_id']]['result']['constructed_verified']=False;audit=Audit(Path(f));audit_native_posts(audit,intents,receipts,[(row['tag'],a)for row in plan['countries']for a in row['actions']],facts,'plan');self.assertTrue(any(c['status']=='failed'for c in audit.checks))


class LifecycleAuditTests(unittest.TestCase):
    def test_original_build_journal_and_tampered_payload(self):
        for kind,target in ((lifecycle.CREATE,dict(group_handle='0x100000035',parent_order_id=3,province_ids=[282])),(lifecycle.DELETE,dict(group_handle='0x100000035',parent_order_id=3,auxiliary_order_id=66))):self.replay(kind,target)
    def replay(self,kind,target):
        from native_proposal_audit import audit_proposal_revision
        from verify_campaign import Audit
        game=LifecycleGame(kind);raw=snapshot(game,'AUS');own=observe(snapshots=raw)
        targets=[{'type':kind,'args':target}]
        with tempfile.TemporaryDirectory() as f:
            root=Path(f);game.journal=root/'journal'
            record=build_player_proposals(game,root,'AUS',targets,own,request_prefix='tree.audit',audit_context={'base_observation':own,'native_snapshot':raw})
            revised=merge_proposal_candidates(own,record)
            record.update(proposed_observation=revised,proposed_identity={k:revised[k] for k in IDENTITY},revision={'base_observation_id':own['observation_id'],'proposed_observation_id':revised['observation_id'],'added_candidate_ids':revised['proposal_revision']['added_candidate_ids']})
            (root/'native_proposals/AUS.json').write_text(json.dumps(record),encoding='utf-8')
            (root/'native_proposals/base').mkdir()
            (root/'native_proposals/base/AUS.json').write_text(json.dumps(own),encoding='utf-8')
            (root/'model_calls').mkdir();(root/'model_calls/native_request_AUS.json').write_text(json.dumps({'response':{'proposals':targets}}),encoding='utf-8')
            identity={'pid':100,'creation_time':200};journals={}
            for op,payload,rid in game.calls:
                if rid=='tree.audit.p01.build':
                    journals[rid]={'intent':{**identity,'operation':op,'payload':payload,'request_id':rid},'receipt':{'ok':True,'id':rid,'thread_id':10,'main_thread_id':10,'result':record['results'][0]['build_receipt']}}
            audit=Audit(root);rebuilt=audit_proposal_revision(audit,root,revised,raw,journals,identity,'tree')
            self.assertEqual(audit.checks[-1]['status'],'passed',audit.checks);self.assertEqual(rebuilt,own)
            journals['tree.audit.p01.build']['intent']['payload']+=' 0x1'
            audit=Audit(root);audit_proposal_revision(audit,root,revised,raw,journals,identity,'tree')
            self.assertEqual(audit.checks[-1]['status'],'failed')


class LifecycleCaptureTests(unittest.TestCase):
    def test_optin_capture_with_own_fronts_and_no_old_flags(self):
        from native_capture import capture
        from test_native_capture import NativeCaptureTests
        from unittest.mock import patch
        base=NativeCaptureTests();base.setUp()
        try:
            fixture=LifecycleGame(lifecycle.CREATE);fixture.date=60762795;fixture.members=[];fixture.refresh();base.game.call=fixture.call;base.game.units=lambda tag,**kw:dict(ok=True,country=tag,units=[])
            with tempfile.TemporaryDirectory()as f,patch('native_capture.read_world',return_value=base.world()):result=capture(base.game,['AUS','ITA'],f,'plan',1,map_context={},native_army_offensive=True)
            self.assertIn('army_offensive_native',result['snapshots']['AUS']);self.assertNotIn('army_plan_execution_native',result['snapshots']['AUS']);self.assertNotIn('organization_native',result['snapshots']['AUS'])
        finally:base.doCleanups()
if __name__=='__main__':unittest.main()
