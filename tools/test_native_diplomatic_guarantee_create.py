from copy import deepcopy
import unittest

import native_diplomatic_guarantee_create as api
from show_context import native_date_hours


class NewGuaranteeTest(unittest.TestCase):
    date = native_date_hours("1939.12.7.19")
    pp = 33_045_348
    tension = 54_132
    cost = 3_000_000
    old = {
        "handle": "0xabc", "vtable_rva": api.VTABLE, "owner_index": 16,
        "first_index": 16, "second_index": 23, "start_date_raw": native_date_hours("1936.1.1.12"),
    }
    new = {
        "handle": "0x345", "vtable_rva": api.VTABLE, "owner_index": 16,
        "first_index": 16, "second_index": 30, "start_date_raw": date,
    }

    def block(self, *, active=False, unavailable=False, later=False):
        return {
            "country": "ITA", "date_raw": self.date + int(later), "country_index": 16,
            "enabled": {api.FLAG: True}, "process_identity": {"pid": 5, "creation_time": 500},
            "capabilities": {
                "ok": True, "operation": api.OPERATION, "experimental": False, "ready": True,
                "abi_ready": True, "normal_command_queue": True, "create_outgoing_guarantee": True,
            },
            "pairs": {"HUN": {
                "ok": True, "kind": api.READ_KIND,
                "quote": None if active else self.quote(not unavailable),
                "snapshot": {
                    "paused": True, "played_index": 16, "actor_index": 16, "recipient_index": 30,
                    "date_raw": self.date + int(later), "bilateral_inventory_complete": True,
                    "actor_pp_raw": self.pp - self.cost if active else self.pp, "world_tension_raw": self.tension,
                    "relations": [deepcopy(self.new), {**self.new, "owner_index": 30}] if active else [],
                    "own_outgoing_guarantees": [deepcopy(self.old), deepcopy(self.new)] if active else [deepcopy(self.old)],
                },
            }},
        }

    def quote(self, available=True):
        return {"cost_raw": self.cost, "tension_quote_raw": 0, "normal_ui_available": available, "can_execute": available}

    def bind(self, block):
        return api.bind(api.KIND, {"recipient": "HUN"}, block, country="ITA", date_raw=self.date, own_index=16)

    def attempt(self, args, posted=True):
        return {
            "ok": True, "kind": api.ATTEMPT_KIND, "action": api.ACTION, "command_created": True,
            "post_attempted": posted, "queue_accepted": posted, "effect_verified": False,
            "before": deepcopy(args["before"]["snapshot"]), "quote": self.quote(),
        }

    def test_target_only_stock_quote_and_duplicate_guard(self):
        args = self.bind(self.block())
        self.assertEqual(api.payload("ITA", api.KIND, args, build=True), (
            api.OPERATION, f"probe_create {self.date} ITA HUN 1 {self.pp} {self.tension} {self.cost} 0",
        ))
        self.assertTrue(api.build_ready(self.attempt(args, posted=False), args, country="ITA"))
        with self.assertRaises(ValueError):
            self.bind(self.block(active=True))
        with self.assertRaises(ValueError):
            self.bind(self.block(unavailable=True))
        args["own_outgoing_count"] = 0
        with self.assertRaises(ValueError):
            api.payload("ITA", api.KIND, args)

    def test_exact_bilateral_emission_without_disturbing_existing_guarantees(self):
        args = self.bind(self.block())
        observed = api.read_state(self.block(active=True), api.KIND, args)
        receipt = self.attempt(args)
        self.assertTrue(api.effect(api.KIND, args, observed, attempt=receipt))
        missing_registration = deepcopy(observed)
        missing_registration["snapshot"]["relations"].pop()
        self.assertFalse(api.effect(api.KIND, args, missing_registration, attempt=receipt))
        earlier_guarantee_removed = deepcopy(observed)
        earlier_guarantee_removed["snapshot"]["own_outgoing_guarantees"].pop(0)
        self.assertFalse(api.effect(api.KIND, args, earlier_guarantee_removed, attempt=receipt))
        incorrect_tension = deepcopy(observed)
        incorrect_tension["snapshot"]["world_tension_raw"] -= 1
        self.assertFalse(api.effect(api.KIND, args, incorrect_tension, attempt=receipt))
        self.assertFalse(api.effect(api.KIND, args, observed, attempt=self.attempt(args, posted=False)))
        retained = api.read_state(self.block(active=True, later=True), api.KIND, args)
        retained["snapshot"]["actor_pp_raw"] += 12
        self.assertTrue(api.effect(api.KIND, args, retained, after_clock=True, attempt=receipt))

    @staticmethod
    def saved(*, active=False, pp="330.45348", date="1939.12.7.19"):
        ita = {"ALB": {"guarantee": {"first": "ITA", "second": "ALB", "start_date": "1936.1.1.12"}}}
        if active:
            ita["HUN"] = {"guarantee": {"first": "ITA", "second": "HUN", "start_date": "1939.12.7.19"}}
        return {"date": date, "player": "ITA", "countries": {
            "ITA": {"politics": {"political_power": pp}, "diplomacy": {"active_relations": ita}},
            "HUN": {"politics": {"political_power": "139.32616"}, "diplomacy": {"active_relations": {}}},
        }}

    def test_same_hour_normal_save_stock_balance_and_other_guarantees(self):
        args = self.bind(self.block())
        initial = self.saved()
        effect = self.saved(active=True, pp="300.45348")
        self.assertTrue(api.saved_effect(args, initial, effect))
        later = self.saved(active=True, pp="300.45339", date="1939.12.7.20")
        self.assertTrue(api.saved_effect(args, initial, later, after_clock=True))
        effect["countries"]["HUN"]["politics"]["political_power"] = "139.32610"
        self.assertFalse(api.saved_effect(args, initial, effect))
        later["countries"]["ITA"]["diplomacy"]["active_relations"].pop("ALB")
        self.assertFalse(api.saved_effect(args, initial, later, after_clock=True))


if __name__ == "__main__":
    unittest.main()
