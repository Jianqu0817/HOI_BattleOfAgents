"""Offline tests for the experimental Windows construction-queue backend."""
import json
import os
from pathlib import Path
import subprocess
import unittest


HOST = Path(os.environ.get(
    "IRON_CONSTRUCTION_TEST_HOST",
    Path(__file__).resolve().parents[1] / "runs/full_api_20261112/construction/out_v1/construction_synthetic_host.exe",
))


class NativeConstructionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not HOST.is_file():
            if "IRON_CONSTRUCTION_TEST_HOST" in os.environ:
                raise AssertionError(f"Explicit IRON_CONSTRUCTION_TEST_HOST does not exist: {HOST}")
            raise unittest.SkipTest("Native synthetic host not built; run build-construction-exp.ps1")

    def run_host(self, *commands):
        result = subprocess.run(
            [str(HOST)], input="\n".join(commands) + "\n", text=True,
            capture_output=True, check=True,
        )
        return [json.loads(line) for line in result.stdout.splitlines()]

    def test_status_and_complete_read_only_queue(self):
        status, listed = self.run_host("status", "list GER")
        if status["operation"] == "native_construction_v2":
            self.assertTrue(status["ready"])
            self.assertTrue(status["abi_ready"])
            self.assertTrue(status["live_validated"])
        else:
            self.assertFalse(status["ready"])
            self.assertTrue(status["experimental"])
        self.assertTrue(status["normal_command_queue"])
        self.assertTrue(status["queue_read"])
        self.assertFalse(status["construction_enqueue"])
        self.assertEqual(
            [line["kind"] for line in listed["snapshot"]["lines"]],
            ["building_construction", "ship_refit", "railway_construction"],
        )
        self.assertEqual(
            [line["handle"] for line in listed["snapshot"]["lines"]],
            ["0x100000038", "0x200000039", "0x30000003a"],
        )
        self.assertEqual(listed["snapshot"]["lines"][0]["amount_raw"], 3)
        self.assertIsNone(listed["snapshot"]["lines"][1]["amount_raw"])

    def test_remove_build_is_read_only_and_uses_full_handle(self):
        built, listed, counts = self.run_host(
            "construction_remove_build GER 1234 0x100000038 3 1",
            "list GER", "host_counts",
        )
        self.assertTrue(built["constructed_verified"])
        self.assertTrue(built["can_execute"])
        self.assertFalse(built["posted"])
        self.assertFalse(built["effect_verified"])
        self.assertTrue(built["readback_required"])
        self.assertEqual(listed["snapshot"]["lines"][0]["amount_raw"], 3)
        self.assertEqual(counts["builds"], 1)
        self.assertEqual(counts["posts"], 0)
        self.assertEqual(counts["last_handle"], "0x100000038")
        self.assertEqual(counts["last_action"], "remove")

    def test_priority_post_changes_only_through_queue_and_readback(self):
        built, posted, listed, counts = self.run_host(
            "construction_priority_build GER 1234 0x30000003a 2 0",
            "construction_priority_post GER 1234 0x30000003a 2 0",
            "list GER", "host_counts",
        )
        self.assertFalse(built["posted"])
        self.assertTrue(posted["posted"])
        self.assertTrue(posted["queue_accepted"])
        self.assertFalse(posted["effect_verified"])
        self.assertEqual(
            [line["handle"] for line in listed["snapshot"]["lines"]],
            ["0x30000003a", "0x100000038", "0x200000039"],
        )
        self.assertEqual([line["priority"] for line in listed["snapshot"]["lines"]], [0, 1, 2])
        self.assertEqual(counts["posts"], 1)
        self.assertEqual(counts["last_value"], 0)

    def test_remove_reduces_then_cancels_using_normal_command(self):
        reduced, after_reduce, cancelled, after_cancel = self.run_host(
            "construction_remove_post GER 1234 0x100000038 3 1",
            "list GER",
            "construction_remove_post GER 1234 0x100000038 2 2",
            "list GER",
        )
        self.assertTrue(reduced["queue_accepted"])
        self.assertEqual(after_reduce["snapshot"]["lines"][0]["amount_raw"], 2)
        self.assertTrue(cancelled["queue_accepted"])
        self.assertNotIn("0x100000038", [line["handle"] for line in after_cancel["snapshot"]["lines"]])

    def test_stale_wrong_owner_wrong_type_and_range_guards_do_not_construct(self):
        wrong_owner, stale_date, stale_amount, too_many, zero, wrong_type, wrong_handle, counts = self.run_host(
            "construction_remove_post ITA 1234 0x100000038 3 1",
            "construction_remove_post GER 1235 0x100000038 3 1",
            "construction_remove_post GER 1234 0x100000038 2 1",
            "construction_remove_post GER 1234 0x100000038 3 4",
            "construction_remove_post GER 1234 0x100000038 3 0",
            "construction_remove_post GER 1234 0x200000039 1 1",
            "construction_remove_post GER 1234 0x900000038 3 1",
            "host_counts",
        )
        self.assertTrue(all(not result["ok"] for result in
                            [wrong_owner, stale_date, stale_amount, too_many, zero, wrong_type, wrong_handle]))
        self.assertEqual(counts["builds"], 0)
        self.assertEqual(counts["posts"], 0)

    def test_priority_and_pause_guards(self):
        stale, out_of_range, unpaused, counts = self.run_host(
            "construction_priority_post GER 1234 0x30000003a 1 0",
            "construction_priority_post GER 1234 0x30000003a 2 3",
            "host_unpause",
            "construction_priority_post GER 1234 0x30000003a 2 0",
            "host_counts",
        )
        self.assertFalse(stale["ok"])
        self.assertFalse(out_of_range["ok"])
        self.assertFalse(unpaused["ok"])
        self.assertEqual(counts["builds"], 0)

    def test_unknown_queue_member_rejects_the_whole_snapshot(self):
        result = self.run_host("host_unknown", "list GER")[0]
        self.assertFalse(result["ok"])
        self.assertIn("complete owned construction queue unavailable", result["error"])


if __name__ == "__main__":
    unittest.main()
