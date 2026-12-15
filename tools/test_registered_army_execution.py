"""Registered membership actions retain source identity and whole inventories."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import native_army_actions as org
import native_army_organization as wire
from native_turn import NativeTurn,validate_plan
from native_proposals import build_player_proposals
from native_information import information_brief
from test_organization_execution import OrganizationGame
from test_native_turn import plan
from test_native_proposals import proposal_snapshot
from test_native_observation import observe

class RegisteredGame(OrganizationGame):
    def __init__(self, no_effect=False):
        super().__init__();self.no_effect=no_effect
        self.members[0]['army_handle']=self.members[1]['army_handle']='0x100000035'
        self.members.append(dict(self.members[0],unit_id=9,unit_handle='0x900000033',army_handle='0x200000035'))
        self.refresh()
    def refresh(self):
        self.groups=[]
        for handle in sorted({u['army_handle'] for u in self.members if u['army_handle'] is not None}):
            members=[u['unit_handle'] for u in self.members if u['army_handle']==handle]
            self.groups.append({'army_handle':handle,'theatre_handle':'0x100000043','member_count':len(members),'member_handles':members})
    def hierarchy(self,tag='AUS'):
        return {'ok':True,'kind':'own_registered_army_hierarchy','country':tag,'date_raw':self.date,'paused':True,
            'complete_for_country_registered_groups':True,'unit_count':len(self.members),
            'theatres':[{'theatre_handle':'0x100000043','registered_group_handles':[g['army_handle'] for g in self.groups]}],
            'groups':[{k:copy.deepcopy(v) for k,v in dict(g,kind='army',parent_army_group_handle=None,child_handles=[]).items() if k!='member_count'} for g in self.groups]}
    def block(self,tag='AUS'):
        return {'enabled':dict.fromkeys(org.FLAGS,True),'capabilities':{op:self.call(op,'status',request_id='fixture') for op in (wire.OPERATION_V7,wire.HIERARCHY_OPERATION,wire.LIFECYCLE_OPERATION)},
            'state':{'membership':self.raw(tag),'hierarchy':self.hierarchy(tag)}}
    def call(self,op,payload='',*,request_id):
        if op not in (wire.OPERATION_V7,wire.HIERARCHY_OPERATION,wire.LIFECYCLE_OPERATION):return super().call(op,payload,request_id=request_id)
        self.calls.append((op,payload,request_id));w=payload.split()
        if w[0]=='status':
            if op==wire.OPERATION_V7:return dict(operation=op,ready=True,abi_ready=True,live_validated=True,normal_command_queue=True,reassign_existing_army_members=True)
            if op==wire.HIERARCHY_OPERATION:return dict(operation=op,read_only=True,registered_theatres_and_groups=True)
            return dict(operation=op,experimental=False,ready=True,abi_ready=True,live_validated=True,normal_command_queue=True,registered_inventory_guards=True,detach_members=True,delete_normal_top_level_army=True)
        if w[0]=='list':return self.raw(w[1]) if op==wire.OPERATION_V7 else self.hierarchy(w[1])
        build=w[0].startswith('build_')
        if not build and not self.no_effect:
            cursor=7+int(w[6]);source=w[5]
            if w[0].endswith('reassign_members'):
                selected={int(w[i]) for i in range(cursor+1,len(w),3)};target=source
            elif w[0].endswith('detach_members'):
                selected={int(h,16)>>32 for h in w[cursor+1:]};target=None
            else:
                selected={u['unit_id'] for u in self.members if u['army_handle']==source};target=None
            for u in self.members:
                if u['unit_id'] in selected:u['army_handle']=target
            self.refresh()
        return dict(constructed_verified=True,can_execute=True,posted=not build,queue_accepted=not build)

class RegisteredArmyTests(unittest.TestCase):
    def test_reassign_full_turn_and_post_clock_identity(self):
        game=RegisteredGame();args=org.bind(org.REASSIGN,{'target_army_handle':'0x200000035','unit_ids':[7]},game.block(),'AUS',game.date)
        p=plan();p['countries'][0]['actions']=[dict(id='assign',kind=org.REASSIGN,**args)]
        with tempfile.TemporaryDirectory() as f:
            result=NativeTurn(game,p,Path(f)/"turn",poll_interval=0).run()
            facts=[json.loads(x) for x in (Path(f)/'turn'/'audience_facts.jsonl').read_text().splitlines()]
        self.assertEqual(result['status'],'completed');self.assertTrue(result['effects'][0]['effect_observed_after_clock'])
        self.assertTrue(next(x for x in facts if x['event']=='action_effect')['effect_verified'])
    def test_frozen_queries_proposal_and_conflict(self):
        game=RegisteredGame();game.date=100;raw=proposal_snapshot();raw.pop('management_native')
        # Match native membership to the existing two-division base fixture.
        game.members.pop();game.members[1]['army_handle']='0x200000035';game.refresh()
        for row,u in zip(raw['divisions']['units'],game.members):row['handle']=u['unit_handle']
        raw['registered_army_native']=game.block();own=observe(snapshots=raw)
        self.assertEqual(information_brief(own)['query_index']['native_registered_army_groups']['total'],2)
        # Source must retain a member; no build is issued for a refused target.
        with tempfile.TemporaryDirectory() as f:
            game.journal=Path(f)/'journal'
            result=build_player_proposals(game,f,'AUS',[{'type':org.REASSIGN,'args':{'target_army_handle':'0x200000035','unit_ids':[7]}}],own,request_prefix='reg.test',audit_context={'base_observation':own,'native_snapshot':raw})
        self.assertEqual(result['accepted_candidates'],[])
        self.assertFalse(any(q.startswith('post_') for _,q,_ in game.calls))
    def test_accepted_reassign_reconstructs_and_seals_from_frozen_target(self):
        from native_observation import merge_proposal_candidates,validate_request,IDENTITY
        game=RegisteredGame();game.date=100;raw=proposal_snapshot();raw.pop('management_native')
        raw['divisions']['units'].append(dict(raw['divisions']['units'][0],unit_id=9))
        for row,u in zip(raw['divisions']['units'],game.members):row['handle']=u['unit_handle']
        raw['registered_army_native']=game.block();own=observe(snapshots=raw)
        with tempfile.TemporaryDirectory() as f:
            game.journal=Path(f)/'journal'
            result=build_player_proposals(game,f,'AUS',[{'type':org.REASSIGN,'args':{'target_army_handle':'0x200000035','unit_ids':[7]}}],own,request_prefix='reg.accept',audit_context={'base_observation':own,'native_snapshot':raw})
        self.assertEqual(len(result['accepted_candidates']),1)
        revised=merge_proposal_candidates(own,result)
        request={k:revised[k] for k in IDENTITY};request.update(actions=result['accepted_candidates'],reason='membership')
        self.assertEqual(validate_request(request,revised),result['accepted_candidates'])
        altered=copy.deepcopy(result);altered['accepted_candidates'][0]['args']['unit_ids']=[8]
        with self.assertRaises(ValueError):merge_proposal_candidates(own,altered)

    def test_lifecycle_requires_new_formal_capability_not_withdrawn_v9(self):
        game=RegisteredGame();block=game.block()
        self.assertTrue(org.enabled(block,org.DETACH))
        block['capabilities'][wire.LIFECYCLE_OPERATION]['operation']='native_army_lifecycle_exp_v9'
        self.assertFalse(org.enabled(block,org.DETACH))
        with self.assertRaises(ValueError):org.bind(org.DETACH,{'source_army_handle':'0x100000035','unit_ids':[7]},block,'AUS',game.date)

    def test_effect_rejects_unrelated_change_and_checks_delete(self):
        game=RegisteredGame();before=org.state(game.block()['state'],'AUS')
        args={'expected_date':game.date,**copy.deepcopy(before),'source_army_handle':'0x100000035','unit_ids':[7]}
        op,text=org.payload('AUS',org.DETACH,args);game.call(op,text,request_id='fake')
        after=org.state(game.block()['state'],'AUS');self.assertTrue(org.effect(org.DETACH,args,after,before=before))
        unrelated=game.members.pop(2);game.refresh()
        clocked=org.state(game.block()['state'],'AUS')
        self.assertFalse(org.effect(org.DETACH,args,clocked,before=before))
        self.assertTrue(org.effect(org.DETACH,args,clocked,before=before,after_clock=True))
        next(unit for unit in clocked['membership']['units'] if unit['unit_id']==7)['army_handle']='0x100000035'
        self.assertFalse(org.effect(org.DETACH,args,clocked,before=before,after_clock=True))
        game.members.append(unrelated);game.refresh()
        after['membership']['units'][2]['army_handle']=None;self.assertFalse(org.effect(org.DETACH,args,after,before=before))
        args={'expected_date':game.date,**copy.deepcopy(after),'source_army_handle':'0x100000035'}
        # Use a valid fresh source for whole-group delete.
        args.update(copy.deepcopy(org.state(game.block()['state'],'AUS')))
        op,text=org.payload('AUS',org.DELETE,args);game.call(op,text,request_id='fake.delete')
        self.assertTrue(org.effect(org.DELETE,args,org.state(game.block()['state'],'AUS')))
    def test_lifecycle_full_player_binding_seal_execution_and_after_clock(self):
        from native_observation import merge_proposal_candidates,validate_request,IDENTITY
        for kind,last in ((org.DETACH,False),(org.DETACH,True),(org.DELETE,False)):
            game=RegisteredGame();game.date=100
            if last:game.members[1]['army_handle']=None;game.refresh()
            raw=proposal_snapshot();raw.pop('management_native')
            raw['divisions']['units'].append(dict(raw['divisions']['units'][0],unit_id=9))
            for row,u in zip(raw['divisions']['units'],game.members):row['handle']=u['unit_handle']
            raw['registered_army_native']=game.block();own=observe(snapshots=raw)
            target={'source_army_handle':'0x100000035'}
            if kind==org.DETACH:target['unit_ids']=[7]
            with tempfile.TemporaryDirectory() as f:
                game.journal=Path(f)/'journal'
                result=build_player_proposals(game,f,'AUS',[{'type':kind,'args':target}],own,request_prefix='life.fake',audit_context={'base_observation':own,'native_snapshot':raw})
                self.assertEqual(len(result['accepted_candidates']),1)
                self.assertFalse(any(q.startswith('post_') for _,q,_ in game.calls))
                revised=merge_proposal_candidates(own,result)
                request={k:revised[k] for k in IDENTITY};request.update(actions=result['accepted_candidates'],reason='lifecycle')
                selected=validate_request(request,revised)[0]
                p=plan();p['countries'][0]['actions']=[dict(id='lifecycle',kind=kind,**selected['args'])]
                outcome=NativeTurn(game,p,Path(f)/'turn',poll_interval=0).run()
                facts=[json.loads(x) for x in (Path(f)/'turn'/'audience_facts.jsonl').read_text().splitlines()]
            self.assertTrue(outcome['effects'][0]['effect_observed_after_clock'])
            self.assertTrue(next(x for x in facts if x['event']=='action_effect')['effect_verified'])
            self.assertEqual('0x100000035' in {g['army_handle'] for g in game.groups},kind==org.DETACH and not last)
    def test_queue_accepted_without_membership_effect_stops_before_clock(self):
        game=RegisteredGame(no_effect=True)
        args=org.bind(org.DETACH,{'source_army_handle':'0x100000035','unit_ids':[7]},game.block(),'AUS',game.date)
        p=plan();p['countries'][0]['actions']=[dict(id='noeffect',kind=org.DETACH,**args)]
        with tempfile.TemporaryDirectory() as f:
            with patch('native_turn.time.monotonic',side_effect=range(1000)):
                with self.assertRaises(RuntimeError):NativeTurn(game,p,Path(f)/'turn',poll_interval=0).run()
        self.assertFalse(any(q.startswith('step ') for _,q,_ in game.calls))

    def test_stale_baseline_and_shared_movement_conflict(self):
        game=RegisteredGame();args=org.bind(org.REASSIGN,{'target_army_handle':'0x200000035','unit_ids':[7]},game.block(),'AUS',game.date)
        p=plan();p['countries'][0]['actions']=[dict(id='assign',kind=org.REASSIGN,**args),dict(id='move',kind='division.move',unit_id=7,source=10,target=11)]
        with self.assertRaises(ValueError):validate_plan(p)
        state=org.state(game.block()['state'],'AUS');state['membership']['date_raw']+=1
        with self.assertRaises(ValueError):org.baseline(org.REASSIGN,args,state)

class RegisteredCaptureTests(unittest.TestCase):
    def setUp(self):
        from test_native_capture import NativeCaptureTests
        NativeCaptureTests.setUp(self)
    def test_new_flags_capture_complete_native_block_without_create4(self):
        from native_capture import capture
        from test_native_capture import NativeCaptureTests
        fixture=RegisteredGame();fixture.date=60762795;fixture.members=[];fixture.refresh()
        self.game.call=fixture.call
        self.game.registered_army_state=lambda tag,**kw:fixture.block(tag)['state']
        with tempfile.TemporaryDirectory() as f,patch('native_capture.read_world',return_value=NativeCaptureTests.world(self)):
            result=capture(self.game,['AUS','ITA'],f,'match',1,map_context={},native_army_reassignment=True,native_army_hierarchy=True,native_army_lifecycle=True)
        for raw in result['snapshots'].values():
            self.assertNotIn('organization_native',raw)
            self.assertIn('registered_army_native',raw)
        self.assertEqual(self.game.current,'AUS')
    def test_old_create_flag_never_requires_new_modules(self):
        from native_capture import capture
        from test_native_capture import NativeCaptureTests
        import native_organization_actions as create
        fixture=RegisteredGame();fixture.date=60762795;fixture.members=[];fixture.refresh()
        self.game.organization_status=lambda **kw:dict(operation=create.OPERATION,ready=True,abi_ready=True,live_validated=True,normal_command_queue=True,create_army_from_unassigned_divisions=True)
        self.game.organization_state=lambda tag,**kw:fixture.raw(tag)
        self.game.registered_army_state=lambda *a,**kw:(_ for _ in ()).throw(AssertionError('new modules must not be called'))
        with tempfile.TemporaryDirectory() as f,patch('native_capture.read_world',return_value=NativeCaptureTests.world(self)):
            result=capture(self.game,['AUS','ITA'],f,'match',1,map_context={},native_army_organization=True)
        self.assertIn('organization_native',result['snapshots']['AUS'])
        self.assertNotIn('registered_army_native',result['snapshots']['AUS'])

if __name__=='__main__':unittest.main()
