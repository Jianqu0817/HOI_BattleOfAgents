import unittest
from copy import deepcopy
from types import SimpleNamespace

import native_garrison_support_actions as support
from native_game import management_action_ready, management_module, management_payload
from native_turn import NativeTurn, validate_plan
from verify_native_campaign import native_post_intent


DATE, ORIGINAL = 60794091, 60794090
IDENTITY = {"pid": 89, "creation_time": 134401352604645747}
REQ = dict(sender="GER", sender_index=1, action_date_raw=ORIGINAL, manpower=52046, request_key="4fb000001269")


def control(country, *, played=17):
    return dict(country_index={"GER": 1, "ROM": 17, "POL": 55}[country],
                date_raw=DATE, paused=True, played_index=played)


def pair(*, date=DATE, providing=0, own=17, peer=1):
    return dict(ok=True, kind="garrison_support_contract", date_raw=date,
                own_index=own, peer_index=peer, receiving_manpower=0, providing_manpower=providing)


def inbox(reqs, *, date=DATE):
    return dict(ok=True, kind="garrison_support_inbox", date_raw=date, recipient_index=17,
                amendment_step=1000, amendment_max=60000, requests=reqs)


def quote(*, actor=17, donor=1, legal=False, date=DATE):
    return dict(ok=True, kind="garrison_support_quote", date_raw=date, actor_index=actor, donor_index=donor,
                suggested_manpower=48000, support_pair_gate=True, normal_support_selectable=legal, can_execute=legal,
                posted=False, queue_accepted=False)


class GarrisonActions(unittest.TestCase):
    def captured(self):
        answers = {f"inbox {DATE} ROM": inbox([REQ, dict(REQ, sender="POL", sender_index=55, request_key="a2")]),
                   f"contract {DATE} ROM GER": pair(), f"quote {DATE} ROM GER": quote()}
        return support.collect("ROM", control("ROM"), ["GER"], control, answers.__getitem__, IDENTITY)["snapshot"]

    def reply(self, decision="accept"):
        return support.bind(support.REPLY, dict(peer="GER", decision=decision, request_key=REQ["request_key"]), self.captured())

    def test_capture_exposes_only_actor_scope_and_legal_quote(self):
        state = self.captured()
        self.assertEqual(set(state["pairs"]), {"GER"})
        self.assertEqual(state["pairs"]["GER"]["pending"], [REQ])
        self.assertIsNone(state["pairs"]["GER"]["requested_manpower"])
        self.assertEqual(state["amendment_max"], 60000)
        with self.assertRaises(ValueError):
            support.bind(support.SEND, {"peer": "GER"}, state)
        with self.assertRaises(ValueError):
            support.bind(support.REPLY, {"peer": "GER", "request_key": "a2", "decision": "reject"}, state)
        with self.assertRaises(ValueError):
            support.validate_scope({"ROM": ["ROM"]}, ["ROM"])
        with self.assertRaises(ValueError):
            support.validate_proposal_scope(support.CANCEL, {"peer": "POL"}, ["GER"])

    def test_frozen_binding_preview_and_native_limits(self):
        proposal = dict(peer="GER", request_key=REQ["request_key"], manpower=55000)
        state = self.captured()
        command = support.bind(support.AMEND, proposal, state)
        op, wire = management_payload("ROM", support.AMEND, command, build=True)
        self.assertEqual((op, wire), (support.OPERATION, f"preview_amend {DATE} ROM 4fb000001269 GER {ORIGINAL} 52046 55000"))
        action = {"id": "amend-one", "kind": support.AMEND, **command}
        NativeTurn.check_baseline(action, state)
        with self.assertRaises(ValueError):
            NativeTurn.check_baseline(dict(action, original_manpower=45000), state)
        with self.assertRaises(RuntimeError):
            support.check_process(SimpleNamespace(pid=89, creation_time=6), action)
        for invalid in [0, 60001, 61000, 52046, True]:
            with self.assertRaises(ValueError):
                support.bind(support.AMEND, dict(proposal, manpower=invalid), state)
        raw = dict(ok=True, date_raw=DATE, posted=False, queue_accepted=False, can_execute=True, kind="garrison_support_amend",
                   actor_index=1, donor_index=17, request_key=REQ["request_key"],
                   original_manpower=52046, constructed=True, approved_manpower=55000)
        self.assertTrue(support.matches_receipt(support.AMEND, action, raw, posted=False))
        self.assertFalse(support.matches_receipt(support.AMEND, action, dict(raw, actor_index=55), posted=False))
        self.assertFalse(support.matches_receipt(support.AMEND, action, dict(raw, posted=0), posted=False))

    def test_reply_needs_exact_inbox_and_independent_paired_save(self):
        args = self.reply()
        self.assertTrue(support.baseline(support.REPLY, args, {"contract": pair(), "inbox": inbox([REQ])}))
        self.assertFalse(support.baseline(support.REPLY, args, {"contract": pair(), "inbox": inbox([dict(REQ, manpower=45000)])}))
        result = dict(contract=pair(providing=52046), inbox=inbox([]))
        self.assertTrue(support.native_effect(support.REPLY, args, result))
        self.assertFalse(support.effect(support.REPLY, args, result))
        save_date = "1939.12.19.4"
        good = {"date": save_date, "countries": {
            "GER": {"occupation_status": {"foreign_manpower": {"value": {"tag": "ROM", "value": 52046}}}},
            "ROM": {"occupation_status": {"foreign_manpower_receiver": ["GER"], "foreign_manpower_date": {"GER": save_date}}}}}
        proof = support.saved_effect(support.REPLY, args, good, "ROM", save_date)
        self.assertTrue(support.effect(support.REPLY, args, dict(result, saved=proof)))
        wrong = deepcopy(good)
        wrong["countries"]["GER"]["occupation_status"]["foreign_manpower"]["value"]["value"] = 45000
        self.assertFalse(support.saved_effect(support.REPLY, args, wrong, "ROM", save_date)["verified"])
        rejected = self.reply("reject")
        empty = {"date": save_date, "countries": {"GER": {}, "ROM": {}}}
        self.assertTrue(support.saved_effect(support.REPLY, rejected, empty, "ROM", save_date)["verified"])
        self.assertFalse(support.native_effect(support.REPLY, rejected, dict(result, inbox=inbox([REQ]))))

    def test_submission_is_not_delivery_and_only_post_counted(self):
        args = {"peer": "GER", "expected_date": DATE, "actor_index": 17, "peer_index": 1,
                "process_identity": IDENTITY, "receiving": 0, "providing": 0, "requested_manpower": 48000}
        raw = dict(submission=dict(ok=True, kind="garrison_support_submission", date_raw=DATE, actor_index=17, donor_index=1,
                                   local_post_date_raw=DATE, delivery_status="unknown", recipient_decision="unknown"))
        self.assertTrue(support.submission(args, raw))
        self.assertFalse(support.effect(support.SEND, args, raw))
        self.assertEqual(management_module(support.SEND), support.MODULE)
        self.assertTrue(management_action_ready(support.SEND, dict(operation=support.OPERATION, ready=True, abi_ready=True,
                                                                   live_validated=True, normal_command_queue=True, post=True)))
        op, build = support.payload("ROM", support.SEND, args, build=True)
        _, actual = support.payload("ROM", support.SEND, args)
        self.assertFalse(native_post_intent(dict(operation=op, payload=build)))
        self.assertTrue(native_post_intent(dict(operation=op, payload=actual)))
        self.assertFalse(native_post_intent(dict(operation="unrelated", payload=actual)))

    def test_plan_disallows_same_pair_from_both_seats(self):
        reply = {"id": "reply-one", "kind": support.REPLY, **self.reply()}
        send = {"id": "send-one", "kind": support.SEND, "peer": "ROM", "expected_date": DATE, "actor_index": 1, "peer_index": 17,
                "process_identity": IDENTITY, "receiving": 0, "providing": 0, "requested_manpower": 48000}
        plan = {"schema": "iron.native-turn.v1", "label": "support", "step_hours": 1, "enable_management_actions": True,
                "countries": [{"tag": "GER", "actions": [send]}, {"tag": "ROM", "actions": [reply]}]}
        with self.assertRaisesRegex(ValueError, "same guarded field"):
            validate_plan(plan)
