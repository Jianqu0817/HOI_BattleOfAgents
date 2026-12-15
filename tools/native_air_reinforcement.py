"""Normal air wing replacement priority and acceptable aircraft models."""
from copy import deepcopy

from native_army_motorization import _handle
import native_private_fields as evidence
from naval_air_actions import air_wings
from show_context import native_date_hours

OPERATION = "native_air_reinforcement_v1"
FLAG = "native_air_reinforcement"
BLOCK = "air_reinforcement_native"
PRIORITY = "air.reinforcement.priority.set"
PREFERENCE = "air.reinforcement.preference.set"
SETTINGS = {PRIORITY: "priority", PREFERENCE: "preference"}
OPTIONS = {
    "priority": ("low", "medium", "high"),
    "preference": ("outdated_only", "any", "current_only", "same_models"),
}
FEATURES = {kind: "wing_" + setting for kind, setting in SETTINGS.items()}
PROPOSALS = {kind: {"wing_handle", setting} for kind, setting in SETTINGS.items()}
FIELDS = {kind: keys | {"expected_date", "native_state", "private_evidence"} for kind, keys in PROPOSALS.items()}
SCHEMA = "iron.air-reinforcement-private.v1"
EVIDENCE_SUBDIRECTORY = "air_reinforcement"
ROW_FIELDS = {"wing_handle", "base_handle", "priority", "preference"}


def ready(status, kind=None):
    features = FEATURES.values() if kind is None else (FEATURES[kind],) if kind in FEATURES else ()
    return (bool(features) and isinstance(status, dict) and status.get("operation") == OPERATION
            and all(status.get(key) is True for key in ("ok", "ready", "normal_command_queue", *features)))


def state(raw, country, date_raw=None):
    if (not isinstance(raw, dict) or raw.get("operation") != OPERATION or raw.get("country") != country
            or any(raw.get(key) is not True for key in ("ok", "paused", "played"))
            or type(raw.get("date_raw")) is not int or raw["date_raw"] <= 0
            or (date_raw is not None and raw["date_raw"] != date_raw)
            or not isinstance(raw.get("wings"), list)):
        raise ValueError("reinforcement requires the current paused air wing inventory")
    result = deepcopy(raw)
    seen = set()
    for wing in result["wings"]:
        if (not isinstance(wing, dict) or wing.keys() != ROW_FIELDS
                or any(type(wing[key]) is not int or not 0 <= wing[key] < len(options)
                       for key, options in OPTIONS.items())):
            raise ValueError("invalid wing reinforcement settings")
        handle = _handle(wing["wing_handle"], {69})
        _handle(wing["base_handle"], {65})
        if handle in seen:
            raise ValueError("duplicate wing")
        seen.add(handle)
    result["wings"].sort(key=lambda wing: int(wing["wing_handle"], 16))
    return result


def _stock(parsed, country):
    if "air_reinforcement_private" in parsed:
        return parsed["air_reinforcement_private"]
    result = {}
    for identity, row in air_wings(parsed, country).items():
        if row["base_id"] is None:
            continue
        wing = row["wing"]
        result[hex(identity << 32 | 69)] = {
            "base_handle": hex(row["base_id"] << 32 | 65),
            "priority": wing["priority"],
            "preference": wing["reinforcement_setting"],
        }
    return result


def _rows(raw):
    return {wing["wing_handle"]: wing for wing in raw["wings"]}


def project(parsed, raw, country):
    current = state(raw, country, native_date_hours(parsed["date"]))
    rows = {handle: {key: wing[key] for key in ROW_FIELDS - {"wing_handle"}}
            for handle, wing in _rows(current).items()}
    if _stock(parsed, country) != rows:
        raise ValueError("normal save differs from living air wing identities, bases or reinforcement settings")
    return current


def write_evidence(parsed, country, date_raw, path, source_save=None):
    return evidence.seal(SCHEMA, country, parsed["date"], date_raw, _stock(parsed, country), path, source_save)


def read_evidence(ref, country, date_raw):
    return evidence.read(ref, SCHEMA, country, date_raw)


def private_parsed(value):
    return {"date": value["date"], "air_reinforcement_private": value["settings"]}


def _selection(kind, args, raw):
    setting = SETTINGS[kind]
    wing = _rows(raw).get(_handle(args["wing_handle"], {69}))
    if not wing or args[setting] not in OPTIONS[setting]:
        raise ValueError("select an owned wing and an original reinforcement option")
    target = OPTIONS[setting].index(args[setting])
    if target == wing[setting]:
        raise ValueError("reinforcement setting is already active")
    return wing, setting, target


def bind(kind, target, block, country, date_raw):
    if kind not in SETTINGS or target.keys() != PROPOSALS[kind] or not ready(block.get("capabilities"), kind):
        raise ValueError("select exactly one air wing and one reinforcement setting")
    args = {**target, "expected_date": date_raw, "native_state": state(block["state"], country, date_raw),
            "private_evidence": deepcopy(block["private_evidence"])}
    payload(country, kind, args, build=True)
    return args


def payload(country, kind, args, *, build=False):
    if kind not in SETTINGS or args.keys() != FIELDS[kind]:
        raise ValueError("wrong frozen reinforcement settings")
    date = args["expected_date"]
    raw = project(private_parsed(read_evidence(args["private_evidence"], country, date)), args["native_state"], country)
    wing, setting, target = _selection(kind, args, raw)
    verb = "build" if build else "normalPost"
    return OPERATION, (f"{verb} {country} {date} {wing['wing_handle']} {wing['base_handle']} "
                       f"{wing['priority']} {wing['preference']} {setting} {target}")


def matches_receipt(kind, args, receipt, *, posted):
    if kind not in SETTINGS or not isinstance(receipt, dict):
        return False
    raw = args["native_state"]
    wing, setting, target = _selection(kind, args, raw)
    expected = dict(ok=True, operation=OPERATION, country=raw["country"], date_raw=args["expected_date"],
                    paused=True, played=True, before=wing, setting=setting, target=target,
                    constructed_verified=True, can_execute=True, posted=posted, queue_accepted=posted,
                    reinforcement_effect=None)
    return all(key in receipt and type(receipt[key]) is type(value) and receipt[key] == value
               for key, value in expected.items())


def resources(kind, args):
    return [("air.command", int(args["wing_handle"], 16) >> 32)]


def baseline(kind, args, raw):
    original = args["native_state"]
    if kind not in SETTINGS or state(raw, original["country"], args["expected_date"]) != original:
        raise ValueError("air reinforcement inventory changed before Post")


def retention_target(kind, args, observed):
    old = args["native_state"]
    wing, setting, target = _selection(kind, args, old)
    expected = _rows(old)
    selected = {**wing, setting: target}
    expected[wing["wing_handle"]] = selected
    if _rows(state(observed, old["country"], args["expected_date"])) != expected:
        raise ValueError("only the selected wing's chosen reinforcement setting may change")
    return selected


def effect(kind, args, current, *, before=None, after_clock=False, verified_target=None):
    try:
        if not after_clock:
            if before is not None:
                baseline(kind, args, before)
            retention_target(kind, args, current)
            return True
        old = args["native_state"]
        wing, setting, target = _selection(kind, args, old)
        after = state(current, old["country"])
        saved = _rows(after).get(wing["wing_handle"], {})
        return (after["date_raw"] > args["expected_date"] and verified_target == {**wing, setting: target}
                and all(saved.get(key) == verified_target[key] for key in OPTIONS))
    except (KeyError, TypeError, ValueError):
        return False


def saved_checks(kind, args, parsed, *, observed):
    country, date = args["native_state"]["country"], args["expected_date"]
    original = read_evidence(args["private_evidence"], country, date)
    desired = retention_target(kind, args, project(parsed, observed, country))
    expected = deepcopy(original["settings"])
    expected[desired["wing_handle"]] = {key: desired[key] for key in ROW_FIELDS - {"wing_handle"}}
    checks = {"same_date": parsed["date"] == original["date"], "exact_wing_reinforcement_settings": _stock(parsed, country) == expected}
    return {"verified": all(checks.values()), "checks": checks, "target": desired}


def collections(block, country, date_raw):
    current = state(block["state"], country, date_raw)
    return [
        {"id": wing["wing_handle"], "wing_handle": wing["wing_handle"], "base_handle": wing["base_handle"],
         "country": country, "date_raw": date_raw,
         **{key: options[wing[key]] for key, options in OPTIONS.items()},
         **{key + "_options": [option for index, option in enumerate(options) if index != wing[key]]
            for key, options in OPTIONS.items()}}
        for wing in current["wings"]
    ]
