"""Offline density-clock acceptance using the existing native turn fake host."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from native_pacing import DEFAULT_POLICY, event_requires_review, select_step_hours, validate_policy
from native_turn import NativeTurn
from test_native_turn import FakeGame, plan


CANDIDATE = {"peace_hours": 288, "war_hours": 24, "critical_hours": 12,
             "chunk_hours": 6, "combat_start_interrupt": True}


class CombatEdges:
    """Fake query adapter: snapshots are real-to-the-fake, not forecast events."""
    def __init__(self, snapshot):
        self.snapshot = snapshot
        self.previous = None

    def __call__(self, turn, controls):
        current = self.snapshot(turn.date_raw)
        # None means unavailable. Do not bridge the unobserved interval with an
        # assumed empty battlefield, or unknown -> active becomes a false edge.
        started = current - self.previous if current is not None and self.previous is not None else set()
        self.previous = current
        return {"combat_started": bool(started), "combat_observation": {
            "availability": "unknown" if current is None else "supported",
            "date_raw": turn.date_raw, "new_battle_ids": sorted(started)}}


class DensityClockTests(unittest.TestCase):
    def run_turn(self, hours, observer=None, *, policy=None, game=None):
        game = FakeGame() if game is None else game
        candidate = plan()
        candidate.update(step_hours=hours, clock_policy=CANDIDATE if policy is None else policy)
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "turn"
            result = NativeTurn(game, candidate, output, boundary_observer=observer, poll_interval=0).run()
            self.assertEqual(json.loads((output / "plan.json").read_text()), candidate)
        return game, result

    def test_peace_large_budget_war_and_critical_spans(self):
        for at_war, events, expected in ((False, [], 288), (True, [], 24),
                                         (True, [{"combat_started": True}], 12)):
            choice = select_step_hours(at_war=at_war, public_events=events, policy=CANDIDATE)
            self.assertEqual(choice["step_hours"], expected)
            game, result = self.run_turn(expected)
            self.assertEqual(result["step_hours"], expected)
            self.assertEqual([p for op, p, _ in game.calls if op == "native_clock_v1" and p.startswith("step ")],
                             ["step 6"] * (expected // 6))
            self.assertEqual(sum(p.startswith("post_unit ") for _, p, _ in game.calls), 1)

    def test_first_real_combat_ends_original_budget_at_query_boundary(self):
        start = FakeGame().date
        observer = CombatEdges(lambda date: set() if date == start else {"battle-7"})
        game, result = self.run_turn(288, observer)
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["step_hours"], 6)
        self.assertEqual(result["remaining_budget_hours"], 282)
        self.assertTrue(result["early_end"]["details"]["combat_started"])
        self.assertEqual(sum(p.startswith("step ") for _, p, _ in game.calls), 1)

    def test_existing_combat_does_not_restart_every_chunk_or_next_turn(self):
        for _ in range(2):
            _, result = self.run_turn(24, CombatEdges(lambda date: {"battle-7"}))
            self.assertEqual(result["step_hours"], 24)
            self.assertIsNone(result["early_end"])

    def test_second_battle_during_existing_combat_is_a_new_edge(self):
        start = FakeGame().date
        _, result = self.run_turn(24, CombatEdges(lambda date: {"battle-7"} if date == start else {"battle-7", "battle-8"}))
        self.assertEqual(result["step_hours"], 6)

    def test_unknown_then_active_cannot_prove_combat_started(self):
        start = FakeGame().date
        _, result = self.run_turn(24, CombatEdges(lambda date: None if date == start else {"battle-7"}))
        self.assertEqual(result["step_hours"], 24)

    def test_flag_is_opt_in_and_no_default_json_shape_change(self):
        self.assertEqual(validate_policy({}), DEFAULT_POLICY)
        self.assertNotIn("combat_start_interrupt", select_step_hours(at_war=True)["policy"])
        for policy in ({}, {"combat_start_interrupt": False}):
            self.assertFalse(event_requires_review({"combat_started": True}, validate_policy(policy)))
            _, result = self.run_turn(24, lambda turn, controls: {
                "combat_started": turn.date_raw > 60762746}, policy=policy)
            self.assertEqual(result["step_hours"], 24)
        for invalid in (0, 1, "true", None):
            with self.assertRaises(ValueError):
                validate_policy({"combat_start_interrupt": invalid})

    def test_event_list_marker_is_consumed(self):
        _, result = self.run_turn(24, lambda turn, controls: {
            "public_events": [{"kind": "combat_started"}] if turn.date_raw > 60762746 else []})
        self.assertEqual(result["step_hours"], 6)

    def test_pending_decision_retains_original_budget_and_never_reposts_orders(self):
        game = FakeGame()
        start = game.date
        candidate = plan()
        candidate.update(step_hours=24, clock_policy=CANDIDATE)
        gate = {"pending": True}
        observer = CombatEdges(lambda date: {"ongoing-battle"})
        options = {"boundary_observer": observer, "poll_interval": 0,
                   "event_provider": lambda turn, controls: {"pending":
                       [{"id": "decision"}] if gate["pending"] and turn.date_raw > start else []}}
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "turn"
            result = NativeTurn(game, candidate, output, **options).run()
            self.assertEqual(result["clock_interruption"]["remaining_budget_hours"], 18)
            gate["pending"] = False
            result = NativeTurn(game, candidate, output, **options).resume_interrupted()
            self.assertEqual(result["step_hours"], 24)
            self.assertEqual(result["remaining_budget_hours"], 0)
        self.assertEqual(sum(p.startswith("post_unit ") for _, p, _ in game.calls), 1)
        self.assertEqual(sum(p.startswith("step ") for _, p, _ in game.calls), 4)


if __name__ == "__main__":
    unittest.main()
