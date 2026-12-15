"""Append a second owned state to one stock plan, or cancel that exact plan."""
from copy import deepcopy

from army_actions import divisions, many
from native_army_motorization import _handle, _saved_handle
import native_army_area_defense as single
import native_private_fields as evidence

OPERATION = "native_army_area_defense_two_v1"
FLAG = "native_army_area_defense_two"
BLOCK = "army_area_defense_two_native"
EXTEND = "army.plan.area_defense.extend"
CANCEL = "army.plan.area_defense.cancel_two"
PROPOSALS = {
    EXTEND: {"group_handle", "order_id", "state_id"},
    CANCEL: {"group_handle", "order_id", "state_ids"},
}
FEATURES = {EXTEND: "army_area_defense_extend", CANCEL: "army_area_defense_cancel_two"}
FIELDS = {kind: fields | {"expected_date", "native_state", "private_evidence"}
          for kind, fields in PROPOSALS.items()}
SCOPE = "played_own_independent_army_two_owned_states"
SCHEMA = "iron.army-area-defense-two-private.v1"
EVIDENCE_SUBDIRECTORY = "army_area_defense_two"
POSITION_FIELDS = ("location", "path", "execute_order", "movement_progress")


def ready(status, kind=None):
    if not isinstance(status, dict) or (kind is not None and kind not in FEATURES):
        return False
    features = list(FEATURES.values()) if kind is None else [FEATURES[kind]]
    return (
        status.get("operation") == OPERATION and status.get("maximum_states") == 2
        and all(status.get(k) is True for k in
                ("ok", "ready", "normal_command_queue", "existing_single_order_extension", *features))
    )


def state(raw, country, date_raw=None):
    if not isinstance(raw, dict) or raw.get("operation") != OPERATION or raw.get("scope") != SCOPE:
        raise ValueError("requires the original two-state area-defense inventory")
    checked = single.state(dict(raw, operation=single.OPERATION, scope=single.SCOPE), country, date_raw)
    return dict(checked, operation=OPERATION, scope=SCOPE)


def project(parsed, raw, country):
    checked = state(raw, country)
    single.project(parsed, dict(checked, operation=single.OPERATION, scope=single.SCOPE), country)
    return checked


def _positions(parsed, country):
    if "area_defense_positions_private" in parsed:
        return parsed["area_defense_positions_private"]
    positions = {}
    for row in divisions(parsed["countries"][country]).values():
        identity = many(row["id"])[0]
        positions[_saved_handle(identity, identity["type"])] = {
            key: deepcopy(row[key]) for key in POSITION_FIELDS if key in row
        }
    return positions


def write_evidence(parsed, country, date_raw, path, source_save=None):
    settings = {"armies": single._saved_inventory(parsed, country), "positions": _positions(parsed, country)}
    return evidence.seal(SCHEMA, country, parsed["date"], date_raw, settings, path, source_save)


def read_evidence(ref, country, date_raw):
    return evidence.read(ref, SCHEMA, country, date_raw)


def private_parsed(value):
    return {
        "date": value["date"], "area_defense_private": value["settings"]["armies"],
        "area_defense_positions_private": value["settings"]["positions"],
    }


def _sole_plan(row):
    plan = row["plan"]
    return (single._available(row) and plan is not None and plan["executing"] is False
            and plan["assigned_member_handles"] == row["member_handles"])


def _selection(kind, args, raw):
    ident = _handle(args["group_handle"], {53})
    row = single._groups(raw).get(ident)
    if row is None or not _sole_plan(row) or not single._positive(args["order_id"]):
        raise ValueError("choose an exact inactive ordinary army plan with all members assigned")
    plan = row["plan"]
    owned = set(raw["owned_state_ids"])
    if plan["order_id"] != args["order_id"] or not set(plan["state_ids"]) <= owned:
        raise ValueError("selected existing order ID or ownership changed")
    if kind == EXTEND:
        additional = args["state_id"]
        if (len(plan["state_ids"]) != 1 or not single._positive(additional)
                or additional not in owned or additional in plan["state_ids"]):
            raise ValueError("extend the existing single-state order with a distinct own controlled state")
        pair = [plan["state_ids"][0], additional]
    elif kind == CANCEL:
        pair = args["state_ids"]
        if not single._integers(pair) or len(pair) != 2 or pair != plan["state_ids"]:
            raise ValueError("cancel must match the exact canonical two-state plan")
    else:
        raise ValueError("unknown two-state area-defense action")
    return row, pair


def bind(kind, target, block, country, date_raw):
    if kind not in PROPOSALS or set(target) != PROPOSALS[kind] or not ready(block.get("capabilities"), kind):
        raise ValueError("two-state area defense requires its opt-in and exact selected target")
    args = {**deepcopy(target), "expected_date": date_raw, "native_state": state(block["state"], country, date_raw),
            "private_evidence": deepcopy(block["private_evidence"])}
    payload(country, kind, args, build=True)
    return args


def payload(country, kind, args, *, build=False):
    if kind not in FIELDS or set(args) != FIELDS[kind]:
        raise ValueError("wrong sealed two-state area-defense fields")
    date = args["expected_date"]
    raw = state(args["native_state"], country, date)
    prior = private_parsed(read_evidence(args["private_evidence"], country, date))
    project(prior, raw, country)
    row, pair = _selection(kind, args, raw)
    positions = prior["area_defense_positions_private"]
    if any(member not in positions or positions[member].get("path") or positions[member].get("execute_order")
           for member in row["member_handles"]):
        raise ValueError("ordinary army must still be stationary on the frozen save")
    plan = row["plan"]
    verb = "build" if build else "normalPost"
    action = "extend" if kind == EXTEND else "cancel_two"
    wire = [verb, country, date, action, row["group_handle"], plan["order_id"], *pair,
            plan["settings"], ",".join(row["member_handles"])]
    return OPERATION, " ".join(map(str, wire))


def matches_receipt(kind, args, receipt, *, posted):
    raw = args["native_state"]
    row, pair = _selection(kind, args, raw)
    expected = {
        **row, "operation": OPERATION, "scope": SCOPE, "ok": True, "paused": True, "played": True,
        "country": raw["country"], "date_raw": args["expected_date"], "state_ids": pair,
        "order_id": row["plan"]["order_id"], "settings": row["plan"]["settings"],
        "action": "extend" if kind == EXTEND else "cancel_two",
        "constructed_verified": True, "can_execute": True, "probe_snapshot_unchanged": True,
        "posted": posted, "queue_accepted": posted, "effect_verified": False,
    }
    return isinstance(receipt, dict) and all(
        key in receipt and type(receipt[key]) is type(value) and receipt[key] == value for key, value in expected.items()
    )


def resources(kind, args):
    return [("army.organization", None), ("army.plan", None)]


def baseline(kind, args, current):
    old = args["native_state"]
    if state(current, old["country"], args["expected_date"]) != old:
        raise ValueError("complete own army and state baseline changed")


def _witness(kind, before, pair):
    return {
        "effect": "extended" if kind == EXTEND else "cancelled",
        "group_handle": before["group_handle"], "theatre_handle": before["theatre_handle"],
        "member_handles": deepcopy(before["member_handles"]), "order_id": before["plan"]["order_id"],
        "settings": before["plan"]["settings"], "state_ids": sorted(pair),
    }


def _holds(kind, row, witness):
    if not single._available(row) or any(row[k] != witness[k] for k in ("group_handle", "theatre_handle", "member_handles")):
        return False
    if kind == CANCEL:
        return row["plan"] is None
    plan = row["plan"]
    return _sole_plan(row) and (
        plan["order_id"] == witness["order_id"] and plan["settings"] == witness["settings"]
        and plan["state_ids"] == witness["state_ids"]
    )


def retention_target(kind, args, observed):
    old = args["native_state"]
    current = state(observed, old["country"], args["expected_date"])
    before, pair = _selection(kind, args, old)
    base_rows, current_rows = single._groups(old), single._groups(current)
    key = before["group_handle"]
    if (current["owned_state_ids"] != old["owned_state_ids"] or current_rows.keys() != base_rows.keys()
            or any(row != current_rows[ident] for ident, row in base_rows.items() if ident != key)
            or any(before[field] != current_rows[key][field] for field in single.STABLE_GROUP_FIELDS)):
        raise ValueError("same-hour operation changed other orders, troops or states")
    witness = _witness(kind, before, pair)
    if not _holds(kind, current_rows[key], witness):
        raise ValueError("original two-state order ID, coverage, members or deletion did not match")
    return witness


def effect(kind, args, current, *, before=None, after_clock=False, verified_target=None):
    try:
        old = args["native_state"]
        if not after_clock:
            if before is not None:
                baseline(kind, args, before)
            retention_target(kind, args, current)
            return True
        prior, pair = _selection(kind, args, old)
        witness = _witness(kind, prior, pair)
        current = state(current, old["country"])
        return (verified_target == witness and current["date_raw"] > args["expected_date"]
                and set(witness["state_ids"]) <= set(current["owned_state_ids"])
                and _holds(kind, single._groups(current)[prior["group_handle"]], witness))
    except (KeyError, TypeError, ValueError):
        return False


def saved_checks(kind, args, parsed, *, observed):
    raw = args["native_state"]
    country, date = raw["country"], args["expected_date"]
    try:
        before = read_evidence(args["private_evidence"], country, date)
        if parsed["date"] != before["date"]:
            raise ValueError("normal army effect save must match the frozen hour")
        current = project(parsed, observed, country)
        witness = retention_target(kind, args, current)
        existing = deepcopy(before["settings"]["armies"])
        existing["player"] = country
        actual = single._saved_inventory(parsed, country)
        selected = existing["groups"][witness["group_handle"]]
        if kind == EXTEND:
            selected["orders"][0]["states"] = deepcopy(actual["groups"][witness["group_handle"]]["orders"][0]["states"])
        else:
            selected["orders"] = []
        positions = _positions(parsed, country)
        prior_positions = before["settings"]["positions"]
        if (actual != existing or any(positions.get(member) != prior_positions[member]
                                      for member in witness["member_handles"])):
            raise ValueError("normal save changed unrelated army orders, membership or physical movement")
    except (KeyError, TypeError, ValueError) as error:
        return {"verified": False, "checks": {}, "error": str(error), "troop_movement": None}
    return {
        "verified": True,
        "checks": {"same_date": True, "one_exact_order_or_exact_removal": True,
                   "other_plans_and_full_membership_retained": True, "same_hour_no_division_motion": True},
        "effect": witness,
        "troop_movement": None,
    }


def collections(block, country, date_raw):
    raw = state(block["state"], country, date_raw)
    owned = set(raw["owned_state_ids"])
    candidates = []
    for row in raw["groups"]:
        if not _sole_plan(row):
            continue
        plan = row["plan"]
        covered = plan["state_ids"]
        if len(covered) not in (1, 2) or not set(covered) <= owned:
            continue
        entry = {
            "id": row["group_handle"], "group_handle": row["group_handle"], "country": country,
            "date_raw": date_raw, "order_id": plan["order_id"], "state_ids": list(covered),
            "member_count": len(row["member_handles"]),
        }
        if len(covered) == 1:
            entry.update(available_action=EXTEND, additional_owned_state_ids=sorted(owned - set(covered)))
        else:
            entry["available_action"] = CANCEL
        candidates.append(entry)
    return {"native_army_area_defense_two_targets": candidates}
