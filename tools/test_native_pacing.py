import unittest

from native_pacing import DEFAULT_POLICY, select_step_hours, validate_policy, war_review_options


class NativePacingTests(unittest.TestCase):
    def test_legacy_normalized_policy_and_selection_keep_their_shape(self):
        self.assertEqual(validate_policy({}), DEFAULT_POLICY)
        self.assertEqual(validate_policy({"war_hours": 72}), {**DEFAULT_POLICY, "war_hours": 72})
        self.assertEqual(select_step_hours(at_war=True),
                         {"step_hours": 24, "reason": "war", "shared_clock": True, "policy": DEFAULT_POLICY})

    def test_province_review_is_optional_but_critical_war_and_decision_are_not(self):
        event = {"kind": "province_control_changed", "province": 778}
        self.assertEqual(select_step_hours(at_war=True, public_events=[event])["reason"], "critical_event")
        policy = {"province_change_interrupt": False, "war_hours": 72, "critical_hours": 12}
        selection = select_step_hours(at_war=True, public_events=[event], policy=policy)
        self.assertEqual((selection["step_hours"], selection["reason"]), (72, "war"))
        self.assertIs(selection["policy"]["province_change_interrupt"], False)
        for important in ({**event, "critical": True}, {**event, "decision_required": True},
                          {"kind": "war_started"}, {"kind": "war_ended"}, {"kind": "war_changed"}, {"kind": "controller_changed"}):
            with self.subTest(event=important):
                self.assertEqual(select_step_hours(at_war=True, public_events=[important], policy=policy)["step_hours"], 12)

    def test_final_review_cannot_pass_the_scenario_deadline(self):
        selection = select_step_hours(at_war=True, policy={"war_hours": 72}, remaining_hours=18)
        self.assertEqual(war_review_options(selection, 24), [18])
        self.assertEqual(selection["step_hours"], 18)
    def test_peace_war_and_public_decision_share_one_explicit_clock(self):
        self.assertEqual(select_step_hours(at_war=False)["step_hours"], 720)
        self.assertEqual(select_step_hours(at_war=True)["step_hours"], 24)
        choice = select_step_hours(at_war=False, public_events=[{"decision_required": True}])
        self.assertEqual(choice["step_hours"], 6)
        self.assertTrue(choice["shared_clock"])
        self.assertEqual(select_step_hours(at_war=False, policy={"peace_hours": 360})["step_hours"], 360)

    def test_invalid_config_cannot_change_clock_bounds(self):
        for config in ({"chunk_hours": 7}, {"peace_hours": 721}, {"war_hours": True},
                       {"maximum_hours": 100}, {"per_country_hours": 24},
                       {"province_change_interrupt": 0}, {"province_change_interrupt": "false"}):
            with self.assertRaises(ValueError):
                validate_policy(config)


if __name__ == "__main__":
    unittest.main()
