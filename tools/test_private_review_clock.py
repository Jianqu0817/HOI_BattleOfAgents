"""Exercise the private scheduler with the actual native executor and recorded model path."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from m0_probe import write_json
from model_trial import NATIVE_BRIEF_V6, call_country
from native_observation import to_native_plan
from native_turn import NativeTurn
import player_change_review as change
import private_review_clock as clock
from showrunner import settings
from test_native_observation import MAP, STATE, observe, request, snapshot
from test_native_turn import FakeGame
from test_showrunner import CONFIG


TAGS = ("GER", "ITA")
WATCH = {"kind": change.ORGANISATION, "unit_id": 7, "op": "lte", "threshold": 10}


class MovingGame(FakeGame):
    def __init__(self):
        super().__init__()
        self.played = "GER"
        self.ai = {tag: False for tag in TAGS}
        self.index = {tag: i for i, tag in enumerate(TAGS)}
        self.start = self.date

    def call(self, op, payload="", *, request_id):
        if op == "native_clock_v1" and payload.startswith("step "):
            self.calls.append((op, payload, request_id))
            self.date += int(payload.split()[1])
            return {"ok": True, "queue_accepted": True}
        return super().call(op, payload, request_id=request_id)


def observation(tag, date, remaining):
    raw = snapshot(tag, date=date)
    raw["military"] = {"country": tag, "date_raw": date, "date": raw["date"], "availability": "available",
                       "divisions": [{"id": 7, "location": 10, "organisation": 18}],
                       "combat_observation_available": True, "active_battles": []}
    world = {**STATE, "date_raw": date, "provinces": {"10": {"controller": tag}, "11": {"controller": tag}}}
    return observe(tag, raw, state=world, map_context=MAP, review_options=list(range(1, remaining + 1)),
                   review_default=remaining, player_change_review=True)


class PrivateReviewClockTests(unittest.TestCase):
    def run_case(self, folder, *, deadline=12, public_at=None, fail_after_opening=False, italy_edge=None,
                 ger_deadline=8, ger_edge=4):
        game = MovingGame()
        start = game.date
        obs = {tag: observation(tag, start, 16) for tag in TAGS}
        move = obs["ITA"]["action_options"]["division.move"][0]
        self.assertEqual(move["args"]["target"], 11)
        orders = {"GER": {**request(obs["GER"]), "review_after_hours": ger_deadline, change.FIELD: WATCH},
                  "ITA": {**request(obs["ITA"]), "actions": [move], "review_after_hours": deadline}}
        if italy_edge:
            orders["ITA"][change.FIELD] = WATCH
        base = to_native_plan(orders, obs, step_hours=16, label="show turn 1")
        executed, seen = [], []
        gate = {"fail": fail_after_opening}
        show = settings({"native_projection_version": NATIVE_BRIEF_V6, change.FLAG: True, clock.FLAG: True,
                         "private_review_scope": "maneuver"}, list(TAGS))
        def execute(path, plan, samples):
            if (path / "result.json").exists():
                self.assertEqual(clock.read(path / "plan.json"), plan)
                return clock.read(path / "result.json")
            executed.append(plan)
            def sample(turn, _control, conditions):
                return {tag: 8 if turn.date_raw - start >= (ger_edge if tag == "GER" else italy_edge) else 18
                        for tag in conditions}, {}
            def boundary(turn, _control):
                return {"critical": public_at == turn.date_raw - start}
            return NativeTurn(game, plan, path, poll_interval=0, change_sampler=sample, boundary_observer=boundary,
                              prior_change_samples=samples, event_provider=lambda *_: {"pending": []}).run()
        def decide(path, now, end, due, dossier, _last):
            if gate["fail"]:
                gate["fail"] = False
                raise RuntimeError("opening receipt already committed")
            out, frozen = {}, {}
            for tag in due:
                frozen[tag] = change.limit_scope(observation(tag, now, end - now), show)
                def model(_config, messages):
                    payload = json.loads(messages[1]["content"])
                    self.assertEqual(payload["own_private_review"]["country"], tag)
                    self.assertNotIn("table_host_messages", payload)
                    self.assertNotIn("外交结束", payload["task"])
                    return {"identity": payload["own_observation"]["identity"], "actions": [],
                            "reason": "保持原令", "review_after_hours": end - now}, {"requested_model": CONFIG["model"]}
                with patch("model_trial.complete", side_effect=model) as complete:
                    out[tag] = call_country(path, CONFIG, frozen[tag], "decision", [], tags=list(TAGS),
                                           show_config={**show, "step_hours": end - now,
                                                        "own_private_review": {"country": tag, **due[tag]}})
                if complete.called:
                    seen.append((now - start, tag, due[tag]["reasons"], dossier[tag][-1]))
                    self.assertEqual(game.path, [11])  # Italy's original native order is still in progress.
            return out, frozen
        args = (folder / "exec", folder / "trial", orders, obs, base, 16)
        if fail_after_opening:
            with self.assertRaisesRegex(RuntimeError, "already committed"):
                clock.run_review_loop(*args, execute=execute, decide=decide)
            self.assertEqual(game.date - start, ger_edge)
        result = clock.run_review_loop(*args, execute=execute, decide=decide)
        count = len(game.calls)
        self.assertEqual(clock.run_review_loop(*args, execute=execute, decide=decide), result)
        self.assertEqual(len(game.calls), count)
        self.assertEqual([p for _, p, _ in game.calls if p.startswith("post_unit ")],
                         ["post_unit ITA 7 10 11"])
        return result, seen, executed

    def test_germany_at_four_italy_at_twelve_no_replay_and_same_main_turn(self):
        for ger_deadline, ger_edge in ((8, 4), (4, 2)):
            with self.subTest(ger_deadline=ger_deadline, ger_edge=ger_edge), TemporaryDirectory() as tmp:
                result, seen, plans = self.run_case(Path(tmp), fail_after_opening=True,
                                                     ger_deadline=ger_deadline, ger_edge=ger_edge)
                self.assertEqual([(hour, tag, why) for hour, tag, why, _ in seen],
                                 [(ger_edge, "GER", ["condition"]), (12, "ITA", ["deadline"])])
                self.assertEqual(result["step_hours"], 16)
                self.assertIsNone(result["early_end"])
                self.assertEqual(seen[-1][-1]["actions"][0]["effect_status"], "ordered")
                first, after_germany, _ = [item[clock.PLAN] for item in plans]
                self.assertEqual(first["players"]["ITA"], after_germany["players"]["ITA"])
                self.assertEqual(after_germany["players"]["GER"]["deadline_raw"], first["end_raw"])
                self.assertEqual(clock.read(Path(tmp) / "exec/private_review_timeline.json")[0]["players_called"], list(TAGS))

    def test_italian_watch_survives_german_review_and_crosses_adjacent_sample(self):
        with TemporaryDirectory() as tmp:
            _, seen, plans = self.run_case(Path(tmp), italy_edge=5)
            self.assertEqual([(hour, tag, why) for hour, tag, why, _ in seen],
                             [(4, "GER", ["condition"]), (5, "ITA", ["condition"])])
            self.assertEqual(plans[0][clock.PLAN]["players"]["ITA"], plans[1][clock.PLAN]["players"]["ITA"])

    def test_private_orders_reach_only_owners_next_turn_without_replacing_original_seal(self):
        from model_trial import own_history
        from native_information import information_brief
        from native_observation import _digest
        now = MovingGame().date
        obs = {tag: observation(tag, now, 16) for tag in TAGS}
        chosen = {tag: request(obs[tag]) for tag in TAGS}
        later = observation("GER", now + 4, 12)
        action = later["action_options"]["division.move"][0]
        moved = {**request(later), "actions": [action], "reason": "PRIVATE_ORDER_CANARY"}
        dispatch = {"country": "GER", "action": action, "status": "applied", "effect_status": "ordered",
                    "verification": {"observations": {"province": 10, "path": [11]}}}
        turn = {"match_id": obs["GER"]["match_id"], "turn_id": 1, "requests": chosen, "actions": [],
                "final_save": {"parsed_date": "later"}, "native_result": {"private_review_batches": {"GER": [
                    {"start_raw": now + 4, "reason": moved["reason"], "decision": moved, "actions": [dispatch]},
                    {"start_raw": now + 9, "reason": "保持", "decision": request(later), "actions": []}]}}}
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for tag in TAGS:
                write_json(root / "observations" / (tag + ".json"), obs[tag])
                write_json(root / "private_decisions" / (tag + ".json"), chosen[tag])
            write_json(root / "public_diplomacy.json", [])
            write_json(root / "decision_result.json", {"show": {"maneuver_review": True}})
            for tag in TAGS:
                nxt = observation(tag, now + 16, 16)
                history = own_history(root, turn, tag)
                nxt["recent_history"] = history
                nxt["observation_id"] = _digest({k: v for k, v in nxt.items() if k != "observation_id"})
                brief = information_brief(nxt, "decision", maneuver_review=True)
                self.assertEqual(history[-1]["private_decision"], chosen[tag])
                self.assertEqual("PRIVATE_ORDER_CANARY" in json.dumps(brief), tag == "GER")
                if tag == "GER":
                    self.assertEqual(brief["maneuver_review"]["last_maneuver"]["orders"][0]["target"], 11)
                self.assertNotIn("PRIVATE_ORDER_CANARY", json.dumps(information_brief(nxt, "diplomacy", maneuver_review=True)))

    def test_campaign_private_prompt_uses_normal_show_defaults_and_actual_owner_only(self):
        from native_campaign import private_turn_decisions
        now = MovingGame().date
        owners = {tag: observation(tag, now - 4, 16) for tag in TAGS}
        show = {"native_projection_version": NATIVE_BRIEF_V6, change.FLAG: True, clock.FLAG: True,
                "private_review_scope": "maneuver", "default_war_review_hours": 12, "table_host": True}
        capture = {"manifest": {"date_raw": now}, "state": {**STATE, "date_raw": now},
                   "snapshots": {tag: snapshot(tag, date=now) for tag in TAGS}}
        orders = {"GER": [{"start_raw": now - 4, "reason": "德军原意图", "actions": []}],
                  "ITA": [{"start_raw": now - 4, "reason": "ITALIAN_ONLY", "actions": []}]}
        due = {"GER": {"deadline_raw": now, "reasons": ["deadline"], "condition_outcome": None}}
        context = {"country": "GER", "date_raw": now}
        def answer(_config, messages):
            body = json.loads(messages[1]["content"])
            self.assertEqual({key: body["own_private_review"][key] for key in context}, context)
            self.assertNotIn("ITALIAN_ONLY", json.dumps(body))
            self.assertNotIn("table_host_messages", body)
            self.assertIn("game_guide", body)
            self.assertIn("省略按16小时", body["task"])
            return ({"identity": body["own_observation"]["identity"], "actions": [], "reason": "维持"},
                    {"requested_model": CONFIG["model"]})
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_json(root / "public_diplomacy.json", [])
            with patch("native_campaign.capture_after_event", return_value=capture), patch(
                    "model_trial.complete", side_effect=answer) as model:
                requests, frozen = private_turn_decisions(
                    None, {"model": CONFIG}, list(TAGS), root, show, owners, {}, "match", 1, MAP, False,
                    {"reason": "critical_event", "step_hours": 20}, root / "private",
                    now, now + 16, due, orders, {"save": {"file_verified": True, "path": "native_save.hoi4"}})
            self.assertEqual(set(requests), {"GER"})
            self.assertEqual(frozen["GER"]["review_default_hours"], 16)
            model.assert_called_once()
            self.assertFalse((root / "private/requests/ITA.json").exists())

    def test_combines_due_owners_without_public_call_and_public_overrides_equal_deadline(self):
        with TemporaryDirectory() as tmp:
            result, seen, plans = self.run_case(Path(tmp) / "simultaneous", deadline=4)
            self.assertEqual([(hour, tag, why) for hour, tag, why, _ in seen],
                             [(4, "GER", ["condition"]), (4, "ITA", ["deadline"])])
            self.assertEqual(len(plans), 2)
            self.assertEqual(result["step_hours"], 16)
            result, seen, plans = self.run_case(Path(tmp) / "public", deadline=4, public_at=4)
            self.assertEqual(seen, [])
            self.assertEqual(len(plans), 1)
            self.assertEqual(result["step_hours"], 4)
            self.assertEqual(result["early_end"]["reason"], "public_state_changed")
            self.assertEqual(result["early_end"]["remaining_budget_hours"], 12)


if __name__ == "__main__":
    unittest.main()
