import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from native_game import NativeGame
from native_occupation_policy import (OPERATION, PRIORITY_OPERATION, PRIORITY_SCHEMA, SCHEMA,
                                      STATE_OPERATION, submit_policy, submit_priority)


class OccupationPolicyTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name)
        with patch("native_game.process_creation_time", return_value=7):
            self.game = NativeGame(123, self.path / "requests")
        self.before = {"date_raw": 60794087, "played_index": 1, "occupied_index": 6,
                       "current_explicit_law": None, "state_ids": [8], "source": "old.hoi4"}
        self.read = {k: self.before[k] for k in ("date_raw", "played_index", "occupied_index",
                                                 "current_explicit_law")}
        self.read.update(kind="occupied_country_law", active_states=1)
        self.law = "local_police_force_garrison"
        self.q = {**self.read, "can_execute": True, "law": self.law,
                  "posted": False, "queue_accepted": False}
        self.quote = {"schema": SCHEMA, "pid": 123, "creation_time": 7,
                      "actor": "GER", "target": "LUX", "before": self.before, "receipt": self.q}
        self.wire = f"set 60794087 1 6 {self.law} -"

    def submit(self):
        return submit_policy(self.game, self.quote, self.path, self.path, request_id="policy")

    def test_native_acceptance_requires_independent_matching_save(self):
        response = {"ok": True, "result": {**self.q, "posted": True, "queue_accepted": True}}
        native = {"ok": True, "result": {**self.read, "current_explicit_law": self.law}}
        def request(pid, operation, payload, *, request_id):
            return response if payload.startswith("set ") else native
        with patch("native_game.process_creation_time", return_value=7), \
                patch("native_game.request", side_effect=request) as rpc, \
                patch("native_occupation_policy._witness", side_effect=[
                    self.before, self.before, {**self.before, "current_explicit_law": self.law}]):
            self.assertFalse(self.submit()["effect_verified"])
            self.assertTrue(self.submit()["effect_verified"])
            writes = [call for call in rpc.call_args_list if call.args[2].startswith("set ")]
            self.assertEqual(len(writes), 1)
            self.assertEqual(writes[0].args, (123, OPERATION, self.wire))

    def test_same_law_with_changed_occupied_state_is_stale(self):
        with patch("native_occupation_policy._witness", return_value={**self.before, "state_ids": [8, 12]}), \
                patch("native_game.request") as rpc:
            with self.assertRaisesRegex(ValueError, "changed since"):
                self.submit()
            rpc.assert_not_called()

    def test_pending_mutation_is_never_resent(self):
        journal = self.game.journal
        journal.mkdir(parents=True)
        (journal / "policy.json").write_text(json.dumps({"status": "pending", "intent": {
            "pid": 123, "creation_time": 7, "operation": OPERATION, "payload": self.wire,
            "request_id": "policy"}}), encoding="utf-8")
        with patch("native_game.request") as rpc, patch("native_occupation_policy._witness") as witness:
            with self.assertRaisesRegex(RuntimeError, "no automatic repost"):
                self.submit()
            witness.assert_not_called()
            rpc.assert_not_called()


class StatePolicyTests(unittest.TestCase):
    def test_clear_checks_exact_state_and_preserves_country_policy(self):
        with tempfile.TemporaryDirectory() as d, patch("native_game.process_creation_time", return_value=7):
            path = Path(d)
            game = NativeGame(123, path / "requests")
            identity = {"date_raw": 60794087, "played_index": 1, "occupied_index": 6, "state_id": 8}
            law, default = "local_police_force_garrison", "foreign_civilian_oversight"
            before = {**identity, "current_explicit_law": law, "country_explicit_law": default,
                      "state_ids": [8], "source": "before.hoi4"}
            after = {**before, "current_explicit_law": None, "source": "after.hoi4"}
            q = {**identity, "kind": "occupied_state_override", "active_states": 1,
                 "current_explicit_law": law, "law": None, "can_execute": True, "posted": False}
            sealed = {"schema": SCHEMA, "actor": "GER", "target": "LUX", "pid": 123, "creation_time": 7,
                      "before": before, "receipt": q}
            post = {"ok": True, "result": {**q, "posted": True, "queue_accepted": True}}
            read = {"ok": True, "result": {**q, "current_explicit_law": None}}
            with patch("native_occupation_policy._witness", side_effect=[before, after,
                           {**after, "country_explicit_law": law}]), \
                    patch("native_game.request", side_effect=[post, read, read]) as rpc:
                result = submit_policy(game, sealed, path, path, request_id="clear")
                self.assertTrue(result["effect_verified"])
                recovered = submit_policy(game, sealed, path, path, request_id="clear")
                self.assertFalse(recovered["effect_verified"])
                self.assertEqual(rpc.call_args_list[0].args,
                                 (123, STATE_OPERATION, "set_state 60794087 1 6 8 - " + law))
                self.assertEqual(rpc.call_count, 3)


class GarrisonPriorityTests(unittest.TestCase):
    def test_priority_read_back_distinguishes_missing_saved_value(self):
        with tempfile.TemporaryDirectory() as d, patch("native_game.process_creation_time", return_value=7):
            path = Path(d)
            game = NativeGame(123, path / "requests")
            identity = {"date_raw": 60794087, "played_index": 1}
            before = {**identity, "saved_priority": 2, "source": "before.hoi4"}
            after = {**identity, "saved_priority": None, "source": "after.hoi4"}
            native = {**identity, "kind": "garrison_priority", "current_priority": 2}
            q = {**native, "priority": 1, "can_execute": True, "posted": False, "queue_accepted": False}
            sealed = {"schema": PRIORITY_SCHEMA, "actor": "GER", "pid": 123, "creation_time": 7,
                      "before": before, "receipt": q}
            replies = [{"ok": True, "result": {**q, "posted": True, "queue_accepted": True}},
                       {"ok": True, "result": {**native, "current_priority": 1}}]
            with patch("native_occupation_policy._priority_witness", side_effect=[before, after]), \
                    patch("native_game.request", side_effect=replies) as rpc:
                result = submit_priority(game, sealed, path, path, request_id="priority")
                self.assertTrue(result["effect_verified"])
                self.assertIsNone(result["save_verification"])
                self.assertEqual(rpc.call_args_list[0].args, (123, PRIORITY_OPERATION, "set_priority 60794087 1 1 2"))


if __name__ == "__main__":
    unittest.main()
