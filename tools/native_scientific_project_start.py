"""Start a visible, unstarted stock project at a healthy own research facility."""
from copy import deepcopy

from country_systems import scientific_programs
from native_army_motorization import _handle
import native_private_fields as evidence
from native_scientist_assignment import _saved_id
from show_context import native_date_hours


OPERATION = "native_scientific_project_start_v1"
FLAG = "native_scientific_project_start"
BLOCK = "scientific_project_start_native"
START = "research.special_project.start"
FEATURES = {START: "stock_project_chooser"}
PROPOSALS = {START: {"program_handle", "project_handle"}}
FIELDS = {START: PROPOSALS[START] | {"expected_date", "native_state", "private_evidence"}}
SCOPE = "played_own_healthy_idle_stock_project"
SCHEMA = "iron.scientific-project-start-private.v1"
EVIDENCE_SUBDIRECTORY = "scientific_project_start"
BREAKTHROUGH_RAW_PER_POINT = 10000
SPECIALIZATIONS = {
    "specialization_air", "specialization_land", "specialization_naval", "specialization_nuclear",
}
FACILITY_FIELDS = {
    "program_handle", "scientist_handle", "province_id", "controlled", "level", "healthy_levels",
    "partial_health_raw", "active_project", "candidates",
}
PROJECT_FIELDS = {"project_handle", "project_key", "attached_program_handle", "started", "completed"}
OFFER_FIELDS = PROJECT_FIELDS | {"can_start", "breakthrough_cost_points"}
PHASE_FIELDS = {"current_state", "project_progress", "iterations", "phase_progress"}


def ready(status, kind=None):
    return (
        kind in (None, START) and isinstance(status, dict) and status.get("operation") == OPERATION
        and all(status.get(key) is True for key in ("ok", "ready", "normal_command_queue", "stock_project_chooser"))
    )


def _amounts(values, *, complete=False):
    return (
        isinstance(values, dict) and values.keys() <= SPECIALIZATIONS
        and (not complete or values.keys() == SPECIALIZATIONS)
        and all(type(value) is int and value >= 0 for value in values.values())
    )


def _project(row, *, active_program=None):
    expected = OFFER_FIELDS if active_program is None else PROJECT_FIELDS
    if (
        not isinstance(row, dict) or row.keys() != expected
        or not isinstance(row["project_key"], str) or not row["project_key"].startswith("sp_")
        or row["started"] is not (active_program is not None) or row["completed"] is not False
        or row["attached_program_handle"] != active_program
    ):
        raise ValueError("invalid stock special-project identity or state")
    return _handle(row["project_handle"], {86})


def _working(row):
    return (
        row["controlled"] and row["level"] == row["healthy_levels"] == 1
        and row["partial_health_raw"] == 0 and row["scientist_handle"] is not None
    )


def _charged(balances, costs):
    return {
        category: amount - costs.get(category, 0)*BREAKTHROUGH_RAW_PER_POINT
        for category, amount in balances.items()
    }


def state(raw, country, date_raw=None):
    if (
        not isinstance(raw, dict) or raw.get("operation") != OPERATION or raw.get("scope") != SCOPE
        or raw.get("country") != country or raw.get("ok") is not True or raw.get("paused") is not True
        or raw.get("played") is not True or type(raw.get("date_raw")) is not int or raw["date_raw"] <= 0
        or (date_raw is not None and raw["date_raw"] != date_raw) or not isinstance(raw.get("programs"), list)
        or not _amounts(raw.get("breakthrough_balances_raw"), complete=True)
    ):
        raise ValueError("special projects require current paused played country and stock breakthrough balances")
    current = deepcopy(raw)
    programs = set()
    for row in current["programs"]:
        if (
            not isinstance(row, dict) or row.keys() != FACILITY_FIELDS or type(row["controlled"]) is not bool
            or any(type(row[key]) is not int or row[key] < 0
                   for key in ("province_id", "level", "healthy_levels", "partial_health_raw"))
            or not row["province_id"] or row["healthy_levels"] > row["level"]
            or not isinstance(row["candidates"], list)
        ):
            raise ValueError("invalid stock facility row")
        handle = _handle(row["program_handle"], {83})
        if handle in programs:
            raise ValueError("duplicate stock facility")
        programs.add(handle)
        if row["scientist_handle"] is not None:
            _handle(row["scientist_handle"], {73})
        if row["active_project"] is not None:
            _project(row["active_project"], active_program=handle)
        if row["candidates"] and (row["active_project"] is not None or not _working(row)):
            raise ValueError("stock candidates require a healthy idle facility and an own lead")
        offers = set()
        for offer in row["candidates"]:
            project_handle = _project(offer)
            quote = offer["breakthrough_cost_points"]
            if (
                project_handle in offers or type(offer["can_start"]) is not bool or not _amounts(quote)
                or (offer["can_start"] and min(_charged(current["breakthrough_balances_raw"], quote).values()) < 0)
            ):
                raise ValueError("invalid or unaffordable stock quote")
            offers.add(project_handle)
        row["candidates"].sort(key=lambda offer: int(offer["project_handle"], 16))
    current["programs"].sort(key=lambda row: int(row["program_handle"], 16))
    return current


def _saved(parsed, country):
    if "scientific_project_start_private" in parsed:
        return parsed["scientific_project_start_private"]
    own = parsed["countries"][country]
    science = scientific_programs(own, parsed["provinces"], country)
    status = own.get("program_status", {})
    records = status.get("program", [])
    if isinstance(records, dict):
        records = [records]
    return {
        "player": parsed["player"],
        "political_power": own.get("politics", {}).get("political_power"),
        "facilities": {row["id"]: row for row in science["research_facilities"] or []},
        "scientists": {row["id"]: row for row in science["scientists"] or []},
        "projects": status.get("project_pool", {}).get("project", {}),
        "breakthroughs": {row["id"]: row["raw_amount"] for row in science["research_breakthroughs"] or []},
        "programs": {
            f'{record["id"]["type"]}:{record["id"]["id"]}': record
            for record in records
        },
    }


def _saved_link(row):
    return {"id": int(row["program_handle"], 16) >> 32, "type": 83}


def _match_project(stock, native, linked):
    expected = {
        "id": {"id": int(native["project_handle"], 16) >> 32, "type":86},
        "start": native["started"], "completed": native["completed"],
        "program": linked,
    }
    return isinstance(stock, dict) and all(
        type(stock.get(key)) is type(value) and stock.get(key) == value for key, value in expected.items()
    )


def project(parsed, raw, country):
    current = state(raw, country, native_date_hours(parsed["date"]))
    stock = _saved(parsed, country)
    programs = {_saved_id(row["program_handle"]): row for row in current["programs"]}
    if programs.keys() != stock["facilities"].keys() or current["breakthrough_balances_raw"] != stock["breakthroughs"]:
        raise ValueError("same-hour save facility registry or breakthrough balances do not match")
    for key, row in programs.items():
        facility = stock["facilities"][key]
        active = row["active_project"]
        if (
            (row["province_id"], _saved_id(row["scientist_handle"])) != (facility["province_id"], facility["scientist_id"])
            or any(row[name] != facility.get(name, 0) for name in ("level", "healthy_levels"))
            or (row["partial_health_raw"] == 0) != (facility.get("partial_health", 0) == 0)
            or (active["project_key"] if active else None) != facility["active_project"]
            or (active and not _match_project(stock["projects"].get(active["project_key"]), active, _saved_link(row)))
            or any(not _match_project(stock["projects"].get(offer["project_key"]), offer, None)
                   for offer in row["candidates"])
        ):
            raise ValueError("same-hour save physical facility, lead or stock project identity differs")
    return current


def write_evidence(parsed, country, date_raw, path, source_save=None):
    return evidence.seal(SCHEMA, country, parsed["date"], date_raw, _saved(parsed, country), path, source_save)


def read_evidence(ref, country, date_raw):
    return evidence.read(ref, SCHEMA, country, date_raw)


def private_parsed(value):
    return {"date": value["date"], "scientific_project_start_private": value["settings"]}


def _rows(raw):
    return {row["program_handle"]: row for row in raw["programs"]}


def _selected(args, raw):
    facility = _rows(raw).get(_handle(args["program_handle"], {83}))
    target = _handle(args["project_handle"], {86})
    if facility is not None:
        for offer in facility["candidates"]:
            if offer["project_handle"] == target and offer["can_start"]:
                return facility, offer
    raise ValueError("choose one exact eligible project from its own stock facility menu")


def bind(kind, target, block, country, date_raw):
    if kind != START or set(target) != PROPOSALS[START] or not ready(block.get("capabilities"), kind):
        raise ValueError("choose one stock start action with two exact handles")
    args = {
        **target, "expected_date": date_raw, "native_state": state(block["state"], country, date_raw),
        "private_evidence": deepcopy(block["private_evidence"]),
    }
    payload(country, kind, args, build=True)
    return args


def payload(country, kind, args, *, build=False):
    if kind != START or set(args) != FIELDS[START] or type(args["expected_date"]) is not int:
        raise ValueError("wrong frozen stock special-project start selection")
    date = args["expected_date"]
    raw = project(private_parsed(read_evidence(args["private_evidence"], country, date)), args["native_state"], country)
    if raw["date_raw"] != date:
        raise ValueError("normal-save source and selected date differ")
    facility, offer = _selected(args, raw)
    verb = "buildStart" if build else "postStart"
    return OPERATION, f"{verb} {country} {date} {facility['program_handle']} {facility['province_id']} {offer['project_handle']}"


def matches_receipt(kind, args, receipt, *, posted):
    if kind != START or not isinstance(receipt, dict):
        return False
    raw = args["native_state"]
    facility, offer = _selected(args, raw)
    expected = {
        "ok":True, "operation":OPERATION, "scope":SCOPE, "country":raw["country"], "date_raw":args["expected_date"],
        "paused":True, "played":True, "action":"start", "program_handle":facility["program_handle"],
        "province_id":facility["province_id"], "project_handle":offer["project_handle"], "project_key":offer["project_key"],
        "stock_chooser_gate":True, "constructed_verified":True, "can_execute":True,
        "posted":posted, "queue_accepted":posted, "effect_observed":None,
        "breakthrough_cost_points":offer["breakthrough_cost_points"],
    }
    return all(key in receipt and type(receipt[key]) is type(value) and receipt[key] == value
               for key, value in expected.items())


def resources(kind, args):
    return [("science.facility", None), ("science.roster", None), ("science.breakthrough", None), ("political_power", None)]


def baseline(kind, args, raw):
    old = args["native_state"]
    if kind != START or state(raw, old["country"], args["expected_date"]) != old:
        raise ValueError("stock offers, own facilities or breakthrough balances changed before Post")


def _target(facility, offer):
    return {
        "program_handle": facility["program_handle"],
        "province_id": facility["province_id"],
        "scientist_handle": facility["scientist_handle"],
        "project_handle": offer["project_handle"],
        "project_key": offer["project_key"],
    }


def _active(target, offer):
    return {
        **{key: offer[key] for key in PROJECT_FIELDS},
        "started": True,
        "attached_program_handle": target["program_handle"],
    }


def retention_target(kind, args, observed):
    old = args["native_state"]
    selected, offer = _selected(args, old)
    target = _target(selected, offer)
    current = state(observed, old["country"], args["expected_date"])
    left, right = _rows(old), _rows(current)
    handle = selected["program_handle"]
    if (
        kind != START or left.keys() != right.keys()
        or current["breakthrough_balances_raw"] != _charged(old["breakthrough_balances_raw"], offer["breakthrough_cost_points"])
        or any(right[key]["active_project"] != (_active(target, offer) if key == handle else row["active_project"])
               for key, row in left.items())
        or any(right[key][field] != row[field] for key, row in left.items()
               for field in FACILITY_FIELDS - {"candidates", "active_project"})
    ):
        raise ValueError("stock start did not leave exactly the selected facility/project and quoted charge")
    return target


def effect(kind, args, current, *, before=None, after_clock=False, verified_target=None):
    try:
        if not after_clock:
            if before is not None:
                baseline(kind, args, before)
            retention_target(kind, args, current)
            return True
        old = args["native_state"]
        facility, offer = _selected(args, old)
        target = _target(facility, offer)
        observed = state(current, old["country"])
        row = _rows(observed)[target["program_handle"]]
        return (
            kind == START and target == verified_target and observed["date_raw"] > args["expected_date"]
            and row["province_id"] == target["province_id"] and row["scientist_handle"] == target["scientist_handle"]
            and row["active_project"] == _active(target, offer)
        )
    except (KeyError, TypeError, ValueError):
        return False


def _phase(project):
    progress = project.get("progress", {})
    prototype = progress.get("prototype_state", {})
    return {key: progress.get(key) if key == "current_state" else prototype.get(key) for key in PHASE_FIELDS}


def saved_checks(kind, args, parsed, *, observed):
    country, date = args["native_state"]["country"], args["expected_date"]
    before = read_evidence(args["private_evidence"], country, date)
    current = project(parsed, observed, country)
    target = retention_target(kind, args, current)
    facility, offer = _selected(args, args["native_state"])
    old, new = before["settings"], _saved(parsed, country)
    handle, key = _saved_id(target["program_handle"]), target["project_key"]
    before_project, after_project = old["projects"][key], new["projects"][key]
    expected_programs = deepcopy(old["programs"])
    expected_programs[handle]["project"] = key
    expected_facilities = deepcopy(old["facilities"])
    expected_facilities[handle]["active_project"] = key
    phase = _phase(after_project)
    checks = {
        "same_date_and_actor":parsed["date"] == before["date"] and new["player"] == country,
        "exact_facility_and_scientists": (
            new["facilities"] == expected_facilities and new["programs"] == expected_programs
            and new["scientists"] == old["scientists"]
        ),
        "exact_project_only": (
            _match_project(before_project, offer, None)
            and _match_project(after_project, _active(target, offer), _saved_link(facility))
            and {key: value for key, value in old["projects"].items() if key != target["project_key"]}
            == {key: value for key, value in new["projects"].items() if key != target["project_key"]}
        ),
        "exact_breakthrough_charge_and_unchanged_pp": (
            new["breakthroughs"] == _charged(old["breakthroughs"], offer["breakthrough_cost_points"])
            and type(old["political_power"]) in (int, float) and new["political_power"] == old["political_power"]
        ),
        "initial_prototype": all(type(value) in (int, float) and value == 0 for value in phase.values()),
    }
    return {"verified":all(checks.values()), "checks":checks, "target":target, "phase":phase,
            "breakthrough_cost_points":offer["breakthrough_cost_points"]}


def saved_retention(kind, args, parsed, *, verified_target):
    country = args["native_state"]["country"]
    facility, offer = _selected(args, args["native_state"])
    target = _target(facility, offer)
    stock = _saved(parsed, country)
    observed = stock["facilities"].get(_saved_id(target["program_handle"]), {})
    record = stock["projects"].get(target["project_key"], {})
    return (
        kind == START and target == verified_target and native_date_hours(parsed["date"]) > args["expected_date"]
        and (observed.get("province_id"), observed.get("scientist_id"), observed.get("active_project"))
        == (target["province_id"], _saved_id(target["scientist_handle"]), target["project_key"])
        and _match_project(record, _active(target, offer), _saved_link(facility))
        and all(type(value) in (int, float) and value >= 0 for value in _phase(record).values())
    )


def collections(block, country, date_raw):
    frozen = state(block["state"], country, date_raw)
    return [{
        "id": f"{facility['program_handle']}:{offer['project_handle']}", "country":country, "date_raw":date_raw,
        **_target(facility, offer), "available_action":START if offer["can_start"] else None,
        "breakthrough_cost_points":offer["breakthrough_cost_points"],
    } for facility in frozen["programs"] for offer in facility["candidates"]]
