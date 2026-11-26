from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import native_repair_priority as repair
from test_native_province_construction import DATE, DAY, line, native

HANDLE = "0x650000003b"
INFRA = {"building_type_id": 12203, "building": "infrastructure"}
RAIL = {"building_type_id": 19649, "building": "rail_way"}
DAMAGED = dict(line_handle=HANDLE, location_kind="state", location_id=662,
               to_repair=1, built_levels=2, **INFRA)


def snapshot(order, *, date=DATE, damaged=True):
    selected = line(101, 0, 0, building=INFRA["building_type_id"], province=662)
    selected["reference"]["location_kind"] = "state"
    raw = native(selected) if damaged else native()
    raw.update(operation=repair.OPERATION, date_raw=date, repair_order=deepcopy(order),
               repairs=[deepcopy(DAMAGED)] if damaged else [])
    raw["mixed"]["snapshot"]["date_raw"] = raw["railway"]["date_raw"] = date
    return raw


def matching_save(order):
    row = {"id": {"id": 101, "type": 59}, "priority": 0, "amount": 0, "to_repair": 1, "cost": 6000,
           "building": {"template": "infrastructure", "location": 662}}
    return {
        "date": DAY, "player": "ENG", "provinces": {},
        "states": {"662": {"owner": "ENG", "buildings": {
            "infrastructure": {"level": 2, "healthy_levels": 1, "partial_health": 92.96875},
        }}},
        "countries": {"ENG": {"production": {
            "general_lines": {"building": [row]},
            "repair_order_priority": {"__items__": [entry["building"] for entry in order]},
        }}},
    }


class RepairPriorityTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "private.json"

    def block(self, order):
        raw, parsed = snapshot(order), matching_save(order)
        status = dict(operation=repair.OPERATION, ok=True, ready=True, normal_command_queue=True,
                      repair_cancel=False, type_scope=True, repair_priority_add=True, repair_priority_remove=True)
        return {"capabilities": status, "state": repair.project(parsed, raw, "ENG"),
                "private_evidence": repair.write_evidence(parsed, "ENG", DATE, self.path)}

    def test_add_cannot_cancel_or_repair_damage_instantly(self):
        block = self.block([RAIL])
        args = repair.bind(repair.ADD, {"line_handle": HANDLE}, block, "ENG", DATE)
        self.assertEqual(repair.payload("ENG", repair.ADD, args, build=True),
                         (repair.OPERATION, f"build ENG {DATE} add 1 12203 {HANDLE} 1 19649"))
        desired = [RAIL, INFRA]
        current = snapshot(desired)
        checked = repair.saved_checks(repair.ADD, args, matching_save(desired), observed=current)
        self.assertTrue(checked["verified"])
        self.assertFalse(checked["completed"])

        corrupted = matching_save(desired)
        corrupted["states"]["662"]["buildings"]["infrastructure"]["partial_health"] += 1
        self.assertFalse(repair.saved_checks(repair.ADD, args, corrupted, observed=current)["verified"])
        self.assertFalse(repair.effect(repair.ADD, args, snapshot(desired, damaged=False)))
        later = snapshot(desired, date=DATE + 1, damaged=False)
        self.assertTrue(repair.effect(repair.ADD, args, later, after_clock=True, verified_target=checked["effect"]))

    def test_remove_keeps_the_original_other_type_and_does_not_offer_repeat_add(self):
        before = [RAIL, INFRA]
        block = self.block(before)
        self.assertFalse(repair.collections(block, "ENG", DATE)["native_building_repairs"][0]["can_add_priority"])
        with self.assertRaisesRegex(ValueError, "already prioritized"):
            repair.bind(repair.ADD, {"line_handle": HANDLE}, block, "ENG", DATE)
        args = repair.bind(repair.REMOVE, {"building_type_id": 12203}, block, "ENG", DATE)
        self.assertEqual(repair.payload("ENG", repair.REMOVE, args),
                         (repair.OPERATION, f"normalPost ENG {DATE} remove 1 12203 - 2 19649 12203"))
        restored = repair.saved_checks(repair.REMOVE, args, matching_save([RAIL]), observed=snapshot([RAIL]))
        self.assertTrue(restored["verified"])
        self.assertFalse(repair.saved_checks(repair.REMOVE, args, matching_save([]), observed=snapshot([]))["verified"])

    def test_saved_hostile_control_and_fake_amount_fail_qualification(self):
        raw = snapshot([RAIL])
        parsed = matching_save([RAIL])
        parsed["states"]["662"]["controller"] = "GER"
        with self.assertRaisesRegex(ValueError, "genuine damaged asset"):
            repair.project(parsed, raw, "ENG")
        raw["mixed"]["snapshot"]["lines"][0]["amount_raw"] = 1
        with self.assertRaisesRegex(ValueError, "exact own damaged building"):
            repair.state(raw, "ENG", DATE)


if __name__ == "__main__":
    unittest.main()
