"""Opt-in micro diplomacy: real routing, frozen replay and audit, entirely offline."""
import copy
from datetime import datetime, timezone
from itertools import count
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from model_trial import call_country, country_messages, decide, NATIVE_BRIEF_V6
from showrunner import settings, micro_diplomacy_task
from story_channels import public_commentary_messages, public_context, project_audience_asides
from test_showrunner import CONFIG, intent
from test_native_observation import observe
from verify_native_campaign import Audit, audit_players, audit_performance


TAGS = ["AUS", "ITA"]


class MicroDiplomacyTests(unittest.TestCase):
    def test_opt_in_contract_and_private_projection(self):
        own = observe()
        old = country_messages(own, "diplomacy", [], public_round=2)
        self.assertIn("第二轮公开沟通", old[1]["content"])
        with self.assertRaisesRegex(ValueError, "communication_rounds=3"):
            decide(Path("unused"), CONFIG, TAGS, show_config={"micro_diplomacy": True}, communication_rounds=2)
        for key in ("micro_diplomacy", "audience_asides"):
            with self.assertRaises(ValueError): settings({key: "yes"}, TAGS)
        for raw in (["我的感觉"], [], ["one", "two"], "invalid", ["x" * 121]):
            value = {"country": "AUS", "message": "公开", "audience_asides": raw}
            original = copy.deepcopy(value)
            projected, receipt = project_audience_asides(value)
            self.assertEqual(value, original)
            self.assertNotIn("audience_asides", projected)
            self.assertEqual(receipt["raw"], raw)
        show = settings({"active_player_tools": True, "native_projection_version": NATIVE_BRIEF_V6,
                         "turn_agendas": {"AUS": {"private": "OWN_AGENDA"}, "ITA": {"private": "OTHER_AGENDA"}},
                         "strict_public_context": True}, TAGS)
        with tempfile.TemporaryDirectory() as folder, patch("model_trial.complete", return_value=(intent("AUS"), {})):
            root = Path(folder)
            call_country(root, CONFIG, own, "intent", [], tags=TAGS, show_config=show)
            payload = json.loads(json.loads((root / "model_calls/intent_AUS.json").read_text(encoding="utf-8"))["messages"][1]["content"])
            self.assertEqual(payload["own_turn_agenda"], {"private": "OWN_AGENDA"})
            self.assertNotIn("OTHER_AGENDA", json.dumps(payload))
            projected = public_context(country_messages(own, "diplomacy", []), own)
            self.assertNotIn("AGENDA", json.dumps(projected))

    def test_public_activity_is_aggregate_only_and_host_uses_actual_cast(self):
        own = observe()
        own["public_board"] = [{"id": "activity-1", "kind": "activity_summary", "visibility": "public",
            "observed_date": own["date"], "source": {"kind": "native_confirmed_activity_counts", "private": "SOURCE_SECRET"},
            "facts": {"turn_id": 1, "secret": "FACT_SECRET", "countries": [{"country": "AUS", "confirmed_new_actions": 0,
                "interface_issue_count": 1, "targets": "TARGET_SECRET", "reason": "REASON_SECRET"}]}}]
        public = [{"country": tag, "round": 1, "message": "公开提议"} for tag in TAGS]
        messages = public_commentary_messages(own, public, show={"table_host": True, "micro_diplomacy": True})
        text = json.dumps(messages, ensure_ascii=False)
        self.assertNotIn("SECRET", text)
        self.assertIn("2个参赛国", text)
        self.assertIn("零操作且有接口失败不能扣怯战帽子", text)
        board = json.loads(messages[1]["content"])["public_board"]
        self.assertEqual(board[0]["facts"]["countries"], [{"country": "AUS", "confirmed_new_actions": 0, "interface_issue_count": 1}])

    def test_three_round_host_asides_agenda_resume_and_full_audit(self):
        from test_native_proposals import proposal_observation, CampaignProposalGame
        from native_campaign import campaign_proposal_handler
        from performance import post_seal
        fixtures = {tag: proposal_observation(tag) for tag in TAGS}
        observed = {tag: pair[0] for tag, pair in fixtures.items()}
        show = settings({"native_projection_version": NATIVE_BRIEF_V6, "action_limit": 1,
            "active_player_tools": True, "strict_public_context": True, "micro_diplomacy": True,
            "audience_asides": True, "table_host": True, "referee_model": CONFIG,
            "turn_agendas": {tag: {"country": tag, "goal": "AGENDA_" + tag} for tag in TAGS}}, TAGS)
        actual = []
        fail = [True]
        sequence = count(1)
        def answer(config, messages):
            payload = json.loads(messages[1]["content"])
            if "countries" in payload and "rules" in payload:
                value = {"reviews": [{"country": row["country"], "request_sha256": row["request_sha256"],
                    "approved": True, "reason": "exact"} for row in payload["countries"]]}
                label = "referee"
            elif payload.get("visibility") == "public":
                self.assertNotIn("AGENDA_", json.dumps(payload))
                self.assertNotIn("ASIDE_CANARY", json.dumps(payload))
                self.assertNotIn("SECRET_GOAL", json.dumps(payload))
                value = {"commentary": [{"ref": payload["public_diplomacy"][0]["id"], "text": "主持追问具体条件"}]}
                label = "host"
            else:
                own = payload["own_observation"]; tag = own["identity"]["country"]
                phase = own.get("phase", "diplomacy")
                label = phase + "_" + tag
                if phase in ("intent", "decision"):
                    self.assertEqual(payload["own_turn_agenda"], show["turn_agendas"][tag])
                    self.assertNotIn("AGENDA_" + next(t for t in TAGS if t != tag), json.dumps(payload))
                if phase == "intent": value = intent(tag)
                elif phase == "diplomacy":
                    self.assertNotIn("AGENDA_", json.dumps(payload))
                    self.assertNotIn("ASIDE_CANARY", json.dumps(payload))
                    count_previous = len(payload["public_diplomacy"])
                    number = count_previous // len(TAGS) + 1
                    self.assertIn(micro_diplomacy_task(number), payload["task"])
                    self.assertEqual({row["round"] for row in payload["public_diplomacy"]}, set(range(1, number)))
                    if number > 1:
                        self.assertEqual(len(payload["public_host_messages"]), 1)
                    label += "_" + str(number)
                    if number == 3 and tag == "ITA" and fail[0]:
                        fail[0] = False
                        raise RuntimeError("interrupted third round")
                    value = {"country": tag, "message": f"公开{number}轮{tag}", "audience_asides": ["ASIDE_CANARY_" + tag]}
                elif phase == "private": value = {"country": tag, "to": None, "message": ""}
                elif tag == "AUS" and not payload.get("own_tool_history"):
                    value = {"proposals": [{"type": "focus.select", "args": {"focus": "AUS_focus"}}]}
                else: value = {**own["identity"], "actions": payload.get("own_proposal_results", {}).get("accepted_candidates", []), "reason": "收益"}
            actual.append(label)
            stamp = datetime.now(timezone.utc).isoformat()
            return value, {"requested_model": config["model"], "returned_model": config["model"],
                "response_id": "micro-" + str(next(sequence)), "started_at": stamp, "ended_at": stamp,
                "usage": {"prompt_tokens": 10, "completion_tokens": 10, "total_tokens": 20}, "elapsed_seconds": .01}
        with tempfile.TemporaryDirectory() as folder, patch("model_trial.complete", side_effect=answer):
            trial = Path(folder); (trial / "observations").mkdir()
            for tag, own in observed.items():
                (trial / "observations" / (tag + ".json")).write_text(json.dumps(own), encoding="utf-8")
            handler = campaign_proposal_handler(CampaignProposalGame(trial / "journals"),
                {"manifest": {"restored_country": "AUS"}, "snapshots": {tag: pair[1] for tag, pair in fixtures.items()}}, trial, 1, TAGS)
            with self.assertRaisesRegex(RuntimeError, "interrupted third round"):
                decide(trial, CONFIG, TAGS, communication_rounds=3, private_diplomacy=True, show_config=show, proposal_handler=handler)
            decide(trial, CONFIG, TAGS, resume=True, communication_rounds=3, private_diplomacy=True, show_config=show, proposal_handler=handler)
            self.assertEqual(actual.count("host"), 1)
            self.assertEqual(actual.count("diplomacy_AUS_1"), 1)
            self.assertEqual(actual.count("diplomacy_ITA_2"), 1)
            for tag in TAGS:
                for number in (1, 2, 3): self.assertEqual(actual.count(f"diplomacy_{tag}_{number}"), 1)
            observed = {tag: json.loads((trial / "observations" / (tag + ".json")).read_text(encoding="utf-8")) for tag in TAGS}
            result = json.loads((trial / "decision_result.json").read_text(encoding="utf-8"))
            public = json.loads((trial / "public_diplomacy.json").read_text(encoding="utf-8"))
            self.assertEqual(len(public), 6)
            self.assertNotIn("ASIDE_CANARY", json.dumps(public))
            self.assertEqual(len(list((trial / "audience_asides").glob("*.json"))), 6)
            perf = {"enabled": True, "interviews_per_turn": 0}
            post_seal(trial, observed, CONFIG, show, perf, phase="live")
            config = {"countries": TAGS, "communication_rounds": 3, "model": CONFIG, "show": show, "performance": perf}
            audit = Audit(trial)
            audit_players(audit, trial, config, observed, result, "micro", projection_version=NATIVE_BRIEF_V6)
            calls = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in (trial / "model_calls").glob("*.json")}
            audit_performance(audit, trial, config, observed, calls, "micro")
            self.assertFalse([row for row in audit.checks if row["status"] != "passed"], [row for row in audit.checks if row["status"] != "passed"])
            # The new field is checked during active tool reconstruction, not merely allowed.
            from active_player_audit import audit_active_player
            tampered = copy.deepcopy(calls)
            row = tampered["player_tools_AUS_1"]
            payload = json.loads(row["messages"][1]["content"]); payload["own_turn_agenda"] = show["turn_agendas"]["ITA"]
            row["messages"][1]["content"] = json.dumps(payload, ensure_ascii=False)
            self.assertFalse(audit_active_player(Audit(trial), trial, "AUS", CONFIG, show, fixtures["AUS"][0], observed["AUS"], tampered, "forged"))

    def test_episode_records_asides_with_private_source(self):
        from test_episode import EpisodeTests
        from episode import collect_episode
        fixture = EpisodeTests(); fixture.setUp()
        self.addCleanup(fixture.temp.cleanup)
        fixture.put(fixture.trial / "audience_asides/diplomacy_GER.json", {
            "country": "GER", "round": 1, "visibility": "audience_only", "source_call": "model_calls/diplomacy_GER.json",
            "asides": ["我还在等一个明确答复。"]})
        events = collect_episode(fixture.trial, fixture.turn)["events"]
        aside = next(row for row in events if row["kind"] == "audience_aside")
        self.assertEqual(aside["visibility"], "audience_only")
        self.assertEqual(aside["source"]["json_pointer"], "/asides/0")
        self.assertFalse(aside["data"]["writeback"])
        from episode import export_episode
        from verify_native_campaign import audit_export_sources
        output = fixture.root / "asides_export"
        export_episode(fixture.trial, fixture.turn, output)
        audit = Audit(fixture.trial)
        audit_export_sources(audit, output, fixture.trial, fixture.turn, "aside", audience_deferred=True)
        check = next(row for row in audit.checks if row["check"].endswith("audience_asides_export_private_and_literal"))
        self.assertEqual(check["status"], "passed")
        exported = json.loads((output / "episode.json").read_text(encoding="utf-8"))
        next(row for row in exported["events"] if row["kind"] == "audience_aside")["visibility"] = "public"
        (output / "episode.json").write_text(json.dumps(exported), encoding="utf-8")
        audit = Audit(fixture.trial)
        audit_export_sources(audit, output, fixture.trial, fixture.turn, "forged", audience_deferred=True)
        self.assertEqual(next(row for row in audit.checks if row["check"].endswith("audience_asides_export_private_and_literal"))["status"], "failed")


if __name__ == "__main__": unittest.main()
