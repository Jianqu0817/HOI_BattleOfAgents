"""Original national construction repair type order, separate from queue line priority."""
from copy import deepcopy

from army_actions import items
from native_logistics_construction_actions import _records
import native_private_fields as evidence
import native_province_construction as construction

OPERATION = "native_repair_priority_v1"
FLAG = "native_repair_priority"
BLOCK = "repair_priority_native"
ADD = "construction.repair_priority.add"
REMOVE = "construction.repair_priority.remove"
PROPOSALS = {ADD: {"line_handle"}, REMOVE: {"building_type_id"}}
FEATURES = {ADD: "repair_priority_add", REMOVE: "repair_priority_remove"}
FIELDS = {kind: target | {"expected_date", "native_state", "private_evidence"}
          for kind, target in PROPOSALS.items()}
SCHEMA = "iron.repair-priority-private.v1"
EVIDENCE_SUBDIRECTORY = "repair_priority"
RAILWAY_GUN = 0x4D14


def ready(status, kind=None):
    return (
        isinstance(status, dict)
        and status.get("operation") == OPERATION
        and status.get("repair_cancel") is False
        and all(status.get(key) is True for key in ("ok", "ready", "normal_command_queue", "type_scope"))
        and all(status.get(key) is True for key in (FEATURES.values() if kind is None else [FEATURES.get(kind)]))
    )


def _positive(value):
    return type(value) is int and value > 0


def state(raw, country, date_raw=None):
    if (not isinstance(raw, dict) or raw.get("country") != country
            or (date_raw is not None and raw.get("date_raw") != date_raw)):
        raise ValueError("repair priority requires the same owned paused country and date")
    lines = {row["handle"]: row for row in construction._snapshot(raw, operation=OPERATION)}
    types, keys = set(), set()
    for entry in raw["repair_order"]:
        ident, name = entry["building_type_id"], entry["building"]
        if not _positive(ident) or not isinstance(name, str) or not name or ident in types or name in keys:
            raise ValueError("original repair order requires unique named building types")
        types.add(ident)
        keys.add(name)
    handles = set()
    for row in raw["repairs"]:
        handle = construction._handle(row["line_handle"])
        line = lines.get(handle)
        if (handle in handles or line is None or line["kind"] != "building_construction"
                or line["amount_raw"] != 0 or row["location_kind"] not in ("state", "province")
                or not _positive(row["location_id"]) or not _positive(row["building_type_id"])
                or not isinstance(row["building"], str) or not row["building"]
                or not _positive(row["to_repair"]) or not _positive(row["built_levels"])
                or row["to_repair"] > row["built_levels"]
                or line["reference"] != {"location_kind": row["location_kind"], "location_id": row["location_id"],
                                        "building_type_id": row["building_type_id"], "slot_id": 0}):
            raise ValueError("repair line does not match the exact own damaged building")
        handles.add(handle)
    return deepcopy(raw)


def _assets(parsed, country):
    production = parsed["countries"][country]["production"]
    selected = {"states": {}, "provinces": {}}
    for record in _records(production.get("general_lines", {})).values():
        row = record["row"]
        if (record["kind"] != "building" or row.get("amount") != 0
                or not _positive(row.get("to_repair")) or row.get("allied_build") is True):
            continue
        target = row["building"]
        location, building = str(target["location"]), target["template"]
        for collection in selected:
            site = parsed[collection].get(location, {})
            if site.get("controller", country) != country or (
                    collection == "states" and site.get("owner") != country):
                continue
            asset = site.get("buildings", {}).get(building)
            if asset is not None and asset.get("level", 0) > asset.get("healthy_levels", 0):
                output = selected[collection].setdefault(location, {"buildings": {}})
                if collection == "states":
                    output["owner"] = country
                output["buildings"][building] = deepcopy(asset)
    return selected


def _saved_match(parsed, raw):
    country = raw["country"]
    records = construction.saved_queue(raw, parsed, expected_date=parsed["date"], operation=OPERATION)
    production = parsed["countries"][country]["production"]
    if items(production.get("repair_order_priority")) != [entry["building"] for entry in raw["repair_order"]]:
        raise ValueError("normal save repair type order differs from native")
    sites = _assets(parsed, country)
    health = {}
    for repair in raw["repairs"]:
        handle = repair["line_handle"]
        row = records[construction._key(handle)]["row"]
        sid = repair["location_id"]
        name = repair["building"]
        collection = "states" if repair["location_kind"] == "state" else "provinces"
        asset = sites[collection].get(str(sid), {}).get("buildings", {}).get(name)
        if (row.get("to_repair") != repair["to_repair"]
                or row.get("building") != {"location": sid, "template": name}
                or asset is None or asset["level"] != repair["built_levels"]
                or asset["level"] - asset["healthy_levels"] != repair["to_repair"]):
            raise ValueError("normal save missing the genuine damaged asset or exact pure repair line")
        health[handle] = asset
    return records, health


def project(parsed, raw, country):
    checked = state(raw, country)
    _saved_match(parsed, checked)
    return checked


def write_evidence(parsed, country, date_raw, path, source_save=None):
    production = parsed["countries"][country]["production"]
    keys = ("general_lines", "repair_order_priority")
    settings = {
        "player": parsed["player"],
        "production": {key: deepcopy(production[key]) for key in keys if key in production},
        **_assets(parsed, country),
    }
    return evidence.seal(SCHEMA, country, parsed["date"], date_raw, settings, path, source_save)


def read_evidence(ref, country, date_raw):
    return evidence.read(ref, SCHEMA, country, date_raw)


def private_parsed(value):
    saved = value["settings"]
    return {
        "date": value["date"],
        "player": saved["player"],
        "states": saved["states"],
        "provinces": saved["provinces"],
        "countries": {value["country"]: {"production": saved["production"]}},
    }


def _quote(kind, target, raw):
    before = raw["repair_order"]
    if kind == ADD:
        handle = construction._handle(target["line_handle"])
        repair = next((row for row in raw["repairs"] if row["line_handle"] == handle), None)
        if repair is None:
            raise ValueError("select an actual own damaged building repair line")
        ident = repair["building_type_id"]
        new_entry = {"building_type_id": ident, "building": repair["building"]}
        if any(item["building_type_id"] == ident for item in before):
            raise ValueError("that building type is already prioritized")
        action, desired = "add", before + [new_entry]
    elif kind == REMOVE:
        ident = target["building_type_id"]
        if not _positive(ident) or not any(item["building_type_id"] == ident for item in before):
            raise ValueError("select an existing repair priority type")
        action, handle = "remove", None
        desired = [item for item in before if item["building_type_id"] != ident]
    else:
        raise ValueError("unknown repair priority action")
    if ident == RAILWAY_GUN:
        raise ValueError("railway-gun special repair priority is not enabled")
    return action, ident, handle, desired


def bind(kind, target, block, country, date_raw):
    if kind not in PROPOSALS or set(target) != PROPOSALS[kind] or not ready(block.get("capabilities"), kind):
        raise ValueError("repair priority requires opt-in and an exact target-only proposal")
    frozen = state(block["state"], country, date_raw)
    args = {**deepcopy(target), "expected_date": date_raw, "native_state": frozen,
            "private_evidence": deepcopy(block["private_evidence"])}
    payload(country, kind, args, build=True)
    return args


def payload(country, kind, args, *, build=False):
    if kind not in FIELDS or set(args) != FIELDS[kind]:
        raise ValueError("wrong sealed repair priority fields")
    date = args["expected_date"]
    raw = state(args["native_state"], country, date)
    prior = private_parsed(read_evidence(args["private_evidence"], country, date))
    _saved_match(prior, raw)
    action, ident, handle, _ = _quote(kind, args, raw)
    order = [entry["building_type_id"] for entry in raw["repair_order"]]
    count = raw["mixed"]["snapshot"]["queue_count"]
    wire = ["build" if build else "normalPost", country, date, action, count, ident,
            handle if handle is not None else "-", len(order), *order]
    return OPERATION, " ".join(map(str, wire))


def matches_receipt(kind, args, receipt, *, posted):
    raw = args["native_state"]
    action, ident, handle, desired = _quote(kind, args, raw)
    expected = {
        "operation": OPERATION, "ok": True, "country": raw["country"], "date_raw": raw["date_raw"],
        "action": action, "building_type_id": ident, "before_queue_count": raw["mixed"]["snapshot"]["queue_count"],
        "before_order": [entry["building_type_id"] for entry in raw["repair_order"]],
        "built_order": [entry["building_type_id"] for entry in desired],
        "constructed_verified": True, "can_execute": True, "probe_snapshot_unchanged": True,
        "posted": posted, "queue_accepted": posted, "effect_verified": False,
    }
    if handle is not None:
        expected["line_handle"] = handle
    return isinstance(receipt, dict) and all(
        type(receipt.get(key)) is type(value) and receipt[key] == value for key, value in expected.items()
    )


def resources(kind, args):
    return [("construction.queue", None), ("construction.enqueue", None)]


def baseline(kind, args, current):
    old = args["native_state"]
    if state(current, old["country"], args["expected_date"]) != old:
        raise ValueError("complete repair, construction or priority baseline changed")


def retention_target(kind, args, observed):
    old = args["native_state"]
    current = state(observed, old["country"], args["expected_date"])
    action, ident, handle, desired = _quote(kind, args, old)
    if current != dict(old, repair_order=desired):
        raise ValueError("readback did not change only the original ordered repair preference")
    return {"action": action, "building_type_id": ident, "line_handle": handle,
            "repair_order": deepcopy(desired)}


def effect(kind, args, current, *, before=None, after_clock=False, verified_target=None):
    try:
        old = args["native_state"]
        if not after_clock:
            if before is not None:
                baseline(kind, args, before)
            retention_target(kind, args, current)
            return True
        raw = state(current, old["country"])
        action, ident, handle, desired = _quote(kind, args, old)
        witness = {"action": action, "building_type_id": ident, "line_handle": handle, "repair_order": desired}
        return (raw["date_raw"] >= args["expected_date"] and verified_target == witness
                and raw["repair_order"] == desired)
    except (KeyError, TypeError, ValueError):
        return False


def saved_checks(kind, args, parsed, *, observed):
    old = args["native_state"]
    country, date = old["country"], args["expected_date"]
    try:
        prior = private_parsed(read_evidence(args["private_evidence"], country, date))
        if parsed["date"] != prior["date"] or parsed["player"] != country:
            raise ValueError("normal effect save must be the same hour and acting country")
        witness = retention_target(kind, args, observed)
        before_records, before_health = _saved_match(prior, old)
        records, health = _saved_match(parsed, observed)
        if records != before_records or health != before_health:
            raise ValueError("normal save changed the construction queue or actual building damage")
    except (KeyError, TypeError, ValueError) as error:
        return {"verified": False, "checks": {}, "error": str(error), "completed": False}
    return {
        "verified": True,
        "checks": {"same_date": True, "exact_ordered_repair_preference": True,
                   "complete_queue_unchanged": True, "actual_building_damage_unchanged": True},
        "effect": witness,
        "before_damage": before_health,
        "after_damage": health,
        "completed": False,
    }


def collections(block, country, date_raw):
    raw = state(block["state"], country, date_raw)
    order = raw["repair_order"]
    prioritized = {entry["building_type_id"] for entry in order}
    repairs = [
        {"id": row["line_handle"], "country": country, "date_raw": date_raw, **row,
         "can_add_priority": row["building_type_id"] not in prioritized | {RAILWAY_GUN}}
        for row in raw["repairs"]
    ]
    priorities = [
        {"id": row["building_type_id"], "country": country, "date_raw": date_raw, **row,
         "priority": i, "can_remove_priority": row["building_type_id"] != RAILWAY_GUN}
        for i, row in enumerate(order)
    ]
    return {"native_building_repairs": repairs, "native_repair_priority_order": priorities}
