import json
from pathlib import Path
import tempfile
import unittest

from unittest.mock import patch

from native_game import NativeGame
from native_peace_conference import (FORFEIT_OPERATION, FORFEIT_QUOTE, STATE_OPERATION, STATE_QUOTE,
                                     read_active_ids, read_conferences, submit_forfeit_quote, submit_state_quote)
from parse_save import load_save
from test_native_capture import FakeGame, Memory

_ACTIVE = '''active_peace={
    id={id=21 type=4713}
    peace_conference_name_state_id=8
    winners={ GER={country="GER" original_score=136 score=25 contest_details="GER_SECRET"}
              SLO={country="SLO" score=99 bids="SLO_SECRET"} }
    losers={ LUX={screening_ic=0} }
}'''


class PeaceConferenceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "sample.hoi4"

    def save(self, suffix):
        self.path.write_text('HOI4txt\ndate="1939.12.18.24"\n' + suffix, encoding="utf-8")
        return self.path

    def test_active_conference_save_projects_only_visible_roster_and_own_points(self):
        path = self.save("peace_conference={" + _ACTIVE + "}")
        public = read_conferences(path, "GER", expected_date="1939.12.18.24")
        row, = public["conferences"]
        self.assertEqual(public["status"], "active")
        self.assertEqual(row["id"], {"id": 21, "type": 4713})
        self.assertEqual(row["winners"], ["GER", "SLO"])
        self.assertEqual(row["losers"], ["LUX"])
        self.assertEqual(row["own_score"], {"recorded_score": 25, "recorded_original_score": 136})
        self.assertNotIn("SECRET", json.dumps(public))
        self.assertIsNone(read_conferences(path, "LUX")["conferences"][0]["own_score"])
        self.assertEqual(read_conferences(path, "ITA")["conferences"], [])
        self.assertEqual(read_conferences(path, "ITA")["status"], "not_participating")
        self.assertNotIn("peace_conference", load_save(path, ()))

    def test_distinguishes_unknown_from_confirmed_empty_and_rejects_other_date(self):
        self.assertEqual(read_conferences(self.save(""), "GER")["status"], "unavailable")
        path = self.save("peace_conference={}")
        self.assertEqual(read_conferences(path, "GER")["status"], "no_active_conference")
        with self.assertRaisesRegex(ValueError, "expected date"):
            read_conferences(path, "GER", expected_date="1939.12.18.23")

    def test_counts_only_the_viewers_normal_saved_bidding_records(self):
        text = _ACTIVE.replace("losers={", '''history={
            GER={bidding={country="GER"} bidding={country="GER"}}
            SLO={bidding={country="SLO" allocation="SECRET_STATE"}}
        } losers={''')
        result = read_conferences(self.save("peace_conference={" + text + "}"), "GER")
        self.assertEqual(result["conferences"][0]["own_bidding_records"], 2)
        self.assertNotIn("SECRET_STATE", json.dumps(result))
        self.assertIsNone(read_conferences(self.path, "LUX")["conferences"][0]["own_bidding_records"])

    def test_own_recorded_state_demand_keeps_cost_target_and_native_status(self):
        def take(tag, state):
            return ('bidding={country="'+tag+'" actions={take_states={name="take_states" taker="'+tag+
                    '" giver="LUX" negotiator="'+tag+'" cost=61 status=2 state='+str(state)+'} }}')
        text = _ACTIVE.replace("losers={", 'history={ GER={bidding={country="GER"} '+take("GER", 8)+
                               '} SLO={'+take("SLO", 775)+'} } losers={')
        result = read_conferences(self.save("peace_conference={" + text + "}"), "GER")
        self.assertEqual(result["conferences"][0]["own_recorded_state_demands"],
                         [{"bidding_record": 2, "state_id": 8, "giver": "LUX", "beneficiary": "GER",
                           "cost": 61, "native_status": 2}])
        self.assertNotIn("775", json.dumps(result))

    def test_completed_record_still_present_and_no_longer_active(self):
        text = _ACTIVE.replace("id={id=21 type=4713}", "id={id=21 type=4713} completed=yes done={GER SLO}")
        result = read_conferences(self.save("peace_conference={" + text + "}"), "GER")
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["conferences"][0]["phase"], "completed")
        self.assertTrue(result["conferences"][0]["own_done"])

    def test_duplicate_or_ambiguous_conference_cannot_be_used(self):
        with self.assertRaisesRegex(ValueError, "more than once"):
            read_conferences(self.save("peace_conference={" + _ACTIVE + _ACTIVE + "}"), "GER")
        with self.assertRaisesRegex(ValueError, "ambiguous losers"):
            read_conferences(self.save("peace_conference={" + _ACTIVE.replace('LUX={screening_ic=0}',
                'LUX={country="ITA"}') + "}"), "GER")


class PeaceBidSubmissionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        with patch("native_game.process_creation_time", return_value=7):
            self.game = NativeGame(123, self.folder / "requests")
        self.q = {"kind": "peace_state_demand", "date_raw": 60794087, "played_index": 1,
                  "conference_id": 18118, "conference_type": 4713, "loser_index": 6,
                  "state_id": 8, "score": 1000, "cost": 61, "can_execute": True,
                  "posted": False, "queue_accepted": False}
        self.quote = {"schema": STATE_QUOTE, "pid": 123, "creation_time": 7,
                      "country": "GER", "giver": "LUX", "conference": {"id": 18118, "type": 4713},
                      "bidding_records": 1, "receipt": self.q}

    def snapshot(self, *, bid=False, state_id=8):
        row = {"phase": "active", "role": "winner", "own_done": False, "losers": ["LUX"],
               "id": self.quote["conference"], "own_bidding_records": 2 if bid else 1,
               "own_score": {"recorded_score": 939 if bid else 1000},
               "own_recorded_state_demands": (
                   [{"bidding_record": 2, "state_id": state_id, "beneficiary": "GER", "giver": "LUX", "cost": 61}]
                   if bid else [])}
        return {"date_raw": self.q["date_raw"], "conferences": [row]}

    def submit(self):
        return submit_state_quote(self.game, self.quote, self.folder, self.folder, request_id="luxtest")

    def test_submit_and_recover_match_the_same_normal_receipt_and_actual_demand(self):
        reply = {"ok": True, "result": {**self.q, "posted": True, "queue_accepted": True}}
        with patch("native_game.process_creation_time", return_value=7), \
                patch("native_game.request", return_value=reply) as bridge, \
                patch("native_peace_conference.capture_conferences", side_effect=[
                    self.snapshot(), self.snapshot(bid=True), self.snapshot(bid=True, state_id=9)]):
            result = self.submit()
            self.assertTrue(result["submission_verified"])
            self.assertTrue(result["score_debit_verified"])
            self.assertIsNone(result["territory_allocated"])
            self.assertFalse(self.submit()["submission_verified"])
            bridge.assert_called_once_with(123, STATE_OPERATION, "bid_state 60794087 1 18118 4713 6 8 1000 61",
                                           request_id="luxtest")

    def test_acknowledged_bid_transitions_from_pending_to_committed_without_repost(self):
        reply = {"ok": True, "result": {**self.q, "posted": True, "queue_accepted": True}}
        waiting = self.snapshot()
        waiting["conferences"][0]["own_pending_bidding"] = {"action_count": 1, "state_demands": [
            {"state_id": 8, "giver_index": 6, "beneficiary_index": 1, "cost": 61}]}
        with patch("native_game.process_creation_time", return_value=7), \
                patch("native_game.request", return_value=reply) as bridge, \
                patch("native_peace_conference.capture_conferences", side_effect=[
                    self.snapshot(), waiting, self.snapshot(bid=True)]):
            still_waiting = self.submit()
            self.assertEqual(still_waiting["stage"], "pending_round")
            self.assertFalse(still_waiting["score_debit_verified"])
            self.assertEqual(self.submit()["stage"], "committed")
            bridge.assert_called_once()

    def test_other_quote_cannot_replace_own_pending_turn(self):
        waiting = self.snapshot()
        waiting["conferences"][0]["own_pending_bidding"] = {"action_count": 0, "state_demands": []}
        with patch("native_game.request") as request, \
                patch("native_peace_conference.capture_conferences", return_value=waiting):
            with self.assertRaisesRegex(ValueError, "already waiting"):
                self.submit()
            request.assert_not_called()

    def test_existing_pending_intent_is_never_sent_even_with_same_id(self):
        self.game.journal.mkdir(parents=True)
        (self.game.journal / "luxtest.json").write_text(json.dumps({"status": "pending", "intent": {
            "pid": 123, "creation_time": 7, "operation": STATE_OPERATION, "request_id": "luxtest",
            "payload": "bid_state 60794087 1 18118 4713 6 8 1000 61"}}), encoding="utf-8")
        with patch("native_game.request") as request, patch("native_peace_conference.capture_conferences") as capture:
            with self.assertRaisesRegex(RuntimeError, "no automatic repost"):
                self.submit()
            request.assert_not_called()
            capture.assert_not_called()

    def test_unchanged_score_does_not_make_an_old_conference_cycle_current(self):
        snapshot = self.snapshot()
        snapshot["conferences"][0]["own_bidding_records"] = 2
        with patch("native_game.request") as request, \
                patch("native_peace_conference.capture_conferences", return_value=snapshot):
            with self.assertRaisesRegex(ValueError, "bidding history changed"):
                self.submit()
            request.assert_not_called()


class PeaceForfeitTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        with patch("native_game.process_creation_time", return_value=7):
            self.game = NativeGame(123, self.folder / "requests")
        self.q = {"kind": "peace_forfeit_state", "date_raw": 60794087, "played_index": 1,
                  "conference_id": 18118, "conference_type": 4713, "loser_index": 6, "state_id": 8,
                  "native_before_status": 3, "native_after_status": 3, "called": False, "posted": False}
        self.quote = {"schema": FORFEIT_QUOTE, "pid": 123, "creation_time": 7,
                      "country": "GER", "giver": "LUX", "conference": {"id": 18118, "type": 4713},
                      "bidding_records": 3, "bidding_record": 2, "receipt": self.q}

    def snapshot(self, status, *, bidder="GER"):
        row = {"phase": "active", "role": "winner", "own_done": False, "losers": ["LUX"],
               "id": self.quote["conference"], "own_bidding_records": 3,
               "own_recorded_state_demands": [{"bidding_record": 2, "state_id": 8, "beneficiary": bidder,
                                               "giver": "LUX", "cost": 61, "native_status": status}]}
        return {"date_raw": self.q["date_raw"], "conferences": [row]}

    def submit(self):
        return submit_forfeit_quote(self.game, self.quote, self.folder, self.folder, request_id="forfeit-c")

    def test_only_independent_saved_status_confirms_the_normal_call(self):
        reply = {"ok": True, "result": {**self.q, "native_after_status": 4, "called": True, "effect_verified": True}}
        with patch("native_game.process_creation_time", return_value=7), \
                patch("native_game.request", return_value=reply) as bridge, \
                patch("native_peace_conference.capture_conferences", side_effect=[
                    self.snapshot(3), self.snapshot(3), self.snapshot(4)]):
            self.assertFalse(self.submit()["forfeit_verified"])
            self.assertTrue(self.submit()["forfeit_verified"])
            bridge.assert_called_once_with(123, FORFEIT_OPERATION, "forfeit_state 60794087 1 18118 4713 6 8",
                                           request_id="forfeit-c")

    def test_historical_accepted_or_foreign_demands_cannot_be_forfeited(self):
        for before in (self.snapshot(2), self.snapshot(3, bidder="SLO")):
            with patch("native_game.request") as bridge, \
                    patch("native_peace_conference.capture_conferences", return_value=before):
                with self.assertRaisesRegex(ValueError, "No unique owned contested"):
                    self.submit()
                bridge.assert_not_called()


class PeaceConferenceNativeMarkerTests(unittest.TestCase):
    def test_manager_enumerates_stable_live_active_identity_with_no_writes(self):
        game, memory = FakeGame(), Memory()
        state, base, item, array = 0x20000000, 0x10000000, 0x30000300, 0x30000000
        memory.put(base + 0x33DD6B0, "Q", state)
        memory.put(state + 0x468, "i", 60794087)
        memory.put(state + 0x4E0, "QQii", base + 0x279EE58, array, 1, 1)
        memory.put(array, "Q", item)
        memory.put(item, "QQ", base + 0x29CDA28, (18118 << 32) | 4713)
        with patch("native_peace_conference.process_creation_time", return_value=game.creation_time):
            self.assertEqual(read_active_ids(game, game.status(), 60794087, reader_factory=lambda _: memory),
                             {"date_raw": 60794087, "active": [{"id": 18118, "type": 4713}], "completed": []})
            memory.put(item + 0xDD, "B", 1)
            self.assertEqual(read_active_ids(game, game.status(), 60794087, reader_factory=lambda _: memory),
                             {"date_raw": 60794087, "active": [], "completed": [{"id": 18118, "type": 4713}]})
            with self.assertRaisesRegex(RuntimeError, "date or state changed"):
                read_active_ids(game, game.status(), 60794086, reader_factory=lambda _: memory)

    def test_pending_directory_returns_only_the_controlled_players_exact_actions(self):
        game, memory = FakeGame(), Memory()
        base, state, array, item = 0x10000000, 0x20000000, 0x30000000, 0x30000300
        head, foreign, own, turn, actions, demand = tuple(range(0x30001000, 0x30007000, 0x1000))
        memory.put(base + 0x33DD6B0, "Q", state)
        memory.put(state + 0x468, "i", 60794087)
        memory.put(state + 0x520, "i", 77)
        memory.put(state + 0x4E0, "QQii", base + 0x279EE58, array, 1, 1)
        memory.put(array, "Q", item)
        memory.put(item, "QQ", base + 0x29CDA28, (18118 << 32) | 4713)
        memory.put(item + 0x1E8, "QQ", head, 2)
        memory.put(head + 8, "Q", foreign)
        memory.put(head + 0x19, "B", 1)
        memory.put(foreign, "QQQ", own, head, head)
        memory.put(foreign + 0x20, "i", 286)
        # The foreign record is deliberately not even readable as a turn.
        memory.put(own, "QQQ", head, foreign, head)
        memory.put(own + 0x20, "i4xQ", 77, turn)
        memory.put(turn, "Qi4xQii", base + 0x29EAEC0, 77, actions, 1, 1)
        memory.put(actions, "Q", demand)
        memory.put(demand, "Q", base + 0x2A4C7B0)
        memory.put(demand + 0x30, "iii4xi4xi", 77, 6, 77, 95, 8)

        def read(actor):
            return read_active_ids(game, game.status(), 60794087, actor_index=actor,
                                   reader_factory=lambda _: memory)["own_pending_biddings"]

        with patch("native_peace_conference.process_creation_time", return_value=game.creation_time):
            self.assertEqual(read(77), [{"id": {"id": 18118, "type": 4713}, "action_count": 1,
                "state_demands": [{"state_id": 8, "giver_index": 6, "beneficiary_index": 77, "cost": 95}]}])
            with self.assertRaisesRegex(RuntimeError, "currently controlled"):
                read(286)
            memory.put(state + 0x520, "i", 1)
            self.assertEqual(read(1), [])


if __name__ == "__main__":
    unittest.main()
