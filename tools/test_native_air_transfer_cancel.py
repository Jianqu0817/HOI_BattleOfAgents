import unittest
from copy import deepcopy

import native_air_transfer_cancel as cancel
from show_context import native_date_hours


class CancelTransferTests(unittest.TestCase):
    date = "1939.12.7.21"
    wing = "0x6900000045"
    origin = "0x9a00000041"
    target = "0x9c00000041"

    def original(self):
        row = dict(wing_handle=self.wing, base_handle=self.origin, destination_handle=self.target,
                   army_attached=False, cancellation_pending=False, aircraft_count=80, transfer_progress_raw=6600)
        return dict(ok=True, operation=cancel.OPERATION, scope=cancel.SCOPE, country="ITA", date_raw=native_date_hours(self.date),
                    paused=True, played=True, wings=[row])

    def save(self, *, pending=None, date=None):
        wing = dict(id={"id": 105, "type": 69}, count=80, name="第5航空队")
        if pending is not None:
            wing.update(transferring_to=115, transfer_progress=6.6, transfer_cancelled=pending)
        return {"player": "ITA", "date": date or self.date, "strategic_air": {
            "air_base": [{"id": {"id": 154, "type": 65}, "state": 2},
                         {"id": {"id": 156, "type": 65}, "state": 115}],
            "ITA": {"air_wing_pool": {"air_base": {"id": 154, "type": 65}, "definition": "fighter", "air_wings": wing}},
        }}

    def test_stock_pending_is_not_completion_and_cancel_stays_at_source(self):
        before = self.original()
        args = cancel.bind({"wing_handle": self.wing}, {"state": before}, "ITA", before["date_raw"])
        self.assertIn("buildCancel ITA", cancel.payload("ITA", args, build=True)[1])
        self.assertFalse(cancel.effect(args, before))

        pending = deepcopy(before)
        pending["wings"][0]["cancellation_pending"] = True
        witness = cancel.saved_checks(args, self.save(pending=True), pending)
        self.assertEqual(witness["stage"], cancel.PENDING)
        self.assertTrue(witness["verified"])
        self.assertFalse(witness["cancelled_at_source"])

        settled = deepcopy(before)
        settled["date_raw"] += 1
        settled["wings"][0].update(destination_handle="0x0", transfer_progress_raw=0)
        terminal_save = {**self.save(date="1939.12.7.22"), "player": "GER"}
        witness = cancel.saved_checks(args, terminal_save, settled, after_clock=True)
        self.assertTrue(witness["cancelled_at_source"])
        settled["wings"][0]["base_handle"] = self.target
        self.assertFalse(cancel.effect(args, settled, after_clock=True))

    def test_attached_or_already_cancelling_is_refused(self):
        for guard in ("army_attached", "cancellation_pending"):
            before = self.original()
            before["wings"][0][guard] = True
            with self.assertRaisesRegex(ValueError, "ordinary unattached"):
                cancel.bind({"wing_handle": self.wing}, {"state": before}, "ITA", before["date_raw"])

    def test_matching_save_projection_exposes_current_source_and_destination(self):
        before = self.original()
        catalogue = cancel.project(self.save(pending=False), before, "ITA")
        self.assertEqual([(row["source_state"], row["destination_state"], row["selection"]) for row in catalogue],
                         [(2, 115, "in_transit")])
        with self.assertRaisesRegex(ValueError, "disagree"):
            cancel.project(self.save(pending=True), before, "ITA")


if __name__ == "__main__":
    unittest.main()
