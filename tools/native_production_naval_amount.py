"""One original plus/minus click for the remaining ships on an owned naval line."""
from copy import deepcopy

from army_actions import many
from native_production_actions import handle
from native_production_equipment_conversion import LINE_COLLECTIONS, SAVE_FIELDS, _row_type, _saved_identity, _units_raw
import native_private_fields as evidence

OPERATION = "native_production_naval_amount_v1"
FLAG = "native_production_naval_amount"
BLOCK = "production_naval_amount_native"
SET = "production.naval_amount.set"
PROPOSALS = {SET: {"line_handle", "amount"}}
FEATURES = {SET: "naval_amount_set"}
FIELDS = {kind: fields | {"expected_date", "native_state", "private_evidence"}
          for kind, fields in PROPOSALS.items()}
SCHEMA = "iron.naval-production-amount-private.v1"
EVIDENCE_SUBDIRECTORY = "production_naval_amount"
UNLIMITED = -1
MAX_AMOUNT = 0x7FFFFFFF


def ready(status, kind=None):
    required = ("ok", "ready", "normal_command_queue", "naval_amount_set", "ordinary_no_mio_naval_only", "one_stock_click")
    return ((kind is None or kind in PROPOSALS) and isinstance(status, dict)
            and status.get("operation") == OPERATION and status.get("unlimited_sentinel") == UNLIMITED
            and status.get("cancel_line") is False and all(status.get(key) is True for key in required))


def _count_choices(amount):
    if amount == UNLIMITED:
        return [1]
    if amount == 1:
        return [UNLIMITED, 2]
    if 1 < amount <= MAX_AMOUNT:
        return [amount - 1] if amount == MAX_AMOUNT else [amount - 1, amount + 1]
    return []


def state(raw, country, date_raw=None):
    if (not isinstance(raw, dict) or raw.get("operation") != OPERATION or raw.get("country") != country
            or any(raw.get(key) is not True for key in ("ok", "paused", "played"))
            or type(raw.get("date_raw")) is not int or raw["date_raw"] <= 0
            or (date_raw is not None and raw["date_raw"] != date_raw)):
        raise ValueError("naval production quantity requires its own paused inventory")
    lines = raw["lines"]
    if raw["queue_count"] != len(lines):
        raise ValueError("complete production queue unavailable")
    identities = set()
    for index, row in enumerate(lines):
        native_type = _row_type(row)
        identity = handle(row["line_handle"], native_type)
        handle(row["variant_handle"], 70)
        if (native_type not in LINE_COLLECTIONS or identity in identities or row["priority"] != index
                or any(type(row[key]) is not int or row[key] < 0 for key in ("requested_factories", "active_factories"))):
            raise ValueError("invalid or duplicate live production line")
        identities.add(identity)
        naval = row["naval"]
        if naval is None:
            continue
        if (native_type != 57 or type(naval["manufacturer_known"]) is not bool
                or type(naval["amount"]) is not int or not UNLIMITED <= naval["amount"] <= MAX_AMOUNT
                or any(type(naval[key]) is not int or naval[key] < 0 for key in
                       ("work_raw", "unit_cost_raw", "speed_raw", "reserved_crew"))):
            raise ValueError("invalid native ordinary naval line work or remaining count")
        if naval["manufacturer_handle"] is not None:
            handle(naval["manufacturer_handle"], 79)
    return deepcopy(raw)


def _saved_match(parsed, raw):
    production = parsed["countries"][raw["country"]]["production"]
    records = {}
    for native_type, collection in LINE_COLLECTIONS.items():
        for row in many(production.get(collection)):
            identity = _saved_identity(row)
            if identity in records or row["id"]["type"] != native_type:
                raise ValueError("normal save duplicate or wrongly typed production entry")
            records[identity] = row
    if set(records) != {row["line_handle"] for row in raw["lines"]}:
        raise ValueError("normal save and live production identities differ")
    for line in raw["lines"]:
        row = records[line["line_handle"]]
        if (row["priority"] != line["priority"]
                or _saved_identity({"id": row["equipment_variant_index"]}) != line["variant_handle"]):
            raise ValueError("normal save production order or equipment variant differs")
        naval = line["naval"]
        if naval is not None and (
                row["amount"] != naval["amount"] or _units_raw(row.get("produced", 0)) != naval["work_raw"]
                or _units_raw(row.get("cost", 0)) != naval["unit_cost_raw"]
                or row.get("reserved_manpower", 0) != naval["reserved_crew"]
                or row.get("requested_factories", 0) != line["requested_factories"]):
            raise ValueError("normal save naval amount, production work, crew, unit cost or requested dockyards differ")
    return production, records


def project(parsed, raw, country):
    checked = state(raw, country)
    _saved_match(parsed, checked)
    return checked


def write_evidence(parsed, country, date_raw, path, source_save=None):
    production = parsed["countries"][country]["production"]
    settings = {"player": parsed["player"],
                "production": {key: deepcopy(production[key]) for key in SAVE_FIELDS if key in production}}
    return evidence.seal(SCHEMA, country, parsed["date"], date_raw, settings, path, source_save)


def read_evidence(ref, country, date_raw):
    return evidence.read(ref, SCHEMA, country, date_raw)


def private_parsed(value):
    saved = value["settings"]
    return {"date": value["date"], "player": saved["player"],
            "countries": {value["country"]: {"production": saved["production"]}}}


def _selection(target, raw):
    identity = handle(target["line_handle"], 57)
    line = next((row for row in raw["lines"] if row["line_handle"] == identity), None)
    naval = line["naval"] if line else None
    if naval is None or naval["manufacturer_known"] is not True or naval["manufacturer_handle"] is not None:
        raise ValueError("select one ordinary owned no-MIO naval production line, not a refit")
    amount = target["amount"]
    if type(amount) is not int or amount not in _count_choices(naval["amount"]):
        raise ValueError("choose one original plus or minus step; zero does not mean unlimited")
    return line


def bind(kind, target, block, country, date_raw):
    if kind not in PROPOSALS or set(target) != PROPOSALS[kind] or not ready(block.get("capabilities"), kind):
        raise ValueError("naval production quantity requires opt-in and an exact target-only proposal")
    args = {**deepcopy(target), "expected_date": date_raw, "native_state": state(block["state"], country, date_raw),
            "private_evidence": deepcopy(block["private_evidence"])}
    payload(country, kind, args, build=True)
    return args


def payload(country, kind, args, *, build=False):
    if kind not in FIELDS or set(args) != FIELDS[kind]:
        raise ValueError("wrong sealed naval production amount fields")
    date = args["expected_date"]
    raw = state(args["native_state"], country, date)
    prior = private_parsed(read_evidence(args["private_evidence"], country, date))
    _saved_match(prior, raw)
    line = _selection(args, raw)
    naval = line["naval"]
    wire = ["build" if build else "normalPost", country, date, raw["queue_count"], line["line_handle"],
            line["variant_handle"], line["priority"], line["requested_factories"], line["active_factories"],
            naval["work_raw"], naval["unit_cost_raw"], naval["reserved_crew"], naval["amount"], args["amount"]]
    return OPERATION, " ".join(map(str, wire))


def matches_receipt(kind, args, receipt, *, posted):
    raw = args["native_state"]
    line = _selection(args, raw)
    naval = line["naval"]
    expected = {
        "operation": OPERATION, "ok": True, "country": raw["country"], "date_raw": raw["date_raw"],
        "line_handle": line["line_handle"], "variant_handle": line["variant_handle"],
        "amount_before": naval["amount"], "amount_after": args["amount"], "work_raw": naval["work_raw"],
        "reserved_crew": naval["reserved_crew"], "constructed_verified": True, "can_execute": True,
        "probe_snapshot_unchanged": True, "posted": posted, "queue_accepted": posted, "effect_verified": False,
    }
    return isinstance(receipt, dict) and set(expected) <= set(receipt) and all(
        type(receipt[key]) is type(value) and receipt[key] == value for key, value in expected.items()
    )


def resources(kind, args):
    return [("production.line", int(handle(args["line_handle"], 57), 16)),
            ("production.lifecycle", None), ("equipment_inventory", None)]


def baseline(kind, args, current):
    old = args["native_state"]
    if state(current, old["country"], args["expected_date"]) != old:
        raise ValueError("complete own paused production queue or naval work changed")


def retention_target(kind, args, observed):
    old = args["native_state"]
    current = state(observed, old["country"], args["expected_date"])
    line = _selection(args, old)
    expected = deepcopy(old)
    expected["lines"][line["priority"]]["naval"]["amount"] = args["amount"]
    if current != expected:
        raise ValueError("live production changed more than the selected naval count")
    return {"line_handle": line["line_handle"], "variant_handle": line["variant_handle"], "amount": args["amount"]}


def effect(kind, args, current, *, before=None, after_clock=False, verified_target=None):
    try:
        old = args["native_state"]
        if not after_clock:
            if before is not None:
                baseline(kind, args, before)
            retention_target(kind, args, current)
            return True
        line = _selection(args, old)
        witness = {"line_handle": line["line_handle"], "variant_handle": line["variant_handle"], "amount": args["amount"]}
        raw = state(current, old["country"])
        selected = next((row for row in raw["lines"] if row["line_handle"] == line["line_handle"]), None)
        return (raw["date_raw"] >= args["expected_date"] and verified_target == witness and selected is not None
                and selected["variant_handle"] == line["variant_handle"] and selected["naval"] is not None
                and selected["naval"]["amount"] == args["amount"])
    except (KeyError, TypeError, ValueError):
        return False


def saved_checks(kind, args, parsed, *, observed):
    old = args["native_state"]
    country, date = old["country"], args["expected_date"]
    try:
        prior = private_parsed(read_evidence(args["private_evidence"], country, date))
        if parsed["date"] != prior["date"] or parsed["player"] != country:
            raise ValueError("normal effect save must be the same hour and acting country")
        witness = retention_target(kind, args, observed)
        before, old_lines = _saved_match(prior, old)
        after, new_lines = _saved_match(parsed, observed)
        selected = witness["line_handle"]
        expected = dict(old_lines, **{selected: dict(old_lines[selected], amount=args["amount"])})
        if expected != new_lines or any(before.get(key) != after.get(key) for key in ("general_lines", "equipments")):
            raise ValueError("normal save changed unrelated lines, existing work, deployment or stockpile")
    except (KeyError, TypeError, ValueError) as error:
        return {"verified": False, "checks": {}, "error": str(error), "ship_completed": False}
    return {
        "verified": True,
        "checks": {"same_date": True, "exact_saved_remaining_amount": True, "complete_queue_and_stock_retained": True,
                   "selected_work_crew_and_deployment_retained": True},
        "effect": witness,
        "before_saved_line": old_lines[selected],
        "after_saved_line": new_lines[selected],
        "ship_completed": False,
    }


def collections(block, country, date_raw):
    raw = state(block["state"], country, date_raw)
    rows = [
        {"id": line["line_handle"], "country": country, "date_raw": date_raw,
         **line, "remaining_amount": line["naval"]["amount"], "amount_choices": _count_choices(line["naval"]["amount"])}
        for line in raw["lines"] if line["naval"] is not None and line["naval"]["manufacturer_known"] is True
        and line["naval"]["manufacturer_handle"] is None and _count_choices(line["naval"]["amount"])
    ]
    return {"native_naval_production_amount_lines": rows}
