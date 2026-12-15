"""Original strategic bombing target categories, private to the owning player."""
from copy import deepcopy
import re

from native_army_motorization import _handle
import native_private_fields as evidence
from naval_air_actions import air_wings, many
from show_context import native_date_hours

OPERATION = "native_air_bombing_priorities_v2"
FLAG = "native_air_bombing_priorities"
BLOCK = "air_bombing_priorities_native"
KIND = "air.bombing_priority.set"
FEATURES = {KIND: "strategic_bombing_priorities"}
PROPOSALS = {KIND: {"wing_handle", "category_id", "enabled"}}
FIELDS = {KIND: PROPOSALS[KIND] | {"expected_date", "native_state", "private_evidence"}}
SCHEMA = "iron.air-bombing-priorities-private.v1"
EVIDENCE_SUBDIRECTORY = "air_bombing_priorities"


def ready(status, kind=None):
    return (kind in (None, KIND) and isinstance(status, dict) and status.get("operation") == OPERATION
            and all(status.get(k) is True for k in ("ok", "ready", "normal_command_queue", FEATURES[KIND])))


def _uint(value):
    return type(value) is int and 0 <= value <= 0xffffffff


def state(raw, country, date_raw=None):
    if (not isinstance(raw, dict) or raw.get("operation") != OPERATION or raw.get("country") != country
            or any(raw.get(k) is not True for k in ("ok", "played", "paused"))
            or not _uint(raw.get("date_raw")) or not raw["date_raw"]
            or (date_raw is not None and raw["date_raw"] != date_raw)
            or not isinstance(raw.get("buildings"), list) or not isinstance(raw.get("wings"), list)):
        raise ValueError("requires the current paused player's bombing priorities")
    ids, names, handles = set(), set(), set()
    for building in raw["buildings"]:
        if (set(building) != {"id", "building", "display_category_raw"}
                or not _uint(building["id"]) or building["id"] in ids
                or not _uint(building["display_category_raw"]) or building["display_category_raw"] > 0x7fffffff
                or not re.fullmatch(r"[A-Za-z0-9_]+", building["building"]) or building["building"] in names):
            raise ValueError("invalid original bombing category catalogue")
        ids.add(building["id"])
        names.add(building["building"])
    for wing in raw["wings"]:
        if (set(wing) != {"wing_handle", "base_handle", "destination_handle", "aircraft_count", "mission_mask",
                          "capable", "priority_ids"} or type(wing["capable"]) is not bool
                or not _uint(wing["aircraft_count"]) or not _uint(wing["mission_mask"])
                or not isinstance(wing["priority_ids"], list)
                or any(not _uint(i) or i not in ids for i in wing["priority_ids"])
                or len(set(wing["priority_ids"])) != len(wing["priority_ids"])):
            raise ValueError("invalid own wing bombing priorities")
        handle = _handle(wing["wing_handle"], {69})
        if not all(re.fullmatch(r"0x[0-9a-f]{1,16}", wing[name]) for name in ("base_handle", "destination_handle")):
            raise ValueError("invalid own wing base identity")
        if handle in handles:
            raise ValueError("duplicate own wing")
        handles.add(handle)
    result = deepcopy(raw)
    result["wings"].sort(key=lambda w: int(w["wing_handle"], 16))
    return result


def _stock(parsed, country):
    if "air_bombing_priorities_private" in parsed:
        return parsed["air_bombing_priorities_private"]
    if country not in parsed.get("strategic_air", {}):
        raise ValueError("matching save lacks this country's own wing inventory")
    result = {}
    for identity, row in air_wings(parsed, country).items():
        mission = row["wing"]["mission"]
        keys = many(mission.get("priority"))
        if any(not isinstance(key, str) for key in keys) or len(keys) != len(set(keys)):
            raise ValueError("unexpected saved bombing priority identifiers")
        result[hex(identity << 32 | 69)] = {"priority": keys, "aircraft_count": row["wing"]["count"],
                                           "mission_mask": mission.get("type", 0)}
    return result


def _rows(current):
    return {wing["wing_handle"]: wing for wing in current["wings"]}


def _categories(current):
    categories = {}
    for b in current["buildings"]:
        categories.setdefault(b["display_category_raw"], []).append(b)
    return categories


def project(parsed, raw, country):
    current = state(raw, country, native_date_hours(parsed["date"]))
    keys = {b["id"]: b["building"] for b in current["buildings"]}
    actual = {h: {"priority": [keys[i] for i in w["priority_ids"]], "aircraft_count": w["aircraft_count"],
                  "mission_mask": w["mission_mask"]} for h, w in _rows(current).items()}
    if actual != _stock(parsed, country):
        raise ValueError("normal save differs from live bombing priorities or wing inventory")
    return current


def write_evidence(parsed, country, date_raw, path, source_save=None):
    return evidence.seal(SCHEMA, country, parsed["date"], date_raw, _stock(parsed, country), path, source_save)


def read_evidence(ref, country, date_raw):
    return evidence.read(ref, SCHEMA, country, date_raw)


def private_parsed(value):
    return {"date": value["date"], "air_bombing_priorities_private": value["settings"]}


def _selection(args, current):
    wing = _rows(current).get(_handle(args["wing_handle"], {69}))
    enabled, category_id = args["enabled"], args["category_id"]
    category = _categories(current).get(category_id) if _uint(category_id) else None
    if not wing or not wing["capable"] or not category or type(enabled) is not bool:
        raise ValueError("select an eligible own wing, bombing category and enabled boolean")
    prior = wing["priority_ids"]
    changes = [b["id"] for b in category if (b["id"] in prior) != enabled]
    if not changes:
        raise ValueError("the bombing category already has the requested state")
    result = prior + changes if enabled else [i for i in prior if i not in changes]
    return wing, result, len(changes)


def bind(kind, target, block, country, date_raw):
    if kind != KIND or target.keys() != PROPOSALS[KIND] or not ready(block.get("capabilities"), kind):
        raise ValueError("select one bombing category on one own wing")
    args = {**target, "expected_date": date_raw, "native_state": state(block["state"], country, date_raw),
            "private_evidence": deepcopy(block["private_evidence"])}
    payload(country, kind, args, build=True)
    return args


def payload(country, kind, args, *, build=False):
    if kind != KIND or args.keys() != FIELDS[KIND]:
        raise ValueError("wrong frozen bombing priority fields")
    date = args["expected_date"]
    saved = read_evidence(args["private_evidence"], country, date)
    wing, _, _ = _selection(args, project(private_parsed(saved), state(args["native_state"], country, date), country))
    prior = ",".join(map(str, wing["priority_ids"])) or "-"
    verb = "build" if build else "normalPost"
    return OPERATION, (f"{verb} {country} {date} {wing['wing_handle']} {args['category_id']} "
                       f"{prior} {int(args['enabled'])}")


def matches_receipt(kind, args, receipt, *, posted):
    if kind != KIND or not isinstance(receipt, dict):
        return False
    raw = args["native_state"]
    wing, target, count = _selection(args, raw)
    expected = dict(ok=True, operation=OPERATION, country=raw["country"], date_raw=args["expected_date"],
                    paused=True, played=True, before=wing, category_id=args["category_id"],
                    enabled=args["enabled"], target_priority_ids=target,
                    constructed_verified=True, can_execute=True, posted=posted, queue_accepted=posted,
                    commands_expected=count, commands_posted=count if posted else 0,
                    commands_accepted=count if posted else 0, priority_effect=None)
    return all(key in receipt and type(receipt[key]) is type(value) and receipt[key] == value
               for key, value in expected.items())


def resources(kind, args):
    return [("air.command", int(args["wing_handle"], 16) >> 32)]


def baseline(kind, args, raw):
    before = args["native_state"]
    if kind != KIND or state(raw, before["country"], args["expected_date"]) != before:
        raise ValueError("own bombing catalogue or wing inventory changed before Post")


def retention_target(kind, args, observed):
    if kind != KIND:
        raise ValueError("not a strategic bombing priority action")
    before = args["native_state"]
    after = state(observed, before["country"], args["expected_date"])
    selected, target, _ = _selection(args, before)
    expected = deepcopy(before)
    _rows(expected)[selected["wing_handle"]]["priority_ids"] = target
    if after != expected:
        raise ValueError("only the selected wing's expected bombing priority list may change")
    return {"wing_handle": selected["wing_handle"], "priority_ids": target}


def effect(kind, args, current, *, before=None, after_clock=False, verified_target=None):
    try:
        if kind != KIND:
            return False
        if not after_clock:
            if before is not None:
                baseline(kind, args, before)
            retention_target(kind, args, current)
            return True
        original = args["native_state"]
        observed = state(current, original["country"])
        wing, target, _ = _selection(args, original)
        handle = wing["wing_handle"]
        return (observed["date_raw"] > args["expected_date"]
                and verified_target == {"wing_handle": handle, "priority_ids": target}
                and _rows(observed).get(handle, {}).get("priority_ids") == target)
    except (KeyError, TypeError, ValueError):
        return False


def saved_checks(kind, args, parsed, *, observed):
    country, date = args["native_state"]["country"], args["expected_date"]
    original = read_evidence(args["private_evidence"], country, date)
    live = project(parsed, observed, country)
    desired = retention_target(kind, args, live)
    keys = {b["id"]: b["building"] for b in live["buildings"]}
    expected = deepcopy(original["settings"])
    expected[desired["wing_handle"]]["priority"] = [keys[i] for i in desired["priority_ids"]]
    checks = {"same_date": parsed["date"] == original["date"], "exact_wing_priorities": _stock(parsed, country) == expected}
    return {"verified": all(checks.values()), "checks": checks, "target": desired}


def collections(block, country, date_raw):
    current = state(block["state"], country, date_raw)
    categories = _categories(current)
    result = []
    for wing in current["wings"]:
        if not wing["capable"]:
            continue
        prior = set(wing["priority_ids"])
        targets = []
        for category_id, buildings in categories.items():
            keys = {b["id"] for b in buildings}
            status = "enabled" if keys <= prior else "mixed" if keys & prior else "disabled"
            targets.append({"category_id": category_id, "buildings": [b["building"] for b in buildings], "status": status})
        result.append({"id": wing["wing_handle"], "wing_handle": wing["wing_handle"],
                       "country": country, "date_raw": date_raw, "mission_mask": wing["mission_mask"],
                       "aircraft_count": wing["aircraft_count"], "categories": targets})
    return result
