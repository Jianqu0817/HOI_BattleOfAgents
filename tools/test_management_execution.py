"""Offline stateful management execution; no game process is opened."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

from native_game import NativeGame, MANAGEMENT_MODULES, management_payload
from native_turn import NativeTurn, validate_plan, action_commands, FIELDS
from native_observation import validate_request, to_native_plan
from native_rpc import NativeRpcError
from test_native_turn import FakeGame, plan
from test_native_observation import snapshot, observe, request
from verify_native_campaign import NATIVE_POST_PREFIXES, audit_native_posts


class ManagementGame(FakeGame):
    def __init__(self, *, unknown_post=None, ready=True):
        super().__init__()
        self.unknown_post = unknown_post
        self.ready = ready
        self.lines = [{"handle": "0x100000038", "priority": 0, "requested_factories": 3, "active_factories": 3},
                      {"handle": "0x200000039", "priority": 1, "requested_factories": 4, "active_factories": 2}]
        self.slots = [{"slot_id": 2, "technology": "-"}, {"slot_id": 0, "technology": "old_tech"}]
        self.focus = "-"
        self.pp = 30000000
        self.laws = [{"id": "old_law", "slot": "economy", "owned": True}, {"id": "new_law", "slot": "economy", "owned": False}]

    def call(self, op, payload="", *, request_id):
        if op not in MANAGEMENT_MODULES.values(): return super().call(op, payload, request_id=request_id)
        self.calls.append((op, payload, request_id))
        w = payload.split()
        if w[0] == "status": return {"operation": op, "ready": self.ready, "abi_ready": self.ready, "live_validated": self.ready, "normal_command_queue": True, "research_select": True, "focus_select": True, "factories_delta": True, "queue_priority": True, "law_replace": True}
        tag = w[1] if w[0] in {"list", "inspect"} else w[2] if w[0].startswith(("build_", "post_")) else w[1]
        assert tag == self.played
        state = {"country": tag, "date_raw": self.date, "paused": True,
                 "lines": copy.deepcopy(self.lines), "slots": copy.deepcopy(self.slots), "current_focus": self.focus,
                 "political_power_raw": self.pp, "laws": copy.deepcopy(self.laws)}
        if w[0] == "inspect": return state
        if w[0] == "list": return {"snapshot": state}
        build = "build" in w[0]
        if not build:
            if self.unknown_post == w[0]: raise NativeRpcError("unknown", request_id=request_id, outcome="unknown")
            if w[0] == "factories_post":
                line = next(r for r in self.lines if r['handle'] == w[3]); assert line['requested_factories'] == int(w[4])
                line['requested_factories'] += int(w[5]); line['active_factories'] = 2; self.lines[1]['active_factories'] = 3
            elif w[0] == "priority_post":
                line = next(r for r in self.lines if r['handle'] == w[3]); assert line['priority'] == int(w[4])
                line['priority'] = int(w[5])
            elif w[0] == "post_research":
                slot = next(r for r in self.slots if r['slot_id'] == int(w[3])); assert slot['technology'] == w[4]; slot['technology'] = w[5]
            elif w[0] == "post_focus": assert self.focus == w[3]; self.focus = w[4]; self.pp -= 1000000
            elif w[0] == "law_post":
                assert self.pp == int(w[5]); self.pp -= int(w[6]); self.laws[0]['owned'] = False; self.laws[1]['owned'] = True
        return {"ok": True, "constructed_verified": True, "can_execute": True, "posted": not build, "queue_accepted": not build}


def actions(date=60762746):
    return [
        {"id": "research", "kind": "research.select", "slot_id": 2, "expected_technology": "-", "technology": "construction2", "expected_date": date},
        {"id": "focus", "kind": "focus.select", "expected_focus": "-", "focus": "AUS_focus", "expected_date": date},
        {"id": "factories", "kind": "production.factories", "line_handle": "0x100000038", "expected_requested": 3, "delta": -1, "expected_date": date},
        {"id": "law", "kind": "politics.law", "expected_idea": "old_law", "idea": "new_law", "expected_pp_raw": 30000000, "expected_cost_raw": 15000000, "expected_date": date},
    ]


def management_plan():
    p = plan(); p['enable_management_actions'] = True; p['countries'][0]['actions'] = [actions()[i] for i in (0,3,1,2)]; return p


class ManagementExecutionTests(unittest.TestCase):
    def test_all_builds_before_posts_and_independent_state_effects(self):
        game = ManagementGame()
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)/'run'; result = NativeTurn(game, management_plan(), out, poll_interval=0).run()
            facts = [json.loads(r) for r in (out/'audience_facts.jsonl').read_text().splitlines()]
        self.assertTrue(all(row['effect_observed_after_clock'] for row in result['effects']))
        self.assertEqual(game.slots[0]['technology'], 'construction2'); self.assertEqual(game.pp, 14000000)
        self.assertEqual(game.lines[0]['requested_factories'], 2)
        production = next(r for r in facts if r['event'] == 'action_effect' and r['action']['id'] == 'factories')
        self.assertEqual(len(production['production_line_differences']), 2)
        self.assertEqual(production['production_line_differences'][1]['after']['active_factories'], 3)
        commands = [p for op,p,_ in game.calls if op in MANAGEMENT_MODULES.values()]
        first_post = next(i for i,p in enumerate(commands) if p.startswith(NATIVE_POST_PREFIXES))
        self.assertEqual(sum('build' in p.split()[0] for p in commands[:first_post]), 4)
        class Audit:
            def add(self, name, good, **kwargs): self_test.assertTrue(good, name)
        self_test = self
        audit_native_posts(Audit(), [r for r in facts if r['event']=='intent'],
                           {r['request_id']:r for r in facts if r['event']=='receipt'},
                           [('AUS', a) for a in actions()], facts, 'management')

    def test_priority_and_typed_direct_wrapper_are_guarded(self):
        game=ManagementGame(); p=management_plan()
        p['countries'][0]['actions']=[{'id':'priority','kind':'production.priority','line_handle':'0x200000039','expected_priority':1,'priority':0,'expected_date':game.date}]
        with tempfile.TemporaryDirectory() as td:
            result=NativeTurn(game,p,Path(td)/'run',poll_interval=0).run()
        self.assertEqual(game.lines[1]['priority'],0)
        self.assertTrue(result['effects'][0]['effect_observed_after_clock'])
        class Direct(NativeGame):
            def __init__(self): self.calls=[]
            def call(self, op, payload="", *, request_id):
                self.calls.append((op,payload,request_id))
                return {'operation':op,'ready':True,'normal_command_queue':True,'factories_delta':True}
        direct=Direct(); args={k:v for k,v in actions()[2].items() if k not in {'kind','id'}}
        with self.assertRaises(ValueError): direct.management_action('AUS','production.factories',args,request_id='direct')
        self.assertEqual(direct.calls,[])
        direct.management_action('AUS','production.factories',args,request_id='direct',construct_only=True,enable_management_actions=True)
        self.assertEqual(direct.calls[0][1],'status')
        self.assertEqual(direct.calls[1][1],'factories_build AUS 60762746 0x100000038 3 -1')

    def test_unknown_partial_never_reposts_or_advances(self):
        game = ManagementGame(unknown_post='post_focus')
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)/'run'
            with self.assertRaises(NativeRpcError): NativeTurn(game, management_plan(), out, poll_interval=0).run()
            with self.assertRaises(FileExistsError): NativeTurn(game, management_plan(), out, poll_interval=0).run()
        posts = [p for _,p,_ in game.calls if p.startswith(NATIVE_POST_PREFIXES)]
        self.assertEqual(len(posts), 3); self.assertEqual(game.slots[0]['technology'], 'construction2')
        self.assertFalse(any(p.startswith('step ') for _,p,_ in game.calls))

    def test_default_closed_stale_and_resource_conflicts(self):
        self.assertNotIn('research.select', FIELDS)
        p=management_plan(); p.pop('enable_management_actions')
        with self.assertRaises(ValueError): validate_plan(p)
        for mutate in (lambda a: a.update(expected_date=1), lambda a: a.update(slot_id=1)):
            p=management_plan(); mutate(p['countries'][0]['actions'][0]); game=ManagementGame()
            with tempfile.TemporaryDirectory() as td:
                with self.assertRaises(RuntimeError): NativeTurn(game,p,Path(td)/'run').run()
            self.assertFalse(any(q.startswith(NATIVE_POST_PREFIXES) for _,q,_ in game.calls))
        p=management_plan(); p['countries'][0]['actions'].append(dict(actions()[3],id='law2'))
        with self.assertRaises(ValueError): validate_plan(p)
        p=management_plan(); p['countries'][0]['actions'].append({'id':'priority','kind':'production.priority','line_handle':'0x100000038','expected_priority':0,'priority':1,'expected_date':60762746})
        with self.assertRaises(ValueError): validate_plan(p)
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaisesRegex(RuntimeError,'not live ready'): NativeTurn(ManagementGame(ready=False),management_plan(),Path(td)/'run').run()

    def test_research_target_and_focus_pp_order_rejected_before_dispatch(self):
        p=management_plan()
        p['countries'][0]['actions']=[actions()[0],dict(actions()[0],id='research_second',slot_id=3)]
        with self.assertRaisesRegex(ValueError,'same guarded field'): validate_plan(p)
        p=management_plan(); p['countries'][0]['actions']=[actions()[1],actions()[3]]
        game=ManagementGame()
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaisesRegex(ValueError,'must precede'): NativeTurn(game,p,Path(td)/'run')
        self.assertEqual(game.calls,[])
        p['countries'][0]['actions'].reverse()
        sealed=copy.deepcopy(p)
        self.assertEqual(validate_plan(p),sealed)

    def test_request_checks_shared_research_target_and_pp_order_in_published_menu(self):
        s=snapshot(); values=actions(100)
        research2=dict(values[0],id='research2',slot_id=3)
        candidates=[values[0],research2,values[1],values[3]]
        cap={'ready':True,'abi_ready':True,'live_validated':True,'normal_command_queue':True,'research_select':True,'focus_select':True,'law_replace':True}
        state={'country':'AUS','date_raw':100,'paused':True,'slots':[{'slot_id':2,'technology':'-'},{'slot_id':3,'technology':'-'}],
               'current_focus':'-','political_power_raw':30000000,
               'laws':[{'id':'old_law','slot':'economy','owned':True},{'id':'new_law','slot':'economy','owned':False}]}
        s['management_native']={}
        for a in candidates:
            module='politics' if a['kind']=='politics.law' else 'research_focus'
            block=s['management_native'].setdefault(module,{'capabilities':dict(cap,operation=MANAGEMENT_MODULES[module]),'state':state,'candidates':[]})
            block['candidates'].append({'id':a['id'],'type':a['kind'],'args':{k:v for k,v in a.items() if k not in {'id','kind'}},
                'evidence':{'country':'AUS','date_raw':100,'guard_verified':True,'can_execute':True}})
        ob=observe(snapshots=s,enable_management_actions=True)
        research=ob['action_options']['research.select']; focus=ob['action_options']['focus.select'][0]; law=ob['action_options']['politics.law'][0]
        with self.assertRaisesRegex(ValueError,'Duplicate'): validate_request(request(ob,research),ob)
        with self.assertRaisesRegex(ValueError,'must precede'): validate_request(request(ob,[focus,law]),ob)
        sealed=copy.deepcopy([law,focus]); self.assertEqual(validate_request(request(ob,sealed),ob),sealed)
        from native_information import information_brief
        brief=information_brief(ob)
        self.assertEqual(brief['management_order_constraints'],ob['management_order_constraints'])
        self.assertNotIn('management_order_constraints',information_brief(observe()))
        from native_capture import capture
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaisesRegex(ValueError,'native_country_management must be boolean'):
                capture(None,[],td,'match',1,native_country_management='false')

    def test_candidates_require_exact_native_evidence_and_args(self):
        s=snapshot(); a=actions(100)[0]
        c={'id':a['id'],'type':a['kind'],'args':{k:v for k,v in a.items() if k not in {'id','kind'}},
           'evidence':{'country':'AUS','date_raw':100,'guard_verified':True,'can_execute':True}}
        block={'capabilities':{'operation':'native_research_focus_v2','ready':True,'abi_ready':True,'live_validated':True,'normal_command_queue':True,'research_select':True},
               'state':{'country':'AUS','date_raw':100,'paused':True,'slots':[{'slot_id':2,'technology':'-'}]},'candidates':[c]}
        s['management_native']={'research_focus':block}
        self.assertNotIn('research.select',observe(snapshots=s)['action_options'])
        ob=observe(snapshots=s,enable_management_actions=True); selected=ob['action_options']['research.select'][0]
        p=to_native_plan({'AUS':request(ob,[selected]),'ITA':request(observe('ITA'))},{'AUS':ob,'ITA':observe('ITA')})
        self.assertTrue(p['enable_management_actions'])
        forged=copy.deepcopy(selected); forged['args']['technology']='cheat_tech'
        with self.assertRaises(ValueError): validate_request(request(ob,[forged]),ob)
        for key,value in [('country','GER'),('date_raw',101),('can_execute',False)]:
            bad=copy.deepcopy(s); bad['management_native']['research_focus']['candidates'][0]['evidence'][key]=value
            with self.assertRaises(ValueError): observe(snapshots=bad,enable_management_actions=True)
        bad=copy.deepcopy(s); bad['management_native']['research_focus']['state']['slots'][0]['slot_id']=0
        with self.assertRaises(RuntimeError): observe(snapshots=bad,enable_management_actions=True)

if __name__ == '__main__': unittest.main()
