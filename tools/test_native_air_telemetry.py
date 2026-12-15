from copy import deepcopy
from unittest import TestCase

from native_air_telemetry import SCHEMA, project
from native_information_requests import validate_queries

DATE = 60794197
CAS = {"wing_id": 104, "wing_handle": "0x6800000045", "base_handle": "0xa600000041",
       "availability": "available", "assigned_mission_mask": 2, "region_id": 225,
       "aircraft_count": 61, "mission_active_flag": True, "period_raw": 2,
       "engine_executing_mission_bit": 2, "efficiency_raw": 96647, "effective_aircraft": 59}


def block(row):
    return {"ok": True, "schema": SCHEMA, "country": "ITA", "date_raw": DATE,
            "read_only": True, "wings": [row]}


class NativeAirTelemetryTests(TestCase):
    def test_zero_is_a_real_computed_result_and_not_unknown(self):
        row = {**CAS, "effective_aircraft": 0, "efficiency_raw": 0}
        projected, = project(block(row), "ITA", DATE, expected_wings=[104])
        self.assertEqual(projected["efficiency_percent"], 0)
        self.assertEqual(projected["effective_aircraft"], 0)

    def test_unavailable_rows_never_expose_old_performance_or_foreign_details(self):
        old = {**CAS, "availability": "no_mission", "assigned_mission_mask": 0}
        with self.assertRaisesRegex(ValueError, "stale performance"):
            project(block(old), "ITA", DATE)
        rejected = {"wing_id": 104, "availability": "not_owned_or_missing",
                    "wing_handle": CAS["wing_handle"]}
        with self.assertRaisesRegex(ValueError, "must not expose"):
            project(block(rejected), "ITA", DATE)

    def test_request_and_original_own_roster_must_agree(self):
        raw = block(deepcopy(CAS))
        with self.assertRaisesRegex(ValueError, "frozen player and date"):
            project(raw, "GER", DATE)
        roster = {"units": [{"id": 104, "handle": CAS["wing_handle"], "current": 2, "region": 20}]}
        with self.assertRaisesRegex(ValueError, "captured native wing"):
            project(raw, "ITA", DATE, native_air=roster)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            validate_queries({"ITA": {"air_wings": [104, 104]}}, ["ITA"])
