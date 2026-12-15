import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import player_change_review as review
from model_trial import NATIVE_BRIEF_V6, call_country, own_history
from native_information import information_brief
from native_observation import to_native_plan, validate_request
from native_turn import NativeTurn
from showrunner import settings
from test_native_observation import MAP, STATE, observe, request, snapshot
from test_native_turn import FakeGame, plan
from test_showrunner import CONFIG
from verify_campaign import Audit


def frozen(tag="AUS", *, enabled=True, outcome=None):
    raw = snapshot(tag, date=FakeGame().date)
    raw["military"] = {
        "country": tag, "date_raw": FakeGame().date, "date": raw["date"], "availability": "available",
        "divisions": [{"id": 7, "location": 10, "organisation": 13.14119},
                      {"id": 8, "location": 10, "organisation": None}],
        "combat_observation_available": True,
        "active_battles": [{"battle_id": 90, "province_id": 11, "role": "attacker", "own_division_ids": [7, 8]}],
    }
    world = {**STATE, "provinces": {"10": {"controller": tag}, "11": {"controller": "ITA"}}}
    return observe(tag, raw, state=world, map_context=MAP, review_options=list(range(1, 9)),
                   review_default=8, player_change_review=enabled, own_change_review=outcome)


class SaveGame(FakeGame):
    def __init__(self, directory, values):
        super().__init__()
        self.directory, self.start, self.values = directory, self.date, values

    def call(self, op, payload="", *, request_id):
        result = super().call(op, payload, request_id=request_id)
        elapsed = self.date - self.start
        if op == "native_control_v1" and payload.startswith("status "):
            result["state"]["date"] = f"1939-08-24T{15 + elapsed:02}:00:00"
        if op == "native_control_v1" and payload.startswith("save "):
            name = payload.split()[1]
            value = self.values[elapsed - 1]
            (self.directory / (name + ".hoi4")).write_text(
                f'HOI4txt\ndate=1939.8.24.{16 + elapsed}\n'
                f'countries={{ AUS={{ units={{ division={{ id={{ id=7 }} organisation={value} }} }} }}'
                ' ITA={ units={ division={ id={ id=7 } organisation=99 } } } }\ncombat={}',
                encoding="utf-8",
            )
            result.update(kind="native_save_ack", basename=name)
        return result


class PlayerChangeReviewTests(unittest.TestCase):
    def test_v6_seals_selected_condition_and_optional_time_without_actions(self):
        own, other = frozen(), frozen("ITA", enabled=False)
        self.assertEqual(review.offer_brief(own[review.OFFER])["kinds"],
                         [review.ORGANISATION, review.BATTLES, review.CONTROL])
        condition = {"kind": review.ORGANISATION, "unit_id": 7, "op": "lte", "threshold": 10}
        state = settings({"native_projection_version": NATIVE_BRIEF_V6, review.FLAG: True,
                          review.FLAG + "_countries": ["AUS"]}, ["AUS", "ITA"])
        calls = []
        def answer(_config, messages):
            payload = json.loads(messages[1]["content"])
            calls.append(payload)
            return {"identity": payload["own_observation"]["identity"], "actions": [], "reason": "沿用军令",
                    "wait_condition": condition, "review_after_hours": 4}, {"requested_model": CONFIG["model"]}
        for active in (False, True):
            with self.subTest(active=active), TemporaryDirectory() as temp, patch("model_trial.complete", side_effect=answer):
                decision = call_country(Path(temp), CONFIG, own, "decision", [], tags=["AUS", "ITA"],
                                        show_config={**state, "active_player_tools": active})
                native = to_native_plan({"AUS": decision, "ITA": request(other)}, {"AUS": own, "ITA": other}, step_hours=8)
                self.assertIn("在1至8之间选一个整数", calls[-1]["task"])
                self.assertIn(review.FIELD, calls[-1]["task"])
                self.assertEqual(native["step_hours"], 4)
                self.assertEqual(native[review.PLAN], {
                    "AUS": {"date_raw": own["date_raw"], "condition": condition, "baseline": 13.14119}})
                self.assertTrue(all(not row["actions"] for row in native["countries"]))
        self.assertFalse(review.enabled_for(state, "ITA"))
        self.assertNotIn(review.OFFER, other)
        self.assertNotIn(review.PLAN, to_native_plan({"AUS": request(own), "ITA": request(other)},
                                                     {"AUS": own, "ITA": other}, step_hours=8))

    def test_validation_rejects_unknown_unoffered_foreign_or_nonfinite_objects(self):
        own, other = frozen(), frozen("ITA", enabled=False)
        condition = {"kind": review.ORGANISATION, "unit_id": 7, "op": "lte", "threshold": 10}
        cases = [(other, condition), (own, None), (own, {**condition, "unit_id": 8}), (own, {**condition, "unit_id": 900}),
                 (own, {**condition, "threshold": float("nan")}), (own, {**condition, "threshold": False}),
                 (own, {"kind": review.CONTROL, "province_id": 900}), (own, {"kind": review.BATTLES, "province_id": 10})]
        for observed, invalid in cases:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                validate_request({**request(observed), review.FIELD: invalid}, observed)
        for kind in (review.BATTLES, review.CONTROL):
            validate_request({**request(own), review.FIELD: {"kind": kind, "province_id": 11}}, own)

    def test_threshold_requires_real_crossing_and_never_bridges_unknown(self):
        condition = {"kind": review.ORGANISATION, "unit_id": 7, "op": "gte", "threshold": 10}
        conditions = {"AUS": {"date_raw": 100, "baseline": 12, "condition": condition}}
        samples = [{"date_raw": date, "values": {"AUS": value}}
                   for date, value in enumerate((12, 9, None, 10, 9, 10), 101)]
        expected = ("not_triggered", "not_triggered", "unavailable", "not_triggered", "not_triggered", "triggered")
        for index, status in enumerate(expected, 1):
            row = review.settled_samples(conditions, samples[:index])["AUS"]
            self.assertEqual(row["status"], status)
            self.assertTrue(row["initially_satisfied"])

    def test_real_sampler_uses_matching_own_save_for_each_settled_hour(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            game, candidate = SaveGame(folder, [10.47682, 9.45231, 3.0]), plan()
            condition = {"kind": review.ORGANISATION, "unit_id": 7, "op": "lte", "threshold": 10}
            candidate.update(step_hours=4, wait_conditions={"AUS": {
                "date_raw": game.date, "condition": condition, "baseline": 13.14119}})
            runner = NativeTurn(game, candidate, folder / "turn", save_dir=folder, poll_interval=0)
            result = runner.run()
            self.assertEqual(result["step_hours"], 2)
            self.assertEqual(result["early_end"]["reason"], review.BOUNDARY)
            self.assertIsNone(result["early_end"]["details"])
            self.assertEqual(review.own_result(result, "AUS")["current"], 9.45231)
            self.assertIsNone(review.own_result(result, "ITA"))
            self.assertEqual([p for op, p, _ in game.calls if op == "native_clock_v1" and p.startswith("step ")],
                             ["step 1", "step 1"])
            self.assertEqual(sum(p.startswith("post_unit ") for _, p, _ in game.calls), 1)
            self.assertFalse(list(folder.glob("iron_review_sample_*.hoi4")))
            self.assertEqual(len(list(folder.glob("*.hoi4"))), 1)
            audit = Audit(folder)
            review.audit_execution(audit, runner.events, candidate, result, "test", check_final_save=True)
            self.assertTrue(all(row["status"] == "passed" for row in audit.checks), audit.checks)

    def test_real_sampler_resumes_without_bridging_pending_hour_or_replaying_orders(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            game, candidate = SaveGame(folder, [11, 9, 8, 7]), plan()
            candidate.update(step_hours=4, wait_conditions={"AUS": {
                "date_raw": game.date, "condition": {"kind": review.ORGANISATION, "unit_id": 7, "op": "lte",
                                                    "threshold": 10}, "baseline": 13.14119}})
            gate = {"pending": True}
            def pending(turn, _controls):
                return {"pending": [{"id": "test"}] if gate["pending"] and turn.date_raw == game.start + 2 else []}
            options = {"save_dir": folder, "poll_interval": 0, "event_provider": pending}
            output = folder / "turn"
            interrupted = NativeTurn(game, candidate, output, **options).run()
            self.assertEqual(interrupted["clock_interruption"]["observed_hour_delta"], 2)
            gate["pending"] = False
            runner = NativeTurn(game, candidate, output, **options)
            resumed = runner.resume_interrupted()
            self.assertIsNone(resumed["early_end"])
            self.assertEqual(resumed["step_hours"], 4)
            self.assertEqual(review.own_result(resumed, "AUS")["status"], "not_triggered")
            self.assertEqual(review.own_result(resumed, "AUS")["missing_samples"], 1)
            self.assertEqual([r["date_raw"] - game.start for r in runner.change_samples], [1, 3, 4])
            self.assertEqual(sum(p.startswith("post_unit ") for _, p, _ in game.calls), 1)

    def test_save_battle_values_omit_foreign_units_detect_roster_change_and_end(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "x.hoi4"
            header = ('HOI4txt\ndate=1939.8.24.17\ncountries={ AUS={ units={ division={ id={ id=7 } }'
                      ' division={ id={ id=8 } } } } ITA={ units={ division={ id={ id=9 } } } } }\n')
            condition = {"kind": review.BATTLES, "province_id": 11}
            conditions = {"AUS": {"date_raw": 100, "condition": condition,
                                  "baseline": [[90, "attacker", [7, 8]]]}}
            path.write_text(header + 'combat={ land_combat={ id={ id=90 } location=11'
                            ' attacker={ unit={ id=7 } unit={ id=9 } } } }', encoding="utf-8")
            changed = review.load_save_samples(path, conditions, "1939.8.24.17")
            self.assertEqual(changed, {"AUS": [[90, "attacker", [7]]]})
            with self.assertRaisesRegex(ValueError, "date"):
                review.load_save_samples(path, conditions, "1939.8.24.16")
            path.write_text(header + 'combat={}', encoding="utf-8")
            ended = review.load_save_samples(path, conditions, "1939.8.24.17")
            self.assertEqual(ended, {"AUS": []})
            for values in (changed, ended):
                self.assertEqual(review.settled_samples(conditions, [{"date_raw": 101, "values": values}])["AUS"]["status"],
                                 "triggered")
            path.write_text(header, encoding="utf-8")
            self.assertEqual(review.load_save_samples(path, conditions, "1939.8.24.17"), {"AUS": None})

    def test_competing_conditions_stop_once_and_results_stay_private(self):
        game, candidate = FakeGame(), plan()
        start = game.date
        conditions = {"AUS": {"date_raw": start, "condition": {"kind": review.CONTROL, "province_id": 11}, "baseline": "ITA"},
                      "GER": {"date_raw": start, "condition": {"kind": review.ORGANISATION, "unit_id": 42,
                                                             "op": "gte", "threshold": 99}, "baseline": 20}}
        candidate.update(step_hours=4, wait_conditions=conditions)
        with TemporaryDirectory() as temp:
            def sample(runner, _controls, _conditions):
                return {"AUS": "AUS", "GER": 21}, {}
            result = NativeTurn(game, candidate, Path(temp) / "turn", change_sampler=sample, poll_interval=0).run()
        self.assertEqual(result["step_hours"], 1)
        outcome = review.own_result(result, "AUS")
        self.assertEqual(outcome["status"], "triggered")
        own = frozen(outcome=outcome)
        brief = information_brief(own, "decision")
        self.assertEqual(brief[review.OUTCOME], outcome)
        self.assertNotIn("threshold", json.dumps(brief[review.OUTCOME]))
        self.assertNotIn(review.OUTCOME, information_brief(own, "diplomacy"))
        self.assertNotIn(review.OUTCOME, information_brief(frozen("ITA", enabled=False), "decision"))
        with self.assertRaisesRegex(ValueError, "another country"):
            frozen("GER", outcome=outcome)

    def test_province_condition_reads_only_its_actual_controller_without_a_sampling_save(self):
        game, candidate = FakeGame(), plan()
        candidate.update(step_hours=4, wait_conditions={"AUS": {
            "date_raw": game.date, "condition": {"kind": review.CONTROL, "province_id": 11}, "baseline": "GER"}})
        with TemporaryDirectory() as temp:
            with patch("native_capture.read_world", return_value={"date_raw": game.date + 1,
                    "source": {"kind": "native_read_only_memory", "pid": game.pid, "creation_time": game.creation_time},
                    "provinces": {"11": {"controller": "AUS"}, "12": {"controller": "FRA"}}}) as read_world:
                result = NativeTurn(game, candidate, Path(temp) / "turn", poll_interval=0).run()
            self.assertEqual(read_world.call_count, 1)
        self.assertEqual(result["step_hours"], 1)
        self.assertEqual(review.own_result(result, "AUS")["current"], "AUS")
        self.assertFalse(any(p.startswith("save " + review.SAVE_PREFIX) for _, p, _ in game.calls))

    def test_actual_history_carries_the_review_to_one_country_only(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "observations").mkdir()
            (folder / "private_decisions").mkdir()
            choices = {}
            for tag in ("AUS", "ITA"):
                observed = frozen(tag, enabled=tag == "AUS")
                choices[tag] = request(observed)
                for key, value in (("observations", observed), ("private_decisions", choices[tag])):
                    (folder / key / (tag + ".json")).write_text(json.dumps(value), encoding="utf-8")
            (folder / "public_diplomacy.json").write_text("[]", encoding="utf-8")
            (folder / "decision_result.json").write_text(json.dumps({"show": {review.FLAG: True}}), encoding="utf-8")
            outcome = {"country": "AUS", "current": 9.5, "status": "triggered", "date_raw": FakeGame().date + 1}
            turn = {"match_id": "match", "turn_id": 1, "requests": choices, "final_save": {"parsed_date": "later"},
                    "actions": [], "native_result": {review.REPORT: {"AUS": outcome}}}
            self.assertEqual(own_history(folder, turn, "AUS")[-1][review.OUTCOME], outcome)
            self.assertNotIn(review.OUTCOME, own_history(folder, turn, "ITA")[-1])

    def test_field_scope_queries_frozen_orders_without_enabling_management_builds(self):
        obs = frozen()
        original = {k: rows for k, rows in obs["action_options"].items() if k in review.MANEUVER_ORDERS}
        show = settings({review.FLAG: True, "native_projection_version": NATIVE_BRIEF_V6,
                         "private_player_reviews": True, "private_review_scope": "maneuver"}, ["AUS", "ITA"])
        obs = review.limit_scope(obs, show)
        self.assertEqual(obs["action_options"], original)
        calls = []
        def answer(config, messages):
            payload = json.loads(messages[1]["content"])
            calls.append(payload)
            self.assertNotIn("proposal_targets", payload["own_observation"])
            if len(calls) == 1:
                return {"queries": [{"collection": "actions", "limit": 3}]}, {"requested_model": CONFIG["model"]}
            return {"identity": payload["own_observation"]["identity"], "actions": [], "reason": "保留原令",
                    "review_after_hours": 4}, {"requested_model": CONFIG["model"]}
        with TemporaryDirectory() as temp, patch("model_trial.complete", side_effect=answer):
            chosen = call_country(Path(temp), CONFIG, obs, "decision", [], tags=["AUS", "ITA"], show_config=show)
        self.assertEqual(chosen["review_after_hours"], 4)
        self.assertIn("own_query_results", calls[1])
        with self.assertRaisesRegex(ValueError, "not active proposals"):
            settings(dict(show, active_player_tools=True), ["AUS", "ITA"])

    def test_private_window_supports_independent_hours_under_the_war_default(self):
        show = settings({review.FLAG: True, "private_player_reviews": True,
                         "native_projection_version": NATIVE_BRIEF_V6,
                         "default_war_review_hours": 12}, ["GER", "ITA"])
        window = {"reason": "war", "policy": {"war_hours": 24}, "step_hours": 24}
        self.assertEqual(review.review_options(show, window), list(range(1, 25)))
        self.assertEqual(review.review_default(show, window), 12)
        self.assertEqual(review.review_default(show, {**window, "step_hours": 3}), 3)
        self.assertEqual(review.review_default(dict(show, private_player_reviews=False), window), 24)
        with self.assertRaisesRegex(ValueError, 'requires player_change_review'):
            settings({"private_player_reviews": True}, ["GER", "ITA"])

    def test_native_window_is_optional_and_preserves_prior_discrete_war_choices(self):
        window = {"reason": "war", "policy": {"war_hours": 72}, "step_hours": 48}
        self.assertEqual(review.review_options({}, window), [])
        self.assertEqual(review.review_options({review.FLAG: True}, window), list(range(1, 49)))
        explicit = {"default_war_review_hours": 24}
        self.assertEqual(review.review_options(explicit, window), [24, 48])
        self.assertEqual(review.review_options({**explicit, review.FLAG: True}, window), [24, 48])


if __name__ == "__main__":
    unittest.main()
