"""Start or stop regular exercise for exactly one independent idle army."""
from copy import deepcopy

from army_actions import many
from native_army_motorization import _handle, _saved_handle
import native_private_fields as evidence
from show_context import native_date_hours


OPERATION = "native_army_exercise_v2"
FLAG = "native_army_exercise"
BLOCK = "army_exercise_native"
KIND = "army.exercise.set"
PROPOSAL = {"group_handle", "enabled"}
FIELDS = PROPOSAL | {"expected_date", "native_state", "private_evidence"}
SCOPE = "played_own_independent_idle_army"
SCHEMA = "iron.army-exercise-private.v1"
EVIDENCE_SUBDIRECTORY = "army_exercise"
SAVED_FIELDS = {
    "army_group", "theatre_handle", "parent_handle", "enabled",
    "until_trained", "child_handles", "member_handles",
}
GROUP_FIELDS = SAVED_FIELDS | {"group_handle", "assigned_orders", "members_idle"}


def _sort_handles(items):
    return sorted(items, key=lambda handle: int(handle, 16))


def state(raw, country, date_raw=None):
    if (
        not isinstance(raw, dict)
        or raw.get("operation") != OPERATION
        or raw.get("scope") != SCOPE
        or raw.get("country") != country
        or raw.get("ok") is not True
        or raw.get("paused") is not True
        or raw.get("played") is not True
        or type(raw.get("date_raw")) is not int
        or raw["date_raw"] <= 0
        or (date_raw is not None and raw["date_raw"] != date_raw)
        or not isinstance(raw.get("groups"), list)
    ):
        raise ValueError("Exercise requires the current paused own army registry")
    result = deepcopy(raw)
    groups, unit_handles = {}, set()
    for row in result["groups"]:
        if not isinstance(row, dict) or set(row) != GROUP_FIELDS:
            raise ValueError("Incomplete native army exercise row")
        key = _handle(row["group_handle"], {53})
        if key in groups:
            raise ValueError("Army exercise registry repeats a group")
        _handle(row["theatre_handle"], {67})
        if row["parent_handle"] is not None:
            _handle(row["parent_handle"], {53})
        for name in ("army_group", "enabled", "until_trained", "assigned_orders", "members_idle"):
            if type(row[name]) is not bool:
                raise ValueError("Invalid typed army exercise state")
        for name, kinds in (("child_handles", {53}), ("member_handles", {51, 4713})):
            ids = row[name]
            if not isinstance(ids, list) or len({_handle(value, kinds) for value in ids}) != len(ids):
                raise ValueError("Incomplete army exercise membership")
            row[name] = _sort_handles(ids)
        if row["until_trained"] and not row["enabled"]:
            raise ValueError("Inactive army cannot be training until ready")
        if bool(row["child_handles"] and not row["army_group"]) or bool(row["member_handles"] and row["army_group"]):
            raise ValueError("Army and army group membership differ from the native role")
        if unit_handles.intersection(row["member_handles"]):
            raise ValueError("Exercise member appears in two groups")
        unit_handles.update(row["member_handles"])
        groups[key] = row
    for group in groups.values():
        parent = group["parent_handle"]
        if parent is not None and (
            parent not in groups
            or group["group_handle"] not in groups[parent]["child_handles"]
            or group["theatre_handle"] != groups[parent]["theatre_handle"]
        ):
            raise ValueError("Parent is not in the same verified own theatre")
        if any(child not in groups or groups[child]["parent_handle"] != group["group_handle"]
               for child in group["child_handles"]):
            raise ValueError("Child is not in its verified own hierarchy")
    result["groups"] = [groups[key] for key in _sort_handles(groups)]
    return result


def _settings(parsed, country):
    if "army_exercise_private" in parsed:
        return parsed["army_exercise_private"]
    groups, parents = {}, {}
    for theatre in many(parsed["countries"][country].get("theatres", {}).get("theatre")):
        theatre_handle = _saved_handle(theatre["id"], 67)
        for field, army_group in (("orders_group", False), ("field_marshal_group", True)):
            for row in many(theatre.get(field)):
                key = _saved_handle(row["id"], 53)
                if key in groups or row.get("field_marshal_group") is not army_group:
                    raise ValueError("Saved exercise group identity or role differs")
                children = _sort_handles(_saved_handle(child, 53) for child in many(row.get("orders_group")))
                for child in children:
                    if child in parents:
                        raise ValueError("Saved child belongs to two armies")
                    parents[child] = key
                members = _sort_handles(
                    _saved_handle(member["unit"], member["unit"]["type"]) for member in many(row.get("member"))
                )
                enabled = row.get("training", False)
                until_trained = row.get("stop_training_at_max_xp", False)
                if type(enabled) is not bool or type(until_trained) is not bool or (until_trained and not enabled):
                    raise ValueError("Saved exercise flags are not canonical")
                groups[key] = {
                    "theatre_handle": theatre_handle, "army_group": army_group,
                    "enabled": enabled, "until_trained": until_trained,
                    "child_handles": children, "member_handles": members,
                }
    for key, group in groups.items():
        group["parent_handle"] = parents.get(key)
    return groups


def _native_settings(snapshot):
    return {group["group_handle"]: {key: group[key] for key in SAVED_FIELDS} for group in snapshot["groups"]}


def project(parsed, raw, country):
    current = state(raw, country, native_date_hours(parsed["date"]))
    if _settings(parsed, country) != _native_settings(current):
        raise ValueError("Normal save and live army exercise settings differ")
    return current


def write_evidence(parsed, country, date_raw, path, source_save=None):
    return evidence.seal(SCHEMA, country, parsed["date"], date_raw, _settings(parsed, country), path, source_save)


def read_evidence(ref, country, date_raw):
    return evidence.read(ref, SCHEMA, country, date_raw)


def private_parsed(value):
    return {"date": value["date"], "army_exercise_private": value["settings"]}


def _candidate(row):
    return (
        not row["army_group"] and not row["parent_handle"] and not row["child_handles"]
        and not row["assigned_orders"] and row["members_idle"] and bool(row["member_handles"])
        and not row["until_trained"]
    )


def _selected(args, raw):
    key = _handle(args["group_handle"], {53})
    row = next((item for item in raw["groups"] if item["group_handle"] == key), None)
    if row is None or not _candidate(row):
        raise ValueError("Exercise is limited to independent armies with no assigned orders and stationary own divisions")
    return row


def bind(target, block, country, date_raw):
    if set(target) != PROPOSAL:
        raise ValueError("Choose an eligible army and an explicit boolean exercise setting")
    args = {
        **deepcopy(target), "expected_date": date_raw, "native_state": state(block["state"], country, date_raw),
        "private_evidence": deepcopy(block["private_evidence"]),
    }
    payload(country, args, build=True)
    return args


def payload(country, args, *, build=False):
    if set(args) != FIELDS or type(args["enabled"]) is not bool:
        raise ValueError("Wrong frozen exercise selection")
    date = args["expected_date"]
    raw = state(args["native_state"], country, date)
    project(private_parsed(read_evidence(args["private_evidence"], country, date)), raw, country)
    group = _selected(args, raw)
    if group["enabled"] is args["enabled"]:
        raise ValueError("Exercise setting already matches")
    members = ",".join(group["member_handles"])
    return OPERATION, (
        f"{'build' if build else 'normalPost'} {country} {date} {group['group_handle']} "
        f"{int(group['enabled'])} {int(args['enabled'])} {members}"
    )


def matches_receipt(args, receipt, *, posted):
    raw = args["native_state"]
    group = _selected(args, raw)
    expected = {
        "ok": True, "operation": OPERATION, "country": raw["country"], "date_raw": args["expected_date"],
        "group_handle": group["group_handle"], "member_handles": group["member_handles"],
        "previous_enabled": group["enabled"], "enabled": args["enabled"], "until_trained": False,
        "constructed_verified": True, "can_execute": True, "posted": posted, "queue_accepted": posted,
        "exercise_progress": None,
    }
    return isinstance(receipt, dict) and all(
        key in receipt and type(receipt[key]) is type(value) and receipt[key] == value
        for key, value in expected.items()
    )


def baseline(args, current):
    if state(current, args["native_state"]["country"], args["expected_date"]) != args["native_state"]:
        raise ValueError("Own army exercise or complete membership changed before Post")


def retention_target(args):
    row = _selected(args, args["native_state"])
    return {
        "group_handle": row["group_handle"], "member_handles": deepcopy(row["member_handles"]),
        "theatre_handle": row["theatre_handle"], "enabled": args["enabled"], "until_trained": False,
    }


def effect(args, current, *, before=None, after_clock=False, verified_target=None):
    try:
        raw = state(current, args["native_state"]["country"])
        target = retention_target(args)
        if after_clock:
            row = next(x for x in raw["groups"] if x["group_handle"] == target["group_handle"])
            return (
                verified_target == target and raw["date_raw"] > args["expected_date"]
                and not row["army_group"] and not row["parent_handle"] and not row["child_handles"]
                and all(row[key] == value for key, value in target.items())
            )
        prior = state(before or args["native_state"], raw["country"], args["expected_date"])
        _selected(args, prior)["enabled"] = target["enabled"]
        return raw == prior
    except (KeyError, ValueError, TypeError, StopIteration):
        return False


def saved_checks(args, parsed, *, observed):
    country, date = args["native_state"]["country"], args["expected_date"]
    prior = read_evidence(args["private_evidence"], country, date)
    raw = state(observed, country, date)
    saved = deepcopy(prior["settings"])
    saved[args["group_handle"]]["enabled"] = args["enabled"]
    checks = {
        "same_date": native_date_hours(parsed["date"]) == date and parsed["date"] == prior["date"],
        "exact_saved_exercise_setting_and_membership": _settings(parsed, country) == saved
        and _native_settings(raw) == saved and effect(args, raw),
    }
    return {
        "verified": all(checks.values()), "checks": checks, "actual_supply_effect": None,
        "exercise_progress": None, "cost": None,
    }


def collections(block, country, date_raw):
    raw = state(block["state"], country, date_raw)
    return [{
        "id": row["group_handle"], "group_handle": row["group_handle"], "theatre_handle": row["theatre_handle"],
        "member_count": len(row["member_handles"]), "enabled": row["enabled"], "available_setting": not row["enabled"],
        "country": country, "date_raw": date_raw, "scope": SCOPE,
    } for row in raw["groups"] if _candidate(row)]
