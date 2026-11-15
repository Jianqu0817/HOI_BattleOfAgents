"""Offline integration of agenda, published counts and real native query adapters."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from activity_public import public_activity_event, project_activity_event
from combat_boundary import CombatBoundary, audit_combat_boundaries
from native_turn import NativeTurn
from test_native_turn import FakeGame, plan
from own_battle_information import OPERATION, SCHEMA, SOURCE, SCOPE


class BattleGame(FakeGame):
    def __init__(self, existing=False, fail=False):
        super().__init__()
        self.start = self.date
        self.existing = existing
        self.fail = fail

    def call(self, operation, payload="", *, request_id):
        if operation != OPERATION:
            return super().call(operation, payload, request_id=request_id)
        self.calls.append((operation, payload, request_id))
        if self.fail:
            raise RuntimeError("own battle reader unavailable")
        _, tag, date = payload.split()
        assert tag == self.played
        battle = tag == "AUS" and (self.existing or self.date > self.start)
        return {"ok": True, "schema": SCHEMA, "source": SOURCE, "scope": SCOPE,
                "country": tag, "date_raw": int(date), "paused": True, "fixed_point_scale": 100000,
                "battles": [{"battle_handle": "0x100000001", "province_id": 11,
                             "actual_combat_width_raw": 8000000}] if battle else []}


class PacingDensityTests(unittest.TestCase):
    def test_cold_resume_restores_previous_boundary_and_detects_a_new_battle(self):
        game = BattleGame(); candidate = plan()
        tags = [r['tag'] for r in candidate['countries']]
        candidate.update(step_hours=24, clock_policy={'combat_start_interrupt': True, 'chunk_hours': 6})
        with tempfile.TemporaryDirectory() as folder:
            runner = NativeTurn(game, candidate, Path(folder)/'run', boundary_observer=CombatBoundary(tags), poll_interval=0)
            runner.run()
            controls = {tag: runner.country(tag, ai_off=True) for tag in tags}
            history = copy.deepcopy(runner.events)
            resumed = CombatBoundary(tags)(runner, controls)
            self.assertFalse(resumed['combat_observation']['initial_baseline'])
            self.assertFalse(resumed['combat_started'])
            # Interruption happened after the step but before sampling its new
            # battle: the last durable observation is still the old empty list.
            boundaries = [r for r in history if r.get('event') == 'public_boundary_observation']
            runner.events = [r for r in history if r is not boundaries[-1]]
            resumed = CombatBoundary(tags)(runner, controls)
            self.assertFalse(resumed['combat_observation']['initial_baseline'])
            self.assertTrue(resumed['combat_started'])

    def test_native_reader_first_battle_stops_at_chunk_and_reconstructs(self):
        game = BattleGame();candidate = plan()
        candidate.update(step_hours=24, clock_policy={"combat_start_interrupt": True, "chunk_hours": 6})
        observer = CombatBoundary([r["tag"] for r in candidate["countries"]])
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "run"
            result = NativeTurn(game, candidate, output, boundary_observer=observer, poll_interval=0).run()
            self.assertEqual(result["step_hours"], 6)
            self.assertEqual(result["remaining_budget_hours"], 18)
            self.assertEqual(game.played, "AUS")
            facts = [json.loads(line) for line in (output / "audience_facts.jsonl").read_text(encoding="utf-8").splitlines()]
            from verify_native_campaign import Audit
            audit = Audit(output)
            audit_combat_boundaries(audit, facts, candidate, "combat")
            self.assertTrue(audit.checks)
            self.assertTrue(all(r["status"] == "passed" for r in audit.checks), audit.checks)
            tampered = copy.deepcopy(facts)
            row = next(r for r in tampered if r.get("event") == "public_boundary_observation" and r["observation"]["combat_started"])
            row["observation"]["combat_observation"]["battle_handles"]["AUS"] = []
            audit2 = Audit(output)
            audit_combat_boundaries(audit2, tampered, candidate, "tamper")
            self.assertTrue(any(r["status"] == "failed" for r in audit2.checks))

    def test_ongoing_battle_is_not_a_new_edge(self):
        game = BattleGame(existing=True);candidate = plan()
        candidate.update(step_hours=24, clock_policy={"combat_start_interrupt": True, "chunk_hours": 6})
        with tempfile.TemporaryDirectory() as folder:
            result = NativeTurn(game, candidate, Path(folder) / "run",
                boundary_observer=CombatBoundary([r["tag"] for r in candidate["countries"]]), poll_interval=0).run()
            self.assertEqual(result["step_hours"], 24)
            self.assertFalse(result.get("early_end"))

    def test_reader_failure_is_not_empty_battlefield(self):
        game = BattleGame(fail=True);candidate = plan()
        candidate.update(step_hours=24, clock_policy={"combat_start_interrupt": True})
        with tempfile.TemporaryDirectory() as folder, self.assertRaisesRegex(RuntimeError, "reader unavailable"):
            NativeTurn(game, candidate, Path(folder) / "run",
                boundary_observer=CombatBoundary([r["tag"] for r in candidate["countries"]]), poll_interval=0).run()
        self.assertEqual(game.date, game.start)
        self.assertEqual(game.played, "AUS")

    def test_published_activity_contains_counts_not_secret_orders(self):
        result = {"match_id": "test", "turn_id": 2, "final_save": {"parsed_date": "1939.9.1.12"},
            "actions": [{"country": "GER", "status": "applied", "verification": {"verified": True},
                         "action": {"type": "division.move", "args": {"SECRET_TARGET": 123}}},
                        {"country": "ITA", "status": "unknown", "verification": {"verified": False}}]}
        row = public_activity_event(result, ["GER", "ITA"], {"ITA": 1})
        self.assertNotIn("SECRET", json.dumps(row))
        self.assertEqual(row["facts"]["countries"][0]["confirmed_new_actions"], 1)
        self.assertEqual(row["facts"]["countries"][1]["attempted_new_actions"], 1)
        row["facts"]["secret"] = "SECRET"
        row["facts"]["countries"][0]["targets"] = "SECRET"
        self.assertNotIn("SECRET", json.dumps(project_activity_event(row)))
        row["facts"]["countries"][0]["unconfirmed_new_actions"] = 3
        with self.assertRaises(ValueError): project_activity_event(row)

    def test_density_config_loads_with_existing_batch_budget(self):
        from campaign import load_config
        config = load_config(Path(__file__).resolve().parents[1] / "configs/campaign.axis-density.example.json")
        self.assertEqual(config["communication_rounds"], 3)
        self.assertEqual(config["action_limit"], 6)
        self.assertEqual(config["clock_policy"]["peace_hours"], 288)
        self.assertEqual(config["clock_policy"]["war_hours"], 24)
        self.assertEqual(config["show"]["strategy_coach"]["max_questions_per_turn"], 2)
        self.assertTrue(config["show"]["turn_agenda"])
        self.assertIn("聚合数量", config["show"]["common_rules"])

    def test_campaign_wires_private_agendas_reports_and_public_counts(self):
        from native_campaign import run_campaign
        from model_trial import NATIVE_BRIEF_V6
        from showrunner import settings
        from test_showrunner import CONFIG, intent
        from datetime import datetime, timezone
        from itertools import count
        from verify_native_campaign import Audit, audit_players
        from test_native_proposals import proposal_snapshot, CampaignProposalGame, FakeCampaignTurn, STATE, MAP
        tags = ["AUS", "ITA"]
        show = settings({"native_projection_version": NATIVE_BRIEF_V6, "action_limit": 6,
            "step_hours": 1, "intents": True, "private_replies": True, "active_player_tools": True,
            "referee_model": CONFIG, "micro_diplomacy": True, "turn_agenda": True, "publish_activity_counts": True}, tags)
        config = {"execution_backend": "native", "turn_limit": 1, "countries": tags, "model": CONFIG,
            "communication_rounds": 3, "step_hours": 1, "scoring": {}, "show": show, "model_commentary": False}
        initial = {"snapshots": {tag: proposal_snapshot(tag) for tag in tags}, "state": copy.deepcopy(STATE),
            "map_context": copy.deepcopy(MAP), "observations": {tag: {"country": tag, "date": "1936.5.24.4",
                "date_raw": 100, "army": {}, "divisions": []} for tag in tags},
            "manifest": {"date_raw": 100, "restored_country": "AUS", "capture_id": "fake"}}
        for raw in initial["snapshots"].values():
            raw["management_native"]["research_focus"]["state"]["ok"] = True
        after = copy.deepcopy(initial);after["manifest"]["date_raw"] = 101
        for tag in tags:
            after["snapshots"][tag]["date"] = "1936.5.24.5"
            after["observations"][tag].update(date="1936.5.24.5", date_raw=101)
        captures = iter([initial, after])
        def capture(*args, **kwargs):
            value = next(captures);output = Path(args[2]);output.mkdir(parents=True, exist_ok=True)
            for name, key in [("snapshots.json", "snapshots"), ("world.json", "state"), ("observations.json", "observations"), ("capture.json", "manifest")]:
                (output / name).write_text(json.dumps(value[key]), encoding="utf-8")
            return value
        seen = [];sequence = count(1)
        def answer(model, messages):
            stamp = datetime.now(timezone.utc).isoformat()
            payload = json.loads(messages[1]["content"])
            meta = {"requested_model": CONFIG["model"], "returned_model": CONFIG["model"],
                    "response_id": "density-" + str(next(sequence)), "started_at": stamp, "ended_at": stamp,
                    "usage": {"prompt_tokens": 10, "completion_tokens": 10, "total_tokens": 20}, "elapsed_seconds": .01}
            if "countries" in payload and "rules" in payload:
                return {"reviews": [{"country": r["country"], "request_sha256": r["request_sha256"], "approved": True, "reason": "exact"} for r in payload["countries"]]}, meta
            own = payload["own_observation"];tag = own["identity"]["country"]
            if own.get("phase") == "intent": return intent(tag), meta
            if own.get("phase") == "diplomacy": return {"country": tag, "message": "已明确本轮准备与合作条件"}, meta
            if own.get("phase") == "private": return {"country": tag, "to": None, "message": ""}, meta
            seen.append(payload)
            if payload.get("own_proposal_results"):
                return {**own["identity"], "actions": payload["own_proposal_results"]["accepted_candidates"], "reason": "推进有收益的调防"}, meta
            if tag == "AUS": return {"proposals": [{"type": "division.move", "args": {"unit_id": 7, "target": 11}}]}, meta
            return {**own["identity"], "actions": [], "reason": "保留已有效部署，本轮先核对科研和补给需求"}, meta
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder);game = CampaignProposalGame(root / "requests")
            with patch("native_campaign.ROOT", root), patch("native_campaign.load_config", return_value=config), \
                    patch("native_campaign.NativeGame", return_value=game), patch("native_campaign.load_model_environment"), \
                    patch("native_campaign.key_envs", return_value=[]), patch("native_campaign.static_context", return_value=MAP), \
                    patch("native_campaign.capture", side_effect=capture), patch("native_campaign.turn_show_config", side_effect=lambda *args: copy.deepcopy(show)), \
                    patch("native_campaign.NativeTurn", FakeCampaignTurn), patch("native_campaign.post_seal", return_value={}), \
                    patch("native_campaign.export_episode"), patch("scoreboard.score", return_value={}), \
                    patch("model_trial.complete", side_effect=answer):
                manifest = run_campaign("density", "unused", 123, "unused")
            campaign = root / "runs/campaigns/density";trial = campaign / "trials/turn_001"
            self.assertEqual(manifest["status"], "completed")
            self.assertEqual(len(json.loads((trial / "public_diplomacy.json").read_text(encoding="utf-8"))), 6)
            for tag in tags:
                self.assertTrue((trial / f"turn_agendas/{tag}.json").exists())
                self.assertTrue((trial / f"density_reports/{tag}.json").exists())
            for payload in seen:
                self.assertEqual(payload["own_turn_agenda"]["country"], payload["own_observation"]["identity"]["country"])
            events = json.loads((campaign / "turns/turn_001/public_events.json").read_text(encoding="utf-8"))
            stats = next(e for e in events if e["kind"] == "activity_summary")
            self.assertEqual(stats["facts"]["countries"][0]["confirmed_new_actions"], 1)
            self.assertNotIn("target", json.dumps(stats))
            observed = {tag: json.loads((trial / f"observations/{tag}.json").read_text(encoding="utf-8")) for tag in tags}
            decisions = json.loads((trial / "decision_result.json").read_text(encoding="utf-8"))
            audit = Audit(trial)
            audit_players(audit, trial, config, observed, decisions, "density", projection_version=NATIVE_BRIEF_V6)
            self.assertFalse([row for row in audit.checks if row["status"] != "passed"], audit.checks)

    def test_missing_combat_module_stops_before_player_calls_and_records_problem(self):
        from native_campaign import run_campaign
        from model_trial import NATIVE_BRIEF_V6
        from test_showrunner import CONFIG
        config = {"execution_backend": "native", "turn_limit": 1, "countries": ["AUS", "ITA"],
                  "model": CONFIG, "communication_rounds": 3, "step_hours": 288,
                  "show": {"native_projection_version": NATIVE_BRIEF_V6},
                  "clock_policy": {"combat_start_interrupt": True}, "model_commentary": False}
        from unittest.mock import Mock
        game = Mock();game.call.side_effect = RuntimeError("operation not registered")
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with patch("native_campaign.ROOT", root), patch("native_campaign.load_config", return_value=config), \
                    patch("native_campaign.NativeGame", return_value=game), patch("model_trial.complete") as model, \
                    self.assertRaisesRegex(RuntimeError, "operation not registered"):
                run_campaign("missing_reader", "unused", 123, "unused")
            model.assert_not_called()
            campaign = root / "runs/campaigns/missing_reader"
            self.assertIn("operation not registered", (campaign / "节目接口问题单.md").read_text(encoding="utf-8"))
            self.assertEqual(json.loads((campaign / "manifest.json").read_text(encoding="utf-8"))["status"], "needs_inspection")

    def test_agenda_and_density_export_as_private_evidence(self):
        import test_episode
        from episode import export_episode
        from turn_agenda import decision_density_report
        fixture = test_episode.EpisodeTests();fixture.setUp();self.addCleanup(fixture.temp.cleanup)
        agenda = {"country": "GER", "priority_items": [{"why": "科研槽空闲", "desired_action": "安排研究"}]}
        fixture.put(fixture.trial / "turn_agendas/GER.json", agenda)
        fixture.put(fixture.trial / "density_reports/GER.json", decision_density_report(fixture.requests["GER"], agenda))
        output = fixture.root / "density_episode"
        export_episode(fixture.trial, fixture.turn, output)
        episode = json.loads((output / "episode.json").read_text(encoding="utf-8"))
        rows = [r for r in episode["events"] if r["kind"] in {"turn_agenda", "decision_density"}]
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(r["visibility"] == "private" for r in rows))
        self.assertIn("非执行结果", (output / "shotlist.md").read_text(encoding="utf-8"))

    def test_micro_profile_keeps_tactical_review_to_one_briefing(self):
        from model_trial import decide, NATIVE_BRIEF_V6
        from showrunner import settings
        from test_showrunner import CONFIG, intent
        from test_native_observation import observe
        tags = ["AUS", "ITA"]
        show = settings({"micro_diplomacy": True, "operation_window_hours": 72,
            "review_mode": "tactical", "tactical_briefings": True, "strict_public_context": True,
            "table_host": True, "operation_anchor_turn": 1,
            "operation_anchors": {tag: {"turn_id": 1, "intent": intent(tag),
                "decision": {"country": tag, "reason": "既有推进", "actions": []}} for tag in tags},
            "native_projection_version": NATIVE_BRIEF_V6}, tags)
        def answer(config, messages):
            p = json.loads(messages[1]["content"]);meta = {"requested_model": config["model"]}
            if "countries" in p and "rules" in p:
                return {"reviews": [{"country": r["country"], "request_sha256": r["request_sha256"], "approved": True, "reason": "exact"} for r in p["countries"]]}, meta
            tag = p["own_observation"]["identity"]["country"]
            if "记录一份简短私密决策摘要" in p["task"]: return intent(tag), meta
            if "一轮同步公开作战通报" in p["task"]: return {"country": tag, "message": "既有任务继续，按新观察复议"}, meta
            return {**p["own_observation"]["identity"], "actions": [], "reason": "保留有效任务，本轮复核补给"}, meta
        with tempfile.TemporaryDirectory() as folder, patch("model_trial.complete", side_effect=answer):
            root = Path(folder);(root / "observations").mkdir()
            for tag in tags:
                (root / f"observations/{tag}.json").write_text(json.dumps(observe(tag)), encoding="utf-8")
            decide(root, CONFIG, tags, communication_rounds=3, private_diplomacy=True, show_config=show)
            result = json.loads((root / "decision_result.json").read_text(encoding="utf-8"))
            public = json.loads((root / "public_diplomacy.json").read_text(encoding="utf-8"))
            self.assertEqual(len(public), 2)
            self.assertEqual(result["communication_rounds"], 1)
            self.assertFalse((root / "model_calls/public_host.json").exists())


if __name__ == "__main__":
    unittest.main()
