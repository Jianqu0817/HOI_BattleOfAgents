"""Own modern doctrine unlocks with native choices, exact XP fees and normal save proof."""
from copy import deepcopy
from decimal import Decimal
import re

from country_systems import doctrine_collections
from native_division_template import saved_xp_q15
import native_private_fields as evidence

OPERATION = "native_doctrine_actions_v2"
FLAG = "native_doctrine_actions"
BLOCK = "doctrine_actions_native"
GRAND = "doctrine.grand.unlock"
SUB = "doctrine.sub.unlock"
PROPOSALS = {GRAND: {"doctrine_key"}, SUB: {"folder", "track_key", "doctrine_key"}}
FIELDS = {kind: names | {"expected_date", "native_state", "private_evidence"}
          for kind, names in PROPOSALS.items()}
FEATURES = {GRAND: "grand_unlock", SUB: "sub_unlock"}
SCHEMA = "iron.doctrine-unlock-private.v1"
EVIDENCE_SUBDIRECTORY = "doctrine_actions"
XP_FIELDS = ("army_experience", "navy_experience", "air_experience")
XP_SCALE = 32768


def ready(status, kind=None):
    return (isinstance(status, dict) and status.get("operation") == OPERATION
            and status.get("xp_q15_scale") == XP_SCALE
            and all(status.get(name) is True for name in ("ok", "ready", "normal_command_queue", "empty_slot_only"))
            and all(status.get(feature) is True
                    for feature in (FEATURES.values() if kind is None else [FEATURES.get(kind)])))


def _key(value):
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_]{1,127}", value) is not None


def _field_int(value):
    return type(value) is int and value >= 0


def _folder(folders, label):
    return next((row for row in folders if row["folder"] == label), None)


def state(raw, country, date_raw=None):
    if (not isinstance(raw, dict) or not isinstance(country, str) or not re.fullmatch("[A-Z]{3}", country)
            or raw.get("country") != country or raw.get("operation") != OPERATION
            or raw.get("ok") is not True or raw.get("played") is not True or raw.get("paused") is not True
            or type(raw.get("date_raw")) is not int or raw["date_raw"] <= 0
            or (date_raw is not None and raw["date_raw"] != date_raw)):
        raise ValueError("requires the current paused own doctrine portfolio")
    xp = raw["xp_q15"]
    if not isinstance(xp, list) or len(xp) != len(XP_FIELDS) or not all(map(_field_int, xp)):
        raise ValueError("invalid own experience pools")
    folders = {}
    for folder in raw["folders"]:
        key = folder["folder"]
        grand = folder["grand_doctrine"]
        tracks = folder["tracks"]
        if (not _key(key) or key in folders or not isinstance(tracks, list)
                or (grand is not None and not _key(grand)) or (grand is None and tracks)):
            raise ValueError("invalid own doctrine folder")
        folders[key] = folder
        names = set()
        for track in tracks:
            name = track["track_key"]
            sub = track["sub_doctrine"]
            if (not _key(name) or name in names or (sub is not None and not _key(sub))
                    or not all(_field_int(track[field]) for field in
                               ("rewards", "mastery_raw", "mastery_bank_raw", "daily_mastery_raw"))):
                raise ValueError("invalid own doctrine track")
            names.add(name)
    if not folders:
        raise ValueError("native doctrine folders are unavailable")
    identities = set()
    for item in raw["choices"]:
        folder = folders.get(item["folder"])
        key = (item["kind"], item["folder"], item["track_key"], item["doctrine_key"])
        if (folder is None or not _key(item["doctrine_key"]) or key in identities
                or type(item["xp_type"]) is not int or not 1 <= item["xp_type"] <= 3
                or type(item["cost_xp"]) is not int or item["cost_xp"] <= 0
                or not _field_int(item["before_xp_q15"]) or type(item["track_index"]) is not int
                or item["before_xp_q15"] != xp[item["xp_type"] - 1]
                or item["cost_xp"] * XP_SCALE > item["before_xp_q15"]):
            raise ValueError("invalid normal doctrine quote")
        identities.add(key)
        index = item["track_index"]
        if item["kind"] == "grand":
            if index != -1 or item["track_key"] != "-" or folder["grand_doctrine"] is not None:
                raise ValueError("grand quote must be for an unselected folder")
        elif item["kind"] == "sub":
            tracks = folder["tracks"]
            if (not 0 <= index < len(tracks) or tracks[index]["track_key"] != item["track_key"]
                    or tracks[index]["sub_doctrine"] is not None):
                raise ValueError("subdoctrine quote must be for a vacant active track")
        else:
            raise ValueError("unknown doctrine quote kind")
    return deepcopy(raw)


def _native_settings(raw):
    return {"xp_q15": raw["xp_q15"], "folders": {
        folder["folder"]: {
            "grand_doctrine": folder["grand_doctrine"],
            "tracks": [{k: v for k, v in track.items() if k != "track_key"} for track in folder["tracks"]]
        } for folder in raw["folders"]
    }}


def _mastery_raw(value):
    return int(Decimal(str(value)) * 100000)


def _saved_settings(parsed, country):
    if "doctrine_unlock_private" in parsed:
        return parsed["doctrine_unlock_private"]
    folders, _ = doctrine_collections(parsed, country)
    if folders is None:
        raise ValueError("matching save lacks global own modern doctrine")
    experience = parsed["countries"][country]["experience_status"]
    if not isinstance(experience, dict):
        raise ValueError("matching save lacks the own experience pools")
    xp = [saved_xp_q15(experience.get(key, 0)) for key in XP_FIELDS]
    saved_folders = {}
    for folder in folders:
        tracks = []
        for row in folder.get("tracks") or ():
            tracks.append({"sub_doctrine": row.get("sub_doctrine"), "rewards": row.get("rewards", 0),
                           "mastery_raw": _mastery_raw(row.get("mastery", 0)),
                           "mastery_bank_raw": _mastery_raw(row.get("mastery_bank", 0)),
                           "daily_mastery_raw": _mastery_raw(row.get("daily_mastery", 0))})
        saved_folders[folder["folder"]] = {"grand_doctrine": folder.get("grand_doctrine"), "tracks": tracks}
    return {"xp_q15": xp, "folders": saved_folders}


def project(parsed, raw, country):
    snapshot = state(raw, country)
    if _saved_settings(parsed, country) != _native_settings(snapshot):
        raise ValueError("normal save doctrine states or exact experience differ from the own native inventory")
    return snapshot


def write_evidence(parsed, country, date_raw, path, source_save=None):
    settings = {"player": parsed["player"], "portfolio": _saved_settings(parsed, country)}
    return evidence.seal(SCHEMA, country, parsed["date"], date_raw, settings, path, source_save)


def read_evidence(ref, country, date_raw):
    return evidence.read(ref, SCHEMA, country, date_raw)


def private_parsed(value):
    return {"date": value["date"], "player": value["settings"]["player"],
            "doctrine_unlock_private": value["settings"]["portfolio"]}


def _choice(kind, args, raw):
    if kind not in FIELDS or any(not _key(args.get(key)) for key in PROPOSALS[kind]):
        raise ValueError("choose an exact offered doctrine definition")
    expected_kind = "grand" if kind == GRAND else "sub"
    candidates = [item for item in raw["choices"] if item["kind"] == expected_kind
                  and all(item.get(k) == args[k] for k in PROPOSALS[kind])]
    if len(candidates) != 1:
        raise ValueError("selected doctrine is not an exact offered own choice")
    return candidates[0]


def bind(kind, target, block, country, date_raw):
    if kind not in PROPOSALS or set(target) != PROPOSALS[kind] or not ready(block.get("capabilities"), kind):
        raise ValueError("doctrine unlock requires opt-in and an exact target-only proposal")
    args = {**deepcopy(target), "expected_date": date_raw,
            "native_state": state(block["state"], country, date_raw),
            "private_evidence": deepcopy(block["private_evidence"])}
    payload(country, kind, args, build=True)
    return args


def payload(country, kind, args, *, build=False):
    if kind not in FIELDS or set(args) != FIELDS[kind]:
        raise ValueError("wrong sealed doctrine fields")
    raw = state(args["native_state"], country, args["expected_date"])
    saved = private_parsed(read_evidence(args["private_evidence"], country, args["expected_date"]))
    project(saved, raw, country)
    item = _choice(kind, args, raw)
    stage = "build" if build else "normalPost"
    fields = ("kind", "folder", "track_key", "doctrine_key", "before_xp_q15", "cost_xp")
    wire = " ".join(map(str, (stage, country, args["expected_date"], *(item[k] for k in fields))))
    return OPERATION, wire


def matches_receipt(kind, args, receipt, *, posted):
    raw = args["native_state"]
    item = _choice(kind, args, raw)
    expected = {**item, "operation": OPERATION, "country": raw["country"], "date_raw": args["expected_date"],
                "ok": True, "constructed_verified": True, "can_execute": True,
                "probe_snapshot_unchanged": True, "posted": posted, "queue_accepted": posted,
                "effect_verified": False}
    return isinstance(receipt, dict) and all(type(receipt.get(k)) is type(v) and receipt[k] == v
                                              for k, v in expected.items())


def baseline(kind, args, current):
    before = args["native_state"]
    if state(current, before["country"], args["expected_date"]) != before:
        raise ValueError("own doctrine choice, progression or XP changed since freeze")


def resources(kind, args):
    item = _choice(kind, args, args["native_state"])
    return [("doctrine.portfolio", None), (XP_FIELDS[item["xp_type"] - 1], None)]


def _selected(kind, args, observed):
    item = _choice(kind, args, args["native_state"])
    folder = _folder(observed["folders"], item["folder"])
    if folder is None:
        return False
    if kind == GRAND:
        return folder["grand_doctrine"] == item["doctrine_key"]
    index = item["track_index"]
    tracks = folder["tracks"]
    return 0 <= index < len(tracks) and (tracks[index]["track_key"], tracks[index]["sub_doctrine"]) == (
        item["track_key"], item["doctrine_key"])


def _witness(item):
    return {key: item[key] for key in ("kind", "folder", "track_key", "doctrine_key")}


def effect(kind, args, current, *, before=None, after_clock=False, verified_target=None):
    try:
        frozen = args["native_state"]
        item = _choice(kind, args, frozen)
        current = state(current, frozen["country"])
        if not _selected(kind, args, current):
            return False
        if after_clock:
            old_folder = _folder(frozen["folders"], item["folder"])
            new_folder = _folder(current["folders"], item["folder"])
            return (current["date_raw"] >= args["expected_date"] and verified_target == _witness(item)
                    and (kind == GRAND or new_folder["grand_doctrine"] == old_folder["grand_doctrine"]))
        original = state(before or frozen, frozen["country"], args["expected_date"])
        if original != frozen or current["date_raw"] != args["expected_date"]:
            return False
        xp = original["xp_q15"].copy()
        xp[item["xp_type"] - 1] -= item["cost_xp"] * XP_SCALE
        if current["xp_q15"] != xp or [row["folder"] for row in current["folders"]] != [
                row["folder"] for row in original["folders"]]:
            return False
        for old, new in zip(original["folders"], current["folders"]):
            if old["folder"] != item["folder"]:
                if old != new:
                    return False
            elif kind == GRAND:
                if not new["tracks"]:
                    return False
            else:
                idx = item["track_index"]
                if (old["grand_doctrine"] != new["grand_doctrine"] or len(old["tracks"]) != len(new["tracks"])
                        or any(a != b for i, (a, b) in enumerate(zip(old["tracks"], new["tracks"])) if i != idx)):
                    return False
        return True
    except (KeyError, TypeError, ValueError):
        return False


def retention_target(kind, args, observed):
    if effect(kind, args, observed):
        return _witness(_choice(kind, args, args["native_state"]))
    return None


def saved_checks(kind, args, parsed, *, observed):
    country = args["native_state"]["country"]
    source = private_parsed(read_evidence(args["private_evidence"], country, args["expected_date"]))
    item = _choice(kind, args, args["native_state"])
    checks = {"same_date": parsed["date"] == source["date"],
              "actual_save_actor": parsed["player"] == country,
              "native_selected_only_and_exact_xp_debit": effect(kind, args, observed),
              "before_normal_save_matches": _saved_settings(source, country) == _native_settings(args["native_state"]),
              "after_normal_save_matches": _saved_settings(parsed, country) == _native_settings(observed)}
    return {"verified": all(checks.values()), "checks": checks, "xp_type": XP_FIELDS[item["xp_type"] - 1],
            "cost_xp": item["cost_xp"], "effect": _witness(item)}


def collections(block, country, date_raw):
    raw = state(block["state"], country, date_raw)
    folders = [{"id": folder["folder"], "country": country, "date_raw": date_raw, **folder}
               for folder in raw["folders"]]
    choices = [{"id": ":".join((item["kind"], item["folder"], item["track_key"], item["doctrine_key"])),
                "country": country, "date_raw": date_raw, **item,
                "xp_pool": XP_FIELDS[item["xp_type"] - 1], "xp_q15_scale": XP_SCALE}
               for item in raw["choices"]]
    return {"native_doctrine_status": folders, "native_doctrine_choices": choices}
