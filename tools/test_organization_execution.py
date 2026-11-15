"""Army organization is independently bound, sealed and verified as membership."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

import native_organization_actions as org
from native_turn import NativeTurn,validate_plan
from native_proposals import build_player_proposals
from native_information import information_brief
from native_rpc import NativeRpcError
from test_native_turn import FakeGame,plan
from test_native_proposals import proposal_snapshot
from test_native_observation import observe


class OrganizationGame(FakeGame):
    def __init__(self,*,unknown=False,change_after_clock=False):
        super().__init__();self.org_unknown=unknown;self.change_after_clock=change_after_clock
        self.members=[{'unit_id':7,'unit_handle':'0x700000033','army_handle':None,'theatre_handle':'0x100000043'},
                      {'unit_id':8,'unit_handle':'0x800001269','army_handle':None,'theatre_handle':'0x100000043'}]
        self.groups=[]
    def country_status(self,tag,*,request_id):
        return {'state':{'tag':tag,'country_index':self.index[tag],'played_index':self.index[self.played],'paused':True,'date_raw':self.date}}
    def raw(self,tag='AUS'):
        return {'operation':'native_army_organization_snapshot','ok':True,'snapshot':{'country':tag,'played':True,'paused':True,'date_raw':self.date,
            'units':copy.deepcopy(self.members),'armies':copy.deepcopy(self.groups),'theatres':[{'theatre_handle':'0x100000043'}]}}
    def call(self,op,payload='',*,request_id):
        if op==org.OPERATION:
            self.calls.append((op,payload,request_id));w=payload.split()
            if w[0]=='status':return {'operation':op,**{k:True for k in ('ready','abi_ready','live_validated','normal_command_queue','create_army_from_unassigned_divisions')}}
            if w[0]=='list':return self.raw(w[1])
            assert int(w[1])==self.date and w[2]==self.played and len(self.groups)==int(w[5])
            build=w[0].startswith('build_')
            if not build:
                if self.org_unknown:raise NativeRpcError('unknown',request_id=request_id,outcome='unknown')
                handle='0x2a00000035';ids={int(w[i]) for i in range(7,len(w),2)}
                for unit in self.members:
                    if unit['unit_id'] in ids:unit['army_handle']=handle
                self.groups.append({'army_handle':handle,'theatre_handle':w[3],'member_count':len(ids),
                                    'member_handles':[x['unit_handle'] for x in self.members if x['unit_id'] in ids]})
            return {'constructed_verified':True,'can_execute':True,'posted':not build,'queue_accepted':not build}
        result=super().call(op,payload,request_id=request_id)
        if self.change_after_clock and op=='native_clock_v1' and payload.startswith('step '):
            for unit in self.members:unit['army_handle']='0x2b00000035'
            self.groups[0]['army_handle']='0x2b00000035'
        return result


def creation_plan(game):
    p=plan();args=org.bind(game.raw(),'AUS',game.date,[7,8]);p['countries'][0]['actions']=[{'id':'new-army','kind':org.KIND,**args}];return p


class OrganizationExecutionTests(unittest.TestCase):
    def test_mixed_native_handles_create_and_track_the_created_instance(self):
        for changed in (False,True):
            game=OrganizationGame(change_after_clock=changed)
            with tempfile.TemporaryDirectory() as folder:
                output=Path(folder)/'turn';r=NativeTurn(game,creation_plan(game),output,poll_interval=0).run()
                facts=[json.loads(x) for x in (output/'audience_facts.jsonl').read_text().splitlines()]
            self.assertEqual(r['status'],'completed');e=next(x for x in facts if x['event']=='action_effect')
            self.assertTrue(e['effect_verified']);self.assertEqual(e['created_army_handle'],'0x2a00000035')
            self.assertEqual(r['effects'][0]['effect_observed_after_clock'],not changed)
    def test_unknown_post_and_stale_members_stop_without_clock_or_resend(self):
        for unknown in (False,True):
            game=OrganizationGame(unknown=unknown);p=creation_plan(game)
            if not unknown:game.members[0]['army_handle']='0x100000035'
            with tempfile.TemporaryDirectory() as folder:
                with self.assertRaises((NativeRpcError,RuntimeError)):NativeTurn(game,p,Path(folder)/'turn').run()
            self.assertFalse(any(q.startswith('step ') for _,q,_ in game.calls))
        p=creation_plan(OrganizationGame());p['countries'][0]['actions'].append({'id':'move','kind':'division.move','unit_id':7,'source':10,'target':11})
        with self.assertRaises(ValueError):validate_plan(p)
    def test_frozen_proposal_and_queries_use_matching_native_inventory(self):
        game=OrganizationGame();game.date=100;raw=proposal_snapshot();raw.pop('management_native')
        for row,member in zip(raw['divisions']['units'],game.members):row['handle']=member['unit_handle']
        raw['organization_native']={'capabilities':game.call(org.OPERATION,'status',request_id='fixture'),'state':game.raw()}
        own=observe(snapshots=raw)
        self.assertEqual(information_brief(own)['query_index']['native_organization_units']['total'],2)
        with tempfile.TemporaryDirectory() as folder:
            game.journal=Path(folder)/'journal'
            r=build_player_proposals(game,folder,'AUS',[{'type':org.KIND,'args':{'unit_ids':[7,8]}}],own,request_prefix='org.test',audit_context={'base_observation':own,'native_snapshot':raw})
        self.assertEqual(r['accepted_candidates'][0]['args']['units'][1]['unit_handle'],'0x800001269')
        self.assertFalse(any(q.startswith('post_') for _,q,_ in game.calls))
    def test_unrelated_membership_change_cannot_be_counted_as_a_clean_creation(self):
        game=OrganizationGame();args=org.bind(game.raw(),'AUS',game.date,[7,8]);before=game.raw()['snapshot']
        after=copy.deepcopy(before);after['units'][0]['army_handle']=after['units'][1]['army_handle']='0x2a00000035'
        after['armies']=[{'army_handle':'0x2a00000035','theatre_handle':'0x100000043','member_count':2,'member_handles':[x['unit_handle'] for x in after['units']]}]
        self.assertTrue(org.effect(args,after,before=before))
        after['units'][0]['unit_handle']='0x99900000033'
        self.assertFalse(org.effect(args,after,before=before))


if __name__=='__main__':unittest.main()
