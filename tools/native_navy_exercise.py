"""Enable ordinary exercise for a docked own task force; stop via the normal Hold order."""
from copy import deepcopy

from native_army_motorization import _handle, _saved_handle
from native_navy_repair_order import _path, _unsigned
from native_navy_ship_repair import _saved_strength, _task_handle
import native_private_fields as evidence
from naval_air_actions import fleets, items, many, task_forces
from show_context import native_date_hours


OPERATION = "native_navy_exercise_v1"
FLAG = "native_navy_exercise"
BLOCK = "navy_exercise_native"
START, STOP = "navy.exercise.start", "navy.exercise.stop"
FEATURES = {START:"exercise_start", STOP:"exercise_stop"}
PROPOSALS = {kind:{"task_force_handle"} for kind in FEATURES}
FIELDS = {kind:target | {"expected_date","native_state","private_evidence"} for kind,target in PROPOSALS.items()}
ACTIONS = {START:"start", STOP:"stop"}
MISSIONS = {START:7, STOP:0}
SCOPE = "played_own_ordinary_task_force_training"
SCHEMA = "iron.navy-exercise-private.v1"
EVIDENCE_SUBDIRECTORY = "navy_exercise"
IDS = {51,61}
TASK_BOOLEANS = ("until_regular","own_port","detached","can_start","can_stop")
TASK_INTEGERS = ("location","fleet_home","mission","repair_state","repair_target")
TASK_FIELDS = {"task_force_handle","fleet_handle","path","fleet_regions","ships",*TASK_BOOLEANS,*TASK_INTEGERS}
SHIP_FIELDS = {"handle","hp_raw","max_hp_raw","damage_raw"}
STOCK_FIELDS = {
    "fleet_handle","fleet_home","location","mission","until_regular","detached","repair_target","path","fleet_regions",
}


def ready(status, kind=None):
    flags = FEATURES.values() if kind is None else (FEATURES[kind],) if kind in FEATURES else ()
    return (
        bool(flags) and isinstance(status, dict) and status.get("operation") == OPERATION
        and status.get("training_mission") == 7 and status.get("hold_mission") == 0
        and status.get("shift_supported") is False
        and all(status.get(field) is True for field in ("ok","ready","normal_command_queue",*flags))
    )


def _ordinary(row):
    return not row["detached"] and not row["repair_state"] and not row["repair_target"] and not row["until_regular"]


def state(raw, country, date_raw=None):
    if (
        not isinstance(raw, dict) or raw.get("operation") != OPERATION or raw.get("scope") != SCOPE
        or raw.get("country") != country or raw.get("ok") is not True or raw.get("paused") is not True
        or raw.get("played") is not True or type(raw.get("date_raw")) is not int or raw["date_raw"] <= 0
        or (date_raw is not None and raw["date_raw"] != date_raw) or not isinstance(raw.get("tasks"),list)
    ):
        raise ValueError("exercise requires the current paused own fleet inventory")
    current = deepcopy(raw)
    task_ids, ship_ids = set(), set()
    for row in current["tasks"]:
        if (
            not isinstance(row, dict) or row.keys() != TASK_FIELDS
            or any(type(row[field]) is not bool for field in TASK_BOOLEANS)
            or not isinstance(row["ships"],list)
        ):
            raise ValueError("incomplete owned task-force exercise row")
        handle = _handle(row["task_force_handle"], IDS)
        _handle(row["fleet_handle"], {61})
        if handle in task_ids:
            raise ValueError("duplicate owned task force")
        task_ids.add(handle)
        for field in TASK_INTEGERS:
            _unsigned(row[field])
        _path(row["path"])
        _path(row["fleet_regions"])
        for ship in row["ships"]:
            if (
                not isinstance(ship,dict) or ship.keys() != SHIP_FIELDS
                or any(type(ship[field]) is not int or ship[field] < 0 for field in SHIP_FIELDS - {"handle"})
                or not ship["max_hp_raw"]
            ):
                raise ValueError("incomplete or invalid own ship")
            ship_handle = _handle(ship["handle"], {51})
            if ship_handle in ship_ids:
                raise ValueError("duplicate own ship")
            ship_ids.add(ship_handle)
        initial = (row["mission"] in (0, 8) and row["own_port"] and bool(row["location"])
                   and not row["path"] and not row["fleet_regions"]
                   and all(ship["hp_raw"] == ship["max_hp_raw"] and not ship["damage_raw"] for ship in row["ships"]))
        if (
            ((row["can_start"] or row["can_stop"]) and (not _ordinary(row) or not row["ships"]))
            or (row["can_start"] and not initial)
            or (row["can_stop"] and row["mission"] != 7)
        ):
            raise ValueError("invalid exercise start or ordinary Hold gate")
        row["ships"].sort(key=lambda ship:int(ship["handle"],16))
    current["tasks"].sort(key=lambda row:int(row["task_force_handle"],16))
    return current


def _stock(parsed, country):
    if "navy_exercise_private" in parsed:
        return parsed["navy_exercise_private"]
    rows = {}
    for fleet in fleets(parsed, country).values():
        fleet_handle = _saved_handle(fleet["id"], 61)
        for task in task_forces(fleet).values():
            handle = _task_handle(task["id"])
            if handle in rows or task["logical_country"] != country:
                raise ValueError("normal save does not contain one own task-force identity")
            mission = task["mission"]
            row = {
                "fleet_handle":fleet_handle, "fleet_home":_unsigned(fleet.get("home_base",0)),
                "location":_unsigned(task["location"]), "mission":_unsigned(mission["mission"]),
                "until_regular":mission.get("stop_training_at_max_xp",False),
                "detached":bool(task.get("repair_parent")), "repair_target":_unsigned(task.get("repair_target",0)),
                "path":_path(items(task.get("path"))), "fleet_regions":_path(items(fleet.get("strategic_region"))),
                "ships":{_saved_handle(ship["id"],51):_saved_strength(ship["strength"])
                         for ship in many(task.get("ship"))},
            }
            if type(row["until_regular"]) is not bool:
                raise ValueError("normal naval exercise mode is not a boolean")
            rows[handle] = row
    own = parsed["countries"][country]
    fuel = own.get("fuel_status", {})
    telemetry = {key:fuel[key] for key in ("fuel","fuel_gain","fuel_cost","fuel_consumer_data") if key in fuel}
    telemetry["navy_experience"] = own.get("experience_status",{}).get("navy_experience")
    return {"player":parsed["player"],"tasks":rows,"telemetry":telemetry}


def _native_stock(current):
    return {
        row["task_force_handle"]:{
            **{key:row[key] for key in STOCK_FIELDS},
            "ships":{ship["handle"]:ship["hp_raw"] for ship in row["ships"]},
        } for row in current["tasks"]
    }


def project(parsed, raw, country):
    current = state(raw, country, native_date_hours(parsed["date"]))
    if _stock(parsed,country)["tasks"] != _native_stock(current):
        raise ValueError("matching save differs from live naval ownership, exercise mode, force position, or strength")
    return current


def write_evidence(parsed, country, date_raw, path, source_save=None):
    return evidence.seal(SCHEMA, country, parsed["date"], date_raw, _stock(parsed,country), path, source_save)


def read_evidence(ref, country, date_raw):
    return evidence.read(ref, SCHEMA, country, date_raw)


def private_parsed(value):
    return {"date":value["date"],"navy_exercise_private":value["settings"]}


def _rows(raw):
    return {row["task_force_handle"]:row for row in raw["tasks"]}


def _selected(kind, args, raw):
    row = _rows(raw).get(_handle(args["task_force_handle"], IDS))
    if row is None or not row["can_" + ACTIONS[kind]]:
        raise ValueError("choose an own eligible docked fleet or an ongoing ordinary exercise to stop")
    return row


def bind(kind, target, block, country, date_raw):
    if kind not in PROPOSALS or set(target) != PROPOSALS[kind] or not ready(block.get("capabilities"),kind):
        raise ValueError("choose an exact own task force for ordinary exercise or Hold")
    args = {
        **target,"expected_date":date_raw,"native_state":state(block["state"],country,date_raw),
        "private_evidence":deepcopy(block["private_evidence"]),
    }
    payload(country,kind,args,build=True)
    return args


def payload(country, kind, args, *, build=False):
    if kind not in FIELDS or set(args) != FIELDS[kind] or type(args["expected_date"]) is not int:
        raise ValueError("wrong frozen naval exercise fields")
    date = args["expected_date"]
    raw = project(private_parsed(read_evidence(args["private_evidence"],country,date)),args["native_state"],country)
    if raw["date_raw"] != date:
        raise ValueError("normal-save source and selected date differ")
    row = _selected(kind,args,raw)
    verb = ("build" if build else "post") + ACTIONS[kind].capitalize()
    return OPERATION, f"{verb} {country} {date} {row['fleet_handle']} {row['task_force_handle']} {row['location']}"


def matches_receipt(kind, args, receipt, *, posted):
    if kind not in FIELDS or not isinstance(receipt,dict):
        return False
    raw = args["native_state"]
    row = _selected(kind,args,raw)
    expected = {
        "ok":True,"operation":OPERATION,"scope":SCOPE,"country":raw["country"],"date_raw":args["expected_date"],
        "paused":True,"played":True,"action":ACTIONS[kind],"fleet_handle":row["fleet_handle"],
        "task_force_handle":row["task_force_handle"],"location_before":row["location"],"mission_before":row["mission"],
        "mission":MISSIONS[kind],"until_regular":False,"ordinary_flag":True,"constructed_verified":True,
        "stock_mission_gate":True,"can_execute":True,"posted":posted,"queue_accepted":posted,"exercise_effect":None,
    }
    return all(key in receipt and type(receipt[key]) is type(value) and receipt[key] == value
               for key,value in expected.items())


def resources(kind, args):
    return [("navy.task_force",args["task_force_handle"])]


def baseline(kind, args, raw):
    old = args["native_state"]
    if kind not in FIELDS or state(raw,old["country"],args["expected_date"]) != old:
        raise ValueError("task forces, ships, or normal naval activity changed before Post")


def _target(kind, row):
    return {
        "task_force_handle":row["task_force_handle"],"fleet_handle":row["fleet_handle"],
        "mission":MISSIONS[kind],"until_regular":False,"ships":[ship["handle"] for ship in row["ships"]],
    }


def _retained(row, target):
    return (
        [ship["handle"] for ship in row["ships"]] == target["ships"]
        and all(row[key] == target[key] for key in ("fleet_handle","mission","until_regular"))
    )


def retention_target(kind, args, observed):
    old = args["native_state"]
    source = _selected(kind,args,old)
    target = _target(kind,source)
    current = state(observed,old["country"],args["expected_date"])
    prior, actual = _rows(old), _rows(current)
    handle = target["task_force_handle"]
    allowed = {"mission","own_port","location","path","can_start","can_stop"}
    if (
        prior.keys() != actual.keys() or not _retained(actual[handle],target)
        or any(prior[key] != actual[key] for key in prior if key != handle)
        or any(source[key] != actual[handle][key] for key in TASK_FIELDS - allowed)
    ):
        raise ValueError("only the target mission and its stock movement may change while paused")
    return target


def effect(kind, args, current, *, before=None, after_clock=False, verified_target=None):
    try:
        old = args["native_state"]
        if not after_clock:
            if before is not None:
                baseline(kind,args,before)
            retention_target(kind,args,current)
            return True
        target = _target(kind,_selected(kind,args,old))
        after = state(current,old["country"])
        return (target == verified_target and after["date_raw"] > args["expected_date"]
                and _retained(_rows(after)[target["task_force_handle"]],target))
    except (KeyError,TypeError,ValueError):
        return False


def saved_checks(kind, args, parsed, *, observed):
    country, date = args["native_state"]["country"], args["expected_date"]
    before = read_evidence(args["private_evidence"],country,date)
    live = project(parsed,observed,country)
    target = retention_target(kind,args,live)
    saved = _stock(parsed,country)
    after = saved["tasks"][target["task_force_handle"]]
    expected = deepcopy(before["settings"]["tasks"])
    scope = expected[target["task_force_handle"]]
    scope.update(mission=target["mission"],location=after["location"],path=after["path"])
    checks = {
        "same_date_and_actor":parsed["date"] == before["date"] and saved["player"] == country,
        "only_selected_ordinary_mission_and_route":saved["tasks"] == expected,
    }
    return {"verified":all(checks.values()),"checks":checks,"target":target,
            "observed_route":{"province":after["location"],"path":after["path"]},
            "own_fuel_and_experience":{"before":before["settings"]["telemetry"],"after":saved["telemetry"]}}


def saved_retention(kind, args, parsed, *, verified_target):
    country = args["native_state"]["country"]
    target = _target(kind,_selected(kind,args,args["native_state"]))
    saved = _stock(parsed,country)["tasks"].get(target["task_force_handle"],{})
    return (
        target == verified_target and native_date_hours(parsed["date"]) > args["expected_date"]
        and all(saved.get(key) == target[key] for key in ("fleet_handle","mission","until_regular"))
        and set(saved.get("ships",{})) == set(target["ships"])
    )


def collections(block, country, date_raw):
    current = state(block["state"],country,date_raw)
    return [{
        "id":row["task_force_handle"],"task_force_handle":row["task_force_handle"],"fleet_handle":row["fleet_handle"],
        "country":country,"date_raw":date_raw,"mission":row["mission"],"province_id":row["location"],
        "available_action":START if row["can_start"] else STOP,
    } for row in current["tasks"] if row["can_start"] or row["can_stop"]]
