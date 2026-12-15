"""Original one-factory state conversion and exact queued-conversion cancellation."""
from copy import deepcopy

from native_logistics_construction_actions import allocation_ledger
import native_private_fields as evidence
import native_province_construction as construction

OPERATION = "native_factory_conversion_v1"
FLAG = "native_factory_conversion"
BLOCK = "factory_conversion_native"
CONVERT = "construction.factory.convert"
CANCEL = "construction.factory.convert.cancel"
PROPOSALS = {CONVERT: {"state_id", "direction"}, CANCEL: {"line_handle"}}
FEATURES = {CONVERT: "factory_convert", CANCEL: "factory_convert_cancel"}
FIELDS = {kind: fields | {"expected_date", "native_state", "private_evidence"}
          for kind, fields in PROPOSALS.items()}
SCHEMA = "iron.factory-conversion-private.v1"
EVIDENCE_SUBDIRECTORY = "factory_conversion"
INDUSTRY = {20013: "industrial_complex", 20002: "arms_factory"}
DIRECTION = {"civ_to_mil": (20013, 20002), "mil_to_civ": (20002, 20013)}
LEVEL_FIELDS = ("civilian", "military")


def ready(status, kind=None):
    return (isinstance(status, dict) and status.get("operation") == OPERATION and
            status.get("unmodified_click_mode") == 2 and
            all(status.get(key) is True for key in ("ok", "ready", "normal_command_queue", "one_existing_factory"))
            and all(status.get(feature) is True
                    for feature in (FEATURES.values() if kind is None else [FEATURES.get(kind)])))


def _positive(value):
    return type(value) is int and value > 0


def _inventory(raw):
    return construction._snapshot(raw, operation=OPERATION)


def state(raw, country, date_raw=None):
    if (not isinstance(raw, dict) or raw.get("country") != country
            or (date_raw is not None and raw.get("date_raw") != date_raw)):
        raise ValueError("factory conversion requires the frozen own paused queue")
    lines = {row["handle"]: row for row in _inventory(raw)}
    known = set()
    for row in raw["conversions"]:
        handle = row["line_handle"]
        selected = lines.get(handle)
        if (handle in known or not selected or selected["kind"] != "building_construction"
                or row["destination_type_id"] not in INDUSTRY or not _positive(row["cost"])
                or not _positive(row["state_id"]) or not _positive(row["amount"])
                or selected["amount_raw"] != row["amount"]
                or selected["reference"] != {"location_kind": "state", "location_id": row["state_id"],
                                             "building_type_id": row["destination_type_id"], "slot_id": 0}):
            raise ValueError("conversion row does not bind the exact stock building queue")
        known.add(handle)
    keys = set()
    for site in raw["states"]:
        sid = site["state_id"]
        if (not _positive(sid) or sid in keys or any(type(site[k]) is not int or site[k] < 0 for k in LEVEL_FIELDS)
                or not any(site[k] for k in LEVEL_FIELDS)
                or any(type(site[direction + "_menu"]) is not bool for direction in DIRECTION)):
            raise ValueError("invalid owned factory state")
        keys.add(sid)
    if any(not _positive(raw[direction + "_cost"]) for direction in DIRECTION):
        raise ValueError("original conversion price unavailable")
    return deepcopy(raw)


def _saved_states(parsed, country):
    result = {}
    for key, row in parsed["states"].items():
        if row.get("owner") != country or row.get("controller", country) != country:
            continue
        buildings = row.get("buildings", {})
        factories = {kind: deepcopy(value) for kind, value in buildings.items() if kind in INDUSTRY.values()}
        if any(value.get("level", 0) > 0 for value in factories.values()):
            result[str(key)] = {"owner": country, "buildings": factories}
    return result


def _levels(site):
    return tuple(site["buildings"].get(INDUSTRY[ident], {}).get("level", 0) for ident in (20013, 20002))


def _saved_queue(parsed, raw):
    records = construction.saved_queue(raw, parsed, expected_date=parsed["date"], operation=OPERATION)
    expected_conversion = {construction._key(line["line_handle"]): line for line in raw["conversions"]}
    if {key for key, record in records.items() if record["row"].get("conversion") is True} != set(expected_conversion):
        raise ValueError("normal save conversion flags differ from native queue")
    for key, line in expected_conversion.items():
        record = records[key]
        row = record["row"]
        if (record["kind"] != "building"
                or row.get("building") != {"template": INDUSTRY[line["destination_type_id"]], "location": line["state_id"]}
                or row.get("amount") != line["amount"] or row.get("cost") != line["cost"]):
            raise ValueError("normal save conversion cost, amount or destination differs")
    return records


def project(parsed, raw, country):
    checked = state(raw, country)
    _saved_queue(parsed, checked)
    states = _saved_states(parsed, country)
    if {str(row["state_id"]) for row in checked["states"]} != set(states) or any(
            _levels(states[str(row["state_id"])]) != (row["civilian"], row["military"])
            for row in checked["states"]):
        raise ValueError("normal save own built factory stock differs from native")
    return checked


def write_evidence(parsed, country, date_raw, path, source_save=None):
    production = parsed["countries"][country]["production"]
    settings = {"player": parsed["player"],
                "production": {key: deepcopy(production[key]) for key in ("general_lines",) if key in production},
                "states": _saved_states(parsed, country)}
    return evidence.seal(SCHEMA, country, parsed["date"], date_raw, settings, path, source_save)


def read_evidence(ref, country, date_raw):
    return evidence.read(ref, SCHEMA, country, date_raw)


def private_parsed(value):
    saved = value["settings"]
    return {"date": value["date"], "player": saved["player"], "states": saved["states"],
            "countries": {value["country"]: {"production": saved["production"]}}}


def _quote(kind, target, raw):
    if kind == CANCEL:
        handle = construction._handle(target["line_handle"])
        row = next((item for item in raw["conversions"] if item["line_handle"] == handle), None)
        if row is None or row["amount"] != 1:
            raise ValueError("cancel requires an actual single-level conversion line")
        direction = "civ_to_mil" if row["destination_type_id"] == 20002 else "mil_to_civ"
        sid, cost = row["state_id"], row["cost"]
    elif kind == CONVERT:
        sid, direction = target["state_id"], target["direction"]
        if not _positive(sid) or not isinstance(direction, str) or direction not in DIRECTION:
            raise ValueError("choose one owned state and an original factory direction")
        if any(row["state_id"] == sid for row in raw["conversions"]):
            raise ValueError("state already has a conversion; choose explicit cancellation instead")
        handle, cost = None, raw[direction + "_cost"]
    else:
        raise ValueError("unknown factory conversion action")
    site = next((row for row in raw["states"] if row["state_id"] == sid), None)
    if site is None or (kind == CONVERT and not site[direction + "_menu"]):
        raise ValueError("owned built factory source does not qualify in the stock menu")
    return {"state_id": sid, "direction": direction, "civilian": site["civilian"],
            "military": site["military"], "cost": cost, "line_handle": handle}


def bind(kind, target, block, country, date_raw):
    if kind not in PROPOSALS or set(target) != PROPOSALS[kind] or not ready(block.get("capabilities"), kind):
        raise ValueError("factory conversion requires opt-in and a target-only proposal")
    args = {**deepcopy(target), "expected_date": date_raw, "native_state": state(block["state"], country, date_raw),
            "private_evidence": deepcopy(block["private_evidence"])}
    payload(country, kind, args, build=True)
    return args


def payload(country, kind, args, *, build=False):
    if kind not in FIELDS or set(args) != FIELDS[kind]:
        raise ValueError("wrong sealed factory conversion fields")
    date = args["expected_date"]
    raw = state(args["native_state"], country, date)
    source = private_parsed(read_evidence(args["private_evidence"], country, date))
    project(source, raw, country)
    quote = _quote(kind, args, raw)
    count = raw["mixed"]["snapshot"]["queue_count"]
    verb = ("build_cancel" if build else "post_cancel") if kind == CANCEL else ("build" if build else "normalPost")
    fields = ("state_id", "direction", "civilian", "military", "cost")
    wire = [verb, country, date, count, *(quote[k] for k in fields)]
    if kind == CANCEL:
        wire.append(quote["line_handle"])
    return OPERATION, " ".join(map(str, wire))


def matches_receipt(kind, args, receipt, *, posted):
    raw = args["native_state"]
    quote = _quote(kind, args, raw)
    source, destination = DIRECTION[quote["direction"]]
    expected = {**quote, "operation": OPERATION, "ok": True, "country": raw["country"], "date_raw": raw["date_raw"],
                "before_queue_count": raw["mixed"]["snapshot"]["queue_count"], "source_type_id": source,
                "destination_type_id": destination, "amount": 1, "constructed_verified": True,
                "can_execute": True, "probe_snapshot_unchanged": True, "posted": posted,
                "queue_accepted": posted, "effect_verified": False}
    if kind == CONVERT:
        expected.pop("line_handle")
        expected["unmodified_click_mode"] = 2
    return isinstance(receipt, dict) and all(type(receipt.get(k)) is type(v) and receipt[k] == v
                                              for k, v in expected.items())


def baseline(kind, args, current):
    frozen = args["native_state"]
    if state(current, frozen["country"], args["expected_date"]) != frozen:
        raise ValueError("complete factory conversion baseline changed")


def resources(kind, args):
    return [("construction.queue", None), ("construction.enqueue", None)]


def _physical(raw):
    return {row["state_id"]: (row["civilian"], row["military"]) for row in raw["states"]}


def retention_target(kind, args, observed):
    old = args["native_state"]
    current = state(observed, old["country"], args["expected_date"])
    left, right = _inventory(old), _inventory(current)
    if _physical(old) != _physical(current) or old["railway"]["railways"] != current["railway"]["railways"]:
        raise ValueError("built factories or unrelated railway construction changed")
    quote = _quote(kind, args, old)
    destination = DIRECTION[quote["direction"]][1]
    if kind == CONVERT:
        if len(right) != len(left) + 1 or right[:-1] != left:
            raise ValueError("stock conversion did not append exactly one line")
        handle = right[-1]["handle"]
        row = {"line_handle": handle, "state_id": quote["state_id"], "destination_type_id": destination,
               "amount": 1, "cost": quote["cost"]}
        if current["conversions"] != old["conversions"] + [row]:
            raise ValueError("stock conversion identity or cost did not match the quote")
        return {**row, "effect": "appended"}
    handle = quote["line_handle"]
    expected = [dict(line, priority=i) for i, line in enumerate(r for r in left if r["handle"] != handle)]
    if right != expected or current["conversions"] != [line for line in old["conversions"] if line["line_handle"] != handle]:
        raise ValueError("normal cancel did not remove only the selected factory conversion")
    return {"line_handle": handle, "state_id": quote["state_id"], "destination_type_id": destination,
            "amount": 0, "cost": quote["cost"], "effect": "cancelled"}


def effect(kind, args, current, *, before=None, after_clock=False, verified_target=None):
    try:
        old = args["native_state"]
        if not after_clock:
            if before is not None:
                baseline(kind, args, before)
            retention_target(kind, args, current)
            return True
        raw = state(current, old["country"])
        quote = _quote(kind, args, old)
        witness = verified_target
        if not isinstance(witness, dict) or raw["date_raw"] < args["expected_date"]:
            return False
        if (witness["state_id"], witness["destination_type_id"], witness["cost"]) != (
                quote["state_id"], DIRECTION[quote["direction"]][1], quote["cost"]):
            return False
        handle = construction._handle(witness["line_handle"])
        if kind == CANCEL:
            return (witness["effect"], witness["amount"], handle) == ("cancelled", 0, quote["line_handle"]) and all(
                line["handle"] != handle for line in _inventory(raw))
        retained = {key: value for key, value in witness.items() if key != "effect"}
        return witness["effect"] == "appended" and witness["amount"] == 1 and retained in raw["conversions"]
    except (KeyError, TypeError, ValueError):
        return False


def saved_checks(kind, args, parsed, *, observed):
    old = args["native_state"]
    country, date = old["country"], args["expected_date"]
    prior = private_parsed(read_evidence(args["private_evidence"], country, date))
    try:
        if parsed["date"] != prior["date"] or parsed["player"] != country:
            raise ValueError("independent normal effect save must have the same hour and acting country")
        witness = retention_target(kind, args, observed)
        a, b = _saved_queue(prior, old), _saved_queue(parsed, observed)
        key = construction._key(witness["line_handle"])
        expected = set(a) | {key} if kind == CONVERT else set(a) - {key}
        if set(b) != expected or _saved_states(parsed, country) != _saved_states(prior, country):
            raise ValueError("normal save changed the built factory stock or unexpected queue identities")
        allocation_fields = {"priority", "active_factories", "speed"}
        changed_allocation = False
        for identity in set(a) & set(b):
            left, right = a[identity]["row"], b[identity]["row"]
            if a[identity]["kind"] != b[identity]["kind"] or (
                    {k: v for k, v in left.items() if k not in allocation_fields} !=
                    {k: v for k, v in right.items() if k not in allocation_fields}):
                raise ValueError("an unrelated construction line intrinsic field changed")
            changed_allocation |= any(left.get(k) != right.get(k) for k in ("active_factories", "speed"))
        allocation = allocation_ledger(a, b)
        if changed_allocation and not allocation["verified_reallocation"]:
            raise ValueError("unverified normal civilian-factory reassignment")
    except (KeyError, TypeError, ValueError) as error:
        return {"verified": False, "checks": {}, "error": str(error), "completed": False}
    return {"verified": True, "checks": {"same_date": True, "exact_stock_conversion_queue": True,
                                         "built_factory_levels_unchanged": True},
            "effect": witness, "completed": False, "before_saved_line": a.get(key),
            "after_saved_line": b.get(key), "allocation_ledger": allocation}


def collections(block, country, date_raw):
    raw = state(block["state"], country, date_raw)
    pending = {row["state_id"] for row in raw["conversions"]}
    choices = []
    for site in raw["states"]:
        if site["state_id"] in pending:
            continue
        for direction in DIRECTION:
            if site[direction + "_menu"]:
                choices.append({"id": f"{site['state_id']}:{direction}", "state_id": site["state_id"], "direction": direction,
                                "country": country, "date_raw": date_raw,
                                "civilian": site["civilian"], "military": site["military"],
                                "cost": raw[direction + "_cost"], "qualification": "stock_Can_checked_after_selection"})
    lines = [{"id": row["line_handle"], "country": country, "date_raw": date_raw, **row}
             for row in raw["conversions"] if row["amount"] == 1]
    return {"native_factory_conversion_choices": choices, "native_factory_conversion_queue": lines}
