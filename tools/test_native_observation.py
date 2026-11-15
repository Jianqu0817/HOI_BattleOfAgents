import copy
import unittest

from native_observation import build_observation, to_native_plan, validate_request, IDENTITY


def snapshot(tag="AUS", date=100):
    return {"control": {"state": {"paused": True, "ai_enabled": False, "date_raw": date, "country_index": 11}},
            "state_date_raw": date, "date": "1936.5.24.4",
            "divisions": {"country": tag, "units": [{"unit_id": 7, "province": 10, "path": []},
                                                          {"unit_id": 8, "province": 10, "path": [11]}]},
            "air": {"country": tag, "units": [{"id": 3, "current": 1, "capability_mask": 5, "region": 21, "handle": "0xabc"},
                                                  {"id": 4, "current": 0, "capability_mask": 5, "region": 0}]},
            "navy": {"country": tag, "units": [{"id": 5, "current": 0, "fleet_id": 6, "regions": [9]}]}}


STATE = {"countries": {"AUS": {}}, "states": {"1": {"owner": "AUS"}, "2": {"owner": "ITA"}},
         "provinces": {}, "public_wars": []}
MAP = {"map": {"provinces": {"10": {"state": 1}, "11": {"state": 1}, "12": {"state": 2}}},
       "graph": {"10": [11, 12]}, "passability": {"1": True, "2": True}}


def observe(tag="AUS", snapshots=None, **kwargs):
    return build_observation(tag, snapshots or snapshot(tag), "match", 1, {"native": True}, **kwargs)


def request(observed, actions=None):
    return {**{key: observed[key] for key in IDENTITY}, "actions": actions or [], "reason": "保持计划"}


def active_order_snapshot(tag="AUS"):
    data = snapshot(tag)
    data["native_order_capabilities"] = {"operation": "native_army_v1", "ready": True,
                                         "division_stop": True, "division_replace": True}
    data["divisions"]["units"] = [
        {"unit_id": i, "province": 10, "path": [11, 12]} for i in [*range(1, 31), 549]]
    data["divisions"]["units"].append({"unit_id": 9001, "province": 10, "path": []})
    return data


class NativeObservationTests(unittest.TestCase):
    def test_full_stop_menu_is_opt_in_unbounded_by_move_limit_and_keeps_guards(self):
        data = active_order_snapshot()
        legacy = observe(snapshots=data)
        self.assertEqual(legacy, observe(snapshots=data, full_stop_candidates=False))
        self.assertEqual([a["args"]["unit_id"] for a in legacy["action_options"]["division.stop"]], [1, 2])
        for limit in (1, 24):
            full = observe(snapshots=data, move_limit=limit, full_stop_candidates=True)
            stops = full["action_options"]["division.stop"]
            self.assertEqual([a["args"]["unit_id"] for a in stops], [*range(1, 31), 549])
            self.assertEqual(stops[-1]["args"], {"unit_id": 549, "source": 10,
                                               "expected_path": [11, 12], "expected_date": 100})
            self.assertEqual(stops[:2], legacy["action_options"]["division.stop"])
            self.assertEqual({k: v for k, v in full['action_options'].items() if k != 'division.stop'},
                             {k: v for k, v in legacy['action_options'].items() if k != 'division.stop'})
            other = observe('ITA')
            self.assertEqual(to_native_plan({'AUS': request(full, stops[-6:]), 'ITA': request(other)},
                                           {'AUS': full, 'ITA': other})
                             ["countries"][0]["actions"][-1]["unit_id"], 549)
            with self.assertRaisesRegex(ValueError, "zero to six"):
                validate_request(request(full, stops[:7]), full)
            with self.assertRaisesRegex(ValueError, "Duplicate"):
                validate_request(request(full, [stops[-1], stops[-1]]), full)
            for key, value in (("expected_date", 101), ("expected_path", [12]), ("source", 11), ("unit_id", 9001)):
                forged = copy.deepcopy(stops[-1]); forged["args"][key] = value
                with self.assertRaisesRegex(ValueError, "exact observed"):
                    validate_request(request(full, [forged]), full)
        from model_trial import validate_trial_request
        with self.assertRaisesRegex(ValueError, "action limit"):
            validate_trial_request(request(full, stops[:3]), full, 2)

    def test_full_stop_menu_cannot_create_capability_or_foreign_control(self):
        data = active_order_snapshot()
        for capability in ({}, {**data["native_order_capabilities"], "ready": False},
                           {**data["native_order_capabilities"], "division_stop": False}):
            data["native_order_capabilities"] = capability
            self.assertNotIn("division.stop", observe(snapshots=data, full_stop_candidates=True)["action_options"])
        for key in ("control", "divisions"):
            foreign = active_order_snapshot()
            target = foreign["control"]["state"] if key == "control" else foreign[key]
            target["country"] = "GER"
            with self.assertRaisesRegex(ValueError, "another country"):
                observe(snapshots=foreign, full_stop_candidates=True)
        with self.assertRaisesRegex(ValueError, "must be boolean"):
            observe(full_stop_candidates="true")

    def war_front(self):
        state = {"countries": {"AUS": {}}, "provinces": {},
                 "states": {"1": {"owner": "AUS"}, "2": {"owner": "ITA"},
                            "3": {"owner": "GER"}, "4": {"owner": "ITA"}},
                 "public_wars": [{"first": "AUS", "second": "ITA"}]}
        context = {"map": {"provinces": {str(pid): {"state": sid} for pid, sid in
                                        [(1, 1), (10, 1), (20, 1), (30, 1), (90, 2),
                                         (91, 2), (92, 2), (93, 3), (94, 4)]}},
                   "graph": {"1": [10], "10": [1, 20], "20": [10, 90, 91, 93, 94],
                             "30": [92], "90": [20], "91": [20], "92": [30],
                             "93": [20], "94": [20]},
                   "passability": {"1": True, "2": True, "3": True, "4": False},
                   "state_names": {"STATE_1": "Home", "STATE_2": "Enemy"}}
        data = snapshot()
        data["divisions"]["units"] = ([{"unit_id": i, "province": 1, "path": []} for i in range(1, 41)]
                                      + [{"unit_id": 100, "province": 20, "path": []},
                                         {"unit_id": 101, "province": 20, "path": []},
                                         {"unit_id": 102, "province": 30, "path": []},
                                         {"unit_id": 103, "province": 20, "path": [90]}])
        return data, state, context

    def test_war_fronts_precede_large_interior_and_spread_equal_distance_stacks(self):
        data, state, context = self.war_front()
        observed = observe(snapshots=data, state=state, map_context=context, move_limit=24)
        moves = observed["action_options"]["division.move"]
        self.assertEqual(len(moves), 24)
        self.assertEqual([row["args"]["unit_id"] for row in moves[:3]], [100, 102, 101])
        self.assertEqual([row["args"]["target"] for row in moves[:3]], [90, 92, 90])
        self.assertNotIn(103, [row["args"]["unit_id"] for row in moves])
        self.assertEqual(len({row["args"]["unit_id"] for row in moves}), 24)
        first = observed["army"]["move_context"][0]
        self.assertEqual(first["action_id"], moves[0]["id"])
        self.assertEqual(first["source"]["own_land_steps_to_enemy"], 1)
        self.assertEqual(first["target"], {"province": 90, "state_id": 2, "state_name": "Enemy",
                                         "controller": "ITA", "own_land_steps_to_enemy": 0})
        with self.assertRaisesRegex(ValueError, "zero to six"):
            validate_request(request(observed, moves[:7]), observed)

    def test_reinforcement_chooses_route_toward_front_not_lowest_province(self):
        data, state, context = self.war_front()
        data["divisions"]["units"] = [{"unit_id": 1, "province": 10, "path": []}]
        observed = observe(snapshots=data, state=state, map_context=context)
        self.assertEqual(observed["action_options"]["division.move"][0]["args"]["target"], 20)
        self.assertEqual(observed["army"]["move_context"][0]["source"]["own_land_steps_to_enemy"], 2)

    def test_war_alternatives_are_real_adjacent_choices_not_multiple_orders_per_unit(self):
        data, state, context = self.war_front()
        data["divisions"]["units"] = [{"unit_id": 100, "province": 20, "path": []}]
        observed = observe(snapshots=data, state=state, map_context=context, move_limit=24)
        moves = observed["action_options"]["division.move"]
        self.assertEqual([row["args"]["target"] for row in moves], [90, 91, 10])
        small = observe(snapshots=data, state=state, map_context=context)
        self.assertEqual(len(small["action_options"]["division.move"]), 1)
        self.assertEqual(validate_request(request(observed, moves[:1]), observed), moves[:1])
        with self.assertRaisesRegex(ValueError, "guarded"):
            validate_request(request(observed, moves[:2]), observed)
        # Province-level occupation overrides the state's nominal owner.
        state["provinces"]["90"] = {"controller": "GER"}
        changed = observe(snapshots=data, state=state, map_context=context, move_limit=24)
        self.assertEqual([row["args"]["target"] for row in changed["action_options"]["division.move"]], [91, 10])

    def test_neutral_border_is_not_a_reinforcement_route(self):
        data, state, context = self.war_front()
        state["provinces"]["20"] = {"controller": "GER"}
        data["divisions"]["units"] = [{"unit_id": 1, "province": 10, "path": []}]
        observed = observe(snapshots=data, state=state, map_context=context)
        self.assertEqual(observed["action_options"]["division.move"][0]["args"]["target"], 1)
        self.assertIsNone(observed["army"]["move_context"][0]["source"]["own_land_steps_to_enemy"])

    def test_peace_rotation_and_missing_map_keep_existing_contract(self):
        data = snapshot()
        data["divisions"]["units"] = [{"unit_id": i, "province": 10, "path": []} for i in range(10)]
        observed = build_observation("AUS", data, "match", 2, {}, state=STATE, map_context=MAP, move_limit=3)
        self.assertEqual([row["args"]["unit_id"] for row in observed["action_options"]["division.move"]], [3, 4, 5])
        self.assertNotIn("move_context", observed["army"])
        self.assertFalse(observe(snapshots=data, state=STATE)["action_options"]["division.move"])

    def test_more_move_choices_do_not_expand_sealed_action_allowance(self):
        data = snapshot()
        data["divisions"]["units"] = [{"unit_id": i, "province": 10, "path": []} for i in range(12)]
        extended = observe(snapshots=data, state=STATE, map_context=MAP, move_limit=8)
        moves = extended["action_options"]["division.move"]
        self.assertEqual(len({a["args"]["unit_id"] for a in moves}), 8)
        self.assertEqual(len(observe(snapshots=data, state=STATE, map_context=MAP)["action_options"]["division.move"]), 2)
        from model_trial import validate_trial_request
        with self.assertRaisesRegex(ValueError, "action limit"):
            validate_trial_request(request(extended, moves[:3]), extended, 2)

    def test_reconsultation_uses_earliest_sealed_request_and_daily_default(self):
        obs = {tag: observe(tag, review_options=[24, 48, 72]) for tag in ("GER", "FRA", "AUS")}
        req = {tag: {**request(value), "review_after_hours": 72} for tag, value in obs.items()}
        self.assertEqual(to_native_plan(req, obs, step_hours=72)["step_hours"], 72)
        req["FRA"]["review_after_hours"] = 48
        self.assertEqual(to_native_plan(req, obs, step_hours=72)["step_hours"], 48)
        del req["GER"]["review_after_hours"]
        self.assertEqual(to_native_plan(req, obs, step_hours=72)["step_hours"], 24)
        req["FRA"]["review_after_hours"] = 96
        with self.assertRaisesRegex(ValueError, "published choices"):
            to_native_plan(req, obs, step_hours=72)

    def test_bounded_owned_actions_and_no_raw_handles(self):
        observed = observe(state=STATE, map_context=MAP)
        moves = observed["action_options"]["division.move"]
        self.assertEqual([row["args"] for row in moves], [{"unit_id": 7, "source": 10, "target": 11}])
        self.assertEqual(observed["action_options"]["air.mission"][0]["args"],
                         {"wing_id": 3, "expected_mask": 1, "mission_bit": 4, "enabled": True})
        self.assertFalse(observed["action_options"]["air.region"])
        self.assertNotIn("handle", str(observed))
        self.assertTrue(all(len(rows) <= 2 for rows in observed["action_options"].values()))

    def test_stale_ownership_never_generates_moves(self):
        data = snapshot(); data["state_date_raw"] -= 1
        self.assertFalse(observe(snapshots=data, state=STATE, map_context=MAP)["action_options"]["division.move"])

    def test_verified_public_war_allows_enemy_border_target(self):
        state = copy.deepcopy(STATE)
        state['public_wars'] = [{'first': 'AUS', 'second': 'ITA'}]
        observed = observe(state=state, map_context=MAP)
        self.assertEqual(observed['action_options']['division.move'][0]['args']['target'], 12)
        self.assertEqual(observed['army']['wars'][0]['enemy'], 'ITA')

    def test_foreign_identity_stale_args_and_mutated_observation_rejected(self):
        observed = observe()
        action = copy.deepcopy(observed["action_options"]["air.mission"][0])
        valid = request(observed, [action])
        self.assertEqual(validate_request(valid, observed), [action])
        for key, value in (("country", "GER"), ("observation_id", "foreign"), ("turn_id", 2)):
            bad = copy.deepcopy(valid); bad[key] = value
            with self.assertRaises(ValueError): validate_request(bad, observed)
        bad = copy.deepcopy(valid); bad["actions"][0]["args"]["expected_mask"] = 0
        with self.assertRaisesRegex(ValueError, "exact observed"): validate_request(bad, observed)
        bad = copy.deepcopy(valid); bad["actions"][0]["args"]["enabled"] = 1
        with self.assertRaisesRegex(ValueError, "exact observed"): validate_request(bad, observed)
        mutated = copy.deepcopy(observed); mutated["action_options"]["air.mission"][0]["args"]["wing_id"] = 999
        with self.assertRaisesRegex(ValueError, "content changed"): validate_request(valid, mutated)

    def test_foreign_snapshot_and_private_history_rejected(self):
        data = snapshot(); data["air"]["country"] = "GER"
        with self.assertRaisesRegex(ValueError, "another country"): observe(snapshots=data)
        with self.assertRaisesRegex(ValueError, "another country"):
            observe(history=[{"private_decision": {"country": "GER", "actions": []}}])
        own = [{"turn_id": 0, "private_decision": {"country": "AUS", "actions": []}}]
        self.assertEqual(observe(history=own)["recent_history"], own)

    def test_declarations_require_owned_available_current_goal(self):
        data = snapshot(); data["diplomacy"] = {
            "ITA": {"actor_index": 11, "recipient_index": 2, "at_war": False,
                    "goals": [{"handle": "0x123", "actor_index": 11, "recipient_index": 2, "available": True},
                              {"handle": "0x999", "actor_index": 99, "recipient_index": 2, "available": True}]}}
        observed = observe(snapshots=data)
        self.assertEqual(len(observed["action_options"]["diplomacy.declare_war"]), 1)
        data["diplomacy"]["ITA"]["at_war"] = True
        self.assertFalse(observe(snapshots=data)["action_options"]["diplomacy.declare_war"])

    def test_plan_reuses_exact_actions_and_rejects_mixed_dates(self):
        observed = {tag: observe(tag) for tag in ("GER", "FRA", "AUS")}
        requests = {tag: request(value) for tag, value in observed.items()}
        action = observed["AUS"]["action_options"]["air.mission"][0]
        requests["AUS"]["actions"] = [action]
        plan = to_native_plan(requests, observed, step_hours=1)
        self.assertEqual(plan["countries"][2]["actions"], [{"id": action["id"], "kind": action["type"], **action["args"]}])
        observed["FRA"]["date_raw"] += 1
        with self.assertRaisesRegex(ValueError, "frozen native turn"): to_native_plan(requests, observed)




class MilitaryObservationTests(unittest.TestCase):
    def supplemental(self):
        data = snapshot()
        data['military'] = {'country': 'AUS', 'date_raw': 100, 'date': data['date'],
                            'availability': 'available', 'combat_observation_available': True,
                            'active_battles': [{'battle_id': 3436, 'province_id': 11, 'role': 'attacker',
                                                'own_division_ids': [8], 'duration_raw': 138}],
                            'divisions': [{'id': 7, 'location': 10, 'organisation': 5.46784},
                                          {'id': 8, 'location': 10, 'organisation': 12.4848}],
                            'previous': {'country': 'AUS', 'date_raw': 90,
                                         'combat_observation_available': True,
                                         'active_battles': [{'battle_id': 3433, 'role': 'attacker', 'own_division_ids': [7]},
                                                            {'battle_id': 3436, 'role': 'attacker', 'own_division_ids': [8]}],
                                         'divisions': [{'id': 7, 'organisation': 52.73332},
                                                       {'id': 8, 'organisation': 20}]}}
        return data

    def test_ongoing_attack_is_not_stuck_and_ended_battle_has_consumption(self):
        observed = observe(snapshots=self.supplemental())
        ended, ongoing = observed['divisions']
        self.assertEqual(ongoing['combat_status'], 'attacking')
        self.assertEqual(ongoing['path'], [11])
        self.assertEqual(ongoing['battle_ids'], [3436])
        self.assertFalse(ongoing['battle_ended_since_previous'])
        self.assertTrue(ended['battle_ended_since_previous'])
        self.assertEqual(ended['combat_status'], 'no_active_battle')
        self.assertAlmostEqual(ended['changes_since_previous']['organisation'], 5.46784 - 52.73332)
        self.assertIsNone(ended['strength_raw'])
        self.assertIsNone(ended['changes_since_previous']['strength_raw'])

    def test_wrong_country_or_future_baseline_rejected(self):
        for field in ('country', 'date_raw', 'unit'):
            data = self.supplemental()
            if field == 'country': data['military']['country'] = 'GER'
            elif field == 'date_raw': data['military']['previous']['date_raw'] = 101
            else: data['military']['active_battles'][0]['own_division_ids'] = [999]
            with self.assertRaises(ValueError): observe(snapshots=data)

    def test_v3_keeps_own_land_alternatives_and_busy_unit_cannot_reorder(self):
        fixture = NativeObservationTests()
        data, state, context = fixture.war_front()
        # Marker for the new observation contract; old saved snapshots keep their menu.
        data['military'] = {'country': 'AUS', 'date_raw': 100, 'date': data['date'], 'availability': 'unknown'}
        observed = observe(snapshots=data, state=state, map_context=context, move_limit=24)
        moves = observed['action_options']['division.move']
        self.assertEqual(len(moves), 24)
        self.assertTrue(any(row['args']['target'] in (1, 10, 20) for row in moves))
        self.assertTrue(any(row['args']['target'] in (90, 91, 92) for row in moves))
        self.assertNotIn(103, [row['args']['unit_id'] for row in moves])
        self.assertFalse(any(row['args']['target'] in (93, 94) for row in moves))

    def test_review_default_preserves_budget_and_legacy_short_default(self):
        data = {tag: observe(tag=tag, review_options=(24, 48, 72), review_default=72) for tag in ('AUS', 'ITA')}
        requests = {tag: request(row) for tag, row in data.items()}
        self.assertEqual(to_native_plan(requests, data, step_hours=72)['step_hours'], 72)
        requests['AUS']['review_after_hours'] = 24
        self.assertEqual(to_native_plan(requests, data, step_hours=72)['step_hours'], 24)
        legacy = {tag: observe(tag=tag, review_options=(24, 48, 72)) for tag in ('AUS', 'ITA')}
        self.assertEqual(to_native_plan({tag: request(row) for tag, row in legacy.items()}, legacy, step_hours=72)['step_hours'], 24)
        with self.assertRaisesRegex(ValueError, 'Default review'):
            observe(review_options=(24, 48, 72), review_default=36)


if __name__ == "__main__":
    unittest.main()
