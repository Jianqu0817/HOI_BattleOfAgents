"""Current-player fleet creation and task-force reassignment on the normal queue."""
from copy import deepcopy

from native_army_motorization import _handle, _saved_handle
import native_private_fields as evidence
from naval_air_actions import fleets as saved_fleets, many, task_forces
from show_context import native_date_hours

OPERATION = "native_navy_organization_v6"
FLAG = "native_navy_organization"
BLOCK = "navy_organization_native"
CREATE = "navy.fleet.create"
REASSIGN = "navy.fleet.reassign"
FEATURES = {CREATE: "fleet_creation", REASSIGN: "fleet_reassignment"}
SELECTION = {"source_fleet_handle", "task_force_handles"}
PROPOSALS = {CREATE: SELECTION, REASSIGN: SELECTION | {"destination_fleet_handle"}}
FIELDS = {kind: fields | {"expected_date", "native_state", "private_evidence"} for kind, fields in PROPOSALS.items()}
SCHEMA = "iron.navy-organization-private.v1"
EVIDENCE_SUBDIRECTORY = "navy_organization"
FLEET_FIELDS = {"fleet_handle", "theatre_handle", "reserve", "task_forces"}
TASK_FIELDS = {"task_force_handle", "selectable_owner", "ships"}
TASK_TYPES = {51, 61}


def ready(status, kind=None):
    features = (FEATURES[kind],) if kind in FEATURES else FEATURES.values()
    return ((kind is None or kind in FEATURES) and isinstance(status, dict) and status.get("operation") == OPERATION
            and all(status.get(key) is True for key in ("ok", "ready", "normal_command_queue", *features)))


def state(raw, country, date_raw=None, *, operation=OPERATION):
    if (not isinstance(raw, dict) or raw.get("operation") != operation or raw.get("country") != country
            or any(raw.get(key) is not True for key in ("ok", "paused", "played"))
            or type(raw.get("date_raw")) is not int or raw["date_raw"] <= 0
            or (date_raw is not None and raw["date_raw"] != date_raw) or not isinstance(raw.get("fleets"), list)):
        raise ValueError("requires the current paused country's fleet inventory")
    fleet_ids, task_ids, ship_ids = set(), set(), set()
    for fleet in raw["fleets"]:
        if (not isinstance(fleet, dict) or fleet.keys() != FLEET_FIELDS or type(fleet["reserve"]) is not bool
                or not isinstance(fleet["task_forces"], list)):
            raise ValueError("incomplete navy fleet")
        fleet_id = _handle(fleet["fleet_handle"], {61})
        if fleet["theatre_handle"] != "0x0":
            _handle(fleet["theatre_handle"], {68})
        if fleet_id in fleet_ids:
            raise ValueError("duplicate own fleet")
        fleet_ids.add(fleet_id)
        for task in fleet["task_forces"]:
            if (not isinstance(task, dict) or task.keys() != TASK_FIELDS or type(task["selectable_owner"]) is not bool
                    or not isinstance(task["ships"], list)):
                raise ValueError("incomplete task force")
            task_id = _handle(task["task_force_handle"], TASK_TYPES)
            if task_id in task_ids:
                raise ValueError("duplicate own task force")
            task_ids.add(task_id)
            for ship_id in task["ships"]:
                _handle(ship_id, {51})
                if ship_id in ship_ids:
                    raise ValueError("duplicate own ship")
                ship_ids.add(ship_id)
    # Preserve original roster and member order for the frozen native wire.
    return deepcopy(raw)


def _by_fleet(current):
    return {row["fleet_handle"]: row for row in current["fleets"]}


def _native_tasks(fleet):
    return {t["task_force_handle"]: {"selectable_owner": t["selectable_owner"],
                                     "ships": sorted(t["ships"])} for t in fleet["task_forces"]}


def _native_membership(current):
    return {key: _native_tasks(fleet) for key, fleet in _by_fleet(current).items()}


def _stock(parsed, country):
    if "navy_organization_private" in parsed:
        return parsed["navy_organization_private"]
    result = {}
    for fleet in saved_fleets(parsed, country).values():
        key = _saved_handle(fleet["id"], 61)
        members = {}
        for task in task_forces(fleet).values():
            identity = task["id"]
            task_id = _handle(_saved_handle(identity, identity["type"]), TASK_TYPES)
            if "logical_country" not in task:
                raise ValueError("saved task force lacks the native owner")
            members[task_id] = {"selectable_owner": task["logical_country"] == country,
                                "ships": sorted(_saved_handle(ship["id"], 51) for ship in many(task.get("ship")))}
        result[key] = members
    return result


def project(parsed, raw, country):
    current = state(raw, country, native_date_hours(parsed["date"]))
    if _stock(parsed, country) != _native_membership(current):
        raise ValueError("normal save differs from original fleets, task forces or ship membership")
    return current


def write_evidence(parsed, country, date_raw, path, source_save=None):
    return evidence.seal(SCHEMA, country, parsed["date"], date_raw, _stock(parsed, country), path, source_save)


def read_evidence(ref, country, date_raw):
    return evidence.read(ref, SCHEMA, country, date_raw)


def private_parsed(value):
    return {"date": value["date"], "navy_organization_private": value["settings"]}


def _selected(kind, args, current):
    roster = _by_fleet(current)
    source_id = _handle(args["source_fleet_handle"], {61})
    source = roster.get(source_id)
    handles = args["task_force_handles"]
    if not source or not isinstance(handles, list) or not 1 <= len(handles) <= 256:
        raise ValueError("choose task forces from an existing own fleet")
    selected = [_handle(handle, TASK_TYPES) for handle in handles]
    own = {t["task_force_handle"] for t in source["task_forces"] if t["selectable_owner"]}
    if len(selected) != len(set(selected)) or not set(selected) <= own:
        raise ValueError("choose unique own task forces in their current source fleet")
    if kind == CREATE and source["theatre_handle"] != "0x0":
        return source, None, selected
    if kind == REASSIGN:
        destination = roster.get(_handle(args["destination_fleet_handle"], {61}))
        if destination is not None and destination is not source and not destination["reserve"]:
            return source, destination, selected
    raise ValueError("choose a normal source theatre or a different non-reserve own fleet")


def bind(kind, target, block, country, date_raw):
    if kind not in PROPOSALS or target.keys() != PROPOSALS[kind] or not ready(block.get("capabilities"), kind):
        raise ValueError("invalid native fleet organization proposal")
    bound = {**deepcopy(target), "expected_date": date_raw, "native_state": state(block["state"], country, date_raw),
             "private_evidence": deepcopy(block["private_evidence"])}
    payload(country, kind, bound, build=True)
    return bound


def payload(country, kind, args, *, build=False):
    if kind not in FIELDS or args.keys() != FIELDS[kind]:
        raise ValueError("wrong frozen fleet organization fields")
    date = args["expected_date"]
    current = project(private_parsed(read_evidence(args["private_evidence"], country, date)), args["native_state"], country)
    source, target, selected = _selected(kind, args, current)
    verb = "build" if build else "normalPost"
    action = "create" if kind == CREATE else "reassign"
    def member_wire(fleet):
        return ",".join(task["task_force_handle"] for task in fleet["task_forces"]) or "-"
    wire = [verb, action, country, str(date), ",".join(_by_fleet(current)), source["fleet_handle"], member_wire(source)]
    if target is not None:
        wire.extend((target["fleet_handle"], member_wire(target)))
    wire.append(",".join(selected))
    return OPERATION, " ".join(wire)


def matches_receipt(kind, args, receipt, *, posted):
    if kind not in FIELDS or not isinstance(receipt, dict):
        return False
    current = args["native_state"]
    source, target, selected = _selected(kind, args, current)
    expected = dict(ok=True, operation=OPERATION, country=current["country"], date_raw=current["date_raw"],
                    paused=True, played=True, action="create" if kind == CREATE else "reassign",
                    source_fleet=source["fleet_handle"], destination_fleet=target["fleet_handle"] if target else "0x0",
                    selected_tasks=selected, source_may_become_empty=len(source["task_forces"]) == len(selected),
                    constructed_verified=True, can_execute=True, posted=posted, queue_accepted=posted, organization_effect=None)
    return all(key in receipt and type(receipt[key]) is type(value) and receipt[key] == value
               for key, value in expected.items())


def resources(kind, args):
    return [("navy.organization", None), *(("navy.command", int(task, 16) >> 32) for task in args["task_force_handles"])]


def baseline(kind, args, current):
    prior = args["native_state"]
    if kind not in FIELDS or state(current, prior["country"], args["expected_date"]) != prior:
        raise ValueError("own fleet or task-force membership changed before posting")


def retention_target(kind, args, current):
    before = args["native_state"]
    after = state(current, before["country"], args["expected_date"])
    source, target, selected = _selected(kind, args, before)
    source_id = source["fleet_handle"]
    known, actual = _by_fleet(before), _by_fleet(after)
    expected_theatres = {key: row["theatre_handle"] for key, row in known.items()}
    expected = _native_membership(before)
    members = expected[source_id]
    transferred = {key: members.pop(key) for key in selected}
    if not members and source_id not in actual:
        # The old empty fleet may be retained or removed by the normal command.
        del expected[source_id]
        del expected_theatres[source_id]
    if target is None:
        additions = set(actual) - set(known)
        if len(additions) != 1:
            raise ValueError("the stock command did not yield one new fleet")
        destination, = additions
        expected[destination] = transferred
        expected_theatres[destination] = source["theatre_handle"]
    else:
        destination = target["fleet_handle"]
        expected[destination].update(transferred)
    if (expected != _native_membership(after) or expected_theatres != {key: row["theatre_handle"] for key, row in actual.items()}):
        raise ValueError("only the selected task forces may change fleet; their ships must stay with them")
    return {"destination_fleet": destination, "task_force_handles": selected,
            "source_fleet_removed": source_id not in actual}


def effect(kind, args, current, *, before=None, after_clock=False, verified_target=None):
    try:
        if not after_clock:
            if before is not None:
                baseline(kind, args, before)
            retention_target(kind, args, current)
            return True
        after = state(current, args["native_state"]["country"])
        if (after["date_raw"] <= args["expected_date"] or not isinstance(verified_target, dict)
                or args["task_force_handles"] != verified_target.get("task_force_handles")
                or (kind == REASSIGN and args["destination_fleet_handle"] != verified_target.get("destination_fleet"))):
            return False
        roster = _by_fleet(after)
        destination = roster.get(verified_target["destination_fleet"])
        return destination is not None and set(verified_target["task_force_handles"]) <= _native_tasks(destination).keys()
    except (KeyError, TypeError, ValueError):
        return False


def saved_checks(kind, args, parsed, *, observed):
    country, date = args["native_state"]["country"], args["expected_date"]
    prior = read_evidence(args["private_evidence"], country, date)
    live = project(parsed, observed, country)
    target = retention_target(kind, args, live)
    checks = {"same_date": parsed["date"] == prior["date"], "exact_fleet_and_ship_membership": True}
    return {"verified": all(checks.values()), "checks": checks, "target": target}


def collections(block, country, date_raw):
    current = state(block["state"], country, date_raw)
    return [{"id": row["fleet_handle"], "fleet_handle": row["fleet_handle"], "theatre_handle": row["theatre_handle"],
             "accepts_task_forces": not row["reserve"],
             "creation_available": row["theatre_handle"] != "0x0" and any(t["selectable_owner"] for t in row["task_forces"]),
             "task_forces": [{"task_force_handle": task["task_force_handle"], "ship_count": len(task["ships"])}
                             for task in row["task_forces"] if task["selectable_owner"]],
             "country": country, "date_raw": date_raw} for row in current["fleets"]]
