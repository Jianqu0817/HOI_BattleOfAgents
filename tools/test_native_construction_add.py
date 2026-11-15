"""Offline typed-state build-command guards; no game process is contacted."""
import json
import os
from pathlib import Path
import subprocess
import unittest


HOST = Path(os.environ.get(
    "IRON_CONSTRUCTION_ADD_TEST_HOST",
    Path(__file__).resolve().parents[1] / "runs/full_api_20261112/construction/sol/build_v3b/construction_add_synthetic_host.exe",
))


class NativeConstructionAddTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not HOST.is_file():
            if "IRON_CONSTRUCTION_ADD_TEST_HOST" in os.environ:
                raise AssertionError(f"Explicit IRON_CONSTRUCTION_ADD_TEST_HOST does not exist: {HOST}")
            raise unittest.SkipTest("Construction-add synthetic host not built; run build-construction-add-exp.ps1")

    def run_host(self, *commands):
        result = subprocess.run([str(HOST)], input="\n".join(commands) + "\n", text=True,
                                capture_output=True, check=True)
        return [json.loads(line) for line in result.stdout.splitlines()]

    def test_build_only_reports_typed_ids_without_mutating(self):
        status, built, listed, counts = self.run_host(
            "status",
            "construction_enqueue_state_build ITA 1234 3 2 20013 1",
            "list ITA", "host_counts",
        )
        self.assertFalse(status["ready"])
        self.assertEqual(status["operation"], "native_construction_add_exp_v3")
        self.assertFalse(status["construction_enqueue"])
        self.assertTrue(status["construction_enqueue_build_only"])
        self.assertTrue(built["reference_verified"])
        self.assertTrue(built["constructed_verified"])
        self.assertTrue(built["can_execute"])
        self.assertFalse(built["posted"])
        self.assertFalse(built["effect_verified"])
        self.assertEqual(len(listed["snapshot"]["lines"]), 3)
        self.assertEqual(counts["builds"], 1)
        self.assertEqual(counts["posts"], 0)
        self.assertEqual(counts["last_state"], 2)
        self.assertEqual(counts["last_building"], 20013)

    def test_post_uses_normal_queue_then_requires_full_readback(self):
        built, posted, listed, counts = self.run_host(
            "construction_enqueue_state_build ITA 1234 3 2 20013 1",
            "construction_enqueue_state_post ITA 1234 3 2 20013 1",
            "list ITA", "host_counts",
        )
        self.assertFalse(built["posted"])
        self.assertTrue(posted["posted"])
        self.assertTrue(posted["queue_accepted"])
        self.assertTrue(posted["readback_required"])
        self.assertEqual(len(listed["snapshot"]["lines"]), 4)
        self.assertEqual(counts["posts"], 1)

    def test_stale_date_queue_country_pause_and_invalid_inputs_do_not_build(self):
        wrong_owner, stale_date, stale_count, bad_state, bad_building, bad_count, unpaused, counts = self.run_host(
            "construction_enqueue_state_build GER 1234 3 2 20013 1",
            "construction_enqueue_state_build ITA 1235 3 2 20013 1",
            "construction_enqueue_state_build ITA 1234 2 2 20013 1",
            "construction_enqueue_state_build ITA 1234 3 0 20013 1",
            "construction_enqueue_state_build ITA 1234 3 2 0 1",
            "construction_enqueue_state_build ITA 1234 3 2 20013 2",
            "host_unpause",
            "construction_enqueue_state_post ITA 1234 3 2 20013 1",
            "host_counts",
        )
        self.assertTrue(all(not row["ok"] for row in
                            [wrong_owner, stale_date, stale_count, bad_state, bad_building, bad_count, unpaused]))
        self.assertEqual(counts["builds"], 0)
        self.assertEqual(counts["posts"], 0)


if __name__ == "__main__":
    unittest.main()


