from copy import deepcopy
from unittest import TestCase

import native_diplomatic_guarantee_revoke as guarantee


DATE = 60793805
START = 60788089
PROCESS = {"pid":1,"creation_time":90}
OBJECT = {
    "handle":"0xabc","vtable_rva":guarantee.VTABLE,
    "owner_index":2,"first_index":2,"second_index":12,"start_date_raw":START,
}
QUOTE = {"cost_raw":1500000,"tension_quote_raw":20395,"normal_ui_available":True,"can_execute":True}


def state():
    return {
        "date_raw":DATE,"paused":True,"played_index":2,"actor_index":2,"recipient_index":12,
        "actor_pp_raw":2051940,"recipient_pp_raw":7491000,"world_tension_raw":54132,
        "bilateral_inventory_complete":True,
        "relations":[OBJECT,{**OBJECT,"owner_index":12},{
            **OBJECT,"handle":"0xdef","owner_index":12,"first_index":12,"second_index":2,
        }],
    }


def block(pair=None, quote=None):
    caps = dict.fromkeys(("ok","ready","abi_ready","normal_command_queue",guarantee.ACTION),True)
    caps.update(operation=guarantee.OPERATION,experimental=False)
    return {
        "country":"ENG","date_raw":DATE,"country_index":2,"process_identity":PROCESS,
        "capabilities":caps,"enabled":{guarantee.FLAG:True},
        "pairs":{"LIT":{"ok":True,"kind":guarantee.READ_KIND,"snapshot":state() if pair is None else pair,
                        "quote":QUOTE if quote is None else quote}},
    }


def args_from(source):
    return guarantee.bind(guarantee.KIND,{"recipient":"LIT"},source,country="ENG",date_raw=DATE,own_index=2)


def stock(cost_paid=False):
    english = {} if cost_paid else {
        "LIT":{"guarantee":{"first":"ENG","second":"LIT","start_date":"1939.4.13.2"}}
    }
    return {
        "player":"ENG","date":"1939.12.7.6","countries":{
            "ENG":{"politics":{"political_power":5.5194 if cost_paid else 20.5194},
                   "diplomacy":{"active_relations":english}},
            "LIT":{"politics":{"political_power":74.91},"diplomacy":{"active_relations":{
                "ENG":{"guarantee":{"first":"LIT","second":"ENG","start_date":"1939.4.13.2"}},
            }}},
        },
    }


class NativeGuaranteeTests(TestCase):
    def test_reverse_guarantee_and_blocked_game_rule_cannot_build(self):
        snapshot=state()
        snapshot["relations"]=snapshot["relations"][-1:]
        with self.assertRaises(ValueError):
            args_from(block(snapshot))
        with self.assertRaisesRegex(ValueError,"rule"):
            args_from(block(quote={**QUOTE,"normal_ui_available":False}))

    def test_stock_post_removes_both_native_mirrors_without_exposing_peer_power(self):
        captured=guarantee.state(block(),"ENG",DATE)
        self.assertNotIn("recipient_pp_raw",captured["pairs"]["LIT"]["snapshot"])
        args=args_from(captured)
        self.assertNotIn("recipient_pp_raw",args["before"]["snapshot"])
        self.assertEqual(guarantee.payload("ENG",guarantee.KIND,args,build=True),
                         (guarantee.OPERATION, f"probe_revoke {DATE} ENG LIT 0xabc {START} 2051940 54132 1500000 20395"))
        attempt={
            "ok":True,"kind":guarantee.ATTEMPT_KIND,"action":guarantee.ACTION,"command_created":True,
            "post_attempted":True,"queue_accepted":True,"effect_verified":False,"quote":QUOTE,
            "before":{**args["before"]["snapshot"],"recipient_pp_raw":7491000},
        }
        after=deepcopy(args["before"])
        after["snapshot"]["actor_pp_raw"]-=1500000
        after["snapshot"]["relations"]=after["snapshot"]["relations"][-1:]
        self.assertTrue(guarantee.effect(guarantee.KIND,args,after,attempt=attempt))
        after["snapshot"]["relations"].clear()
        self.assertFalse(guarantee.effect(guarantee.KIND,args,after,attempt=attempt))

    def test_normal_save_exact_cost_and_reverse_relation(self):
        args=args_from(block())
        before,after=stock(),stock(True)
        self.assertTrue(guarantee.saved_effect(args,before,after))
        changed=deepcopy(after)
        changed["countries"]["LIT"]["diplomacy"]["active_relations"].clear()
        self.assertFalse(guarantee.saved_effect(args,before,changed))
        changed=deepcopy(after)
        changed["countries"]["LIT"]["politics"]["political_power"]+=1
        self.assertFalse(guarantee.saved_effect(args,before,changed))
        after["countries"]["ENG"]["politics"]["political_power"]=20.5194
        self.assertFalse(guarantee.saved_effect(args,before,after))
        restored={**after,"player":"LIT","date":"1939.12.7.7"}
        self.assertTrue(guarantee.saved_effect(args,before,restored,after_clock=True))
