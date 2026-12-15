from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import native_production_naval_deployment as deployment

RAW, DATE = 60793805, "1939.12.7.6"
LINE, MODEL = "0x39f00000039", "0x13c100000046"
OLD, NEW = 241, 6389


def native(port=OLD, *, date=RAW):
    naval = dict(manufacturer_known=True, manufacturer_handle=None, work_raw=101200000,
                 unit_cost_raw=137425000, speed_raw=2800000, reserved_crew=300, amount=1,
                 base_province=port, formation_target=False)
    line = dict(line_handle=LINE, variant_handle=MODEL, priority=0,
                requested_factories=7, active_factories=7, naval=naval)
    return dict(ok=True, operation=deployment.OPERATION, country="GER", date_raw=date, paused=True,
                played=True, queue_count=1, ports=[OLD, NEW], lines=[line])


def normal(port=OLD):
    line = dict(id={"id": 927, "type": 57}, equipment_variant_index={"id": 5057, "type": 70},
                priority=0, active_factories=7, requested_factories=7, amount=1, produced=1012,
                cost=1374.25, reserved_manpower=300, deployment={"base": port})
    ship = {"id": {"id": 53, "type": 51}}
    fleet = {"id": {"id": 7, "type": 63},
             "task_force": {"id": {"id": 11, "type": 69}, "ship": ship}}
    port_data = {"buildings": {"naval_base": {"level": 8, "healthy_levels": 8}}}
    return dict(date=DATE, player="GER", provinces={str(OLD): deepcopy(port_data), str(NEW): deepcopy(port_data)},
                countries={"GER": {"production": {"naval_lines": line}, "units": {"fleet": fleet}}})


def world():
    return dict(date_raw=RAW, provinces={str(OLD): {"controller": "GER"}, str(NEW): {"controller": "GER"}})


class NavalDeploymentTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "private.json"

    def block(self, port=OLD):
        parsed, raw = normal(port), native(port)
        status = dict(ok=True, ready=True, operation=deployment.OPERATION, normal_command_queue=True,
                      naval_deployment_port=True, ordinary_no_mio_naval_only=True, own_ports_only=True,
                      automatic_reset=False)
        raw = deployment.project(parsed, raw, "GER", native_world=world())
        path = self.path.with_name(f"private-{port}.json")
        return dict(state=raw, capabilities=status,
                    private_evidence=deployment.write_evidence(parsed, "GER", RAW, path, native_world=world()))

    def test_existing_port_changes_with_no_ship_deployed(self):
        block = self.block()
        args = deployment.bind(deployment.PORT, {"line_handle": LINE, "province_id": NEW}, block, "GER", RAW)
        self.assertEqual(deployment.payload("GER", deployment.PORT, args, build=True),
                         (deployment.OPERATION, f"build GER {RAW} 1 {LINE} {MODEL} 0 101200000 300 {OLD} {NEW}"))
        checked = deployment.saved_checks(deployment.PORT, args, normal(NEW), observed=native(NEW))
        self.assertTrue(checked["verified"])
        self.assertFalse(checked["ship_deployed"])
        self.assertTrue(deployment.effect(deployment.PORT, args, native(NEW, date=RAW + 1),
                                          after_clock=True, verified_target=checked["effect"]))

        changed = normal(NEW)
        changed["countries"]["GER"]["units"]["fleet"]["task_force"]["ship"]["id"]["id"] += 1
        self.assertFalse(deployment.saved_checks(deployment.PORT, args, changed, observed=native(NEW))["verified"])

    def test_no_auto_or_foreign_option(self):
        block = self.block()
        for pid in (0, 777, OLD):
            with self.assertRaisesRegex(ValueError, "different own port"):
                deployment.bind(deployment.PORT, {"line_handle": LINE, "province_id": pid}, block, "GER", RAW)
        auto = self.block(port=0)
        self.assertFalse(deployment.collections(auto, "GER", RAW)["native_naval_deployment_lines"])
        with self.assertRaisesRegex(ValueError, "already assigned"):
            deployment.bind(deployment.PORT, {"line_handle": LINE, "province_id": NEW}, auto, "GER", RAW)

    def test_private_effect_evidence_uses_only_the_original_control_scope(self):
        block = self.block()
        bound = deployment.bind(deployment.PORT, {"line_handle": LINE, "province_id": NEW}, block, "GER", RAW)
        before = deployment.read_evidence(block["private_evidence"], "GER", RAW)
        parsed = normal(NEW)
        parsed["provinces"]["999"] = deepcopy(parsed["provinces"][str(NEW)])
        ref = deployment.write_evidence(parsed, "GER", RAW, self.path.with_name("effect.json"),
                                        baseline_evidence=before)
        after = deployment.private_parsed(deployment.read_evidence(ref, "GER", RAW))
        self.assertNotIn("999", after["provinces"])
        self.assertTrue(deployment.saved_checks(deployment.PORT, bound, after, observed=native(NEW))["verified"])


if __name__ == "__main__":
    unittest.main()
