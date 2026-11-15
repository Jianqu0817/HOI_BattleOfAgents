"""Occupied-slot replacement uses an explicit backend, guards and native effects."""
import copy
from pathlib import Path
import tempfile
import unittest
from native_turn import NativeTurn, validate_plan
from native_game import management_payload
from native_rpc import NativeRpcError
from management_candidates import capture_management, native_query_collections
from native_proposals import build_player_proposals
from test_management_execution import ManagementGame
from test_native_turn import plan
from test_native_proposals import proposal_snapshot
from test_native_observation import observe


class ReplaceGame(ManagementGame):
    def __init__(self,unknown=False):
        super().__init__();self.old='old_technology';self.unknown=unknown
    def country_status(self,tag,*,request_id):
        return {'state':{'tag':tag,'country_index':self.index[tag],'played_index':self.index[self.played],
                         'date_raw':self.date,'paused':True}}
    def call(self,op,payload='',*,request_id):
        if op!='native_research_replace_v2':return super().call(op,payload,request_id=request_id)
        self.calls.append((op,payload,request_id));w=payload.split()
        if w[0]=='status':return {'operation':op,'ready':True,'abi_ready':True,'live_validated':True,'normal_command_queue':True,'research_replace':True}
        if w[0]=='inspect':return {'country':w[1],'date_raw':self.date,'paused':True,'slots':[{'slot_id':0,'technology':self.old}],'current_focus':'-'}
        assert int(w[1])==self.date and w[2]==self.played and w[4]==self.old
        build=w[0].startswith('build_')
        if not build:
            if self.unknown:raise NativeRpcError('unknown',request_id=request_id,outcome='unknown')
            self.old=w[5]
        return {'constructed_verified':True,'can_execute':True,'posted':not build,'queue_accepted':not build}


def replacement_plan():
    p=plan();p['enable_management_actions']=True;p['countries'][0]['actions']=[{'id':'replace','kind':'research.replace','slot_id':0,
        'expected_technology':'old_technology','technology':'new_technology','expected_date':60762746}];return p


class ResearchReplaceExecutionTests(unittest.TestCase):
    def test_normal_replacement_and_unknown_post_does_not_advance(self):
        g=ReplaceGame()
        with tempfile.TemporaryDirectory() as d:r=NativeTurn(g,replacement_plan(),Path(d)/'turn',poll_interval=0).run()
        self.assertEqual(r['status'],'completed');self.assertEqual(g.old,'new_technology')
        g=ReplaceGame(unknown=True)
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(NativeRpcError):NativeTurn(g,replacement_plan(),Path(d)/'turn').run()
        self.assertFalse(any(q.startswith('step ') for _,q,_ in g.calls))
    def test_exact_old_nonempty_and_cross_action_slot_conflicts(self):
        args=replacement_plan()['countries'][0]['actions'][0];args={k:v for k,v in args.items() if k not in ('id','kind')}
        for old in ('-','new_technology'):
            with self.assertRaises(ValueError):management_payload('AUS','research.replace',{**args,'expected_technology':old})
        p=replacement_plan();p['countries'][0]['actions'].append({**p['countries'][0]['actions'][0],'id':'other','kind':'research.select','expected_technology':'-'})
        with self.assertRaises(ValueError):validate_plan(p)
        p=replacement_plan();p['countries'][0]['actions'][0]['expected_technology']='stale'
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(RuntimeError,'baseline'):NativeTurn(ReplaceGame(),p,Path(d)/'turn').run()
    def test_capture_and_player_target_use_occupied_native_slot(self):
        g=ReplaceGame();g.date=100
        blocks=capture_management(lambda m,*a:getattr(g,m)(*a,request_id='fixture'),'AUS',100,[],1,extra_modules=('research_replace',))
        self.assertEqual(native_query_collections(blocks)['native_replace_research_slots'][0]['technology'],'old_technology')
        raw=proposal_snapshot();raw['management_native']['research_replace']=blocks['research_replace'];own=observe(snapshots=raw,enable_management_actions=True)
        with tempfile.TemporaryDirectory() as d:
            g.journal=Path(d)/'journal';r=build_player_proposals(g,d,'AUS',[{'type':'research.replace','args':{'slot_id':0,'technology':'new_technology'}}],own,request_prefix='replace.test',audit_context={'base_observation':own,'native_snapshot':raw})
        self.assertEqual(r['accepted_candidates'][0]['args']['expected_technology'],'old_technology')


if __name__=='__main__':unittest.main()
