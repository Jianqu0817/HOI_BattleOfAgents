"""The frozen paradrop plan effect must be independent of its queue receipt."""
from copy import deepcopy
import unittest

import native_paradrop_actions as drop


class ParadropPlanTests(unittest.TestCase):
    def setUp(self):
        self.group = "0x700000035"
        self.division = "0xf2900001269"
        self.state = {
            "ok": True, "paused": True, "played": True, "operation": drop.OPERATION, "country": "ENG", "date_raw": 60794226,
            "memberships": [{"unit_handle": self.division, "group_handle": self.group}],
            "armies": [{"group_handle": self.group, "selectable_unit_handles": [self.division], "plans": []}],
        }
        self.caps = {"ok": True, "ready": True, "operation": drop.OPERATION, "normal_command_queue": True,
                     "plan_source": True, "plan_target": True, "plan_delete": True}

    def bind(self, kind, target):
        block = {"capabilities": self.caps, "state": self.state, "sources": {self.group: [1122]}}
        return drop.bind(kind, {**target, "group_handle": self.group}, block, "ENG", 60794226)

    def test_requires_legal_frozen_source_and_exact_created_identity_after_clock(self):
        with self.assertRaisesRegex(ValueError, "native source directory"):
            self.bind(drop.CREATE, {"unit_handles": [self.division], "source_province_id": 2200})
        args = self.bind(drop.CREATE, {"unit_handles": [self.division], "source_province_id": 1122})
        self.assertEqual(drop.payload("ENG", drop.CREATE, args, build=True)[1],
                         f"build ENG 60794226 {self.group} create 0 1122 0 0 {self.division}")
        self.assertFalse(drop.effect(drop.CREATE, args, self.state))
        current = deepcopy(self.state)
        new = dict(order_id=62, source_province_id=1122, target_province_id=0, executing=False,
                   assigned_unit_handles=[self.division])
        current["armies"][0]["plans"].append(new)
        self.assertTrue(drop.effect(drop.CREATE, args, current, before=self.state))
        current["date_raw"] += 1
        self.assertTrue(drop.effect(drop.CREATE, args, current, after_clock=True, created_order_id=62))
        self.assertFalse(drop.effect(drop.CREATE, args, current, after_clock=True, created_order_id=63))

    def test_target_and_delete_are_distinct_and_do_not_change_other_plans(self):
        target = dict(order_id=62, source_province_id=1122, target_province_id=0, executing=False,
                      assigned_unit_handles=[self.division])
        other = {**target, "order_id": 63, "target_province_id": 5533}
        self.state["armies"][0]["plans"] = [target, other]
        select = self.bind(drop.TARGET, {"order_id": 62, "target_province_id": 3444})
        after = deepcopy(self.state)
        after["armies"][0]["plans"][0]["target_province_id"] = 3444
        self.assertTrue(drop.effect(drop.TARGET, select, after))
        delete = self.bind(drop.DELETE, {"order_id": 62})
        after["armies"][0]["plans"] = [other]
        self.assertTrue(drop.effect(drop.DELETE, delete, after))
        after["armies"][0]["plans"] = []
        self.assertFalse(drop.effect(drop.DELETE, delete, after))


    def test_execution_uses_an_explicit_capability_and_does_not_claim_arrival(self):
        order = dict(order_id=62, source_province_id=1122, target_province_id=3444, executing=False,
                     assigned_unit_handles=[self.division])
        self.state["armies"][0]["plans"] = [order]
        with self.assertRaisesRegex(ValueError, "offered parameters"):
            self.bind(drop.EXECUTION, {"order_id": 62, "enabled": True})
        self.caps["plan_execution"] = True
        args = self.bind(drop.EXECUTION, {"order_id": 62, "enabled": True})
        self.assertEqual(drop.payload("ENG", drop.EXECUTION, args)[1],
                         f"normalPost ENG 60794226 {self.group} execution 62 1122 3444 3444 1")
        active = deepcopy(self.state)
        active["armies"][0]["plans"][0]["executing"] = True
        self.assertTrue(drop.effect(drop.EXECUTION, args, active))
        active["date_raw"] += 1
        active["armies"][0]["plans"] = []
        self.assertFalse(drop.effect(drop.EXECUTION, args, active, after_clock=True))


if __name__ == "__main__":
    unittest.main()
