from copy import deepcopy
from unittest import TestCase

import native_air_training as t
from native_air_navy_actions import validate_air_training_batch

ITA, DATE, RAW = "ITA", "1939.12.23.11", 60794194
HANDLE, BASE = "0x6500000045", "0x9e00000041"


def live(mask, *, automatic=False, raw=RAW, xp=1689724):
    return dict(ok=True, operation=t.OPERATION, country=ITA, paused=True, played=True, date_raw=raw,
                experience_cap_raw=30000000,
                wings=[dict(wing_handle=HANDLE, base_handle=BASE, current_mask=mask, capability_mask=2053,
                            region=20, aircraft_count=98, experience_raw=xp, until_trained=automatic,
                            stationary_ground=True)])


def stock(mask, flag=None):
    mission = dict(type=mask, strategic_region=20)
    if flag is not None:
        mission["stop_training_at_max_xp"] = flag
    return {"date": DATE, "strategic_air": {
        "air_base": {"id": {"id": 158}, "state": {"id": 2}},
        ITA: {"air_wing_pool": {"id": {"id": 10}, "air_base": {"id": 158},
                               "air_wings": {"id": {"id": 101}, "count": 98, "experience": 16.89724, "mission": mission}}},
    }}


class AirTrainingTests(TestCase):
    def test_start_replaces_combat_mask_and_discloses_which_missions_are_cleared(self):
        before = live(1)
        args = {"expected_date": RAW, "native_state": before, "wing_handle": HANDLE, "mode": "continuous"}
        self.assertEqual(t.collections({"state": before}, ITA, RAW)[0]["missions_cleared_on_start"], 1)
        self.assertTrue(t.effect(t.KIND, args, live(t.TRAINING_BIT)))
        self.assertFalse(t.effect(t.KIND, args, live(t.TRAINING_BIT | 1)))
        moved = deepcopy(live(t.TRAINING_BIT))
        moved["wings"][0]["base_handle"] = "0x9f00000041"
        self.assertFalse(t.effect(t.KIND, args, moved))
        with self.assertRaisesRegex(ValueError, "separate frozen air batch"):
            validate_air_training_batch([t.KIND, "air.mission"])

    def test_automatic_mode_must_match_save_but_stop_ignores_dormant_preference(self):
        self.assertEqual(t.project(stock(t.TRAINING_BIT, True), live(t.TRAINING_BIT, automatic=True), ITA),
                         live(t.TRAINING_BIT, automatic=True))
        with self.assertRaisesRegex(ValueError, "mode"):
            t.project(stock(t.TRAINING_BIT), live(t.TRAINING_BIT, automatic=True), ITA)
        self.assertEqual(t.project(stock(0, True), live(0), ITA), live(0))
        self.assertNotIn("until_trained", t.collections({"state": live(0, xp=30000000)}, ITA, RAW)[0]["modes"])
