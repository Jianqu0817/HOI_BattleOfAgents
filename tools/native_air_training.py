"""Private ground air-wing exercises through the native mission command."""
from copy import deepcopy
from decimal import Decimal

from native_army_motorization import _handle
import native_private_fields as evidence
from naval_air_actions import air_wings
from show_context import native_date_hours

OPERATION = "native_air_training_v1"
FLAG = "native_air_training"
BLOCK = "air_training_native"
KIND = "air.training.set"
MODES = {"continuous", "until_trained", "stop"}
TRAINING_BIT = 2048
FEATURES = {KIND: "pilot_exercises"}
PROPOSALS = {KIND: {"wing_handle", "mode"}}
FIELDS = {KIND: PROPOSALS[KIND] | {"expected_date", "native_state", "private_evidence"}}
SCHEMA = "iron.air-training-private.v2"
EVIDENCE_SUBDIRECTORY = "air_training"
STOCK_FIELDS = {"base_handle", "current_mask", "aircraft_count", "experience_raw", "region", "until_trained"}
ROW_FIELDS = STOCK_FIELDS | {"wing_handle", "capability_mask", "stationary_ground"}


def ready(status, kind=None):
    return (kind in (None, KIND) and isinstance(status, dict) and status.get("operation") == OPERATION
            and status.get("training_bit") == TRAINING_BIT
            and all(status.get(key) is True for key in ("ok", "ready", "normal_command_queue", "pilot_exercises", "until_trained")))


def state(raw, country, date_raw=None):
    if (not isinstance(raw, dict) or raw.get("operation") != OPERATION or raw.get("country") != country
            or any(raw.get(key) is not True for key in ("ok", "paused", "played"))
            or type(raw.get("date_raw")) is not int or raw["date_raw"] <= 0
            or (date_raw is not None and raw["date_raw"] != date_raw)
            or type(raw.get("experience_cap_raw")) is not int or raw["experience_cap_raw"] <= 0
            or not isinstance(raw.get("wings"), list)):
        raise ValueError("training requires the current paused ground-wing inventory")
    result = deepcopy(raw)
    seen = set()
    for wing in result["wings"]:
        if (not isinstance(wing, dict) or wing.keys() != ROW_FIELDS
                or any(type(wing[k]) is not bool for k in ("until_trained", "stationary_ground"))
                or any(type(wing[k]) is not int or wing[k] < 0
                       for k in ("current_mask", "capability_mask", "region", "aircraft_count", "experience_raw"))
                or (wing["until_trained"] and not wing["current_mask"] & TRAINING_BIT)):
            raise ValueError("incomplete ground wing training state")
        _handle(wing["base_handle"], {65})
        handle = _handle(wing["wing_handle"], {69})
        if handle in seen:
            raise ValueError("duplicate wing")
        seen.add(handle)
    result["wings"].sort(key=lambda wing: int(wing["wing_handle"], 16))
    return result


def _stock(parsed, country):
    if "air_training_private" in parsed:
        return parsed["air_training_private"]
    result = {}
    for identity, row in air_wings(parsed, country).items():
        if row["base_state"] is None:
            continue
        wing = row["wing"]
        mission = wing["mission"]
        experience = Decimal(str(wing.get("experience", 0))) * 100000
        if experience < 0 or experience != experience.to_integral_value():
            raise ValueError("normal save wing experience precision differs")
        mask = mission.get("type", 0)
        auto_stop = mission.get("stop_training_at_max_xp", False)
        if type(auto_stop) is not bool:
            raise ValueError("invalid normal save training mode")
        result[hex(identity << 32 | 69)] = {
            "base_handle": hex(row["base_id"] << 32 | 65),
            "current_mask": mask,
            # The original stop action leaves a dormant preference behind.
            "until_trained": bool(mask & TRAINING_BIT) and auto_stop,
            "aircraft_count": wing["count"],
            "experience_raw": int(experience),
            "region": mission.get("strategic_region", 0),
        }
    return result


def _rows(raw):
    return {wing["wing_handle"]: wing for wing in raw["wings"]}


def project(parsed, raw, country):
    current = state(raw, country, native_date_hours(parsed["date"]))
    actual = {h: {k: w[k] for k in STOCK_FIELDS} for h, w in _rows(current).items()}
    if _stock(parsed, country) != actual:
        raise ValueError("normal save differs from live wing identity, mission, mode, region or aircraft")
    return current


def write_evidence(parsed, country, date_raw, path, source_save=None):
    return evidence.seal(SCHEMA, country, parsed["date"], date_raw, _stock(parsed, country), path, source_save)


def read_evidence(ref, country, date_raw):
    return evidence.read(ref, SCHEMA, country, date_raw)


def private_parsed(value):
    return {"date": value["date"], "air_training_private": value["settings"]}


def _modes(wing, cap):
    if not wing["stationary_ground"] or not wing["aircraft_count"]:
        return []
    active = bool(wing["current_mask"] & TRAINING_BIT)
    allowed = ["stop"] if active else []
    if wing["capability_mask"] & TRAINING_BIT:
        if not active or wing["until_trained"]:
            allowed.append("continuous")
        if (not active or not wing["until_trained"]) and wing["experience_raw"] < cap:
            allowed.append("until_trained")
    return allowed


def _selected(args, raw):
    wing = _rows(raw).get(_handle(args["wing_handle"], {69}))
    if not wing or args["mode"] not in _modes(wing, raw["experience_cap_raw"]):
        raise ValueError("select an eligible stationary ground wing and a different training mode")
    return wing


def _target(wing, mode):
    return {"wing_handle": wing["wing_handle"], "base_handle": wing["base_handle"],
            "current_mask": wing["current_mask"] & ~TRAINING_BIT if mode == "stop" else TRAINING_BIT,
            "until_trained": mode == "until_trained"}


def bind(kind, target, block, country, date_raw):
    if kind != KIND or target.keys() != PROPOSALS[KIND] or not ready(block.get("capabilities"), kind):
        raise ValueError("select exactly one air wing and its training mode")
    args = {**target, "expected_date": date_raw, "native_state": state(block["state"], country, date_raw),
            "private_evidence": deepcopy(block["private_evidence"])}
    payload(country, kind, args, build=True)
    return args


def payload(country, kind, args, *, build=False):
    if kind != KIND or args.keys() != FIELDS[KIND] or args["mode"] not in MODES:
        raise ValueError("wrong frozen air training fields")
    date = args["expected_date"]
    raw = project(private_parsed(read_evidence(args["private_evidence"], country, date)),
                  state(args["native_state"], country, date), country)
    wing = _selected(args, raw)
    verb = "build" if build else "normalPost"
    return OPERATION, (f"{verb} {country} {date} {wing['wing_handle']} {wing['base_handle']} {wing['current_mask']} "
                       f"{int(wing['until_trained'])} {args['mode']}")


def matches_receipt(kind, args, receipt, *, posted):
    if kind != KIND or not isinstance(receipt, dict):
        return False
    raw = args["native_state"]
    wing = _selected(args, raw)
    target = _target(wing, args["mode"])
    expected = dict(ok=True, operation=OPERATION, country=raw["country"], date_raw=args["expected_date"],
                    paused=True, played=True, mode=args["mode"], before=wing, training_bit=TRAINING_BIT,
                    target_mask=target["current_mask"], constructed_verified=True, can_execute=True,
                    posted=posted, queue_accepted=posted, training_effect=None)
    return all(key in receipt and type(receipt[key]) is type(value) and receipt[key] == value
               for key, value in expected.items())


def resources(kind, args):
    return [("air.command", int(args["wing_handle"], 16) >> 32)]


def baseline(kind, args, raw):
    original = args["native_state"]
    if kind != KIND or state(raw, original["country"], args["expected_date"]) != original:
        raise ValueError("air training inventory changed before Post")


def retention_target(kind, args, observed):
    if kind != KIND:
        raise ValueError("not an air training action")
    old = args["native_state"]
    new = state(observed, old["country"], args["expected_date"])
    source = _selected(args, old)
    desired = _target(source, args["mode"])
    past, current = _rows(old), _rows(new)
    handle = source["wing_handle"]
    wing = current.get(handle, {})
    if (past.keys() != current.keys() or any(past[h] != current[h] for h in past if h != handle)
            or any(wing.get(k) != desired[k] for k in desired)
            or any(wing.get(k) != source[k] for k in ROW_FIELDS - {"current_mask", "until_trained", "region"})):
        raise ValueError("only the selected wing's mission, region or exercise mode may change")
    return desired


def effect(kind, args, current, *, before=None, after_clock=False, verified_target=None):
    try:
        old = args["native_state"]
        if not after_clock:
            if before is not None:
                baseline(kind, args, before)
            retention_target(kind, args, current)
            return True
        target = _target(_selected(args, old), args["mode"])
        after = state(current, old["country"])
        wing = _rows(after).get(target["wing_handle"])
        if target != verified_target or not wing or after["date_raw"] <= args["expected_date"]:
            return False
        if wing["base_handle"] != target["base_handle"]:
            return False
        if wing["current_mask"] == target["current_mask"] and wing["until_trained"] == target["until_trained"]:
            return True
        return (target["until_trained"] and wing["current_mask"] == 0 and not wing["until_trained"]
                and wing["experience_raw"] >= after["experience_cap_raw"])
    except (KeyError, TypeError, ValueError):
        return False


def saved_checks(kind, args, parsed, *, observed):
    country, date = args["native_state"]["country"], args["expected_date"]
    original = read_evidence(args["private_evidence"], country, date)
    live = project(parsed, observed, country)
    desired = retention_target(kind, args, live)
    expected = deepcopy(original["settings"])
    wing = _rows(live)[desired["wing_handle"]]
    selected = expected[desired["wing_handle"]]
    selected.update(current_mask=desired["current_mask"], until_trained=desired["until_trained"], region=wing["region"])
    checks = {"same_date": parsed["date"] == original["date"], "exact_ground_wing_missions": _stock(parsed, country) == expected}
    return {"verified": all(checks.values()), "checks": checks, "target": desired}


def collections(block, country, date_raw):
    current = state(block["state"], country, date_raw)
    rows = []
    for wing in current["wings"]:
        modes = _modes(wing, current["experience_cap_raw"])
        if modes:
            rows.append({"id": wing["wing_handle"], "wing_handle": wing["wing_handle"], "base_handle": wing["base_handle"],
                         "country": country, "date_raw": date_raw, "current_mask": wing["current_mask"],
                         "until_trained": wing["until_trained"], "modes": modes,
                         "missions_cleared_on_start": wing["current_mask"] & ~TRAINING_BIT,
                         "experience_raw": wing["experience_raw"], "training_cap_raw": current["experience_cap_raw"]})
    return rows
