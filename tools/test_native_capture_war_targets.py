"""Opt-in own war-target relation capture without enemy inventory or writes."""
import tempfile
import unittest
from unittest.mock import patch

from native_capture import capture
from test_native_capture import FakeGame


class WarGame(FakeGame):
    indices = {"GER": 1, "ITA": 2, "POL": 10}

    def __init__(self):
        super().__init__()
        self.current = "GER"
        self.available = True
        self.goal_available = True
        self.at_war = False
        self.goal_recipient = 10
        self.goal_actor = 1

    def country_status(self, tag, **kwargs):
        assert tag != "POL", "capture must not acquire target control or inventory"
        return {"state": {"tag": tag, "country_index": self.indices[tag],
                           "played_index": self.indices[self.current],
                           "paused": True, "ai_enabled": False,
                           "date_raw": 60762795, "date": "1936-05-24T03:00:00"}}

    def war_goals(self, tag, **kwargs):
        return {"country": tag, "goals": self.goals(tag)}

    def goals(self, tag):
        return ([{"available": self.goal_available, "actor_index": self.goal_actor,
                  "recipient_index": self.goal_recipient, "handle": "0x100000001"}]
                if tag == "GER" and self.available else [])

    def war_status(self, tag, other, **kwargs):
        return {"at_war": self.at_war if other == "POL" else False,
                "actor_index": self.indices[tag], "recipient_index": self.indices[other],
                "goals": self.goals(tag)}


class WarTargetCaptureTests(unittest.TestCase):
    def take(self, game, **kwargs):
        from native_events import unavailable
        world = {"source": {"kind": "test"}, "public_wars": [], "countries": {"GER": {}, "ITA": {}},
                 "states": {}, "provinces": {}}
        with tempfile.TemporaryDirectory() as folder, \
                patch("native_capture.read_world", return_value=world), \
                patch("native_events.read_pending", return_value=unavailable("test")):
            return capture(game, ["GER", "ITA"], folder, "test", 1, map_context={}, **kwargs)

    def test_available_own_pol_goal_becomes_declare_candidate_only_with_opt_in(self):
        legacy = self.take(WarGame())
        self.assertEqual(legacy["observations"]["GER"]["action_options"]["diplomacy.declare_war"], [])
        game = WarGame()
        result = self.take(game, war_target_tags=["POL", "GER", "POL", "ITA"])
        menu = result["observations"]["GER"]["action_options"]["diplomacy.declare_war"]
        self.assertEqual(len(menu), 1)
        self.assertEqual(menu[0]["args"]["recipient"], "POL")
        self.assertEqual(menu[0]["args"]["goal_handle"], "0x100000001")
        self.assertEqual(result["manifest"]["war_target_tags"], ["POL", "GER", "ITA"])
        calls = result["manifest"]["calls"]
        self.assertEqual([r["args"] for r in calls if r["method"] == "war_status"],
                         [("GER", "ITA"), ("GER", "POL"), ("ITA", "GER"), ("ITA", "POL")])
        self.assertEqual(set(result["snapshots"]), {"GER", "ITA"})
        self.assertEqual(game.switches, [("GER", "ITA"), ("ITA", "GER")])
        self.assertTrue(all(r["args"][0] in ("GER", "ITA") for r in calls
                            if r["method"] in ("units", "air", "navy", "country_status", "war_goals")))
        self.assertEqual(game.current, "GER")

    def test_no_goal_already_war_wrong_recipient_or_foreign_actor_never_offer(self):
        for field, value in (("available", False), ("goal_available", False), ("at_war", True), ("goal_recipient", 2), ("goal_actor", 2)):
            with self.subTest(field=field):
                game = WarGame()
                setattr(game, field, value)
                result = self.take(game, war_target_tags=["POL"])
                pol = [r for r in result["observations"]["GER"]["action_options"]["diplomacy.declare_war"]
                       if r["args"]["recipient"] == "POL"]
                self.assertEqual(pol, [])

    def test_default_and_explicit_empty_preserve_snapshots_menu_and_call_order(self):
        implicit = self.take(WarGame())
        explicit = self.take(WarGame(), war_target_tags=())
        self.assertEqual(implicit["snapshots"], explicit["snapshots"])
        for tag in ("GER", "ITA"):
            self.assertEqual(implicit["observations"][tag]["action_options"], explicit["observations"][tag]["action_options"])
        calls = lambda result: [(r["method"], r["args"]) for r in result["manifest"]["calls"]]
        self.assertEqual(calls(implicit), calls(explicit))
        self.assertNotIn("war_target_tags", implicit["manifest"])
        self.assertNotIn("war_target_tags", explicit["manifest"])

    def test_invalid_targets_fail_before_any_game_call(self):
        for targets in ("POL", None, ["pol"], ["POL;"], [1], ["PL"], {"POL"}):
            with self.subTest(targets=targets):
                game = WarGame()
                with patch.object(game, "status") as status, self.assertRaisesRegex(ValueError, "war_target_tags"):
                    self.take(game, war_target_tags=targets)
                status.assert_not_called()


if __name__ == "__main__":
    unittest.main()
