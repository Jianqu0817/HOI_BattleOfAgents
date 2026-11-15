"""Formal40 fresh player targets, full source/epoch retention and both journal audits."""
import copy,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import native_plan_management_actions as a
import native_army_ef_actions as ef
from test_army_ef_execution import EFGame,snapshot
from test_native_plan_management_actions import block
from test_native_offensive_actions import row
from test_native_observation import observe
from native_proposals import build_player_proposals
from native_observation import IDENTITY,merge_proposal_candidates,validate_request,to_native_plan
from native_turn import NativeTurn,validate_plan
from native_information import frozen_query

class ManagementGame(EFGame):
    def __init__(self,kind,desired=False):
        super().__init__(kind);self.desired=desired;self.assigned_subset=not(kind==a.ASSIGN and desired);self.enabled=kind==a.EXECUTE and not desired;self.epoch=90 if self.enabled else a.UNSET_ACTIVATION_DATE_RAW
    def caps(self):return block()['capabilities']
    def domain_raw(self,tag):
        groups=[]
        for i,g in enumerate(self.hierarchy(tag)['groups']):
            orders=[]
            if i==0:
                members=g['member_handles'];assigned=copy.deepcopy(members)
                if not self.assigned_subset:assigned.remove('0x700000033')
                p=row(3,2,assigned=assigned,front='0x100000042',section=1);p.update(executing=self.enabled,execution_activation_date_raw=self.epoch);orders=[p]
                if self.kind==a.EXECUTE:
                    p.update(child_order_ids=[103],secondary_child_order_ids=[19]);aux=row(19,2,aux=True,provinces=[282],aux_parents=[3],aux_targets=[77]);endpoint=row(77,2,provinces=[282],parents=[103],assigned=copy.deepcopy(members),source=19);arrow=row(103,1,provinces=[281],parents=[3],children=[77],assigned=copy.deepcopy(members))
                    aux['execution_activation_date_raw']=a.UNSET_ACTIVATION_DATE_RAW
                    for n in (endpoint,arrow):n.update(executing=self.enabled,execution_activation_date_raw=self.epoch)
                    orders.extend([aux,endpoint,arrow])
            groups.append(dict(army_handle=g['army_handle'],root_ids_98=[3]if i==0 else[],root_ids_b0=[],root_ids_c8=[],orders=orders))
        return dict(ok=True,operation=a.OPERATION,country=tag,date_raw=self.date,paused=True,source='own_registered_group_arrays_98_b0_c8_then_order_children_1f8_2d0',front_reference_and_range_known=True,groups=groups)
    def ef_block(self,tag):return dict(capabilities=self.caps(),state=self.domain_raw(tag),army_state=dict(membership=self.raw(tag),hierarchy=self.hierarchy(tag)),units=self.movement(tag))
    def call(self,op,payload='',*,request_id):
        if op!=a.OPERATION:return super().call(op,payload,request_id=request_id)
        self.calls.append((op,payload,request_id));w=payload.split()
        if w[0]=='status':return self.caps()
        if w[0]=='list':return self.domain_raw(w[1])
        assert w[-1]==a.source_wire(self.domain_raw(w[2])),'native full source guard mismatch'
        post=w[0]=='post_manage'
        if post:
            if w[6]=='execute':
                self.enabled=bool(int(w[8]))
                if self.enabled and self.epoch==a.UNSET_ACTIVATION_DATE_RAW:self.epoch=int(w[1])
            else:self.assigned_subset=w[6]=='assign'
        return dict(ok=True,operation=a.OPERATION,experimental=False,constructed_verified=True,normal_gui_selection_verified=True,can_execute=True,posted=post,queue_accepted=post,effect_verified=False)

class ManagementExecutionTests(unittest.TestCase):
    def test_four_fresh_player_phases_revision_seal_clock_and_both_audits(self):
        from native_proposal_audit import audit_proposal_revision
        from verify_native_campaign import audit_native_execution
        from verify_campaign import Audit
        for kind,desired in ((a.ASSIGN,False),(a.ASSIGN,True),(a.EXECUTE,True),(a.EXECUTE,False)):
            with self.subTest(kind=kind,desired=desired),tempfile.TemporaryDirectory()as f:
                root=Path(f);g=ManagementGame(kind,desired);g.journal=root/'journal';raw=snapshot(g,'AUS');own=observe(snapshots=raw)
                for collection in ('native_army_plan_management','native_army_plan_management_targets'):
                    self.assertGreater(frozen_query(own,{k:own[k]for k in IDENTITY},dict(collection=collection,limit=50))['total'],0)
                target=dict(group_handle='0x100000035',root_order_id=3)
                target.update(dict(unit_handles=['0x700000033'],assigned=desired)if kind==a.ASSIGN else dict(enabled=desired))
                proposals=[dict(type=kind,args=target)];record=build_player_proposals(g,root,'AUS',proposals,own,request_prefix='manage.fake',audit_context=dict(base_observation=own,native_snapshot=raw))
                self.assertEqual(len(record['accepted_candidates']),1,record['results'])
                revised=merge_proposal_candidates(own,record);request={k:revised[k]for k in IDENTITY};request.update(actions=record['accepted_candidates'],reason='fixture');validate_request(request,revised)
                record.update(proposed_observation=revised,proposed_identity={k:revised[k]for k in IDENTITY},revision=dict(base_observation_id=own['observation_id'],proposed_observation_id=revised['observation_id'],added_candidate_ids=revised['proposal_revision']['added_candidate_ids']))
                for name,value in [('native_proposals/AUS.json',record),('native_proposals/base/AUS.json',own),('model_calls/native_request_AUS.json',dict(response=dict(proposals=proposals)))]:
                    p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(value),encoding='utf8')
                identity=dict(pid=g.pid,creation_time=g.creation_time);rid='manage.fake.p01.build';op,wire=ef.payload('AUS',kind,record['accepted_candidates'][0]['args'],build=True)
                build_journal={rid:dict(intent={**identity,'request_id':rid,'operation':op,'payload':wire},receipt=dict(ok=True,id=rid,thread_id=10,main_thread_id=10,result=record['results'][0]['build_receipt']))}
                audit=Audit(root);audit_proposal_revision(audit,root,revised,raw,build_journal,identity,'manage');self.assertTrue(all(c['status']=='passed'for c in audit.checks),audit.checks)
                bad=copy.deepcopy(build_journal);bad[rid]['intent']['payload']+=' 0';audit=Audit(root);audit_proposal_revision(audit,root,revised,raw,bad,identity,'manage');self.assertTrue(any(c['status']=='failed'for c in audit.checks))
                other=observe('ITA',snapshots=snapshot(g,'ITA'));empty={k:other[k]for k in IDENTITY};empty.update(actions=[],reason='none')
                plan=to_native_plan(dict(AUS=request,ITA=empty),dict(AUS=revised,ITA=other),step_hours=1);self.assertTrue(plan['native_army_plan_management']);closed=copy.deepcopy(plan);closed.pop('native_army_plan_management')
                with self.assertRaises(ValueError):validate_plan(closed)
                result=NativeTurn(g,plan,root/'turn',poll_interval=0).run();self.assertEqual(result['status'],'completed');effect=result['effects'][0];self.assertTrue(effect['effect_observed_after_clock'])
                facts=[json.loads(line)for line in(root/'turn/audience_facts.jsonl').read_text(encoding='utf8').splitlines()];immediate=next(r for r in facts if r['event']=='action_effect');self.assertTrue(immediate['effect_verified'])
                expected=a.retention_target(kind,plan['countries'][0]['actions'][0]);self.assertEqual(effect['verified_plan_management_target'],expected);self.assertEqual(immediate['verified_plan_management_target'],expected)
                if kind==a.EXECUTE:self.assertEqual({n['execution_activation_date_raw']for n in expected['orders']if not n['is_auxiliary']},{100 if desired else 90})
                intents=[r for r in facts if r['event']=='intent'];receipts={r['request_id']:r for r in facts if r['event']=='receipt'}
                journals={r['request_id']:dict(intent={**identity,'operation':r['operation'],'payload':r['payload'],'request_id':r['request_id']},receipt=dict(ok=True,id=r['request_id'],thread_id=10,main_thread_id=10,result=receipts[r['request_id']]['result']))for r in intents}
                audited=copy.deepcopy(result);audited['save'].update(file_verified=True,path='synthetic.hoi4',sha256='synthetic');compat=dict(actions=[dict(country='AUS',action=record['accepted_candidates'][0],status='applied',effect_status='full',verification=dict(observations=immediate['observed']))],final_save=dict(sha256='synthetic'))
                audit=Audit(root);audit_native_execution(audit,root,root/'turn',plan,audited,compat,journals,identity,'manage',skip_save_bytes=True);self.assertTrue(all(c['status']=='passed'for c in audit.checks),audit.checks)
                tampered=copy.deepcopy(audited);tampered['effects'][0]['verified_plan_management_target']['orders'][0]['execution_activation_date_raw']=999
                audit=Audit(root);audit_native_execution(audit,root,root/'turn',plan,tampered,compat,journals,identity,'manage',skip_save_bytes=True);self.assertTrue(any(c['status']=='failed'for c in audit.checks))
                post=next(r for r in intents if r['payload'].startswith('post_manage'));bad=copy.deepcopy(journals);bad[post['request_id']]['receipt']['result']['normal_gui_selection_verified']=False
                audit=Audit(root);audit_native_execution(audit,root,root/'turn',plan,audited,compat,bad,identity,'manage',skip_save_bytes=True);self.assertTrue(any(c['status']=='failed'for c in audit.checks))
    def test_optin_capture_needs_only40_7_8_and_base_not_old_flags(self):
        from native_capture import capture
        from test_native_capture import NativeCaptureTests
        base=NativeCaptureTests();base.setUp()
        try:
            g=ManagementGame(a.EXECUTE,True);g.date=60762795;g.members=[];g.refresh();base.game.call=g.call;base.game.units=lambda tag,**kw:dict(ok=True,country=tag,units=[])
            with tempfile.TemporaryDirectory()as f,patch('native_capture.read_world',return_value=base.world()):value=capture(base.game,['AUS','ITA'],f,'manage',1,map_context={},native_army_plan_management=True)
            self.assertIn('army_plan_management_native',value['snapshots']['AUS']);self.assertNotIn('management_native',value['snapshots']['AUS']);self.assertNotIn('organization_native',value['snapshots']['AUS']);self.assertNotIn('army_offensive_native',value['snapshots']['AUS'])
            self.assertFalse(any(op in ('native_management_v1','native_army_organization_exp_v1')for op,_,_ in g.calls))
        finally:base.doCleanups()
if __name__=='__main__':unittest.main()
