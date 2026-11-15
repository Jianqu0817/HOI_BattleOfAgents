import copy,json,tempfile,unittest
from pathlib import Path
import native_army_ef_actions as ef
import native_commander_actions as commander
import native_army_tree_extension_actions as ext
import native_plan_actions as plans
from test_army_tree_execution import TreeGame,raw_for
from test_native_commander_actions import fixture as commander_fixture
from test_native_army_tree_extension_actions import capabilities as tree_caps
from test_native_observation import observe
from native_proposals import build_player_proposals
from native_observation import merge_proposal_candidates,validate_request,IDENTITY,to_native_plan
from native_turn import NativeTurn,validate_plan

class EFGame(TreeGame):
    def __init__(self,kind):
        super().__init__('army_group.create');self.kind=kind;self.assigned=None;self.active=False
        if kind in ext.FIELDS:
            self.tree_parents={'0x300000035':['0x100000035']};self.parents={'0x100000035':'0x300000035'}
            if kind==ext.REPARENT:self.tree_parents['0x400000035']=['0x200000035'];self.parents['0x200000035']='0x400000035'
    def caps(self):
        if self.kind in ext.FIELDS:return tree_caps()
        if self.kind==commander.KIND:return commander_fixture()['capabilities']
        return dict(operation=plans.OPERATION,experimental=False,**dict.fromkeys(('ready','abi_ready','live_validated','normal_command_queue','set_all_leaf_plan_execution','requires_unparented_ordinary_army'),True))
    def domain_raw(self,tag):
        if self.kind in ext.FIELDS:return self.hierarchy(tag)
        if self.kind==commander.KIND:
            r=commander_fixture()['state'];r.update(country=tag,date_raw=self.date)
            r['groups']=[dict(army_handle=g['army_handle'],leader_handle=self.assigned if g['army_handle']=='0x100000035'else None)for g in self.hierarchy(tag)['groups']]
            r['leaders'][0]['assignment_cost_raw']=0;r['leaders'][0]['assigned_group_handle']='0x100000035'if self.assigned else None
            return r
        return dict(ok=True,operation=plans.OPERATION,country=tag,date_raw=self.date,paused=True,groups=[dict(army_handle=g['army_handle'],root_ids_98=[1]if i==0 else[],root_ids_b0=[],root_ids_c8=[],orders=[dict(order_id=1,executing=self.active,child_order_ids=[],secondary_child_order_ids=[])]if i==0 else[])for i,g in enumerate(self.hierarchy(tag)['groups'])])
    def movement(self,tag):
        r=raw_for(self,tag)['divisions'];r['ok']=True;return r
    def call(self,op,payload='',*,request_id):
        if op=='native_move'and payload.startswith('units '):return self.movement(payload.split()[1])
        if op!=ef.domain(self.kind)['operation']:return super().call(op,payload,request_id=request_id)
        self.calls.append((op,payload,request_id));w=payload.split()
        if w[0]=='status':return self.caps()
        if w[0]=='list':return self.domain_raw(w[1])
        if w[0].startswith('post_'):
            if self.kind==commander.KIND:self.assigned=None if w[5]=='0x0'else w[5]
            elif self.kind==plans.KIND:self.active=w[-1]=='1'
            elif self.kind==ext.DELETE:
                for h in self.tree_parents.pop(w[5]):self.parents.pop(h)
            else:
                child='0x100000035';old=self.parents[child];self.tree_parents[old].remove(child)
                if not self.tree_parents[old]:self.tree_parents.pop(old)
                self.tree_parents[w[5]].append(child);self.parents[child]=w[5]
        return dict(constructed_verified=True,normal_constructor_verified=True,can_execute=True,posted=w[0].startswith('post_'),queue_accepted=w[0].startswith('post_'))
    def ef_block(self,tag):
        d=ef.domain(self.kind);b=dict(capabilities=self.caps(),state=self.domain_raw(tag))
        if self.kind in ext.FIELDS:b['state']={'membership':self.raw(tag),'hierarchy':b['state']}
        else:
            b['army_state']={'membership':self.raw(tag),'hierarchy':self.hierarchy(tag)}
            if self.kind==plans.KIND:b['units']=self.movement(tag)
        return b

def snapshot(game,tag):
    r=raw_for(game,tag);r.pop('army_tree_native');r[ef.domain(game.kind)['block']]=game.ef_block(tag);return r
class ArmyEFTests(unittest.TestCase):
    def test_each_domain_full_proposal_seal_turn_clock_and_exact_effect(self):
        targets={commander.KIND:dict(group_handle='0x100000035',leader_handle='0x100001269'),ext.DELETE:dict(group_handle='0x300000035'),ext.REPARENT:dict(target_group_handle='0x400000035',army_handles=['0x100000035']),plans.KIND:dict(group_handle='0x100000035',enabled=True)}
        cases=[(k,t,False)for k,t in targets.items()]+[(commander.KIND,dict(group_handle='0x100000035',leader_handle=None),True),(plans.KIND,dict(group_handle='0x100000035',enabled=False),True)]
        for kind,target,reverse in cases:
            with self.subTest(kind=kind,reverse=reverse),tempfile.TemporaryDirectory()as f:
                game=EFGame(kind)
                if reverse and kind==commander.KIND:game.assigned='0x100001269'
                if reverse and kind==plans.KIND:game.active=True
                raw=snapshot(game,'AUS');own=observe(snapshots=raw);game.journal=Path(f)/'journal'
                from native_information import frozen_query
                from native_capabilities import capability_report
                self.assertIn('runtime_army_'+next(name for name,d in ef.DOMAINS.items()if kind in d['module'].FIELDS),capability_report(own))
                for collection,rows in ef.collections(ef.domain(kind),raw[ef.domain(kind)['block']],'AUS',100).items():
                    query={'collection':collection,'offset':0,'limit':50};answer=frozen_query(own,{k:own[k]for k in IDENTITY},query)
                    self.assertEqual(answer['total'],len(rows))
                record=build_player_proposals(game,f,'AUS',[{'type':kind,'args':target}],own,request_prefix='ef.fake',audit_context={'base_observation':own,'native_snapshot':raw})
                self.assertEqual(len(record['accepted_candidates']),1,record['results']);revised=merge_proposal_candidates(own,record)
                request={k:revised[k]for k in IDENTITY};request.update(actions=record['accepted_candidates'],reason='fixture');validate_request(request,revised)
                other=observe('ITA',snapshots=snapshot(game,'ITA'));empty={k:other[k]for k in IDENTITY};empty.update(actions=[],reason='none')
                plan=to_native_plan({'AUS':request,'ITA':empty},{'AUS':revised,'ITA':other},step_hours=1)
                self.assertTrue(plan[ef.domain(kind)['flag']])
                closed=copy.deepcopy(plan);closed.pop(ef.domain(kind)['flag'])
                with self.assertRaises(ValueError):validate_plan(closed)
                result=NativeTurn(game,plan,Path(f)/'turn',poll_interval=0).run()
                self.assertEqual(result['status'],'completed');self.assertTrue(result['effects'][0]['effect_observed_after_clock'])
                facts=[json.loads(line)for line in(Path(f)/'turn/audience_facts.jsonl').read_text().splitlines()]
                self.assertTrue(next(x for x in facts if x['event']=='action_effect')['effect_verified'])

class ArmyEFCaptureTests(unittest.TestCase):
    def test_each_flag_captures_only_its_domain_without_old_org_flags(self):
        from native_capture import capture
        from test_native_capture import NativeCaptureTests
        from unittest.mock import patch
        for kind in (commander.KIND,ext.DELETE,plans.KIND):
            base=NativeCaptureTests();base.setUp()
            try:
                fixture=EFGame(kind);fixture.date=60762795;fixture.members=[];fixture.refresh();fixture.tree_parents={};fixture.parents={}
                base.game.call=fixture.call
                base.game.units=lambda tag,**kw:dict(ok=True,country=tag,units=[])
                d=ef.domain(kind)
                with tempfile.TemporaryDirectory()as f,patch('native_capture.read_world',return_value=base.world()):
                    captured=capture(base.game,['AUS','ITA'],f,'ef',1,map_context={},**{d['flag']:True})
                self.assertIn(d['block'],captured['snapshots']['AUS']);self.assertNotIn('registered_army_native',captured['snapshots']['AUS']);self.assertNotIn('organization_native',captured['snapshots']['AUS'])
                self.assertEqual(set(ef.BLOCKS)&set(captured['snapshots']['AUS']),{d['block']})
            finally:base.doCleanups()

class ArmyEFAuditTests(unittest.TestCase):
    def test_each_domain_reconstructs_original_journal_and_rejects_tampering(self):
        targets={commander.KIND:dict(group_handle='0x100000035',leader_handle='0x100001269'),ext.DELETE:dict(group_handle='0x300000035'),ext.REPARENT:dict(target_group_handle='0x400000035',army_handles=['0x100000035']),plans.KIND:dict(group_handle='0x100000035',enabled=True)}
        for kind,target in targets.items():self.replay(kind,target)
    def replay(self,kind,target):
        from native_proposal_audit import audit_proposal_revision
        from verify_campaign import Audit
        game=EFGame(kind);raw=snapshot(game,'AUS');own=observe(snapshots=raw)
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

if __name__=='__main__':unittest.main()
