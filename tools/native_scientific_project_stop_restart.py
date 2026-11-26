"""The stock Stop and Restart buttons for one attached, already-paid special project."""
from copy import deepcopy

from native_army_motorization import _handle
import native_private_fields as evidence
from native_scientific_project_start import _amounts, _phase, _saved, _saved_id, _saved_link, _working
from show_context import native_date_hours


OPERATION = "native_scientific_project_stop_restart_v1"
FLAG = "native_scientific_project_stop_restart"
BLOCK = "scientific_project_stop_restart_native"
STOP = "research.special_project.stop"
RESTART = "research.special_project.restart"
FEATURES = {STOP: "stop_research", RESTART: "restart_research"}
PROPOSALS = {kind: {"program_handle", "project_handle"} for kind in FEATURES}
FIELDS = {kind: target | {"expected_date", "native_state", "private_evidence"} for kind, target in PROPOSALS.items()}
SCOPE = "played_own_paid_attached_project"
SCHEMA = "iron.scientific-project-stop-restart-private.v1"
EVIDENCE_SUBDIRECTORY = "scientific_project_stop_restart"
PHASES = {"prototype":0, "completed":1, "stopping":2, "stopped":3}
AFTER_PHASE = {STOP:"stopping", RESTART:"prototype"}
ACTIONS = {STOP:"stop", RESTART:"restart"}
FACILITY_FIELDS = {
    "program_handle", "scientist_handle", "province_id", "controlled", "level", "healthy_levels",
    "partial_health_raw", "active_project",
}
PROJECT_FIELDS = {
    "project_handle", "project_key", "started", "completed", "phase", "phase_code", "can_stop", "can_restart",
    "stop_days_remaining", "stopping_progress_raw",
}
IDENTITY_FIELDS = {"project_handle", "project_key", "started", "completed"}


def ready(status, kind=None):
    flags = FEATURES.values() if kind is None else (FEATURES[kind],) if kind in FEATURES else ()
    return bool(flags) and isinstance(status, dict) and status.get("operation") == OPERATION and all(
        status.get(field) is True for field in ("ok", "ready", "normal_command_queue", *flags)
    )


def _validate_activity(row, active):
    if (
        not isinstance(active, dict) or active.keys() != PROJECT_FIELDS
        or not isinstance(active["project_key"], str) or not active["project_key"].startswith("sp_")
        or active["started"] is not True or active["phase"] not in PHASES
        or type(active["phase_code"]) is not int or active["phase_code"] != PHASES[active["phase"]]
        or active["completed"] is not (active["phase"] == "completed")
        or type(active["can_stop"]) is not bool or type(active["can_restart"]) is not bool
        or (active["can_stop"] and (active["phase"] != "prototype" or not _working(row)))
        or (active["can_restart"] and (active["phase"] != "stopping" or not _working(row)))
    ):
        raise ValueError("stock project phase and offered transitions are inconsistent")
    _handle(active["project_handle"], {86})
    if active["phase"] == "stopping":
        if (
            type(active["stopping_progress_raw"]) is not int or not 0 <= active["stopping_progress_raw"] <= 100000
            or type(active["stop_days_remaining"]) is not int or active["stop_days_remaining"] < 0
        ):
            raise ValueError("stock stopping timer missing")
    elif active["stop_days_remaining"] is not None or active["stopping_progress_raw"] is not None:
        raise ValueError("only a stopping project has a remaining stop time")


def state(raw, country, date_raw=None):
    if (
        not isinstance(raw, dict) or raw.get("operation") != OPERATION or raw.get("scope") != SCOPE
        or raw.get("country") != country or raw.get("ok") is not True or raw.get("paused") is not True
        or raw.get("played") is not True or type(raw.get("date_raw")) is not int or raw["date_raw"] <= 0
        or (date_raw is not None and raw["date_raw"] != date_raw) or not isinstance(raw.get("programs"), list)
        or not _amounts(raw.get("breakthrough_balances_raw"), complete=True)
    ):
        raise ValueError("project transitions require a current paused own facility and breakthrough directory")
    view = deepcopy(raw)
    programs = set()
    for row in view["programs"]:
        if (
            not isinstance(row, dict) or row.keys() != FACILITY_FIELDS or type(row["controlled"]) is not bool
            or any(type(row[key]) is not int or row[key] < 0
                   for key in ("province_id", "level", "healthy_levels", "partial_health_raw"))
            or not row["province_id"] or row["healthy_levels"] > row["level"]
        ):
            raise ValueError("invalid stock facility row")
        handle = _handle(row["program_handle"], {83})
        if handle in programs:
            raise ValueError("duplicate stock facility")
        programs.add(handle)
        if row["scientist_handle"] is not None:
            _handle(row["scientist_handle"], {73})
        if row["active_project"] is not None:
            _validate_activity(row, row["active_project"])
    view["programs"].sort(key=lambda row: int(row["program_handle"], 16))
    return view


def _stock(parsed, country):
    if "scientific_project_stop_restart_private" in parsed:
        return parsed["scientific_project_stop_restart_private"]
    return _saved(parsed, country)


def _project_matches(record, native, facility):
    return (
        isinstance(record, dict)
        and record.get("id") == {"id":int(native["project_handle"],16) >> 32, "type":86}
        and record.get("start") is True and record.get("completed") is native["completed"]
        and record.get("program") == _saved_link(facility)
        and type(record.get("progress", {}).get("current_state")) is int
        and record["progress"]["current_state"] == native["phase_code"]
    )


def project(parsed, raw, country):
    current = state(raw, country, native_date_hours(parsed["date"]))
    stock = _stock(parsed, country)
    programs = {_saved_id(row["program_handle"]):row for row in current["programs"]}
    if programs.keys() != stock["facilities"].keys() or current["breakthrough_balances_raw"] != stock["breakthroughs"]:
        raise ValueError("same-hour stock facility registry or breakthrough balances do not match")
    for handle, row in programs.items():
        facility = stock["facilities"][handle]
        active = row["active_project"]
        saved_program = stock["programs"][handle]
        if (
            (row["province_id"], _saved_id(row["scientist_handle"])) != (facility["province_id"], facility["scientist_id"])
            or any(row[name] != facility.get(name, 0) for name in ("level", "healthy_levels"))
            or (row["partial_health_raw"] == 0) != (facility.get("partial_health", 0) == 0)
            or (active["project_key"] if active else None) != saved_program.get("project")
            or (active and not _project_matches(stock["projects"].get(active["project_key"]), active, row))
        ):
            raise ValueError("same-hour save facility, lead or exact attached project phase differs")
    return current


def write_evidence(parsed, country, date_raw, path, source_save=None):
    return evidence.seal(SCHEMA, country, parsed["date"], date_raw, _stock(parsed, country), path, source_save)


def read_evidence(ref, country, date_raw):
    return evidence.read(ref, SCHEMA, country, date_raw)


def private_parsed(value):
    return {"date":value["date"], "scientific_project_stop_restart_private":value["settings"]}


def _rows(raw):
    return {row["program_handle"]: row for row in raw["programs"]}


def _selected(kind, args, raw):
    facility = _rows(raw).get(_handle(args["program_handle"], {83}))
    selected = _handle(args["project_handle"], {86})
    if facility and (active := facility["active_project"]):
        if active["project_handle"] == selected and active.get("can_" + ACTIONS[kind]):
            return facility, active
    raise ValueError("choose an exact attached project in the phase offered by the stock button")


def bind(kind, target, block, country, date_raw):
    if kind not in PROPOSALS or set(target) != PROPOSALS[kind] or not ready(block.get("capabilities"), kind):
        raise ValueError("choose the ordinary project stop or restart action and two exact handles")
    args = {
        **target, "expected_date":date_raw, "native_state":state(block["state"], country, date_raw),
        "private_evidence":deepcopy(block["private_evidence"]),
    }
    payload(country, kind, args, build=True)
    return args


def payload(country, kind, args, *, build=False):
    if kind not in FIELDS or set(args) != FIELDS[kind] or type(args["expected_date"]) is not int:
        raise ValueError("wrong frozen stock project transition selection")
    date = args["expected_date"]
    raw = project(private_parsed(read_evidence(args["private_evidence"], country, date)), args["native_state"], country)
    if raw["date_raw"] != date:
        raise ValueError("normal-save source and selected date differ")
    facility, active = _selected(kind, args, raw)
    verb = ("build" if build else "post") + ACTIONS[kind].capitalize()
    return OPERATION, f"{verb} {country} {date} {facility['program_handle']} {facility['province_id']} {active['project_handle']}"


def matches_receipt(kind, args, receipt, *, posted):
    if kind not in FIELDS or not isinstance(receipt, dict):
        return False
    raw = args["native_state"]
    facility, active = _selected(kind, args, raw)
    expected = {
        "ok":True, "operation":OPERATION, "scope":SCOPE, "country":raw["country"], "date_raw":args["expected_date"],
        "paused":True, "played":True, "action":ACTIONS[kind], "program_handle":facility["program_handle"],
        "province_id":facility["province_id"], "scientist_handle":facility["scientist_handle"],
        "project_handle":active["project_handle"], "project_key":active["project_key"], "previous_phase":active["phase"],
        "stock_phase_gate":True, "constructed_verified":True, "can_execute":True,
        "posted":posted, "queue_accepted":posted, "effect_observed":None,
    }
    return all(key in receipt and type(receipt[key]) is type(value) and receipt[key] == value
               for key, value in expected.items())


def resources(kind, args):
    return [("science.facility", None), ("science.roster", None), ("science.breakthrough", None), ("political_power", None)]


def baseline(kind, args, raw):
    old = args["native_state"]
    if kind not in FIELDS or state(raw, old["country"], args["expected_date"]) != old:
        raise ValueError("stock phase, own facility or breakthrough balances changed before Post")


def _target(kind, facility, active):
    return {
        "program_handle":facility["program_handle"], "province_id":facility["province_id"],
        "scientist_handle":facility["scientist_handle"], "project_handle":active["project_handle"],
        "project_key":active["project_key"], "phase":AFTER_PHASE[kind],
    }


def _same_phase_target(previous, observed, target):
    active = observed["active_project"]
    return (
        active is not None and active["phase"] == target["phase"]
        and all(active[key] == previous["active_project"][key] for key in IDENTITY_FIELDS)
        and all(observed[key] == previous[key] for key in FACILITY_FIELDS - {"active_project"})
    )


def retention_target(kind, args, observed):
    old = args["native_state"]
    facility, active = _selected(kind, args, old)
    target = _target(kind, facility, active)
    current = state(observed, old["country"], args["expected_date"])
    left, right = _rows(old), _rows(current)
    handle = facility["program_handle"]
    if (
        left.keys() != right.keys() or current["breakthrough_balances_raw"] != old["breakthrough_balances_raw"]
        or not _same_phase_target(facility, right[handle], target)
        or any(right[key] != row for key, row in left.items() if key != handle)
    ):
        raise ValueError("stock command did not change exactly the current attached project phase without a charge")
    return target


def effect(kind, args, current, *, before=None, after_clock=False, verified_target=None):
    try:
        if not after_clock:
            if before is not None:
                baseline(kind, args, before)
            retention_target(kind, args, current)
            return True
        old = args["native_state"]
        facility, active = _selected(kind, args, old)
        target = _target(kind, facility, active)
        observed = state(current, old["country"])
        return (
            target == verified_target and observed["date_raw"] > args["expected_date"]
            and _same_phase_target(facility, _rows(observed)[target["program_handle"]], target)
        )
    except (KeyError, TypeError, ValueError):
        return False


def saved_checks(kind, args, parsed, *, observed):
    country, date = args["native_state"]["country"], args["expected_date"]
    before = read_evidence(args["private_evidence"], country, date)
    current = project(parsed, observed, country)
    target = retention_target(kind, args, current)
    old, new = before["settings"], _stock(parsed, country)
    key = target["project_key"]
    old_project = old["projects"][key]
    new_project = new["projects"][key]
    expected = deepcopy(old["projects"])
    expected[key]["progress"]["current_state"] = PHASES[target["phase"]]
    if kind == RESTART:
        expected[key]["progress"]["stopping_state"]["phase_progress"] = 0
    phase = _phase(new_project)
    retained = all(phase[item] == _phase(old_project)[item]
                   for item in ("project_progress", "iterations", "phase_progress"))
    checks = {
        "same_date_and_actor":parsed["date"] == before["date"] and new["player"] == country,
        "exact_facilities_and_scientists":all(new[field] == old[field] for field in ("facilities", "programs", "scientists")),
        "selected_phase_only":new["projects"] == expected,
        "prototype_progress_retained":retained,
        "no_breakthrough_charge_or_pp_change":(
            new["breakthroughs"] == old["breakthroughs"] and type(old["political_power"]) in (int, float)
            and new["political_power"] == old["political_power"]
        ),
    }
    action = _rows(current)[target["program_handle"]]["active_project"]
    return {"verified":all(checks.values()), "checks":checks, "target":target, "phase":phase,
            "stop_days_remaining":action["stop_days_remaining"]}


def saved_retention(kind, args, parsed, *, verified_target):
    country = args["native_state"]["country"]
    facility, active = _selected(kind, args, args["native_state"])
    target = _target(kind, facility, active)
    stock = _stock(parsed, country)
    found = stock["facilities"].get(_saved_id(target["program_handle"]), {})
    record = stock["projects"].get(target["project_key"])
    expected = {**active, "phase_code":PHASES[target["phase"]]}
    return (
        target == verified_target and native_date_hours(parsed["date"]) > args["expected_date"]
        and (found.get("province_id"), found.get("scientist_id"), found.get("active_project"))
        == (target["province_id"], _saved_id(target["scientist_handle"]), target["project_key"])
        and _project_matches(record, expected, facility)
        and all(type(value) in (int, float) and value >= 0 for value in _phase(record).values())
    )


def collections(block, country, date_raw):
    current = state(block["state"], country, date_raw)
    rows = []
    for facility in current["programs"]:
        active = facility["active_project"]
        if active is None:
            continue
        action = STOP if active["can_stop"] else RESTART if active["can_restart"] else None
        rows.append({
            "id":f"{facility['program_handle']}:{active['project_handle']}",
            "country":country, "date_raw":date_raw, "program_handle":facility["program_handle"],
            "scientist_handle":facility["scientist_handle"], "province_id":facility["province_id"],
            "project_handle":active["project_handle"], "project_key":active["project_key"],
            "phase":active["phase"], "stop_days_remaining":active["stop_days_remaining"],
            "available_action":action,
        })
    return rows
