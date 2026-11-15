"""Capture/build sealing tests with offline native adapter and one parsed save."""
import copy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from management_candidates import capture_management, validate_proposals
from native_capture import capture
from native_game import MANAGEMENT_MODULES
from native_information import frozen_query, information_brief, IDENTITY
from native_observation import to_native_plan
from native_rpc import NativeRpcError
from test_native_capture import FakeGame
from test_native_observation import request


class CaptureGame(FakeGame):
    def __init__(self):
        super().__init__(); self.commands=[]; self.unknown=False
    def call(self, operation, payload='', *, request_id):
        self.commands.append((operation,payload))
        if payload == 'status':
            return {'operation':operation,'ready':True,'abi_ready':True,'live_validated':True,'normal_command_queue':True,
                    'research_select':True,'focus_select':True,'factories_delta':True,'queue_priority':True,'law_replace':True}
        w=payload.split()
        if w[0] in ('inspect','list'):
            self.assert_owned(w[1])
            state={'country':w[1],'date_raw':60762795,'paused':True,
                   'slots':[{'slot_id':2,'technology':'-'}], 'current_focus':'-',
                   'lines':[{'id':56,'handle':'0x100000038','priority':0,'requested_factories':3,'active_factories':2}],
                   'political_power_raw':30000000,'laws':[{'id':'old_law','slot':'economy','owned':True},{'id':'new_law','slot':'economy','owned':False}]}
            return state if w[0]=='inspect' else {'snapshot':state}
        if w[0]=='law_quote': return {'can_execute':True,'cost_raw':15000000}
        assert 'build' in w[0], 'capture may never post'
        if self.unknown: raise NativeRpcError('unknown',request_id=request_id,outcome='unknown')
        if w[-1]=='missing_prerequisite': raise RuntimeError('CanExecute rejected')
        return {'constructed_verified':True,'can_execute':True,'posted':False}
    def assert_owned(self, tag): assert tag==self.current


class ManagementCaptureTests(unittest.TestCase):
    def proposals(self):
        return {'AUS':[{'type':'research.select','args':{'slot_id':2,'technology':'construction2'}},
                       {'type':'research.select','args':{'slot_id':2,'technology':'missing_prerequisite'}},
                       {'type':'production.factories','args':{'line_handle':'0x100000038','delta':-1}},
                       {'type':'politics.law','args':{'expected_idea':'old_law','idea':'new_law'}}]}

    def test_capture_to_candidates_query_and_plan_parse_save_once(self):
        game=CaptureGame()
        world={'states':{},'provinces':{},'countries':{'AUS':{},'ITA':{}},'public_wars':[], 'source':{'kind':'fake'}}
        parsed={'date':'1936.5.24.4','countries':{'AUS':{},'ITA':{}},'states':{}}
        static={'technologies':{'construction2':{'year':1937}},'names':{'construction2':'Construction II'}}
        with tempfile.TemporaryDirectory() as td, patch('native_capture.read_world',return_value=world), \
                patch('native_events.read_pending',return_value={'pending':[]}), \
                patch('parse_save.load_save',return_value=parsed) as loader, \
                patch('native_capture.country_management_static_index',return_value=static):
            result=capture(game,['AUS','ITA'],Path(td),'match',1,map_context={},matching_save_path='same.hoi4',
                           enable_management_actions=True, management_proposals=self.proposals())
        self.assertEqual(loader.call_count,1)
        self.assertEqual(game.current,'AUS')
        own=result['observations']['AUS']; other=result['observations']['ITA']
        self.assertEqual(len(own['action_options']['research.select']),1)
        block=result['snapshots']['AUS']['management_native']['research_focus']
        self.assertEqual(block['coverage']['build_attempted'],2); self.assertEqual(block['coverage']['accepted'],1)
        self.assertFalse(block['coverage']['exhaustive'])
        self.assertEqual(len(block['rejected_proposals']),1)
        self.assertFalse(any('post' in payload.split()[0] for _,payload in game.commands))
        identity={k:own[k] for k in IDENTITY}
        for collection in ('native_research_slots','native_focus','native_production_lines','native_laws','management_technology_static_catalog'):
            query=frozen_query(own,identity,{'collection':collection})
            self.assertGreater(len(query['rows']),0)
        self.assertEqual(frozen_query(own,identity,{'collection':'native_production_lines'})['rows'][0]['id'],'0x100000038')
        brief=information_brief(own)
        self.assertNotIn('management_native',brief)
        self.assertEqual(brief['management_candidate_coverage']['research_focus']['mode'],'explicit_proposal_subset')
        selected=[own['action_options'][kind][0] for kind in ('research.select','production.factories','politics.law')]
        plan=to_native_plan({'AUS':request(own,selected),'ITA':request(other)}, {'AUS':own,'ITA':other})
        self.assertTrue(plan['enable_management_actions'])
        self.assertEqual(plan['countries'][0]['actions'][-1]['expected_cost_raw'],15000000)

    def test_default_closed_and_invalid_proposal_never_connect(self):
        game=CaptureGame()
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaisesRegex(ValueError,'requires enable'):
                capture(game,['AUS','ITA'],td,'m',1,management_proposals=self.proposals())
        self.assertEqual(game.commands,[])
        for rows in ([{'type':'research.select','args':{}}], self.proposals()['AUS']*7):
            with self.assertRaises(ValueError): validate_proposals({'AUS':rows},['AUS','ITA'])

    def test_transport_unknown_is_not_swallowed_as_rejected_candidate(self):
        game=CaptureGame(); game.unknown=True
        def call(method,*args): return getattr(game,method)(*args,request_id='test')
        with self.assertRaises(NativeRpcError): capture_management(call,'AUS',60762795,self.proposals()['AUS'],1)
        self.assertEqual(sum('build' in p.split()[0] for _,p in game.commands),1)

if __name__=='__main__': unittest.main()
