"""One guarded native stop command for an explicit roster, with per-unit evidence."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from native_rpc import NativeRpcError
from native_turn import NativeTurn, STOP_KIND, STOP_LIMIT, action_commands, validate_plan
from test_native_turn import FakeGame, plan
from verify_campaign import Audit
from verify_native_campaign import audit_native_posts, audit_selected_stop_effect


def selected_stop(date, units=(7, 8)):
    return {"id": "stop", "kind": STOP_KIND, "expected_date": date,
            "units": [{"unit_id": uid, "source": 10 + uid, "expected_path": [101, uid]} for uid in units]}


class StopGame(FakeGame):
    def __init__(self, failure=None):
        super().__init__()
        self.failure = failure
        self.post_attempted = False
        self.members = {uid: {"handle": hex((uid << 32) | 51), "province": 10 + uid, "path": [101, uid]}
                        for uid in (7, 8, 9)}
        self.stop_calls = []

    def call(self, op, payload="", *, request_id):
        words = payload.split()
        if op == "native_move" and words[0] == "inspect_unit":
            self.calls.append((op, payload, request_id))
            self.assert_owned(words[1])
            uid = int(words[2])
            if uid not in self.members or (self.post_attempted and self.failure == "lost_read" and uid == 8):
                return {"ok": False, "error": "unit unavailable"}
            return {"ok": True, "kind": "move_snapshot", **copy.deepcopy(self.members[uid])}
        if op == "native_army_v1":
            self.calls.append((op, payload, request_id))
            self.stop_calls.append((payload, request_id))
            self.assert_owned(words[2])
            assert int(words[1]) == self.date and words[0] in {"build_stop", "post_stop"}
            before = []
            units = []
            for i in range(3, len(words), 3):
                uid, source, path = int(words[i]), int(words[i + 1]), [int(p) for p in words[i + 2].split(",")]
                assert self.members[uid]["province"] == source and self.members[uid]["path"] == path
                before.append(copy.deepcopy(self.members[uid]))
                units.append(uid)
            posted = words[0] == "post_stop"
            receipt = {"ok": True, "kind": "native_army_stop", "constructed_verified": True, "posted": posted,
                       "queue_accepted": posted, "effect_verified": False, "date_raw": self.date, "before": before}
            if not posted:
                if self.failure == "wrong_build":
                    receipt["before"].reverse()
                if self.failure == "stale_between":
                    self.members[8]["path"] = [808]
                return receipt
            self.post_attempted = True
            for uid in units:
                if uid != 8 or self.failure not in {"partial", "unknown"}:
                    self.members[uid]["path"] = []
            if self.failure == "unknown":
                raise NativeRpcError("receipt unknown", request_id=request_id, outcome="unknown")
            return receipt
        return super().call(op, payload, request_id=request_id)

    def assert_owned(self, tag):
        assert tag == self.played == "AUS"


class SelectedStopTests(unittest.TestCase):
    def candidate(self, game):
        candidate = plan()
        candidate["countries"][0]["actions"] = [selected_stop(game.date)]
        return candidate

    def facts(self, out):
        return [json.loads(line) for line in (out / "audience_facts.jsonl").read_text().splitlines()]

    def test_one_native_post_for_roster_and_evidence_bound_to_reads(self):
        game = StopGame()
        outsider = copy.deepcopy(game.members[9])
        candidate = self.candidate(game)
        action = candidate["countries"][0]["actions"][0]
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "turn"
            result = NativeTurn(game, candidate, out, poll_interval=0).run()
            facts = self.facts(out)
        self.assertEqual([wire for wire, _ in game.stop_calls], [
            f"build_stop {action['expected_date']} AUS 7 17 101,7 8 18 101,8",
            f"post_stop {action['expected_date']} AUS 7 17 101,7 8 18 101,8",
        ])
        self.assertEqual(action_commands("AUS", action), [("native_army_v1", game.stop_calls[1][0])])
        self.assertEqual(game.members[9], outsider)
        effect = next(row for row in facts if row["event"] == "action_effect")
        after = result["effects"][0]
        self.assertEqual(effect["stop_status"], {"stopped_unit_ids": [7, 8], "unconfirmed_unit_ids": [], "unknown_unit_ids": []})
        self.assertEqual([row["path"] for row in effect["observed"]["units"]], [[], []])
        self.assertEqual(after["stop_status"], effect["stop_status"])
        self.assertTrue(effect["effect_verified"])
        self.assertTrue(after["effect_observed_after_clock"])
        self.assertNotIn("first_arrival", after)

        def audit_results(events, *, dispatch=effect, final=after):
            audit = Audit(".")
            intents = [row for row in events if row["event"] == "intent"]
            receipts = {row["request_id"]: row for row in events if row["event"] == "receipt"}
            audit_native_posts(audit, intents, receipts, [("AUS", action)], events, "turn")
            audit_selected_stop_effect(audit, events, receipts, "AUS", action, dispatch, final, "turn")
            return {row["check"].rsplit(":", 1)[-1]: row["status"] for row in audit.checks}

        self.assertEqual(set(audit_results(facts).values()), {"passed"})
        tampered = copy.deepcopy(facts)
        receipt = next(row for row in tampered if row.get("request_id") == game.stop_calls[1][1] and row["event"] == "receipt")
        receipt["result"]["before"].append(outsider)
        self.assertEqual(audit_results(tampered)["posted_once_acknowledged"], "failed")
        tampered = copy.deepcopy(facts)
        dispatch = next(row for row in tampered if row["event"] == "action_effect")
        dispatch["observed"]["units"][1]["province"] = 99
        self.assertEqual(audit_results(tampered, dispatch=dispatch)["selected_stop_members_immediate"], "failed")
        duplicated = next(row for row in facts if row.get("request_id") == game.stop_calls[-1][1] and row["event"] == "intent")
        self.assertEqual(audit_results([*facts, duplicated])["no_extra_native_posts"], "failed")

    def test_partial_and_unknown_post_stop_never_repost_or_advance(self):
        for failure, outcome, unconfirmed, unknown in (("partial", "partial", [8], []),
                                                       ("lost_read", "partial", [], [8]),
                                                       ("unknown", "unknown", [8], [])):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as d:
                game = StopGame(failure)
                out = Path(d) / "turn"
                outsider = copy.deepcopy(game.members[9])
                with patch("native_turn.time.monotonic", side_effect=[0, 4]):
                    with self.assertRaises(NativeRpcError if failure == "unknown" else RuntimeError):
                        NativeTurn(game, self.candidate(game), out, poll_interval=0).run()
                facts = self.facts(out)
                effect = next(row for row in facts if row["event"] == "action_effect")
                self.assertFalse(effect["effect_verified"])
                self.assertEqual(effect["stop_outcome"], outcome)
                self.assertEqual(effect["stop_status"], {"stopped_unit_ids": [7], "unconfirmed_unit_ids": unconfirmed,
                                                         "unknown_unit_ids": unknown})
                self.assertEqual(effect["queue_acknowledged"], failure != "unknown")
                self.assertEqual([wire.split()[0] for wire, _ in game.stop_calls], ["build_stop", "post_stop"])
                self.assertFalse(any(op == "native_clock_v1" for op, _, _ in game.calls))
                self.assertEqual(game.members[9], outsider)
                self.assertTrue(facts[-1]["reconcile_required"])
                self.assertEqual(facts[-1]["unknown_outcome"], failure == "unknown")

    def test_nonnative_build_or_stale_member_never_post(self):
        for failure in ("wrong_build", "stale_between"):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as d:
                game = StopGame(failure)
                with self.assertRaises(RuntimeError):
                    NativeTurn(game, self.candidate(game), Path(d) / "turn").run()
                self.assertEqual([wire.split()[0] for wire, _ in game.stop_calls], ["build_stop"])
                self.assertFalse(any(op == "native_clock_v1" for op, _, _ in game.calls))
                self.assertEqual(game.members[7]["path"], [101, 7])

    def test_plan_roster_cardinality_path_and_overlap(self):
        game = StopGame()
        candidate = self.candidate(game)
        validate_plan(candidate)
        for roster in ((7,), (7, 7), tuple(range(1, STOP_LIMIT + 2))):
            bad = copy.deepcopy(candidate)
            bad["countries"][0]["actions"] = [selected_stop(game.date, roster)]
            with self.assertRaises(ValueError):
                validate_plan(bad)
        max_plan = copy.deepcopy(candidate)
        max_plan["countries"][0]["actions"] = [selected_stop(game.date, tuple(range(1, STOP_LIMIT + 1)))]
        validate_plan(max_plan)
        bad = copy.deepcopy(candidate)
        bad["countries"][0]["actions"][0]["units"][0]["expected_path"] = []
        with self.assertRaises(ValueError):
            validate_plan(bad)
        for other in ({"id": "replace", "kind": "division.replace", "unit_id": 8, "source": 18,
                       "target": 19, "expected_path": [101, 8], "expected_date": game.date},
                      {**selected_stop(game.date, (8, 9)), "id": "second"}):
            bad = copy.deepcopy(candidate)
            bad["countries"][0]["actions"].append(other)
            with self.assertRaisesRegex(ValueError, "same guarded field"):
                validate_plan(bad)

if __name__ == "__main__":
    unittest.main()
