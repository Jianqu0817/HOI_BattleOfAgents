import unittest
from copy import deepcopy

import native_air_army_attachment as attachment


class AirArmyAttachmentTest(unittest.TestCase):
    wing = "0x500000045"
    base = "0x100000041"
    army = "0x600000035"
    other = "0x700000035"

    def original(self):
        return dict(ok=True, operation=attachment.OPERATION, scope=attachment.SCOPE, country="ITA",
                    date_raw=123, paused=True, played=True,
                    wings=[dict(wing_handle=self.wing, base_handle=self.base, destination_handle="0x0",
                                army_handle="0x0", aircraft_count=80)],
                    armies=[dict(army_handle=self.army, theatre_handle="0x100000043", division_count=2, wing_handles=[]),
                            dict(army_handle=self.other, theatre_handle="0x100000043", division_count=1, wing_handles=[])])

    def attached(self, original):
        current = deepcopy(original)
        current["wings"][0]["army_handle"] = self.army
        current["armies"][0]["wing_handles"] = [self.wing]
        return current

    def test_attach_then_detach_requires_exact_both_directions(self):
        original = self.original()
        attach = attachment.bind(attachment.ATTACH, dict(wing_handle=self.wing, army_handle=self.army),
                                 {"state": original}, "ITA", 123)
        self.assertEqual(attachment.payload(attachment.ATTACH, "ITA", attach, build=True),
                         (attachment.OPERATION, f"buildAttach ITA 123 {self.wing} {self.base} {self.army}"))
        current = self.attached(original)
        self.assertTrue(attachment.effect(attachment.ATTACH, attach, current))
        current["date_raw"] = 124
        self.assertTrue(attachment.effect(attachment.ATTACH, attach, current, after_clock=True))
        detach = attachment.bind(attachment.DETACH, dict(wing_handle=self.wing), {"state": current}, "ITA", 124)
        self.assertEqual(attachment.payload(attachment.DETACH, "ITA", detach),
                         (attachment.OPERATION, f"postDetach ITA 124 {self.wing} {self.base} {self.army}"))
        current["wings"][0]["army_handle"] = "0x0"
        with self.assertRaisesRegex(ValueError, "backlink"):
            attachment.effect(attachment.DETACH, detach, current)
        current["armies"][0]["wing_handles"] = []
        self.assertTrue(attachment.effect(attachment.DETACH, detach, current))

    def test_no_automatic_reassignment_or_mid_transfer_attachment(self):
        original = self.original()
        with self.assertRaisesRegex(ValueError, "unattached"):
            attachment.bind(attachment.ATTACH, dict(wing_handle=self.wing, army_handle=self.other),
                            {"state": self.attached(original)}, "ITA", 123)
        original["wings"][0]["destination_handle"] = "0x200000041"
        with self.assertRaisesRegex(ValueError, "stationed"):
            attachment.bind(attachment.ATTACH, dict(wing_handle=self.wing, army_handle=self.army),
                            {"state": original}, "ITA", 123)

    def test_queries_explain_candidate_status_without_claiming_can(self):
        raw = self.original()
        raw["wings"][0]["destination_handle"] = "0x200000041"
        catalog = {"wings": [dict(raw["wings"][0], name="第6航空队", definition="fighter", base_state=115)],
                   "armies": [dict(row, name="普通军团") for row in raw["armies"]]}
        result = attachment.collections({"state": raw, "catalog": catalog}, "ITA", 123)
        self.assertEqual(result[attachment.WING_COLLECTION][0]["selection"], "in_transit")
        self.assertTrue(result[attachment.ARMY_COLLECTION][0]["nonempty_target"])
        status = dict(operation=attachment.OPERATION, ok=True, ready=True, abi_ready=True,
                      normal_command_queue=True, air_army_attach=True, air_army_detach=True,
                      live_validated=False, experimental=True)
        self.assertTrue(attachment.abi_ready(status))
        self.assertFalse(attachment.ready(status))


if __name__ == "__main__":
    unittest.main()
