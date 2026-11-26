from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import native_province_construction_actions as d
from test_native_province_construction import DATE, DAY, FORT, line, native, save


def status():
    return dict(ok=True, operation=d.OPERATION, ready=True, normal_command_queue=True, province_enqueue=True,
                province_remove=True, building_type_ids=[22404, 22405], enqueue_step=1)


def world():
    return {"date_raw": DATE, "provinces": {"6103": {"controller": "ENG"}, "9458": {"controller": "ENG"},
                                           "6521": {"controller": "GER"}}}


class ProvinceConstructionActionsTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.one = line(99, 0, 1)
        self.two = line(99, 0, 2)
        self.cancel = {"line_handle": self.two["handle"]}
        self.enqueue = {"province_id": 6103, "building_type_id": FORT}

    def block(self, raw, parsed):
        d.project(parsed, raw, "ENG", native_world=world())
        ref = d.write_evidence(parsed, "ENG", DATE, self.root / "base.json", native_world=world())
        return dict(state=raw, private_evidence=ref, enabled=True, capabilities=status())

    def test_target_only_reduce_and_cancel_are_distinct(self):
        raw = native(self.two)
        block = self.block(raw, save(self.two))
        with self.assertRaisesRegex(ValueError, "use cancel"):
            d.bind(d.REDUCE, {**self.cancel, "amount": 2}, block, "ENG", DATE)
        with self.assertRaisesRegex(ValueError, "exact target-only"):
            d.bind(d.CANCEL, {**self.cancel, "amount": 2}, block, "ENG", DATE)
        reduced = d.bind(d.REDUCE, {**self.cancel, "amount": 1}, block, "ENG", DATE)
        cancelled = d.bind(d.CANCEL, self.cancel, block, "ENG", DATE)
        self.assertEqual(d.payload("ENG", d.REDUCE, reduced, build=True), (
            d.OPERATION, f"province_remove_build ENG {DATE} 1 6103 22404 2 1 {self.two['handle']} 2"))
        self.assertEqual(d.payload("ENG", d.CANCEL, cancelled), (
            d.OPERATION, f"province_remove_post ENG {DATE} 1 6103 22404 2 2 {self.two['handle']} 2"))
        self.assertEqual(set(d.resources(d.REDUCE, reduced)), {("construction.queue", None), ("construction.enqueue", None)})

    def test_capture_uses_country_inventory_not_selected_viewport(self):
        parsed = save()
        parsed["player"] = "GER"
        parsed["provinces"]["6521"] = {"buildings": {"bunker": {"level": 9}}}
        block = self.block(native(), parsed)
        ref = d.read_evidence(block["private_evidence"], "ENG", DATE)
        self.assertEqual("GER", d.private_parsed(ref)["player"])
        self.assertNotIn("6521", d.private_parsed(ref)["provinces"])
        d.bind(d.ENQUEUE, self.enqueue, block, "ENG", DATE)
        with self.assertRaisesRegex(ValueError, "frozen own control"):
            d.bind(d.ENQUEUE, {**self.enqueue, "province_id": 6521}, block, "ENG", DATE)
        rows = d.collections(block, "ENG", DATE)
        self.assertEqual([22404, 22405], [r["id"] for r in rows["native_province_construction_types"]])
        self.assertEqual([], rows["native_province_construction_queue"])

    def test_saved_proof_uses_actual_actor_and_same_frozen_province_scope(self):
        base = save()
        base["player"] = "GER"
        block = self.block(native(), base)
        sealed = d.bind(d.ENQUEUE, self.enqueue, block, "ENG", DATE)
        accepted = save(self.one)
        accepted["provinces"]["6521"] = {"buildings": {"bunker": {"level": 9}}}
        ref = d.write_evidence(accepted, "ENG", DATE, self.root / "after.json",
                               baseline_evidence=d.read_evidence(block["private_evidence"], "ENG", DATE))
        after = d.private_parsed(d.read_evidence(ref, "ENG", DATE))
        self.assertNotIn("6521", after["provinces"])
        checks = d.saved_checks(d.ENQUEUE, sealed, after, observed=native(self.one))
        self.assertTrue(checks["verified"])
        wrong = dict(after, player="GER")
        self.assertFalse(d.saved_checks(d.ENQUEUE, sealed, wrong, observed=native(self.one))["verified"])

    def test_native_witness_and_clock_retention_reject_tamper(self):
        block = self.block(native(self.one), save(self.one))
        args = d.bind(d.ENQUEUE, self.enqueue, block, "ENG", DATE)
        observed = native(self.two)
        witness = d.retention_target(d.ENQUEUE, args, observed)
        self.assertEqual(("increased", 2), (witness["effect"], witness["quantity"]))
        later = deepcopy(observed)
        later["date_raw"] += 1
        later["mixed"]["snapshot"]["date_raw"] += 1
        later["railway"]["date_raw"] += 1
        self.assertTrue(d.effect(d.ENQUEUE, args, later, after_clock=True, verified_target=witness))
        self.assertFalse(d.effect(d.ENQUEUE, args, later, after_clock=True, verified_target=dict(witness, effect="appended")))
        self.assertFalse(d.effect(d.ENQUEUE, args, later, after_clock=True, verified_target=dict(witness, quantity=1)))
        self.assertFalse(d.effect(d.ENQUEUE, args, later, after_clock=True, verified_target=dict(witness, province_id=9458)))
