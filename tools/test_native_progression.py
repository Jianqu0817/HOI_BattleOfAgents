"""Offline tests for the continuous-focus wrapper and the stateful core host."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import unittest

from native_progression import NativeProgression, OPERATION_V3, OPERATION_V4


ROOT = Path(__file__).resolve().parents[1]
NATIVE_VARIANT = os.environ.get("IRON_PROGRESSION_TEST_VARIANT", "v3")
if NATIVE_VARIANT not in {"v3", "v4"}:
    raise ValueError("IRON_PROGRESSION_TEST_VARIANT must be v3 or v4")
EXPECTED_OPERATION = {"v3": OPERATION_V3, "v4": OPERATION_V4}[NATIVE_VARIANT]
HOST = Path(os.environ.get(
    "IRON_PROGRESSION_TEST_HOST",
    ROOT / f"runs/full_api_20261112/progression_exp_{NATIVE_VARIANT}/out/progression_{NATIVE_VARIANT}_synthetic_host.exe",
))


class FakeGame:
    def __init__(self):
        self.calls = []

    def call(self, operation, payload, *, request_id):
        self.calls.append((operation, payload, request_id))
        return {"operation": operation, "payload": payload, "request_id": request_id}


class NativeProgressionWrapperTests(unittest.TestCase):
    def setUp(self):
        self.game = FakeGame()
        self.api = NativeProgression(self.game)

    def test_protocol_payloads_use_one_explicit_operation(self):
        self.api.status(request_id="status.1")
        self.api.inspect("ITA", request_id="inspect.1")
        self.api.set_continuous_focus(
            "ITA", 60793790, "ITA_regular", "-", 1200000,
            "continuous_air_production", request_id="set.build")
        self.api.set_continuous_focus(
            "ITA", 60793790, "ITA_regular", "-", 1200000,
            "continuous_air_production", request_id="set.post", post=True)
        self.api.drop_continuous_focus(
            "ITA", 60793790, "-", "continuous_air_production", 1200000,
            request_id="drop.build")
        self.api.drop_continuous_focus(
            "ITA", 60793790, "-", "continuous_air_production", 1200000,
            request_id="drop.post", post=True)
        self.assertEqual(
            self.game.calls,
            [
                ("native_progression_exp_v2", "status", "status.1"),
                ("native_progression_exp_v2", "inspect ITA", "inspect.1"),
                ("native_progression_exp_v2",
                 "set_build 60793790 ITA ITA_regular - 1200000 continuous_air_production", "set.build"),
                ("native_progression_exp_v2",
                 "set_post 60793790 ITA ITA_regular - 1200000 continuous_air_production", "set.post"),
                ("native_progression_exp_v2",
                 "drop_build 60793790 ITA - continuous_air_production 1200000", "drop.build"),
                ("native_progression_exp_v2",
                 "drop_post 60793790 ITA - continuous_air_production 1200000", "drop.post"),
            ],
        )

    def test_validation_fails_before_native_call(self):
        cases = [
            lambda: self.api.inspect("ita", request_id="bad.1"),
            lambda: self.api.inspect("ITA", request_id="bad request"),
            lambda: self.api.set_continuous_focus(
                "ITA", True, "-", "-", 1, "target", request_id="bad.2"),
            lambda: self.api.set_continuous_focus(
                "ITA", 1, "-", "-", 1, "bad id/with space", request_id="bad.3"),
            lambda: self.api.set_continuous_focus(
                "ITA", 1, "-", "-", 1, "target", request_id="bad.4", post=1),
            lambda: self.api.drop_continuous_focus(
                "ITA", 1, "-", "-", 1 << 70, request_id="bad.5"),
        ]
        for call in cases:
            with self.subTest(call=call):
                with self.assertRaises(ValueError):
                    call()
        self.assertEqual(self.game.calls, [])

    def test_v3_and_v4_are_explicit_opt_ins_and_keep_v2_default(self):
        self.api.status(request_id="status.v2")
        v3 = NativeProgression(self.game, operation=OPERATION_V3)
        v3.status(request_id="status.v3")
        v4 = NativeProgression(self.game, operation=OPERATION_V4)
        v4.status(request_id="status.v4")
        self.assertEqual(self.game.calls, [
            ("native_progression_exp_v2", "status", "status.v2"),
            ("native_progression_v3", "status", "status.v3"),
            ("native_progression_v4", "status", "status.v4"),
        ])


class ProgressionSyntheticHostTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not HOST.is_file():
            if "IRON_PROGRESSION_TEST_HOST" in os.environ:
                raise AssertionError(f"Explicit IRON_PROGRESSION_TEST_HOST does not exist: {HOST}")
            raise unittest.SkipTest("Synthetic host not built; run build-progression-exp.ps1")

    def run_host(self, *commands):
        result = subprocess.run(
            [str(HOST)], input="\n".join(commands) + "\n", text=True,
            capture_output=True, check=True,
        )
        return [json.loads(line) for line in result.stdout.splitlines()]

    def test_inspect_and_build_do_not_mutate_state(self):
        status, inspect, built, counts = self.run_host(
            "status", "inspect ITA",
            "set_build 60793790 ITA ITA_regular_focus - 60793790 continuous_air_production",
            "host_counts")
        self.assertEqual(status["operation"], EXPECTED_OPERATION)
        self.assertEqual(status["ready"], NATIVE_VARIANT == "v4")
        self.assertEqual(status["live_validated"], NATIVE_VARIANT == "v4")
        if NATIVE_VARIANT == "v4":
            self.assertFalse(status["experimental"])
            self.assertTrue(status["abi_ready"])
            self.assertTrue(status["normal_command_queue"])
            self.assertTrue(status["continuous_focus_set"])
            self.assertTrue(status["continuous_focus_drop"])
            self.assertEqual(status["daily_cost_semantics"], "native_definition_base_daily_fee")
        self.assertEqual(status["daily_cost_field"], "native_object_plus_0x358")
        self.assertEqual(status["daily_cost_scale"], 100000)
        self.assertEqual(inspect["state"]["continuous_focus_count"], 4)
        focuses = {row["id"]: row for row in inspect["state"]["continuous_focuses"]}
        self.assertEqual(focuses["continuous_air_production"]["daily_cost_raw"], 100000)
        self.assertEqual(focuses["continuous_air_production"]["daily_cost_scale"], 100000)
        self.assertTrue(focuses["continuous_air_production"]["available"])
        self.assertTrue(focuses["continuous_air_production"]["enabled"])
        self.assertTrue(focuses["continuous_air_production"]["can_execute"])
        self.assertTrue(focuses["continuous_tech_share"]["palette_matches"])
        self.assertFalse(focuses["continuous_tech_share"]["available"])
        self.assertFalse(focuses["continuous_tech_share"]["can_execute"])
        self.assertFalse(focuses["foreign_continuous_focus"]["palette_matches"])
        self.assertFalse(focuses["foreign_continuous_focus"]["can_execute"])
        self.assertFalse(focuses["continuous_disabled"]["enabled"])
        self.assertFalse(focuses["continuous_disabled"]["can_execute"])
        self.assertTrue(built["constructed_verified"])
        self.assertTrue(built["can_execute"])
        self.assertFalse(built["posted"])
        self.assertFalse(built["effect_verified"])
        self.assertEqual(counts["parses"], 2)
        self.assertEqual(counts["lookups"], 2)
        self.assertEqual(counts["allocations"], 5)
        self.assertEqual(counts["destructions"], 5)
        self.assertEqual(counts["set_constructors"], 5)
        self.assertEqual(counts["set_can_calls"], 5)
        self.assertEqual(counts["trigger_evaluations"], 8)
        self.assertEqual(counts["scope_constructions"], 1)
        self.assertEqual(counts["scope_destructions"], 1)
        self.assertEqual(counts["posts"], 0)
        self.assertEqual(counts["current_regular_focus_id"], "ITA_regular_focus")
        self.assertEqual(counts["current_continuous_focus_id"], "-")

    def test_post_uses_queue_and_requires_independent_readback(self):
        posted, readback, counts = self.run_host(
            "set_post 60793790 ITA ITA_regular_focus - 60793790 continuous_air_production",
            "inspect ITA",
            "host_counts")
        self.assertTrue(posted["posted"])
        self.assertTrue(posted["queue_accepted"])
        self.assertFalse(posted["effect_verified"])
        self.assertTrue(posted["readback_required"])
        self.assertIsNone(posted["cost_raw"])
        self.assertEqual(readback["state"]["continuous_focus_id"], "continuous_air_production")
        self.assertIsNone(readback["state"]["regular_focus_id"])
        self.assertEqual(counts["current_regular_focus_id"], "-")
        self.assertEqual(counts["current_continuous_focus_id"], "continuous_air_production")
        self.assertEqual(counts["posts"], 1)
        self.assertEqual(counts["allocations"], 5)
        self.assertEqual(counts["destructions"], 5)
        self.assertEqual(counts["set_can_calls"], 5)

    def test_stale_unknown_engine_rejection_and_queue_rejection_are_retained(self):
        stale, unknown, foreign, available_reject, engine_reject, queue_reject, counts = self.run_host(
            "set_post 60793789 ITA ITA_regular_focus - 60793790 continuous_air_production",
            "set_post 60793790 ITA ITA_regular_focus - 60793790 absent_focus",
            "set_build 60793790 ITA ITA_regular_focus - 60793790 foreign_continuous_focus",
            "set_build 60793790 ITA ITA_regular_focus - 60793790 continuous_tech_share",
            "host_can_reject",
            "set_post 60793790 ITA ITA_regular_focus - 60793790 continuous_air_production",
            "host_can_accept",
            "host_queue_reject",
            "set_post 60793790 ITA ITA_regular_focus - 60793790 continuous_air_production",
            "host_counts")
        self.assertFalse(stale["ok"])
        self.assertFalse(unknown["ok"])
        self.assertFalse(foreign["can_execute"])
        self.assertTrue(available_reject["target"]["palette_matches"])
        self.assertFalse(available_reject["can_execute"])
        self.assertFalse(engine_reject["can_execute"])
        self.assertFalse(engine_reject["posted"])
        self.assertTrue(queue_reject["posted"])
        self.assertFalse(queue_reject["queue_accepted"])
        self.assertFalse(queue_reject["ok"])
        self.assertEqual(counts["allocations"], 4)
        self.assertEqual(counts["destructions"], 4)
        self.assertEqual(counts["posts"], 1)
        self.assertEqual(counts["current_regular_focus_id"], "ITA_regular_focus")
        self.assertEqual(counts["current_continuous_focus_id"], "-")

    def test_drop_uses_real_constructor_can_execute_and_post_paths(self):
        set_post, after_set, drop_post, after_drop, no_focus, counts = self.run_host(
            "set_post 60793790 ITA ITA_regular_focus - 60793790 continuous_air_production",
            "inspect ITA",
            "drop_post 60793790 ITA - continuous_air_production 60793790",
            "inspect ITA",
            "drop_post 60793790 ITA - - 60793790",
            "host_counts")
        self.assertEqual(set_post["action"], "set_post")
        self.assertTrue(set_post["queue_accepted"])
        self.assertEqual(drop_post["action"], "drop_post")
        self.assertTrue(drop_post["queue_accepted"])
        self.assertEqual(after_set["state"]["continuous_focus_id"], "continuous_air_production")
        self.assertIsNone(after_set["state"]["regular_focus_id"])
        self.assertIsNone(after_drop["state"]["continuous_focus_id"])
        self.assertFalse(no_focus["ok"])
        self.assertEqual(counts["drop_constructors"], 1)
        self.assertEqual(counts["drop_can_calls"], 1)
        self.assertEqual(counts["posts"], 2)
        self.assertEqual(counts["last_posted_action"], "drop")
        self.assertEqual(counts["current_continuous_focus_id"], "-")
        self.assertEqual(counts["allocations"], 10)
        self.assertEqual(counts["destructions"], 10)

    def test_recheck_after_frozen_read_blocks_constructor_on_pp_race(self):
        result, counts = self.run_host(
            "host_pp_race",
            "set_post 60793790 ITA ITA_regular_focus - 60793790 continuous_air_production",
            "host_counts")
        self.assertFalse(result["ok"])
        self.assertIn("command construction failed", result["error"])
        self.assertEqual(counts["parses"], 2)
        self.assertEqual(counts["allocations"], 0)
        self.assertEqual(counts["posts"], 0)


if __name__ == "__main__":
    unittest.main()
