from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

import native_army_area_defense_two as area

ACTOR, PEER = "SOV", "ITA"
GROUP, THEATRE = "0x14000000035", "0x300000043"
MEMBERS = ["0x1cc00000033", "0x1d900000033"]
PAIR, RAW, DATE, ORDER = [584, 742], 60793809, "1939.12.7.10", 53


def native(states=PAIR[:1], *, order=ORDER, date=RAW):
    plan = dict(order_id=order, state_ids=states, settings=0,
                assigned_member_handles=MEMBERS, executing=False) if states else None
    group = dict(group_handle=GROUP, theatre_handle=THEATRE, member_handles=MEMBERS,
                 current_settings=0, idle=not states, exercising=False, transport=False, other_orders=False, plan=plan)
    return deepcopy(dict(ok=True, operation=area.OPERATION, scope=area.SCOPE, country=ACTOR, paused=True, played=True,
                         date_raw=date, owned_state_ids=PAIR, groups=[group]))


def normal(states=PAIR[:1], *, player=ACTOR, moving=False, order=ORDER):
    group = {"id": {"id": 320, "type": 53}, "member": [{"unit": {"id": i, "type": 51}} for i in (460, 473)]}
    if states:
        group["order_instance"] = {"instance_id": order, "type": 5, "states": {"__items__": states},
                                   "scheduled_member": [{"id": i, "type": 51} for i in (460, 473)]}
    units = [{"id": {"id": i, "type": 51}, "location": p} for i, p in ((460, 12218), (473, 5003))]
    units[0]["id"] = [units[0]["id"], {"id": 1922, "type": 51}]
    if moving:
        units[0]["path"] = {"__items__": [3211]}
    return deepcopy({
        "date": DATE, "player": player, "states": {str(i): {"owner": ACTOR} for i in PAIR},
        "countries": {ACTOR: {"theatres": {"theatre": {"orders_group": group}}, "units": {"division": units}}},
    })


class TwoStateAreaDefenseTest(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "proof.json"

    def block(self, states=PAIR[:1], *, moving=False):
        frozen = native(states)
        parsed = normal(states, player=PEER, moving=moving)
        caps = dict(ok=True, ready=True, normal_command_queue=True, existing_single_order_extension=True,
                    maximum_states=2, army_area_defense_extend=True, army_area_defense_cancel_two=True,
                    operation=area.OPERATION)
        ref = area.write_evidence(parsed, ACTOR, RAW, self.path)
        return dict(capabilities=caps, state=area.project(parsed, frozen, ACTOR), private_evidence=ref)

    def test_extension_keeps_the_same_order_and_both_states(self):
        args = area.bind(area.EXTEND, {"group_handle": GROUP, "order_id": ORDER, "state_id": 742},
                         self.block(), ACTOR, RAW)
        self.assertEqual(area.payload(ACTOR, area.EXTEND, args, build=True),
                         (area.OPERATION, f"build SOV {RAW} extend {GROUP} {ORDER} 584 742 0 {','.join(MEMBERS)}"))
        proof = area.saved_checks(area.EXTEND, args, normal(PAIR), observed=native(PAIR))
        self.assertTrue(proof["verified"])
        self.assertEqual(proof["effect"]["order_id"], ORDER)
        self.assertTrue(area.effect(area.EXTEND, args, native(PAIR, date=RAW + 1),
                                    after_clock=True, verified_target=proof["effect"]))
        self.assertFalse(area.saved_checks(area.EXTEND, args, normal(PAIR, order=ORDER + 1),
                                          observed=native(PAIR, order=ORDER + 1))["verified"])
        self.assertFalse(area.saved_checks(area.EXTEND, args, normal(PAIR, moving=True), observed=native(PAIR))["verified"])

    def test_exact_cancellation_rejects_wrong_order_or_pair(self):
        block = self.block(PAIR)
        target = {"group_handle": GROUP, "order_id": ORDER, "state_ids": PAIR}
        for wrong in (dict(target, order_id=ORDER + 1), dict(target, state_ids=PAIR[::-1]),
                      dict(target, state_ids=[584, 584])):
            with self.assertRaises(ValueError):
                area.bind(area.CANCEL, wrong, block, ACTOR, RAW)
        args = area.bind(area.CANCEL, target, block, ACTOR, RAW)
        self.assertTrue(area.saved_checks(area.CANCEL, args, normal([]), observed=native([]))["verified"])

    def test_repeat_click_or_moving_member_is_not_an_extension(self):
        block = self.block(moving=True)
        target = {"group_handle": GROUP, "order_id": ORDER, "state_id": 742}
        with self.assertRaisesRegex(ValueError, "must still be stationary"):
            area.bind(area.EXTEND, target, block, ACTOR, RAW)
        with self.assertRaisesRegex(ValueError, "distinct own controlled"):
            area.bind(area.EXTEND, dict(target, state_id=584), block, ACTOR, RAW)
