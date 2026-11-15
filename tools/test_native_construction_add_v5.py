"""Formal v5 wire tests over the actual sidecar and original-PE fake-image host."""
import json
import os
from pathlib import Path
import subprocess
import unittest


HOST = Path(os.environ.get(
    "IRON_CONSTRUCTION_ADD_V5_TEST_HOST",
    Path(__file__).resolve().parents[1]
    / "runs/full_api_20261112/construction/sol/v5_test_build/construction_add_v5_test_host.exe",
))


def target_amount(response, state=2, building=20013):
    return sum(line["amount_raw"] for line in response["snapshot"]["lines"]
               if line["reference"] is not None
               and line["reference"] == {"location_id": state, "building_type_id": building,
                                         "slot_id": 0, "location_kind": "state"})


class NativeConstructionAddV5Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not HOST.is_file():
            if "IRON_CONSTRUCTION_ADD_V5_TEST_HOST" in os.environ:
                raise AssertionError(f"Explicit IRON_CONSTRUCTION_ADD_V5_TEST_HOST does not exist: {HOST}")
            raise unittest.SkipTest("Formal v5 host not built; run build-construction-add.ps1")

    def run_host(self, *commands):
        result = subprocess.run([str(HOST)], input="\n".join(commands) + "\n", text=True, encoding="utf-8",
                                capture_output=True, check=True)
        return [json.loads(line) for line in result.stdout.splitlines()]

    def test_formal_status_catalog_and_complete_native_targets(self):
        status, catalog, targets = self.run_host("status", "building_catalog", "line_targets ITA")
        self.assertEqual(status["operation"], "native_construction_add_v5")
        for name in ("ready", "abi_ready", "live_validated", "normal_command_queue", "construction_enqueue"):
            self.assertTrue(status[name], name)
        for name in ("experimental", "province_enqueue", "railway_enqueue", "multi_level_enqueue"):
            self.assertFalse(status[name], name)
        self.assertTrue(catalog["ready"])
        self.assertTrue(targets["targets_complete"])
        self.assertEqual(targets["snapshot"]["queue_count"], 3)
        self.assertEqual(len(targets["snapshot"]["lines"]), 3)
        self.assertEqual({line["kind"] for line in targets["snapshot"]["lines"]},
                         {"building_construction", "ship_refit", "railway_construction"})
        self.assertEqual(target_amount(targets, state=3), 3)
        self.assertEqual(target_amount(targets), 0)
        self.assertTrue(all(line["reference"] is None for line in targets["snapshot"]["lines"]
                            if line["kind"] != "building_construction"))

    def test_build_then_new_line_and_same_count_merge_have_true_target_readback(self):
        built, before, posted, created, merged, after, counts = self.run_host(
            "construction_enqueue_state_build ITA 60793789 3 0 2 20013 1",
            "line_targets ITA",
            "construction_enqueue_state_post ITA 60793789 3 0 2 20013 1",
            "line_targets ITA",
            "construction_enqueue_state_post ITA 60793789 4 1 2 20013 1",
            "line_targets ITA", "host_counts",
        )
        self.assertTrue(built["ok"])
        self.assertFalse(built["posted"])
        self.assertEqual(built["reference"], {"state_id": 2, "building_type_id": 20013, "slot_id": 0})
        self.assertEqual(before["snapshot"]["queue_count"], 3)
        self.assertEqual(target_amount(before), 0)
        self.assertTrue(posted["queue_accepted"])
        self.assertEqual(created["snapshot"]["queue_count"], 4)
        self.assertEqual(target_amount(created), 1)
        self.assertTrue(merged["queue_accepted"])
        self.assertEqual(after["snapshot"]["queue_count"], 4)
        self.assertEqual(target_amount(after), 2)
        self.assertEqual(counts["posts"], 2)
        self.assertEqual(counts["allocations"], 3)

    def test_old_target_quote_and_old_wire_never_repost(self):
        first, merge, stale_build, stale_post, old_wire, after, counts = self.run_host(
            "construction_enqueue_state_post ITA 60793789 3 0 2 20013 1",
            "construction_enqueue_state_post ITA 60793789 4 1 2 20013 1",
            "construction_enqueue_state_build ITA 60793789 4 1 2 20013 1",
            "construction_enqueue_state_post ITA 60793789 4 1 2 20013 1",
            "construction_enqueue_state_post ITA 60793789 4 2 20013 1",
            "line_targets ITA", "host_counts",
        )
        self.assertTrue(first["queue_accepted"])
        self.assertTrue(merge["queue_accepted"])
        for stale in (stale_build, stale_post):
            self.assertFalse(stale["ok"])
            self.assertFalse(stale["posted"])
            self.assertIn("target construction amount changed", stale["error"])
        self.assertFalse(old_wire["ok"])
        self.assertIn("invalid construction-add payload", old_wire["error"])
        self.assertEqual(after["snapshot"]["queue_count"], 4)
        self.assertEqual(target_amount(after), 2)
        self.assertEqual(counts["posts"], 2)
        self.assertEqual(counts["allocations"], 2)


if __name__ == "__main__":
    unittest.main()


