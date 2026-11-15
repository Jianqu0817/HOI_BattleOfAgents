"""Exercise the real player prompt path with offline model/game doubles."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from active_player import complete_active_turn, settings
from active_player_audit import audit_active_player
from model_trial import call_country, NATIVE_BRIEF_V6
from showrunner import settings as show_settings, model_settings
from test_native_observation import observe
from test_showrunner import CONFIG


COACH = {"enabled": True, "model_config": "configs/model.strategy_coach.json",
         "knowledge_file": "configs/knowledge/hoi4_strategy.md", "max_questions_per_turn": 2}


class ActivePlayerTests(unittest.TestCase):
    def setup_flow(self, root, responses, *, coach=False):
        own = {"country": "ITA", "date": "1939.8.14.12", "observation_id": "base"}
        show = {"active_player_tools": True, "player_tool_rounds": 4}
        if coach:
            show["strategy_coach"] = COACH
        messages = [{"role": "system", "content": "own private context"},
                    {"role": "user", "content": json.dumps({"task": "choose", "own_observation": own})}]
        self.calls = []

        def complete(directory, label, config, messages, phase, tag, required):
            path = Path(directory) / "model_calls" / (label + ".json")
            if path.exists():
                row = json.loads(path.read_text(encoding="utf-8"))
                self.assertEqual(row["messages"], messages)
                return row
            self.calls.append(label)
            value = responses(label, messages) if callable(responses) else responses.pop(0)
            row = {"messages": messages, "response": value, "phase": phase, "country": tag,
                   "request_config": model_settings(config), "metadata": {"response_id": label}}
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(row), encoding="utf-8")
            return row

        def project(observed, phase):
            return {"identity": copy.deepcopy(observed), "action_options": {}}

        self.complete = complete
        self.flow = lambda handler=None: complete_active_turn(root, "decision_ITA", CONFIG, messages,
            own, show, handler, {}, complete=complete, project=project,
            targets=lambda own: {}, fit=lambda x: x)
        return own, show

    def test_query_then_propose_then_decide_and_resume_without_resampling(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            final = {"identity": {"country": "ITA"}, "actions": [], "reason": "develop"}
            self.setup_flow(root, [{"queries": [{"collection": "catalog"}]},
                {"proposals": [{"type": "research.select", "args": {"slot_id": 0, "technology": "tools"}}]}, final])
            built = []

            def build(directory, tag, proposals, own):
                built.append(proposals)
                return {"observation": own, "results": {"country": tag, "status": "built", "accepted_candidates": [], "results": [], "system_notes": []}}

            with patch("native_information.query_bundle", return_value={"items": ["tools"]}), \
                    patch("native_proposals.proposal_delivery", side_effect=lambda x: x):
                first = self.flow(build)
                second = self.flow(build)
            self.assertEqual(first["response"], final)
            self.assertEqual(second["response"], final)
            self.assertEqual(len(self.calls), 3)
            self.assertEqual(len(built), 2)  # production callback reuses its journal
            source = json.loads((root / "model_calls/player_tools_ITA_2.json").read_text(encoding="utf-8"))
            self.assertEqual(json.loads(source["messages"][1]["content"])["own_tool_history"][0]["results"]["queries"], {"items": ["tools"]})

    def test_coach_two_independent_calls_and_third_question_feedback(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            self.setup_flow(root, [{"coach_questions": ["research?", "production?"]},
                {"coach_questions": ["third?"]}, {"actions": [], "reason": "wait"}], coach=True)
            with patch("strategy_coach.ask_coach", side_effect=lambda *a, **kw: {"question": a[2], "answer": "act"}) as coach:
                self.flow()
            self.assertEqual(coach.call_count, 2)
            self.assertTrue((root / "节目接口问题单.md").exists())
            final = json.loads((root / "model_calls/decision_ITA.json").read_text(encoding="utf-8"))
            payload = json.loads(final["messages"][1]["content"])
            self.assertEqual(payload["tool_budget"]["coach_questions_remaining"], 0)
            self.assertTrue(payload["own_interface_issues"])

    def test_rejected_query_is_returned_to_player_and_written_to_program(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            self.setup_flow(root, [{"queries": [{"collection": "bad"}]}, {"actions": [], "reason": "adjust"}])
            with patch("native_information.query_bundle", side_effect=ValueError("unknown collection bad")):
                self.flow()
            final = json.loads((root / "model_calls/decision_ITA.json").read_text(encoding="utf-8"))
            self.assertIn("unknown collection bad", final["messages"][1]["content"])
            self.assertIn("unknown collection bad", (root / "节目接口问题单.md").read_text(encoding="utf-8"))

    def test_blocked_native_build_never_turns_into_empty_success(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            self.setup_flow(root, [{"proposals": [{"type": "research.select", "args": {"slot_id": 0, "technology": "tools"}}]}])
            def blocked(*args):
                raise RuntimeError("pipe unavailable")
            with self.assertRaisesRegex(RuntimeError, "pipe unavailable"):
                self.flow(blocked)
            self.assertFalse((root / "model_calls/decision_ITA.json").exists())
            self.assertIn("pipe unavailable", (root / "节目接口问题单.md").read_text(encoding="utf-8"))

    def test_real_call_country_new_mode_and_legacy_mode_are_separate(self):
        own = observe("AUS")
        response = {"identity": {key: own[key] for key in ("match_id", "turn_id", "country", "date", "observation_id")}, "actions": [], "reason": "已有收益方案继续"}
        with tempfile.TemporaryDirectory() as folder:
            show = show_settings({"step_hours": 72, "action_limit": 6,
                "native_projection_version": NATIVE_BRIEF_V6, "active_player_tools": True}, ["AUS", "ITA"])
            with patch("model_trial.complete", return_value=(response, {"requested_model": CONFIG["model"]})):
                result = call_country(Path(folder), CONFIG, own, "decision", [], tags=["AUS", "ITA"], show_config=show)
            self.assertEqual(result["actions"], [])
            path = Path(folder) / "model_calls/player_tools_AUS_1.json"
            task = json.loads(json.loads(path.read_text(encoding="utf-8"))["messages"][1]["content"])["task"]
            self.assertIn("不行动会付出机会成本", task)
            self.assertNotIn("本轮未开放该操作", json.loads(path.read_text(encoding="utf-8"))["messages"][0]["content"])
            self.assertNotIn("软件处理一次后", task)
            self.assertNotIn("目标没有足够依据时不要提议", task)
            self.assertFalse((Path(folder) / "model_calls/native_request_AUS.json").exists())
            self.assertFalse(settings({})["enabled"])

    def test_real_query_build_seal_and_offline_replay(self):
        from test_native_proposals import proposal_observation, ProposalGame
        from native_campaign import campaign_proposal_handler
        from verify_native_campaign import Audit
        own, raw = proposal_observation()
        show = show_settings({"step_hours": 72, "action_limit": 2,
            "native_projection_version": NATIVE_BRIEF_V6, "active_player_tools": True}, ["AUS", "ITA"])
        def answer(config, messages):
            payload = json.loads(messages[1]["content"])
            if payload.get("own_proposal_results"):
                value = {**payload["own_observation"]["identity"], "actions": payload["own_proposal_results"]["accepted_candidates"], "reason": "取得合法调动"}
            elif payload.get("own_tool_history"):
                value = {"proposals": [{"type": "division.move", "args": {"unit_id": 7, "target": 11}}]}
            else:
                value = {"queries": [{"collection": "actions", "action_type": "division.move"}]}
            return value, {"requested_model": CONFIG["model"]}
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            game = ProposalGame(root / "native_requests")
            builder = campaign_proposal_handler(game, {"manifest": {"restored_country": "AUS"},
                "snapshots": {"AUS": raw}, "map_context": {}}, root, 1, ["AUS", "ITA"])
            sink = {"AUS": own}
            with patch("model_trial.complete", side_effect=answer) as model:
                decision = call_country(root, CONFIG, own, "decision", [], tags=["AUS", "ITA"],
                    show_config=show, proposal_handler=builder, observation_sink=sink)
                call_country(root, CONFIG, own, "decision", [], tags=["AUS", "ITA"],
                    show_config=show, proposal_handler=builder, observation_sink={"AUS": own})
            self.assertEqual(model.call_count, 3)
            self.assertEqual(len(decision["actions"]), 1)
            calls = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in (root / "model_calls").glob("*.json")}
            audit = Audit(root)
            self.assertTrue(audit_active_player(audit, root, "AUS", CONFIG, show, own, sink["AUS"], calls, "test"), audit.checks)
            forged = copy.deepcopy(calls)
            payload = json.loads(forged["player_tools_AUS_2"]["messages"][1]["content"])
            payload["own_tool_history"][0]["results"]["queries"] = {"forged": True}
            forged["player_tools_AUS_2"]["messages"][1]["content"] = json.dumps(payload, ensure_ascii=False)
            self.assertFalse(audit_active_player(audit, root, "AUS", CONFIG, show, own, sink["AUS"], forged, "tampered"))

    def test_real_coach_does_not_receive_player_context(self):
        own = observe("AUS")
        show = show_settings({"step_hours": 72, "action_limit": 2,
            "native_projection_version": NATIVE_BRIEF_V6, "active_player_tools": True,
            "strategy_coach": COACH}, ["AUS", "ITA"])
        captured = []
        def answer(config, messages):
            if "纯攻略顾问" in messages[0]["content"]:
                captured.append(messages)
                value = {"answer": "让工业服务准备目标", "opportunities": [
                    {"action": "安排科研", "benefit": "发展能力", "check": "可用科技"},
                    {"action": "分配工厂", "benefit": "补齐装备", "check": "资源库存"}]}
            else:
                payload = json.loads(messages[1]["content"])
                value = ({**payload["own_observation"]["identity"], "actions": [], "reason": "继续已有效计划"}
                    if payload.get("own_strategy_advice") else {"coach_questions": ["和平准备期先做什么？", "如何取舍工厂建设？"]})
            return value, {"requested_model": config["model"]}
        with tempfile.TemporaryDirectory() as folder, patch("model_trial.complete", side_effect=answer):
            root = Path(folder)
            call_country(root, CONFIG, own, "decision", [], private={"sent": [], "received": [{"message": "VERY_PRIVATE"}]},
                tags=["AUS", "ITA"], show_config=show)
            self.assertEqual(len(captured), 2)
            self.assertTrue(all("VERY_PRIVATE" not in json.dumps(m) for m in captured))
            self.assertTrue(all(len(m) == 2 for m in captured))
            from campaign import model_usage
            self.assertEqual(model_usage(root)["calls"], 4)  # two player + two advisor, no derived duplication

    def test_episode_includes_private_problem_and_advice(self):
        import test_episode
        from player_incidents import record_issue, write_program_notes
        from episode import collect_episode, export_episode
        fixture = test_episode.EpisodeTests()
        fixture.setUp()
        self.addCleanup(fixture.temp.cleanup)
        record_issue(fixture.trial, "GER", "query", "目录查询失败", key="query1")
        write_program_notes(fixture.trial)
        fixture.put(fixture.trial / "model_calls/coach_GER_1.json", {"phase": "strategy_coach", "country": "GER",
            "messages": [{"role": "system", "content": "guide"}, {"role": "user", "content": "先做什么"}],
            "response": {"answer": "补齐科研", "opportunities": []}})
        events = collect_episode(fixture.trial, fixture.turn)["events"]
        problems = [e for e in events if e["kind"] in {"interface_issue", "strategy_advice"}]
        self.assertEqual(len(problems), 2)
        self.assertTrue(all(e["visibility"] == "private" for e in problems))
        output = fixture.root / "new_episode"
        export_episode(fixture.trial, fixture.turn, output)
        self.assertIn("目录查询失败", (output / "shotlist.md").read_text(encoding="utf-8"))
        self.assertIn("攻略顾问", (output / "timeline.csv").read_text(encoding="utf-8-sig"))

    def test_full_two_player_active_prompt_and_audit(self):
        from datetime import datetime, timezone
        from itertools import count
        from model_trial import decide
        from test_showrunner import intent
        from test_native_proposals import proposal_observation, CampaignProposalGame
        from native_campaign import campaign_proposal_handler
        from verify_native_campaign import Audit, audit_players
        sequence = count(1)
        show = show_settings({"native_projection_version": NATIVE_BRIEF_V6, "action_limit": 1,
            "active_player_tools": True, "referee_model": CONFIG}, ["AUS", "ITA"])
        fixtures = {tag: proposal_observation(tag) for tag in ("AUS", "ITA")}
        observed = {tag: pair[0] for tag, pair in fixtures.items()}
        def answer(config, messages):
            payload = json.loads(messages[1]["content"])
            if "countries" in payload and "rules" in payload:
                value = {"reviews": [{"country": row["country"], "request_sha256": row["request_sha256"],
                    "approved": True, "reason": "exact"} for row in payload["countries"]]}
            else:
                own = payload["own_observation"]; tag = own["identity"]["country"]
                if own["phase"] == "intent": value = intent(tag)
                elif own["phase"] == "diplomacy": value = {"country": tag, "message": "共同准备"}
                elif own["phase"] == "private": value = {"country": tag, "to": None, "message": ""}
                elif tag == "AUS" and not payload.get("own_tool_history"):
                    value = {"queries": [{"collection": "units", "limit": 1}]}
                elif tag == "AUS" and not payload.get("own_proposal_results"):
                    value = {"proposals": [{"type": "focus.select", "args": {"focus": "AUS_focus"}}]}
                else: value = {**own["identity"], "actions": payload.get("own_proposal_results", {}).get("accepted_candidates", []), "reason": "推进国家收益"}
            stamp = datetime.now(timezone.utc).isoformat()
            return value, {"requested_model": config["model"], "returned_model": config["model"],
                "response_id": "active-" + str(next(sequence)), "started_at": stamp, "ended_at": stamp,
                "usage": {"prompt_tokens": 10, "completion_tokens": 10, "total_tokens": 20}, "elapsed_seconds": .01}
        with tempfile.TemporaryDirectory() as folder, patch("model_trial.complete", side_effect=answer):
            trial = Path(folder); (trial / "observations").mkdir()
            for tag, own in observed.items():
                (trial / "observations" / (tag + ".json")).write_text(json.dumps(own), encoding="utf-8")
            handler = campaign_proposal_handler(CampaignProposalGame(trial / "journals"),
                {"manifest": {"restored_country": "AUS"}, "snapshots": {tag: pair[1] for tag, pair in fixtures.items()}}, trial, 1, ["AUS", "ITA"])
            decide(trial, CONFIG, ["AUS", "ITA"], communication_rounds=2, private_diplomacy=True,
                show_config=show, proposal_handler=handler)
            observed = {tag: json.loads((trial / "observations" / (tag + ".json")).read_text(encoding="utf-8")) for tag in observed}
            result = json.loads((trial / "decision_result.json").read_text(encoding="utf-8"))
            audit = Audit(trial)
            audit_players(audit, trial, {"countries": ["AUS", "ITA"], "communication_rounds": 2, "model": CONFIG, "show": show},
                observed, result, "active", projection_version=NATIVE_BRIEF_V6)
            self.assertFalse([row for row in audit.checks if row["status"] != "passed"], audit.checks)


if __name__ == "__main__":
    unittest.main()
