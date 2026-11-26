"""Ordinary appointment and removal of the own lead of a healthy idle facility."""
from copy import deepcopy

from country_systems import scientific_programs
from native_army_motorization import _handle
import native_private_fields as evidence
from show_context import native_date_hours


OPERATION = "native_scientist_assignment_v4"
FLAG = "native_scientist_assignment"
BLOCK = "scientist_assignment_native"
ASSIGN = "research.facility.scientist.assign"
REMOVE = "research.facility.scientist.remove"
PROPOSALS = {kind: {"program_handle", "scientist_handle"} for kind in (ASSIGN, REMOVE)}
FIELDS = {kind: target | {"expected_date", "native_state", "private_evidence"} for kind, target in PROPOSALS.items()}
FEATURES = {ASSIGN: "scientist_assign", REMOVE: "scientist_remove"}
SCOPE = "played_own_healthy_idle_lead_scientist"
SCHEMA = "iron.scientist-assignment-private.v1"
EVIDENCE_SUBDIRECTORY = "scientist_assignment"
FACILITY_FLAGS = ("controlled", "active_project", "dismantling", "removal_pending", "lead_removable")
FACILITY_NUMBERS = ("province_id", "template_id", "level", "healthy_levels", "partial_health_raw", "supporting_count")
FACILITY_FIELDS = {"program_handle", "scientist_handle", "eligible_scientists", *FACILITY_FLAGS, *FACILITY_NUMBERS}
ASSIGNMENT_FIELDS = {"scientist_handle", "lead_removable", "eligible_scientists"}


def ready(status, kind=None):
    flags = FEATURES.values() if kind is None else [FEATURES[kind]] if kind in FEATURES else []
    return bool(flags) and isinstance(status, dict) and (
        status.get("operation") == OPERATION and status.get("experimental") is False
        and all(status.get(key) is True for key in (
            "ok", "ready", "abi_ready", "live_validated", "normal_command_queue", *flags,
        ))
    )


def _available(row):
    return row["controlled"] and row["level"] == row["healthy_levels"] == 1 and not any(
        row[key] for key in ("active_project", "dismantling", "removal_pending", "supporting_count", "partial_health_raw")
    )


def _saved_id(handle):
    if handle is None:
        return None
    value = int(handle, 16)
    return f"{value & 0xffffffff}:{value >> 32}"


def state(raw, country, date_raw=None):
    if (
        not isinstance(raw, dict) or raw.get("operation") != OPERATION or raw.get("scope") != SCOPE
        or raw.get("country") != country or raw.get("ok") is not True or raw.get("paused") is not True
        or raw.get("played") is not True or type(raw.get("date_raw")) is not int or raw["date_raw"] <= 0
        or (date_raw is not None and raw["date_raw"] != date_raw) or not isinstance(raw.get("programs"), list)
    ):
        raise ValueError("scientist appointment requires a current paused own facility directory")
    result = deepcopy(raw)
    programs, assigned = {}, set()
    for row in result["programs"]:
        if (
            not isinstance(row, dict) or set(row) != FACILITY_FIELDS
            or any(type(row[key]) is not bool for key in FACILITY_FLAGS)
            or any(type(row[key]) is not int or row[key] < 0 for key in FACILITY_NUMBERS)
            or not row["province_id"] or not row["template_id"] or row["healthy_levels"] > row["level"]
        ):
            raise ValueError("invalid stock facility fields")
        key = _handle(row["program_handle"], {83})
        lead = row["scientist_handle"]
        if lead is not None:
            _handle(lead, {73})
            if lead in assigned:
                raise ValueError("lead scientist appears in two facilities")
            assigned.add(lead)
        candidates = row["eligible_scientists"]
        if not isinstance(candidates, list):
            raise ValueError("stock roster candidates unavailable")
        verified = [_handle(handle, {73}) for handle in candidates]
        if (
            key in programs or verified != sorted(set(verified), key=lambda item: int(item,16))
            or (candidates and (lead is not None or not _available(row)))
            or (row["lead_removable"] and (lead is None or not _available(row)))
        ):
            raise ValueError("only one eligible action per exact stock facility")
        programs[key] = row
    result["programs"] = [programs[key] for key in sorted(programs, key=lambda item: int(item,16))]
    return result


def _saved(parsed, country):
    if "scientist_assignment_private" in parsed:
        return parsed["scientist_assignment_private"]
    own = parsed["countries"][country]
    science = scientific_programs(own, parsed["provinces"], country)
    return {
        "player": parsed["player"], "political_power": own.get("politics", {}).get("political_power"),
        "facilities": {row["id"]: row for row in science["research_facilities"] or []},
        "scientists": {row["id"]: row for row in science["scientists"] or []},
        "projects": science["special_projects"], "breakthroughs": science["research_breakthroughs"],
    }


def project(parsed, raw, country):
    current = state(raw, country, native_date_hours(parsed["date"]))
    saved = _saved(parsed, country)
    programs = {_saved_id(row["program_handle"]): row for row in current["programs"]}
    if programs.keys() != saved["facilities"].keys():
        raise ValueError("normal save does not match the current own facility registry")
    for key, row in programs.items():
        stock = saved["facilities"][key]
        if (
            (stock["province_id"], stock["scientist_id"], stock["active_project"] is not None) !=
            (row["province_id"], _saved_id(row["scientist_handle"]), row["active_project"])
            or any(stock.get(field, 0) != row[field] for field in ("level", "healthy_levels"))
            or (stock.get("partial_health", 0) == 0) != (row["partial_health_raw"] == 0)
            or any(_saved_id(handle) not in saved["scientists"] for handle in row["eligible_scientists"])
        ):
            raise ValueError("normal save and native facility location, health or scientist binding differ")
    return current


def write_evidence(parsed, country, date_raw, path, source_save=None):
    return evidence.seal(SCHEMA, country, parsed["date"], date_raw, _saved(parsed, country), path, source_save)


def read_evidence(ref, country, date_raw):
    return evidence.read(ref, SCHEMA, country, date_raw)


def private_parsed(value):
    return {"date": value["date"], "scientist_assignment_private": value["settings"]}


def _rows(native):
    return {row["program_handle"]: row for row in native["programs"]}


def _selected(kind, args, raw):
    facility = _rows(raw).get(_handle(args["program_handle"], {83}))
    scientist = _handle(args["scientist_handle"], {73})
    if facility is None or not _available(facility):
        raise ValueError("choose a fully healthy controlled idle own facility without pending removal")
    if kind == ASSIGN and (facility["scientist_handle"] is not None or scientist not in facility["eligible_scientists"]):
        raise ValueError("assignment requires an empty facility and a current stock roster candidate")
    if kind == REMOVE and (facility["scientist_handle"] != scientist or not facility["lead_removable"]):
        raise ValueError("removal requires the exact current own eligible lead")
    return facility


def bind(kind, target, block, country, date_raw):
    if kind not in PROPOSALS or set(target) != PROPOSALS[kind] or not ready(block.get("capabilities"), kind):
        raise ValueError("choose an available scientist action and two exact handles")
    args = {
        **deepcopy(target), "expected_date": date_raw, "native_state": state(block["state"], country, date_raw),
        "private_evidence": deepcopy(block["private_evidence"]),
    }
    payload(country, kind, args, build=True)
    return args


def payload(country, kind, args, *, build=False):
    if kind not in FIELDS or set(args) != FIELDS[kind]:
        raise ValueError("wrong frozen scientist appointment selection")
    date = args["expected_date"]
    raw = state(args["native_state"], country, date)
    project(private_parsed(read_evidence(args["private_evidence"], country, date)), raw, country)
    facility = _selected(kind, args, raw)
    verb = ("build" if build else "post") + ("Assign" if kind == ASSIGN else "Remove")
    return OPERATION, f"{verb} {country} {date} {facility['program_handle']} {facility['province_id']} {args['scientist_handle']}"


def matches_receipt(kind, args, receipt, *, posted):
    raw = args["native_state"]
    facility = _selected(kind, args, raw)
    expected = {
        "ok":True, "operation":OPERATION, "scope":SCOPE, "country":raw["country"], "date_raw":args["expected_date"],
        "paused":True, "played":True, "action":"assign" if kind == ASSIGN else "remove",
        "program_handle":facility["program_handle"], "province_id":facility["province_id"],
        "scientist_handle":args["scientist_handle"], "previous_scientist_handle":facility["scientist_handle"],
        "can_execute":True, "constructed_verified":True, "stock_roster_gate":True,
        "posted":posted, "queue_accepted":posted, "effect_observed":None,
    }
    return isinstance(receipt, dict) and all(
        key in receipt and type(receipt[key]) is type(value) and receipt[key] == value for key, value in expected.items()
    )


def resources(kind, args):
    return [("science.facility", None), ("science.roster", None), ("political_power", None)]


def baseline(kind, args, current):
    old = args["native_state"]
    if state(current, old["country"], args["expected_date"]) != old:
        raise ValueError("stock scientist or own facility inventory changed before Post")


def _target(kind, args, facility):
    return {
        "effect":"assigned" if kind == ASSIGN else "removed",
        "program_handle":facility["program_handle"], "province_id":facility["province_id"],
        "scientist_handle":args["scientist_handle"] if kind == ASSIGN else None,
        "previous_scientist_handle":facility["scientist_handle"],
    }


def retention_target(kind, args, observed):
    old = args["native_state"]
    selected = _selected(kind, args, old)
    target = _target(kind, args, selected)
    current = state(observed, old["country"], args["expected_date"])
    left, right = _rows(old), _rows(current)
    key = selected["program_handle"]
    if (
        left.keys() != right.keys() or any(left[h] != right[h] for h in left if h != key)
        or any(selected[field] != right[key][field] for field in FACILITY_FIELDS - ASSIGNMENT_FIELDS)
        or right[key]["scientist_handle"] != target["scientist_handle"]
    ):
        raise ValueError("own facility or stock scientist changed beyond the requested appointment")
    return target


def effect(kind, args, current, *, before=None, after_clock=False, verified_target=None):
    try:
        if not after_clock:
            if before is not None:
                baseline(kind, args, before)
            retention_target(kind, args, current)
            return True
        old = args["native_state"]
        target = _target(kind, args, _selected(kind, args, old))
        observed = state(current, old["country"])
        facility = _rows(observed)[target["program_handle"]]
        return (
            target == verified_target and observed["date_raw"] > args["expected_date"]
            and facility["province_id"] == target["province_id"] and _available(facility)
            and facility["scientist_handle"] == target["scientist_handle"]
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
    ident = _saved_id(target["program_handle"])
    before_lead = _saved_id(target["previous_scientist_handle"])
    after_lead = _saved_id(target["scientist_handle"])
    expected["facilities"][ident]["scientist_id"] = after_lead
    if before_lead is not None:
        expected["scientists"][before_lead]["facility_ids"].remove(ident)
    if after_lead is not None:
        expected["scientists"][after_lead]["facility_ids"].append(ident)
    checks = {
        "same_date":parsed["date"] == before["date"] and native_date_hours(parsed["date"]) == date,
        "exact_scientist_assignment_only":_saved(parsed, country) == expected,
    }
    return {"verified":all(checks.values()), "checks":checks, "target":target, "research_gain":None}


def collections(block, country, date_raw):
    current = state(block["state"], country, date_raw)
    found = []
    for row in current["programs"]:
        base = {
            "program_handle":row["program_handle"], "province_id":row["province_id"],
            "country":country, "date_raw":date_raw,
        }
        if row["lead_removable"]:
            found.append({"id":row["program_handle"], **base, "available_action":REMOVE,
                          "scientist_handle":row["scientist_handle"]})
        elif row["eligible_scientists"]:
            found.append({"id":row["program_handle"], **base, "available_action":ASSIGN,
                          "eligible_scientist_handles":list(row["eligible_scientists"])})
    return found
