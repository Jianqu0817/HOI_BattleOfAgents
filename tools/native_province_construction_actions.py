"""Default-off, same-date native province construction player adapter."""
from copy import deepcopy

import native_private_fields as evidence
import native_province_construction as sdk

OPERATION = sdk.OPERATION
FLAG = "native_province_construction"
BLOCK = "province_construction_native"
ENQUEUE = "construction.province.enqueue"
REDUCE = "construction.province.reduce"
CANCEL = "construction.province.cancel"

SUPPLY_OPERATION = sdk.SUPPLY_OPERATION
SUPPLY_FLAG = "native_supply_node_construction"
SUPPLY_BLOCK = "supply_node_construction_native"
SUPPLY_ENQUEUE = "logistics.supply_node.enqueue"
SUPPLY_CANCEL = "logistics.supply_node.cancel"

PROPOSALS = {
    ENQUEUE: {"province_id", "building_type_id"},
    REDUCE: {"line_handle", "amount"},
    CANCEL: {"line_handle"},
    SUPPLY_ENQUEUE: {"province_id"},
    SUPPLY_CANCEL: {"line_handle"},
}
FEATURES = {ENQUEUE: "province_enqueue", REDUCE: "province_remove", CANCEL: "province_remove"}
SUPPLY_FEATURES = {SUPPLY_ENQUEUE: "province_enqueue", SUPPLY_CANCEL: "province_remove"}
FIELDS = {kind: fields | {"expected_date", "native_state", "private_evidence"}
          for kind, fields in PROPOSALS.items()}
SCOPE = "played_own_controlled_stock_province"
SCHEMA = "iron.province-construction-private.v1"
EVIDENCE_SUBDIRECTORY = "province_construction"


def domain(kind):
    if kind in FEATURES:
        return dict(flag=FLAG, block=BLOCK, operation=OPERATION)
    if kind in SUPPLY_FEATURES:
        return dict(flag=SUPPLY_FLAG, block=SUPPLY_BLOCK, operation=SUPPLY_OPERATION)
    raise ValueError("unknown province construction action")


def ready(status, kind=None):
    if kind is None:
        return isinstance(status, dict) and sdk.ready(status, operation=status.get("operation"))
    return kind in FIELDS and sdk.ready(status, operation=domain(kind)["operation"])


def state(raw, country, date_raw=None):
    if not isinstance(raw, dict) or raw.get("country") != country or (date_raw is not None and raw.get("date_raw") != date_raw):
        raise ValueError("province construction requires its frozen own paused queue")
    sdk._snapshot(raw)
    return deepcopy(raw)


def _own_scope(country, date_raw, native_world):
    if not isinstance(native_world, dict) or native_world.get("date_raw") != date_raw:
        raise ValueError("province construction requires matching live province control")
    provinces = native_world["provinces"]
    if isinstance(provinces, list):
        provinces = {str(row.get("id", row.get("province_id"))): row for row in provinces}
    return [str(key) for key, row in provinces.items() if row.get("controller") == country]


def project(parsed, raw, country, *, native_world):
    snapshot = state(raw, country)
    sdk.saved_queue(snapshot, parsed, expected_date=parsed["date"])
    _own_scope(country, snapshot["date_raw"], native_world)
    return snapshot


def write_evidence(parsed, country, date_raw, path, source_save=None, *, native_world=None, baseline_evidence=None):
    if native_world is not None:
        scope = _own_scope(country, date_raw, native_world)
    else:
        if (not isinstance(baseline_evidence, dict) or
                (baseline_evidence["schema"], baseline_evidence["country"], baseline_evidence["date_raw"], baseline_evidence["date"])
                != (SCHEMA, country, date_raw, parsed["date"])):
            raise ValueError("effect save requires the sealed same-hour own province scope")
        scope = baseline_evidence["settings"]["provinces"]
    production = parsed["countries"][country]["production"]
    settings = {"production": {k: deepcopy(production[k]) for k in ("general_lines",) if k in production},
                "player": parsed["player"],
                "provinces": {key: {"buildings": deepcopy(parsed["provinces"][key].get("buildings", {}))}
                              for key in scope if key in parsed["provinces"]}}
    return evidence.seal(SCHEMA, country, parsed["date"], date_raw, settings, path, source_save)


def read_evidence(ref, country, date_raw):
    return evidence.read(ref, SCHEMA, country, date_raw)


def private_parsed(value):
    settings = value["settings"]
    return {"date": value["date"], "player": settings["player"],
            "countries": {value["country"]: {"production": settings["production"]}},
            "provinces": settings["provinces"]}


def _quote(kind, args, raw):
    if raw["operation"] != domain(kind)["operation"]:
        raise ValueError("construction action and native domain do not match")
    if kind in (ENQUEUE, SUPPLY_ENQUEUE):
        building = args["building_type_id"] if kind == ENQUEUE else sdk.SUPPLY_NODE_TYPE
        return sdk.quote_enqueue(raw, args["province_id"], building)
    if kind == REDUCE:
        q = sdk.quote_remove(raw, args["line_handle"], amount=args["amount"])
        if q.amount >= q.expected_line_amount_raw:
            raise ValueError("reduce must leave a positive queued amount; use cancel for the whole line")
        return q
    if kind in (CANCEL, SUPPLY_CANCEL):
        return sdk.quote_remove(raw, args["line_handle"])
    raise ValueError("unknown province construction action")


def _before(args, tag):
    return private_parsed(read_evidence(args["private_evidence"], tag, args["expected_date"]))


def bind(kind, target, block, country, date_raw):
    if (kind not in FIELDS or set(target) != PROPOSALS[kind] or block.get("enabled") is not True
            or not ready(block.get("capabilities"), kind)):
        raise ValueError("province construction requires opt-in and an exact target-only proposal")
    args = {**deepcopy(target), "expected_date": date_raw, "native_state": state(block["state"], country, date_raw),
            "private_evidence": deepcopy(block["private_evidence"])}
    payload(country, kind, args, build=True)
    return args


def payload(country, kind, args, *, build=False):
    if kind not in FIELDS or set(args) != FIELDS[kind]:
        raise ValueError("wrong sealed province construction fields")
    raw = state(args["native_state"], country, args["expected_date"])
    quote = _quote(kind, args, raw)
    saved = _before(args, country)
    if str(quote.province_id) not in saved["provinces"]:
        raise ValueError("select a province with frozen own control and a matching save")
    sdk.matching_save(quote, raw, saved, expected_date=saved["date"])
    return quote.operation, quote.payload(post=not build)


def matches_receipt(kind, args, receipt, *, posted):
    return sdk.receipt_ready(receipt, _quote(kind, args, args["native_state"]), posted=posted)


def baseline(kind, args, current):
    raw = args["native_state"]
    if state(current, raw["country"], args["expected_date"]) != raw:
        raise ValueError("complete province construction queue changed since freeze")


def resources(kind, args):
    return [("construction.queue", None), ("construction.enqueue", None)]


def retention_target(kind, args, observed):
    before = args["native_state"]
    quote = _quote(kind, args, before)
    change, handle = sdk._native_delta(quote, before, observed)
    rows = sdk._snapshot(observed)
    line = next((row for row in rows if row["handle"] == handle), None)
    return {"effect": change, "line_handle": handle, "province_id": quote.province_id,
            "building_type_id": quote.building_type_id, "quantity": line["amount_raw"] if line else 0}


def effect(kind, args, current, *, before=None, after_clock=False, verified_target=None):
    try:
        frozen = args["native_state"]
        current = state(current, frozen["country"])
        if not after_clock:
            sdk._native_delta(_quote(kind, args, frozen), before or frozen, current)
            return True
        quote = _quote(kind, args, frozen)
        witness = verified_target
        if not isinstance(witness, dict) or current["operation"] != quote.operation or current["date_raw"] < quote.date_raw:
            return False
        h = sdk._handle(witness["line_handle"])
        reference = sdk._reference(quote.province_id, quote.building_type_id)
        if (witness["province_id"], witness["building_type_id"]) != (quote.province_id, quote.building_type_id):
            return False
        line = next((row for row in sdk._snapshot(current) if row["handle"] == h), None)
        previous = next((row for row in sdk._snapshot(frozen) if row["handle"] == h), None)
        if kind in (CANCEL, SUPPLY_CANCEL):
            return h == quote.line_handle and witness["effect"] == "cancelled" and witness["quantity"] == 0 and line is None
        if kind == REDUCE:
            if h != quote.line_handle or witness["effect"] != "reduced":
                return False
            amount = quote.expected_line_amount_raw - quote.amount
        elif witness["effect"] == "appended" and previous is None:
            amount = 1
        elif kind == ENQUEUE and witness["effect"] == "increased" and previous and previous["reference"] == reference:
            amount = previous["amount_raw"] + 1
        else:
            return False
        return (line is not None and line["reference"] == reference and
                line["amount_raw"] == amount == witness["quantity"])
    except (KeyError, TypeError, ValueError):
        return False


def saved_checks(kind, args, parsed, *, observed):
    raw = args["native_state"]
    quote = _quote(kind, args, raw)
    old = _before(args, quote.country)
    try:
        if parsed["player"] != quote.country:
            raise ValueError("effect save did not have the acting country played")
        result = sdk.verify_effect(quote, raw, observed, old, parsed, expected_date=old["date"])
        return {**result, "checks": {"same_date": True, "exact_native_and_saved_queue_delta": True,
                                     "built_target_unchanged": True}}
    except (KeyError, TypeError, ValueError) as exc:
        return {"verified": False, "checks": {}, "error": str(exc), "completed": False}


def collections(block, country, date_raw):
    raw = state(block["state"], country, date_raw)
    rows = sdk._snapshot(raw)
    saved = _before({"private_evidence": block["private_evidence"], "expected_date": date_raw}, country)
    supported = sdk.TEMPLATES[raw["operation"]]
    lines = []
    for row in rows:
        ref = row["reference"]
        if (ref and ref["location_kind"] == "province" and ref["slot_id"] == 0
                and ref["building_type_id"] in supported and row["amount_raw"] > 0
                and str(ref["location_id"]) in saved["provinces"]):
            lines.append({"id": row["handle"], "line_handle": row["handle"],
                          "province_id": ref["location_id"], "building_type_id": ref["building_type_id"],
                          "amount": row["amount_raw"], "priority": row["priority"],
                          "country": country, "date_raw": date_raw})
    if raw["operation"] == SUPPLY_OPERATION:
        return {"native_supply_node_construction_queue": lines}
    types = [{"id": kind, "building_type_id": kind, "building": name, "enqueue_amount": 1,
              "country": country, "date_raw": date_raw, "qualification": "normal_Can_checked_after_target_selection"}
             for kind, name in supported.items()]
    return {"native_province_construction_types": types, "native_province_construction_queue": lines}
