from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import native_doctrine_actions as d

RAW_DATE = 60794246
DATE = "1939.12.25.15"
ROM = "ROM"
ENG = "ENG"


def track(key, sub=None, *, rewards=0, mastery=0):
    return dict(track_key=key, sub_doctrine=sub, rewards=rewards, mastery_raw=mastery,
                mastery_bank_raw=0, daily_mastery_raw=0)


def folder(name, grand=None, tracks=()):
    return dict(folder=name, grand_doctrine=grand, tracks=list(tracks))


def snapshot(tag, xp, folders, choices=()):
    return dict(operation=d.OPERATION, ok=True, played=True, paused=True, country=tag, date_raw=RAW_DATE,
                xp_q15=list(xp), folders=list(folders), choices=list(choices))


def options(kind, folder, track, key, slot, pool, xp, cost=60):
    return dict(kind=kind, folder=folder, track_key=track, doctrine_key=key, track_index=slot,
                xp_type=pool, before_xp_q15=xp, cost_xp=cost)


def modify_save(raw, *, player=None):
    settings = d._native_settings(raw)
    source = []
    for label, row in settings["folders"].items():
        f = {"folder": label, "tracks": []}
        if row["grand_doctrine"]:
            f["grand_doctrine"] = row["grand_doctrine"]
        for t in row["tracks"]:
            f["tracks"].append({"sub_doctrine": t["sub_doctrine"], "rewards": t["rewards"],
                                "mastery": t["mastery_raw"] / 100000,
                                "mastery_bank": t["mastery_bank_raw"] / 100000,
                                "daily_mastery": t["daily_mastery_raw"] / 100000})
        source.append(f)
    tag = raw["country"]
    xp = {key: round(value / d.XP_SCALE, 5) for key, value in zip(d.XP_FIELDS, raw["xp_q15"]) if value}
    return {"player": player or tag, "date": DATE, "countries": {tag: {"experience_status": xp}},
            "doctrine": {"countries": {"__items__": [{"country": tag, "folder": source}]}}}


class DoctrineActionsTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.xp = [3049141, 1396189, 3223678]
        self.scale = d.XP_SCALE
        self.land = folder("land", "grand_battleplan", [track("infantry", "defensive_postures", mastery=2640271)])
        self.blank = folder("special_forces")
        self.special = folder("special_forces", "special_forces_quantity", [
            track("special_forces_first"), track("special_forces_second")])

    def block(self, raw, *, player=None):
        capture = modify_save(raw, player=player)
        d.project(capture, raw, raw["country"])
        ref = d.write_evidence(capture, raw["country"], RAW_DATE, self.root / "frozen.json")
        status = dict(ok=True, operation=d.OPERATION, ready=True, normal_command_queue=True,
                      grand_unlock=True, sub_unlock=True, empty_slot_only=True, xp_q15_scale=self.scale)
        return {"state": raw, "capabilities": status, "private_evidence": ref}

    def test_grand_exact_offer_native_receipt_and_independent_normal_save(self):
        quote = options("grand", "special_forces", "-", "special_forces_quantity", -1, 1, self.xp[0])
        before = snapshot(ROM, self.xp, [self.land, self.blank], [quote])
        block = self.block(before, player=ENG)
        args = d.bind(d.GRAND, {"doctrine_key": "special_forces_quantity"}, block, ROM, RAW_DATE)
        expected_wire = f"build ROM {RAW_DATE} grand special_forces - special_forces_quantity {self.xp[0]} 60"
        self.assertEqual((d.OPERATION, expected_wire), d.payload(ROM, d.GRAND, args, build=True))
        expected = dict(quote, ok=True, operation=d.OPERATION, country=ROM, date_raw=RAW_DATE,
                        constructed_verified=True, can_execute=True, probe_snapshot_unchanged=True,
                        posted=False, queue_accepted=False, effect_verified=False)
        self.assertTrue(d.matches_receipt(d.GRAND, args, expected, posted=False))
        self.assertFalse(d.matches_receipt(d.GRAND, args, dict(expected, cost_xp=61), posted=False))
        xp = self.xp.copy()
        xp[0] -= 60 * self.scale
        after = snapshot(ROM, xp, [self.land, self.special])
        proof = d.saved_checks(d.GRAND, args, modify_save(after), observed=after)
        self.assertTrue(proof["verified"])
        self.assertEqual(("army_experience", 60), (proof["xp_type"], proof["cost_xp"]))
        self.assertFalse(d.saved_checks(d.GRAND, args, modify_save(after, player=ENG), observed=after)["verified"])
        changed = deepcopy(after)
        changed["xp_q15"][1] += 1
        self.assertFalse(d.effect(d.GRAND, args, changed))

    def test_sub_exact_slot_only_and_retention_with_natural_mastery(self):
        choice = options("sub", "special_forces", "special_forces_first", "paratroopers_1", 0, 3, self.xp[2])
        before = snapshot(ENG, self.xp, [self.land, self.special], [choice])
        block = self.block(before)
        target = {"folder": "special_forces", "track_key": "special_forces_first", "doctrine_key": "paratroopers_1"}
        args = d.bind(d.SUB, target, block, ENG, RAW_DATE)
        self.assertEqual({("doctrine.portfolio", None), ("air_experience", None)}, set(d.resources(d.SUB, args)))
        with self.assertRaisesRegex(ValueError, "exact offered"):
            d.bind(d.SUB, {**target, "track_key": "special_forces_second"}, block, ENG, RAW_DATE)
        after_special = deepcopy(self.special)
        after_special["tracks"][0] = track("special_forces_first", "paratroopers_1", mastery=200)
        xp = self.xp.copy()
        xp[2] -= 60 * self.scale
        after = snapshot(ENG, xp, [self.land, after_special])
        proof = d.saved_checks(d.SUB, args, modify_save(after), observed=after)
        self.assertTrue(proof["verified"])
        witness = d.retention_target(d.SUB, args, after)
        later = deepcopy(after)
        later["date_raw"] += 1
        later["xp_q15"][2] += 1
        later["folders"][1]["tracks"][0]["mastery_raw"] += 100
        self.assertTrue(d.effect(d.SUB, args, later, after_clock=True, verified_target=witness))
        self.assertFalse(d.effect(d.SUB, args, later, after_clock=True,
                                  verified_target=dict(witness, track_key="special_forces_second")))
        tampered = deepcopy(after)
        tampered["folders"][1]["tracks"][1]["mastery_raw"] += 1
        self.assertFalse(d.effect(d.SUB, args, tampered))

    def test_rejects_unowned_or_occupied_slot_and_unproved_complete_save(self):
        choice = options("sub", "land", "infantry", "great_war_infantry", 0, 1, self.xp[0])
        bad = snapshot(ENG, self.xp, [self.land], [choice])
        with self.assertRaisesRegex(ValueError, "vacant active track"):
            d.state(bad, ENG)
        before = snapshot(ENG, self.xp, [self.land, self.blank])
        with self.assertRaisesRegex(ValueError, "current paused own"):
            d.state(before, ROM)
        parsed = modify_save(before)
        parsed["doctrine"]["countries"]["__items__"].clear()
        with self.assertRaisesRegex(ValueError, "matching save lacks"):
            d.project(parsed, before, ENG)
