import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

import native_peace_round as peace


class PeaceRoundTests(unittest.TestCase):
    identity = {"date_raw": 60794087, "played_index": 1, "conference_id": 18118, "conference_type": 4713}
    conference = {"id": 18118, "type": 4713}

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.game = SimpleNamespace(pid=123, creation_time=45, journal=Path(tmp.name))
        self.before = dict(self.identity, kind="peace_round", winner=True, done=False,
                           pending=False, completed=False, archived_turns=2, score=1000)
        self.row = {"id": self.conference, "phase": "active", "role": "winner", "own_done": False,
                    "losers": ["LUX"], "own_bidding_records": 2, "own_recorded_state_demands": [],
                    "own_pending_bidding": None, "own_empty_bidding_records": [1, 2],
                    "own_score": {"recorded_score": 1000}}
        self.snap = {"date_raw": 60794087, "date": "1939.12.18.24", "country": "GER", "conferences": [self.row],
                     "witness": {"control": {"played_index": 1}, "live_manager": {
                         "queue_head": {**self.conference, "completed": False}}}}
        self.view = {"state": "available", "round": self.before, "own": self.row, "snapshot": self.snap}

    def result(self, **fields):
        return {"snapshot": {**self.snap, "conferences": [{**self.row, **fields}]}}

    def receipt(self, kind="peace_pass_command", *, posted=False, **fields):
        return {**self.identity, "kind": kind, "archived_before": 2, "score": 1000,
                "constructed": True, "can_execute": True, "posted": posted, "queue_accepted": posted, **fields}

    def draft_pass(self):
        self.game.call = unittest.mock.Mock(return_value=self.receipt())
        return peace.quote(self.game, self.view, "pass", {})

    def test_view_rejects_saved_score_or_round_drift_and_drops_raw_evidence(self):
        self.game.call = unittest.mock.Mock(return_value=self.before)
        with patch("native_peace_round.capture_conferences", return_value=self.snap):
            result = peace.observe(self.game, "GER", "private", "saves")
            self.assertEqual(result["state"], "available")
            self.assertNotIn("witness", peace.private_player_view(result))
            self.game.call.return_value = {**self.before, "archived_turns": 3}
            with self.assertRaisesRegex(RuntimeError, "ordinal"):
                peace.observe(self.game, "GER", "private", "saves")

    def test_normal_archive_omits_actions_for_a_pass(self):
        from native_peace_conference import project_conferences
        parsed = {"date": "1939.12.18.24", "peace_conference": {"active_peace": {
            "id": self.conference, "winners": {"GER": {"score": 1000}}, "losers": {"LUX": {}},
            "history": {"GER": {"bidding": [{"country": "GER"}, {"country": "GER", "actions": {"war_reparations": {}}}]}}
        }}}
        row, = project_conferences(parsed, "GER", round_evidence=True)["conferences"]
        self.assertEqual(row["own_empty_bidding_records"], [1])

    def test_pass_waits_or_needs_the_exact_empty_archived_record(self):
        q = self.draft_pass()
        self.assertEqual(peace.mutation_wire(q), "pass 60794087 1 18118 4713 2")
        self.assertEqual(peace.classify(q, self.result(own_pending_bidding={"id": self.conference, "action_count": 0, "state_demands": []})), "waiting")
        self.assertEqual(peace.classify(q, self.result(own_bidding_records=3)), "unknown")
        self.assertEqual(peace.classify(q, self.result(own_bidding_records=3, own_empty_bidding_records=[1, 2, 3])), "archived")

    def test_submit_checks_frozen_round_and_never_replays_unknown(self):
        q = self.draft_pass()
        request_id = "one-pass"
        self.game.call.reset_mock()
        self.game.call.return_value = {**self.before, "archived_turns": 3}
        with self.assertRaisesRegex(ValueError, "no longer open"):
            peace.submit(self.game, q, "private", "saves", request_id=request_id)
        self.assertEqual(self.game.call.call_count, 1)
        self.game.call.reset_mock()
        (self.game.journal / (request_id + ".json")).write_text(json.dumps({
            "intent": {"pid": 123, "creation_time": 45, "operation": peace.OPERATION,
                       "payload": peace.mutation_wire(q), "request_id": request_id},
            "status": "pending"}), encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "outcome is unknown"):
            peace.submit(self.game, q, "private", "saves", request_id=request_id)
        self.game.call.assert_not_called()

    def test_bundle_seals_per_state_and_total_and_requires_the_whole_archived_bid(self):
        self.row["loser_owned_state_ids"] = {"LUX": [8, 28]}
        self.game.country_status = lambda *a, **k: {"state": {"date_raw": 60794087, "played_index": 1,
                                                             "paused": True, "country_index": 6}}
        parts = [{"loser_index": 6, "state_id": 8, "cost": 61}, {"loser_index": 6, "state_id": 28, "cost": 24}]
        self.game.call = unittest.mock.Mock(return_value=self.receipt("peace_state_bundle", cost=85, demands=parts))
        demands = [{"giver": "LUX", "state_id": sid} for sid in (8, 28)]
        q = peace.quote(self.game, self.view, "bid_states", {"demands": demands})
        self.assertEqual(peace.quote_wire(q), "quote_states 60794087 1 18118 4713 2 2 6 8 6 28")
        self.assertEqual(peace.mutation_wire(q), "bid_states 60794087 1 18118 4713 2 2 6 8 61 6 28 24 1000 85")
        saved = [{"bidding_record": 3, "state_id": t["state_id"], "giver": "LUX", "beneficiary": "GER",
                  "cost": t["cost"], "native_status": 2} for t in parts]
        self.assertEqual(peace.classify(q, self.result(own_bidding_records=3, own_recorded_state_demands=saved[:1])), "unknown")
        self.assertEqual(peace.classify(q, self.result(own_bidding_records=3, own_recorded_state_demands=saved)), "archived")
        with self.assertRaisesRegex(ValueError, "distinct"):
            peace.quote(self.game, self.view, "bid_states", {"demands": [demands[0], demands[0]]})

    def test_puppet_bid_requires_own_proven_round_and_archives_its_distinct_recipient(self):
        from native_peace_conference import project_conferences

        self.row["loser_owned_state_ids"] = {"LUX": [8]}
        choice = {"giver": "LUX", "state_id": 8}
        with self.assertRaisesRegex(ValueError, "puppet demands enabled"):
            peace.quote(self.game, self.view, "bid_puppet_state", choice)
        self.view["puppet_supported"] = True
        self.game.country_status = lambda *a, **k: {"state": {"date_raw": 60794087, "played_index": 1,
                                                             "paused": True, "country_index": 6}}
        raw = self.receipt("peace_puppet_state", cost=64, state_id=8, loser_index=6, subject_index=6)
        self.game.call = unittest.mock.Mock(return_value=raw)
        q = peace.quote(self.game, self.view, "bid_puppet_state", choice)
        self.assertEqual(peace.quote_wire(q), "quote_puppet_state 60794087 1 18118 4713 6 8 2")
        self.assertEqual(peace.mutation_wire(q), "bid_puppet_state 60794087 1 18118 4713 6 8 1000 64 2")
        self.assertFalse(peace._receipt(q, {**raw, "subject_index": 76}, dispatched=False))
        pending = {"id": self.conference, "action_count": 1, "state_demands": [],
                   "puppet_demands": [{"state_id": 8, "giver_index": 6, "beneficiary_index": 1,
                                       "subject_index": 6, "cost": 64}]}
        self.assertEqual(peace.classify(q, self.result(own_pending_bidding=pending)), "waiting")
        archive = {"name": "puppet", "state": 8, "negotiator": "GER", "taker": "GER",
                   "giver": "LUX", "puppet": "LUX", "status": 2, "cost": 64}
        bids = [{"country": "GER"}, {"country": "GER"}, {"country": "GER", "actions": {"puppet": archive}}]
        parsed = {"date": self.snap["date"], "peace_conference": {"active_peace": {
            "id": self.conference, "winners": {"GER": {"score": 1000}, "SLO": {}},
            "losers": {"LUX": {}}, "history": {"GER": {"bidding": bids}}}}}
        row, = project_conferences(parsed, "GER", round_evidence=True)["conferences"]
        self.assertEqual(peace.classify(q, self.result(**row)), "archived")
        self.assertNotIn("own_recorded_puppet_demands",
                         project_conferences(parsed, "SLO", round_evidence=True)["conferences"][0])
        archive["puppet"] = "HOL"
        row, = project_conferences(parsed, "GER", round_evidence=True)["conferences"]
        self.assertEqual(peace.classify(q, self.result(**row)), "unknown")

    def test_liberation_requires_native_candidate_and_distinguishes_the_new_country(self):
        self.row.update(winners=["GER"], loser_owned_state_ids={"LUX": [8]})
        choice = {"giver": "LUX", "state_id": 8, "recipient": "RHI"}
        targets = dict(self.identity, ok=True, kind="peace_liberation_targets",
                       archived_before=2, targets=[choice])
        self.assertFalse(peace.valid_liberation_targets(self.view, {**targets, "targets": [choice, choice]}))
        self.assertFalse(peace.valid_liberation_targets(
            self.view, {**targets, "targets": [{**choice, "recipient": "GER"}]}))
        self.game.country_status = lambda tag, **kw: {"state": {
            "date_raw": 60794087, "played_index": 1, "paused": True, "country_index": {"RHI": 136, "LUX": 6}[tag]}}
        self.game.call = unittest.mock.Mock(return_value=targets)
        self.view["liberation_evidence"] = peace.discover_liberation(self.game, self.view)
        with self.assertRaisesRegex(ValueError, "current liberation candidates"):
            peace.quote(self.game, self.view, "bid_liberate_state", {**choice, "recipient": "BEL"})
        self.game.call.return_value = self.receipt("peace_liberate_state", cost=64, state_id=8,
                                                   loser_index=6, recipient_index=136)
        q = peace.quote(self.game, self.view, "bid_liberate_state", choice)
        self.assertEqual(peace.quote_wire(q), "quote_liberate_state 60794087 1 18118 4713 6 8 136 2")
        self.assertEqual(peace.mutation_wire(q), "bid_liberate_state 60794087 1 18118 4713 6 8 136 1000 64 2")
        after = [{"bidding_record": 3, **choice, "beneficiary": "GER", "cost": 64, "native_status": 2}]
        self.assertEqual(peace.classify(
            q, self.result(own_bidding_records=3, own_recorded_liberation_demands=after)), "archived")
        self.assertEqual(peace.classify(
            q, self.result(own_bidding_records=4, own_recorded_liberation_demands=after)), "unknown")

    def test_mixed_quote_preserves_type_and_release_recipient_through_archive(self):
        self.row.update(winners=["GER"], loser_owned_state_ids={"LUX": [8, 27, 28]})
        self.view["mixed_supported"] = True
        release = {"giver": "LUX", "state_id": 8, "recipient": "RHI"}
        self.view["liberation_evidence"] = dict(
            self.identity, ok=True, kind="peace_liberation_targets", archived_before=2, targets=[release])
        self.game.country_status = lambda tag, **kw: {"state": {
            "date_raw": 60794087, "played_index": 1, "paused": True, "country_index": {"RHI": 136, "LUX": 6}[tag]}}
        part = [{"kind": "liberate", "loser_index": 6, "state_id": 8, "recipient_index": 136, "cost": 110},
                {"kind": "puppet", "loser_index": 6, "state_id": 27, "recipient_index": 6, "cost": 46},
                {"kind": "take", "loser_index": 6, "state_id": 28, "cost": 86}]
        self.game.call = unittest.mock.Mock(return_value=self.receipt("peace_mixed_bundle", cost=242, demands=part))
        action = {"demands": [{"kind": "liberate", **release},
                              {"kind": "puppet", "giver": "LUX", "state_id": 27},
                              {"kind": "take", "giver": "LUX", "state_id": 28}]}
        q = peace.quote(self.game, self.view, "bid_demands", action)
        self.assertEqual(peace.mutation_wire(q),
                         "bid_demands 60794087 1 18118 4713 2 3 liberate 6 8 136 110 puppet 6 27 46 take 6 28 86 1000 242")
        base = dict(bidding_record=3, giver="LUX", beneficiary="GER", native_status=2)
        archived = {"own_recorded_liberation_demands": [dict(base, state_id=8, recipient="RHI", cost=110)],
                    "own_recorded_puppet_demands": [dict(base, state_id=27, subject="LUX", cost=46)],
                    "own_recorded_state_demands": [dict(base, state_id=28, cost=86)]}
        self.assertEqual(peace.classify(q, self.result(own_bidding_records=3, **archived)), "archived")
        del archived["own_recorded_puppet_demands"]
        self.assertEqual(peace.classify(q, self.result(own_bidding_records=3, **archived)), "unknown")

    def test_force_government_is_scoped_and_preserves_its_exact_type(self):
        from native_peace_conference import project_conferences

        self.row["loser_owned_state_ids"] = {"LUX": [8, 28]}
        self.game.country_status = lambda *a, **k: {"state": {
            "date_raw": 60794087, "played_index": 1, "paused": True, "country_index": 6}}
        choice = {"giver": "LUX", "state_id": 8}
        with self.assertRaisesRegex(ValueError, "government demands enabled"):
            peace.quote(self.game, self.view, "bid_government", choice)
        self.view["government_supported"] = self.view["mixed_supported"] = True
        self.game.call = unittest.mock.Mock(return_value=self.receipt(
            "peace_government", cost=170, state_id=8, loser_index=6, recipient_index=6))
        q = peace.quote(self.game, self.view, "bid_government", choice)
        self.assertEqual(peace.quote_wire(q), "quote_government 60794087 1 18118 4713 6 8 2")
        self.assertEqual(peace.mutation_wire(q), "bid_government 60794087 1 18118 4713 6 8 1000 170 2")
        self.assertFalse(peace._receipt(q, {**q["build_receipt"], "recipient_index": 20}, dispatched=False))
        pending = {"id": self.conference, "action_count": 1, "state_demands": [],
                   "government_demands": [{"state_id": 8, "giver_index": 6, "beneficiary_index": 1,
                                           "recipient_index": 6, "cost": 170}]}
        self.assertEqual(peace.classify(q, self.result(own_pending_bidding=pending)), "waiting")
        archived = {"name": "force_government", "state": 8, "negotiator": "GER", "taker": "GER",
                    "giver": "LUX", "puppet": "LUX", "status": 2, "cost": 170}
        original = {"country": "GER", "actions": {"force_government": archived}}
        parsed = {"date": self.snap["date"], "peace_conference": {"active_peace": {
            "id": self.conference, "winners": {"GER": {"score": 1000}, "SLO": {}}, "losers": {"LUX": {}},
            "history": {"GER": {"bidding": [{"country": "GER"}, {"country": "GER"}, original]}}}}}

        def current(actor="GER"):
            return project_conferences(parsed, actor, round_evidence=True)["conferences"][0]

        self.assertEqual(peace.classify(q, self.result(**current())), "archived")
        self.assertNotIn("own_recorded_government_demands", current("SLO"))
        archived["puppet"] = "HOL"
        self.assertEqual(peace.classify(q, self.result(**current())), "unknown")
        archived["puppet"] = "LUX"
        government = {"kind": "government", "loser_index": 6, "state_id": 8, "recipient_index": 6, "cost": 170}
        take = {"kind": "take", "loser_index": 6, "state_id": 28, "cost": 40}
        self.game.call.return_value = self.receipt("peace_mixed_bundle", cost=210, demands=[government, take])
        m = peace.quote(self.game, self.view, "bid_demands", {"demands": [
            {"kind": "government", **choice}, {"kind": "take", "giver": "LUX", "state_id": 28}]})
        self.assertEqual(peace.mutation_wire(m),
                         "bid_demands 60794087 1 18118 4713 2 2 government 6 8 170 take 6 28 40 1000 210")
        original["actions"]["take_states"] = {k: v for k, v in archived.items() if k != "puppet"}
        original["actions"]["take_states"].update(name="take_states", state=28, cost=40)
        self.assertEqual(peace.classify(m, self.result(**current())), "archived")

    def test_single_state_bid_seals_cost_and_does_not_claim_territory(self):
        self.game.country_status = lambda *a, **k: {"state": {"date_raw": 60794087, "played_index": 1,
                                                             "paused": True, "country_index": 6}}
        self.game.call = unittest.mock.Mock(return_value=self.receipt("peace_state_demand", cost=61, state_id=8, loser_index=6))
        q = peace.quote(self.game, self.view, "bid_state", {"giver": "LUX", "state_id": 8})
        self.assertEqual(peace.mutation_wire(q), "bid_state 60794087 1 18118 4713 6 8 1000 61 2")
        pending = {"id": self.conference, "action_count": 1,
                   "state_demands": [{"state_id": 8, "giver_index": 6, "beneficiary_index": 1, "cost": 61}]}
        self.assertEqual(peace.classify(q, self.result(own_pending_bidding=pending)), "waiting")
        archived = [{"bidding_record": 3, "state_id": 8, "giver": "LUX", "beneficiary": "GER", "cost": 61, "native_status": 3}]
        self.assertEqual(peace.classify(q, self.result(own_bidding_records=3, own_recorded_state_demands=archived)), "archived")
        with self.assertRaisesRegex(ValueError, "sealed peace quote"):
            peace.submit(self.game, {**q, "cost": 62}, "private", "saves", request_id="price-tampered")


if __name__ == "__main__":
    unittest.main()
