"""ArmyGroup formal14 player pipeline with independent stateful native stand-in."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
import native_army_tree_actions as tree
from native_turn import NativeTurn
from native_proposals import build_player_proposals
from native_observation import merge_proposal_candidates,validate_request,IDENTITY,to_native_plan
from native_information import information_brief
from test_registered_army_execution import RegisteredGame
from test_native_army_tree_actions import status
from test_native_proposals import proposal_snapshot
from test_native_observation import observe

class TreeGame(RegisteredGame):
    def __init__(self,kind):
        super().__init__();self.index['ITA']=3;self.ai['ITA']=False;self.date=100;self.tree_parents={};self.parents={}
        if kind!=tree.CREATE:self.tree_parents={'0x300000035':['0x100000035']};self.parents={'0x100000035':'0x300000035'}
    def hierarchy(self,tag='AUS'):
        h=super().hierarchy(tag)
        for g in h['groups']:g['parent_army_group_handle']=self.parents.get(g['army_handle'])
        for handle,children in self.tree_parents.items():h['groups'].append(dict(army_handle=handle,theatre_handle='0x100000043',kind='army_group',parent_army_group_handle=None,member_handles=[],child_handles=sorted(children,key=lambda h:int(h,16))))
        h['groups'].sort(key=lambda g:int(g['army_handle'],16));h['theatres'][0]['registered_group_handles']=[g['army_handle'] for g in h['groups']]
        return h
    def tree_block(self,tag='AUS'):
        return {'capabilities':status(),'state':{'membership':self.raw(tag),'hierarchy':self.hierarchy(tag)}}
    def call(self,op,payload='',*,request_id):
        if op!=tree.OPERATION:return super().call(op,payload,request_id=request_id)
        self.calls.append((op,payload,request_id));w=payload.split()
        if w[0]=='status':return status()
        if w[0].startswith('build_'):return dict(constructed_verified=True,can_execute=True,posted=False)
        if w[0]=='post_create_army_group':
            selected=[];cursor=7
            for i in range(int(w[6])):
                selected.append(w[cursor]);cursor+=2+int(w[cursor+1])
            self.tree_parents['0x300000035']=selected
            for h in selected:self.parents[h]='0x300000035'
        else:
            handle=w[5];cursor=7+int(w[6]);count=int(w[cursor]);cursor+=1
            for i in range(count):
                army=w[cursor];cursor+=3+int(w[cursor+2])
                if 'remove' in w[0]:self.tree_parents[handle].remove(army);self.parents.pop(army)
                else:self.tree_parents[handle].append(army);self.parents[army]=handle
            if not self.tree_parents[handle]:self.tree_parents.pop(handle)
        return dict(constructed_verified=True,can_execute=True,posted=True,queue_accepted=True)

def raw_for(game,tag):
    raw=proposal_snapshot(tag);raw.pop('management_native')
    raw['divisions']['units'].append(dict(raw['divisions']['units'][0],unit_id=9))
    for row,u in zip(raw['divisions']['units'],game.members):row['handle']=u['unit_handle']
    raw['army_tree_native']=game.tree_block(tag)
    return raw

class TreeExecutionTests(unittest.TestCase):
    def test_all_tree_player_targets_build_freeze_seal_run_and_persist(self):
        for kind in tree.FIELDS:
            game=TreeGame(kind);raw=raw_for(game,'AUS');own=observe(snapshots=raw)
            self.assertEqual(information_brief(own)['query_index']['native_registered_army_groups']['total'],len(raw['army_tree_native']['state']['hierarchy']['groups']))
            target={'army_handles':['0x100000035']}
            if kind==tree.ASSIGN:target={'target_group_handle':'0x300000035','army_handles':['0x200000035']}
            if kind==tree.REMOVE:target['target_group_handle']='0x300000035'
            with tempfile.TemporaryDirectory() as f:
                game.journal=Path(f)/'journal'
                record=build_player_proposals(game,f,'AUS',[{'type':kind,'args':target}],own,request_prefix='tree.fake',audit_context={'base_observation':own,'native_snapshot':raw})
                self.assertEqual(len(record['accepted_candidates']),1,(kind,record['results']))
                self.assertFalse(any(q.startswith('post_') for _,q,_ in game.calls))
                revised=merge_proposal_candidates(own,record)
                request={k:revised[k] for k in IDENTITY};request.update(actions=record['accepted_candidates'],reason='tree')
                validate_request(request,revised)
                other=observe('ITA',snapshots=raw_for(game,'ITA'))
                empty={k:other[k] for k in IDENTITY};empty.update(actions=[],reason='none')
                p=to_native_plan({'AUS':request,'ITA':empty},{'AUS':revised,'ITA':other},step_hours=1)
                self.assertTrue(p['native_army_tree'])
                result=NativeTurn(game,p,Path(f)/'turn',poll_interval=0).run()
                facts=[json.loads(x) for x in (Path(f)/'turn'/'audience_facts.jsonl').read_text().splitlines()]
            self.assertEqual(result['status'],'completed');self.assertTrue(result['effects'][0]['effect_observed_after_clock'])
            self.assertTrue(next(x for x in facts if x['event']=='action_effect')['effect_verified'])
    def test_tree_proposal_audit_replays_exact_native_journals(self):
        from native_proposal_audit import audit_proposal_revision
        from verify_campaign import Audit
        game=TreeGame(tree.CREATE);raw=raw_for(game,'AUS');own=observe(snapshots=raw)
        targets=[{'type':tree.CREATE,'args':{'army_handles':['0x100000035']}}]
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

    def test_capture_tree_only_does_not_enable_old_organization_flags(self):
        from native_capture import capture
        from test_native_capture import NativeCaptureTests
        from unittest.mock import patch
        base=NativeCaptureTests();base.setUp()
        try:
            fixture=TreeGame(tree.CREATE);fixture.date=60762795;fixture.members=[];fixture.refresh()
            base.game.call=fixture.call
            base.game.registered_army_state=lambda tag,**kw:fixture.tree_block(tag)['state']
            with tempfile.TemporaryDirectory() as f,patch('native_capture.read_world',return_value=base.world()):
                result=capture(base.game,['AUS','ITA'],f,'match',1,map_context={},native_army_tree=True)
            self.assertIn('army_tree_native',result['snapshots']['AUS']);self.assertNotIn('registered_army_native',result['snapshots']['AUS'])
        finally:base.doCleanups()
if __name__=='__main__':unittest.main()
