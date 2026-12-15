"""Opt-in v6 proposal loop: player targets, native build receipt, revised seal."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from model_trial import NATIVE_BRIEF_V6, call_country
from native_campaign import run_campaign
from native_game import MANAGEMENT_MODULES, NativeGame
from native_observation import IDENTITY, _digest, merge_proposal_candidates, validate_request
from native_proposals import build_player_proposals, rebuild_proposed_observation
from native_rpc import NativeRpcError
from showrunner import settings
from test_native_observation import MAP, STATE, observe, snapshot
from test_showrunner import CONFIG
from campaign import model_usage


def management_block(tag="AUS", date=100, *, native_construction=False):
    states = {
        "research_focus": {"country": tag, "date_raw": date, "paused": True,
                           "slots": [{"slot_id": 2, "technology": "-"}], "current_focus": "-"},
        "production": {"country": tag, "date_raw": date, "paused": True,
                       "lines": [{"handle": "0x100000038", "priority": 0, "requested_factories": 3},
                                 {"handle": "0x200000039", "priority": 1, "requested_factories": 4}]},
        "politics": {"country": tag, "date_raw": date, "paused": True, "political_power_raw": 30000000,
                     "laws": [{"id": "old_law", "slot": "economy", "owned": True},
                              {"id": "new_law", "slot": "economy", "owned": False}]}}
    result = {}
    if native_construction:
        states["construction"] = {"country": tag, "date_raw": date, "paused": True,
            "lines": [{"handle": "0x300000010", "id": 16, "type": 1, "kind": "building_construction",
                       "priority": 1, "amount_raw": 3},
                      {"handle": "0x300000011", "id": 17, "type": 1, "kind": "building_construction",
                       "priority": 2, "amount_raw": 4}]}
    for module, state in states.items():
        capability = {"operation": MANAGEMENT_MODULES[module], "ready": True, "abi_ready": True,
                      "live_validated": True, "normal_command_queue": True,
                      "research_select": True, "focus_select": True,
                      "factories_delta": True, "queue_priority": True, "law_replace": True}
        if module == "construction": capability.update(construction_priority=True, construction_remove=True)
        result[module] = {"capabilities": capability, "state": state, "candidates": [],
                          "coverage": {"mode": "explicit_proposal_subset", "exhaustive": False,
                                       "proposed": 0, "build_attempted": 0, "accepted": 0}}
    return result


def proposal_snapshot(tag="AUS", date=100, *, native_construction=False):
    raw = snapshot(tag)
    raw["control"]["state"].update(country=tag, played_index=11)
    raw["native_order_capabilities"] = {"operation": "native_army_v1", "ready": True,
                                       "division_stop": True, "division_replace": True,
                                       "division_transport": True}
    raw["air"]["units"][0]["capability_mask"] = 35088
    raw["navy"]["units"].append({"id": 6, "current": 0, "fleet_id": 6, "regions": [9]})
    raw["management_native"] = management_block(tag, date, native_construction=native_construction)
    return raw


def proposal_observation(tag="AUS", *, native_construction=False):
    raw = proposal_snapshot(tag, native_construction=native_construction)
    own = observe(tag, snapshots=raw, state=STATE, map_context=MAP, enable_management_actions=True)
    own["army"]["native_order_capabilities"] = copy.deepcopy(raw["native_order_capabilities"])
    own["management_native"] = copy.deepcopy(raw["management_native"])
    own["management_order_constraints"] = [{"before": "politics.law", "after": "focus.select"}]
    if native_construction:
        own["management_order_constraints"].append({"before": "construction.priority", "after": "construction.remove",
                                                      "reason": "Removing a queue line renumbers later priorities."})
    own["management_candidate_coverage"] = {key: copy.deepcopy(value["coverage"])
                                             for key, value in own["management_native"].items()}
    own["state_fingerprint"] = _digest({key: own[key] for key in ("date_raw", "divisions", "naval_air", "action_options")})
    own["observation_id"] = _digest({key: value for key, value in own.items() if key != "observation_id"})
    return own, raw


def army_build_receipt(kind, unit_id, source, path, date):
    return {"ok": True, "kind": "native_army_" + kind, "constructed_verified": True,
            "posted": False, "queue_accepted": False, "effect_verified": False,
            "date_raw": date, "before": [{"handle": hex((unit_id << 32) | 51),
                                          "province": source, "path": list(path)}]}


class ProposalGame:
    def __init__(self, journal, *, reject=None, unknown=None):
        self.journal = Path(journal)
        self.current = "AUS"
        self.tags = {"AUS": 11, "ITA": 12}
        self.calls = []
        self.posts = []
        self.reject = reject
        self.unknown = unknown

    def country_status(self, tag, *, request_id):
        return {"state": {"country": tag, "country_index": self.tags[tag],
                           "played_index": self.tags[self.current], "date_raw": 100, "paused": True}}

    def control(self, expected, target, *, request_id):
        if expected != self.current:
            raise RuntimeError("wrong current country")
        self.current = target
        return {"country": target}

    def call(self, operation, payload="", *, request_id):
        self.calls.append((operation, payload, request_id))
        if payload.startswith("law_quote"):
            return {"can_execute": True, "cost_raw": 15000000}
        if request_id == self.unknown:
            raise NativeRpcError("receipt timeout", request_id=request_id, outcome="unknown")
        if request_id == self.reject:
            return {"constructed_verified": False, "can_execute": False, "posted": False,
                    "reason": "target rejected"}
        if "build" in payload.split()[0]:
            return {"constructed_verified": True, "can_execute": True, "posted": False,
                    "effect_verified": False}
        if "post" in payload.split()[0]:
            self.posts.append((operation, payload))
            raise AssertionError("proposal code must never post")
        raise AssertionError("unexpected proposal RPC: " + payload)

    def move(self, tag, unit_id, source, target, *, request_id, construct_only=False):
        self.calls.append(("native_move", f"build_unit {tag} {unit_id} {source} {target}", request_id))
        self.posts.append(("native_move", "not-a-post")) if not construct_only else None
        return {"ok": True, "kind": "native_move", "constructed_verified": True, "posted": False,
                "queue_accepted": False, "division": "0x123", "queue": "0x456", "target": target,
                "before": {"handle": hex((unit_id << 32) | 51), "province": source, "path": []}}

    def army_replace(self, tag, unit_id, source, path, target, date, *, request_id, construct_only=False):
        self.calls.append(("native_army_v1", f"build_replace {date} {tag} {unit_id} {source} {path} {target}", request_id))
        if not construct_only: self.posts.append(("native_army_v1", "post_replace"))
        return army_build_receipt('replace', unit_id, source, path, date)

    def army_transport(self, tag, unit_id, source, target, date, *, request_id, construct_only=False):
        self.calls.append(("native_army_v1", f"build_transport {date} {tag} {unit_id} {source} - {target}", request_id))
        if not construct_only: self.posts.append(("native_army_v1", "post_transport"))
        return army_build_receipt('transport', unit_id, source, [], date)

    def army_stop(self, tag, units, date, *, request_id, construct_only=False):
        self.calls.append(("native_army_v1", f"build_stop {date} {tag} {units}", request_id))
        if not construct_only: self.posts.append(("native_army_v1", "post_stop"))
        unit = units[0]
        return army_build_receipt('stop', unit['unit_id'], unit['source'], unit['expected_path'], date)

    def air_mission(self, tag, wing, mask, bit, enabled, *, request_id, construct_only=False):
        self.calls.append(("native_air_navy_v2", f"air_build {tag} {wing} {mask} {bit} {enabled}", request_id))
        if not construct_only: self.posts.append(("native_air_navy_v2", "air_post"))
        return {"constructed_verified": True, "can_execute": True, "posted": False}

    def air_region(self, tag, wing, expected, target, *, request_id, construct_only=False):
        self.calls.append(("native_air_navy_v2", f"air_region_build {tag} {wing} {expected} {target}", request_id))
        if not construct_only: self.posts.append(("native_air_navy_v2", "air_region_post"))
        return {"constructed_verified": True, "can_execute": True, "posted": False}

    def navy_mission(self, tag, task_force, expected, target, *, request_id, construct_only=False):
        self.calls.append(("native_air_navy_v2", f"navy_build {tag} {task_force} {expected} {target}", request_id))
        if not construct_only: self.posts.append(("native_air_navy_v2", "navy_post"))
        return {"constructed_verified": True, "can_execute": True, "posted": False}

    def navy_regions(self, tag, task_force, expected, target, *, request_id, construct_only=False):
        self.calls.append(("native_air_navy_v2", f"navy_regions_build {tag} {task_force} {expected} {target}", request_id))
        if not construct_only: self.posts.append(("native_air_navy_v2", "navy_regions_post"))
        return {"constructed_verified": True, "can_execute": True, "posted": False}


class CampaignProposalGame(ProposalGame):
    def __init__(self, journal):
        super().__init__(journal)
        self.creation_time = 7
        self.control_calls = []

    def country_status(self, tag, *, request_id):
        return {"state": {"country": tag, "country_index": self.tags[tag],
                           "played_index": self.tags[self.current], "date_raw": 100, "paused": True}}

    def control(self, expected, target, *, request_id):
        super().control(expected, target, request_id=request_id)
        self.control_calls.append((expected, target, request_id))
        return {"country": target}


class FakeCampaignTurn:
    def __init__(self, game, plan, output, **kwargs):
        self.game, self.plan, self.output = game, plan, Path(output)

    def run(self):
        self.output.mkdir(parents=True, exist_ok=True)
        rows = []
        for country in self.plan["countries"]:
            for action in country["actions"]:
                args = action
                state = {"unit_id": args.get("unit_id"), "province": args.get("source"),
                         "path": [args["target"]], "available": True}
                rows.append({"event": "action_effect", "country": country["tag"],
                             "action": {"id": args["id"]}, "effect_verified": True,
                             "observed": state, "utc": "synthetic"})
        (self.output / "audience_facts.jsonl").write_text(
            "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        result = {"status": "completed", "step_hours": self.plan["step_hours"], "date_raw": 101,
                  "save": {"basename": self.plan["save_basename"], "path": None,
                           "sha256": None, "file_verified": False}}
        (self.output / "result.json").write_text(json.dumps(result), encoding="utf-8")
        return result


class NativeProposalTests(unittest.TestCase):
    def test_real_can_execute_refusal_keeps_other_candidates_and_reconciles_without_resend(self):
        own, raw = proposal_observation()
        targets = [{'type': 'focus.select', 'args': {'focus': 'not_available'}},
                   {'type': 'research.select', 'args': {'slot_id': 2, 'technology': 'tools'}}]

        class RefusalGame(ProposalGame):
            pid = 41
            creation_time = 7

            def call(self, operation, payload='', *, request_id):
                if not payload.startswith('build_focus '):
                    return super().call(operation, payload, request_id=request_id)
                self.calls.append((operation, payload, request_id))
                receipt = {'id': request_id, 'ok': True, 'kind': 'registered_operation',
                           'thread_id': 9, 'main_thread_id': 9,
                           'result': {'ok': False, 'posted': False, 'error': 'engine CanExecute rejected target'}}
                self.journal.mkdir(parents=True, exist_ok=True)
                (self.journal/(request_id+'.json')).write_text(json.dumps({
                    'intent': {'pid': self.pid, 'creation_time': self.creation_time,
                               'operation': operation, 'payload': payload, 'request_id': request_id},
                    'receipt': receipt}), encoding='utf-8')
                return NativeGame._result(receipt)

        for mode in ('new', 'legacy_direct', 'legacy_campaign'):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as folder:
                game = RefusalGame(Path(folder)/'journal')
                args = (game, Path(folder)/'trial', 'AUS', targets, own)
                kwargs = {'request_prefix': 'prop.t001.AUS',
                          'audit_context': {'base_observation': own, 'native_snapshot': raw}}
                if mode != 'new':
                    with patch('native_proposals._confirmed_build_rejection', return_value=None):
                        with self.assertRaises(RuntimeError):
                            build_player_proposals(*args, **kwargs)
                if mode == 'legacy_campaign':
                    from native_campaign import campaign_proposal_handler
                    capture = {'manifest': {'restored_country': 'AUS'}, 'snapshots': {'AUS': raw}}
                    handler = campaign_proposal_handler(game, capture, Path(folder)/'trial', 1, ['AUS', 'ITA'])
                    result = handler(Path(folder)/'trial', 'AUS', targets, own)['results']
                else:
                    result = build_player_proposals(*args, **kwargs)
                self.assertEqual([row['status'] for row in result['results']], ['rejected', 'built'])
                self.assertEqual(result['results'][0]['reason'], 'engine CanExecute rejected target')
                self.assertEqual([row['type'] for row in result['accepted_candidates']], ['research.select'])
                self.assertEqual(sum(payload.startswith('build_focus ') for _, payload, _ in game.calls), 1)
                self.assertEqual(game.posts, [])

    def test_only_bound_explicit_nonposted_can_execute_receipt_is_recoverable(self):
        from native_proposals import _confirmed_build_rejection
        row = {'id': 'test.build', 'ok': True, 'kind': 'registered_operation',
               'thread_id': 9, 'main_thread_id': 9,
               'result': {'ok': False, 'posted': False, 'error': 'engine CanExecute rejected target'}}
        self.assertEqual(_confirmed_build_rejection(json.dumps(row), 'test.build'), row['result'])
        for field, value in [('id', 'other'), ('ok', False), ('main_thread_id', 10)]:
            changed = copy.deepcopy(row); changed[field] = value
            self.assertIsNone(_confirmed_build_rejection(json.dumps(changed), 'test.build'))
        for field, value in [('posted', True), ('error', 'result unknown'), ('ok', True)]:
            changed = copy.deepcopy(row); changed['result'][field] = value
            self.assertIsNone(_confirmed_build_rejection(json.dumps(changed), 'test.build'))

    def test_targets_get_native_guards_build_receipts_and_a_reconstructable_revision(self):
        own, raw = proposal_observation()
        targets = [
            {"type": "research.select", "args": {"slot_id": 2, "technology": "construction2"}},
            {"type": "focus.select", "args": {"focus": "AUS_focus"}},
            {"type": "production.factories", "args": {"line_handle": "0x100000038", "delta": -1}},
            {"type": "production.priority", "args": {"line_handle": "0x200000039", "priority": 0}},
            {"type": "politics.law", "args": {"idea": "new_law"}},
            {"type": "division.move", "args": {"unit_id": 7, "target": 11}},
        ]
        with tempfile.TemporaryDirectory() as folder:
            game = ProposalGame(Path(folder) / "journal")
            proposal_dir = Path(folder) / "trial"
            record = build_player_proposals(game, proposal_dir, "AUS", targets, own,
                request_prefix="prop.t001.AUS",
                audit_context={"base_observation": own, "native_snapshot": raw})
            proposed = merge_proposal_candidates(own, record)
            record["proposed_identity"] = {key: proposed[key] for key in IDENTITY}
            record["proposed_observation_id"] = proposed["observation_id"]
            record["proposed_observation"] = proposed
            record["revision"] = {"base_observation_id": own["observation_id"],
                                  "proposed_observation_id": proposed["observation_id"],
                                  "added_candidate_ids": proposed["proposal_revision"]["added_candidate_ids"]}
            self.assertEqual(rebuild_proposed_observation(record), proposed)
            by_type = {row["type"]: row for row in record["accepted_candidates"]}
            self.assertEqual(by_type["research.select"]["args"]["expected_technology"], "-")
            self.assertEqual(by_type["focus.select"]["args"]["expected_focus"], "-")
            self.assertEqual(by_type["production.factories"]["args"]["expected_requested"], 3)
            self.assertEqual(by_type["production.priority"]["args"]["expected_priority"], 1)
            law = by_type["politics.law"]["args"]
            self.assertEqual((law["expected_idea"], law["expected_pp_raw"], law["expected_cost_raw"]),
                             ("old_law", 30000000, 15000000))
            movement = by_type["division.replace"]["args"]
            self.assertEqual(movement, {"unit_id": 7, "source": 10, "target": 11,
                                        "expected_path": [], "expected_date": 100})
            self.assertEqual(proposed["action_options"]["division.move"], own["action_options"]["division.move"])
            self.assertEqual(len(proposed["action_options"]["division.replace"]), 1)
            self.assertEqual(len(record["build_receipts"]), 6)
            self.assertTrue(all(row["receipt"].get("posted") is False for row in record["build_receipts"]))
            self.assertEqual(game.posts, [])
            exact = by_type["politics.law"]
            sealed = {**{key: proposed[key] for key in IDENTITY}, "actions": [exact], "reason": "按原生报价切换法案"}
            self.assertEqual(validate_request(sealed, proposed), [exact])
            with self.assertRaisesRegex(ValueError, "observation_id"):
                validate_request({**sealed, "observation_id": own["observation_id"]}, proposed)

    def test_bad_targets_are_saved_as_rejections_and_native_refusals_are_not_candidates(self):
        own, raw = proposal_observation()
        targets = [
            {"type": "focus.select", "args": {"focus": "AUS_focus", "expected_focus": "forged"}},
            {"type": "research.select", "args": {"slot_id": 2, "technology": "bad_target"}},
        ]
        with tempfile.TemporaryDirectory() as folder:
            game = ProposalGame(Path(folder) / "journal", reject="prop.t001.AUS.p02.build")
            record = build_player_proposals(game, Path(folder) / "trial", "AUS", targets, own,
                request_prefix="prop.t001.AUS", audit_context={"base_observation": own, "native_snapshot": raw})
            self.assertEqual(record["status"], "rejected")
            self.assertEqual(record["results"][0]["status"], "rejected")
            self.assertIn("wrong proposal target fields", record["results"][0]["reason"])
            self.assertEqual(record["results"][1]["status"], "rejected")
            self.assertEqual(record["results"][1]["build_receipt"]["posted"], False)
            self.assertEqual(record["accepted_candidates"], [])
            self.assertEqual(game.posts, [])

    def test_opt_in_construction_targets_bind_current_line_state_and_enforce_order(self):
        own, raw = proposal_observation(native_construction=True)
        targets = [
            {"type": "construction.priority", "args": {"line_handle": "0x300000010", "priority": 0}},
            {"type": "construction.remove", "args": {"line_handle": "0x300000011", "amount": 2}},
        ]
        with tempfile.TemporaryDirectory() as folder:
            game = ProposalGame(Path(folder) / "journal")
            record = build_player_proposals(game, Path(folder) / "trial", "AUS", targets, own,
                request_prefix="prop.t001.AUS",
                audit_context={"base_observation": own, "native_snapshot": raw})
            self.assertEqual([row["status"] for row in record["results"]], ["built", "built"])
            candidates = record["accepted_candidates"]
            self.assertEqual(candidates[0]["args"], {"line_handle": "0x300000010", "expected_priority": 1,
                                                       "priority": 0, "expected_date": 100})
            self.assertEqual(candidates[1]["args"], {"line_handle": "0x300000011", "expected_amount": 4,
                                                       "amount": 2, "expected_date": 100})
            proposed = merge_proposal_candidates(own, record)
            record["proposed_identity"] = {key: proposed[key] for key in IDENTITY}
            record["proposed_observation_id"] = proposed["observation_id"]
            record["proposed_observation"] = proposed
            record["revision"] = {"base_observation_id": own["observation_id"],
                                  "proposed_observation_id": proposed["observation_id"],
                                  "added_candidate_ids": proposed["proposal_revision"]["added_candidate_ids"]}
            self.assertEqual(rebuild_proposed_observation(record), proposed)
            self.assertIn({"before": "construction.priority", "after": "construction.remove",
                           "reason": "Removing a queue line renumbers later priorities."},
                          proposed["management_order_constraints"])
            actions = candidates
            sealed = {**{key: proposed[key] for key in IDENTITY}, "actions": actions,
                      "reason": "先稳定队列次序，再清理另一队列项目"}
            self.assertEqual(validate_request(sealed, proposed), actions)
            reversed_request = {**sealed, "actions": list(reversed(actions))}
            with self.assertRaisesRegex(ValueError, "construction.priority must precede"):
                validate_request(reversed_request, proposed)
            # The default capture still omits construction; v6 does not opt it in.
            legacy, _ = proposal_observation()
            self.assertNotIn("construction", legacy["management_native"])
            self.assertEqual(len(legacy["management_order_constraints"]), 1)

    def test_unknown_build_is_persisted_and_never_resent(self):
        own, raw = proposal_observation()
        targets = [{"type": "research.select", "args": {"slot_id": 2, "technology": "construction2"}}]
        with tempfile.TemporaryDirectory() as folder:
            game = ProposalGame(Path(folder) / "journal", unknown="prop.t001.AUS.p01.build")
            proposal_dir = Path(folder) / "trial"
            with self.assertRaises(NativeRpcError):
                build_player_proposals(game, proposal_dir, "AUS", targets, own, request_prefix="prop.t001.AUS",
                    audit_context={"base_observation": own, "native_snapshot": raw})
            self.assertEqual(json.loads((proposal_dir / "native_proposals/AUS.json").read_text("utf-8"))["status"], "transport_error")
            build_calls = len(game.calls)
            with self.assertRaisesRegex(RuntimeError, "receipt timeout"):
                build_player_proposals(game, proposal_dir, "AUS", targets, own, request_prefix="prop.t001.AUS",
                    audit_context={"base_observation": own, "native_snapshot": raw})
            self.assertEqual(len(game.calls), build_calls)

    def test_air_navy_targets_use_native_ids_unknown_range_and_parent_fleet_conflicts(self):
        own, raw = proposal_observation()
        map_context = copy.deepcopy(MAP)
        map_context["map"]["regions"] = {"21": {"provinces": [10]}, "42": {"provinces": [11]}, "43": {"provinces": [12]}}
        own["naval_air"]["force_context"] = {"country": "AUS", "date": own["date"],
            "air_wings": [{"id": 3, "capability_mask": 35088}],
            "task_forces": [{"id": 5, "fleet": {"id": 6}}, {"id": 6, "fleet": {"id": 6}}]}
        own["observation_id"] = _digest({key: value for key, value in own.items() if key != "observation_id"})
        targets = [
            {"type": "air.mission", "args": {"wing_id": 3, "mission_bit": 32768, "enabled": True}},
            {"type": "air.region", "args": {"wing_id": 3, "target_region": 42}},
            {"type": "navy.mission", "args": {"task_force_id": 5, "mission_type": 9}},
            {"type": "navy.regions", "args": {"task_force_id": 5, "target_regions": [42]}},
            {"type": "navy.regions", "args": {"task_force_id": 6, "target_regions": [43]}},
        ]
        with tempfile.TemporaryDirectory() as folder:
            game = ProposalGame(Path(folder) / "journal")
            record = build_player_proposals(game, Path(folder) / "trial", "AUS", targets, own,
                request_prefix="prop.t001.AUS",
                audit_context={"base_observation": own, "native_snapshot": raw, "map_context": map_context})
            self.assertEqual([row["status"] for row in record["results"]], ["built", "built", "built", "built", "rejected"])
            self.assertEqual(record["results"][0]["notes"]["mission_bit_name"], "unknown_raw_id")
            self.assertEqual(record["results"][1]["notes"]["reachable"], "unknown")
            self.assertEqual(record["results"][2]["candidate"]["args"]["mission_type"], 9)
            self.assertEqual(record["results"][3]["notes"]["affected_task_force_ids"], [5, 6])
            self.assertIn("parent fleet", record["results"][3]["notes"]["effect"])
            self.assertIn("conflicts", record["results"][4]["reason"])
            self.assertEqual(game.posts, [])
            proposed = merge_proposal_candidates(own, record)
            record["proposed_identity"] = {key: proposed[key] for key in IDENTITY}
            record["proposed_observation_id"] = proposed["observation_id"]
            record["proposed_observation"] = proposed
            record["revision"] = {"base_observation_id": own["observation_id"],
                                  "proposed_observation_id": proposed["observation_id"],
                                  "added_candidate_ids": proposed["proposal_revision"]["added_candidate_ids"]}
            self.assertEqual(rebuild_proposed_observation(record), proposed)
            mission = next(row for row in proposed["action_options"]["navy.mission"] if row["args"]["mission_type"] == 9)
            regions = proposed["action_options"]["navy.regions"][0]
            request = {**{key: proposed[key] for key in IDENTITY}, "actions": [mission, regions], "reason": "同时调度舰队与覆盖地区"}
            with self.assertRaisesRegex(ValueError, "guarded"):
                validate_request(request, proposed)

    def test_air_assignment_rechecks_the_landed_wing_before_build(self):
        own, raw = proposal_observation()
        wing_handle, base_handle = '0x300000045', '0x100000041'
        op = 'native_air_operations_v6'
        landed = dict(ok=True, operation=op, country='AUS', date_raw=100, paused=True, played=True,
                      wings=[dict(handle=wing_handle, base_handle=base_handle, destination_handle='0x0',
                                  daynight=2, intensity=1, aircraft_count=24)])
        block = dict(state=landed, ground_operations_version=1,
                     bases=[dict(base_handle=base_handle, state_id=1, country='AUS', owner='AUS',
                                 date_raw=100, healthy_levels=1)],
                     wing_labels={wing_handle: dict(wing_id=3, base_state=1, aircraft_count=24,
                                                   destination_state=None)})
        own['air_transfer_native'] = raw['air_transfer_native'] = block
        own['observation_id'] = _digest({k: v for k, v in own.items() if k != 'observation_id'})
        map_context = copy.deepcopy(MAP)
        map_context['map']['regions'] = {'21': {}, '42': {}}
        targets = [{'type': 'air.region', 'args': {'wing_id': 3, 'target_region': 42}}]

        class GroundGame(ProposalGame):
            def call(self, operation, payload='', *, request_id):
                if (operation, payload) == (op, 'list AUS'):
                    self.calls.append((operation, payload, request_id))
                    return self.live
                return super().call(operation, payload, request_id=request_id)

        for departed in (False, True):
            with self.subTest(departed=departed), tempfile.TemporaryDirectory() as folder:
                game = GroundGame(Path(folder) / 'journal')
                game.live = copy.deepcopy(landed)
                if departed:
                    game.live['wings'][0]['destination_handle'] = '0x200000041'
                record = build_player_proposals(game, Path(folder) / 'trial', 'AUS', targets, own,
                    request_prefix='prop.t001.AUS',
                    audit_context={'base_observation': own, 'native_snapshot': raw, 'map_context': map_context})
                self.assertEqual(len(game.calls), 1 if departed else 2)
                self.assertEqual(game.calls[0][:2], (op, 'list AUS'))
                self.assertEqual(game.posts, [])
                if departed:
                    self.assertEqual(record['results'][0]['status'], 'rejected')
                    self.assertIn('arrive', record['results'][0]['reason'])
                else:
                    revised = merge_proposal_candidates(own, record)
                    args = revised['action_options']['air.region'][0]['args']
                    self.assertEqual(args['target_region'], 42)
                    self.assertEqual(args['expected_ground_wing']['base_handle'], base_handle)

    def test_v6_query_proposal_final_decision_preserves_both_model_records(self):
        own, raw = proposal_observation()
        tag = "AUS"
        targets = [{"type": "division.move", "args": {"unit_id": 7, "target": 11}}]
        game = ProposalGame(Path(tempfile.gettempdir()) / "proposal-model-test-journal")
        def builder(directory, country, proposals, base):
            record = build_player_proposals(game, directory, country, proposals, base,
                request_prefix="prop.t001.AUS",
                audit_context={"base_observation": base, "native_snapshot": raw})
            proposed = merge_proposal_candidates(base, record)
            record["proposed_identity"] = {key: proposed[key] for key in IDENTITY}
            record["proposed_observation_id"] = proposed["observation_id"]
            record["proposed_observation"] = proposed
            record["revision"] = {"base_observation_id": base["observation_id"],
                                  "proposed_observation_id": proposed["observation_id"],
                                  "added_candidate_ids": proposed["proposal_revision"]["added_candidate_ids"]}
            rebuild_proposed_observation(record)
            return {"observation": proposed, "results": record}

        def fake_complete(config, messages):
            payload = json.loads(messages[1]["content"])
            metadata = {"requested_model": CONFIG["model"]}
            if payload.get("own_proposal_results"):
                candidate = payload["own_proposal_results"]["accepted_candidates"][0]
                return {**payload["own_observation"]["identity"], "actions": [candidate], "reason": "采用已构造候选"}, metadata
            return {"queries": [{"collection": "actions", "action_type": "division.move"}],
                    "proposals": targets}, metadata

        show = settings({"native_projection_version": NATIVE_BRIEF_V6, "action_limit": 1}, ["AUS", "ITA"])
        with tempfile.TemporaryDirectory() as folder, patch("model_trial.complete", side_effect=fake_complete):
            directory = Path(folder)
            observed = {tag: own if tag == "AUS" else proposal_observation("ITA")[0] for tag in ("AUS", "ITA")}
            (directory / "observations").mkdir()
            for name, value in observed.items():
                (directory / "observations" / (name + ".json")).write_text(json.dumps(value), encoding="utf-8")
            request = call_country(directory, CONFIG, own, "decision", [], tags=["AUS", "ITA"],
                show_config=show, proposal_handler=builder, observation_sink=observed)
            self.assertEqual(request["observation_id"], observed["AUS"]["observation_id"])
            self.assertEqual(request["actions"][0]["type"], "division.replace")
            calls = json.loads((directory / "model_calls/native_request_AUS.json").read_text("utf-8"))
            final = json.loads((directory / "model_calls/decision_AUS.json").read_text("utf-8"))
            query = json.loads((directory / "model_calls/query_decision_AUS.json").read_text("utf-8"))
            self.assertEqual(calls["response"]["proposals"], targets)
            self.assertEqual(final["phase"], "decision")
            self.assertEqual(query["phase"], "frozen_query")
            self.assertNotIn("proposals", query)
            self.assertEqual(final["response"]["observation_id"], observed["AUS"]["observation_id"])
            self.assertEqual(model_usage(directory)["calls"], 2)

    def test_v6_direct_decision_has_one_model_call_and_both_audit_records(self):
        own, _ = proposal_observation()
        show = settings({"native_projection_version": NATIVE_BRIEF_V6, "action_limit": 1,
                         "intents": False, "private_replies": False}, ["AUS", "ITA"])
        response = {**{key: own[key] for key in IDENTITY}, "actions": [], "reason": "保持现有命令"}
        with tempfile.TemporaryDirectory() as folder, patch("model_trial.complete", return_value=(
                response, {"requested_model": CONFIG["model"]})) as model:
            directory = Path(folder)
            first = call_country(directory, CONFIG, own, "decision", [], tags=["AUS", "ITA"], show_config=show)
            second = call_country(directory, CONFIG, own, "decision", [], tags=["AUS", "ITA"], show_config=show)
            original = json.loads((directory / "model_calls/native_request_AUS.json").read_text("utf-8"))
            decision = json.loads((directory / "model_calls/decision_AUS.json").read_text("utf-8"))
            self.assertEqual(first, response)
            self.assertEqual(second, response)
            self.assertEqual(model.call_count, 1)
            self.assertEqual(original["phase"], "native_request")
            self.assertEqual(original["response"], response)
            self.assertEqual(decision["phase"], "decision")
            self.assertEqual(decision["native_request_round"], "native_request_AUS")
            self.assertEqual(decision["validated_request"], response)
            self.assertFalse(decision["actual_model_call"])
            self.assertEqual(model_usage(directory)["calls"], 1)

    def test_v6_public_self_context_uses_the_compact_information_brief(self):
        from native_information import information_brief
        from story_channels import public_context
        own, _ = proposal_observation()
        show = settings({"native_projection_version": NATIVE_BRIEF_V6,
                         "strict_public_context": True, "public_self_knowledge": True,
                         "intents": False}, ["AUS", "ITA"])
        response = {"country": "AUS", "message": "我方先稳住边境，再谈条件。"}
        with tempfile.TemporaryDirectory() as folder, patch("model_trial.complete", return_value=(
                response, {"requested_model": CONFIG["model"]})):
            directory = Path(folder)
            call_country(directory, CONFIG, own, "diplomacy", [], tags=["AUS", "ITA"], show_config=show)
            messages = json.loads((directory / "model_calls/diplomacy_AUS.json").read_text("utf-8"))["messages"]
            payload = json.loads(messages[1]["content"])
            self.assertEqual(payload["player_private_context"]["own_forces"], information_brief(own, "diplomacy"))
            self.assertIn("phase", payload["player_private_context"]["own_forces"])
            projected = json.dumps(public_context(messages, own), ensure_ascii=False)
            self.assertNotIn("player_private_context", projected)
            self.assertNotIn("native_proposal_targets", projected)

    def test_real_campaign_entry_seals_the_proposed_revision_and_keeps_source_records(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            tags = ["AUS", "ITA"]
            show = settings({"native_projection_version": NATIVE_BRIEF_V6, "action_limit": 1,
                             "intents": False, "private_replies": False}, tags)
            config = {"execution_backend": "native", "turn_limit": 1, "countries": tags,
                      "model": CONFIG, "communication_rounds": 1, "step_hours": 1,
                      "scoring": {},
                      "show": {"native_projection_version": NATIVE_BRIEF_V6, "action_limit": 1,
                               "intents": False, "private_replies": False},
                      "model_commentary": False}
            initial = {"snapshots": {tag: proposal_snapshot(tag) for tag in tags},
                       "state": copy.deepcopy(STATE), "map_context": copy.deepcopy(MAP),
                       "observations": {tag: {"country": tag, "date": "1936.5.24.4", "date_raw": 100,
                                              "army": {}, "divisions": []} for tag in tags},
                       "manifest": {"date_raw": 100, "restored_country": "AUS", "capture_id": "fake"}}
            after = copy.deepcopy(initial)
            after["manifest"]["date_raw"] = 101
            after["snapshots"]["AUS"]["date"] = "1936.5.24.5"
            after["snapshots"]["ITA"]["date"] = "1936.5.24.5"
            for tag in tags:
                after["observations"][tag].update(date="1936.5.24.5", date_raw=101)
            game = CampaignProposalGame(root / "native_requests")
            def capture_side_effect(*args, **kwargs):
                result = next(capture_side_effect.results)
                output = Path(args[2])
                output.mkdir(parents=True, exist_ok=True)
                for name, value in (("snapshots.json", result["snapshots"]),
                                    ("world.json", result["state"]),
                                    ("observations.json", result.get("observations", {})),
                                    ("capture.json", result["manifest"])):
                    (output / name).write_text(json.dumps(value), encoding="utf-8")
                return result
            capture_side_effect.results = iter((initial, after))

            def fake_complete(model_config, messages):
                payload = json.loads(messages[1]["content"])
                metadata = {"requested_model": CONFIG["model"]}
                if "countries" in payload and "rules" in payload:
                    return {"reviews": [{"country": row["country"], "request_sha256": row["request_sha256"],
                                         "approved": True, "reason": "exact request"} for row in payload["countries"]]}, metadata
                own = payload["own_observation"]
                tag = own["identity"]["country"]
                task = payload["task"]
                if payload.get("own_proposal_results"):
                    candidate = payload["own_proposal_results"]["accepted_candidates"][0]
                    return {**own["identity"], "actions": [candidate], "reason": "采用原生构造候选"}, metadata
                if "提议最多6项" in task and tag == "AUS":
                    return {"queries": [{"collection": "actions", "action_type": "division.move"}],
                            "proposals": [{"type": "division.move", "args": {"unit_id": 7, "target": 11}}]}, metadata
                if own.get("phase") == "diplomacy":
                    return {"country": tag, "message": "先把边境稳住，再谈下一步。"}, metadata
                if own.get("phase") == "private":
                    return {"country": tag, "to": None, "message": ""}, metadata
                return {**own["identity"], "actions": [], "reason": "维持现状"}, metadata

            def capture_side_effect_by_order(*args, **kwargs):
                # `run_campaign` captures once for the opening and once after execution.
                return capture_side_effect(*args, **kwargs)
            with patch("native_campaign.ROOT", root), patch("native_campaign.load_config", return_value=config), \
                 patch("native_campaign.NativeGame", return_value=game), patch("native_campaign.load_model_environment"), \
                 patch("native_campaign.key_envs", return_value=[]), patch("native_campaign.static_context", return_value=MAP), \
                 patch("native_campaign.capture", side_effect=capture_side_effect_by_order) as capture_mock, \
                 patch("native_campaign.turn_show_config", return_value=show), \
                 patch("native_campaign.NativeTurn", FakeCampaignTurn), patch("native_campaign.post_seal", return_value={}), \
                 patch("native_campaign.export_episode"), patch("scoreboard.score", return_value={}), \
                 patch("model_trial.complete", side_effect=fake_complete):
                result = run_campaign("v6loop", "unused.json", 123, "unused")
            trial = root / "runs" / "campaigns" / "v6loop" / "trials" / "turn_001"
            proposals = json.loads((trial / "native_proposals/AUS.json").read_text("utf-8"))
            sealed = json.loads((trial / "requests/AUS.json").read_text("utf-8"))
            proposed = json.loads((trial / "observations/AUS.json").read_text("utf-8"))
            initial_request = json.loads((trial / "model_calls/native_request_AUS.json").read_text("utf-8"))
            final_decision = json.loads((trial / "model_calls/decision_AUS.json").read_text("utf-8"))
            self.assertEqual(result["status"], "completed")
            self.assertEqual(capture_mock.call_count, 2)
            self.assertTrue(capture_mock.call_args_list[0].kwargs["enable_management_actions"])
            self.assertNotIn("native_construction", capture_mock.call_args_list[0].kwargs)
            self.assertEqual(proposals["base_observation"], json.loads((trial / "native_proposals/base/AUS.json").read_text("utf-8")))
            self.assertEqual(rebuild_proposed_observation(proposals), proposed)
            self.assertEqual(sealed["observation_id"], proposals["proposed_observation_id"])
            self.assertEqual(sealed["actions"], proposals["accepted_candidates"])
            self.assertEqual(initial_request["response"]["proposals"][0]["type"], "division.move")
            self.assertEqual(final_decision["phase"], "decision")
            self.assertEqual(final_decision["response"]["observation_id"], proposed["observation_id"])
            self.assertEqual(result["turns"][0]["usage"]["calls"], 8)
            self.assertEqual(game.posts, [])


if __name__ == "__main__":
    unittest.main()
