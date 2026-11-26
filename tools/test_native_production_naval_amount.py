from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import native_production_naval_amount as amount

RAW, DATE = 60793804, "1939.12.7.5"
LINE, VARIANT = "0x8900000039", "0x400000046"


def native(count=-1, *, raw=RAW):
    selected = dict(
        line_handle=LINE, variant_handle=VARIANT, priority=0, requested_factories=1, active_factories=1,
        naval=dict(manufacturer_known=True, manufacturer_handle=None, work_raw=300786,
                   unit_cost_raw=7000000, speed_raw=387500, reserved_crew=0, amount=count),
    )
    return dict(ok=True, operation=amount.OPERATION, country="ENG", date_raw=raw,
                paused=True, played=True, queue_count=1, lines=[selected])


def save(count=-1):
    line = dict(id={"id": 137, "type": 57}, equipment_variant_index={"id": 4, "type": 70},
                priority=0, requested_factories=1, active_factories=1, amount=count,
                produced=3.00786, cost=70, deployment={"base": 0})
    stock = {"equipment": [{"id": {"id": 4, "type": 70}, "amount": 51}]}
    return dict(date=DATE, player="ENG", countries={"ENG": {
        "production": {"naval_lines": [line], "equipments": stock},
    }})


class NavalAmountLimitTests(unittest.TestCase):
    def setUp(self):
        workspace = TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.path = Path(workspace.name) / "private.json"

    def block(self, count=-1, *, raw=None):
        saved = save(count)
        raw = native(count) if raw is None else raw
        capabilities = dict(ok=True, ready=True, operation=amount.OPERATION, normal_command_queue=True,
                            naval_amount_set=True, ordinary_no_mio_naval_only=True, one_stock_click=True,
                            unlimited_sentinel=-1, cancel_line=False)
        return dict(capabilities=capabilities, state=amount.project(saved, raw, "ENG"),
                    private_evidence=amount.write_evidence(saved, "ENG", RAW, self.path))

    def test_one_count_keeps_existing_line_exact(self):
        args = amount.bind(amount.SET, {"line_handle": LINE, "amount": 1}, self.block(), "ENG", RAW)
        self.assertEqual(amount.payload("ENG", amount.SET, args, build=True),
                         (amount.OPERATION, f"build ENG {RAW} 1 {LINE} {VARIANT} 0 1 1 300786 7000000 0 -1 1"))
        proof = amount.saved_checks(amount.SET, args, save(1), observed=native(1))
        self.assertTrue(proof["verified"])
        self.assertFalse(proof["ship_completed"])
        self.assertTrue(amount.effect(amount.SET, args, native(1, raw=RAW + 1),
                                      after_clock=True, verified_target=proof["effect"]))
        corrupted = save(1)
        corrupted["countries"]["ENG"]["production"]["naval_lines"][0]["deployment"]["base"] = 5
        self.assertFalse(amount.saved_checks(amount.SET, args, corrupted, observed=native(1))["verified"])

    def test_one_decreases_to_unlimited_not_zero_and_can_increase_to_two(self):
        block = self.block(1)
        choices = amount.collections(block, "ENG", RAW)["native_naval_production_amount_lines"][0]["amount_choices"]
        self.assertEqual(choices, [-1, 2])
        for target in (0, 3, True):
            with self.assertRaisesRegex(ValueError, "one original"):
                amount.bind(amount.SET, {"line_handle": LINE, "amount": target}, block, "ENG", RAW)
        for target in (-1, 2):
            args = amount.bind(amount.SET, {"line_handle": LINE, "amount": target}, block, "ENG", RAW)
            self.assertTrue(amount.saved_checks(amount.SET, args, save(target), observed=native(target))["verified"])

    def test_non_naval_and_mio_are_not_player_choices(self):
        raw = native()
        raw["lines"][0]["naval"]["manufacturer_handle"] = "0x20000004f"
        block = self.block(raw=raw)
        self.assertFalse(amount.collections(block, "ENG", RAW)["native_naval_production_amount_lines"])
        with self.assertRaisesRegex(ValueError, "no-MIO"):
            amount.bind(amount.SET, {"line_handle": LINE, "amount": 1}, block, "ENG", RAW)
        with self.assertRaisesRegex(ValueError, "typed handle"):
            amount.bind(amount.SET, {"line_handle": "0x8900000038", "amount": 1}, block, "ENG", RAW)


if __name__ == "__main__":
    unittest.main()
