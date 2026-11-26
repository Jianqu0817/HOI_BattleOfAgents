import json
from pathlib import Path
import tempfile
import unittest

import native_occupation_actions as occupation
from management_candidates import capture_management, native_query_collections
from native_rpc import NativeRpcError
from native_turn import NativeTurn
from test_management_execution import ManagementGame
from test_native_proposals import proposal_snapshot
from test_native_turn import plan
from verify_native_campaign import native_post_intent


class OccupationGame(ManagementGame):
    def __init__(self, *, path=None, unknown=False, extended=False):
        super().__init__()
        self.date = 100
        self.saved_path, self.unknown = path, unknown
        self.priority = 1
        self.law = "foreign_civilian_oversight"
        self.extended = extended
        self.state_law = None
        self.templates = {(0, 0): {"id": 705, "type": 52}, (2, 0): None, (2, 8): None}
        self.reads = []
        self.saves = []

    def country_status(self, tag, *, request_id):
        return self.call("native_control_v1", f"status {tag}", request_id=request_id)

    def call(self, op, payload="", *, request_id, allow_pending_replay=True):
        words = payload.split()
        if op == "native_control_v1" and words[0] == "status":
            self.reads.append(words[1])
            base = super().call(op, payload, request_id=request_id)
            return {"state": {**base["state"], "date": "1939-12-18T23:00:00"}}
        if op == "native_control_v1" and words[0] == "save":
            self.calls.append((op, payload, request_id))
            self.saves.append((self.law, self.priority))
            p = self.saved_path / (words[1] + ".hoi4")
            def assignment(k, scope):
                value = self.templates[scope]
                return f'{k}={{type=52 id={value["id"]}}}' if value is not None else ''
            state_law = f'occupation_law_list={{8="{self.state_law}"}}' if self.state_law else ''
            state_template = assignment('8', (2, 8))
            default, country = assignment('division_template_id', (0,0)), assignment('division_template_id', (2,0))
            p.write_text('HOI4txt\ndate="1939.12.18.24"\ncountries={ AUS={occupation_status={ '
                         + f'priority={self.priority} {default} occupation={{FRA={{states={{8}} occupation_law="{self.law}" '
                         + f'{state_law} {country} garrison_template_by_state={{{state_template}}}'
                         + ' } } } } }\n', encoding="utf-8")
            return {"ok": True, "kind": "native_save_ack", "basename": words[1]}
        if op != occupation.OPERATION:
            return super().call(op, payload, request_id=request_id)
        self.calls.append((op, payload, request_id))
        verb = words[0]
        if verb == "status":
            return {"operation": op, "ready": True, "abi_ready": True, "live_validated": True,
                    "normal_command_queue": True, "occupied_country_law": True, "garrison_priority": True,
                    **({"occupied_state_override": True, "garrison_template": True} if self.extended else {})}
        date, actor = map(int,words[1:3])
        assert date == self.date and actor == self.index["AUS"] and self.played == "AUS"
        result = {"date_raw": date, "played_index": actor}
        if verb == "policies":
            return {**result, "kind": "occupation_law_catalog",
                    "policy_keys": ["foreign_civilian_oversight", "local_police_force_garrison"]}
        if verb == "scoped_states":
            assert words[3] == "2"
            return {**result, "kind": "occupation_state_catalog", "occupied_index": 2, "active_states": 1,
                    "states": [{"state_id": 8, "law": self.state_law, "template": self.templates[(2, 8)]}],
                    "current_template": self.templates[(2, 0)]}
        if verb == "own_templates":
            return {**result, "kind": "garrison_template_catalog", "current_template": self.templates[(0, 0)],
                    "template_ids": [528, 705, 860, 899]}
        if verb in ("read_template", "quote_template", "set_template"):
            target, sid = map(int, words[3:5])
            key = target, sid
            result.update(kind="garrison_template", occupied_index=target, state_id=sid,
                          current_template=self.templates[key])
            if verb != "read_template":
                value = int(words[6])
                result["template"] = {"type": 52, "id": value} if value else None
            if verb == "set_template":
                prior = self.templates[key] or {"id":0, "type":0}
                assert list(map(int,words[7:])) == [prior["type"], prior["id"]] and not allow_pending_replay
                self.templates[key] = result["template"]
        elif verb in ("quote_state", "set_state"):
            assert words[3:5] == ["2", "8"]
            result.update(kind="occupied_state_override", occupied_index=2, active_states=1, state_id=8,
                          law=None if words[5] == "-" else words[5], current_explicit_law=self.state_law)
            if verb == "set_state":
                assert words[6:] == [self.state_law or "-", "1"] and not allow_pending_replay
                self.state_law = result["law"]
        elif verb in ("read", "quote", "set"):
            assert int(words[3]) == self.index["FRA"]
            result.update(kind="occupied_country_law", occupied_index=int(words[3]),
                          active_states=1, current_explicit_law=self.law)
            if verb != "read": result["law"] = words[4]
            if verb == "set":
                assert words[5:] == [self.law, "1"] and not allow_pending_replay
                if self.unknown: raise NativeRpcError("unknown post", request_id=request_id, outcome="unknown")
                self.law = words[4]
        else:
            result.update(kind="garrison_priority", current_priority=self.priority)
            if verb != "read_priority": result["priority"] = int(words[3])
            if verb == "set_priority":
                assert int(words[4]) == self.priority and not allow_pending_replay
                self.priority = int(words[3])
        posts = verb in ("set", "set_priority", "set_state", "set_template")
        built = posts or verb in ("quote", "quote_priority", "quote_state", "quote_template")
        return {**result, "constructed_verified": built, "can_execute": built,
                "posted": posts, "queue_accepted": posts}


def capture(game, proposals):
    def call(method,*args):
        return getattr(game, method)(*args, request_id="capture")
    return capture_management(call, "AUS", game.date, proposals, 1, occupied_targets=["FRA"])


LAW = {"type": occupation.LAW, "args": {"target": "FRA", "law": "local_police_force_garrison"}}
PRIORITY = {"type": occupation.PRIORITY, "args": {"priority": 2}}


class FormalOccupationTests(unittest.TestCase):
    def test_active_targets_and_default_off(self):
        game = OccupationGame()
        before = capture(game, [LAW, PRIORITY])
        self.assertEqual([row["type"] for row in before["occupation"]["candidates"]], [occupation.LAW, occupation.PRIORITY])
        self.assertEqual(game.reads, ["AUS", "FRA"])
        self.assertEqual(native_query_collections(before)["native_occupation_targets"][0]["id"], "FRA")
        capture(game, [{"type": occupation.LAW, "args": {"target": "GER", "law": "local_police_force_garrison"}}])
        self.assertNotIn("GER", game.reads)
        def call(method,*args):
            return getattr(game, method)(*args, request_id="capture")
        absent = capture_management(call, "AUS", game.date, [], 1)
        self.assertNotIn("occupation", absent)
        with self.assertRaisesRegex(ValueError, "explicit occupation"):
            capture_management(call, "AUS", game.date, [LAW], 1)
        with self.assertRaises(ValueError):
            occupation.validate_scope({"AUS": ["AUS"]}, ["AUS"])

    def test_real_turn_checks_both_immediate_saves_and_persistence(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            game = OccupationGame(path=path)
            blocks = capture(game, [LAW, PRIORITY])
            candidate = plan()
            candidate.update(enable_management_actions=True, step_hours=1)
            candidate["countries"][0]["actions"] = [
                {"id": row["id"], "kind": row["type"], **row["args"]}
                for row in blocks["occupation"]["candidates"]]
            out = path / "run"
            result = NativeTurn(game, candidate, out, save_dir=path, poll_interval=0).run()
            facts = [json.loads(line) for line in (out / "audience_facts.jsonl").read_text().splitlines()]
            effects = [row for row in facts if row["event"] == "action_effect"]
            self.assertEqual(len(effects), 2)
            self.assertTrue(all(row["effect_verified"] and row["observed"]["saved"]["verified"] for row in effects))
            self.assertTrue(all(row["effect_observed_after_clock"] for row in result["effects"]))
            self.assertEqual(sum(native_post_intent(row) for row in facts if row["event"]=="intent"), 2)

    def test_event_resume_reuses_checked_occupation_effect_save(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            game = OccupationGame(path=path)
            candidate = plan()
            candidate.update(enable_management_actions=True, step_hours=1)
            row, = capture(game, [LAW])["occupation"]["candidates"]
            candidate["countries"][0]["actions"] = [{"id": row["id"], "kind": row["type"], **row["args"]}]
            blocked = True
            def pending(_runner, _controls):
                return {"pending": [{"kind": "event"}] if blocked else []}
            out = path / "run"
            options = dict(save_dir=path, poll_interval=0, event_provider=pending)
            first = NativeTurn(game, candidate, out, **options).run()
            self.assertEqual(first["status"], "interrupted")
            blocked = False
            resumed = NativeTurn(game, candidate, out, **options).resume_interrupted()
            self.assertEqual((resumed["status"], resumed["step_hours"]), ("completed", 1))
            self.assertEqual(sum(p.startswith("set ") for op, p, _ in game.calls if op == occupation.OPERATION), 1)
            self.assertEqual(sum(p.startswith("save iron_occupation_") for _, p, _ in game.calls), 1)

    def test_unknown_outcome_does_not_repeat_or_start_the_clock(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            game = OccupationGame(path=path, unknown=True)
            candidate = plan()
            candidate["enable_management_actions"] = True
            row, = capture(game, [LAW])["occupation"]["candidates"]
            candidate["countries"][0]["actions"] = [{"id": row["id"], "kind": row["type"], **row["args"]}]
            with self.assertRaises(NativeRpcError):
                NativeTurn(game, candidate, path / "run", save_dir=path, poll_interval=0).run()
            self.assertEqual(sum(p.startswith("set ") for op,p,_ in game.calls if op==occupation.OPERATION), 1)
            self.assertFalse(any(p.startswith("step ") for _,p,_ in game.calls))

    def test_guard_mismatched_effect_never_infers_save_on_priority_one(self):
        action = {"actor_index": 11, "expected_date": 100, "priority": 2}
        state = {"actor_index": 11, "date_raw": 100, "paused": True, "garrison_priority": 2,
                 "saved": {"verified": None}}
        self.assertFalse(occupation.effect_with_save(occupation.PRIORITY, action, state))
        self.assertTrue(occupation.native_effect(occupation.PRIORITY, action, state))


    def test_extended_state_and_template_actions_share_the_turn_without_changing_parent_law(self):
        actions = [
            {"type": occupation.STATE_LAW, "args": {"target": "FRA", "state_id": 8, "law": "local_police_force_garrison"}},
            *({"type": occupation.TEMPLATE, "args": {"target": tag, "state_id": sid, "template": {"type": 52, "id": tid}}}
              for tag,sid,tid in [(None,0,899), ("FRA",0,860), ("FRA",8,528)]),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            game = OccupationGame(path=folder, extended=True)
            blocks = capture(game, actions)
            self.assertEqual(len(blocks["occupation"]["candidates"]), 4)
            self.assertEqual(native_query_collections(blocks)["native_occupation_states"][0]["id"], "FRA:8")
            plan_json = plan()
            plan_json.update(enable_management_actions=True, step_hours=1)
            plan_json["countries"][0]["actions"] = [
                {"id": row["id"], "kind": row["type"], **row["args"]}
                for row in blocks["occupation"]["candidates"]]
            run = NativeTurn(game, plan_json, folder / "run", save_dir=folder, poll_interval=0).run()
            self.assertTrue(all(a["effect_observed_after_clock"] for a in run["effects"]))
            self.assertEqual(game.law, "foreign_civilian_oversight")
            self.assertEqual(game.state_law, "local_police_force_garrison")
            self.assertEqual([x["id"] for x in game.templates.values()], [899, 860, 528])

    def test_state_and_template_use_only_offered_identities(self):
        with tempfile.TemporaryDirectory() as tmp:
            game = OccupationGame(path=Path(tmp), extended=True)
            proposals = [
                {"type": occupation.STATE_LAW, "args": {"target": "FRA", "state_id": 86, "law": "local_police_force_garrison"}},
                {"type": occupation.TEMPLATE, "args": {"target": "FRA", "state_id": 8, "template": {"type": 52, "id": 459}}},
            ]
            result = capture(game, proposals)["occupation"]
            self.assertFalse(result["candidates"])
            self.assertEqual(len(result["rejected_proposals"]), 2)
            self.assertFalse(any(p.startswith(("quote_state ", "quote_template ")) for _,p,_ in game.calls))
