"""State-building enqueue binds targets, including native same-line merges."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

from native_game import management_payload
from native_turn import NativeTurn, validate_plan
from native_rpc import NativeRpcError
from management_candidates import capture_management, native_query_collections
from native_proposals import build_player_proposals
from test_native_proposals import proposal_observation, ProposalGame, MAP
from native_observation import _digest
from test_management_execution import ManagementGame
from test_native_turn import plan


class EnqueueGame(ManagementGame):
    def __init__(self, *, merge=True, unknown=False):
        super().__init__(); self.merge=merge; self.unknown=unknown
        self.lines=[{'handle':'0x1230000003b','kind':'building_construction','priority':0,'amount_raw':2,
                     'reference':{'location_id':2,'building_type_id':20013,'slot_id':0,'location_kind':'state'}}] if merge else []

    def call(self, op, payload='', *, request_id):
        if op != 'native_construction_add_v5': return super().call(op,payload,request_id=request_id)
        self.calls.append((op,payload,request_id)); w=payload.split()
        if w[0]=='status': return {'operation':op,'ready':True,'abi_ready':True,'live_validated':True,
                                  'normal_command_queue':True,'construction_enqueue':True}
        if w[0]=='building_catalog': return {'buildings':[{'building_type_id':20013,'localized_name':'民用工厂','state_applicable':True}]}
        if w[0]=='line_targets': return {'targets_complete':True,'snapshot':{'country':w[1],'date_raw':self.date,'paused':True,'lines':copy.deepcopy(self.lines),'queue_count':len(self.lines)}}
        assert w[1]==self.played and int(w[2])==self.date
        assert int(w[3])==len(self.lines) and int(w[4])==sum(x['amount_raw'] for x in self.lines)
        build=w[0].endswith('_build')
        if not build:
            if self.unknown: raise NativeRpcError('unknown',request_id=request_id,outcome='unknown')
            if self.merge: self.lines[0]['amount_raw']+=1
            else: self.lines.append({'handle':'0x1230000003b','kind':'building_construction','priority':0,'amount_raw':1,
                'reference':{'location_id':2,'building_type_id':20013,'slot_id':0,'location_kind':'state'}})
        return {'constructed_verified':True,'can_execute':True,'posted':not build,'queue_accepted':not build}


def enqueue_plan(merge=True):
    p=plan();p['enable_management_actions']=True
    p['countries'][0]['actions']=[{'id':'enqueue','kind':'construction.enqueue_state','state_id':2,'building_type_id':20013,
        'amount':1,'expected_date':60762746,'expected_queue_count':int(merge),'expected_target_amount':2 if merge else 0}]
    return p


class EnqueueExecutionTests(unittest.TestCase):
    def test_new_and_merged_lines_are_verified_by_target_amount_not_count(self):
        for merge in (False,True):
            g=EnqueueGame(merge=merge)
            with tempfile.TemporaryDirectory() as td:
                out=Path(td)/'turn';r=NativeTurn(g,enqueue_plan(merge),out,poll_interval=0).run()
                facts=[json.loads(x) for x in (out/'audience_facts.jsonl').read_text().splitlines()]
            self.assertEqual(r['status'],'completed')
            self.assertTrue(next(x for x in facts if x['event']=='action_effect')['effect_verified'])
            self.assertFalse(next(x for x in facts if x['event']=='action_effect')['construction_completed'])
            self.assertEqual(g.lines[0]['amount_raw'],3 if merge else 1)

    def test_stale_merge_same_count_unknown_transport_and_multi_construction_stop(self):
        g=EnqueueGame();p=enqueue_plan();p['countries'][0]['actions'][0]['expected_target_amount']=1
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaisesRegex(RuntimeError,'baseline'):NativeTurn(g,p,Path(td)/'turn').run()
        self.assertFalse(any('_post ' in x[1] for x in g.calls))
        g=EnqueueGame(unknown=True)
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(NativeRpcError):NativeTurn(g,enqueue_plan(),Path(td)/'turn').run()
        self.assertFalse(any(x[1].startswith('step ') for x in g.calls))
        p=enqueue_plan();p['countries'][0]['actions']*=2
        with self.assertRaises(ValueError):validate_plan(p)
        a=enqueue_plan()['countries'][0]['actions'][0];a.pop('id');a.pop('kind');a['amount']=2
        with self.assertRaises(ValueError):management_payload('AUS','construction.enqueue_state',a)

    def test_opt_in_capture_catalog_and_v6_targets(self):
        g=EnqueueGame()
        blocks=capture_management(lambda m,*a:g.call(*a,request_id='offline'),'AUS',g.date,[],1,extra_modules=('construction_add',))
        self.assertEqual(native_query_collections(blocks)['native_building_types'][0]['id'],20013)
        own,raw=proposal_observation();raw['management_native']['construction_add']=blocks['construction_add']
        # Match the frozen test observation date rather than a live-game timestamp.
        raw['management_native']['construction_add']['state']['snapshot']['date_raw']=100
        own['management_native']=copy.deepcopy(raw['management_native'])
        own['observation_id']=_digest({k:v for k,v in own.items() if k!='observation_id'})
        with tempfile.TemporaryDirectory() as td:
            r=build_player_proposals(ProposalGame(Path(td)/'journal'),td,'AUS',[{'type':'construction.enqueue_state','args':{'state_id':2,'building_type_id':20013,'amount':1}}],own,request_prefix='enqueue.test',audit_context={'base_observation':own,'native_snapshot':raw})
        candidate=r['accepted_candidates'][0]
        self.assertEqual(candidate['args']['expected_target_amount'],2)
        self.assertEqual(candidate['args']['expected_queue_count'],1)


if __name__=='__main__':unittest.main()
