import json
from pathlib import Path
import unittest

from resource_trade_read_model import build_resource_trade_read_model


ROOT = Path(__file__).resolve().parents[1]


class ResourceTradeReadModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = json.loads(
            (ROOT / "tools/fixtures/resource_trade_19391206_own.json")
            .read_text(encoding="utf-8")
        )

    def test_real_same_save_contract_and_counterparty_totals(self):
        model = build_resource_trade_read_model(
            {"date": self.fixture["source_date"], "countries": self.fixture["countries"]},
            "ITA",
        )
        self.assertEqual(model["date"], "1939.12.6.21")
        self.assertEqual(model["incoming_contracts"]["status"], "partial_from_supplied_export_records")
        self.assertEqual(len(model["incoming_contracts"]["rows"]), 1)
        coal = model["incoming_contracts"]["rows"][0]
        self.assertEqual(coal["exporting_country"], "GER")
        self.assertEqual(coal["partner_country_candidate"], "ITA")
        self.assertEqual(coal["resource_raw"], "coal")
        self.assertEqual(coal["delivered_raw"], 16)
        self.assertEqual(coal["required_cic_raw"], 2)
        self.assertEqual(coal["lended_cic_raw"], 2)
        self.assertEqual(coal["request_raw"], 0)
        self.assertIsNone(coal["convoys_subscriber_raw"])
        self.assertEqual(model["own_resource_totals"]["imported_raw"]["coal"], 16)
        self.assertIn("unit and time basis unresolved", model["field_semantics"]["delivered_raw"])

    def test_singleton_export_and_convoy_values_stay_raw(self):
        model = build_resource_trade_read_model(
            {"date": self.fixture["source_date"], "countries": self.fixture["countries"]},
            "ITA",
        )
        row = model["outgoing_contracts"]["rows"][0]
        self.assertEqual(row["exporting_country"], "ITA")
        self.assertEqual(row["partner_country_candidate"], "D01")
        self.assertEqual(row["resource_raw"], "aluminium")
        self.assertEqual(row["delivered_raw"], 8)
        self.assertEqual(row["required_cic_raw"], 1)
        self.assertEqual(row["lended_cic_raw"], 1)
        self.assertEqual(row["convoys_subscriber_raw"], {"convoys": 2, "total": 2})

    def test_only_contracts_to_requested_country_are_returned(self):
        parsed = {
            "countries": {
                "GER": {"resources": {"export": [
                    {"receiver": "ITA", "country": "ITA", "resource": "coal", "delivered": 16},
                    {"receiver": "SLO", "country": "SLO", "resource": "aluminium", "delivered": 8,
                     "unrelated_foreign_detail": "must_not_escape"},
                ]}},
                "SOV": {"resources": {"export": [
                    {"receiver": "ITA", "country": "ITA", "resource": "tungsten", "delivered": 3},
                    {"receiver": "FRA", "country": "FRA", "resource": "steel", "delivered": 99,
                     "unrelated_foreign_detail": "must_not_escape"},
                ]}},
                "ITA": {"resources": {"imported": {"coal": 16}, "export": []}},
            }
        }
        model = build_resource_trade_read_model(parsed, "ITA")
        json_text = json.dumps(model, ensure_ascii=False)
        self.assertIn('"exporting_country": "GER"', json_text)
        self.assertIn('"exporting_country": "SOV"', json_text)
        self.assertNotIn("SLO", json_text)
        self.assertNotIn("FRA", json_text)
        self.assertNotIn("must_not_escape", json_text)

    def test_missing_and_empty_are_distinct_and_other_country_data_is_ignored(self):
        missing = build_resource_trade_read_model(
            {"countries": {"ITA": {"resources": {}}, "GER": {"resources": {"export": "SECRET"}}}},
            "ITA",
        )
        empty = build_resource_trade_read_model(
            {"countries": {"ITA": {"resources": {"export": {}}}}}, "ITA"
        )
        self.assertEqual(missing["outgoing_contracts"]["status"], "unknown")
        self.assertIsNone(missing["outgoing_contracts"]["rows"])
        self.assertEqual(empty["outgoing_contracts"]["status"], "observed")
        self.assertEqual(empty["outgoing_contracts"]["rows"], [])
        self.assertNotIn("SECRET", json.dumps(missing))
        with self.assertRaises(ValueError):
            build_resource_trade_read_model({"countries": {}}, "ITA")


if __name__ == "__main__":
    unittest.main()
