"""Offline contract checks for explicit public match objectives."""
import copy
import unittest

from native_campaign_ending import ending_rules

from native_campaign_ending import evaluate_ending, validate_ending


class EndingTests(unittest.TestCase):
    def test_public_rules_explain_early_end_and_preserve_separate_scoring(self):
        self.assertEqual(ending_rules(None), '')
        rule = ending_rules({'objectives': [{'id': 'rail_front', 'winner': 'GER',
            'controller': 'GER', 'province_ids': [375, 6521]}], 'deadline_date_raw': 200})
        self.assertIn('完整回合末', rule)
        self.assertIn('GER控制全部省份375,6521', rule)
        self.assertIn('截止原生游戏小时=200', rule)
        self.assertIn('分别记录', rule)

    def setUp(self):
        self.spec = {"objectives": [{"id": "rome", "winner": "GER", "controller": "GER", "province_ids": [1, 2]}]}
        self.world = {"date_raw": 100, "provinces": {"1": {"controller": "GER"}, "2": {"controller": "GER"}}}

    def evaluate(self, spec=None, **kwargs):
        args = dict(world=self.world, date_raw=100, turn_index=1, turn_limit=3)
        args.update(kwargs)
        return evaluate_ending(self.spec if spec is None else spec, **args)

    def test_unconfigured_is_legacy(self):
        self.assertIsNone(validate_ending(None, participants=["GER"]))
        self.assertIsNone(evaluate_ending(None, world=None, date_raw=None, turn_index=None, turn_limit=None))

    def test_validation_detaches_input(self):
        result = validate_ending(self.spec, participants=["GER"])
        result["objectives"][0]["province_ids"].append(3)
        self.assertEqual(self.spec["objectives"][0]["province_ids"], [1, 2])

    def test_config_rejects_typos_unsupported_capitulation_and_bad_types(self):
        bad = [{}, {"capitulation": "ITA"}, {"deadline_date_raw": True}, {"deadline_date_raw": "1939.1.1.1"},
               {"objectives": {}}, {"objectives": [dict(self.spec["objectives"][0], province_ids=[True])]},
               {"objectives": [dict(self.spec["objectives"][0], province_ids=[1, 1])]},
               {"objectives": [dict(self.spec["objectives"][0], winner="FRA")]},
               {"objectives": [dict(self.spec["objectives"][0], controller="IDX_1")]},
               {"objectives": self.spec["objectives"] * 2}]
        for spec in bad:
            with self.subTest(spec=spec), self.assertRaises(ValueError):
                validate_ending(spec, participants=["GER", "ITA"])

    def test_observer_controller_is_explicit(self):
        spec = copy.deepcopy(self.spec)
        spec["objectives"][0]["controller"] = "FRA"
        with self.assertRaises(ValueError):
            validate_ending(spec, participants=["GER"])
        self.assertEqual(validate_ending(spec, participants=["GER"], public_countries=["FRA"]), spec)

    def test_all_provinces_required_and_no_owner_fallback(self):
        self.assertEqual(self.evaluate()["winners"], ["GER"])
        self.world["provinces"]["2"] = {"controller": "ITA", "owner": "GER"}
        self.assertFalse(self.evaluate()["finished"])
        self.world["provinces"]["2"] = {"owner": "GER"}
        result = self.evaluate()
        self.assertFalse(result["finished"])
        self.assertEqual(result["objective_status"], "unknown")

    def test_idx_missing_and_stale_world_never_award(self):
        for world in [None, {}, {**self.world, "date_raw": 99},
                      {**self.world, "provinces": {"1": {"controller": "IDX_1"}}}]:
            with self.subTest(world=world):
                result = self.evaluate(world=world)
                self.assertEqual(result["winners"], [])
                self.assertEqual(result["objective_status"], "unknown")

    def test_known_failure_makes_all_condition_false_despite_other_unknown(self):
        self.world["provinces"] = {"1": {"controller": "ITA"}}
        self.assertEqual(self.evaluate()["objective_status"], "not_met")

    def test_same_boundary_wins_and_multiple_winners_are_explicit(self):
        self.spec["objectives"].append({"id": "ally", "winner": "ITA", "controller": "GER", "province_ids": [1]})
        result = self.evaluate({**self.spec, "deadline_date_raw": 100}, turn_index=3)
        self.assertEqual(result["reason"], "objectives")
        self.assertEqual(result["winners"], ["GER", "ITA"])

    def test_caps_finish_even_with_unknown_objectives_without_winners(self):
        for kwargs, reason in [({"turn_index": 3}, "turn_limit"), ({"turn_index": 4}, "turn_limit"),
                               ({"scenario_deadline_raw": 100}, "scenario_deadline")]:
            result = self.evaluate(world={}, **kwargs)
            self.assertEqual(result["reason"], reason)
            self.assertEqual(result["winners"], [])
        for deadline in [99, 100]:
            self.assertEqual(self.evaluate({"deadline_date_raw": deadline}, world={})["reason"], "deadline")
        self.assertFalse(self.evaluate({"deadline_date_raw": 101}, world={})["finished"])

    def test_earliest_date_cap_and_no_mutation_or_private_inference(self):
        self.world["countries"] = {"ITA": {"capitulated": True}}
        self.world["public_wars"] = []
        original = copy.deepcopy(self.world)
        result = self.evaluate({"deadline_date_raw": 99}, scenario_deadline_raw=98)
        self.assertEqual(result["reason"], "scenario_deadline")
        self.assertEqual(result["winners"], [])
        self.assertEqual(self.world, original)


if __name__ == "__main__":
    unittest.main()
