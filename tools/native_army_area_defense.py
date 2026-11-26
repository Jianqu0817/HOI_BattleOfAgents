"""Create one stock area-defense state, or cancel the exact sole matching plan."""
from copy import deepcopy

from army_actions import armies, items, many
from native_army_motorization import _handle, _saved_handle
import native_private_fields as evidence
from show_context import native_date_hours


OPERATION = "native_army_area_defense_v3"
FLAG = "native_army_area_defense"
BLOCK = "army_area_defense_native"
CREATE = "army.plan.area_defense.create"
CANCEL = "army.plan.area_defense.cancel"
PROPOSALS = {
    CREATE: {"group_handle", "state_id"},
    CANCEL: {"group_handle", "state_id", "order_id"},
}
FIELDS = {kind: target | {"expected_date", "native_state", "private_evidence"}
          for kind, target in PROPOSALS.items()}
FEATURES = {CREATE: "army_area_defense_create", CANCEL: "army_area_defense_cancel"}
SCOPE = "played_own_independent_army_single_owned_state"
SCHEMA = "iron.army-area-defense-private.v1"
EVIDENCE_SUBDIRECTORY = "army_area_defense"
GROUP_FLAGS = ("idle", "exercising", "transport", "other_orders")
GROUP_FIELDS = {"group_handle", "theatre_handle", "member_handles", "current_settings", "plan", *GROUP_FLAGS}
PLAN_FIELDS = {"order_id", "settings", "executing", "state_ids", "assigned_member_handles"}
STABLE_GROUP_FIELDS = ("group_handle", "theatre_handle", "member_handles", "current_settings", "exercising", "transport")


def ready(status, kind=None):
    features = FEATURES.values() if kind is None else [FEATURES[kind]] if kind in FEATURES else []
    return bool(features) and (
        isinstance(status, dict) and status.get("operation") == OPERATION
        and status.get("experimental") is False
        and all(status.get(key) is True for key in (
            "ok", "ready", "abi_ready", "live_validated", "normal_command_queue", *features
        ))
    )


def _positive(value):
    return type(value) is int and value > 0


def _mask(value):
    return type(value) is int and value >= 0 and value & ~0x1fe == 0


def _integers(values):
    return (
        isinstance(values, list) and all(_positive(value) for value in values)
        and values == sorted(set(values))
    )


def _members(values):
    if not isinstance(values, list):
        raise ValueError("missing division membership")
    canonical = [_handle(value, {51, 4713}) for value in values]
    if canonical != sorted(set(canonical), key=lambda item: int(item, 16)):
        raise ValueError("native division membership is not canonical")
    return canonical


def state(raw, country, date_raw=None):
    if (
        not isinstance(raw, dict) or raw.get("operation") != OPERATION or raw.get("scope") != SCOPE
        or raw.get("country") != country or raw.get("ok") is not True or raw.get("played") is not True
        or raw.get("paused") is not True or not _positive(raw.get("date_raw"))
        or (date_raw is not None and raw["date_raw"] != date_raw)
        or not _integers(raw.get("owned_state_ids")) or not isinstance(raw.get("groups"), list)
    ):
        raise ValueError("area defense requires the current paused own plan inventory")
    result = deepcopy(raw)
    groups, members = {}, set()
    for row in result["groups"]:
        if (
            not isinstance(row, dict) or set(row) != GROUP_FIELDS
            or any(type(row[k]) is not bool for k in GROUP_FLAGS)
            or not _mask(row["current_settings"])
        ):
            raise ValueError("invalid ordinary army plan row")
        key = _handle(row["group_handle"], {53})
        _handle(row["theatre_handle"], {67})
        row["member_handles"] = _members(row["member_handles"])
        if key in groups or members.intersection(row["member_handles"]):
            raise ValueError("ordinary army group or division identity is repeated")
        groups[key] = row
        members.update(row["member_handles"])
        if (plan := row["plan"]) is None:
            continue
        if (
            row["other_orders"] or not isinstance(plan, dict) or set(plan) != PLAN_FIELDS
            or not _positive(plan["order_id"]) or not _mask(plan["settings"])
            or type(plan["executing"]) is not bool
            or not _integers(plan["state_ids"]) or not plan["state_ids"]
            or not set(_members(plan["assigned_member_handles"])) <= set(row["member_handles"])
        ):
            raise ValueError("invalid ordinary area-defense plan identity")
    result["groups"] = [groups[key] for key in sorted(groups, key=lambda item: int(item, 16))]
    return result


def _saved_inventory(parsed, country):
    if "area_defense_private" in parsed:
        return parsed["area_defense_private"]
    own = parsed["countries"][country]
    return {
        "player": parsed["player"],
        "groups": {
            _saved_handle(group["id"], 53): {
                "members": sorted(
                    (_saved_handle(member["unit"], member["unit"]["type"]) for member in many(group.get("member"))),
                    key=lambda item: int(item, 16),
                ),
                "orders": deepcopy(many(group.get("order_instance"))),
                "name": group.get("name"),
                "execution_type": group.get("execution_type"),
            }
            for group in armies(own).values()
        },
        "owned_state_ids": sorted(
            int(key) for key, row in parsed["states"].items() if row.get("owner") == country
            and row.get("controller", country) == country
        ),
    }


def _saved_plan(order):
    if order.get("type") != 5:
        raise ValueError("normal save does not contain a stock area-defense plan")
    return {
        "order_id": order["instance_id"], "settings": order.get("area_defense_settings", 0),
        "state_ids": sorted(items(order["states"])),
        "assigned_member_handles": sorted(
            (_saved_handle(unit, unit["type"]) for unit in many(order.get("scheduled_member"))),
            key=lambda item: int(item, 16),
        ),
    }


def project(parsed, raw, country):
    current = state(raw, country, native_date_hours(parsed["date"]))
    saved = _saved_inventory(parsed, country)
    if not set(current["owned_state_ids"]) <= set(saved["owned_state_ids"]):
        raise ValueError("normal save does not confirm the selected country's owned states")
    for row in current["groups"]:
        group = saved["groups"].get(row["group_handle"])
        if group is None or group["members"] != row["member_handles"]:
            raise ValueError("normal save does not match current ordinary army membership")
        orders = group["orders"]
        if (plan := row["plan"]) is not None:
            if len(orders) != 1 or _saved_plan(orders[0]) != {
                key: value for key, value in plan.items() if key != "executing"
            }:
                raise ValueError("normal save and native stock area plan differ")
        elif bool(orders) is not row["other_orders"]:
            raise ValueError("normal save and native conflicting order presence differ")
    return current


def write_evidence(parsed, country, date_raw, path, source_save=None):
    return evidence.seal(SCHEMA, country, parsed["date"], date_raw, _saved_inventory(parsed, country), path, source_save)


def read_evidence(ref, country, date_raw):
    return evidence.read(ref, SCHEMA, country, date_raw)


def private_parsed(private):
    return {"date": private["date"], "area_defense_private": private["settings"]}


def _groups(snapshot):
    return {row["group_handle"]: row for row in snapshot["groups"]}


def _available(row):
    return bool(row["member_handles"]) and not any(row[key] for key in ("exercising", "transport", "other_orders"))


def _quote(kind, args, raw):
    handle = _handle(args["group_handle"], {53})
    row = _groups(raw).get(handle)
    target = args["state_id"]
    if row is None or not _available(row) or not _positive(target) or target not in raw["owned_state_ids"]:
        raise ValueError("choose a current independent ordinary army and one owned, controlled state")
    plan = row["plan"]
    if kind == CREATE and row["idle"] and plan is None:
        return row, 0, row["current_settings"]
    if (
        kind == CANCEL and _positive(args["order_id"]) and plan is not None
        and plan["order_id"] == args["order_id"] and plan["state_ids"] == [target]
        and plan["assigned_member_handles"] == row["member_handles"]
    ):
        return row, plan["order_id"], plan["settings"]
    raise ValueError("create requires an idle army without orders; cancel requires the exact sole area-defense plan")


def bind(kind, target, block, country, date_raw):
    if kind not in PROPOSALS or set(target) != PROPOSALS[kind] or not ready(block.get("capabilities"), kind):
        raise ValueError("area defense requires opt-in and an exact target-only proposal")
    args = {
        **deepcopy(target), "expected_date": date_raw, "native_state": state(block["state"], country, date_raw),
        "private_evidence": deepcopy(block["private_evidence"]),
    }
    payload(country, kind, args, build=True)
    return args


def payload(country, kind, args, *, build=False):
    if kind not in FIELDS or set(args) != FIELDS[kind]:
        raise ValueError("wrong frozen area-defense target fields")
    date = args["expected_date"]
    raw = state(args["native_state"], country, date)
    project(private_parsed(read_evidence(args["private_evidence"], country, date)), raw, country)
    row, order_id, settings = _quote(kind, args, raw)
    verb = ("build" if build else "post") + ("Create" if kind == CREATE else "Cancel")
    return OPERATION, (
        f"{verb} {country} {row['group_handle']} {args['state_id']} {date} {settings} {order_id} "
        + ",".join(row["member_handles"])
    )


def matches_receipt(kind, args, receipt, *, posted):
    raw = args["native_state"]
    row, order_id, settings = _quote(kind, args, raw)
    expected = {
        **row, "operation": OPERATION, "scope": SCOPE, "ok": True, "paused": True, "played": True,
        "country": raw["country"], "date_raw": args["expected_date"], "state_id": args["state_id"],
        "order_id": order_id, "settings": settings, "selected_state_owned_and_controlled": True,
        "action": "create" if kind == CREATE else "cancel", "constructed_verified": True, "can_execute": True,
        "posted": posted, "queue_accepted": posted, "applied_result": None,
    }
    return isinstance(receipt, dict) and all(
        key in receipt and type(receipt[key]) is type(value) and receipt[key] == value for key, value in expected.items()
    )


def baseline(kind, args, current):
    old = args["native_state"]
    if state(current, old["country"], args["expected_date"]) != old:
        raise ValueError("own area-defense inventory changed before stock command")


def resources(kind, args):
    return [("army.organization", None), ("army.plan", None)]


def _target(kind, args, group, order_id, settings):
    return {
        "effect": "created" if kind == CREATE else "cancelled",
        "group_handle": group["group_handle"], "theatre_handle": group["theatre_handle"],
        "member_handles": deepcopy(group["member_handles"]), "state_id": args["state_id"],
        "order_id": order_id, "settings": settings,
    }


def _holds(kind, group, target):
    if not _available(group) or any(group[key] != target[key] for key in ("group_handle", "theatre_handle", "member_handles")):
        return False
    plan = group["plan"]
    if kind == CANCEL:
        return plan is None
    return plan is not None and (
        plan["order_id"] == target["order_id"] and plan["settings"] == target["settings"]
        and plan["state_ids"] == [target["state_id"]] and plan["assigned_member_handles"] == target["member_handles"]
    )


def retention_target(kind, args, observed):
    old = args["native_state"]
    current = state(observed, old["country"], args["expected_date"])
    before, order_id, settings = _quote(kind, args, old)
    left, right = _groups(old), _groups(current)
    key = before["group_handle"]
    if (
        current["owned_state_ids"] != old["owned_state_ids"] or right.keys() != left.keys()
        or any(row != right[h] for h, row in left.items() if h != key)
        or any(before[field] != right[key][field] for field in STABLE_GROUP_FIELDS)
    ):
        raise ValueError("area-defense command changed another army or unrelated state")
    selected = right[key]
    if kind == CREATE:
        if selected["plan"] is None:
            raise ValueError("new stock area-defense order is not present")
        order_id = selected["plan"]["order_id"]
    result = _target(kind, args, before, order_id, settings)
    if not _holds(kind, selected, result):
        raise ValueError("the requested area-defense plan or cancellation was not observed")
    return result


def effect(kind, args, current, *, before=None, after_clock=False, verified_target=None):
    try:
        if not after_clock:
            if before is not None:
                baseline(kind, args, before)
            retention_target(kind, args, current)
            return True
        old = args["native_state"]
        group, order_id, settings = _quote(kind, args, old)
        confirmed = state(current, old["country"])
        target = verified_target
        if not isinstance(target, dict) or not _positive(target.get("order_id")):
            return False
        expected = _target(kind, args, group, target["order_id"] if kind == CREATE else order_id, settings)
        return (
            target == expected and confirmed["date_raw"] > args["expected_date"]
            and target["state_id"] in confirmed["owned_state_ids"]
            and _holds(kind, _groups(confirmed)[group["group_handle"]], target)
        )
    except (KeyError, TypeError, ValueError):
        return False


def saved_checks(kind, args, parsed, *, observed):
    country, date = args["native_state"]["country"], args["expected_date"]
    before = read_evidence(args["private_evidence"], country, date)
    current = project(parsed, observed, country)
    target = retention_target(kind, args, current)
    expected = deepcopy(before["settings"])
    expected["player"] = country
    actual = _saved_inventory(parsed, country)
    key = target["group_handle"]
    expected["groups"][key]["orders"] = actual["groups"][key]["orders"] if kind == CREATE else []
    checks = {
        "same_date": parsed["date"] == before["date"] and native_date_hours(parsed["date"]) == date,
        "exact_stock_area_plan_and_membership": actual == expected,
    }
    return {"verified": all(checks.values()), "checks": checks, "target": target, "troop_movement": None}


def collections(block, country, date_raw):
    raw = state(block["state"], country, date_raw)
    found = []
    for row in raw["groups"]:
        if not _available(row):
            continue
        plan = row["plan"]
        identity = {"group_handle": row["group_handle"], "country": country, "date_raw": date_raw}
        if row["idle"] and plan is None:
            found.append({
                "id": row["group_handle"], **identity, "available_action": CREATE,
                "owned_state_ids": deepcopy(raw["owned_state_ids"]), "member_count": len(row["member_handles"]),
            })
        elif (
            plan is not None and len(plan["state_ids"]) == 1 and plan["state_ids"][0] in raw["owned_state_ids"]
            and plan["assigned_member_handles"] == row["member_handles"]
        ):
            found.append({
                "id": row["group_handle"], **identity, "available_action": CANCEL,
                "order_id": plan["order_id"], "state_id": plan["state_ids"][0], "member_count": len(row["member_handles"]),
            })
    return found
