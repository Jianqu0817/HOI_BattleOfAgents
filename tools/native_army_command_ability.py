"""Ordinary land commander ability: private quote, original queue, and active instance."""
from copy import deepcopy
import re

from native_army_motorization import _handle
from native_special_plan_identity import _number, _ordered_handles, member_identities

OPERATION = "native_army_command_ability_v6"
FLAG = "native_army_command_ability"
BLOCK = "army_command_ability_native"
KIND = "army.command_ability.activate"
SCALE = 100000
PROPOSALS = {KIND: {"group_handle", "ability"}}
FIELDS = {KIND: PROPOSALS[KIND] | {"expected_date", "before", "quote"}}
ABILITY_KEY = re.compile(r"[A-Za-z0-9_]{1,96}")


def ready(caps):
    return (isinstance(caps, dict) and caps.get("operation") == OPERATION
            and all(caps.get(key) is True for key in ("ok", "ready", "normal_command_queue")))


def _identity(raw, tag, date=None):
    if (not isinstance(raw, dict) or raw.get("operation") != OPERATION or raw.get("country") != tag
            or any(raw.get(key) is not True for key in ("ok", "paused", "played"))
            or type(raw.get("date_raw")) is not int or raw["date_raw"] <= 0
            or (date is not None and raw["date_raw"] != date) or raw.get("fixed_point_scale") != SCALE):
        raise ValueError("ordinary ability evidence must match the frozen current player and date")
    _number(raw.get("command_power_raw"), 0)


def state(block, tag, date=None):
    raw = block["state"]
    _identity(raw, tag, date)
    value = deepcopy(raw)
    membership, all_groups, all_leaders = {}, set(), set()
    for row in value["memberships"]:
        unit, group = row["unit_handle"], row["group_handle"]
        _ordered_handles([unit])
        if group != "0x0":
            _handle(group, {53})
        if unit in membership:
            raise ValueError("duplicate own division")
        membership[unit] = group
    for row in value["armies"]:
        group = _handle(row["group_handle"], {53})
        if group in all_groups:
            raise ValueError("duplicate own army")
        all_groups.add(group)
        handles = _ordered_handles(row["member_handles"])
        if set(handles) != {unit for unit, parent in membership.items() if parent==group}:
            raise ValueError("army member inventory differs")
        row["member_handles"] = handles
        if row["leader_handle"] is not None:
            lead = _handle(row["leader_handle"], {0x1269})
            if lead in all_leaders:
                raise ValueError("duplicate native army commander")
            all_leaders.add(lead)
    if set(membership.values()) - {"0x0"} != all_groups:
        raise ValueError("army membership directory is incomplete")
    keys = value["timed_abilities"]
    if (not isinstance(keys, list) or any(not isinstance(k, str) or not ABILITY_KEY.fullmatch(k) for k in keys)
            or len(keys)!=len(set(keys))):
        raise ValueError("invalid ability catalog")
    used = set()
    for entry in value["active"]:
        ident = (entry["ability"], entry["leader_handle"])
        duration = _number(entry["duration_hours_raw"], 1)
        age = value["date_raw"] - _number(entry["started_raw"], 1)
        if (ident in used or ident[0] not in keys or ident[1] not in all_leaders or age<0
                or _number(entry["remaining_hours_raw"], 1) != duration-age*SCALE):
            raise ValueError("invalid active army ability instance")
        used.add(ident)
    value["armies"].sort(key=lambda row: int(row["group_handle"], 16))
    value["memberships"].sort(key=lambda row: int(row["unit_handle"], 16))
    value["active"].sort(key=lambda row: (row["ability"], row["leader_handle"]))
    return value


def _selection(target, before):
    if not isinstance(target["ability"], str) or target["ability"] not in before["timed_abilities"]:
        raise ValueError("choose an original timed land ability")
    group = _handle(target["group_handle"], {53})
    army = next((row for row in before["armies"] if row["group_handle"]==group), None)
    if not army or not army["leader_handle"] or not army["member_handles"]:
        raise ValueError("choose a currently commanded own ordinary army")
    return army


def quote_payload(tag, target, block, date):
    if target.keys() != PROPOSALS[KIND] or not ready(block.get("capabilities")):
        raise ValueError("requires opt-in ordinary army abilities and exact target fields")
    own = state(block, tag, date)
    _selection(target, own)
    return OPERATION, f"quote {tag} {date} {target['group_handle']} {target['ability']}"


def _quote(target, before, raw):
    _identity(raw, before["country"], before["date_raw"])
    army = _selection(target, before)
    if (raw.get("group_handle") != army["group_handle"] or raw.get("leader_handle") != army["leader_handle"]
            or raw.get("ability") != target["ability"] or raw["command_power_raw"] != before["command_power_raw"]):
        raise ValueError("army ability quote does not match the frozen commander and cost baseline")
    if raw.get("available") is not True:
        raise ValueError("original army ability is unavailable: " + str(raw.get("reason", "unknown")))
    if _number(raw["command_power_cost_raw"], 0) > raw["command_power_raw"]:
        raise ValueError("not enough current command power for this army ability")
    _number(raw["duration_hours_raw"], 1)
    return raw


def bind(kind, target, block, tag, date):
    quote_payload(tag, target, block, date)
    before = state(block, tag, date)
    native_quote = _quote(target, before, block.get("quote"))
    return {**target, "expected_date": date, "before": before, "quote": deepcopy(native_quote)}


def payload(tag, kind, args, *, build=False):
    if kind!=KIND or args.keys()!=FIELDS[KIND]:
        raise ValueError("wrong sealed army ability fields")
    before = state({"state": args["before"]}, tag, args["expected_date"])
    quote = _quote(args, before, args["quote"])
    verb = "build" if build else "normalPost"
    return OPERATION, (f"{verb} {tag} {args['expected_date']} {args['group_handle']} {args['ability']} "
                       f"{quote['command_power_raw']} {quote['command_power_cost_raw']} {quote['leader_handle']}")


def baseline(kind, args, current):
    if current != args["before"]:
        raise ValueError("own army ability roster, command power or active instances changed")
    _quote(args, current, args["quote"])


def resources(kind, args):
    army = _selection(args, args["before"])
    return [("army.organization", None), ("army.plan", None), ("command_power", None)] + [
        ("division.order", int(unit, 16) >> 32) for unit in army["member_handles"]]


def receipt_ready(receipt, kind, args, *, posted):
    if not isinstance(receipt, dict):
        return False
    quote = args["quote"]
    expected = {**quote, "constructed_verified": True, "can_execute": True,
                "posted": posted, "queue_accepted": posted, "ability_effect": None}
    return all(key in receipt and type(receipt[key]) is type(value) and receipt[key] == value
               for key, value in expected.items())


def build_ready(receipt, kind, args):
    return receipt_ready(receipt, kind, args, posted=False)


def effect(kind, args, current, *, before=None, after_clock=False):
    prior, quote = args["before"], args["quote"]
    try:
        if current["country"] != prior["country"] or _selection(args, current) != _selection(args, prior):
            return False
    except (KeyError, TypeError, ValueError):
        return False
    date = current["date_raw"]
    start = args["expected_date"]
    if (after_clock and date<=start) or (not after_clock and date!=start):
        return False
    expected = {"ability": args["ability"], "leader_handle": quote["leader_handle"], "started_raw": start,
                "duration_hours_raw": quote["duration_hours_raw"],
                "remaining_hours_raw": quote["duration_hours_raw"] - (date-start)*SCALE}
    if after_clock and expected["remaining_hours_raw"] <= 0:
        return not any(row["ability"]==expected["ability"] and row["leader_handle"]==expected["leader_handle"]
                       and row["started_raw"]==start for row in current["active"])
    if expected not in current["active"]:
        return False
    if after_clock:
        return True
    balance = quote["command_power_raw"]-quote["command_power_cost_raw"]
    return (current["command_power_raw"] == balance and current["memberships"] == prior["memberships"]
            and current["armies"] == prior["armies"]
            and [row for row in current["active"] if row!=expected] == prior["active"])


def collections(block, tag, date):
    own = state(block, tag, date)
    return {
        "native_army_command_ability_armies": [
            {"id": row["group_handle"], **row, "command_power_raw": own["command_power_raw"]}
            for row in own["armies"] if row["leader_handle"] and row["member_handles"]],
        "native_army_command_ability_catalog": [{"id": key, "ability": key} for key in own["timed_abilities"]],
        "native_army_active_abilities": [{"id": f"{row['leader_handle']}:{row['ability']}", **row} for row in own["active"]],
    }
