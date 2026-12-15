from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import native_factory_conversion as d
from test_native_province_construction import DATE, DAY, native

STATE = 2
COST = 2800
HANDLE = "0x650000003b"


def snapshot(*, queued=False, convert=True, date=DATE):
    row = {"handle": HANDLE, "id": 101, "type": 59, "kind": "building_construction", "priority": 0,
           "amount_raw": 1, "reference": {"location_kind": "state", "location_id": STATE,
                                          "building_type_id": 20002, "slot_id": 0}}
    raw = native(row) if queued else native()
    raw["operation"] = d.OPERATION
    raw["date_raw"] = raw["mixed"]["snapshot"]["date_raw"] = raw["railway"]["date_raw"] = date
    raw["states"] = [dict(state_id=STATE, civilian=5, military=2, civ_to_mil_menu=True, mil_to_civ_menu=True)]
    raw["conversions"] = [
        dict(line_handle=HANDLE, state_id=STATE, destination_type_id=20002, amount=1, cost=COST)
    ] if queued and convert else []
    raw["civ_to_mil_cost"] = COST
    raw["mil_to_civ_cost"] = 8100
    return raw


def save(*, queued=False, convert=True):
    industrial = {name: {"level": level, "partial_health": 0, "healthy_levels": level}
                  for name, level in (("industrial_complex", 5), ("arms_factory", 2))}
    rows = [{"id": {"id": 101, "type": 59}, "priority": 0, "amount": 1, "cost": COST,
             "building": {"template": "arms_factory", "location": STATE},
             "conversion": convert, "created_date": DAY}] if queued else []
    return {"player": "ENG", "date": DAY,
            "states": {str(STATE): {"owner": "ENG", "controller": "ENG", "buildings": industrial}},
            "countries": {"ENG": {"production": {"general_lines": {"building": rows}}}}}


def status():
    return dict(ok=True, operation=d.OPERATION, ready=True, normal_command_queue=True,
                factory_convert=True, factory_convert_cancel=True, one_existing_factory=True, unmodified_click_mode=2)


class FactoryConversionTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)

    def block(self, raw, parsed):
        d.project(parsed, raw, "ENG")
        ref = d.write_evidence(parsed, "ENG", DATE, self.directory / "before.json")
        return {"capabilities": status(), "state": raw, "private_evidence": ref}

    def test_enqueue_binds_existing_source_quote_and_exact_saved_conversion(self):
        block = self.block(snapshot(), save())
        args = d.bind(d.CONVERT, {"state_id": STATE, "direction": "civ_to_mil"}, block, "ENG", DATE)
        self.assertEqual((d.OPERATION, f"build ENG {DATE} 0 2 civ_to_mil 5 2 2800"),
                         d.payload("ENG", d.CONVERT, args, build=True))
        observed = snapshot(queued=True)
        result = d.saved_checks(d.CONVERT, args, save(queued=True), observed=observed)
        self.assertTrue(result["verified"])
        self.assertFalse(result["completed"])
        self.assertTrue(result["after_saved_line"]["row"]["conversion"])
        self.assertFalse(d.saved_checks(d.CONVERT, args, save(queued=True, convert=False), observed=observed)["verified"])
        self.assertFalse(d.effect(d.CONVERT, args, snapshot(queued=True, convert=False)))
        altered = save(queued=True)
        altered["states"]["2"]["buildings"]["industrial_complex"]["level"] = 4
        self.assertFalse(d.saved_checks(d.CONVERT, args, altered, observed=observed)["verified"])

    def test_duplicate_or_opposite_toggle_not_offered_and_cancel_binds_exact_line(self):
        before, matching = snapshot(queued=True), save(queued=True)
        block = self.block(before, matching)
        self.assertFalse(d.collections(block, "ENG", DATE)["native_factory_conversion_choices"])
        with self.assertRaisesRegex(ValueError, "already has a conversion"):
            d.bind(d.CONVERT, {"state_id": STATE, "direction": "mil_to_civ"}, block, "ENG", DATE)
        args = d.bind(d.CANCEL, {"line_handle": HANDLE}, block, "ENG", DATE)
        self.assertEqual((d.OPERATION, f"post_cancel ENG {DATE} 1 2 civ_to_mil 5 2 2800 {HANDLE}"),
                         d.payload("ENG", d.CANCEL, args))
        result = d.saved_checks(d.CANCEL, args, save(), observed=snapshot())
        self.assertTrue(result["verified"])
        witness = result["effect"]
        self.assertTrue(d.effect(d.CANCEL, args, snapshot(date=DATE + 1), after_clock=True, verified_target=witness))
        self.assertFalse(d.effect(d.CANCEL, args, snapshot(queued=True, date=DATE + 1),
                                  after_clock=True, verified_target=witness))

    def test_retained_different_cost_and_foreign_saved_ownership_do_not_qualify(self):
        raw = snapshot()
        block = self.block(raw, save())
        args = d.bind(d.CONVERT, {"state_id": STATE, "direction": "civ_to_mil"}, block, "ENG", DATE)
        observed = snapshot(queued=True)
        target = d.retention_target(d.CONVERT, args, observed)
        later = snapshot(queued=True, date=DATE + 1)
        self.assertTrue(d.effect(d.CONVERT, args, later, after_clock=True, verified_target=target))
        later["conversions"][0]["cost"] += 1
        self.assertFalse(d.effect(d.CONVERT, args, later, after_clock=True, verified_target=target))
        foreign = deepcopy(save())
        foreign["states"]["2"]["controller"] = "GER"
        with self.assertRaisesRegex(ValueError, "own built"):
            d.project(foreign, raw, "ENG")
