from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from native_country_release import OPERATION, OPTIONS_OPERATION, OPTIONS_SCHEMA, SCHEMA, submit_release
from native_game import NativeGame


class CountryReleaseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        with patch("native_game.process_creation_time", return_value=7):
            self.game = NativeGame(123, self.path / "requests")
        self.identity = {"date_raw": 60794087, "played_index": 1, "released_index": 6}
        self.q = {**self.identity, "kind": "independent_release", "retain_cores": False,
                  "state_ids": [8], "posted": False, "can_execute": True}
        self.quote = {"schema": SCHEMA, "pid": 123, "creation_time": 7, "actor": "GER", "target": "LUX",
                      "receipt": self.q}

    def snapshot(self, owner, *, saved_owner=None, controller=None, extra=False):
        saved_owner = owner if saved_owner is None else saved_owner
        controller = owner if controller is None else controller
        return {**self.identity, "target_owned_states": ([8, 9] if extra else [8]) if owner == "LUX" else [],
                "target_overlords": [],
                "state_ownership": {"8": {"owner": owner, "controller": controller}},
                "saved_ownership": {"8": saved_owner}, "source": "snapshot.hoi4"}

    def submit(self):
        return submit_release(self.game, self.quote, self.path, self.path, request_id="restore")

    def test_only_agreed_land_and_both_independent_observations_confirm(self):
        reply = {"ok": True, "result": {**self.q, "posted": True, "queue_accepted": True}}
        observations = [self.snapshot("GER"), self.snapshot("LUX", saved_owner="GER"),
                        self.snapshot("LUX", extra=True),
                        {**self.snapshot("LUX"), "target_overlords": ["GER"]}, self.snapshot("LUX")]
        with patch("native_game.process_creation_time", return_value=7), \
                patch("native_game.request", return_value=reply) as rpc, \
                patch("native_country_release._snapshot", side_effect=observations):
            self.assertFalse(self.submit()["territory_verified"])
            self.assertFalse(self.submit()["territory_verified"])
            restored = self.submit()
            self.assertTrue(restored["territory_verified"])
            self.assertFalse(restored["independent_status_verified"])
            self.assertTrue(self.submit()["independent_status_verified"])
            rpc.assert_called_once_with(123, OPERATION, "release 60794087 1 6 0 1 8", request_id="restore")

    def test_cannot_release_territory_without_current_control(self):
        with patch("native_country_release._snapshot", return_value=self.snapshot("GER", controller="SLO")), \
                patch("native_game.request") as rpc:
            with self.assertRaisesRegex(ValueError, "witnessed territory and control"):
                self.submit()
            rpc.assert_not_called()

    def test_release_subject_and_retention_must_both_match(self):
        self.quote["schema"] = OPTIONS_SCHEMA
        self.q.update(kind="country_release", puppet=True, retain_cores=True, retained_state_ids=[64])
        before = self.snapshot("GER")
        after = self.snapshot("LUX")
        for snapshot in (before, after):
            snapshot["state_ownership"]["64"] = {"owner": "GER", "controller": "GER"}
            snapshot["saved_ownership"]["64"] = "GER"
        before.update(native_overlord_index=0)
        after.update(native_overlord_index=1, target_overlords=["GER"])
        receipt = {"ok": True, "result": {**self.q, "posted": True, "queue_accepted": True}}
        with patch("native_game.process_creation_time", return_value=7), \
                patch("native_game.request", return_value=receipt) as rpc, \
                patch("native_country_release._snapshot_options",
                      side_effect=[before, {**after, "native_overlord_index": 0}, after]) as snap:
            mismatch = self.submit()
            self.assertTrue(mismatch["territory_verified"])
            self.assertFalse(mismatch["relationship_verified"])
            verified = self.submit()
            self.assertTrue(verified["territory_verified"])
            self.assertTrue(verified["relationship_verified"])
            self.assertEqual(snap.call_args.args[3], [8, 64])
            rpc.assert_called_once_with(123, OPTIONS_OPERATION, "release_options 60794087 1 6 1 1 1 8 1 64",
                                        request_id="restore")

    def test_retained_state_cannot_be_submitted_as_transfer(self):
        self.quote["schema"] = OPTIONS_SCHEMA
        self.q.update(kind="country_release", puppet=False, retain_cores=True, retained_state_ids=[8])
        with patch("native_game.request") as rpc:
            with self.assertRaisesRegex(ValueError, "disjoint"):
                self.submit()
            rpc.assert_not_called()

    def test_tampered_state_list_is_not_submitted(self):
        self.q["state_ids"] = [8, 8]
        with patch("native_game.request") as rpc, patch("native_country_release._snapshot") as snapshot:
            with self.assertRaisesRegex(ValueError, "sorted state list"):
                self.submit()
            rpc.assert_not_called()
            snapshot.assert_not_called()


if __name__ == "__main__":
    unittest.main()
