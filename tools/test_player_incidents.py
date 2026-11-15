"""Offline interruption delivery, privacy and restart behavior."""
import json
from pathlib import Path
import tempfile
import unittest

from player_incidents import (EXECUTION_NOTICE, notify_execution_failure,
                              own_issues, record_issue, write_program_notes)


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


class IncidentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.trial = self.root / "trials" / "turn_001"
        self.trial.mkdir(parents=True)
        write(self.trial / "requests/ITA.json", {"country": "ITA", "actions": ["ITALIAN_SECRET"]})
        write(self.trial / "requests/GER.json", {"country": "GER", "actions": ["GERMAN_SECRET"]})
        receipts = self.root / "native_turns/turn_001/audience_facts.jsonl"
        receipts.parent.mkdir(parents=True)
        receipts.write_text("\n".join(json.dumps(row) for row in [
            {"event": "action_effect", "country": "ITA", "action": {"id": "ita-a"},
             "queue_acknowledged": True, "effect_verified": False,
             "observed": {"secret": "UNFILTERED_OBSERVATION"}, "error": "OTHER_COUNTRY_ERROR"},
            {"event": "action_effect", "country": "GER", "action": {"id": "GERMAN_RECEIPT"},
             "queue_acknowledged": True, "effect_verified": True}]) + '\n{"partial":', encoding="utf-8")
        self.configs = {"ITA": {"model": "italian-model"}, "GER": {"model": "german-model"}}

    def test_private_notifications_raw_audience_error_and_resume(self):
        calls = []

        def complete(directory, label, config, messages, phase, country, require_settings):
            calls.append(country)
            self.assertEqual((directory, label, phase, require_settings),
                             (self.trial, "execution_feedback_" + country, "interface_feedback", True))
            self.assertEqual(config, self.configs[country])
            payload = json.loads(messages[1]["content"])
            self.assertEqual(set(payload), {"country", "sealed_request", "own_execution_receipts", "notice"})
            self.assertEqual(payload["notice"], EXECUTION_NOTICE)
            serialized = json.dumps(messages)
            for secret in ("RAW_GAME_ERROR", "UNFILTERED_OBSERVATION", "OTHER_COUNTRY_ERROR"):
                self.assertNotIn(secret, serialized)
            if country == "ITA":
                self.assertIn("ITALIAN_SECRET", serialized)
                self.assertNotIn("GERMAN_SECRET", serialized)
                self.assertNotIn("GERMAN_RECEIPT", serialized)
                self.assertEqual(payload["own_execution_receipts"], [
                    {"action_id": "ita-a", "queue_acknowledged": True, "effect_verified": False}])
            else:
                self.assertIn("GERMAN_SECRET", serialized)
                self.assertNotIn("ITALIAN_SECRET", serialized)
            return {"response": {"acknowledged": True}}

        original = RuntimeError("RAW_GAME_ERROR: original\ntext")
        first = notify_execution_failure(self.trial, ["ITA", "GER"], original, self.configs, complete=complete)
        second = notify_execution_failure(self.trial, ["ITA", "GER"], original, self.configs, complete=complete)
        self.assertEqual(first, second)
        self.assertEqual(calls, ["ITA", "GER"])
        self.assertTrue(all(row["status"] == "acknowledged" for row in first.values()))
        audience = json.loads((self.trial / "audience_interface_issues/execution_failure.json").read_text(encoding="utf-8"))
        self.assertEqual(audience["errors"][0]["message"], str(original))
        self.assertEqual(audience["errors"][0]["category"], "RuntimeError")
        self.assertEqual(len(audience["errors"]), 1)
        for tag in ("ITA", "GER"):
            self.assertNotIn("RAW_GAME_ERROR", json.dumps(own_issues(self.trial, tag)))
        notes = (self.trial / "节目接口问题单.md").read_text(encoding="utf-8")
        self.assertIn(str(original), notes)
        self.assertIn("原错误类别：RuntimeError", notes)
        self.assertIn("acknowledged", notes)

    def test_model_failure_does_not_replace_original_and_is_not_retried(self):
        calls = []

        def fail(*args):
            calls.append(args[1])
            raise RuntimeError("MODEL_PRIVATE_FAILURE")

        original = ValueError("qualification refused, not necessarily a bug")
        try:
            raise original
        except ValueError as error:
            result = notify_execution_failure(self.trial, ["ITA"], error, self.configs, complete=fail)
            try:
                raise
            except ValueError as recovered:
                self.assertIs(recovered, original)
        self.assertEqual(result["ITA"]["status"], "notification_failed")
        notify_execution_failure(self.trial, ["ITA"], original, self.configs, complete=fail)
        self.assertEqual(len(calls), 1)
        self.assertNotIn("MODEL_PRIVATE_FAILURE", json.dumps(own_issues(self.trial, "ITA")))
        notes = (self.trial / "节目接口问题单.md").read_text(encoding="utf-8")
        self.assertIn("qualification refused", notes)
        self.assertIn("MODEL_PRIVATE_FAILURE", notes)
        self.assertIn("notification_failed", notes)

    def test_pending_notification_does_not_resample(self):
        write(self.trial / "interface_notifications/execution_feedback_ITA.json",
              {"country": "ITA", "status": "pending", "source_model_call": "execution_feedback_ITA",
               "visibility": "player_private"})

        def unexpected(*args):
            self.fail("Pending delivery must not resample")

        result = notify_execution_failure(self.trial, ["ITA"], RuntimeError("halt"), self.configs, complete=unexpected)
        self.assertEqual(result["ITA"]["status"], "notification_unconfirmed")

    def test_model_cannot_use_feedback_as_an_order_channel(self):
        for response in ({"acknowledged": True, "actions": ["resend"]}, {"acknowledged": 1}, {}):
            with self.subTest(response=response):
                trial = self.trial / ("case" + str(len(list(self.trial.glob("case*")))))
                result = notify_execution_failure(trial, ["ITA"], RuntimeError("halt"), self.configs,
                                                  complete=lambda *args: {"response": response})
                self.assertEqual(result["ITA"]["status"], "notification_failed")

    def test_existing_issue_reuse_and_country_isolation(self):
        first = record_issue(self.trial, "ITA", "eligibility", "资格不足", key="qualification")
        self.assertEqual(record_issue(self.trial, "ITA", "eligibility", "资格不足", key="qualification"), first)
        record_issue(self.trial, "GER", "eligibility", "GER_PRIVATE", key="qualification")
        self.assertEqual(own_issues(self.trial, "ITA"), [first])
        with self.assertRaises(ValueError):
            record_issue(self.trial, "ITA", "eligibility", "different", key="qualification")
        rows = write_program_notes(self.trial)
        self.assertEqual(len(rows), 2)


if __name__ == "__main__":
    unittest.main()
