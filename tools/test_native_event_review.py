import copy
import json
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from native_event_review import EventReview, installed_text_provider, resume_original_turn


class World:
    def __init__(self):
        self.pid, self.creation_time = 123, 456
        self.row = {"pending_instance_id": 111, "window_handle": "0x100", "event_handle": "0x200",
            "native_key": "news.12", "country_index": 16, "country": "ITA", "origin_country_index": 3,
            "pending_record_present": True, "decision_required": True, "status": "pending",
            "options": [{"index": 0, "native_key": "news.12.a"}, {"index": 1, "native_key": "news.12.b"}]}
        self.pending, self.window = True, True
        self.date = 100
        self.calls = []
        self.timeout = None
        self.read_failure = False
        self.defer = False

    def observe(self, country):
        if self.read_failure:
            self.read_failure = False
            raise RuntimeError("readback unavailable")
        row = copy.deepcopy(self.row)
        row.update(pending_record_present=self.pending, decision_required=self.pending,
                   status="pending" if self.pending else "resolved_window")
        return {"date_raw": self.date, "played_index": 16,
                "pending": [row] if self.pending else [],
                "resolved_windows": [row] if self.window and not self.pending else []}

    def call(self, operation, payload="", *, request_id):
        self.calls.append((operation, payload, request_id))
        words = payload.split()
        verb = words[0]
        if verb == self.timeout:
            raise TimeoutError("outcome unknown")
        receipt = {"ok": True, "operation": verb, "date_raw": self.date, "played_index": 16,
                   "pending_instance_id": 111, "event_handle": "0x200", "native_event_key": "news.12",
                   "scope_country_index": 16, "registered": True}
        if verb == "inspect":
            receipt["options"] = [{**o, "eligible": o["index"] == 0, "can_execute": True, "constructed": True} for o in self.row["options"]]
        elif verb in ("probe", "select"):
            receipt.update(eligible=True, can_execute=True, posted=verb == "select", accepted=verb == "select",
                           option_index=0, option_native_key="news.12.a")
            if verb == "select" and not self.defer:
                self.pending = False
        elif verb in ("probe_close", "close_resolved"):
            receipt["pending_record_absent"] = not self.pending
            receipt["native_dismiss_invoked"] = verb == "close_resolved"
            if verb == "close_resolved":
                self.window = False
        else:
            raise AssertionError("unexpected API " + payload)
        return receipt


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "choice.json"
        self.world = World()
        self.review = EventReview(self.world, observe=self.world.observe)
        self.snapshot = self.review.query("ITA")

    def choose(self, **kw):
        return self.review.choose(self.snapshot, 111, 0, "news.12.a", request_id="choice1", journal=self.path, **kw)

    def mutations(self, verb):
        return [c for c in self.world.calls if c[1].startswith(verb + " ")]

    def test_select_independent_readback_close_and_no_clock(self):
        result = self.choose()
        self.assertEqual(result, {"request_id": "choice1", "queue_accepted": True, "resolved": True,
                                 "window_removed": True, "event_effects": "unknown"})
        self.assertEqual(len(self.mutations("select")), 1)
        self.assertEqual(len(self.mutations("close_resolved")), 1)
        self.assertTrue(all(c[0] == "native_events_v5" for c in self.world.calls))
        self.review.continue_choice(self.path)
        self.assertEqual(len(self.mutations("select")), 1)

    def test_can_true_eligible_false_rejected(self):
        with self.assertRaises(ValueError):
            self.review.choose(self.snapshot, 111, 1, "news.12.b", request_id="bad", journal=self.path)
        self.assertFalse(self.mutations("select"))

    def test_foreign_rejected(self):
        self.snapshot["events"][0]["country"] = "GER"
        with self.assertRaises(ValueError):
            self.choose()
        self.assertFalse(self.mutations("select"))

    def test_stale_date_window_options_lifetime(self):
        for change in ("date", "window", "options", "lifetime"):
            with self.subTest(change=change):
                world = World()
                review = EventReview(world, observe=world.observe)
                snapshot = review.query("ITA")
                if change == "date": world.date += 1
                elif change == "window": world.row["window_handle"] = "0x999"
                elif change == "options": world.row["options"][0]["native_key"] = "changed"
                else: world.creation_time += 1
                with self.assertRaises(ValueError):
                    review.choose(snapshot, 111, 0, "news.12.a", request_id="stale", journal=self.path)
                self.assertFalse(any(c[1].startswith("select ") for c in world.calls))

    def test_unknown_select_never_replayed_even_if_pending_later_empty(self):
        self.world.timeout = "select"
        with self.assertRaises(TimeoutError): self.choose()
        self.world.pending = False
        self.world.window = False
        with self.assertRaisesRegex(RuntimeError, "unknown mutation"):
            self.review.continue_choice(self.path)
        self.assertEqual(len(self.mutations("select")), 1)
        with self.assertRaises(FileExistsError):
            # Same frozen transaction cannot be reassigned a new request ID.
            self.world.pending = True
            self.world.window = True
            self.review.choose(self.snapshot, 111, 0, "news.12.a", request_id="newid", journal=self.path)

    def test_queue_receipt_is_not_resolution(self):
        self.world.defer = True
        result = self.choose()
        self.assertTrue(result["queue_accepted"])
        self.assertFalse(result["resolved"])
        self.assertFalse(self.mutations("close_resolved"))
        self.world.pending = False
        self.review.continue_choice(self.path)
        self.assertEqual(len(self.mutations("select")), 1)
        self.assertEqual(len(self.mutations("close_resolved")), 1)

    def test_receipt_then_readback_failure_continues_without_select(self):
        original = self.world.call
        def call(*args, **kwargs):
            receipt = original(*args, **kwargs)
            if args[1].startswith("select "): self.world.read_failure = True
            return receipt
        self.world.call = call
        with self.assertRaisesRegex(RuntimeError, "readback unavailable"): self.choose()
        result = self.review.continue_choice(self.path)
        self.assertTrue(result["window_removed"])
        self.assertEqual(len(self.mutations("select")), 1)

    def test_unknown_close_cannot_be_inferred_from_empty_window(self):
        self.world.timeout = "close_resolved"
        with self.assertRaises(TimeoutError): self.choose()
        self.world.window = False
        with self.assertRaisesRegex(RuntimeError, "unknown mutation"):
            self.review.continue_choice(self.path)
        self.assertEqual(len(self.mutations("close_resolved")), 1)

    def test_confirmed_transport_receipt_after_crash_no_resend(self):
        self.choose(close=False)
        transaction = json.loads(self.path.read_text())
        receipt = transaction["mutations"]["select"].pop("receipt")
        self.path.write_text(json.dumps(transaction))
        self.world.journal = Path(self.tmp.name) / "transport"
        self.world.journal.mkdir()
        operation, payload, rid = self.mutations("select")[0]
        record = {"intent": {"pid": self.world.pid, "creation_time": self.world.creation_time,
                  "operation": operation, "payload": payload, "request_id": rid}, "status": "received",
                  "receipt": {"id": rid, "ok": True, "result": receipt}}
        (self.world.journal / (rid + ".json")).write_text(json.dumps(record))
        self.assertTrue(self.review.continue_choice(self.path)["resolved"])
        self.assertEqual(len(self.mutations("select")), 1)

    def test_resolved_query_and_explicit_close_without_selection(self):
        self.world.pending = False
        snapshot = self.review.query("ITA")
        self.assertEqual(snapshot["events"], [])
        self.assertEqual(len(snapshot["resolved_windows"]), 1)
        self.assertEqual(snapshot["unhandled_resolved_window_count"], 0)
        result = self.review.close_resolved(snapshot, 111, request_id="cleanup", journal=self.path)
        self.assertTrue(result["window_removed"])
        self.assertFalse(result["selection_confirmed"])
        self.assertIsNone(result["queue_accepted"])
        self.assertEqual(result["event_effects"], "unknown")
        self.assertFalse(self.mutations("select"))
        self.review.continue_choice(self.path)
        self.assertEqual(len(self.mutations("close_resolved")), 1)
        self.world.window = True
        self.world.row["country"] = "GER"
        other = self.review.query("ITA")
        self.assertEqual(other["resolved_windows"], [])
        self.assertEqual(other["unhandled_resolved_window_count"], 1)
        self.assertEqual(other["unhandled_count"], 1)

    def test_resolved_close_rejects_foreign_stale_or_pending(self):
        for change in ("foreign", "date", "window", "pending"):
            with self.subTest(change=change):
                world = World()
                world.pending = False
                review = EventReview(world, observe=world.observe)
                snapshot = review.query("ITA")
                if change == "foreign": snapshot["resolved_windows"][0]["country"] = "GER"
                elif change == "date": world.date += 1
                elif change == "window": world.row["window_handle"] = "0x999"
                else: world.pending = True
                with self.assertRaises(ValueError):
                    review.close_resolved(snapshot, 111, request_id="cleanup", journal=self.path)
                self.assertFalse(any(c[1].startswith("close_resolved ") for c in world.calls))

    def test_resolved_only_unknown_close_then_confirmed_transport_continuation(self):
        self.world.pending = False
        snapshot = self.review.query("ITA")
        self.world.timeout = "close_resolved"
        with self.assertRaises(TimeoutError):
            self.review.close_resolved(snapshot, 111, request_id="cleanup", journal=self.path)
        self.world.window = False
        with self.assertRaisesRegex(RuntimeError, "unknown mutation"):
            self.review.continue_choice(self.path)
        self.assertEqual(len(self.mutations("close_resolved")), 1)
        self.world.journal = Path(self.tmp.name) / "transport"
        self.world.journal.mkdir()
        operation, payload, rid = self.mutations("close_resolved")[0]
        receipt = {"ok": True, "date_raw": 100, "played_index": 16,
                   "pending_instance_id": 111, "native_event_key": "news.12",
                   "pending_record_absent": True, "native_dismiss_invoked": True}
        record = {"intent": {"pid": 123, "creation_time": 456, "operation": operation,
                  "payload": payload, "request_id": rid}, "status": "received",
                  "receipt": {"id": rid, "ok": True, "result": receipt}}
        (self.world.journal / (rid + ".json")).write_text(json.dumps(record))
        result = self.review.continue_choice(self.path)
        self.assertTrue(result["window_removed"])
        self.assertFalse(result["selection_confirmed"])
        self.assertFalse(self.mutations("select"))
        self.assertEqual(len(self.mutations("close_resolved")), 1)

    def test_leave_window_for_explicit_later_cleanup(self):
        result = self.choose(close=False)
        self.assertTrue(result["resolved"])
        self.assertFalse(result["window_removed"])

    def test_resume_delegates_original_plan_output_and_runner(self):
        output = Path(self.tmp.name) / "turn"
        output.mkdir()
        (output / "plan.json").write_text(json.dumps({"original": True}))
        sentinel = {"status": "interrupted"}
        with patch("native_turn.validate_plan", side_effect=lambda p: p):
            factory = unittest.mock.Mock()
            factory.return_value.resume_interrupted.return_value = sentinel
            self.assertIs(resume_original_turn(self.world, output, timeout=9, runner_factory=factory), sentinel)
        factory.assert_called_once_with(self.world, {"original": True}, output, timeout=9, save_dir=None)
        factory.return_value.resume_interrupted.assert_called_once_with()
        factory.return_value.run.assert_not_called()

    def test_localisation_preserves_dynamic_and_unknown_deadline(self):
        root = Path(self.tmp.name)
        (root / "events").mkdir()
        (root / "localisation").mkdir()
        (root / "events" / "news.txt").write_text('news_event = { id = news.12 title = news.12.t desc = news.12.d option = { name = news.12.a } }')
        (root / "localisation" / "news_l_english.yml").write_text('l_english:\n news.12.t:0 "Static title"\n news.12.d:0 "[ROOT.GetName] $DYNAMIC$"\n news.12.a:0 "Choose"\n', encoding="utf-8")
        provider = installed_text_provider(root)
        result = provider(self.snapshot["events"][0])
        self.assertEqual(result["fields"]["title"]["status"], "static")
        self.assertEqual(result["fields"]["description"]["text"], "[ROOT.GetName] $DYNAMIC$")
        self.assertEqual(result["fields"]["description"]["status"], "unresolved_dynamic")
        self.assertEqual(result["deadline"], "unknown")


if __name__ == "__main__":
    unittest.main()
