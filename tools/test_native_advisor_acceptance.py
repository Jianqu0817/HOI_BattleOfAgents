import copy
import unittest

from native_advisor_acceptance import plan, verify


def fixture():
    s = {"country_index": 16, "date_raw": 1234, "role": "army_chief", "played": True, "paused": True,
         "fixed_point_scale": 100000, "active_set": "old", "political_power_raw": 20000000,
         "command_power_raw": 7000000, "candidates": [{"id": "old", "selected": True}, {"id": "new", "selected": False}]}
    q = {"ok": True, "constructed_verified": True, "native_can_execute": True, "affordable": True,
         "posted": False, "queue_accepted": False, "old": "old", "new": "new", "before": s,
         "old_removal_pp_cost_raw": 1000000, "new_pp_cost_raw": 15000000,
         "total_pp_cost_raw": 16000000, "command_power_cost_raw": 5000000}
    p = copy.deepcopy(q); p.update(posted=True, queue_accepted=True)
    a = copy.deepcopy(s); a.update(active_set="new", political_power_raw=4000000, command_power_raw=2000000)
    a["candidates"][0]["selected"] = False; a["candidates"][1]["selected"] = True
    return q, p, {"ok": True, "snapshot": a}


class AcceptanceTests(unittest.TestCase):
    def test_v5_negative_reservation_clamp_is_not_a_one_off_fee(self):
        q, p, a = fixture()
        for r in (q, p):
            r.update(operation="native_advisors_exp_v5", command_power_cost_raw=0,
                     cp_context="7200000,-8000000,0,0,-1000000,1,-1000000,14200000,-8000000",
                     old_allocation_refund_raw=0, new_allocation_debit_raw=0,
                     command_power_cap_clamp_loss_raw=1000000,
                     expected_command_power_after_raw=14200000, expected_command_power_allocated_after_raw=-8000000)
            r["before"].update(command_power_raw=15200000, command_power_cap_raw=7200000,
                               command_power_allocated_raw=-8000000)
        a["snapshot"].update(command_power_raw=14200000, command_power_allocated_raw=-8000000)
        self.assertEqual(plan(q, "ITA")["build"]["operation"], "native_advisors_exp_v5")
        checked = verify(q, p, a)
        self.assertTrue(checked["effect_verified"])
        self.assertEqual(checked["one_off_command_power_cost_raw"], 0)
        self.assertEqual(checked["expected_cp_decrease_raw"], 1000000)
        q["operation"] = p["operation"] = "native_advisors_exp_v6"
        self.assertEqual(plan(q, "ITA")["post"]["operation"], "native_advisors_exp_v6")
        self.assertTrue(verify(q, p, a)["effect_verified"])

    def test_v4_zero_one_off_still_has_allocation_debit(self):
        q, p, a = fixture()
        for r in (q, p):
            r.update(command_power_cost_raw=0, cp_context="20000000,0,0,0,1000000,0,1000000,6000000,1000000",
                     old_allocation_refund_raw=0, new_allocation_debit_raw=1000000,
                     expected_command_power_after_raw=6000000, expected_command_power_allocated_after_raw=1000000)
            r["before"].update(command_power_cap_raw=20000000, command_power_allocated_raw=0)
        a["snapshot"].update(command_power_raw=6000000, command_power_allocated_raw=1000000)
        planned = plan(q, "ITA")
        self.assertEqual(planned["post"]["operation"], "native_advisors_exp_v4")
        self.assertTrue(planned["post"]["payload"].endswith(q["cp_context"]))
        self.assertTrue(verify(q, p, a)["effect_verified"])
        a["snapshot"]["command_power_allocated_raw"] = 0
        checked = verify(q, p, a)
        self.assertTrue(checked["cp_cost_verified"])
        self.assertFalse(checked["effect_verified"])

    def test_plan_preserves_total_quote_and_guard(self):
        q, _, _ = fixture()
        payload = plan({"ok": True, "result": q}, "ITA")
        self.assertEqual(payload["post"]["payload"], "change_post ITA army_chief 1234 old old new 20000000 7000000 16000000 5000000")

    def test_separate_queue_selection_and_cost(self):
        q, p, a = fixture()
        self.assertTrue(verify(q, {"receipt": {"ok": True, "result": p}}, a)["effect_verified"])
        a["snapshot"]["political_power_raw"] += 1
        r = verify(q, p, a)
        self.assertTrue(r["queue_accepted"] and r["selected_effect_verified"])
        self.assertFalse(r["pp_cost_verified"] or r["effect_verified"])

    def test_date_change_does_not_attribute_cost(self):
        q, p, a = fixture(); a["snapshot"]["date_raw"] += 1
        r = verify(q, p, a)
        self.assertTrue(r["selected_effect_verified"])
        self.assertFalse(r["pp_cost_verified"] or r["cp_cost_verified"] or r["effect_verified"])

    def test_mismatched_or_incomplete_evidence_rejected(self):
        q, p, a = fixture(); p["before"]["date_raw"] += 1
        with self.assertRaises(ValueError): verify(q, p, a)
        q, p, a = fixture(); q["total_pp_cost_raw"] = q["new_pp_cost_raw"]
        with self.assertRaises(ValueError): plan(q, "ITA")
        q, p, a = fixture(); a["snapshot"]["active_set"] = "old"
        with self.assertRaises(ValueError): verify(q, p, a)

    def test_remove_preserves_other_selected_seats(self):
        q, p, a = fixture()
        for r in (q, p):
            r.update(new="-", new_pp_cost_raw=0, total_pp_cost_raw=1000000, command_power_cost_raw=0)
            r["before"]["active_set"] = "new,old"
            r["before"]["candidates"][1]["selected"] = True
        a["snapshot"].update(political_power_raw=19000000, command_power_raw=7000000)
        self.assertTrue(verify(q, p, a)["effect_verified"])


if __name__ == "__main__": unittest.main()
