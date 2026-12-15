"""Selected-ship detachment and transfer via ordinary co-located naval controls."""
from copy import deepcopy

from native_army_motorization import _handle
import native_navy_fleet_actions as fleet_org
import native_private_fields as evidence
from show_context import native_date_hours

OPERATION = "native_navy_ship_organization_v1"
FLAG = "native_navy_ship_organization"
BLOCK = "navy_ship_organization_native"
SPLIT = "navy.task_force.split"
TRANSFER = "navy.ships.transfer"
FEATURES = {SPLIT: "task_force_split", TRANSFER: "ship_transfer"}
SELECTION = {"source_task_force_handle", "ship_handles"}
PROPOSALS = {SPLIT: SELECTION, TRANSFER: SELECTION | {"destination_task_force_handle"}}
FIELDS = {kind: props | {"expected_date", "native_state", "private_evidence"} for kind, props in PROPOSALS.items()}
SCHEMA = "iron.navy-ship-organization-private.v1"
EVIDENCE_SUBDIRECTORY = "navy_ship_organization"


def ready(status, kind=None):
    keys = (FEATURES[kind],) if kind in FEATURES else FEATURES.values()
    return ((kind is None or kind in FEATURES) and isinstance(status, dict) and status.get("operation") == OPERATION
            and all(status.get(k) is True for k in ("ok", "ready", "normal_command_queue", *keys)))


def _tasks(raw):
    return {t["task_force_handle"]: (fleet["fleet_handle"], t)
            for fleet in raw["fleets"] for t in fleet["task_forces"]}


def state(raw, country, date_raw=None):
    current = fleet_org.state(raw, country, date_raw, operation=OPERATION)
    locations = current.get("locations")
    if (not isinstance(locations, dict) or locations.keys() != _tasks(current).keys()
            or any(type(value) is not int or not 0 < value <= 0xffffffff for value in locations.values())):
        raise ValueError("requires the original locations of the own task forces")
    return current


def project(parsed, raw, country):
    current = state(raw, country, native_date_hours(parsed["date"]))
    if fleet_org._stock(parsed, country) != fleet_org._native_membership(current):
        raise ValueError("normal save differs from native ship and task-force membership")
    return current


def write_evidence(parsed, country, date_raw, path, source_save=None):
    return evidence.seal(SCHEMA, country, parsed["date"], date_raw, fleet_org._stock(parsed, country), path, source_save)


def read_evidence(ref, country, date_raw):
    return evidence.read(ref, SCHEMA, country, date_raw)


private_parsed = fleet_org.private_parsed


def _selection(kind, args, current):
    tasks = _tasks(current)
    source_id = _handle(args["source_task_force_handle"], fleet_org.TASK_TYPES)
    _, source = tasks.get(source_id, (None, None))
    choices = args["ship_handles"]
    if not source or not source["selectable_owner"] or not isinstance(choices, list) or not choices:
        raise ValueError("select ships in an owned task force")
    selected = [_handle(key, {51}) for key in choices]
    if len(set(selected)) != len(selected) or not set(selected) <= set(source["ships"]):
        raise ValueError("select unique ships that belong to the current source")
    if kind == SPLIT:
        if len(selected) >= len(source["ships"]):
            raise ValueError("splitting must leave at least one ship in the source")
        return source, None, selected
    if kind == TRANSFER:
        target_id = _handle(args["destination_task_force_handle"], fleet_org.TASK_TYPES)
        _, target = tasks.get(target_id, (None, None))
        where = current["locations"]
        if target is not source and target and target["selectable_owner"] and where[source_id] == where[target_id]:
            return source, target, selected
    raise ValueError("the destination must be another own task force at the same current location")


def bind(kind, target, block, country, date_raw):
    if kind not in FIELDS or target.keys() != PROPOSALS[kind] or not ready(block.get("capabilities"), kind):
        raise ValueError("choose an original split or ship transfer")
    args = {**deepcopy(target), "expected_date": date_raw, "native_state": state(block["state"], country, date_raw),
            "private_evidence": deepcopy(block["private_evidence"])}
    payload(country, kind, args, build=True)
    return args


def payload(country, kind, args, *, build=False):
    if kind not in FIELDS or args.keys() != FIELDS[kind]:
        raise ValueError("wrong frozen ship selection fields")
    date = args["expected_date"]
    current = project(private_parsed(read_evidence(args["private_evidence"], country, date)), args["native_state"], country)
    source, target, selected = _selection(kind, args, current)
    source_id = source["task_force_handle"]
    destination_id = target["task_force_handle"] if target else "0x0"
    args_wire = ["build" if build else "normalPost", "split" if kind == SPLIT else "transfer",
                 country, str(date), str(current["locations"][source_id]), source_id, ",".join(source["ships"]),
                 destination_id, ",".join(target["ships"]) if target and target["ships"] else "-", ",".join(selected)]
    return OPERATION, " ".join(args_wire)


def matches_receipt(kind, args, receipt, *, posted):
    if kind not in FIELDS or not isinstance(receipt, dict):
        return False
    raw = args["native_state"]
    source, target, selected = _selection(kind, args, raw)
    source_id = source["task_force_handle"]
    expected = dict(ok=True, operation=OPERATION, country=raw["country"], date_raw=raw["date_raw"], paused=True,
                    played=True, action="split" if kind == SPLIT else "transfer", location_province=raw["locations"][source_id],
                    source_task_force=source_id, destination_task_force=target["task_force_handle"] if target else "0x0",
                    selected_ships=selected, constructed_verified=True, can_execute=True, posted=posted,
                    queue_accepted=posted, organization_effect=None)
    return all(key in receipt and type(receipt[key]) is type(value) and receipt[key] == value
               for key, value in expected.items())


def resources(kind, args):
    task_fields = ["source_task_force_handle"]
    if kind == TRANSFER:
        task_fields.append("destination_task_force_handle")
    return [("navy.organization", None), *(("navy.command", int(args[k], 16) >> 32) for k in task_fields)]


def baseline(kind, args, current):
    prior = args["native_state"]
    if kind not in FIELDS or state(current, prior["country"], args["expected_date"]) != prior:
        raise ValueError("own ship roster or task locations changed before Post")


def retention_target(kind, args, current):
    before = args["native_state"]
    after = state(current, before["country"], args["expected_date"])
    source, target, selected = _selection(kind, args, before)
    owner_before, owner_after = _tasks(before), _tasks(after)
    source_id = source["task_force_handle"]
    parent_id = owner_before[source_id][0]
    expected = fleet_org._native_membership(before)
    actual = fleet_org._native_membership(after)
    remaining = expected[parent_id][source_id]
    remaining["ships"] = sorted(set(remaining["ships"]) - set(selected))
    if not remaining["ships"] and source_id not in owner_after:
        del expected[parent_id][source_id]
        if not expected[parent_id] and parent_id not in actual:
            del expected[parent_id]

    if target is None:
        created = owner_after.keys() - owner_before.keys()
        if len(created) != 1:
            raise ValueError("the original split did not create one new task force")
        destination, = created
        destination_parent = parent_id
        expected[parent_id][destination] = {"selectable_owner": True, "ships": sorted(selected)}
    else:
        destination = target["task_force_handle"]
        destination_parent = owner_before[destination][0]
        receiver = expected[destination_parent][destination]
        receiver["ships"] = sorted([*receiver["ships"], *selected])

    location = before["locations"][source_id]
    if expected != actual or after["locations"].get(destination) != location:
        raise ValueError("only selected ships may transfer, to the exact destination and with no location change")
    return {"destination_task_force": destination, "destination_fleet": destination_parent, "ship_handles": selected,
            "location_province": location, "source_task_force_removed": source_id not in owner_after}


def effect(kind, args, current, *, before=None, after_clock=False, verified_target=None):
    try:
        if not after_clock:
            if before is not None:
                baseline(kind, args, before)
            retention_target(kind, args, current)
            return True
        after = state(current, args["native_state"]["country"])
        if (after["date_raw"] <= args["expected_date"] or not isinstance(verified_target, dict)
                or args["ship_handles"] != verified_target.get("ship_handles")
                or (kind == TRANSFER and args["destination_task_force_handle"] != verified_target.get("destination_task_force"))):
            return False
        parent, task = _tasks(after).get(verified_target["destination_task_force"], (None, None))
        return (task is not None and parent == verified_target["destination_fleet"]
                and set(verified_target["ship_handles"]) <= set(task["ships"]))
    except (KeyError, TypeError, ValueError):
        return False


def saved_checks(kind, args, parsed, *, observed):
    country, date = args["native_state"]["country"], args["expected_date"]
    prior = read_evidence(args["private_evidence"], country, date)
    current = project(parsed, observed, country)
    target = retention_target(kind, args, current)
    checks = {"same_date": parsed["date"] == prior["date"], "exact_ship_membership": True}
    return {"verified": all(checks.values()), "checks": checks, "target": target}


def collections(block, country, date_raw):
    raw = state(block["state"], country, date_raw)
    tasks = _tasks(raw)
    own = {key: (parent, row) for key, (parent, row) in tasks.items() if row["selectable_owner"]}
    locations = raw["locations"]
    return [{"id": key, "task_force_handle": key, "fleet_handle": parent, "location_province": locations[key],
             "ship_handles": list(row["ships"]), "split_available": len(row["ships"]) > 1,
             "co_located_task_forces": [other for other in own if other != key and locations[other] == locations[key]],
             "country": country, "date_raw": date_raw} for key, (parent, row) in own.items()]
