"""Continuous focus selection/drop preserves normal engine semantics and frozen guards."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

from management_candidates import capture_management, native_query_collections
from native_game import MANAGEMENT_MODULES
from native_proposals import build_player_proposals
from native_rpc import NativeRpcError
from native_turn import NativeTurn, validate_plan
from test_management_execution import ManagementGame
from test_native_turn import plan
from test_native_proposals import proposal_snapshot
from test_native_observation import observe


def focus_row(identity='continuous_repair', allowed=True):
    return {'id': identity, 'name': identity, 'palette_matches': True, 'available': allowed,
            'enabled': allowed, 'can_execute': allowed, 'daily_cost_raw': 100000, 'daily_cost_scale': 100000}


class ProgressionGame(ManagementGame):
    def __init__(self, *, unknown=False):
        super().__init__(); self.cf = None; self.focus = 'old_focus'; self.progression_unknown = unknown
        self.rows = [focus_row(), focus_row('foreign_focus', False)]
        self.journal = Path(tempfile.gettempdir()) / 'unused-progression-journal'

    def country_status(self, tag, *, request_id):
        return {'state': {'tag': tag, 'country_index': self.index[tag], 'played_index': self.index[self.played],
                          'date_raw': self.date, 'paused': True}}

    def snapshot(self, tag):
        return {'country':tag, 'date_raw':self.date, 'paused':True,
                'regular_focus_id':self.focus if self.focus != '-' else None,
                'continuous_focus_id':self.cf, 'political_power_raw':self.pp,
                'continuous_focuses':copy.deepcopy(self.rows)}

    def call(self, op, payload='', *, request_id):
        if op != MANAGEMENT_MODULES['progression']:
            return super().call(op, payload, request_id=request_id)
        self.calls.append((op,payload,request_id)); words=payload.split()
        if payload == 'status':
            return {'operation':op,'ready':True,'abi_ready':True,'live_validated':True,
                    'normal_command_queue':True,'continuous_focus_set':True,'continuous_focus_drop':True}
        if words[0] == 'inspect':
            assert words[1] == self.played
            return {'state':self.snapshot(words[1])}
        assert int(words[1]) == self.date and words[2] == self.played
        assert words[3] == self.focus and words[4] == (self.cf or '-') and int(words[5]) == self.pp
        set_focus = words[0].startswith('set_'); post=words[0].endswith('_post')
        allowed = next((row['can_execute'] for row in self.rows if row['id'] == words[6]), False) if set_focus else bool(self.cf)
        if post and self.progression_unknown:
            raise NativeRpcError('unknown continuous order',request_id=request_id,outcome='unknown')
        if post and allowed:
            self.focus='-'; self.cf=words[6] if set_focus else None
        return {'constructed_verified':True,'can_execute':allowed,'posted':post and allowed,'queue_accepted':post and allowed}


def select(game):
    return {'id':'continuous','kind':'focus.continuous.select','focus':'continuous_repair',
            'expected_date':game.date,'expected_regular_focus':game.focus,
            'expected_continuous_focus':game.cf or '-','expected_pp_raw':game.pp}


class ProgressionExecutionTests(unittest.TestCase):
    def test_real_executor_records_clearing_and_drop_not_restoring_regular_focus(self):
        game=ProgressionGame(); candidate=plan(); candidate['enable_management_actions']=True
        candidate['countries'][0]['actions']=[select(game)]
        with tempfile.TemporaryDirectory() as folder:
            out=Path(folder)/'select'; result=NativeTurn(game,candidate,out,poll_interval=0).run()
            self.assertEqual(game.cf,'continuous_repair'); self.assertEqual(game.focus,'-')
            facts=[json.loads(line) for line in (out/'audience_facts.jsonl').read_text().splitlines()]
            effect=next(row for row in facts if row['event']=='action_effect')
            self.assertEqual(effect['definition_base_daily_fee_raw'],100000)
            self.assertFalse(effect['completion_verified'])
            self.assertEqual(effect['immediate_political_power_delta_raw'],0)
            drop={'id':'drop','kind':'focus.continuous.drop','expected_date':game.date,
                  'expected_regular_focus':'-','expected_continuous_focus':'continuous_repair','expected_pp_raw':game.pp}
            candidate['countries'][0]['actions']=[drop]
            second=NativeTurn(game,candidate,Path(folder)/'drop',poll_interval=0).run()
        self.assertTrue(result['effects'][0]['effect_observed_after_clock'])
        self.assertTrue(second['effects'][0]['effect_observed_after_clock'])
        self.assertIsNone(game.cf); self.assertEqual(game.focus,'-')

    def test_unavailable_or_unknown_fee_and_unknown_post_never_advance(self):
        for key,value in [('available',False),('enabled',False),('can_execute',False),('daily_cost_raw',None)]:
            game=ProgressionGame(); game.rows[0][key]=value
            candidate=plan();candidate['enable_management_actions']=True;candidate['countries'][0]['actions']=[select(game)]
            with tempfile.TemporaryDirectory() as folder,self.assertRaises(RuntimeError):
                NativeTurn(game,candidate,Path(folder)/'turn',poll_interval=0).run()
            self.assertFalse(any(p.startswith(('set_post ','step ')) for _,p,_ in game.calls))
        game=ProgressionGame(unknown=True);candidate=plan();candidate['enable_management_actions']=True;candidate['countries'][0]['actions']=[select(game)]
        with tempfile.TemporaryDirectory() as folder,self.assertRaises(NativeRpcError):
            NativeTurn(game,candidate,Path(folder)/'turn',poll_interval=0).run()
        self.assertEqual(sum(p.startswith('set_post ') for _,p,_ in game.calls),1)
        self.assertFalse(any(p.startswith('step ') for _,p,_ in game.calls))

    def test_capture_and_v6_proposals_fill_guards_and_reject_conflicting_focus(self):
        game=ProgressionGame();game.date=100;game.focus='-'
        def call(method,*args): return getattr(game,method)(*args,request_id='capture')
        blocks=capture_management(call,'AUS',100,[{'type':'focus.continuous.select','args':{'focus':'continuous_repair'}}],1)
        self.assertEqual(blocks['progression']['candidates'][0]['args']['expected_regular_focus'],'-')
        self.assertEqual(native_query_collections(blocks)['native_continuous_focuses'][0]['daily_cost_raw'],100000)
        raw=proposal_snapshot();raw['management_native']['progression']=blocks['progression']
        own=observe(snapshots=raw,enable_management_actions=True)
        with tempfile.TemporaryDirectory() as folder:
            game.journal=Path(folder)/'journal'
            record=build_player_proposals(game,folder,'AUS',
                [{'type':'focus.continuous.select','args':{'focus':'continuous_repair'}},
                 {'type':'focus.select','args':{'focus':'AUS_focus'}}],own,request_prefix='prop.test',
                audit_context={'base_observation':own,'native_snapshot':raw})
        self.assertEqual([row['status'] for row in record['results']],['built','rejected'])
        candidate=plan();candidate['enable_management_actions']=True
        ordinary={'id':'ordinary','kind':'focus.select','expected_date':game.date,'expected_focus':'-','focus':'AUS_focus'}
        candidate['countries'][0]['actions']=[select(game),ordinary]
        with self.assertRaises(ValueError): validate_plan(candidate)
        self.assertFalse(any(p.startswith('set_post ') for _,p,_ in game.calls))


if __name__ == '__main__': unittest.main()
