"""Shared identity and claim checks for the two stock special army plans."""
from copy import deepcopy
from native_army_motorization import _handle

DIVISION_HANDLE_TYPES = {51, 0x1269}


def _number(value, minimum):
    if type(value) is not int or value < minimum:
        raise ValueError("invalid numeric plan field")
    return value


def _ordered_handles(values):
    if not isinstance(values, list):
        raise ValueError("expected an array of owned division handles")
    handles = [_handle(value, DIVISION_HANDLE_TYPES) for value in values]
    if len(set(handles)) != len(handles):
        raise ValueError("duplicate division handle")
    return sorted(handles, key=lambda value: int(value, 16))


def own_plan_state(block, tag, date, operation, check_route):
    raw = block["state"]
    if (not isinstance(raw, dict) or raw.get("operation") != operation or raw.get("country") != tag
            or any(raw.get(key) is not True for key in ("ok", "paused", "played"))
            or type(raw.get("date_raw")) is not int or raw["date_raw"] <= 0
            or (date is not None and raw["date_raw"] != date)
            or not isinstance(raw.get("memberships"), list) or not isinstance(raw.get("armies"), list)):
        raise ValueError("special plans require the current paused army inventory")
    value = deepcopy(raw)
    membership = {}
    for unit in value["memberships"]:
        handle = _handle(unit["unit_handle"], DIVISION_HANDLE_TYPES)
        group = unit["group_handle"]
        if group != "0x0":
            _handle(group, {53})
        if handle in membership:
            raise ValueError("duplicate owned division")
        membership[handle] = group
    army_groups = set()
    for army in value["armies"]:
        group = _handle(army["group_handle"], {53})
        if group in army_groups or not isinstance(army.get("plans"), list):
            raise ValueError("duplicate or incomplete army")
        army_groups.add(group)
        army["selectable_unit_handles"] = _ordered_handles(army["selectable_unit_handles"])
        if any(membership.get(unit) != group for unit in army["selectable_unit_handles"]):
            raise ValueError("selectable division must currently belong to this army")
        order_ids = set()
        for plan in army["plans"]:
            ident = _number(plan["order_id"], 1)
            if ident in order_ids or type(plan["executing"]) is not bool:
                raise ValueError("duplicate or invalid plan")
            order_ids.add(ident)
            check_route(plan)
            plan["assigned_unit_handles"] = _ordered_handles(plan["assigned_unit_handles"])
            if any(unit not in membership for unit in plan["assigned_unit_handles"]):
                raise ValueError("assigned foreign division")
        army["plans"].sort(key=lambda plan: plan["order_id"])
    if set(membership.values()) - {"0x0"} != army_groups:
        raise ValueError("army registration and division memberships disagree")
    value["armies"].sort(key=lambda army: int(army["group_handle"], 16))
    value["memberships"].sort(key=lambda row: int(row["unit_handle"], 16))
    return value


def member_identities(value):
    return {(int(unit["unit_handle"], 16) >> 32, int(unit["unit_handle"], 16)) for unit in value["memberships"]}


def _army(value, group):
    wanted = _handle(group, {53})
    for row in value["armies"]:
        if row["group_handle"] == wanted:
            return row
    raise ValueError("choose a currently owned army")


def _plans(army):
    return {plan["order_id"]: plan for plan in army["plans"]}


def created_order(args, current):
    previous = _plans(_army(args["before"], args["group_handle"]))
    actual = _plans(_army(current, args["group_handle"]))
    added = actual.keys() - previous.keys()
    if len(added) != 1:
        return None
    return next(iter(added))
