from copy import deepcopy
import unittest

import native_diplomatic_improve_relations as api
from show_context import native_date_hours


class ImproveRelationsTest(unittest.TestCase):
    date = native_date_hours("1939.12.7.17")
    pp = 34_045_348
    start_cost = 1_000_000

    def setUp(self):
        self.reverse = {
            "handle": "0xab", "vtable_rva": api.VTABLE, "owner_index": 30, "first_index": 30,
            "second_index": 16, "start_date_raw": self.date - 10,
        }
        self.outgoing = {
            "handle": "0xbe", "vtable_rva": api.VTABLE, "owner_index": 16, "first_index": 16,
            "second_index": 30, "start_date_raw": self.date,
        }
        self.status = {
            "ok": True, "operation": api.OPERATION, "experimental": False, "ready": True,
            "abi_ready": True, "normal_command_queue": True,
            "start_improve_relations": True, "stop_improve_relations": True,
        }

    def block(self, *, mode="start", both_gates=True, after=False, pp=None):
        rows = [deepcopy(self.reverse)]
        if mode == "stop":
            rows.extend([deepcopy(self.outgoing), {**self.outgoing, "owner_index": 30}])
        return {
            "country": "ITA", "date_raw": self.date + int(after), "country_index": 16,
            "enabled": {api.FLAG: True}, "capabilities": self.status,
            "process_identity": {"pid": 25, "creation_time": 100},
            "pairs": {"HUN": {
                "ok": True, "kind": api.READ_KIND, "action": mode,
                "snapshot": {
                    "paused": True, "played_index": 16, "actor_index": 16, "recipient_index": 30,
                    "date_raw": self.date + int(after), "bilateral_inventory_complete": True,
                    "actor_pp_raw": self.pp if pp is None else pp, "relations": rows,
                },
                "quote": self.quote(mode, both_gates),
            }},
        }

    def quote(self, mode, both_gates=True):
        return {
            "immediate_cost_raw": self.start_cost if mode == "start" else 0,
            "daily_cost_raw": 15_000, "normal_ui_available": both_gates, "can_execute": both_gates,
        }

    def bind(self, kind, block):
        return api.bind(kind, {"recipient": "HUN"}, block, country="ITA", date_raw=self.date, own_index=16)

    def posted(self, args, posted=True):
        return {
            "ok": True, "kind": api.ATTEMPT_KIND, "action": args["action"],
            "quote": self.quote(args["action"]), "before": deepcopy(args["before"]["snapshot"]),
            "command_created": True, "post_attempted": posted, "queue_accepted": posted, "effect_verified": False,
        }

    def test_sealed_start_and_stock_negative(self):
        block = self.block()
        args = self.bind(api.START, block)
        self.assertEqual(api.payload("ITA", api.START, args, build=True), (
            api.OPERATION, f"probe_start {self.date} ITA HUN 0x0 0 {self.pp} 1000000 15000",
        ))
        self.assertTrue(api.build_ready(self.posted(args, posted=False), args, country="ITA"))
        with self.assertRaises(ValueError):
            self.bind(api.STOP, block)  # Peer is improving ours; cannot stop it.
        with self.assertRaises(ValueError):
            self.bind(api.START, self.block(both_gates=False))
        with self.assertRaises(ValueError):
            self.bind(api.START, self.block(pp=self.start_cost))  # Stock menu uses a strict threshold.
        self.assertEqual(api.collections(self.block(both_gates=False), "ITA", self.date), {api.FLAG: []})

    def test_start_proves_exact_identity_immediate_cost_then_retention(self):
        args = self.bind(api.START, self.block())
        prior = self.posted(args)
        later = api.read_state(self.block(mode="stop", pp=self.pp - self.start_cost), api.START, args)
        self.assertTrue(api.effect(api.START, args, later, attempt=prior))
        missing_peer_registration = deepcopy(later)
        missing_peer_registration["snapshot"]["relations"].pop()
        self.assertFalse(api.effect(api.START, args, missing_peer_registration, attempt=prior))
        no_effect = deepcopy(later)
        no_effect["snapshot"]["actor_pp_raw"] -= args["daily_cost_raw"]
        self.assertFalse(api.effect(api.START, args, no_effect, attempt=prior))
        self.assertFalse(api.effect(api.START, args, later, attempt=self.posted(args, posted=False)))
        retention = api.read_state(self.block(mode="stop", after=True, pp=self.pp - self.start_cost - 333), api.START, args)
        self.assertTrue(api.effect(api.START, args, retention, after_clock=True, attempt=prior))
        retention["snapshot"]["relations"][0]["start_date_raw"] += 1
        self.assertFalse(api.effect(api.START, args, retention, after_clock=True, attempt=prior))

    def test_stop_targets_exact_outgoing_without_credit_or_refund(self):
        args = self.bind(api.STOP, self.block(mode="stop"))
        operation, wire = api.payload("ITA", api.STOP, args)
        self.assertEqual(operation, api.OPERATION)
        self.assertEqual(wire, f"post_stop {self.date} ITA HUN 0xbe {self.date} {self.pp} 0 15000")
        later = api.read_state(self.block(), api.STOP, args)
        self.assertTrue(api.effect(api.STOP, args, later, attempt=self.posted(args)))
        later["snapshot"]["actor_pp_raw"] += self.start_cost
        self.assertFalse(api.effect(api.STOP, args, later, attempt=self.posted(args)))
        args["relation_handle"] = self.reverse["handle"]
        with self.assertRaises(ValueError):
            api.payload("ITA", api.STOP, args)

    @staticmethod
    def saved(*, active, pp="340.45348", date="1939.12.7.17"):
        ita = {"opinion": {"modifier": "improve_relation", "date": "1938.1.1.1", "value": 77}}
        if active:
            ita["improve_relation"] = {"first": "ITA", "second": "HUN", "start_date": "1939.12.7.17"}
        return {
            "date": date, "player": "ITA", "countries": {
                "ITA": {"politics": {"political_power": pp}, "diplomacy": {"active_relations": {"HUN": ita}}},
                "HUN": {"politics": {"political_power": "127.54321"}, "diplomacy": {"active_relations": {"ITA": {
                    "improve_relation": {"first": "HUN", "second": "ITA", "start_date": "1939.11.1.1"},
                }}}},
            },
        }

    def test_saved_relation_not_opinion_or_peer_balance(self):
        args = self.bind(api.START, self.block())
        initial = self.saved(active=False)
        after = self.saved(active=True, pp="330.45348")
        self.assertTrue(api.saved_effect(args, initial, after))
        opinion_only = self.saved(active=False, pp="330.45348")
        self.assertFalse(api.saved_effect(args, initial, opinion_only))
        later = self.saved(active=True, pp="330.45331", date="1939.12.7.18")
        self.assertTrue(api.saved_effect(args, initial, later, after_clock=True))
        after["countries"]["HUN"]["politics"]["political_power"] = "127.54320"
        self.assertFalse(api.saved_effect(args, initial, after))
        stop = self.bind(api.STOP, self.block(mode="stop", pp=self.pp - self.start_cost))
        self.assertTrue(api.saved_effect(stop, self.saved(active=True, pp="330.45348"), opinion_only))
        opinion_only["countries"]["HUN"]["diplomacy"]["active_relations"].clear()
        self.assertFalse(api.saved_effect(stop, self.saved(active=True, pp="330.45348"), opinion_only))


if __name__ == "__main__":
    unittest.main()
