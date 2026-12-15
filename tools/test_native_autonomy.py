from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from native_autonomy import OPERATION, SCHEMA, _fixed, submit_promotion
from native_game import NativeGame


class AutonomyPromotionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        with patch("native_game.process_creation_time", return_value=7):
            self.game = NativeGame(123, self.path / "requests")
        self.identity = {"date_raw": 60794087, "played_index": 77, "overlord_index": 1}
        self.before = {**self.identity, "current_level": "autonomy_reichsprotectorate",
                       "next_level": "autonomy_satellite", "progress_raw": 495000000,
                       "political_power_raw": 20000000, "source": "before.hoi4"}
        self.q = {**self.before, "kind": "autonomy_promote", "cost_raw": 5000000,
                  "posted": False, "can_execute": True}
        self.quote = {"schema": SCHEMA, "pid": 123, "creation_time": 7, "subject": "SLO", "overlord": "GER",
                      "before": self.before, "receipt": self.q}

    def submit(self):
        return submit_promotion(self.game, self.quote, self.path, self.path, request_id="promote")

    def test_checks_native_and_saved_level_and_exact_cost_without_resending(self):
        after = {**self.before, "current_level": "autonomy_satellite", "next_level": None,
                 "political_power_raw": 15000000, "progress_raw": 450000000, "source": "after.hoi4"}
        write = {"ok": True, "result": {**self.q, "posted": True, "queue_accepted": True}}
        live = {"ok": True, "result": {**after, "kind": "autonomy_promote"}}
        partial = {"ok": True, "result": {**live["result"], "political_power_raw": 15000001}}
        with patch("native_game.process_creation_time", return_value=7), \
                patch("native_game.request", side_effect=[write, live, partial]) as rpc, \
                patch("native_autonomy._witness", side_effect=[self.before, after, after]):
            verified = self.submit()
            self.assertTrue(verified["level_verified"])
            self.assertTrue(verified["pp_cost_verified"])
            self.assertFalse(self.submit()["pp_cost_verified"])
            self.assertEqual(rpc.call_args_list[0].args, (123, OPERATION, "promote 60794087 77 1 "
                "autonomy_reichsprotectorate autonomy_satellite 495000000 20000000 5000000"))
            self.assertEqual(rpc.call_count, 3)

    def test_no_action_when_overlord_or_balance_has_changed(self):
        with patch("native_autonomy._witness", return_value={**self.before, "overlord_index": 16}), \
                patch("native_game.request") as rpc:
            with self.assertRaisesRegex(ValueError, "changed after quote"):
                self.submit()
            rpc.assert_not_called()

    def test_political_and_autonomy_fixed_point_uses_no_float_rounding(self):
        self.assertEqual(_fixed(34.92504), 3492504)
        self.assertEqual(_fixed(3251.38122), 325138122)
        with self.assertRaises(ValueError):
            _fixed(0.000001)


if __name__ == "__main__":
    unittest.main()
