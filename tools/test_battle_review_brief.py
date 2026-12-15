"""Offline battle review checks; real archived inputs are never rewritten."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from battle_review_brief import CONTROL_KEY, KEY, TASK, build, frozen_controls, previous_for_private
from model_trial import NATIVE_BRIEF_V6, call_country, validate_trial_request
from showrunner import settings
from test_showrunner import CONFIG, intent

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / "runs/campaigns/dev_pair_549_private_01/trials/turn_001/private_reviews/review_005"
TACTICAL = ROOT / "runs/dev_war_choice_20261118/change_watch/review13"
TAGS = ["GER", "ITA"]


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def archived(path):
    observed = read(path / "observations/GER.json")
    record = read(path / "model_calls/native_request_GER.json")
    return observed, json.loads(record["messages"][1]["content"]), record["response"]


def capture(observed, original, responses, *, show, phase="decision"):
    messages = []
    def answer(_config, current):
        messages.append(json.loads(current[1]["content"]))
        return responses[len(messages) - 1], {}
    with TemporaryDirectory() as tmp, patch("model_trial.complete", side_effect=answer):
        result = call_country(Path(tmp), CONFIG, observed, phase, original.get("public_diplomacy", []),
                              tags=TAGS, show_config=settings(show, TAGS),
                              intent=original.get("own_pre_diplomacy_intent"))
    return result, messages


def show_options(**extra):
    return {"native_projection_version": NATIVE_BRIEF_V6, "action_limit": 6, "step_hours": 48,
            "command_review_version": "v2", "maneuver_review": True, **extra}


class BattleReviewTests(unittest.TestCase):
    def test_unknowns_keep_readback_and_own_losses_separate(self):
        battle = {"battle_id": 4, "province_id": 10, "role": "attacker", "own_division_ids": [7]}
        previous = {"country": "GER", "date": "1939.9.9.1", "date_raw": 100,
                    "army": {"combat_observation_available": True, "active_battles": [battle]},
                    "divisions": [{"id": 7, "organisation": 20}],
                    "information_context": {"country": "GER", "date": "1939.9.9.1", "battles": [
                        {**battle, "losses": {"scope": "unknown_mixed_or_missing_tags", "manpower_lost": 123}}]}}
        current = {"country": "GER", "date": "1939.9.9.2", "date_raw": 101,
                   "army": {"combat_observation_available": False, "active_battles": None,
                            "maneuver_places": {"10": {"state_name": "州主权不算实证", "controller": "GER"}}},
                   "action_options": {}, "divisions": [{"id": 8}, {"id": 7, "country": "ITA"}]}
        private = {"country": "GER", "previous_own_orders": [
            {"country": "GER", "action": {"id": "previous", "type": "division.stop",
                "args": {"unit_id": 7, "source": 50, "expected_path": [10], "expected_date": 100}},
             "status": "unknown", "effect_status": "unknown",
             "verification": {"verified": False, "observations": {"province": 50, "path": [10]}}}]}
        result = build(current, "decision", private=private, intent=intent("GER"), previous=previous)
        engagement, = result["engagements"]
        self.assertEqual(engagement["status"], "unknown")
        for field in ("controller", "controller_source", "outcome", "own_cost_now", "last_observed_own_cost",
                      "own_division_ids_now"):
            self.assertIsNone(engagement[field], field)
        self.assertEqual(result["own_divisions"], [{"id": 7, "observed": False}])
        order, = result["own_orders"]
        self.assertIs(order["effect_verified_at_dispatch"], False)
        self.assertEqual(order["dispatch_readback"], [{"unit_id": 7, "province": 50, "path": [10]}])
        with self.assertRaisesRegex(ValueError, "another country"):
            build(current, "decision", private=private, previous={**previous, "country": "ITA"})

    def test_active_player_rebuilds_the_private_brief_after_query_and_offline(self):
        from active_player_audit import audit_active_player
        from native_observation import _digest
        from test_native_observation import observe
        from verify_campaign import Audit

        observed = observe("GER")
        observed["army"].update(combat_observation_available=True, active_battles=[
            {"battle_id": 9, "province_id": 11, "role": "defender", "own_division_ids": [7]}])
        world = {"date_raw": observed["date_raw"], "states": {"1": {"owner": "GER", "controller": "GER"}}}
        self.assertEqual(frozen_controls(observed, world), {})
        world["provinces"] = {"10": {"controller": "GER"}, "11": {"controller": "ITA"}}
        self.assertEqual(frozen_controls(observed, {**world, "date_raw": world["date_raw"] - 1}), {})
        observed[CONTROL_KEY] = frozen_controls(observed, world)
        self.assertEqual(observed[CONTROL_KEY], {"11": "ITA"})
        observed["observation_id"] = _digest({k: v for k, v in observed.items() if k != "observation_id"})
        policy = intent("GER")
        anchor = {"intent": policy, "decision": {"country": "GER", "reason": "保持现有军令", "actions": []},
                  "turn_id": 1}
        show = settings(show_options(review_mode="tactical", operation_anchors={"GER": anchor},
                                     active_player_tools=True), TAGS)
        prompts = []
        def answer(_config, current):
            payload = json.loads(current[1]["content"])
            prompts.append(payload)
            if len(prompts) == 1:
                return {"queries": [{"collection": "units", "ids": [7]}]}, {}
            return {"identity": payload["own_observation"]["identity"], "actions": [], "reason": "继续观察"}, {}

        with TemporaryDirectory() as tmp, patch("model_trial.complete", side_effect=answer):
            directory = Path(tmp)
            call_country(directory, CONFIG, observed, "decision", [], tags=TAGS, show_config=show, intent=policy)
            calls = {path.stem: read(path) for path in (directory / "model_calls").glob("*.json")}
            self.assertEqual(len(prompts), 2)
            for payload in prompts:
                engagement, = payload["own_observation"][KEY]["engagements"]
                self.assertEqual((engagement["role"], engagement["controller"], engagement["controller_source"]),
                                 ("defender", "ITA", "frozen_world.provinces"))
            audit = Audit(directory)
            self.assertTrue(audit_active_player(audit, directory, "GER", CONFIG, show,
                                                observed, observed, calls, "review"), audit.checks)

    @unittest.skipUnless((PRIVATE / "observations/GER.json").is_file(), "local frozen campaign not present")
    def test_frozen_11h_review_prioritizes_ended_battle_receipts_without_guessing_outcome(self):
        observed, original, answer = archived(PRIVATE)
        show = show_options(private_player_reviews=True, private_review_scope="maneuver", player_change_review=True,
                            own_private_review=original["own_private_review"],
                            previous_own_battle_observation=previous_for_private(PRIVATE, None, "GER"))
        for v2 in (False, True):
            with self.subTest(v2=v2):
                options = deepcopy(show)
                if not v2:
                    options.pop("command_review_version")
                decision, (payload,) = capture(observed, original, [answer], show=options)
                self.assertEqual(decision["actions"], [])
                if not v2:
                    self.assertNotIn(KEY, payload["own_observation"])
                    self.assertFalse(payload["task"].startswith(TASK))
                    continue
                info = payload["own_observation"]
                self.assertEqual(next(iter(info)), KEY)
                brief = info[KEY]
                engagement, = brief["engagements"]
                self.assertEqual((engagement["province_id"], engagement["battle_id"], engagement["status"],
                                  engagement["controller"]), (549, 3457, "ended_for_own_country", "FRA"))
                self.assertEqual(engagement["own_division_ids_previously"], [11, 9995])
                self.assertEqual(engagement["own_division_ids_now"], [])
                self.assertIsNone(engagement["outcome"])
                self.assertIsNone(engagement["own_cost_now"])
                self.assertEqual((engagement["last_observed_own_cost"]["date"],
                                  engagement["last_observed_own_cost"]["manpower_lost"]), ("1939.11.21.10", 6054))
                self.assertEqual(brief["comparison_date_raw"], observed["date_raw"] - 1)
                self.assertEqual({r["id"]: r["path"] for r in brief["own_divisions"]}, {11: [], 9254: [], 9995: []})
                self.assertEqual([r["effect_status"] for r in brief["own_orders"]], ["ordered", "full", "full"])
                self.assertEqual(brief["own_policy"]["current_intent"]["goal"], original["own_pre_diplomacy_intent"]["goal"])
                self.assertTrue(payload["task"].startswith(TASK))

    @unittest.skipUnless((TACTICAL / "observations/GER.json").is_file(), "local frozen review not present")
    def test_frozen_review13_exposes_sixth_stop_with_guards_and_keeps_other_directions_queryable(self):
        observed, original, answer = archived(TACTICAL)
        operation = original["own_operation_plan"]
        anchors = {"GER": {"intent": {**intent("GER"), "goal": operation["goal"], "plan": operation["plan"]},
                           "decision": {**operation["sealed_decision"], "country": "GER"},
                           "turn_id": operation["source_turn"]}}
        options = show_options(review_mode="tactical", operation_anchors=anchors)
        query = {"queries": [{"collection": "actions", "action_type": "division.move", "offset": 1, "limit": 1}]}
        decision, (first, final) = capture(observed, original, [query, answer], show=options)
        selected, = decision["actions"]
        self.assertEqual(selected["args"]["unit_id"], 11014)
        self.assertEqual(observed["action_options"]["division.stop"].index(selected), 5)
        validate_trial_request(decision, observed, 6)
        for payload in (first, final):
            info = payload["own_observation"]
            brief = info[KEY]
            self.assertNotIn(selected, info["action_options"]["division.stop"])
            self.assertIn(selected, brief["related_actions"]["division.stop"])
            self.assertEqual([a["args"]["unit_id"] for a in brief["related_actions"]["division.stop"]],
                             [21, 9254, 9995, 11014])
            engagement, = brief["engagements"]
            self.assertEqual((engagement["province_id"], engagement["role"], engagement["status"],
                              engagement["own_cost_now"]["manpower_lost"], engagement["own_cost_delta"]["manpower_lost"]),
                             (549, "attacker", "active", 2577, 1147))
            division = next(r for r in brief["own_divisions"] if r["id"] == 11014)
            self.assertEqual((division["path"], division["organisation"]), ([549], 10.27124))
        unrelated, = final["own_query_results"]["results"][0]["rows"]
        self.assertEqual(unrelated["args"]["target"], 678)
        self.assertIn("battle_review.related_actions", final["task"])
        public, (payload,) = capture(observed, original, [{"country": "GER", "message": "目前保持原令。"}],
                                     show=options, phase="diplomacy")
        self.assertEqual(public["country"], "GER")
        self.assertNotIn(KEY, payload["own_observation"])


if __name__ == "__main__":
    unittest.main()
