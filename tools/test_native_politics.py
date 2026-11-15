"""Owned synthetic-host checks; never connects to a game process."""
import json
import os
from pathlib import Path
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
HOST = Path(os.environ.get("IRON_POLITICS_TEST_HOST", ROOT / "runs/native-politics-v1/politics_synthetic_host.exe"))

class PoliticsContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not HOST.is_file():
            if 'IRON_POLITICS_TEST_HOST' in os.environ:
                raise AssertionError('Explicit IRON_POLITICS_TEST_HOST host does not exist: ' + str(HOST))
            raise unittest.SkipTest('Native synthetic host not built; run the dedicated Windows native job')

    def run_host(self, *commands):
        p = subprocess.run([str(HOST)], input="\n".join(commands) + "\n", text=True, capture_output=True, check=True)
        return [json.loads(x) for x in p.stdout.splitlines()]

    def test_quote_and_build_are_non_mutating(self):
        quote, build, snap, counts = self.run_host("law_quote ITA partial_economic_mobilisation war_economy", "law_build ITA 1234 partial_economic_mobilisation war_economy 30000000 15000000", "list ITA", "host_counts")
        self.assertTrue(quote["can_execute"])
        self.assertEqual(quote["cost_raw"], 15000000)
        self.assertTrue(build["constructed_verified"])
        self.assertFalse(build["posted"])
        self.assertFalse(build["effect_verified"])
        self.assertEqual(snap["snapshot"]["political_power_raw"], 30000000)
        self.assertEqual(counts, {"builds": 2, "posts": 0})

    def test_post_charges_and_readback_changes_owned_law(self):
        receipt, snap = self.run_host("law_post ITA 1234 partial_economic_mobilisation war_economy 30000000 15000000", "list ITA")
        self.assertTrue(receipt["queue_accepted"])
        self.assertFalse(receipt["effect_verified"])
        self.assertEqual(snap["snapshot"]["political_power_raw"], 15000000)
        laws = {x["id"]: x for x in snap["snapshot"]["laws"]}
        self.assertTrue(laws["war_economy"]["owned"])
        self.assertFalse(laws["partial_economic_mobilisation"]["owned"])

    def test_engine_rejection_never_posts(self):
        rejected, counts = self.run_host("law_post ITA 1234 limited_exports free_trade 30000000 15000000", "host_counts")
        self.assertFalse(rejected["can_execute"])
        self.assertFalse(rejected["posted"])
        self.assertEqual(counts["posts"], 0)

    def test_guards_do_not_construct(self):
        requests = ["law_post GER 1234 partial_economic_mobilisation war_economy 30000000 15000000", "law_post ITA 1235 partial_economic_mobilisation war_economy 30000000 15000000", "law_post ITA 1234 partial_economic_mobilisation war_economy 1 15000000", "law_post ITA 1234 partial_economic_mobilisation war_economy 30000000 1", "law_post ITA 1234 partial_economic_mobilisation free_trade 30000000 15000000", "law_post ITA 1234 war_economy partial_economic_mobilisation 30000000 15000000", "law_post ITA 1234 partial_economic_mobilisation missing 30000000 15000000", "law_post ITA 1234 partial_economic_mobilisation war_economy 30000000 15000000 extra"]
        for command in requests:
            with self.subTest(command=command):
                rejected, counts = self.run_host(command, "host_counts")
                self.assertFalse(rejected["ok"])
                self.assertEqual(counts, {"builds": 0, "posts": 0})

    def test_pause_and_changed_pp_or_cost(self):
        for change in ["host_unpause", "host_pp", "host_cost"]:
            with self.subTest(change=change):
                rejected, counts = self.run_host(change, "law_post ITA 1234 partial_economic_mobilisation war_economy 30000000 15000000", "host_counts")
                self.assertFalse(rejected["ok"])
                self.assertEqual(counts["builds"], 0)

    def test_signed_removal_cost_matches_execution_not_affordability(self):
        quote, receipt, snap = self.run_host("host_removal", "law_quote ITA partial_economic_mobilisation war_economy", "law_post ITA 1234 partial_economic_mobilisation war_economy 30000000 14900000", "list ITA")
        self.assertEqual(quote["cost_raw"], 14900000)
        self.assertEqual(quote["affordability_cost_raw"], 15000000)
        self.assertTrue(receipt["queue_accepted"])
        self.assertEqual(snap["snapshot"]["political_power_raw"], 15100000)

    def test_status_keeps_unverified_modules_closed(self):
        status, = self.run_host("status")
        self.assertEqual(status["live_validated"], os.environ.get("IRON_POLITICS_TEST_VALIDATED_V2") == "1")
        self.assertEqual(status["ready"], status["live_validated"])
        self.assertEqual(status["operation"], "native_politics_v2" if status["live_validated"] else "native_politics_v1")
        self.assertFalse(status["advisors"])
        self.assertFalse(status["decisions"])

if __name__ == "__main__":
    unittest.main()
