from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import native_production_equipment_conversion as conversion

DAY, DATE = "1939.12.7.2", 60793801
LINE, MODEL, SOURCE = "0x1b500000038", "0x15be00000046", "0x52c00000046"


def native(*, enabled=False, source=True, date=DATE):
    sources = [{"variant_handle": SOURCE, "definition": "light_plane", "stock_raw": 7200000}] if source else []
    row = dict(line_handle=LINE, variant_handle=MODEL, manufacturer_handle=None, definition="light_plane",
               priority=0, requested_factories=1, active_factories=1, work_raw=1345350,
               type_supports_conversion=True, converting=enabled, sources=sources)
    return dict(ok=True, operation=conversion.OPERATION, date_raw=date, country="GER", paused=True, played=True,
                stockpile_menu_unlocked=True, queue_count=1, lines=[row])


def normal(*, enabled=False):
    row = dict(id=dict(id=437, type=56), priority=0, active_factories=1, requested_factories=1, produced=13.4535,
               equipment_variant_index=dict(id=5566, type=70), speed=5.44888, resources={"__items__": ["rubber"]})
    if enabled:
        row.update(is_converting=True, non_conversion_speed=5.44888, speed=7.49221, resources={"__items__": []})
    stock = {"equipment": [{"id": {"id": 1324, "type": 70}, "amount": 72}]}
    return dict(date=DAY, player="GER", countries={"GER": {"production": {"military_lines": row, "equipments": stock}}})


class StockpileConversionTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "private.json"

    def block(self, raw, saved):
        capabilities = dict(ok=True, ready=True, operation=conversion.OPERATION, stock_scale=100000,
                            normal_command_queue=True, equipment_conversion_toggle=True, military_no_mio_only=True,
                            ordered_original_stock_sources=True, stockpile_menu_unlocked=True)
        return dict(capabilities=capabilities, state=conversion.project(saved, raw, "GER"),
                    private_evidence=conversion.write_evidence(saved, "GER", DATE, self.path))

    def test_enable_freezes_original_stock_and_proves_recipe_change_without_consuming_it(self):
        block = self.block(native(), normal())
        args = conversion.bind(conversion.SET, {"line_handle": LINE, "enabled": True}, block, "GER", DATE)
        self.assertEqual(conversion.payload("GER", conversion.SET, args, build=True),
                         (conversion.OPERATION, f"build GER {DATE} 1 {LINE} {MODEL} 0 1 1 0 1 {SOURCE} 7200000"))
        proof = conversion.saved_checks(conversion.SET, args, normal(enabled=True), observed=native(enabled=True))
        self.assertTrue(proof["verified"])
        self.assertFalse(proof["conversion_completed"])
        self.assertTrue(proof["after_recipe"]["is_converting"])
        self.assertEqual(proof["effect"]["first_source"]["stock_raw"], 7200000)

        damaged = normal(enabled=True)
        damaged["countries"]["GER"]["production"]["equipments"]["equipment"][0]["amount"] -= 1
        self.assertFalse(conversion.saved_checks(conversion.SET, args, damaged, observed=native(enabled=True))["verified"])
        no_mode = normal()
        self.assertFalse(conversion.saved_checks(conversion.SET, args, no_mode, observed=native(enabled=True))["verified"])
        later = native(enabled=True, source=False, date=DATE + 1)
        self.assertTrue(conversion.effect(conversion.SET, args, later, after_clock=True, verified_target=proof["effect"]))

    def test_disable_is_not_blocked_by_an_empty_menu(self):
        block = self.block(native(enabled=True, source=False), normal(enabled=True))
        args = conversion.bind(conversion.SET, {"line_handle": LINE, "enabled": False}, block, "GER", DATE)
        self.assertEqual(conversion.payload("GER", conversion.SET, args),
                         (conversion.OPERATION, f"normalPost GER {DATE} 1 {LINE} {MODEL} 0 1 1 1 0 - 0"))
        result = conversion.saved_checks(conversion.SET, args, normal(), observed=native(source=False))
        self.assertTrue(result["verified"])

    def test_source_is_not_user_supplied_and_empty_menu_refuses_enable(self):
        block = self.block(native(source=False), normal())
        query = conversion.collections(block, "GER", DATE)
        self.assertFalse(query["native_production_equipment_conversion_lines"])
        with self.assertRaisesRegex(ValueError, "no convertible source"):
            conversion.bind(conversion.SET, {"line_handle": LINE, "enabled": True}, block, "GER", DATE)
        with self.assertRaisesRegex(ValueError, "target-only"):
            conversion.bind(conversion.SET, {"line_handle": LINE, "enabled": True, "source": SOURCE}, block, "GER", DATE)
        locked = deepcopy(block["capabilities"])
        locked["stockpile_menu_unlocked"] = False
        self.assertFalse(conversion.ready(locked))


if __name__ == "__main__":
    unittest.main()
