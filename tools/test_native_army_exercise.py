from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import native_army_exercise as exercise
from show_context import native_date_hours


class ArmyExerciseTests(unittest.TestCase):
    group = "0x67e00000035"
    theatre = "0x1000000043"
    member = "0x44200000033"
    date = "1939.12.6.22"
    date_raw = native_date_hours(date)

    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.raw = {
            "ok": True, "operation": exercise.OPERATION, "scope": exercise.SCOPE, "country": "ITA",
            "paused": True, "played": True, "date_raw": self.date_raw,
            "groups": [{
                "group_handle": self.group, "theatre_handle": self.theatre, "army_group": False,
                "parent_handle": None, "enabled": False, "until_trained": False,
                "assigned_orders": False, "members_idle": True, "child_handles": [], "member_handles": [self.member],
            }],
        }
        self.saved = {
            "date": self.date, "countries": {"ITA": {"theatres": {"theatre": {
                "id": {"id": 16, "type": 67}, "orders_group": {
                    "id": {"id": 1662, "type": 53}, "field_marshal_group": False,
                    "member": {"unit": {"id": 1090, "type": 51}},
                },
            }}}},
        }
        self.target = {"group_handle": self.group, "enabled": True}
        self.block = self.seal(self.saved, self.raw, "start.json")
        self.args = exercise.bind(self.target, self.block, "ITA", self.date_raw)

    def seal(self, saved, raw, name):
        return {
            "state": exercise.project(saved, raw, "ITA"),
            "private_evidence": exercise.write_evidence(
                saved, "ITA", self.date_raw, Path(self.directory.name) / name,
            ),
        }

    def save_army(self, save):
        return save["countries"]["ITA"]["theatres"]["theatre"]["orders_group"]

    def test_regular_exercise_uses_exact_independent_members_and_no_assigned_work(self):
        self.assertEqual(
            exercise.payload("ITA", self.args, build=True),
            (exercise.OPERATION, f"build ITA {self.date_raw} {self.group} 0 1 {self.member}"),
        )
        for override in ({"members_idle": False}, {"assigned_orders": True}):
            changed = deepcopy(self.block)
            changed["state"]["groups"][0].update(override)
            self.assertEqual(exercise.collections(changed, "ITA", self.date_raw), [])
            with self.assertRaises(ValueError):
                exercise.bind(self.target, changed, "ITA", self.date_raw)
        with self.assertRaises(ValueError):
            exercise.bind({**self.target, "enabled": 1}, self.block, "ITA", self.date_raw)
        with self.assertRaises(ValueError):
            exercise.baseline(self.args, {**self.raw, "date_raw": self.date_raw + 1})

    def test_same_hour_verify_settings_only_and_both_directions(self):
        live = deepcopy(self.raw)
        live["groups"][0]["enabled"] = True
        saved = deepcopy(self.saved)
        self.assertFalse(exercise.saved_checks(self.args, saved, observed=live)["verified"])
        self.save_army(saved)["training"] = True
        proof = exercise.saved_checks(self.args, saved, observed=live)
        self.assertTrue(proof["verified"])
        self.assertIsNone(proof["exercise_progress"])
        stopping = self.seal(saved, live, "stop.json")
        stop_args = exercise.bind({**self.target, "enabled": False}, stopping, "ITA", self.date_raw)
        self.assertTrue(exercise.saved_checks(stop_args, self.saved, observed=self.raw)["verified"])
        self.save_army(saved)["stop_training_at_max_xp"] = True
        self.assertFalse(exercise.saved_checks(self.args, saved, observed=live)["verified"])

    def test_retention_requires_same_army_members_after_real_hour(self):
        witness = exercise.retention_target(self.args)
        live = deepcopy(self.raw)
        live["groups"][0]["enabled"] = True
        self.assertFalse(exercise.effect(self.args, live, after_clock=True, verified_target=witness))
        live["date_raw"] += 1
        self.assertTrue(exercise.effect(self.args, live, after_clock=True, verified_target=witness))
        live["groups"][0]["member_handles"] = ["0x44300000033"]
        self.assertFalse(exercise.effect(self.args, live, after_clock=True, verified_target=witness))


if __name__ == "__main__":
    unittest.main()
