from copy import deepcopy
import unittest

import native_military_access_granted_revoke as grant
from show_context import native_date_hours


class MilitaryAccessGrantedRevokeTests(unittest.TestCase):
    actor, peer = "CHI", "ENG"
    before_date = "1939.12.12.24"
    raw_date = native_date_hours(before_date)
    identity = {"pid": 276, "creation_time": 134401556234226277}

    def setUp(self):
        selected = {
            "handle":"0x65", "vtable_rva":grant.ACCESS_VTABLE, "owner_index":2,
            "first_index":2, "second_index":38, "start_date_raw":native_date_hours("1939.11.2.2"),
        }
        reverse = {
            "handle":"0x97", "vtable_rva":grant.ACCESS_VTABLE, "owner_index":38,
            "first_index":38, "second_index":2, "start_date_raw":native_date_hours("1939.12.1.1"),
        }
        self.selected, self.reverse = selected, reverse
        pair = {
            "date_raw":self.raw_date, "paused":True, "played_index":38, "actor_index":38,
            "recipient_index":2, "bilateral_inventory_complete":True,
            "relations":[{**selected,"owner_index":38}, reverse, selected, {**reverse,"owner_index":2}],
        }
        self.raw = {"ok":True, "kind":grant.READ_KIND, "snapshot":pair}
        self.args = self.bind(self.raw)
        self.attempt = {
            "ok":True,"kind":grant.ATTEMPT_KIND,"action":grant.ACTION,
            "normal_ui_available":True,"can_execute":True,"post_attempted":True,
            "queue_accepted":True,"effect_verified":False,"cost_raw":None,"cooldown_raw":None,
            "before":deepcopy(pair),
        }
        self.before_save = {
            "date":self.before_date,
            "countries":{
                self.actor:{"diplomacy":{"active_relations":{self.peer:{
                    "military_access":{"first":self.actor,"second":self.peer,"start_date":"1939.12.1.1"},
                }}}},
                self.peer:{"diplomacy":{"active_relations":{self.actor:{
                    "military_access":{"first":self.peer,"second":self.actor,"start_date":"1939.11.2.2"},
                }}}},
            },
        }

    def block(self, raw):
        caps = {
            "ok": True, "ready": True, "abi_ready": True, "normal_command_queue": True,
            "live_validated": True, "live_effect_verified": True, "experimental": False,
            "operation": grant.OPERATION, "action": grant.ACTION, "supported_actions": [grant.ACTION],
            "relation_direction": grant.DIRECTION, "relation_support": grant.SUPPORT,
        }
        return {
            "country": self.actor, "country_index": 38, "date_raw": self.raw_date,
            "enabled": {grant.FLAG: True}, "capabilities": caps, "process_identity": self.identity,
            "pairs": {self.peer: raw},
        }

    def bind(self, raw):
        return grant.bind(grant.KIND, {"recipient": self.peer}, self.block(raw),
                          country=self.actor, date_raw=self.raw_date, own_index=38)

    def current(self, raw):
        return {
            "actor": self.actor, "recipient": self.peer,
            "snapshot": raw["snapshot"], "process_identity": self.identity,
        }

    def test_quote_picks_peer_entry_not_actor_entry(self):
        self.assertEqual(self.args["relation_handle"], "0x65")
        self.assertEqual(grant.payload(self.actor, grant.KIND, self.args, build=True), (
            grant.OPERATION, f"probe_revoke {self.raw_date} CHI ENG 0x65 {self.selected['start_date_raw']}",
        ))
        with self.assertRaises(ValueError):
            grant.payload(self.actor, grant.KIND, {**self.args, "relation_handle": self.reverse["handle"]})
        wrong_direction = deepcopy(self.raw)
        wrong_direction["snapshot"]["relations"] = [self.reverse]
        with self.assertRaises(ValueError):
            self.bind(wrong_direction)
        wrong_process = {**self.identity, "creation_time": self.identity["creation_time"] + 1}
        with self.assertRaises(ValueError):
            grant.baseline(grant.KIND, self.args, {**self.current(self.raw), "process_identity": wrong_process})

    def test_receipt_cannot_represent_effect_and_reverse_must_survive(self):
        self.assertTrue(grant.receipt_ready(self.attempt, self.args, posted=True))
        self.assertFalse(grant.effect(grant.KIND, self.args, self.current(self.raw), attempt=self.attempt))
        after = deepcopy(self.raw)
        after["snapshot"]["relations"] = [self.reverse, {**self.reverse,"owner_index":2}]
        self.assertTrue(grant.effect(grant.KIND, self.args, self.current(after), attempt=self.attempt))
        after["snapshot"]["date_raw"] = self.raw_date + 1
        self.assertFalse(grant.effect(grant.KIND, self.args, self.current(after), attempt=self.attempt))
        self.assertTrue(grant.effect(grant.KIND, self.args, self.current(after), attempt=self.attempt, after_clock=True))
        after["snapshot"]["relations"] = []
        self.assertFalse(grant.effect(grant.KIND, self.args, self.current(after), attempt=self.attempt, after_clock=True))

    def test_two_spellings_of_same_live_permission_are_ambiguous(self):
        offer = {
            **self.reverse, "handle":"0x100", "vtable_rva":grant.OFFER_VTABLE,
            "start_date_raw":self.selected["start_date_raw"],
        }
        candidate = deepcopy(self.raw)
        candidate["snapshot"]["relations"].append(offer)
        with self.assertRaises(ValueError):
            self.bind(candidate)
        candidate["snapshot"]["relations"] = [offer, self.reverse]
        with self.assertRaises(ValueError):
            self.bind(candidate)

    def test_saved_effect_requires_same_date_and_persistent_reverse(self):
        after = deepcopy(self.before_save)
        after["countries"][self.peer]["diplomacy"]["active_relations"][self.actor].clear()
        self.assertTrue(grant.saved_effect(self.args,self.before_save,after))
        after["countries"][self.actor]["diplomacy"]["active_relations"][self.peer].clear()
        self.assertFalse(grant.saved_effect(self.args,self.before_save,after))


if __name__ == "__main__":
    unittest.main()
