from copy import deepcopy
import unittest

import native_province_construction as d

DATE = 60794206
DAY = "1939.12.23.23"
FORT = 22404


def line(identity, position, amount, building=FORT, province=6103):
    return dict(handle=f"0x{(identity << 32) | 59:x}", id=identity, type=59,
                kind="building_construction", priority=position, amount_raw=amount,
                reference=dict(location_kind="province", location_id=province,
                               building_type_id=building, slot_id=0))


def native(*lines):
    return dict(ok=True, operation=d.OPERATION, country="ENG", date_raw=DATE, paused=True, played=True,
                mixed=dict(ok=True, targets_complete=True, snapshot=dict(country="ENG", paused=True, played=True,
                    date_raw=DATE, lines=list(lines), queue_count=len(lines))),
                railway=dict(ok=True, country="ENG", date_raw=DATE, paused=True,
                             railway_targets_complete=True, railways=[], queue_count=len(lines)))


def save(*lines, target=None):
    rows = [
        dict(id=dict(id=row["id"], type=row["type"]), priority=row["priority"], amount=row["amount_raw"],
             building=dict(template=d.STOCK_TEMPLATES[row["reference"]["building_type_id"]],
                           location=row["reference"]["location_id"]),
             created_date=DAY, cost=500, produced=0)
        for row in lines
    ]
    buildings = {"bunker": target} if target is not None else {}
    return dict(player="ENG", date=DAY, countries={"ENG": {"production": dict(general_lines=dict(building=rows))}},
                provinces={"6103": dict(buildings=buildings)})


class ProvinceConstructionTests(unittest.TestCase):
    def setUp(self):
        self.other = line(90, 0, 2, 22405, 9458)
        self.one = line(99, 1, 1)
        self.two = line(99, 1, 2)

    def effect(self, quote, left, right, before, after):
        return d.verify_effect(quote, native(*left), native(*right), before, after, expected_date=DAY)

    def test_append_increase_remove_cancel(self):
        a = [self.other]
        b = a + [self.one]
        c = a + [self.two]
        marker = {"level": 0, "partial_health": 0, "healthy_levels": 0}
        a_save = save(*a)
        b_save = save(*b, target=marker)
        c_save = save(*c, target=marker)
        steps = [
            (d.quote_enqueue(native(*a), 6103, FORT), a, b, a_save, b_save, "appended"),
            (d.quote_enqueue(native(*b), 6103, FORT), b, c, b_save, c_save, "increased"),
            (d.quote_remove(native(*c), self.two["handle"], amount=1), c, b, c_save, b_save, "reduced"),
            (d.quote_remove(native(*c), self.two["handle"]), c, a, c_save, a_save, "cancelled"),
        ]
        for q, left, right, old, new, expected in steps:
            with self.subTest(expected=expected):
                observed = self.effect(q, left, right, old, new)
                self.assertTrue(observed["verified"])
                self.assertEqual(expected, observed["effect"])
                self.assertEqual(self.one["handle"], observed["line_handle"])
                self.assertFalse(observed["completed"])

    def test_cancel_middle_shifts_only_priorities(self):
        before = [line(99, 0, 2), line(90, 1, 2, 22405, 9458)]
        after = [self.other]
        q = d.quote_remove(native(*before), before[0]["handle"])
        self.assertEqual("cancelled", self.effect(q, before, after, save(*before), save(*after))["effect"])

    def test_saved_guard_rejects_wrong_target_and_built_level(self):
        left, right = [self.other], [self.other, self.one]
        q = d.quote_enqueue(native(*left), 6103, FORT)
        old, new = save(*left), save(*right)
        wrong = deepcopy(new)
        wrong["countries"]["ENG"]["production"]["general_lines"]["building"][-1]["building"]["location"] = 6104
        with self.assertRaisesRegex(ValueError, "target differs"):
            self.effect(q, left, right, old, wrong)
        with self.assertRaisesRegex(ValueError, "built province target changed"):
            self.effect(q, left, right, old, save(*right, target={"level": 1}))
        wrong = deepcopy(new)
        wrong["countries"]["ENG"]["production"]["general_lines"]["building"][0]["produced"] = 10
        with self.assertRaisesRegex(ValueError, "work, target or unrelated"):
            self.effect(q, left, right, old, wrong)

    def test_wrong_date_and_unrelated_native_delta_rejected(self):
        left = [self.other]
        right = [self.other, self.one]
        q = d.quote_enqueue(native(*left), 6103, FORT)
        new = native(*right)
        new["date_raw"] += 1
        with self.assertRaisesRegex(ValueError, "date mismatch"):
            d.verify_effect(q, native(*left), new, save(*left), save(*right), expected_date=DAY)
        bad = [dict(self.other, amount_raw=3), self.one]
        with self.assertRaisesRegex(ValueError, "selected province queue delta"):
            self.effect(q, left, bad, save(*left), save(*bad))

    def test_native_post_requires_build_receipt_and_fresh_full_baseline(self):
        q = d.quote_enqueue(native(self.other), 6103, FORT)
        probe = dict(ok=True, operation=d.OPERATION, country="ENG", date_raw=DATE, before_queue_count=1,
                     province_id=6103, building_type_id=FORT, expected_target_amount_raw=0, amount=1,
                     posted=False, queue_accepted=False, constructed_verified=True, can_execute=True,
                     probe_snapshot_unchanged=True, effect_verified=False, readback_required=False)
        self.assertTrue(d.receipt_ready(probe, q, posted=False))
        self.assertFalse(d.receipt_ready(dict(probe, amount=True), q, posted=False))
        calls = []

        class Game:
            def call(self, op, payload, **kw):
                calls.append((op, payload, kw))
                if payload.startswith("list"):
                    return self.current
                return {"posted": True}

        game = Game()
        game.current = native(dict(self.other, amount_raw=3))
        api = d.NativeProvinceConstruction(game)
        with self.assertRaisesRegex(ValueError, "queue changed"):
            api.post(q, probe, native(self.other), request_id="stale")
        self.assertEqual(1, len(calls))

        game.current = native(self.other)
        api.post(q, probe, native(self.other), request_id="selected")
        self.assertEqual((d.OPERATION, f"province_enqueue_post ENG {DATE} 1 6103 22404 0 1",
                          {"request_id": "selected", "allow_pending_replay": False}), calls[-1])

    def test_zero_wrong_type_and_over_remove_are_not_quotes(self):
        with self.assertRaises(ValueError):
            d.quote_remove(native(dict(self.one, priority=0)), self.one["handle"], amount=2)
        with self.assertRaises(ValueError):
            d.quote_enqueue(native(self.other), 6103, 12214)
        with self.assertRaises(ValueError):
            d.quote_remove(native(dict(self.one, priority=0, amount_raw=0)), self.one["handle"])
