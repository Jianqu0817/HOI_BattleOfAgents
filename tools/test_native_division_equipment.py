from copy import deepcopy
import unittest

from native_division_equipment import COLLECTION, SCHEMA, project
from native_information import information_brief, query_bundle


class DivisionEquipmentTests(unittest.TestCase):
    date = 60794101

    def setUp(self):
        self.save = {"units": {"division": {"id": {"id": 81, "type": 51}, "logical_country": "ENG",
            "equipment": {"equipment": [
                {"id": {"id": 1369, "type": 70}, "amount": 850},
                {"id": {"id": 5477, "type": 70}, "amount": 54},
                {"id": {"id": 1370, "type": 70}, "amount": 29},
            ]}}}}
        self.raw = {"schema": SCHEMA, "country": "ENG", "date_raw": self.date, "units": [
            {"unit_id": 81, "unit_handle": "0x5100000033", "template_handle": "0x600000034", "required": [
                {"archetype": "infantry_equipment", "required_raw": 91000000},
                {"archetype": "support_equipment", "required_raw": 3000000},
                {"archetype": "artillery_equipment", "required_raw": 1200000}
            ], "on_hand": [
                {"archetype": "infantry_equipment", "model_handle": "0x55900000046", "on_hand_raw": 85000000},
                {"archetype": "infantry_equipment", "model_handle": "0x156500000046", "on_hand_raw": 5400000},
                {"archetype": "support_equipment", "model_handle": "0x55a00000046", "on_hand_raw": 2900000},
            ]},
            {"unit_id": 1500}
        ]}

    def test_matches_normal_inventory_by_model_then_groups_by_required_archetype(self):
        own, unknown = project(self.raw, "ENG", self.date, self.save, {81}, expected_ids=[81, 1500])
        self.assertEqual(own["availability"], "available")
        rows = {r["archetype"]: r for r in own["equipment"]}
        self.assertEqual((rows["infantry_equipment"]["on_hand"], rows["infantry_equipment"]["missing"]), (904, 6))
        self.assertEqual((rows["artillery_equipment"]["on_hand"], rows["artillery_equipment"]["missing"]), (0, 12))
        self.assertEqual(rows["support_equipment"]["missing"], 1)
        self.assertIsNone(unknown["equipment"])

    def test_same_native_and_saved_army_alias_is_accepted_not_substituted(self):
        self.raw["units"][0]["unit_handle"] = "0x5100001269"
        with self.assertRaisesRegex(ValueError, "exact unit"):
            project(self.raw, "ENG", self.date, self.save, {81})
        self.save["units"]["division"]["id"]["type"] = 4713
        self.assertEqual(project(self.raw, "ENG", self.date, self.save, {81})[0]["availability"], "available")

    def test_stale_inventory_and_foreign_logical_owner_never_become_facts(self):
        self.raw["units"][0]["on_hand"][1]["on_hand_raw"] -= 100000
        self.assertEqual(project(self.raw, "ENG", self.date, self.save, {81})[0]["availability"],
                         "saved_on_hand_unverified")
        self.save["units"]["division"]["logical_country"] = "GER"
        self.assertIsNone(project(self.raw, "ENG", self.date, self.save, {81})[0]["equipment"])
        with self.assertRaises(ValueError):
            project(self.raw, "GER", self.date, self.save, {81})
        with self.assertRaises(ValueError):
            project(self.raw, "ENG", self.date, self.save, {81}, expected_ids=[1500, 81])

    def test_frozen_query_and_projected_shortage_preview_are_per_division(self):
        rows = project(deepcopy(self.raw), "ENG", self.date, self.save, {81})
        source = dict(match_id="local", turn_id=3, country="ENG", date="1939.12.19.14",
                      observation_id="private", date_raw=self.date, information_context={
                          "country": "ENG", "date": "1939.12.19.14", COLLECTION: rows})
        result = query_bundle(source, [{"collection": COLLECTION, "ids": [81]}])
        self.assertEqual(result["results"][0]["rows"], rows[:1])
        summary = information_brief(source)["division_equipment"]
        self.assertEqual((summary["requested_divisions"], summary["available_divisions"]), (2, 1))
        self.assertEqual(summary["shortage_preview"][0]["unit_id"], 81)
