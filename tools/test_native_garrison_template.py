import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

from native_game import NativeGame
from native_garrison_template import OPERATION, SCHEMA, _witness, submit_template


class GarrisonTemplateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        with patch("native_game.process_creation_time", return_value=7):
            self.game = NativeGame(123, self.path / "requests")
        self.identity = {"date_raw": 60794087, "played_index": 1, "occupied_index": 6, "state_id": 8}
        self.handle = {"type": 52, "id": 528}
        self.parent = {"type": 52, "id": 860}
        self.global_template = {"type": 52, "id": 899}
        self.before = {**self.identity, "state_ids": [8], "current_template": self.handle,
                       "parent_templates": [self.global_template, self.parent], "source": "before.hoi4"}
        self.after = {**self.before, "current_template": None, "source": "after.hoi4"}
        self.q = {**self.identity, "kind": "garrison_template", "current_template": self.handle,
                  "template": None, "can_execute": True, "posted": False, "queue_accepted": False}
        self.quote = {"schema": SCHEMA, "pid": 123, "creation_time": 7, "actor": "GER",
                      "target": "LUX", "before": self.before, "receipt": self.q}

    def test_three_level_witness_keeps_foreign_state_overrides_out_of_scope(self):
        data = {"division_template_id": self.global_template, "occupation": {"LUX": {
            "states": {"__items__": [8]}, "division_template_id": self.parent,
            "garrison_template_by_state": {"8": self.handle, "99": self.global_template}}}}
        with patch("native_garrison_template.occupation_save",
                   return_value=(self.identity, 6, "before.hoi4", data)):
            self.assertEqual(_witness(self.game, "GER", "LUX", 8, self.path, self.path), self.before)
            with self.assertRaisesRegex(ValueError, "not an active member"):
                _witness(self.game, "GER", "LUX", 99, self.path, self.path)

    def test_clear_requires_explicit_native_and_saved_absence_without_affecting_parents(self):
        post = {"ok": True, "result": {**self.q, "posted": True, "queue_accepted": True}}
        live = {"ok": True, "result": {**self.q, "current_template": None}}
        no_result = {"ok": True, "result": {key: value for key, value in live["result"].items()
                                            if key != "current_template"}}
        with patch("native_game.process_creation_time", return_value=7), \
                patch("native_game.request", side_effect=[post, live, no_result, live]) as rpc, \
                patch("native_garrison_template._witness", side_effect=[self.before, self.after, self.after,
                       {**self.after, "parent_templates": [self.global_template, self.handle]}]):
            def submit():
                return submit_template(self.game, self.quote, self.path, self.path, request_id="clear")
            self.assertTrue(submit()["effect_verified"])
            self.assertFalse(submit()["effect_verified"])
            self.assertFalse(submit()["effect_verified"])
            self.assertEqual(rpc.call_args_list[0].args,
                             (123, OPERATION, "set_template 60794087 1 6 8 0 0 52 528"))
            self.assertEqual(rpc.call_count, 4)

    def test_quote_state_identity_must_match_receipt(self):
        changed = {**self.quote, "receipt": {**self.q, "state_id": 86}}
        with patch("native_game.request") as rpc:
            with self.assertRaisesRegex(ValueError, "matching template quote"):
                submit_template(self.game, changed, self.path, self.path, request_id="unmatched")
            rpc.assert_not_called()


if __name__ == "__main__":
    unittest.main()
