"""Guarded army-order contracts, opt-in menus and offline native registration."""
import copy
import json
from pathlib import Path
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

from native_game import NativeGame
from native_observation import build_observation, validate_request
from native_rpc import NativeRpcError, request
from native_turn import NativeTurn, validate_plan
from parse_save import _load_save_stream, TokStream, TOKEN_RE
from test_native_turn import FakeGame, plan
from test_native_observation import snapshot, STATE, MAP, request as decision

CAP = {"operation": "native_army_v1", "ready": True, "division_stop": True,
       "division_replace": True, "division_transport": True, "batch_stop_limit": 64}

class ArmyGame(FakeGame):
    def __init__(self, kind):
        super().__init__(); self.kind=kind; self.path=[] if kind == "division.transport" else [12]
    def call(self, op, payload="", *, request_id):
        if op == "native_army_v1":
            self.calls.append((op,payload,request_id)); words=payload.split()
            assert words[2] == self.played and int(words[1]) == self.date
            if words[0].startswith("build_"): return {"ok":True,"constructed_verified":True}
            self.path=[] if words[0] == "post_stop" else [99] if words[0] == "post_transport" else [11]
            return {"ok":True,"posted":True,"queue_accepted":True,"effect_verified":False}
        if op == "native_clock_v1" and payload.startswith("step "):
            self.calls.append((op,payload,request_id)); self.date+=int(payload.split()[1])
            self.province=10 if self.kind == "division.stop" else 11; self.path=[]
            return {"ok":True,"queue_accepted":True}
        return super().call(op,payload,request_id=request_id)

class ArmyOrderTests(unittest.TestCase):
    def test_typed_stop_replace_transport_payload_and_journal(self):
        with tempfile.TemporaryDirectory() as d, patch('native_game.process_creation_time',return_value=1), patch('native_game.request') as rpc:
            rpc.return_value={"ok":True,"result":{"ok":True}}
            g=NativeGame(1,Path(d))
            g.army_stop('ITA',[{"unit_id":1098,"source":611,"expected_path":[778]}],60793285,request_id='stop')
            self.assertEqual(rpc.call_args.args[1:3],('native_army_v1','post_stop 60793285 ITA 1098 611 778'))
            g.army_replace('ITA',1098,611,[778],6780,60793285,request_id='replace')
            self.assertEqual(rpc.call_args.args[2],'post_replace 60793285 ITA 1098 611 778 6780')
            g.army_transport('ITA',1110,1149,6788,60793285,request_id='transport',construct_only=True)
            self.assertEqual(rpc.call_args.args[2],'build_transport 60793285 ITA 1110 1149 - 6788')
            with self.assertRaises(ValueError):g.army_stop('ITA',[{"unit_id":True,"source":611,"expected_path":[]}],60793285,request_id='bad')
            with self.assertRaises(ValueError):g.army_replace('ITA',1098,611,[False],6780,60793285,request_id='bad')

    def test_transport_unknown_receipt_is_never_resent(self):
        with tempfile.TemporaryDirectory() as d, patch('native_game.process_creation_time', return_value=1), patch('native_game.request') as rpc:
            rpc.side_effect = NativeRpcError('lost transport receipt', request_id='same-transport', outcome='unknown')
            game = NativeGame(1, Path(d))
            with self.assertRaises(NativeRpcError):
                game.army_transport('ITA', 1110, 1149, 4159, 60793878, request_id='same-transport')
            with self.assertRaisesRegex(RuntimeError, 'Original native outcome is unknown'):
                game.army_transport('ITA', 1110, 1149, 4159, 60793878, request_id='same-transport')
            self.assertEqual(rpc.call_count, 1)

    def test_redeployment_batch_builds_all_first_and_stops_on_unknown(self):
        with tempfile.TemporaryDirectory() as d, patch('native_game.process_creation_time',return_value=1), patch('native_game.request') as rpc:
            rpc.return_value={"ok":True,"result":{"ok":True,"constructed_verified":True,"queue_accepted":True,"posted":True}}
            g=NativeGame(1,Path(d));units=[{"unit_id":i,"source":10,"expected_path":[]} for i in (7,8)]
            r=g.army_redeploy('AUS',units,11,100,request_id='batch')
            self.assertEqual(r['posted_count'],2);self.assertFalse(r['atomic']);self.assertFalse(r['effect_verified'])
            self.assertEqual([c.args[2].split()[0] for c in rpc.call_args_list],['build_replace','build_replace','post_replace','post_replace'])
            rpc.reset_mock();rpc.side_effect=[{"ok":True,"result":{"ok":True,"constructed_verified":True}},
                {"ok":True,"result":{"ok":False,"error":"stale"}}]
            with self.assertRaises(RuntimeError):g.army_redeploy('AUS',units,12,100,request_id='rejected')
            self.assertFalse(any(c.args[2].startswith('post_') for c in rpc.call_args_list))

    def test_new_orders_have_complete_turn_lifecycle(self):
        for kind in ('division.stop','division.replace','division.transport'):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as d:
                game=ArmyGame(kind);p=plan();a={"id":"order","kind":kind,"unit_id":7,"source":10,
                    "expected_path":game.path.copy(),"expected_date":game.date}
                if kind != 'division.stop':a['target']=11
                p['countries'][0]['actions']=[a]
                out=Path(d)/'turn';r=NativeTurn(game,p,out,poll_interval=0).run()
                self.assertEqual(r['status'],'completed')
                facts=[json.loads(x) for x in (out/'audience_facts.jsonl').read_text().splitlines()]
                self.assertTrue(next(x for x in facts if x['event']=='action_effect')['effect_verified'])
                self.assertTrue(next(x for x in facts if x['event']=='after_clock_effect')['effect_observed_after_clock'])
                self.assertEqual(sum(op=='native_army_v1' and payload.startswith('post_') for op,payload,_ in game.calls),1)

    def test_resume_new_orders_does_not_repost(self):
        for kind in ('division.stop','division.replace','division.transport'):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as d:
                game=ArmyGame(kind);p=plan();p['step_hours']=13;start=game.date
                a={"id":"order","kind":kind,"unit_id":7,"source":10,"expected_path":game.path.copy(),"expected_date":start}
                if kind != 'division.stop':a['target']=11
                p['countries'][0]['actions']=[a];gate={'pending':True}
                def pending(turn, controls):
                    return {'pending':[{'id':'decision'}] if gate['pending'] and turn.date_raw>start else []}
                out=Path(d)/'turn';r=NativeTurn(game,p,out,poll_interval=0,event_provider=pending).run()
                self.assertEqual(r['status'],'interrupted');before=len(game.calls);gate['pending']=False
                r=NativeTurn(game,p,out,poll_interval=0,event_provider=pending).resume_interrupted()
                self.assertEqual(r['status'],'completed')
                self.assertFalse(any(op=='native_army_v1' for op,_,_ in game.calls[before:]))

    def test_repeated_public_factions_preserve_legacy_last_value(self):
        from parse_save import load_save
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'sample.hoi4'
            p.write_text('HOI4txt\ndate="1939.11.15.14"\nfaction={name="Axis" members={"GER" "ITA"}}\nfaction={name="Other" members={"JAP"}}',encoding='utf8')
            parsed=load_save(p,[])
            self.assertEqual(parsed['faction']['name'],'Other')
            self.assertEqual([r['name'] for r in parsed['public_factions']],['Axis','Other'])

    def test_guarded_order_conflict_and_transport_existing_path_rejected(self):
        p=plan();a={"id":"stop","kind":"division.stop","unit_id":7,"source":10,"expected_path":[12],"expected_date":60762746}
        p['countries'][0]['actions'].append(a)
        with self.assertRaises(ValueError):validate_plan(p)
        p['countries'][0]['actions']=[{**a,'kind':'division.transport','target':11}]
        with self.assertRaises(ValueError):validate_plan(p)

    def test_menus_are_opt_in_and_stale_guards_are_frozen(self):
        data=snapshot();data['divisions']['units']=[{"unit_id":7,"province":10,"path":[12]}]
        old=build_observation('AUS',data,'m',1,{},state=STATE,map_context=MAP)
        self.assertNotIn('division.stop',old['action_options'])
        data['native_order_capabilities']=CAP
        new=build_observation('AUS',data,'m',1,{},state=STATE,map_context=MAP)
        stop=new['action_options']['division.stop'][0];replace=new['action_options']['division.replace'][0]
        self.assertEqual(stop['args']['expected_path'],[12])
        self.assertEqual(stop['args']['expected_date'],data['control']['state']['date_raw'])
        with self.assertRaises(ValueError):validate_request(decision(new,[stop,replace]),new)

    def test_dynamic_registry_unit_uses_guarded_replace_not_legacy_move(self):
        data=snapshot();data['native_order_capabilities']=CAP
        data['divisions']['units']=[{"unit_id":9172,"province":10,"path":[],"handle":"0x23d400001269"}]
        o=build_observation('AUS',data,'m',1,{},state=STATE,map_context=MAP)
        self.assertFalse(o['action_options']['division.move'])
        move=o['action_options']['division.replace'][0]
        self.assertEqual(move['args']['unit_id'],9172);self.assertEqual(move['args']['expected_path'],[])
        self.assertEqual(validate_request(decision(o,[move]),o),[move])

    def test_capture_projects_public_access_and_real_owned_ports(self):
        from native_capture import read_matching_military
        data=snapshot();date=data['control']['state']['date_raw']
        data['control']=data['control']['state'];data['divisions']['units']=[]
        parsed={"date":data['date'],"countries":{"AUS":{}},"states":{"1":{"owner":"AUS"}},
            "provinces":{"10":{"buildings":{"naval_base":{"level":3}}}},
            "public_factions":[{"members":{"__items__":["AUS","GER"]}},{"members":{"__items__":["JAP"]}}]}
        with patch('parse_save.load_save',return_value=parsed):
            out=read_matching_military('fixture.hoi4',{'AUS':data},map_context=MAP)
        route=out['AUS']['supply_route_context']
        self.assertEqual(route['military_access_countries'],['GER'])
        self.assertEqual(route['own_ports'],[{"province":10,"level":3}])
        self.assertEqual(route['date_raw'],date)

    def test_nonadjacent_friendly_front_and_transport_candidates(self):
        data=snapshot();data['native_order_capabilities']=CAP
        data['divisions']['units']=[{"unit_id":7,"province":10,"path":[]},{"unit_id":8,"province":30,"path":[]}]
        date=data['control']['state']['date_raw'];data['military']={"country":"AUS","date_raw":date,"date":data.get('date'),
            "availability":"unknown","supply_route_context":{"country":"AUS","date_raw":date,"military_access_countries":["GER"],
            "own_ports":[{"province":30,"level":1},{"province":10,"level":8}]}}
        context={"map":{"provinces":{str(p):{"state":sid} for p,sid in [(10,1),(11,1),(12,2),(20,3),(30,1)]}},
            "graph":{"10":[11],"11":[10,20],"20":[11,12],"12":[20]},"passability":{"1":True,"2":True,"3":True}}
        state={"countries":{},"provinces":{},"states":{"1":{"owner":"AUS"},"2":{"owner":"ITA"},"3":{"owner":"GER"}},
            "public_wars":[{"first":"AUS","second":"ITA"}]}
        o=build_observation('AUS',data,'m',1,{},state=state,map_context=context,move_limit=6)
        self.assertIn(20,[r['args']['target'] for r in o['action_options']['division.move']])
        self.assertIn(10,[r['args']['target'] for r in o['action_options']['division.transport']])


def owned_host():
    root=Path(__file__).resolve().parents[1];core=root/'runs/native-build'
    host=subprocess.Popen([str(core/'iron_bridge_test_host.exe')],stdout=subprocess.PIPE,text=True,creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        info=json.loads(host.stdout.readline());pid=info['pid']
        for dll in (core/'iron_bridge.dll',root/'runs/native-army-v1-final2/iron_army_v1.dll'):
            subprocess.run([str(core/'iron_injector.exe'),str(pid),str(dll)],check=True,capture_output=True)
            time.sleep(.1)
        status=request(pid,'native_army_v1','status');assert status['ok'] and status['result']['division_transport']
        assert status['thread_id']==info['main_thread_id']
        for payload in ('bogus','post_stop 60793285 ITA 1098 611 778','build_transport 60793285 ITA 1110 1149 - 6788'):
            row=request(pid,'native_army_v1',payload);assert row['ok'] and not row['result']['ok']
        print(json.dumps({'owned_host':True,'main_thread':True,'capabilities':status['result'],'foreign_snapshot_rejected':True}))
    finally:host.terminate();host.wait(timeout=5)

if __name__=='__main__':
    import sys
    if '--owned-host' in sys.argv:owned_host()
    else:unittest.main()



