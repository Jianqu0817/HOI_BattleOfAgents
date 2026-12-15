"""Toggle the original Convert from Stockpile setting on one owned military line."""
from copy import deepcopy
from decimal import Decimal

from army_actions import many
from native_production_actions import handle
import native_private_fields as evidence

OPERATION = "native_production_equipment_conversion_v1"
FLAG = "native_production_equipment_conversion"
BLOCK = "production_equipment_conversion_native"
SET = "production.equipment_conversion.set"
PROPOSALS = {SET: {"line_handle", "enabled"}}
FEATURES = {SET: "equipment_conversion_toggle"}
FIELDS = {kind: target | {"expected_date", "native_state", "private_evidence"}
          for kind, target in PROPOSALS.items()}
SCHEMA = "iron.production-equipment-conversion-private.v1"
EVIDENCE_SUBDIRECTORY = "production_equipment_conversion"
STOCK_SCALE = 100000
LINE_COLLECTIONS = {56: "military_lines", 57: "naval_lines", 71: "ship_refit_lines"}
SAVE_FIELDS = (*LINE_COLLECTIONS.values(), "general_lines", "equipments")
MODE_FIELD = "is_converting"
RECIPE_FIELDS = {MODE_FIELD, "speed", "non_conversion_speed", "resources"}


def ready(status, kind=None):
    required = ("ok", "ready", "normal_command_queue", "equipment_conversion_toggle", "military_no_mio_only",
                "ordered_original_stock_sources", "stockpile_menu_unlocked")
    return (
        (kind is None or kind in PROPOSALS) and isinstance(status, dict)
        and status.get("operation") == OPERATION and status.get("stock_scale") == STOCK_SCALE
        and all(status.get(key) is True for key in required)
    )


def _units_raw(value):
    if type(value) not in (int, float):
        raise ValueError("normal save stock or production work is not numeric")
    raw = Decimal(str(value)) * STOCK_SCALE
    if not raw.is_finite() or raw < 0 or raw != raw.to_integral_value():
        raise ValueError("normal save quantity does not match exact native fixed point")
    return int(raw)


def _row_type(row):
    full = int(row["line_handle"], 16)
    return full & 0xFFFFFFFF


def state(raw, country, date_raw=None):
    if (not isinstance(raw, dict) or raw.get("operation") != OPERATION or raw.get("country") != country
            or any(raw.get(key) is not True for key in ("ok", "paused", "played", "stockpile_menu_unlocked"))
            or type(raw.get("date_raw")) is not int or raw["date_raw"] <= 0
            or (date_raw is not None and raw["date_raw"] != date_raw)):
        raise ValueError("stockpile conversion requires its enabled own paused inventory")
    lines = raw["lines"]
    if raw["queue_count"] != len(lines):
        raise ValueError("complete production line inventory unavailable")
    identities = set()
    for priority, row in enumerate(lines):
        line_type = _row_type(row)
        identity = handle(row["line_handle"], line_type)
        variant = handle(row["variant_handle"], 70)
        if (line_type not in LINE_COLLECTIONS or identity in identities or row["priority"] != priority
                or any(type(row[key]) is not int or row[key] < 0 for key in
                       ("requested_factories", "active_factories", "work_raw"))
                or type(row["type_supports_conversion"]) is not bool or type(row["converting"]) is not bool
                or (line_type != 56 and (row["type_supports_conversion"] or row["converting"]))):
            raise ValueError("invalid or duplicate complete production line")
        identities.add(identity)
        sources = set()
        for entry in row["sources"]:
            source = handle(entry["variant_handle"], 70)
            if (source == variant or source in sources or row["manufacturer_handle"] is not None
                    or not row["type_supports_conversion"] or not isinstance(entry["definition"], str)
                    or not entry["definition"] or type(entry["stock_raw"]) is not int or entry["stock_raw"] <= 0):
                raise ValueError("invalid original ordered stockpile conversion source")
            sources.add(source)
    return deepcopy(raw)


def _saved_identity(row):
    identity = row["id"]
    number, native_type = identity["id"], identity["type"]
    if type(number) is not int or number <= 0 or type(native_type) is not int:
        raise ValueError("normal save missing exact typed production identity")
    return f"0x{(number << 32) | native_type:x}"


def _saved_match(parsed, raw):
    production = parsed["countries"][raw["country"]]["production"]
    records = {}
    for native_type, collection in LINE_COLLECTIONS.items():
        for row in many(production.get(collection)):
            identity = _saved_identity(row)
            if identity in records or row["id"]["type"] != native_type:
                raise ValueError("normal save duplicate or wrongly typed production line")
            records[identity] = row
    stocks = {}
    for row in many(production.get("equipments", {}).get("equipment")):
        identity = _saved_identity(row)
        if identity in stocks or row["id"]["type"] != 70:
            raise ValueError("normal save duplicate or wrongly typed stockpile variant")
        stocks[identity] = _units_raw(row["amount"])
    if set(records) != {line["line_handle"] for line in raw["lines"]}:
        raise ValueError("normal save and native complete production identities differ")
    for line in raw["lines"]:
        row = records[line["line_handle"]]
        if (row["priority"] != line["priority"] or
                _saved_identity({"id": row["equipment_variant_index"]}) != line["variant_handle"]):
            raise ValueError("normal save production line order or target model differs")
        if _row_type(line) != 56:
            continue
        if (row.get(MODE_FIELD, False) is not line["converting"]
                or row.get("requested_factories", 0) != line["requested_factories"]
                or _units_raw(row.get("produced", 0)) != line["work_raw"]):
            raise ValueError("normal save military toggle, requested factories or invested work differs")
        if any(stocks.get(source["variant_handle"]) != source["stock_raw"] for source in line["sources"]):
            raise ValueError("normal save exact stockpile variant quantity differs")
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
    identity = handle(target["line_handle"], 56)
    enabled = target["enabled"]
    selected = next((line for line in raw["lines"] if line["line_handle"] == identity), None)
    if (type(enabled) is not bool or selected is None or selected["manufacturer_handle"] is not None
            or not selected["type_supports_conversion"] or selected["converting"] == enabled):
        raise ValueError("choose one eligible own military line and the other conversion state")
    if enabled and not selected["sources"]:
        raise ValueError("the original stockpile menu has no convertible source")
    first = selected["sources"][0] if enabled else None
    return selected, first


def bind(kind, target, block, country, date_raw):
    if kind not in PROPOSALS or set(target) != PROPOSALS[kind] or not ready(block.get("capabilities"), kind):
        raise ValueError("stockpile conversion requires opt-in and an exact target-only proposal")
    args = {**deepcopy(target), "expected_date": date_raw, "native_state": state(block["state"], country, date_raw),
            "private_evidence": deepcopy(block["private_evidence"])}
    payload(country, kind, args, build=True)
    return args


def payload(country, kind, args, *, build=False):
    if kind not in FIELDS or set(args) != FIELDS[kind]:
        raise ValueError("wrong sealed stockpile conversion fields")
    date = args["expected_date"]
    raw = state(args["native_state"], country, date)
    prior = private_parsed(read_evidence(args["private_evidence"], country, date))
    _saved_match(prior, raw)
    line, first = _selection(args, raw)
    wire = ["build" if build else "normalPost", country, date, raw["queue_count"], line["line_handle"],
            line["variant_handle"], line["priority"], line["requested_factories"], line["active_factories"],
            int(line["converting"]), int(args["enabled"]), first["variant_handle"] if first else "-",
            first["stock_raw"] if first else 0]
    return OPERATION, " ".join(map(str, wire))


def matches_receipt(kind, args, receipt, *, posted):
    raw = args["native_state"]
    line, first = _selection(args, raw)
    expected = {
        "operation": OPERATION, "ok": True, "country": raw["country"], "date_raw": raw["date_raw"],
        "line_handle": line["line_handle"], "variant_handle": line["variant_handle"], "enabled": args["enabled"],
        "first_source_handle": first["variant_handle"] if first else None,
        "first_source_stock_raw": first["stock_raw"] if first else 0,
        "constructed_verified": True, "can_execute": True, "probe_snapshot_unchanged": True,
        "posted": posted, "queue_accepted": posted, "effect_verified": False,
    }
    return isinstance(receipt, dict) and set(expected) <= set(receipt) and all(
        type(receipt[key]) is type(value) and receipt[key] == value for key, value in expected.items()
    )


def resources(kind, args):
    return [("production.line", int(handle(args["line_handle"], 56), 16)),
            ("production.lifecycle", None), ("equipment_inventory", None)]


def baseline(kind, args, current):
    old = args["native_state"]
    if state(current, old["country"], args["expected_date"]) != old:
        raise ValueError("complete original production and stockpile conversion baseline changed")


def retention_target(kind, args, observed):
    old = args["native_state"]
    current = state(observed, old["country"], args["expected_date"])
    line, first = _selection(args, old)
    expected = deepcopy(old)
    expected["lines"][line["priority"]]["converting"] = args["enabled"]
    if current != expected:
        raise ValueError("readback changed more than the selected original production mode")
    return {"line_handle": line["line_handle"], "variant_handle": line["variant_handle"],
            "enabled": args["enabled"], "first_source": deepcopy(first)}


def effect(kind, args, current, *, before=None, after_clock=False, verified_target=None):
    try:
        old = args["native_state"]
        if not after_clock:
            if before is not None:
                baseline(kind, args, before)
            retention_target(kind, args, current)
            return True
        raw = state(current, old["country"])
        line, first = _selection(args, old)
        witness = {"line_handle": line["line_handle"], "variant_handle": line["variant_handle"],
                   "enabled": args["enabled"], "first_source": first}
        later = next((row for row in raw["lines"] if row["line_handle"] == line["line_handle"]), None)
        return (raw["date_raw"] >= args["expected_date"] and verified_target == witness and later is not None
                and later["variant_handle"] == line["variant_handle"] and later["converting"] is args["enabled"])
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
        before, before_lines = _saved_match(prior, old)
        after, after_lines = _saved_match(parsed, observed)
        selected = witness["line_handle"]
        left, right = before_lines[selected], after_lines[selected]
        if (any(before.get(key) != after.get(key) for key in ("general_lines", "equipments"))
                or any(before_lines[key] != after_lines[key] for key in before_lines if key != selected)
                or {k: v for k, v in left.items() if k not in RECIPE_FIELDS} !=
                   {k: v for k, v in right.items() if k not in RECIPE_FIELDS}):
            raise ValueError("normal save changed unrelated queues, stockpile or selected line work")
    except (KeyError, TypeError, ValueError) as error:
        return {"verified": False, "checks": {}, "error": str(error), "conversion_completed": False}
    return {
        "verified": True,
        "checks": {"same_date": True, "exact_selected_conversion_mode": True, "complete_queue_retained": True,
                   "stockpile_and_invested_work_unchanged": True},
        "effect": witness,
        "before_recipe": {key: left[key] for key in sorted(RECIPE_FIELDS) if key in left},
        "after_recipe": {key: right[key] for key in sorted(RECIPE_FIELDS) if key in right},
        "conversion_completed": False,
    }


def collections(block, country, date_raw):
    raw = state(block["state"], country, date_raw)
    rows = [
        {"id": row["line_handle"], "country": country, "date_raw": date_raw, **row,
         "can_enable": not row["converting"] and bool(row["sources"]),
         "can_disable": row["converting"]}
        for row in raw["lines"] if _row_type(row) == 56 and row["manufacturer_handle"] is None
        and row["type_supports_conversion"] and (row["sources"] or row["converting"])
    ]
    return {"native_production_equipment_conversion_lines": rows}
