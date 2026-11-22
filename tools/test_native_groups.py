"""Explicit roster group orders: sealing, partial failure, menus and resume."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

from native_game import NativeGame
from native_rpc import NativeRpcError
from native_turn import NativeTurn, GROUP_KIND, STOP_KIND, action_commands, action_arrival, arrival_status, validate_plan
from native_observation import build_observation, validate_request
from test_native_turn import FakeGame, plan
from test_native_army import CAP
from test_native_observation import snapshot, STATE, MAP, request as decision


def group(ids=(7,8), date=60762746):
    return {"id":"group","kind":GROUP_KIND,"units":[{"unit_id":uid,"source":10,"expected_path":[]} for uid in ids],
            "target":11,"expected_date":date}


class GroupGame(FakeGame):
    def __init__(self, *, failure=None, ids=(7,8)):
        super().__init__();self.start=self.date;self.units={uid:{"province":10,"path":[]} for uid in ids};self.failure=failure
    def call(self, op, payload="", *, request_id):
        words=payload.split()
        if op=='native_move' and words[0]=='inspect_unit':
            self.calls.append((op,payload,request_id));return {"ok":True,**copy.deepcopy(self.units[int(words[2])])}
        if op=='native_army_v1':
            self.calls.append((op,payload,request_id));uid=int(words[3]);assert int(words[1])==self.date
            if words[0]=='build_replace':
                if self.failure=='build' and uid==8:raise RuntimeError('member build rejected')
                return {"ok":True,"constructed_verified":True}
            if uid==8 and self.failure=='unknown':raise NativeRpcError('member unknown',request_id=request_id,outcome='unknown')
            if uid==8 and self.failure=='rejected':return {"ok":False,"error":"rejected"}
            self.units[uid]['path']=[11];return {"ok":True,"posted":True,"queue_accepted":True}
        if op=='native_clock_v1' and words[0]=='step':
            self.calls.append((op,payload,request_id));self.date+=int(words[1])
            for uid,row in self.units.items():
                if self.date-self.start >= (6 if uid==7 else 12):row.update(province=11,path=[])
            return {"ok":True,"queue_accepted":True}
        return super().call(op,payload,request_id=request_id)


class GroupTests(unittest.TestCase):
    def candidate(self, game, ids=(7,8)):
        p=plan();p['step_hours']=13;p['countries'][0]['actions']=[group(ids,game.date)];return p

    def test_group_construction_posts_and_all_member_arrival(self):
        game=GroupGame();p=self.candidate(game)
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)/'turn';r=NativeTurn(game,p,out,poll_interval=0).run()
            facts=[json.loads(x) for x in (out/'audience_facts.jsonl').read_text().splitlines()]
        commands=[payload.split()[0] for op,payload,_ in game.calls if op=='native_army_v1']
        self.assertEqual(commands,['build_replace','build_replace','post_replace','post_replace'])
        self.assertEqual(len(action_commands('AUS',p['countries'][0]['actions'][0])),2)
        self.assertEqual(sum(x['event']=='action_effect' for x in facts),1)
        self.assertEqual(sum(x['event']=='group_member_effect' for x in facts),2)
        result=r['effects'][0];self.assertTrue(result['arrival_status']['all_arrived'])
        self.assertEqual(result['first_arrival']['date_raw'],game.start+12)
        self.assertEqual(result['arrival_status']['arrived_unit_ids'],[7,8])
        first=next(x for x in facts if x['event']=='trajectory_observation' and x['date_raw']==game.start+6)['actions']['group']['observed']
        self.assertFalse(action_arrival(p['countries'][0]['actions'][0],first))
        self.assertEqual(arrival_status(p['countries'][0]['actions'][0],first)['arrived_unit_ids'],[7])

    def test_preflight_all_before_first_post(self):
        game=GroupGame(failure='build');p=self.candidate(game)
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(RuntimeError):NativeTurn(game,p,Path(d)/'turn',poll_interval=0).run()
        self.assertFalse(any(payload.startswith('post_') for op,payload,_ in game.calls if op=='native_army_v1'))

    def test_partial_rejected_and_unknown_stop_before_remaining_member_and_clock(self):
        for failure in ('rejected','unknown'):
            with self.subTest(failure=failure),tempfile.TemporaryDirectory() as d:
                game=GroupGame(failure=failure,ids=(7,8,9));p=self.candidate(game,(7,8,9));out=Path(d)/'turn'
                with self.assertRaises(RuntimeError):NativeTurn(game,p,out,poll_interval=0).run()
                facts=[json.loads(x) for x in (out/'audience_facts.jsonl').read_text().splitlines()]
                partial=next(x for x in facts if x['event']=='group_partial')
                self.assertEqual(partial['posted_unit_ids'],[7]);self.assertEqual(partial['failed_unit_id'],8)
                self.assertEqual(partial['outcome'],'unknown' if failure=='unknown' else 'rejected_or_unobserved')
                self.assertFalse(any(op=='native_clock_v1' and payload.startswith('step') for op,payload,_ in game.calls))
                self.assertFalse(any(op=='native_army_v1' and payload.startswith('post_replace') and payload.split()[3]=='9' for op,payload,_ in game.calls))
                self.assertEqual(game.units[7]['path'],[11]);self.assertEqual(game.units[9]['path'],[])

    def test_resume_advances_only_remainder_does_not_repost_group(self):
        game=GroupGame();p=self.candidate(game);gate={'pending':True}
        def pending(turn,controls):return {'pending':[{'id':'decision'}] if gate['pending'] and turn.date_raw>game.start else []}
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)/'turn';r=NativeTurn(game,p,out,event_provider=pending,poll_interval=0).run()
            self.assertEqual(r['status'],'interrupted');before=len(game.calls);gate['pending']=False
            r=NativeTurn(game,p,out,event_provider=pending,poll_interval=0).resume_interrupted()
        self.assertFalse(any(op=='native_army_v1' for op,_,_ in game.calls[before:]))
        self.assertEqual(r['status'],'completed');self.assertTrue(r['effects'][0]['arrival_status']['all_arrived'])

    def test_group_schema_overlap_and_old_six_action_count(self):
        game=GroupGame();p=self.candidate(game);a=p['countries'][0]['actions'][0]
        validate_plan(p)
        for roster in ([a['units'][0]],a['units']*7,[a['units'][0]]*2):
            bad=copy.deepcopy(p);bad['countries'][0]['actions'][0]['units']=roster
            with self.assertRaises(ValueError):validate_plan(bad)
        bad=copy.deepcopy(p);bad['countries'][0]['actions'].append({'id':'single','kind':'division.move','unit_id':7,'source':10,'target':11})
        with self.assertRaises(ValueError):validate_plan(bad)
        six=copy.deepcopy(p);six['countries'][0]['actions']=[{**group(tuple(range(i*12+1,i*12+13))), 'id':f'g{i}'} for i in range(6)]
        validate_plan(six)
        seven=copy.deepcopy(six);seven['countries'][0]['actions'].append({**group((100,101)), 'id':'g7'})
        with self.assertRaises(ValueError):validate_plan(seven)

    def test_capture_group_gate_is_explicit_and_backend_witnessed(self):
        from unittest.mock import patch
        from native_capture import capture
        from test_native_capture import FakeGame as CaptureGame
        world={"source":{},"public_wars":[],"countries":{},"states":{},"provinces":{}}
        game=CaptureGame()
        with tempfile.TemporaryDirectory() as d, patch('native_capture.read_world',return_value=world), patch('native_events.read_pending',return_value={'pending':[]}), patch.object(game,'call',create=True,return_value=CAP):
            captured=capture(game,['AUS','ITA'],d,'m',1,map_context={},native_army_orders=True,native_army_groups=True)
        capability=captured['snapshots']['AUS']['native_order_capabilities']['army_redeploy']
        self.assertEqual(capability,NativeGame.group_capabilities(CAP))
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):capture(game,['AUS','ITA'],d,'m',1,map_context={},native_army_groups=True)
        with self.assertRaises(RuntimeError):NativeGame.group_capabilities({'operation':'native_army_v1','ready':False})

    def test_native_read_only_group_trajectory_keeps_every_selected_member(self):
        from unittest.mock import patch
        from native_capture import read_trajectories
        from test_native_capture import NativeCaptureTests
        fixture=NativeCaptureTests('test_read_trajectories_resolves_owned_units_without_player_switch');fixture.setUp()
        try:
            m=fixture.memory;base=0x10000000;country=0x23000000;array=0x30000000
            m.put(country+0x290,'Qii',array,2,2)
            m.put(array,'QQ',0x31000000,0x31100000)
            for uid,army,province in [(7,0x31000000,0x29000000),(8,0x31100000,0x29100000)]:
                m.put(army,'Q',base+0x29D6D98);m.put(army+0x18,'Q',(uid<<32)|51)
                m.put(army+0x1f0,'Q',province);m.put(army+0x200,'Qii',0,0,0)
                m.put(province,'Q',base+0x29EE358);m.put(province+0xa4,'i',11 if uid==7 else 10)
            m.put(country+0xf88,'Q',0x33000000);m.put(0x33000000,'Q',base+0x29DE5E8)
            controls={t:fixture.game.country_status(t)['state'] for t in ('AUS','ITA')}
            result=read_trajectories(fixture.game,fixture.game.status(),controls,[{'tag':'AUS','actions':[group()]}],reader_factory=lambda _:m)
            row=result['actions']['group'];self.assertTrue(row['available'])
            self.assertEqual([x['unit_id'] for x in row['observed']['units']],[7,8])
            self.assertEqual(arrival_status(group(),row['observed'])['pending_unit_ids'],[8])
            stop = {"id": "stop", "kind": STOP_KIND, "expected_date": controls["AUS"]["date_raw"],
                    "units": [{"unit_id": uid, "source": 10, "expected_path": [12]} for uid in (7, 8)]}
            result = read_trajectories(fixture.game, fixture.game.status(), controls,
                                       [{"tag": "AUS", "actions": [stop]}], reader_factory=lambda _:m)
            self.assertEqual(result["actions"]["stop"]["observed"], row["observed"])
            self.assertEqual(fixture.game.switches,[])
        finally:fixture.doCleanups()

    def test_group_inherits_front_purpose_names_and_readiness_cohorts(self):
        from test_native_observation import NativeObservationTests
        data,state,context=NativeObservationTests().war_front()
        data['native_order_capabilities']={**CAP,'army_redeploy':NativeGame.group_capabilities(CAP)}
        data['divisions']['units']=[{'unit_id':i,'province':20,'path':[]} for i in range(1,12)]
        data['military']={'country':'AUS','date_raw':100,'date':data['date'],'availability':'available','divisions':
            [{'id':i,'location':20,'path':[],'organisation':float(i)} for i in range(1,11)]}
        o=build_observation('AUS',data,'m',1,{},state=state,map_context=context,move_limit=24)
        groups=o['action_options'][GROUP_KIND]
        self.assertEqual([len(g['args']['units']) for g in groups],[6,5])
        self.assertEqual([u['unit_id'] for u in groups[0]['args']['units']],[10,9,8,7,6,5])
        self.assertEqual(groups[1]['args']['units'][-1]['unit_id'],11)
        legal_targets={g['args']['target'] for g in o['action_options']['division.move']}
        self.assertTrue(all(g['args']['target'] in legal_targets for g in groups))
        contexts={row['action_id']:row for row in o['army']['move_context']}
        gc=contexts[groups[0]['id']]
        self.assertEqual(gc['purpose'],'attack_confirmed_enemy')
        self.assertEqual(gc['source']['state_name'],'Home');self.assertEqual(gc['target']['state_name'],'Enemy')
        self.assertEqual(gc['target']['controller'],'ITA');self.assertEqual(gc['explicit_unit_ids'],[10,9,8,7,6,5])
        # Group priority follows the ranked front choice, not numeric province
        # order (the rear source 1 must not jump ahead of front source 20).
        data['divisions']['units'] += [{'unit_id':i,'province':1,'path':[]} for i in range(100,111)]
        small=build_observation('AUS',data,'m',1,{},state=state,map_context=context,move_limit=2)
        singles=[row for kind in ('division.move','division.replace') for row in small['action_options'][kind]]
        pairs={(row['args']['source'],row['args']['target']) for row in singles}
        self.assertTrue(all((g['args']['units'][0]['source'],g['args']['target']) in pairs for g in small['action_options'][GROUP_KIND]))
        self.assertEqual(small['action_options'][GROUP_KIND][0]['args']['units'][0]['source'],20)

    def test_group_menu_explicit_capability_exact_roster_and_single_conflicts(self):
        data=snapshot();data['native_order_capabilities']=dict(CAP)
        data['divisions']['units']=[{'unit_id':i,'province':10,'path':[]} for i in range(1,27)]
        old=build_observation('AUS',data,'m',1,{},state=STATE,map_context=MAP)
        self.assertNotIn(GROUP_KIND,old['action_options'])
        data['native_order_capabilities']['army_redeploy']=NativeGame.group_capabilities(CAP)
        observed=build_observation('AUS',data,'m',1,{},state=STATE,map_context=MAP)
        groups=observed['action_options'][GROUP_KIND]
        self.assertEqual([len(g['args']['units']) for g in groups],[9,9,8])
        self.assertEqual([u['unit_id'] for u in groups[0]['args']['units']],list(range(1,10)))
        self.assertEqual(validate_request(decision(observed,[groups[0]]),observed),[groups[0]])
        single=observed['action_options']['division.move'][0]
        with self.assertRaises(ValueError):validate_request(decision(observed,[groups[0],single]),observed)
        mutated=copy.deepcopy(groups[0]);mutated['args']['units'].append({'unit_id':100,'source':10,'expected_path':[]})
        with self.assertRaises(ValueError):validate_request(decision(observed,[mutated]),observed)
        unknown=copy.deepcopy(data);unknown['native_order_capabilities']['ready']=False
        no=build_observation('AUS',unknown,'m',1,{},state=STATE,map_context=MAP)
        self.assertNotIn(GROUP_KIND,no['action_options'])

if __name__=='__main__':unittest.main()


