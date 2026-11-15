"""Adapter checks use actual v6 states, adapted to the current formal operation."""
import copy
import json
from pathlib import Path
import unittest

import native_advisor_actions as advisor


FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "advisor_v7_lifecycle.json").read_text(encoding="utf-8"))
for _entry in FIXTURE["phases"]:
    for _stage in ("quote", "post"):
        _entry[_stage]["operation"] = advisor.OPERATION


def args_for(entry):
    q = entry["quote"]
    return advisor.bind(advisor.KIND, {"role": q["before"]["role"], "old": q["old"], "new": q["new"]}, q,
                        country="ITA", date_raw=q["before"]["date_raw"], own_index=16)


class AdvisorActionsTests(unittest.TestCase):
    def test_quote_freeze_wire_and_effect_for_each_actual_phase(self):
        for entry in FIXTURE["phases"]:
            with self.subTest(phase=entry["phase"]):
                args = args_for(entry)
                op, wire = advisor.payload("ITA", advisor.KIND, args, build=True)
                self.assertEqual(op, advisor.OPERATION)
                self.assertTrue(wire.startswith("change_build ITA army_chief "))
                self.assertTrue(wire.endswith(args["cp_context"]))
                self.assertTrue(advisor.build_ready(entry["quote"], args, country="ITA"))
                self.assertTrue(advisor.effect(advisor.KIND, args, entry["after"]))
                self.assertEqual(advisor.payload("ITA", advisor.KIND, args)[1].split()[0], "change_post")
                self.assertIn(("political_power", None), advisor.resources(advisor.KIND, args))

    def test_model_supplies_only_target_not_fees(self):
        target = {"role": "army_chief", "old": "old", "new": "new"}
        self.assertEqual(advisor.quote_payload("FRA", target), (advisor.OPERATION, "quote FRA army_chief old new"))
        with self.assertRaises(ValueError): advisor.quote_payload("ITA", {**target, "total_pp_cost_raw": 0})
        with self.assertRaises(ValueError): advisor.quote_payload("ITA", {**target, "new": "old"})
        self.assertEqual(advisor.quote_rejection(RuntimeError(json.dumps({"ok": True, "result": {
            "ok": False, "posted": False, "effect_verified": False, "error": "dynamic traits unsupported"}}))), "dynamic traits unsupported")
        self.assertIsNone(advisor.quote_rejection(RuntimeError("pipe disconnected")))

    def test_stale_resources_or_different_role_rejected_before_execution(self):
        entry = FIXTURE["phases"][0]; args = args_for(entry)
        q = copy.deepcopy(entry["quote"]); q["before"]["political_power_raw"] += 1
        with self.assertRaises(ValueError): advisor.baseline(advisor.KIND, args, q, country="ITA")
        target = {"role": "political_advisor", "old": q["old"], "new": q["new"]}
        with self.assertRaises(ValueError): advisor.bind(advisor.KIND, target, q, country="ITA", date_raw=q["before"]["date_raw"], own_index=16)
        q = copy.deepcopy(entry["quote"]); q["operation"] = "native_advisors_exp_v6"
        with self.assertRaises(ValueError): advisor.bind(advisor.KIND, {k: args[k] for k in advisor.PROPOSALS[advisor.KIND]}, q,
                                                       country="ITA", date_raw=args["expected_date"], own_index=16)

    def test_ack_is_not_effect_and_later_clock_is_not_fee_attribution(self):
        entry = FIXTURE["phases"][0]; args = args_for(entry)
        self.assertFalse(advisor.effect(advisor.KIND, args, {"ok": True, "snapshot": entry["quote"]["before"]}))
        after = copy.deepcopy(entry["after"]); after["snapshot"]["date_raw"] += 1
        self.assertFalse(advisor.effect(advisor.KIND, args, after))
        self.assertTrue(advisor.effect(advisor.KIND, args, after, after_clock=True))
        after["snapshot"]["command_power_allocated_raw"] += 1
        self.assertFalse(advisor.effect(advisor.KIND, args, after, after_clock=True))
        after = copy.deepcopy(entry["after"]); after["snapshot"]["command_power_cap_raw"] -= 1000000
        self.assertFalse(advisor.effect(advisor.KIND, args, after))

    def test_formal_capability_optin_and_query_scope(self):
        entry = FIXTURE["phases"][0]
        cap = {key: True for key in ("ready", "abi_ready", "live_validated", "normal_command_queue", "advisor_change",
                                     "signed_cp_lifecycle", "empty_effect_resource_neutral_traits_only")}
        cap["operation"] = advisor.OPERATION
        block = {"capabilities": cap, "state": {"ok": True, "snapshot": entry["quote"]["before"]}}
        self.assertTrue(advisor.ready(cap))
        rows = advisor.collections(block, "ITA", entry["quote"]["before"]["date_raw"], 16)
        self.assertTrue(all(r["role"] == "army_chief" for r in rows["native_advisor_candidates"]))
        cap["operation"] = "native_advisors_exp_v6"
        with self.assertRaises(ValueError): advisor.state(block, "ITA")


if __name__ == "__main__": unittest.main()
