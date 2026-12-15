import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import battle_stop_selection as stop
from model_trial import call_country, validate_trial_request
from native_information import information_brief
from native_observation import to_native_plan
from player_change_review import limit_scope
from showrunner import settings
from test_native_observation import active_order_snapshot, observe, request
from test_showrunner import CONFIG


def show():
    return settings({"private_player_reviews": True, "private_review_scope": "maneuver",
                     "player_change_review": True, "command_review_version": "v2",
                     "full_stop_candidates": True, "battle_stop_selection": True,
                     "native_projection_version": "iron.native-brief.v6"}, ["AUS", "ITA"])


def frozen():
    data = active_order_snapshot()
    data["native_order_capabilities"]["batch_stop_limit"] = 64
    data["divisions"]["units"][4]["province"] = 15
    own = observe(snapshots=data, full_stop_candidates=True)
    battle = {"battle_id": 3457, "province_id": 549, "role": "attacker",
              "own_division_ids": [*range(1, 8), 9001]}
    own["army"].update(active_battles=[battle], comparison_date_raw=96)
    own["information_context"] = {"country": "AUS", "date": own["date"],
                                  "battles": [{**battle, "front_ids": [1], "reserve_ids": [5]}]}
    own["divisions"][0].update(organisation=23, changes_since_previous={"organisation": -2})
    return limit_scope(own, show())


def choose(*ids):
    return {"type": stop.KIND, "battle_id": 3457, "unit_ids": list(ids)}


class BattleStopSelectionTests(unittest.TestCase):
    def test_menu_is_private_complete_and_has_no_default(self):
        own = frozen()
        menu = information_brief(own, "decision")[stop.KEY][0]
        self.assertEqual([u["unit_id"] for u in menu["units"]], list(range(1, 8)))
        self.assertEqual([u["position"] for u in menu["units"][:5]], ["front", "unknown", "unknown", "unknown", "reserve"])
        self.assertEqual(menu["units"][0]["organisation_change"], -2)
        self.assertIsNone(menu["units"][1]["organisation_change"])
        self.assertNotIn(stop.KEY, information_brief(own, "diplomacy"))
        for changes in ({"ready": False}, {"batch_stop_limit": 1}):
            other = copy.deepcopy(own)
            other["army"]["native_order_capabilities"].update(changes)
            self.assertEqual(stop.roster(other), [])

    def test_mock_player_to_sealed_native_plan(self):
        own = frozen()
        for ids in ([], [5], [5, 1], list(range(1, 8))):
            raw_actions = [choose(*ids)] if ids else []
            def answer(_config, messages):
                payload = json.loads(messages[1]["content"])
                self.assertIn(stop.TASK, payload["task"])
                self.assertEqual(len(payload["own_observation"][stop.KEY][0]["units"]), 7)
                return {"identity": payload["own_observation"]["identity"], "actions": raw_actions,
                        "reason": "按原方针。"}, {"requested_model": CONFIG["model"]}
            with self.subTest(ids=ids), TemporaryDirectory() as temp, patch("model_trial.complete", side_effect=answer):
                sealed = call_country(Path(temp), CONFIG, own, "decision", [], tags=["AUS", "ITA"], show_config=show())
                record = json.loads((Path(temp) / "model_calls/decision_AUS.json").read_text(encoding="utf-8"))
                self.assertEqual(record["response"]["actions"], raw_actions)
                self.assertEqual(record["validated_request"], sealed)
                plan = to_native_plan({"AUS": sealed}, {"AUS": own}, shared_players=["AUS", "ITA"])
                actions = plan["countries"][0]["actions"]
                self.assertEqual(len(actions), int(bool(ids)))
                if len(ids) == 1:
                    self.assertEqual(actions[0]["kind"], "division.stop")
                if len(ids) > 1:
                    self.assertEqual(actions[0]["kind"], stop.KIND)
                    self.assertEqual([u["unit_id"] for u in actions[0]["units"]], sorted(ids))

    def test_only_the_frozen_subset_may_pass(self):
        own = frozen()
        for invalid in (choose(), choose(1, 1), choose(1, True), choose(1, 8), choose(9001),
                        {**choose(1, 5), "battle_id": 9}, {**choose(1, 5), "source": 10}):
            with self.subTest(choice=invalid), self.assertRaises(ValueError):
                stop.bind(request(own, [invalid]), own)
        bound = stop.bind(request(own, [choose(1, 5)]), own)
        for field, wrong in (("unit_id", 2), ("source", 99), ("expected_path", [549])):
            changed = copy.deepcopy(bound)
            changed["actions"][0]["args"]["units"][0][field] = wrong
            with self.assertRaises(ValueError):
                validate_trial_request(changed, own)
        with self.assertRaises(ValueError):
            validate_trial_request(stop.bind(request(own, [choose(1, 5), choose(7)]), own), own, 1)
        off = copy.deepcopy(own)
        del off[stop.KEY]
        with self.assertRaises(ValueError):
            stop.bind(request(off, [choose(1, 5)]), off)
        with self.assertRaises(ValueError):
            stop.bind(bound, own)  # The model cannot supply its own guards.
