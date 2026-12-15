"""Recording map mode uses the engine's effect, not its submission receipt."""
import unittest
from unittest.mock import Mock

from native_view import MAP_OPERATION, set_map_mode


class MapModeTests(unittest.TestCase):
    def setUp(self):
        self.game = Mock()
        self.before = {"map_mode": "default", "date_raw": 60791051,
                       "country_index": 2, "paused": True, "hud_hidden": False}

    def change(self, *args, **kwargs):
        return set_map_mode(self.game, *(args or ("default", "supply", 60791051, 2)),
                            request_id=kwargs.get("request_id", "map-test"))

    def test_submission_and_independent_mode_readback(self):
        self.game.call.side_effect = [
            {"ok": True, "submitted": True},
            {"ok": True, "state": {**self.before, "map_mode": "supply"}},
        ]
        result = self.change()
        self.assertTrue(result["effect_verified"])
        first, after = self.game.call.call_args_list
        self.assertEqual(first.args, (MAP_OPERATION, "map_mode default supply 60791051 2"))
        self.assertEqual(first.kwargs, {"request_id": "map-test", "allow_pending_replay": False})
        self.assertEqual(after.args, (MAP_OPERATION, "status"))
        self.assertTrue(after.kwargs["request_id"].startswith("map-test.verify."))

    def test_rejects_stale_or_wrong_scene_even_after_engine_ack(self):
        for effect in ({}, {"map_mode": "supply", "date_raw": 1},
                       {"map_mode": "supply", "country_index": 3},
                       {"map_mode": "supply", "paused": False}):
            with self.subTest(effect=effect):
                self.game.call.side_effect = [
                    {"ok": True, "submitted": True}, {"state": {**self.before, **effect}}]
                with self.assertRaisesRegex(RuntimeError, "effect not observed"):
                    self.change()

    def test_rejects_invalid_input_without_posting(self):
        for args in (("default", "scripted", 60791051, 2), ("default", "air", 60791051, True)):
            with self.assertRaises(ValueError):
                self.change(*args)
        with self.assertRaises(ValueError):
            self.change(request_id="too long" * 10)
        self.game.call.assert_not_called()

    def test_transport_failure_keeps_single_submission(self):
        self.game.call.side_effect = RuntimeError("outcome unknown")
        with self.assertRaisesRegex(RuntimeError, "unknown"):
            self.change()
        self.game.call.assert_called_once()
