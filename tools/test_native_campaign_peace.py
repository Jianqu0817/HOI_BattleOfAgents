"""The peace coordinator must not switch back to a player with an unarchived bid."""
from itertools import count
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch

import native_campaign_peace as agenda
from native_turn import NativeTurn
from test_native_turn import FakeGame, plan


class SchedulingGame:
    pid, creation_time = 77, 11
    ids = {"GER": 1, "SLO": 77}

    def __init__(self):
        self.current = "GER"
        self.waiting = set()
        self.switches = []
        self.archived = 2
        self.done = set()
        self.completed = False

    def country_status(self, tag, *, request_id):
        return {"state": {"paused": True, "date_raw": 100, "played_index": self.ids[self.current],
                          "country_index": self.ids[tag]}}

    def status(self, *, request_id):
        return {}

    def call(self, op, payload, **kwargs):
        if payload == "status":
            return {"player_round_guard": True}
        _, before, after = payload.split()
        assert before == self.current
        self.switches.append((before, after))
        # Modeled from observed game behavior: selecting a pending actor clears the bid.
        assert after not in self.waiting
        self.current = after
        return {"ok": True}

    def identities(self, *args, **kwargs):
        return {"queue_head": {"id": 18118, "type": 4713, "completed": self.completed},
                "waiting_indices": [self.ids[tag] for tag in self.waiting]}

    def observe(self, game, tag, *args):
        assert tag == self.current
        own = {"own_bidding_records": self.archived, "own_recorded_state_demands": [],
               "loser_owned_state_ids": {"LUX": [8]}}
        return {"state": "completed" if self.completed else "done" if tag in self.done else "available",
                "round": {"archived_turns": self.archived}, "own": own, "snapshot": {
                    "date": "sample", "witness": {"live_manager": {
                        "completed": [{"id": 18118, "type": 4713}] if self.completed else []}}}}

    def quote(self, _game, _view, action, args):
        return {"tag": self.current, "action": action}

    def submit(self, _game, quote, *args, **kwargs):
        tag = self.current
        assert quote["tag"] == tag
        if quote["action"] == "bid_state":
            self.waiting.add(tag)
            return {"stage": "waiting"}
        if quote["action"] == "pass":
            assert self.waiting == {"SLO"}
            self.waiting.clear()
            self.archived += 1
            return {"stage": "archived"}
        assert quote["action"] == "done"
        self.done.add(tag)
        self.completed = self.done == set(self.ids)
        return {"stage": "conference_completed" if self.completed else "player_done"}


class PeaceSchedulingTests(unittest.TestCase):
    def test_both_players_dispatch_and_finish_without_reselecting_an_outstanding_bidder(self):
        game = SchedulingGame()
        with tempfile.TemporaryDirectory() as testdir:
            root = Path(testdir)
            with patch.object(agenda, "read_active_ids", side_effect=game.identities),                     patch.object(agenda.peace, "observe", side_effect=game.observe),                     patch.object(agenda.peace, "quote", side_effect=game.quote),                     patch.object(agenda.peace, "submit", side_effect=game.submit):
                def choose(model, messages, **kwargs):
                    req = json.loads(messages[-1]["content"])
                    tag, ordinal = req["country"], req["ordinal"]
                    act = "done" if ordinal == 3 else "bid_state" if tag == "SLO" else "pass"
                    return {"country": tag, "ordinal": ordinal, "action": act, "args": {}}, {}
                result = agenda.process(game, ["SLO", "GER"], root, root,
                    {agenda.FLAG: True, "model": {}}, choose, conference={"id": 18118, "type": 4713}, date_raw=100)
            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["choices"], 4)
            self.assertEqual(game.current, "GER")
            self.assertEqual(game.switches, [("GER", "SLO"), ("SLO", "GER"), ("GER", "SLO"), ("SLO", "GER")])

    def test_settlement_checks_public_relationship_and_does_not_infer_control(self):
        game = SchedulingGame()
        game.ids = {**game.ids, "LUX": 6}
        ck = {"snapshot": {"date": "1939.12.18.24", "date_raw": 100,
                           "witness": {"checkpoint": {"path": "sealed.hoi4"}}}}
        parsed = {"date": "1939.12.18.24", "states": {"8": {"owner": "LUX"}},
                  "public_subjects": [{"subject": "LUX", "overlord": "GER"}]}
        world = {"states": {"8": {"owner": "LUX", "controller": "SLO"}}, "subject_overlords": {"LUX": "GER"}}
        with (patch("parse_save.load_save", return_value=parsed) as normal,
              patch("native_capture.read_world", return_value=world) as live):
            outcome = agenda.settlement(game, {}, ["GER", "SLO"], ck, [8], ["LUX"])
            normal.assert_called_once_with(Path("sealed.hoi4"), ["LUX"], country_systems=True)
            self.assertEqual(outcome["states"]["8"],
                             {"owner": "LUX", "controller": "SLO", "saved_owner": "LUX"})
            self.assertEqual(outcome["subject_overlords"], {"LUX": "GER"})
            live.return_value = {**world, "subject_overlords": {"LUX": "SLO"}}
            with self.assertRaisesRegex(RuntimeError, "matching live and saved subject"):
                agenda.settlement(game, {}, ["GER", "SLO"], ck, [8], ["LUX"])

    def test_government_disposition_distinguishes_dynamic_owner_from_old_country(self):
        parsed = {"date": "1939.12.19.3", "states": {"64": {"owner": "D02"}, "63": {"owner": "ENG"}}}
        actual = {"date": parsed["date"], "countries": {
            "ENG": {"politics": {"ruling_party": "democratic"}},
            "GER": {"politics": {"ruling_party": "fascism"}},
            "D02": {"original_tag": "GER", "politics": {"ruling_party": "democratic"}}}}
        demands = [{"bidder": "ENG", "giver": "GER", "state_id": state} for state in (64, 63)]
        with patch("parse_save.load_save", return_value=actual) as normal:
            gov, annex = agenda.saved_government_results("settled.hoi4", parsed, demands)
        normal.assert_called_once_with(Path("settled.hoi4"), ["D02", "ENG", "GER"])
        self.assertEqual(gov, dict(demands[0], owner="D02", owner_original_tag="GER", ruling_party="democratic",
                                   bidder_ruling_party="democratic", giver_ruling_party="fascism",
                                   disposition_matches_demand=True))
        self.assertEqual(annex["owner"], "ENG")
        self.assertFalse(annex["disposition_matches_demand"])

    def test_armed_clock_resumes_at_original_remainder_after_peace(self):
        class ArmedGame(FakeGame):
            def __init__(self):
                super().__init__()
                self.armed = 0
                self.hold = True
                self.paused = True

            def call(self, op, payload="", *, request_id):
                if op == "native_clock_v1" and payload == "step 6" and self.hold:
                    self.calls.append((op, payload, request_id))
                    self.date += 2
                    self.armed = 4
                    self.paused = False
                    return {"ok": True, "posted": True, "queue_accepted": True, "armed_hours": 6}
                if op == "native_clock_v1" and payload == "status":
                    self.calls.append((op, payload, request_id))
                    return {"state": {"paused": self.paused, "remaining_hours": self.armed}}
                if op == "native_control_v1" and payload.startswith("status "):
                    result = super().call(op, payload, request_id=request_id)
                    result["state"]["paused"] = self.paused
                    return result
                if op == "native_clock_v1" and payload == "pause 0 1":
                    self.calls.append((op, payload, request_id))
                    assert self.paused is False
                    self.paused = True
                    return {"ok": True, "posted": True, "queue_accepted": True,
                            "before": {"remaining_hours": self.armed}}
                if op == "native_clock_v1" and payload == "pause 1 0":
                    self.calls.append((op, payload, request_id))
                    remaining = self.armed
                    self.date += remaining
                    self.armed = 0
                    self.province = 11
                    self.path = []
                    return {"ok": True, "posted": True, "queue_accepted": True,
                            "before": {"remaining_hours": remaining}}
                return super().call(op, payload, request_id=request_id)

        game, p = ArmedGame(), plan()
        p["step_hours"] = 7
        start = game.date

        def peace_observer(turn, state):
            return {"id": 18118, "type": 4713, "completed": False} if game.hold and game.date == start+2 else None

        def trajectory(turn, _controls):
            return {"date_raw": turn.date_raw, "actions": {},
                    "public_wars": [{"first": "AUS", "second": "IDX_6"}] if game.hold else []}

        with tempfile.TemporaryDirectory() as testdir:
            root = Path(testdir) / "turn"
            opts = dict(poll_interval=0, event_provider=lambda *_: {"pending": []}, peace_observer=peace_observer,
                        trajectory_provider=trajectory)
            with patch("native_turn.time.monotonic", side_effect=count()):
                before = NativeTurn(game, p, root, **opts).run()
            self.assertEqual(before["clock_interruption"]["reason"], "peace_conference")
            self.assertEqual(before["clock_interruption"]["remaining_budget_hours"], 5)
            self.assertEqual(NativeTurn(game, p, root, **opts).resume_interrupted(), before)
            game.hold = False
            final = NativeTurn(game, p, root, **opts).resume_interrupted(peace_resolution={
                "conference": {"id": 18118, "type": 4713}, "date_raw": start+2,
                "public_pairs": [["AUS", "LUX"]], "war_pairs": [["AUS", "IDX_6"]],
            })
            self.assertEqual(final["date_raw"], start + 7)
            self.assertEqual(sum(w.startswith("post_unit") for _, w, _ in game.calls), 1)
            self.assertEqual([w for op, w, _ in game.calls if op=="native_clock_v1" and w != "status"],
                             ["step 6", "pause 0 1", "pause 1 0", "step 1"])


if __name__ == "__main__":
    unittest.main()
