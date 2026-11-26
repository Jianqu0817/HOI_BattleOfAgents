import unittest

from native_air_superiority import COLLECTION, SCHEMA, project
from native_information import query_bundle, information_brief
from native_information_requests import validate_queries


class AirSuperiorityTests(unittest.TestCase):
    def setUp(self):
        self.date = 60794101
        self.scope = [21, 1]
        self.raw = {"schema": SCHEMA, "country": "ENG", "date_raw": self.date, "regions": [
            {"region_id": 21, "friendly_power_raw": 24699924, "enemy_power_raw": 33600000},
            {"region_id": 1, "friendly_power_raw": 0, "enemy_power_raw": 0}]}

    def test_exact_tooltip_fraction_and_zero_denominator(self):
        contested, empty = project(self.raw, "ENG", self.date, expected_regions=self.scope)
        self.assertEqual(contested["total_power_raw"], 58299924)
        self.assertEqual((contested["friendly_share_raw"], contested["friendly_share_percent"]), (42366, 42.366))
        self.assertIsNone(empty["friendly_share_percent"])
        self.assertEqual(empty["total_power_raw"], 0)

    def test_wrong_country_date_target_and_extra_hidden_fields_are_rejected(self):
        for country, date, scope in [("GER", self.date, self.scope), ("ENG", self.date - 1, self.scope),
                                     ("ENG", self.date, [21])]:
            with self.assertRaises(ValueError):
                project(self.raw, country, date, expected_regions=scope)
        self.raw["regions"][0]["enemy_aircraft"] = [{"country": "GER", "count": 200}]
        with self.assertRaisesRegex(ValueError, "two tooltip aggregates"):
            project(self.raw, "ENG", self.date, expected_regions=self.scope)

    def test_bounded_selection_and_read_only_query(self):
        def accept(regions):
            return validate_queries({"ENG": {"air_regions": regions}}, ["ENG"])
        for invalid in ([21, 21], [True], list(range(1, 18))):
            with self.assertRaises(ValueError):
                accept(invalid)
        self.assertEqual(accept(self.scope), {"ENG": {"air_regions": [21, 1]}})
        rows = project(self.raw, "ENG", self.date)
        source = dict(match_id="local", turn_id=3, country="ENG", date="1939.12.19.14",
                      observation_id="private", date_raw=self.date, information_context={
                          "country": "ENG", "date": "1939.12.19.14", COLLECTION: rows})
        scoped = query_bundle(source, [{"collection": COLLECTION, "ids": [21]}])
        self.assertEqual(scoped["results"][0]["rows"], rows[:1])
        brief = information_brief(source, "decision")
        self.assertEqual(brief["air_superiority"]["rows"][0],
                         {"region_id": 21, "friendly_share_percent": 42.366})
        self.assertNotIn("air_superiority", information_brief(source, "diplomacy"))
