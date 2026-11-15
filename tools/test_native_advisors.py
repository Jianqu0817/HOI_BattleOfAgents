import unittest
from unittest.mock import patch
from native_advisors import NativeAdvisors, OPERATION, OPERATION_V2, OPERATION_V3, OPERATION_V4, OPERATION_V5, OPERATION_V6, saved_roles


class FakeGame:
    def __init__(self): self.calls = []
    def call(self, operation, payload, *, request_id):
        self.calls.append((operation, payload, request_id))
        return {"payload": payload}


class NativeAdvisorsTests(unittest.TestCase):
    def setUp(self): self.game = FakeGame(); self.api = NativeAdvisors(self.game)

    def test_build_default_and_explicit_post(self):
        args = ("GER", 1234, "old_chief", "new_chief", 20000000, 7000000, 15000000, 5000000)
        self.api.appoint(*args, request_id="build")
        self.assertEqual(self.game.calls[-1], (OPERATION, "appoint_build GER 1234 old_chief new_chief 20000000 7000000 15000000 5000000", "build"))
        self.api.appoint(*args, request_id="post", post=True)
        self.assertTrue(self.game.calls[-1][1].startswith("appoint_post "))

    def test_empty_slot_quote_and_read(self):
        self.api.inspect("ITA", request_id="read")
        self.assertEqual(self.game.calls[-1][1], "list ITA")
        self.api.quote("ITA", "-", "new_chief", request_id="quote")
        self.assertEqual(self.game.calls[-1][1], "quote ITA - new_chief")

    def test_v2_uses_its_frozen_operation(self):
        NativeAdvisors(self.game, operation=OPERATION_V2).inspect("ITA", request_id="v2")
        self.assertEqual(self.game.calls[-1][0], OPERATION_V2)
        with self.assertRaises(ValueError): NativeAdvisors(self.game, operation="unknown")

    def test_v3_total_quote_and_remove(self):
        api = NativeAdvisors(self.game, operation=OPERATION_V3)
        api.inspect("FRA", role="political_advisor", request_id="read")
        self.assertEqual(self.game.calls[-1][1], "list FRA political_advisor")
        api.quote("FRA", "old", "-", role="political_advisor", request_id="q")
        self.assertEqual(self.game.calls[-1][1], "quote FRA political_advisor old -")
        api.change("FRA", "political_advisor", 1234, "old,other", "old", "-", 20000000, 7000000, 1000000, 0, request_id="b")
        self.assertEqual(self.game.calls[-1][1], "change_build FRA political_advisor 1234 old,other old - 20000000 7000000 1000000 0")
        with self.assertRaises(ValueError):
            api.change("FRA", "political_advisor", 1234, "other,old", "old", "-", 20000000, 7000000, 1000000, 0, request_id="b")
        with self.assertRaises(ValueError): api.appoint("GER", 1234, "old", "new", 1, 1, 0, 0, request_id="b")

    def test_invalid_values_never_call(self):
        args = ["GER", 1234, "old_chief", "new_chief", 20000000, 7000000, 15000000, 5000000]
        for index, bad in ((0, "USA"), (1, True), (1, 0), (2, "a b"), (3, "-"), (4, -1), (5, 1.0), (6, 2**63)):
            values = args.copy(); values[index] = bad
            with self.assertRaises(ValueError): self.api.appoint(*values, request_id="test")
        with self.assertRaises(ValueError): self.api.appoint(*args, request_id="test", post=1)
        with self.assertRaises(ValueError): self.api.inspect("GER", request_id="bad\nrequest")
        self.assertEqual(self.game.calls, [])

    def test_v4_requires_allocation_context_without_changing_v3(self):
        api = NativeAdvisors(self.game, operation=OPERATION_V4)
        api.inspect("ITA", request_id="read4")
        self.assertEqual(self.game.calls[-1][0], OPERATION_V4)
        args = ("ITA", "army_chief", 1234, "old", "old", "new", 20000000, 7000000, 5000000, 0)
        context = "20000000,0,0,0,1000000,0,1000000,6000000,1000000"
        api.change(*args, cp_context=context, request_id="b4")
        self.assertTrue(self.game.calls[-1][1].endswith(" 0 " + context))
        for bad in (None, "1,2", context + " x", "20000000,0,2,0,1000000,0,1000000,6000000,1000000"):
            with self.assertRaises(ValueError): api.change(*args, cp_context=bad, request_id="bad4")
        with self.assertRaises(ValueError):
            NativeAdvisors(self.game, operation=OPERATION_V3).change(*args, cp_context=context, request_id="bad3")

    def test_v5_preserves_negative_reservation(self):
        context = "7200000,-8000000,0,0,-1000000,1,-1000000,14200000,-8000000"
        api = NativeAdvisors(self.game, operation=OPERATION_V5)
        api.change("ITA", "army_chief", 1234, "old", "old", "new", 20000000, 15200000, 5000000, 0,
                   cp_context=context, request_id="v5")
        self.assertEqual(self.game.calls[-1][0], OPERATION_V5)
        self.assertTrue(self.game.calls[-1][1].endswith(context))
        NativeAdvisors(self.game, operation=OPERATION_V6).change("FRA", "political_advisor", 1234, "old", "old", "new", 20000000, 15200000, 5000000, 0, cp_context=context, request_id="v6")
        self.assertEqual(self.game.calls[-1][0], OPERATION_V6)

    def test_saved_reader_reuses_own_country_systems(self):
        parsed = {"date": "1936.1.1.12", "countries": {"GER": {"characters": {"character_status": {
            "character": {"id": 7, "type": 53}, "advisor": True}}}}}
        with patch("parse_save.load_save", return_value=parsed) as loader:
            result = saved_roles("own.hoi4", "GER")
        loader.assert_called_once_with("own.hoi4", ["GER"], country_systems=True)
        self.assertEqual(result["character_roles"][0]["saved_handle"], {"id": 7, "type": 53})
        self.assertEqual(result["availability"], "saved_records_not_native_candidates")


if __name__ == "__main__": unittest.main()
