"""Offline tests for public adjudication semantics and backstage privacy."""
import copy
import json
from pathlib import Path
import unittest

from activity_public import public_activity_event, project_activity_event
from host_evidence import build_host_evidence, classify_issue, backstage_gm_persona


def completed():
    return {"match_id": "test", "turn_id": 2, "final_save": {"parsed_date": "1939.8.20.12"},
            "actions": [{"country": "GER", "status": "applied", "verification": {"verified": True},
                         "action": {"type": "decision.select", "args": {"unit_id": "SECRET_UNIT", "target": "SECRET_TARGET"}},
                         "reason": "SECRET_REASON"}]}


class HostEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.rows = json.loads((Path(__file__).parent / "fixtures/host_evidence_take4_issues.json").read_text(encoding="utf-8"))["issues"]

    def test_real_four_turns_14_rows_are_not_14_api_failures(self):
        data = build_host_evidence(issues=self.rows)["adjudication"]
        self.assertEqual(data["counts"], {"legal_rejection": 10, "proposal_conflict": 4,
                         "transport_failure": 0, "runtime_failure": 0, "unclassified": 0})
        self.assertEqual([(r["country"], r["legal_rejection"], r["proposal_conflict"]) for r in data["countries"]],
                         [("GER", 5, 0), ("ITA", 5, 4)])
        text = json.dumps(data, ensure_ascii=False)
        self.assertNotIn("政治点不足", text)
        self.assertNotIn("国策前置", text)
        self.assertIn("引擎拒绝，原因未细分", text)

    def test_private_inputs_cannot_cross_projection(self):
        rows = copy.deepcopy(self.rows)
        for row in rows:
            row["details"].update(proposal={"type": "research.select", "args": {"technology": "SECRET_TECH"}},
                                  request_id="SECRET_REQUEST", reason="SECRET_REASON")
            row["message"] = "SECRET_MESSAGE"
        data = build_host_evidence([completed()], rows, [{"country": "GER", "metadata": {
            "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120, "secret": "SECRET_USAGE"},
            "reasoning_content": "SECRET_THOUGHT"}, "response": "SECRET_RESPONSE"}],
            [{"id": "x", "visibility": "private", "kind": "war_started", "facts": {"message": "SECRET_DM"}}])
        self.assertNotIn("SECRET", json.dumps(data))
        self.assertEqual(data["activity"][0]["countries"][0]["confirmed_new_actions"], 1)
        self.assertEqual(data["adjudication"]["counts"]["legal_rejection"], 10)

    def test_only_evidenced_fixed_reasons_are_specific(self):
        row = copy.deepcopy(self.rows[0])
        row["details"]["build_receipt"]["reason_code"] = "insufficient_political_power"
        self.assertEqual(classify_issue(row), ("legal_rejection", "insufficient_political_power"))
        row["details"]["build_receipt"]["reason_code"] = "SECRET_TARGET:foo"
        self.assertEqual(classify_issue(row), ("legal_rejection", "engine_reason_unspecified"))
        row["details"]["build_receipt"] = None
        self.assertEqual(classify_issue(row)[0], "unclassified")

    def test_transport_runtime_and_unknown_are_distinct(self):
        data = build_host_evidence(issues=[{"country": "GER", "status": "transport_error", "message": "SECRET"},
            {"country": "GER", "status": "execution_unconfirmed"},
            {"country": "GER", "status": "rejected", "message": "arbitrary rejection"}])
        self.assertEqual(data["adjudication"]["counts"], {"legal_rejection": 0, "proposal_conflict": 0,
                         "transport_failure": 1, "runtime_failure": 1, "unclassified": 1})

    def test_usage_only_actual_provider_fields_and_no_derived_double_count(self):
        usage = [{"country": "GER", "actual_model_call": False, "metadata": {"usage": {"total_tokens": 99999}}},
                 {"country": "ITA", "metadata": {"usage": {"total_tokens": 42}}},
                 {"country": "GER", "metadata": {"elapsed_seconds": 60}},
                 {"country": "GER", "metadata": {"usage": {"total_tokens": True}}}]
        data = build_host_evidence(usage=usage)["provider_usage"]
        self.assertEqual(data, {"calls": [{"country": "ITA", "usage": {"total_tokens": 42}}], "calls_without_usage": 2})

    def test_no_pending_round_counts_no_health_inference(self):
        data = build_host_evidence()
        self.assertEqual(data["activity"], [])
        self.assertNotIn("healthy", json.dumps(data))
        with self.assertRaises(ValueError): build_host_evidence([{"turn_id": 3, "actions": []}])
        persona = backstage_gm_persona()
        for text in ("原因未细分", "不证明接口没问题", "决策前", "提供方usage", "不替玩家掷骰", "历史背景"):
            self.assertIn(text, persona)

    def test_public_macro_events_are_allowlisted(self):
        event = {"id": "world-1", "visibility": "public", "kind": "war_started", "observed_date": "1939.9.3",
                 "source": {"kind": "native_world_diff"}, "facts": {"countries": ["GER", "POL"], "start_date": "1939.9.3", "target": "SECRET"}}
        data = build_host_evidence(public_events=[event, {**event, "kind": "secret_orders"}])
        self.assertEqual(len(data["public_events"]), 1)
        self.assertNotIn("SECRET", json.dumps(data))

    def test_explicit_new_mode_and_legacy_contract(self):
        old = public_activity_event(completed(), ["GER", "ITA"], {"GER": 5, "ITA": 9})
        self.assertNotIn("mode", old["source"])
        self.assertEqual(old["facts"]["countries"][1]["interface_issue_count"], 9)
        new = public_activity_event(completed(), ["GER", "ITA"], mode="adjudication_v1", issues=self.rows)
        self.assertEqual(new["source"]["mode"], "adjudication_v1")
        self.assertEqual(new["facts"]["countries"][1]["interface_issue_count"], 0)
        self.assertEqual(new["facts"]["countries"][1]["proposal_conflict_count"], 4)
        self.assertEqual(project_activity_event(new), new)
        new["facts"]["countries"][1]["interface_issue_count"] = 14
        with self.assertRaises(ValueError): project_activity_event(new)
        with self.assertRaises(ValueError): public_activity_event(completed(), ["GER"], {"GER": 5}, mode="adjudication_v1")


if __name__ == "__main__":
    unittest.main()
