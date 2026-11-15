"""Offline tests for the strict lifecycle wrapper and included sidecar host."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import unittest

from native_production_lifecycle import (
    NativeProductionLifecycle, OPERATION, OPERATION_V2, OPERATION_V3,
    OPERATION_V4, OPERATION_V5, OPERATION_V6, OPERATION_V7, OPERATION_V8,
)


ROOT = Path(__file__).resolve().parents[1]
HOST = Path(os.environ.get(
    "IRON_PRODUCTION_LIFECYCLE_TEST_HOST",
    ROOT / "runs/full_api_20261112/production_lifecycle/exp_v3_delivery/out/production_lifecycle_sidecar_host_v3.exe",
))
HOST_V4 = Path(os.environ.get(
    "IRON_PRODUCTION_LIFECYCLE_TEST_HOST_V4",
    ROOT / "runs/full_api_20261112/production_lifecycle/exp_v4_delivery/out/production_lifecycle_sidecar_host_v4.exe",
))
HOST_V5 = Path(os.environ.get(
    "IRON_PRODUCTION_LIFECYCLE_TEST_HOST_V5",
    ROOT / "runs/full_api_20261112/production_lifecycle/exp_v5_delivery/out/production_lifecycle_sidecar_host_v5.exe",
))
HOST_V6 = Path(os.environ.get(
    "IRON_PRODUCTION_LIFECYCLE_TEST_HOST_V6",
    ROOT / "runs/full_api_20261112/production_lifecycle/exp_v6_delivery_r4/out/production_lifecycle_sidecar_host_v6.exe",
))

HOST_V7 = Path(os.environ.get(
    "IRON_PRODUCTION_LIFECYCLE_TEST_HOST_V7",
    ROOT / "runs/full_api_20261112/production_lifecycle/exp_v7_delivery/out/production_lifecycle_sidecar_host_v7.exe",
))


class FakeGame:
    def __init__(self):
        self.calls = []

    def call(self, operation, payload, *, request_id):
        self.calls.append((operation, payload, request_id))
        return {"operation": operation, "payload": payload, "request_id": request_id}


class ProductionLifecycleWrapperTests(unittest.TestCase):
    def setUp(self):
        self.game = FakeGame()
        self.api = NativeProductionLifecycle(self.game)

    def test_requests_are_typed_journaled_and_build_only_by_default(self):
        self.api.status(request_id="status.1")
        self.api.inspect("ITA", request_id="inspect.1")
        self.api.observed_models("ITA", request_id="models.1")
        self.api.add_line("ITA", 60793794, 3, "0x68e000000046", request_id="add.build")
        self.api.add_line("ITA", 60793794, 3, "0x68e000000046", request_id="add.post", post=True)
        self.api.set_model("ITA", 60793794, "0xa100000038", 0, 3,
                           "0x68e000000046", "0x692000000046", request_id="set.build")
        self.api.set_model("ITA", 60793794, "0xa100000038", 0, 3,
                           "0x68e000000046", "0x692000000046", request_id="set.post", post=True)
        self.api.remove_line("ITA", 60793794, "0xa100000038", 0, 3,
                             "0x68e000000046", request_id="remove.build")
        self.api.remove_line("ITA", 60793794, "0xa100000038", 0, 3,
                             "0x68e000000046", request_id="remove.post", post=True)
        self.assertEqual(
            self.game.calls,
            [
                (OPERATION, "status", "status.1"),
                (OPERATION, "list ITA", "inspect.1"),
                (OPERATION, "models ITA", "models.1"),
                (OPERATION, "line_add_build ITA 60793794 3 0x68e000000046", "add.build"),
                (OPERATION, "line_add_post ITA 60793794 3 0x68e000000046", "add.post"),
                (OPERATION,
                 "line_model_build ITA 60793794 0xa100000038 0 3 0x68e000000046 0x692000000046",
                 "set.build"),
                (OPERATION,
                 "line_model_post ITA 60793794 0xa100000038 0 3 0x68e000000046 0x692000000046",
                 "set.post"),
                (OPERATION,
                 "line_remove_build ITA 60793794 0xa100000038 0 3 0x68e000000046",
                 "remove.build"),
                (OPERATION,
                 "line_remove_post ITA 60793794 0xa100000038 0 3 0x68e000000046",
                 "remove.post"),
            ],
        )

    def test_v2_is_explicit_and_keeps_the_v1_normal_wire(self):
        api = NativeProductionLifecycle(self.game, operation=OPERATION_V2)
        api.status(request_id="v2.status")
        api.add_line("ITA", 60793794, 3, "0x68e000000046", request_id="v2.add")
        self.assertEqual(self.game.calls, [
            (OPERATION_V2, "status", "v2.status"),
            (OPERATION_V2, "line_add_build ITA 60793794 3 0x68e000000046", "v2.add"),
        ])

    def test_v3_remove_wire_omits_nonexistent_target_identity(self):
        api = NativeProductionLifecycle(self.game, operation=OPERATION_V3)
        api.remove_line("ITA", 60793796, "0xa100000038", 4, 3,
                        "0x68e000000046", request_id="v3.remove")
        self.assertEqual(self.game.calls, [
            (OPERATION_V3,
             "line_remove_build ITA 60793796 0xa100000038 4 3 0x68e000000046",
             "v3.remove"),
        ])

    def test_v4_is_an_explicit_read_only_native_efficiency_variant(self):
        api = NativeProductionLifecycle(self.game, operation=OPERATION_V4)
        api.status(request_id="v4.status")
        api.inspect("ITA", request_id="v4.inspect")
        self.assertEqual(self.game.calls, [
            (OPERATION_V4, "status", "v4.status"),
            (OPERATION_V4, "list ITA", "v4.inspect"),
        ])

    def test_v5_keeps_efficiency_read_only_and_uses_a_new_operation(self):
        api = NativeProductionLifecycle(self.game, operation=OPERATION_V5)
        api.status(request_id="v5.status")
        api.inspect("ITA", request_id="v5.inspect")
        self.assertEqual(self.game.calls, [
            (OPERATION_V5, "status", "v5.status"),
            (OPERATION_V5, "list ITA", "v5.inspect"),
        ])

    def test_v6_explicitly_selects_the_normal_gui_candidate_operation(self):
        api = NativeProductionLifecycle(self.game, operation=OPERATION_V6)
        api.status(request_id="v6.status")
        api.observed_models("ITA", request_id="v6.models")
        api.add_line("ITA", 60793794, 3, "0x6a100000046", request_id="v6.add")
        self.assertEqual(self.game.calls, [
            (OPERATION_V6, "status", "v6.status"),
            (OPERATION_V6, "models ITA", "v6.models"),
            (OPERATION_V6, "line_add_build ITA 60793794 3 0x6a100000046", "v6.add"),
        ])

    def test_v7_add_requires_a_real_explicit_optional_parameter_choice(self):
        api = NativeProductionLifecycle(self.game, operation=OPERATION_V7)
        with self.assertRaises(ValueError):
            api.add_line("ITA", 60793797, 8, "0x6a100000046", request_id="v7.unspecified")
        api.add_line("ITA", 60793797, 8, "0x6a100000046", manufacturer_selection="none", request_id="v7.none")
        self.assertEqual(self.game.calls, [
            (OPERATION_V7, "line_add_build ITA 60793797 8 0x6a100000046 none", "v7.none"),
        ])

    def test_invalid_handles_guards_and_post_flags_fail_before_transport(self):
        cases = [
            lambda: self.api.inspect("ita", request_id="bad.1"),
            lambda: self.api.inspect("ITA", request_id="bad request"),
            lambda: self.api.add_line("ITA", True, 3, "0x68e000000046", request_id="bad.2"),
            lambda: self.api.add_line("ITA", 1, -1, "0x68e000000046", request_id="bad.3"),
            lambda: self.api.add_line("ITA", 1, 1, "0x680000000038", request_id="bad.4"),
            lambda: self.api.set_model("ITA", 1, "0x68e000000046", 0, 1,
                                       "0x68e000000046", "0x692000000046", request_id="bad.5"),
            lambda: self.api.remove_line("ITA", 1, "0xa100000038", -1, 1,
                                         "0x68e000000046", request_id="bad.6"),
            lambda: self.api.remove_line("ITA", 1, "0xa100000038", 0, 1,
                                         "0x68e000000046", request_id="bad.7", post=1),
        ]
        for case in cases:
            with self.subTest(case=case):
                with self.assertRaises(ValueError):
                    case()
        self.assertEqual(self.game.calls, [])


class ProductionLifecycleActualSidecarHostTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not HOST.is_file():
            if "IRON_PRODUCTION_LIFECYCLE_TEST_HOST" in os.environ:
                raise AssertionError("Explicit sidecar host does not exist: " + str(HOST))
            raise unittest.SkipTest("Build the production lifecycle experiment first")

    def run_host(self, *commands):
        result = subprocess.run([str(HOST)], input="\n".join(commands) + "\n",
                                text=True, capture_output=True, check=True)
        return [json.loads(line) for line in result.stdout.splitlines()]

    def test_actual_sidecar_reads_native_typed_variants_and_raw_pp(self):
        status, listed, models = self.run_host("status", "list ITA", "models ITA")
        self.assertFalse(status["ready"])
        self.assertEqual(status["operation"], OPERATION_V3)
        self.assertTrue(status["normal_command_queue"])
        self.assertFalse(status["live_validated"])
        snap = listed["snapshot"]
        self.assertEqual(snap["date_raw"], 60793794)
        self.assertEqual(snap["queue_count"], 3)
        self.assertEqual(snap["political_power_raw"], 12345600)
        self.assertEqual([line["handle"] for line in snap["lines"]],
                         ["0xa100000038", "0x39e00000038", "0x200000039"])
        self.assertEqual(snap["lines"][0]["equipment_variant"]["handle"], "0x68e00000046")
        self.assertEqual(snap["lines"][0]["equipment_variant"]["equipment_type_key"], "infantry_1")
        self.assertIsNone(snap["lines"][2]["equipment_variant"])
        self.assertEqual([row["handle"] for row in models["models"]],
                         ["0x68e00000046", "0x69200000046"])
        self.assertFalse(models["complete_database"])

    def test_add_build_post_and_independent_readback(self):
        built, counts, posted, listed = self.run_host(
            "line_add_build ITA 60793794 3 0x68e00000046",
            "host_counts",
            "line_add_post ITA 60793794 3 0x68e00000046",
            "list ITA",
        )
        self.assertTrue(built["constructed_verified"])
        self.assertTrue(built["can_execute"])
        self.assertFalse(built["source_identity_required"])
        self.assertIsNone(built["source_identity_verified"])
        self.assertTrue(built["target_identity_required"])
        self.assertTrue(built["target_identity_verified"])
        self.assertFalse(built["posted"])
        self.assertEqual(counts["posts"], 0)
        self.assertEqual(counts["destructions"], 1)
        self.assertTrue(posted["queue_accepted"])
        self.assertFalse(posted["effect_verified"])
        self.assertEqual(listed["snapshot"]["queue_count"], 4)
        self.assertEqual(listed["snapshot"]["lines"][-1]["equipment_variant"]["handle"], "0x68e00000046")

    def test_set_model_and_remove_use_exact_current_guards(self):
        set_build, set_post, after_set, remove_build, remove_post, after_remove = self.run_host(
            "line_model_build ITA 60793794 0xa100000038 0 3 0x68e00000046 0x69200000046",
            "line_model_post ITA 60793794 0xa100000038 0 3 0x68e00000046 0x69200000046",
            "list ITA",
            "line_remove_build ITA 60793794 0xa100000038 0 3 0x69200000046",
            "line_remove_post ITA 60793794 0xa100000038 0 3 0x69200000046",
            "list ITA",
        )
        self.assertTrue(set_build["constructed_verified"] and set_build["can_execute"])
        self.assertTrue(set_build["source_identity_required"] and set_build["source_identity_verified"])
        self.assertTrue(set_build["target_identity_required"] and set_build["target_identity_verified"])
        self.assertFalse(set_build["posted"])
        self.assertTrue(set_post["queue_accepted"])
        self.assertEqual(after_set["snapshot"]["lines"][0]["equipment_variant"]["handle"], "0x69200000046")
        self.assertTrue(remove_build["constructed_verified"] and remove_build["can_execute"])
        self.assertTrue(remove_build["source_identity_required"])
        self.assertTrue(remove_build["source_identity_verified"])
        self.assertFalse(remove_build["target_identity_required"])
        self.assertIsNone(remove_build["target_identity_verified"])
        self.assertTrue(remove_build["ok"])
        self.assertFalse(remove_build["posted"])
        self.assertTrue(remove_post["queue_accepted"])
        self.assertTrue(remove_post["source_identity_verified"])
        self.assertIsNone(remove_post["target_identity_verified"])
        self.assertEqual(after_remove["snapshot"]["queue_count"], 2)
        self.assertNotIn("0xa100000038", [line["handle"] for line in after_remove["snapshot"]["lines"]])

    def test_stale_unknown_unpaused_and_engine_refusal_never_post(self):
        stale_date, stale_count, unknown, wrong_type, unpaused, denied, counts = self.run_host(
            "line_add_build ITA 60793793 3 0x68e00000046",
            "line_add_build ITA 60793794 2 0x68e00000046",
            "line_add_build ITA 60793794 3 0x777000000046",
            "line_add_build ITA 60793794 3 0x68e000000038",
            "host_unpause",
            "line_add_post ITA 60793794 3 0x68e00000046",
            "host_pause",
            "host_can_execute_false",
            "line_add_post ITA 60793794 3 0x68e00000046",
            "host_counts",
        )
        self.assertIn("date changed", stale_date["error"])
        self.assertIn("queue count", stale_count["error"])
        self.assertIn("not an exact native variant", unknown["error"])
        self.assertIn("full native equipment-variant", wrong_type["error"])
        self.assertIn("paused game", unpaused["error"])
        self.assertFalse(denied["can_execute"])
        self.assertFalse(denied["posted"])
        self.assertEqual(denied["error"], "native CanExecute rejected the action")
        self.assertEqual(counts["posts"], 0)

    def test_post_refusal_is_reported_without_claiming_effect(self):
        refused, listed = self.run_host(
            "host_post_refuse",
            "line_remove_post ITA 60793794 0xa100000038 0 3 0x68e00000046",
            "list ITA",
        )
        self.assertTrue(refused["posted"])
        self.assertFalse(refused["queue_accepted"])
        self.assertFalse(refused["effect_verified"])
        self.assertEqual(listed["snapshot"]["queue_count"], 3)


class ProductionLifecycleV4EfficiencyHostTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not HOST_V4.is_file():
            if "IRON_PRODUCTION_LIFECYCLE_TEST_HOST_V4" in os.environ:
                raise AssertionError("Explicit v4 sidecar host does not exist: " + str(HOST_V4))
            raise unittest.SkipTest("Build the production lifecycle v4 experiment first")

    def run_host(self, *commands):
        result = subprocess.run([str(HOST_V4)], input="\n".join(commands) + "\n",
                                text=True, capture_output=True, check=True)
        return [json.loads(line) for line in result.stdout.splitlines()]

    def test_v4_reads_native_current_and_cap_raw_for_owned_lines(self):
        status, listed, denied, counts = self.run_host(
            "status", "list ITA", "line_add_build ITA 60793794 3 0x68e00000046", "host_counts")
        self.assertEqual(status["operation"], OPERATION_V4)
        self.assertFalse(status["ready"])
        self.assertTrue(status["read_only"])
        self.assertTrue(status["line_efficiency_native_read"])
        self.assertFalse(status["equipment_database_complete"])
        lines = listed["snapshot"]["lines"]
        self.assertEqual(lines[0]["factory_efficiency"], {
            "known": True, "current_raw": 2097152, "cap_raw": 4915200,
            "native_scale": 32768, "renderer_fraction_denominator": 3276800,
        })
        self.assertEqual(lines[1]["factory_efficiency"]["current_raw"], 1048576)
        self.assertIsNone(lines[2]["factory_efficiency"]["current_raw"])
        self.assertEqual(listed["snapshot"]["efficiency_renderer_formula"],
                         "raw / 3276800 = normalized fraction; raw / 32768 = percentage points")
        self.assertIn("read-only", denied["error"])
        self.assertEqual(counts["efficiency_current_calls"], 2)
        self.assertEqual(counts["efficiency_cap_calls"], 2)
        self.assertEqual(counts["posts"], 0)


class ProductionLifecycleV5EfficiencyHostTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not HOST_V5.is_file():
            if "IRON_PRODUCTION_LIFECYCLE_TEST_HOST_V5" in os.environ:
                raise AssertionError("Explicit v5 sidecar host does not exist: " + str(HOST_V5))
            raise unittest.SkipTest("Build the production lifecycle v5 experiment first")

    def run_host(self, *commands):
        result = subprocess.run([str(HOST_V5)], input="\n".join(commands) + "\n",
                                text=True, capture_output=True, check=True)
        return [json.loads(line) for line in result.stdout.splitlines()]

    def test_v5_labels_only_the_verified_native_line_average_as_current(self):
        status, listed, denied, counts = self.run_host(
            "status", "list ITA", "line_add_post ITA 60793794 3 0x68e00000046", "host_counts")
        self.assertEqual(status["operation"], OPERATION_V5)
        self.assertFalse(status["ready"])
        self.assertTrue(status["read_only"])
        self.assertEqual(status["efficiency_current_getter_rva"], "0x19bef10")
        self.assertEqual(status["efficiency_cap_status"], "unknown")
        self.assertIsNone(status["efficiency_cap_raw"])
        lines = listed["snapshot"]["lines"]
        self.assertEqual(lines[0]["factory_efficiency"], {
            "current_known": True, "current_raw": 4915200, "current_source_rva": "0x19bef10",
            "cap_known": False, "cap_raw": None, "native_scale": 32768,
            "percentage_points_divisor": 32768, "normalized_fraction_denominator": 3276800,
        })
        self.assertEqual(lines[1]["factory_efficiency"]["current_raw"], 3276800)
        self.assertFalse(lines[2]["factory_efficiency"]["current_known"])
        self.assertIsNone(lines[2]["factory_efficiency"]["cap_raw"])
        self.assertIn("read-only", denied["error"])
        self.assertEqual(counts["efficiency_average_calls"], 2)
        self.assertEqual(counts["efficiency_current_calls"], 0)
        self.assertEqual(counts["posts"], 0)


class ProductionLifecycleV6NormalGuiCatalogHostTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not HOST_V6.is_file():
            if "IRON_PRODUCTION_LIFECYCLE_TEST_HOST_V6" in os.environ:
                raise AssertionError("Explicit v6 sidecar host does not exist: " + str(HOST_V6))
            raise unittest.SkipTest("Build the production lifecycle v6 experiment first")

    def run_host(self, *commands):
        result = subprocess.run([str(HOST_V6)], input="\n".join(commands) + "\n",
                                text=True, capture_output=True, check=True)
        return [json.loads(line) for line in result.stdout.splitlines()]

    def test_v6_catalog_matches_own_gui_pool_and_includes_unproduced_variant(self):
        status, models, listed = self.run_host("status", "models ITA", "list ITA")
        self.assertEqual(status["operation"], OPERATION_V6)
        self.assertFalse(status["ready"])
        self.assertFalse(status["live_validated"])
        self.assertFalse(status["equipment_database_complete"])
        self.assertTrue(status["model_catalog_complete_for_native_pool"])
        self.assertEqual(models["source"], "country_production_manager+0xa0_native_equipment_grid")
        self.assertTrue(models["normal_gui_base_pool_filters_reproduced"])
        self.assertTrue(models["complete_for_native_pool"])
        self.assertFalse(models["display_category_filter_applied"])
        self.assertFalse(models["complete_database"])
        self.assertEqual([row["handle"] for row in models["models"]],
                         ["0x68e00000046", "0x69200000046", "0x6a100000046"])
        self.assertEqual(models["models"][2]["equipment_type_key"], "motorized_2")
        self.assertEqual(listed["snapshot"]["model_catalog_known"], True)
        self.assertEqual(listed["snapshot"]["model_catalog_count"], 3)

    def test_v6_unproduced_own_candidate_builds_but_filtered_and_foreign_ids_reject(self):
        unproduced, unavailable, hidden, native_filtered, foreign, counts = self.run_host(
            "line_add_build ITA 60793794 3 0x6a100000046",
            "line_add_build ITA 60793794 3 0x6a200000046",
            "line_add_build ITA 60793794 3 0x6a300000046",
            "line_add_build ITA 60793794 3 0x6a400000046",
            "line_add_build ITA 60793794 3 0x777000000046",
            "host_counts",
        )
        self.assertTrue(unproduced["constructed_verified"] and unproduced["can_execute"])
        self.assertTrue(unproduced["target_identity_verified"])
        for result in (unavailable, hidden, native_filtered, foreign):
            self.assertFalse(result["ok"])
            self.assertIn("catalog", result["error"])
        self.assertEqual(counts["posts"], 0)

    def test_v6_normal_post_adds_unproduced_candidate_and_rechecks_catalog(self):
        posted, listed, counts = self.run_host(
            "line_add_post ITA 60793794 3 0x6a100000046", "list ITA", "host_counts")
        self.assertTrue(posted["constructed_verified"] and posted["can_execute"])
        self.assertTrue(posted["posted"] and posted["queue_accepted"])
        self.assertEqual(listed["snapshot"]["queue_count"], 4)
        self.assertEqual(listed["snapshot"]["lines"][-1]["equipment_variant"]["handle"], "0x6a100000046")
        self.assertGreaterEqual(counts["normal_gui_filter_calls"], 12)
        self.assertEqual(counts["posts"], 1)


class ProductionLifecycleV7MetadataRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not HOST_V7.is_file():
            raise unittest.SkipTest("Build v7 actual-sidecar host first")

    def run_host(self, *commands):
        result = subprocess.run([str(HOST_V7)], input="\n".join(commands) + "\n",
                                text=True, capture_output=True, check=True)
        return [json.loads(line) for line in result.stdout.splitlines()]

    def test_unknown_nonref_metadata_does_not_destroy_qualified_candidate_catalog(self):
        models, listed, built, counts = self.run_host(
            "host_poison_variant_metadata", "host_poison_filtered_key", "models ITA", "list ITA",
            "line_add_build ITA 60793794 3 0x6a100000046 none", "host_counts")
        self.assertTrue(models["ok"])
        self.assertEqual([r["handle"] for r in models["models"]],
                         ["0x68e00000046", "0x69200000046", "0x6a100000046"])
        for row in models["models"]:
            self.assertIsNone(row["manufacturer_handle"])
            self.assertFalse(row["manufacturer_known"])
            self.assertEqual(row["manufacturer_semantics"], "unknown")
        self.assertEqual(listed["snapshot"]["model_catalog_count"], 3)
        self.assertTrue(built["ok"])
        self.assertEqual(built["manufacturer_selection"], "none")
        self.assertIsNone(built["resolved_manufacturer_handle"])
        self.assertEqual(counts["posts"], 0)
        self.assertEqual(counts["allocations"], counts["destructions"])

    def test_identity_failures_still_fail_catalog_and_normal_can_blocks_add(self):
        duplicate = self.run_host("host_duplicate_candidate", "models ITA")[0]
        stale = self.run_host("host_candidate_resolve_stale", "models ITA")[0]
        for invalid in (duplicate, stale):
            self.assertFalse(invalid["ok"])
            self.assertIn("unavailable", invalid["error"])
        unspecified, rejected, counts = self.run_host(
            "line_add_build ITA 60793794 3 0x6a100000046",
            "host_can_execute_false", "line_add_post ITA 60793794 3 0x6a100000046 none", "host_counts")
        self.assertFalse(unspecified["ok"])
        self.assertFalse(rejected["ok"])
        self.assertIn("CanExecute", rejected["error"])
        self.assertEqual(counts["posts"], 0)

    def test_set_and_remove_keep_their_existing_normal_command_parameters(self):
        changed, removed, listed = self.run_host(
            "host_poison_variant_metadata",
            "line_model_post ITA 60793794 0xa100000038 0 3 0x68e00000046 0x6a100000046",
            "line_remove_post ITA 60793794 0xa100000038 0 3 0x6a100000046", "list ITA")
        self.assertTrue(changed["ok"] and removed["ok"])
        self.assertEqual(listed["snapshot"]["queue_count"], 2)


class ProductionLifecycleFormalV8Tests(ProductionLifecycleV7MetadataRegressionTests):
    @classmethod
    def setUpClass(cls):
        cls.host = Path(os.environ.get('IRON_PRODUCTION_LIFECYCLE_TEST_HOST_V8', ROOT / 'runs/full_api_20261112/production_lifecycle/build_v8_r2/production_lifecycle_sidecar_host_v8.exe'))
        if not cls.host.is_file(): raise unittest.SkipTest('Build formal v8 sidecar host first')

    def run_host(self, *commands):
        result = subprocess.run([str(self.host)], input='\n'.join(commands) + '\n', text=True, capture_output=True, check=True)
        return [json.loads(line) for line in result.stdout.splitlines()]

    def test_formal_metadata_and_explicit_no_mio_wrapper(self):
        status, models = self.run_host('status', 'models ITA')
        self.assertEqual(status['operation'], OPERATION_V8)
        self.assertTrue(status['ready'] and status['live_validated'])
        self.assertFalse(status['experimental'])
        self.assertEqual(models['date_raw'], 60793794)
        self.assertTrue(models['paused'])
        self.assertTrue(all(row['factory_category'] == 'military' for row in models['models']))
        game = FakeGame(); api = NativeProductionLifecycle(game, operation=OPERATION_V8)
        with self.assertRaises(ValueError): api.add_line('ITA', 100, 3, '0x69000000046', request_id='none.missing')
        api.add_line('ITA', 100, 3, '0x69000000046', request_id='none.explicit', manufacturer_selection='none')
        self.assertEqual(game.calls[-1][:2], (OPERATION_V8, 'line_add_build ITA 100 3 0x69000000046 none'))

    def test_naval_and_unknown_categories_reject_before_allocation(self):
        for category in ('host_candidate_naval', 'host_candidate_unknown'):
            models, added, changed, counts = self.run_host(category, 'models ITA',
                'line_add_build ITA 60793794 3 0x6a100000046 none',
                'line_model_build ITA 60793794 0xa100000038 0 3 0x68e00000046 0x6a100000046', 'host_counts')
            self.assertEqual(len(models['models']), 3)
            for result in (added, changed):
                self.assertFalse(result['ok'])
                self.assertFalse(result['constructed_verified'] or result['can_execute'] or result['posted'])
            self.assertEqual(counts['allocations'], 0)


if __name__ == "__main__":
    unittest.main()
