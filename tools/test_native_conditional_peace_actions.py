import copy
from pathlib import Path
import unittest

import native_conditional_peace_actions as cp
from management_candidates import capture_management
from native_game import NativeResultRejected
from native_turn import NativeTurn, validate_plan
from verify_native_campaign import native_post_intent


D0, D1 = 60794090, 60794091
P = {"pid": 25, "creation_time": 194}
REQUEST = dict(request_key="509f00001269", sender="GER", sender_index=1,
               action_date_raw=D0, recipient_fraction_raw=1717)
HEAD = dict(id=20640, type=4713, completed=False)


def head(value=None, date=D1):
    return dict(ok=True, kind="conditional_peace_queue_head", date_raw=date, actor_index=2, queue_head=value)


def inbox(requests=(), date=D1):
    return dict(ok=True, kind="conditional_peace_inbox", date_raw=date, recipient_index=2, requests=list(requests))


def war(matches=1, date=D1):
    return dict(ok=True, kind="conditional_peace_war", date_raw=date, actor_index=2, peer_index=1, war_matches=matches)


def frozen():
    return dict(country="ENG", actor_index=2, date_raw=D1, process_identity=P, previous_head=None,
                pairs={"GER": dict(peer_index=1, war_matches=1, recipient_fraction_raw=None, pending=[REQUEST])})


class ConditionalPeaceTest(unittest.TestCase):
    def reply(self, decision="accept"):
        return cp.bind(cp.REPLY, dict(peer="GER", request_key=REQUEST["request_key"], decision=decision), frozen())

    def plan(self, acts):
        return {"schema":"iron.native-turn.v1", "label":"conditional", "step_hours":1, "enable_management_actions":True,
                "countries":[{"tag":"ENG","actions":acts},{"tag":"GER","actions":[]}]}

    def test_frozen_terms_and_owned_request(self):
        bound = self.reply()
        self.assertEqual(cp.payload("ENG",cp.REPLY,bound,build=True),(
            cp.OPERATION, f"preview_reply {D1} ENG 509f00001269 GER {D0} 1717 accept"))
        self.assertTrue(cp.frozen_baseline(cp.REPLY,bound,frozen()))
        self.assertFalse(cp.frozen_baseline(cp.REPLY,dict(bound,recipient_fraction_raw=1718),frozen()))
        self.assertTrue(cp.baseline(cp.REPLY,bound,dict(head=head(),inbox=inbox([REQUEST]),war=war())))
        self.assertFalse(cp.baseline(cp.REPLY,bound,dict(head=head(HEAD),inbox=inbox([REQUEST]),war=war())))
        self.assertFalse(cp.baseline(cp.REPLY,bound,dict(head=head(),inbox=inbox([REQUEST]),war=war(2))))
        with self.assertRaises(ValueError):
            cp.bind(cp.REPLY,{"peer":"ITA","request_key":REQUEST["request_key"],"decision":"reject"},frozen())
        with self.assertRaises(ValueError):
            cp.payload("ENG",cp.REPLY,dict(bound,previous_head={"completed":True}))

    def test_accept_opens_separate_conference_not_immediate_peace(self):
        parsed={"date":"1939.12.19.4", "public_wars":[{"first":"ENG","second":"GER"}],
                "peace_conference":{"active_peace":{"id":{"id":20640,"type":4713},
                    "winners":{"ENG":{"country":"ENG","score":19,"original_score":94},"FRA":{"country":"FRA"}},
                    "losers":{"GER":{"country":"GER"},"ITA":{"country":"ITA"}}}}}
        fields=self.reply()
        applied=dict(head=head(HEAD),war=war(),inbox=inbox())
        self.assertTrue(cp.native_effect(cp.REPLY,fields,applied))
        self.assertFalse(cp.effect(cp.REPLY,fields,applied))
        proof=cp.saved_effect(cp.REPLY,fields,parsed,"ENG",parsed["date"],applied)
        self.assertTrue(proof["verified"],proof)
        self.assertEqual(proof["conference"]["losers"],["GER","ITA"])
        self.assertTrue(cp.effect(cp.REPLY,fields,{**applied,"saved":proof}))
        self.assertFalse(cp.effect(cp.REPLY,fields,applied,after_clock=True))
        after=dict(head=head(dict(HEAD,completed=True),D1+1),war=war(0,D1+1),inbox=inbox(date=D1+1))
        self.assertTrue(cp.effect(cp.REPLY,fields,after,after_clock=True))
        wrong=copy.deepcopy(parsed)
        del wrong["peace_conference"]["active_peace"]["losers"]["GER"]
        self.assertFalse(cp.saved_effect(cp.REPLY,fields,wrong,"ENG",parsed["date"],applied)["verified"])

    def test_reject_preserves_existing_war_and_no_new_conference(self):
        args=self.reply("reject")
        applied=dict(head=head(),inbox=inbox(),war=war())
        self.assertTrue(cp.native_effect(cp.REPLY,args,applied))
        for invalid in [dict(applied,head=head(HEAD)),dict(applied,war=war(0)),dict(applied,inbox=inbox([REQUEST]))]:
            self.assertFalse(cp.native_effect(cp.REPLY,args,invalid))
        parsed={"date":"1939.12.19.4", "peace_conference":{},
                "public_wars":[{"first":"ENG","second":"GER"}]}
        self.assertTrue(cp.saved_effect(cp.REPLY,args,parsed,"ENG",parsed["date"],applied)["verified"])
        self.assertFalse(cp.saved_effect(cp.REPLY,args,dict(parsed,public_wars=[]),"ENG",parsed["date"],applied)["verified"])

    def test_submission_and_only_real_mutation_is_counted(self):
        args=dict(peer="ENG", actor_index=1, peer_index=2, expected_date=D0,
                  recipient_fraction_raw=1717,process_identity=P,previous_head=None)
        evidence=dict(submission=dict(ok=True,kind="conditional_peace_submission",date_raw=D0,actor_index=1,peer_index=2,
                        local_post_date_raw=D0,delivery_status="unknown",recipient_decision="unknown"))
        self.assertTrue(cp.submission(args,evidence))
        self.assertFalse(cp.effect(cp.SEND,args,evidence))
        self.assertFalse(cp.submission(args,dict(submission=dict(evidence["submission"],delivery_status="confirmed"))))
        op, wire=cp.payload("GER",cp.SEND,args)
        self.assertTrue(native_post_intent({"operation":op,"payload":wire}))
        self.assertFalse(native_post_intent({"operation":op,"payload":f"quote {D0} GER ENG"}))

    def test_no_unrelated_orders_after_opening_a_conference(self):
        accept=dict(id="accept",kind=cp.REPLY,**self.reply())
        plan=self.plan([accept])
        self.assertEqual(validate_plan(plan),plan)
        extra={"id":"focus", "kind":"focus.select", "focus":"test_focus", "expected_focus":"none", "expected_date":D1}
        with self.assertRaisesRegex(ValueError,"only action"):
            validate_plan(self.plan([accept,extra]))
        with self.assertRaisesRegex(ValueError,"peace agenda"):
            NativeTurn(object(),plan,Path("capture"),save_dir=Path("isolated"))

    def test_real_legacy_production_read_rejection_does_not_hide_other_domains(self):
        evidence={"ok":True,"result":{"ok":False,"error":"owned production snapshot unavailable","posted":False}}
        def call(method, op, wire):
            self.assertEqual(method,"call")
            if wire=="status":
                return {"operation":op,"ready":True,"abi_ready":True,"live_validated":True,"normal_command_queue":True}
            if op=="native_production_v1":
                raise NativeResultRejected(evidence)
            return {"snapshot":{"country":"ENG","date_raw":D1,"paused":True}}
        r=capture_management(call,"ENG",D1,[],1)
        self.assertEqual(r["production"]["unavailable_receipt"],evidence)
        self.assertEqual(r["production"]["coverage"]["state"],"snapshot_unavailable")
        self.assertEqual(r["politics"]["coverage"]["state"],"native_snapshot")
        with self.assertRaises(NativeResultRejected):
            capture_management(call,"ENG",D1,[{"type":"production.factories","args":{"line_handle":"0x1","delta":1}}],1)
