from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

import native_army_area_defense as area


COUNTRY = "ITA"
DATE = 60793801
SAVED_DATE = "1939.12.7.2"
ARMY = "0x67e00000035"
MEMBERS = ["0x44200000033", "0x44300000033"]
STATE = 159
ORDER = 56


def native(*, active=False):
    row = {
        "group_handle": ARMY, "theatre_handle": "0x1000000043", "member_handles": deepcopy(MEMBERS),
        "current_settings": 0, "idle": not active, "exercising": False, "transport": False,
        "other_orders": False, "plan": None,
    }
    if active:
        row["plan"] = {
            "order_id": ORDER, "state_ids": [STATE], "settings": 0,
            "assigned_member_handles": deepcopy(MEMBERS), "executing": False,
        }
    return {
        "ok": True, "scope": area.SCOPE, "operation": area.OPERATION, "country": COUNTRY,
        "date_raw": DATE, "paused": True, "played": True, "owned_state_ids": [158, STATE], "groups": [row],
    }


def saved(*, active=False, player="GER"):
    group = {
        "id": {"id": 1662, "type": 53}, "execution_type": 1,
        "member": [{"unit": {"id": number, "type": 51}} for number in (1090, 1091)],
    }
    if active:
        group["order_instance"] = {
            "instance_id": ORDER, "type": 5, "states": {"__items__": [STATE]},
            "scheduled_member": [{"id": number, "type": 51} for number in (1090, 1091)],
        }
    return {
        "date": SAVED_DATE, "player": player,
        "states": {"158": {"owner": COUNTRY}, str(STATE): {"owner": COUNTRY}},
        "countries": {COUNTRY: {"theatres": {"theatre": {"orders_group": group}}}},
    }


def block(directory, *, active=False):
    status = dict.fromkeys(
        ("ok", "ready", "abi_ready", "live_validated", "normal_command_queue", *area.FEATURES.values()), True
    )
    status.update(operation=area.OPERATION, experimental=False)
    ref = area.write_evidence(saved(active=active), COUNTRY, DATE, Path(directory) / "private.json")
    return {"state": native(active=active), "capabilities": status, "private_evidence": ref}


class AreaDefenseTest(TestCase):
    def test_create_binds_peer_observation_but_effect_save_must_belong_to_actor(self):
        with TemporaryDirectory() as directory:
            args = area.bind(
                area.CREATE, {"group_handle": ARMY, "state_id": STATE}, block(directory), COUNTRY, DATE,
            )
            operation, wire = area.payload(COUNTRY, area.CREATE, args, build=True)
            self.assertEqual(operation, area.OPERATION)
            self.assertEqual(wire, f"buildCreate ITA {ARMY} {STATE} {DATE} 0 0 {','.join(MEMBERS)}")
            seen = native(active=True)
            self.assertTrue(area.saved_checks(area.CREATE, args, saved(active=True, player=COUNTRY), observed=seen)["verified"])
            self.assertFalse(area.saved_checks(area.CREATE, args, saved(active=True), observed=seen)["verified"])

    def test_plain_native_members_are_not_evidence_of_stock_plan_assignment(self):
        with TemporaryDirectory() as directory:
            args = area.bind(
                area.CREATE, {"group_handle": ARMY, "state_id": STATE}, block(directory), COUNTRY, DATE,
            )
            after = saved(active=True, player=COUNTRY)
            copied_order = after["countries"][COUNTRY]["theatres"]["theatre"]["orders_group"]["order_instance"]
            copied_order["scheduled_member"].pop()
            with self.assertRaisesRegex(ValueError, "native stock area plan differ"):
                area.saved_checks(area.CREATE, args, after, observed=native(active=True))

    def test_cancel_requires_one_exact_order_and_new_hour_retention(self):
        with TemporaryDirectory() as directory:
            captured = block(directory, active=True)
            target = {"group_handle": ARMY, "state_id": STATE, "order_id": ORDER}
            with self.assertRaises(ValueError):
                area.bind(area.CANCEL, {**target, "order_id": ORDER + 1}, captured, COUNTRY, DATE)
            args = area.bind(area.CANCEL, target, captured, COUNTRY, DATE)
            immediate = native()
            witness = area.retention_target(area.CANCEL, args, immediate)
            self.assertEqual(witness["effect"], "cancelled")
            self.assertFalse(area.effect(area.CANCEL, args, immediate, after_clock=True, verified_target=witness))
            self.assertTrue(area.effect(
                area.CANCEL, args, {**immediate, "date_raw": DATE + 1},
                after_clock=True, verified_target=witness,
            ))
