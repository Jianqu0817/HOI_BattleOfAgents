import copy
import json
from pathlib import Path
import tempfile
import unittest

from native_rpc import NativeRpcError
from native_turn import NativeTurn, validate_plan


def plan():
    return {"schema": "iron.native-turn.v1", "step_hours": 1, "disable_ai": True,
            "countries": [{"tag": "AUS", "actions": [{"id": "move", "kind": "division.move", "unit_id": 7, "source": 10, "target": 11}]},
                          {"tag": "GER", "actions": []}, {"tag": "FRA", "actions": []}]}


class FakeGame:
    pid = 100
    creation_time = 200
    def __init__(self, *, stale=False, unknown=False):
        self.calls = []; self.played = "AUS"; self.date = 60762746
        self.ai = {"AUS": True, "GER": True, "FRA": True}
        self.index = {"AUS": 11, "GER": 1, "FRA": 2}
        self.path = []; self.province = 10; self.stale = stale; self.unknown = unknown

    def call(self, op, payload="", *, request_id):
        self.calls.append((op, payload, request_id))
        words = payload.split()
        if op == "main_status": return {"synthetic": True}
        if op == "native_control_v1":
            if words[0] == "status":
                tag = words[1]
                return {"ok": True, "state": {"paused": True, "date_raw": self.date, "country_index": self.index[tag], "played_index": self.index[self.played], "ai_enabled": self.ai[tag]}}
            if words[0] == "tag":
                assert words[1] == self.played; self.played = words[2]; return {"ok": True}
            if words[0] == "ai":
                self.ai[words[1]] = False; return {"ok": True}
            if words[0] == "save": return {"ok": True, "file_verified": False}
        if op == "native_move":
            assert words[1] == self.played
            if words[0] == "units": return {"ok": True, "units": []}
            if words[0] == "inspect_unit": return {"ok": True, "province": 99 if self.stale else self.province, "path": self.path.copy()}
            if words[0] == "build_unit": return {"ok": True, "constructed_verified": True}
            if words[0] == "post_unit":
                if self.unknown: raise NativeRpcError("unknown", request_id=request_id, outcome="unknown")
                self.path = [11]; return {"ok": True, "queue_accepted": True, "posted": True}
        if op == "native_air_navy_v2": return {"ok": True, "units": []}
        if op == "native_clock_v1":
            if words[0] == "step": self.date += int(words[1]); self.province = 11; self.path = []; return {"ok": True, "queue_accepted": True}
            return {"ok": True, "state": {"paused": True, "remaining_hours": 0}}
        raise AssertionError((op, payload))


class NativeTurnTests(unittest.TestCase):
    def test_strategic_move_requires_original_mode_and_final_path_target(self):
        action={"kind":"division.strategic_redeploy","unit_id":7,"source":10,"target":13}
        first={"ok":True,"kind":"native_army_strategic_state","unit_id":7,"handle":"0x700000033",
               "province":10,"path":[11],"strategic_redeployment":True}
        self.assertFalse(NativeTurn.effect(action,first))
        routed={**first,"path":[11,12,13]}
        self.assertTrue(NativeTurn.effect(action,routed,before=first))
        self.assertFalse(NativeTurn.effect(action,{**routed,"path":[13,12,11]}))
        self.assertFalse(NativeTurn.effect(action,{**routed,"strategic_redeployment":False},after_clock=True))
        arrived={**routed,"province":13,"path":[],"strategic_redeployment":False}
        self.assertTrue(NativeTurn.effect(action,arrived,before=first,after_clock=True))
        self.assertFalse(NativeTurn.effect(action,{**arrived,"handle":"0x700001269"},before=first,after_clock=True))

    def test_optional_province_boundary_keeps_events_and_spends_full_budget(self):
        for policy, expected in (({}, 6), ({"province_change_interrupt": False}, 24)):
            with self.subTest(policy=policy):
                game, candidate = FakeGame(), plan()
                start = game.date
                candidate.update(step_hours=24, clock_policy=policy)
                def boundary(turn, controls):
                    return {"public_events": [{"kind": "province_control_changed", "province": 778}]
                            if turn.date_raw > start else []}
                with tempfile.TemporaryDirectory() as directory:
                    output = Path(directory) / "run"
                    result = NativeTurn(game, candidate, output, boundary_observer=boundary, poll_interval=0).run()
                    facts = [json.loads(line) for line in (output / "audience_facts.jsonl").read_text().splitlines()]
                    self.assertEqual(json.loads((output / "plan.json").read_text()), candidate)
                self.assertEqual(result["status"], "completed")
                self.assertEqual(result["step_hours"], expected)
                observed = [row["observation"] for row in facts if row["event"] == "public_boundary_observation"]
                self.assertTrue(any(row["public_events"] for row in observed))
                self.assertEqual(sum(p.startswith("step ") for _, p, _ in game.calls), expected // 6)

    def test_selective_boundary_still_stops_for_critical_war_or_required_decision(self):
        for event, status in (({"kind": "province_control_changed", "critical": True}, "completed"),
                              ({"kind": "war_started"}, "completed"),
                              ({"kind": "province_control_changed", "decision_required": True}, "interrupted")):
            with self.subTest(event=event):
                game, candidate = FakeGame(), plan()
                candidate.update(step_hours=24, clock_policy={"province_change_interrupt": False})
                start = game.date
                def boundary(turn, controls):
                    return {"public_events": [event] if turn.date_raw > start else []}
                with tempfile.TemporaryDirectory() as directory:
                    result = NativeTurn(game, candidate, Path(directory) / "run", boundary_observer=boundary, poll_interval=0).run()
                self.assertEqual(result["status"], status)
                self.assertEqual(sum(p.startswith("step ") for _, p, _ in game.calls), 1)
                if status == "completed":
                    self.assertEqual(result["step_hours"], 6)
                else:
                    self.assertEqual(result["clock_interruption"]["reason"], "pending_decision")

    def test_recover_finalization_after_save_never_repeats_order_clock_or_save(self):
        from unittest.mock import patch
        game, candidate = FakeGame(), plan()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "run"
            runner = NativeTurn(game, candidate, path, poll_interval=0)
            with patch.object(runner, "_write_result", side_effect=OSError("simulated result commit failure")):
                with self.assertRaisesRegex(OSError, "result commit"):
                    runner.run()
            self.assertFalse((path / "result.json").exists())
            original_calls = len(game.calls)
            result = NativeTurn(game, candidate, path, poll_interval=0).resume_interrupted()
            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["date_raw"], game.date)
            self.assertEqual(len(result["effects"]), 1)
            self.assertEqual(result["save"]["basename"], "iron_turn_" + result["run_id"])
            self.assertFalse(any(payload.startswith(("step ", "post_", "save ", "tag "))
                                 for _, payload, _ in game.calls[original_calls:]))
            self.assertEqual(json.loads((path / "result.json").read_text()), result)

    def test_recovery_rechecks_file_after_acknowledgement_without_resaving(self):
        from unittest.mock import patch
        game, candidate = FakeGame(), plan()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "run"
            runner = NativeTurn(game, candidate, path, poll_interval=0)
            with patch.object(runner, "observe_save", side_effect=OSError("file verification interrupted")):
                with self.assertRaisesRegex(OSError, "file verification"):
                    runner.run()
            before = len(game.calls)
            final = NativeTurn(game, candidate, path, poll_interval=0).resume_interrupted()
            self.assertEqual(final["status"], "completed")
            self.assertFalse(any(payload.startswith(("step ", "post_", "save ", "tag "))
                                 for _, payload, _ in game.calls[before:]))

    def test_terminal_recovery_does_not_reissue_unacknowledged_save(self):
        game, candidate = FakeGame(), plan()
        original = game.call
        def fail_save(op, payload="", *, request_id):
            if payload.startswith("save "):
                raise NativeRpcError("unknown", request_id=request_id, outcome="unknown")
            return original(op, payload, request_id=request_id)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "run"
            game.call = fail_save
            with self.assertRaises(NativeRpcError):
                NativeTurn(game, candidate, path, poll_interval=0).run()
            game.call = original
            count = len(game.calls)
            with self.assertRaisesRegex(RuntimeError, "unknown native outcome"):
                NativeTurn(game, candidate, path, poll_interval=0).resume_interrupted()
            self.assertEqual(len(game.calls), count)

    def test_monthly_peace_budget_uses_only_qualified_six_hour_steps(self):
        game, candidate = FakeGame(), plan()
        start = game.date
        candidate["step_hours"] = 720
        candidate["clock_policy"] = {"peace_hours": 720, "maximum_hours": 720}
        with tempfile.TemporaryDirectory() as directory:
            result = NativeTurn(game, candidate, Path(directory) / "run", poll_interval=0).run()
        steps = [int(payload.split()[1]) for op, payload, _ in game.calls
                 if op == "native_clock_v1" and payload.startswith("step ")]
        self.assertEqual(steps, [6] * 120)
        self.assertEqual(game.date - start, 720)
        self.assertEqual(result["step_hours"], 720)
        self.assertEqual(result["status"], "completed")

    def test_monthly_budget_returns_to_models_when_public_war_changes(self):
        game, candidate = FakeGame(), plan()
        start = game.date
        candidate["step_hours"] = 720
        def boundary(turn, controls):
            return {"war_changed": turn.date_raw > start}
        with tempfile.TemporaryDirectory() as directory:
            result = NativeTurn(game, candidate, Path(directory) / "run", poll_interval=0, boundary_observer=boundary).run()
        self.assertEqual(result["step_hours"], 6)
        self.assertEqual(result["early_end"]["remaining_budget_hours"], 714)
        self.assertEqual(sum(payload.startswith("step ") for _, payload, _ in game.calls), 1)

    def test_entire_schema_rejected_before_any_calls(self):
        invalid = plan(); invalid["countries"][-1]["actions"] = [{"id": "bad", "kind": "division.move", "army_id": 1}]
        game = FakeGame()
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError): NativeTurn(game, invalid, Path(directory) / "run")
        self.assertEqual(game.calls, [])

    def test_schema_boundaries_and_conflicts(self):
        for change in (lambda p: p.update(step_hours=0), lambda p: p.update(step_hours=True),
                       lambda p: p.update(step_hours=721), lambda p: p.update(countries=p["countries"][:1]),
                       lambda p: p["countries"][0]["actions"].append(copy.deepcopy(p["countries"][0]["actions"][0]))):
            candidate = plan(); change(candidate)
            with self.assertRaises(ValueError): validate_plan(candidate)
        candidate = plan(); candidate["countries"][0]["actions"] = [dict(candidate["countries"][0]["actions"][0], id=f"m{i}", unit_id=i+1) for i in range(7)]
        with self.assertRaises(ValueError): validate_plan(candidate)

    def test_navy_settings_apply_to_the_right_task_force_or_parent_fleet(self):
        roster = {
            "10": {"fleet_id": 5, "current": 1, "regions": [11]},
            "20": {"fleet_id": 5, "current": 1, "regions": [11]},
            "30": {"fleet_id": 6, "current": 1, "regions": [12]},
        }
        before = {"navy_setting_roster": roster}
        observed_roster = copy.deepcopy(roster)
        after = {"navy_setting_roster": observed_roster}
        region = {"kind": "navy.regions", "task_force_id": 10, "target_regions": [11, 13]}
        observed_roster["10"]["regions"] = [11, 13]
        self.assertFalse(NativeTurn.effect(region, after, before=before))
        observed_roster["20"]["regions"] = [11, 13]
        self.assertTrue(NativeTurn.effect(region, after, before=before))
        observed_roster["30"]["regions"] = [99]
        self.assertFalse(NativeTurn.effect(region, after, before=before))
        self.assertTrue(NativeTurn.effect(region, after, before=before, after_clock=True))
        del observed_roster["20"]
        self.assertFalse(NativeTurn.effect(region, after, before=before, after_clock=True))

        mission = {"kind": "navy.mission", "task_force_id": 10, "mission_type": 2}
        observed_roster = copy.deepcopy(roster)
        after = {"navy_setting_roster": observed_roster}
        observed_roster["10"]["current"] = 2
        self.assertTrue(NativeTurn.effect(mission, after, before=before))
        observed_roster["20"]["current"] = 2
        self.assertFalse(NativeTurn.effect(mission, after, before=before))

    def test_ground_air_order_binds_its_wing_and_shares_one_order_slot(self):
        mission = {'id': 'air-mission', 'kind': 'air.mission', 'wing_id': 105,
                   'expected_mask': 0, 'mission_bit': 1, 'enabled': True,
                   'expected_ground_wing': {'date_raw': 60762746, 'wing_handle': '0x6900000045',
                                            'base_handle': '0x9c00000041'}}
        region = {'id': 'air-region', 'kind': 'air.region', 'wing_id': 105,
                  'expected_region': 0, 'target_region': 23}
        candidate = plan()
        candidate['countries'][0]['actions'] = [mission]
        self.assertIs(validate_plan(candidate), candidate)
        candidate['countries'][0]['actions'].append(region)
        with self.assertRaisesRegex(ValueError, 'same guarded field'):
            validate_plan(candidate)
        candidate['countries'][0]['actions'] = [dict(mission, wing_id=106)]
        with self.assertRaisesRegex(ValueError, 'ground-wing identity'):
            validate_plan(candidate)
        candidate['countries'][0]['actions'] = [
            {key: value for key, value in mission.items() if key != 'expected_ground_wing'}, region]
        self.assertIs(validate_plan(candidate), candidate)

    def test_two_country_turn_executes_restores_controller_and_leaves_spectator_ai_on(self):
        game, candidate = FakeGame(), plan()
        candidate["countries"] = [{"tag": "GER", "actions": candidate["countries"][0]["actions"]},
                                  {"tag": "ITA", "actions": []}]
        game.played = "GER"
        game.ai = {"GER": True, "ITA": True, "FRA": True}
        game.index = {"GER": 1, "ITA": 2, "FRA": 3}
        start = game.date
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "run"
            result = NativeTurn(game, candidate, output, poll_interval=0).run()
            facts = [json.loads(line) for line in (output / "audience_facts.jsonl").read_text().splitlines()]
            self.assertEqual(json.loads((output / "plan.json").read_text()), candidate)
        self.assertEqual(result["status"], "completed")
        self.assertTrue(result["effects"][0]["effect_observed_after_clock"])
        self.assertEqual(game.date, start + 1)
        self.assertEqual(game.played, "GER")
        self.assertEqual(game.ai, {"GER": False, "ITA": False, "FRA": True})
        self.assertEqual(next(row for row in facts if row["event"] == "all_ai_disabled")["countries"], ["GER", "ITA"])
        self.assertEqual(sum(payload.startswith("post_unit ") for _, payload, _ in game.calls), 1)
        self.assertFalse(any("FRA" in payload for _, payload, _ in game.calls))

    def test_two_to_five_schema_acceptance_and_outside_bounds(self):
        for size in range(1, 7):
            candidate = plan()
            candidate["countries"] = [{"tag": tag, "actions": []}
                                      for tag in ["GER", "ITA", "FRA", "ENG", "SOV", "JAP"][:size]]
            if 2 <= size <= 5:
                self.assertIs(validate_plan(candidate), candidate)
            else:
                with self.assertRaisesRegex(ValueError, "2..5"):
                    validate_plan(candidate)

    def test_late_stale_baseline_prevents_all_orders(self):
        game = FakeGame(stale=True)
        candidate = plan()
        candidate["countries"][-1]["actions"] = candidate["countries"][0]["actions"]
        candidate["countries"][0]["actions"] = []
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(RuntimeError, "stale"):
                NativeTurn(game, candidate, Path(directory) / "run", poll_interval=0).run()
        self.assertFalse(any("post_" in payload or payload.startswith("step ") or payload.startswith("ai ") for _, payload, _ in game.calls))

    def test_full_turn_restores_controller_verifies_effect_and_journals(self):
        game = FakeGame()
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "run"
            result = NativeTurn(game, plan(), output, poll_interval=0).run()
            facts = [json.loads(line) for line in (output / "audience_facts.jsonl").read_text().splitlines()]
            before = next(i for i, row in enumerate(facts) if row["event"] == "preflight_complete")
            post = next(i for i, row in enumerate(facts) if row["event"] == "intent" and "post_unit" in row.get("payload", ""))
            self.assertLess(before, post)
            self.assertEqual(result["status"], "completed")
            self.assertTrue(result["effects"][0]["effect_observed_after_clock"])
            self.assertFalse(result["save"]["file_verified"])
            self.assertEqual(game.played, "AUS")
            self.assertFalse(any(game.ai.values()))
            self.assertEqual(len({request_id for _, _, request_id in game.calls}), len(game.calls))
            self.assertEqual(facts[0]["creation_time"], 200)
            with self.assertRaises(FileExistsError): NativeTurn(game, plan(), output).run()

    def test_unknown_order_stops_without_retry_clock_or_recovery(self):
        game = FakeGame(unknown=True)
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "run"
            with self.assertRaises(NativeRpcError): NativeTurn(game, plan(), output, poll_interval=0).run()
            facts = [json.loads(line) for line in (output / "audience_facts.jsonl").read_text().splitlines()]
            self.assertTrue(facts[-1]["unknown_outcome"])
        self.assertEqual(sum(payload.startswith("post_unit") for _, payload, _ in game.calls), 1)
        self.assertTrue(game.calls[-1][1].startswith("post_unit"))

    def test_mission_and_region_payloads_and_effects(self):
        cases = [
            ({"kind": "air.mission", "wing_id": 1, "expected_mask": 2, "mission_bit": 1, "enabled": True}, "air_post AUS 1 2 1 1", {"current": 3}),
            ({"kind": "air.region", "wing_id": 1, "expected_region": 0, "target_region": 21}, "air_region_post AUS 1 0 21", {"region": 21}),
            ({"kind": "navy.mission", "task_force_id": 2, "expected_type": 0, "mission_type": 1}, "navy_post AUS 2 0 1", {"current": 1}),
            ({"kind": "navy.regions", "task_force_id": 2, "expected_regions": [], "target_regions": [9]}, "navy_regions_post AUS 2 - 9", {"regions": [9]}),
            ({"kind": "diplomacy.declare_war", "recipient": "ITA", "goal_handle": "0x123"}, "post_declare AUS ITA 0x123", {"at_war": True, "shared_war_relation_count": 1})]
        for action, payload, observed in cases:
            self.assertEqual(NativeTurn.payload("AUS", action)[1], payload)
            self.assertTrue(NativeTurn.effect(action, observed))

    def test_navy_internal_target_rejected_but_baseline_readable(self):
        candidate = plan()
        candidate["countries"][0]["actions"] = [{"id": "navy", "kind": "navy.mission", "task_force_id": 2,
                                                   "expected_type": 0, "mission_type": 8}]
        with self.assertRaisesRegex(ValueError, "normal UI"):
            validate_plan(candidate)
        candidate["countries"][0]["actions"][0].update(expected_type=8, mission_type=1)
        self.assertIs(validate_plan(candidate), candidate)

    def test_air_mission_observes_requested_bit_with_engine_exclusions(self):
        action = {"kind": "air.mission", "expected_mask": 1, "mission_bit": 4, "enabled": True}
        self.assertTrue(NativeTurn.effect(action, {"current": 4}))
        self.assertFalse(NativeTurn.effect(action, {"current": 1}))
        action["enabled"] = False
        self.assertTrue(NativeTurn.effect(action, {"current": 1}))
        self.assertFalse(NativeTurn.effect(action, {"current": 4}))

    def test_chunks_exact_total_keep_first_arrival_after_unit_returns(self):
        class ReturningGame(FakeGame):
            advanced = 0
            def call(self, op, payload="", **kwargs):
                result = super().call(op, payload, **kwargs)
                if op == "native_clock_v1" and payload.startswith("step "):
                    self.advanced += int(payload.split()[1])
                    if self.advanced > 6:
                        self.province = 10
                return result
        game, candidate = ReturningGame(), plan()
        candidate["step_hours"] = 13
        with tempfile.TemporaryDirectory() as directory:
            result = NativeTurn(game, candidate, Path(directory) / "run", poll_interval=0).run()
        self.assertEqual([int(payload.split()[1]) for op, payload, _ in game.calls
                          if op == "native_clock_v1" and payload.startswith("step ")], [6, 6, 1])
        effect = result["effects"][0]
        self.assertFalse(effect["effect_observed_after_clock"])
        self.assertTrue(effect["arrival_observed_during_clock"])
        self.assertEqual(effect["first_arrival"]["date_raw"], 60762746 + 6)

    def test_unexpected_pause_preserves_budget_and_never_replays_or_saves(self):
        class PausedGame(FakeGame):
            remaining = 0
            def call(self, op, payload="", **kwargs):
                if op == "native_clock_v1" and payload.startswith("step "):
                    self.calls.append((op, payload, kwargs["request_id"]))
                    self.date += 2; self.remaining = int(payload.split()[1]) - 2
                    return {"ok": True, "posted": True, "queue_accepted": True}
                if op == "native_clock_v1" and payload == "status":
                    self.calls.append((op, payload, kwargs["request_id"]))
                    return {"ok": True, "state": {"paused": True, "remaining_hours": self.remaining}}
                return super().call(op, payload, **kwargs)
        game, candidate = PausedGame(), plan()
        candidate["step_hours"] = 13
        with tempfile.TemporaryDirectory() as directory:
            result = NativeTurn(game, candidate, Path(directory) / "run", poll_interval=0).run()
        self.assertEqual(result["status"], "interrupted")
        self.assertEqual(result["clock_interruption"]["remaining_budget_hours"], 11)
        self.assertEqual(result["clock_interruption"]["clock"]["remaining_hours"], 4)
        self.assertEqual(sum(p.startswith("step ") for _, p, _ in game.calls), 1)
        self.assertFalse(any(p.startswith("save ") for _, p, _ in game.calls))

    def test_watchdog_bounds_each_chunk_and_a_settled_chunk_survives_expiry(self):
        game, candidate = FakeGame(), plan()
        candidate["step_hours"] = 13
        with tempfile.TemporaryDirectory() as directory:
            result = NativeTurn(game, candidate, Path(directory) / "run", timeout=0, poll_interval=0).run()
        self.assertEqual(result["status"], "completed")
        self.assertEqual([int(payload.split()[1]) for op, payload, _ in game.calls
                          if op == "native_clock_v1" and payload.startswith("step ")], [6, 6, 1])

    def test_unsettled_watchdog_expiry_records_stopped_and_writes_no_result(self):
        class RunningGame(FakeGame):
            def call(self, op, payload="", **kwargs):
                if op == "native_control_v1" and payload.startswith("status") and any(
                        op2 == "native_clock_v1" and payload2.startswith("step ") for op2, payload2, _ in self.calls):
                    state = super().call(op, payload, **kwargs)["state"]
                    state["paused"] = False
                    return {"ok": True, "state": state}
                return super().call(op, payload, **kwargs)
        game, candidate = RunningGame(), plan()
        candidate["step_hours"] = 13
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "run"
            with self.assertRaises(TimeoutError):
                NativeTurn(game, candidate, output, timeout=0, poll_interval=0).run()
            self.assertFalse((output / "result.json").exists())
            events = [json.loads(row) for row in (output / "audience_facts.jsonl").read_text(encoding="utf-8").splitlines() if row]
            stopped = [row for row in events if row["event"] == "stopped"]
            self.assertEqual(len(stopped), 1)
            self.assertTrue(stopped[0]["reconcile_required"])

    def test_pending_event_stops_at_boundary_without_another_step(self):
        game, candidate = FakeGame(), plan()
        candidate["step_hours"] = 13
        def pending(turn, controls):
            return {"availability": "supported", "pending": [{"id": "decision"}] if turn.date_raw > 60762746 else []}
        with tempfile.TemporaryDirectory() as directory:
            result = NativeTurn(game, candidate, Path(directory) / "run", event_provider=pending, poll_interval=0).run()
        self.assertEqual(result["clock_interruption"]["reason"], "pending_decision")
        self.assertEqual(result["clock_interruption"]["remaining_budget_hours"], 7)
        self.assertEqual(sum(p.startswith("step ") for _, p, _ in game.calls), 1)
        self.assertFalse(any("select" in p or p.startswith("save ") for _, p, _ in game.calls))

    def test_public_war_edge_completes_shorter_turn_and_preserves_sealed_plan(self):
        game, candidate = FakeGame(), plan()
        candidate["step_hours"] = 24
        def trajectory(turn, controls):
            return {"date_raw": turn.date_raw, "actions": {}, "war_scope": "involving_planned_countries",
                    "public_wars": [{"first": "GER", "second": "FRA"}] if turn.date_raw > 60762746 else []}
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "run"
            result = NativeTurn(game, candidate, output, trajectory_provider=trajectory, poll_interval=0).run()
            self.assertEqual(json.loads((output / "plan.json").read_text()), candidate)
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["step_hours"], 6)
        self.assertEqual(result["requested_step_hours"], 24)
        self.assertEqual(result["early_end"]["reason"], "public_state_changed")
        self.assertTrue(result["early_end"]["details"]["war_changed"])
        self.assertEqual(result["remaining_budget_hours"], 18)
        self.assertEqual(sum(p.startswith("step ") for _, p, _ in game.calls), 1)
        self.assertTrue(any(p.startswith("save ") for _, p, _ in game.calls))
        self.assertEqual(candidate["step_hours"], 24)

    def test_controller_boundary_cannot_become_completed_early_turn(self):
        game, candidate = FakeGame(), plan()
        candidate["step_hours"] = 24
        def boundary(turn, controls):
            return {"controller_changed": turn.date_raw > 60762746}
        with tempfile.TemporaryDirectory() as directory:
            result = NativeTurn(game, candidate, Path(directory) / "run", boundary_observer=boundary, poll_interval=0).run()
        self.assertEqual(result["status"], "interrupted")
        self.assertEqual(result["clock_interruption"]["remaining_budget_hours"], 18)
        self.assertFalse(any(p.startswith("save ") for _, p, _ in game.calls))


if __name__ == "__main__": unittest.main()
