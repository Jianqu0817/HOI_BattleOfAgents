"""Stock province construction: pinned targets, normal commands and independent save evidence."""
from copy import deepcopy
from dataclasses import dataclass
import re
import uuid

from army_actions import items
from native_logistics_construction import quote_province
from native_logistics_construction_actions import _records, allocation_ledger

OPERATION = "native_province_construction_v1"
SUPPLY_OPERATION = "native_supply_node_construction_v1"
SUPPLY_NODE_TYPE = 19646
STOCK_TEMPLATES = {22404: "bunker", 22405: "coastal_bunker"}
TEMPLATES = {OPERATION: STOCK_TEMPLATES, SUPPLY_OPERATION: {SUPPLY_NODE_TYPE: "supply_node"}}
_HANDLE = re.compile(r"0x[0-9a-f]{1,16}")
_KIND = {"building_construction": "building", "railway_construction": "rail_way"}
_ZERO_BUILDING = {"level": 0, "partial_health": 0, "healthy_levels": 0}


def ready(result, *, operation=OPERATION):
    return (operation in TEMPLATES and isinstance(result, dict) and result.get("operation") == operation
            and result.get("building_type_ids") == list(TEMPLATES[operation]) and result.get("enqueue_step") == 1
            and all(result.get(key) is True for key in
                    ("ok", "ready", "normal_command_queue", "province_enqueue", "province_remove"))
            and (operation != SUPPLY_OPERATION or
                 (result.get("new_supply_node_only") is True and result.get("building_script_key") == "supply_node")))


def _tag(value):
    if not isinstance(value, str) or not re.fullmatch("[A-Z]{3}", value):
        raise ValueError("expected a three-letter native country tag")
    return value


def _int(value, minimum=1, maximum=0x7fffffff):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError("invalid native construction integer")
    return value


def _handle(value):
    if not isinstance(value, str) or not _HANDLE.fullmatch(value) or not int(value, 16) >> 32:
        raise ValueError("expected a complete typed native line handle")
    return value


def _key(handle):
    value = int(_handle(handle), 16)
    return f"{value >> 32}:{value & 0xffffffff}"


def _reference(province, building):
    return dict(location_kind="province", location_id=province, building_type_id=building, slot_id=0)


def _snapshot(raw, *, operation=None):
    operations = TEMPLATES if operation is None else (operation,)
    if (raw.get("operation") not in operations or raw.get("ok") is not True
            or raw.get("paused") is not True or raw.get("played") is not True):
        raise ValueError("requires the paused province construction inventory")
    tag = _tag(raw["country"])
    date = _int(raw["date_raw"])
    quote = quote_province(raw["mixed"], 1, 1)
    if (quote.country, quote.date_raw) != (tag, date):
        raise ValueError("mixed queue country or paused date mismatch")
    rows = raw["mixed"]["snapshot"]["lines"]
    keys = set()
    for i, row in enumerate(rows):
        key = _key(row["handle"])
        if (key in keys or key != f"{row['id']}:{row['type']}" or row["priority"] != i
                or row["kind"] not in ("building_construction", "railway_construction", "ship_refit")):
            raise ValueError("mixed queue missing a unique full ordered identity")
        keys.add(key)
    railway = raw["railway"]
    rails = railway["railways"]
    rail_handles = {row["handle"] for row in rows if row["kind"] == "railway_construction"}
    if (railway.get("ok") is not True or railway.get("railway_targets_complete") is not True
            or railway.get("paused") is not True or railway["country"] != tag or railway["date_raw"] != date
            or railway["queue_count"] != len(rows) or not isinstance(rails, list)
            or len(rails) != len(rail_handles) or {row["handle"] for row in rails} != rail_handles):
        raise ValueError("incomplete matching railway inventory")
    return rows


@dataclass(frozen=True)
class ProvinceQuote:
    country: str
    date_raw: int
    queue_count: int
    province_id: int
    building_type_id: int
    expected_target_amount_raw: int
    amount: int
    line_handle: str | None = None
    expected_line_amount_raw: int | None = None
    operation: str = OPERATION

    def payload(self, *, post=False):
        _tag(self.country)
        for value in (self.date_raw, self.province_id, self.building_type_id, self.amount):
            _int(value)
        _int(self.queue_count, minimum=0)
        _int(self.expected_target_amount_raw, minimum=0, maximum=0x7fffffffffffffff)
        if type(post) is not bool or self.building_type_id not in TEMPLATES.get(self.operation, {}):
            raise ValueError("choose an enabled stock province type and valid stage")
        if self.operation == SUPPLY_OPERATION:
            if self.line_handle is None and self.expected_target_amount_raw != 0:
                raise ValueError("new supply node target already has queued construction")
            if self.line_handle is not None and (self.expected_target_amount_raw, self.expected_line_amount_raw, self.amount) != (1, 1, 1):
                raise ValueError("cancel requires the exact one-level supply node line")
        args = [self.country, self.date_raw, self.queue_count, self.province_id, self.building_type_id,
                self.expected_target_amount_raw, self.amount]
        mode = "enqueue"
        if self.line_handle is not None:
            mode = "remove"
            initial = _int(self.expected_line_amount_raw)
            if self.amount > initial or initial > self.expected_target_amount_raw:
                raise ValueError("remove amount exceeds queued line quantity")
            args.extend((_handle(self.line_handle), initial))
        elif self.amount != 1 or self.expected_line_amount_raw is not None:
            raise ValueError("enqueue adds exactly one level")
        return f"province_{mode}_{'post' if post else 'build'} " + " ".join(map(str, args))


def quote_enqueue(raw, province_id, building_type_id):
    _snapshot(raw)
    old = quote_province(raw["mixed"], province_id, building_type_id)
    quote = ProvinceQuote(old.country, old.date_raw, old.queue_count, province_id,
                          building_type_id, old.target_amount, 1, operation=raw["operation"])
    quote.payload()
    return quote


def quote_remove(raw, line_handle, *, amount=None):
    """Omitted amount means cancel the entire selected positive construction quantity."""
    rows = _snapshot(raw)
    line = next((row for row in rows if row["handle"] == _handle(line_handle)), None)
    if line is None or line["kind"] != "building_construction":
        raise ValueError("select an actual building line")
    ref = line["reference"]
    if ref["location_kind"] != "province" or ref["slot_id"] != 0:
        raise ValueError("select a province construction line")
    old = quote_province(raw["mixed"], ref["location_id"], ref["building_type_id"])
    quote = ProvinceQuote(old.country, old.date_raw, old.queue_count, old.province_id, old.building_type_id,
                          old.target_amount, line["amount_raw"] if amount is None else amount,
                          line_handle, line["amount_raw"], operation=raw["operation"])
    quote.payload()
    return quote


def receipt_ready(receipt, quote, *, posted):
    expected = dict(ok=True, operation=quote.operation, country=quote.country, date_raw=quote.date_raw,
                    before_queue_count=quote.queue_count, province_id=quote.province_id,
                    building_type_id=quote.building_type_id, expected_target_amount_raw=quote.expected_target_amount_raw,
                    amount=quote.amount, constructed_verified=True, can_execute=True,
                    probe_snapshot_unchanged=True, posted=posted, queue_accepted=posted, effect_verified=False,
                    readback_required=posted)
    if quote.line_handle is not None:
        expected.update(line_handle=quote.line_handle, expected_line_amount_raw=quote.expected_line_amount_raw)
    return isinstance(receipt, dict) and all(type(receipt.get(k)) is type(v) and receipt[k] == v for k, v in expected.items())


class NativeProvinceConstruction:
    def __init__(self, game, *, operation=OPERATION):
        if operation not in TEMPLATES:
            raise ValueError("unknown stock province construction domain")
        self.game = game
        self.operation = operation

    def status(self, *, request_id):
        return self.game.call(self.operation, "status", request_id=request_id)

    def list(self, country, date_raw, *, request_id):
        return self.game.call(self.operation, f"list {_tag(country)} {_int(date_raw)}", request_id=request_id)

    def build(self, quote, *, request_id):
        if quote.operation != self.operation:
            raise ValueError("quote belongs to another construction domain")
        return self.game.call(self.operation, quote.payload(), request_id=request_id)

    def post(self, quote, probe, before, *, request_id):
        """Post only the already-probed immutable selection, without replaying a pending intent."""
        if quote.operation != self.operation or not receipt_ready(probe, quote, posted=False):
            raise ValueError("normal build receipt does not bind the selected target")
        baseline = (quote_enqueue(before, quote.province_id, quote.building_type_id)
                    if quote.line_handle is None else quote_remove(before, quote.line_handle, amount=quote.amount))
        # A caller recovering an earlier attempt must not receive a cached pre-Post read.
        read_id = "province-baseline-" + uuid.uuid4().hex
        if quote != baseline or self.list(quote.country, quote.date_raw, request_id=read_id) != before:
            raise ValueError("complete paused queue changed since the successful probe")
        return self.game.call(self.operation, quote.payload(post=True), request_id=request_id, allow_pending_replay=False)


def saved_queue(raw, parsed, *, expected_date, operation=None):
    """Bind all records for the selected country; a matching save can contain multiple actors."""
    rows = _snapshot(raw, operation=operation)
    supported = TEMPLATES.get(raw["operation"], {})
    if parsed["date"] != expected_date:
        raise ValueError("normal save requires the same paused date")
    production = parsed["countries"][raw["country"]]["production"]
    general = production.get("general_lines", {} if not rows else None)
    if not isinstance(general, dict):
        raise ValueError("complete saved general construction queue unavailable")
    records = _records(general)
    if set(records) != {_key(row["handle"]) for row in rows}:
        raise ValueError("normal save does not contain the complete native queue")
    for line in rows:
        record = records[_key(line["handle"])]
        saved = record["row"]
        kind = _KIND.get(line["kind"])
        if saved["priority"] != line["priority"] or (kind is not None and record["kind"] != kind):
            raise ValueError("saved construction kind or order differs from native")
        if line["kind"] == "building_construction":
            if saved.get("amount") != line["amount_raw"]:
                raise ValueError("saved construction quantity differs from native")
            ref = line["reference"]
            template = supported.get(ref["building_type_id"])
            if ref["location_kind"] == "province" and template is not None:
                if saved.get("building") != {"template": template, "location": ref["location_id"]}:
                    raise ValueError("saved stock province target differs from native")
    for rail in raw["railway"]["railways"]:
        saved = records[_key(rail["handle"])]["row"]
        if items(saved.get("rail_way")) != rail["path"] or saved.get("base") != rail["from_level"] or saved.get("target") != rail["to_level"]:
            raise ValueError("saved railway target differs from native")
    return records


def matching_save(quote, raw, parsed, *, expected_date):
    """Read the selected building and every general-queue row from the same-hour normal save."""
    if (raw["operation"], raw["country"], raw["date_raw"]) != (quote.operation, quote.country, quote.date_raw):
        raise ValueError("normal save requires the same played country and paused date")
    records = saved_queue(raw, parsed, expected_date=expected_date)
    province = parsed["provinces"][str(quote.province_id)]
    buildings = province.get("buildings", {})
    target = TEMPLATES[quote.operation][quote.building_type_id]
    built = buildings.get(target)
    if quote.operation == SUPPLY_OPERATION and built not in (None, _ZERO_BUILDING):
        raise ValueError("new supply node requires a province without a completed stock supply node")
    return {"country": quote.country, "date": parsed["date"], "records": records,
            "province_id": quote.province_id, "building_type_id": quote.building_type_id,
            "target_building": deepcopy(built),
            "other_buildings": {key: deepcopy(row) for key, row in buildings.items() if key != target}}


def _native_delta(quote, before, after):
    left, right = _snapshot(before), _snapshot(after)
    observed = (quote_enqueue(before, quote.province_id, quote.building_type_id) if quote.line_handle is None
                else quote_remove(before, quote.line_handle, amount=quote.amount))
    if quote != observed or (after["operation"], after["country"], after["date_raw"]) != (quote.operation, quote.country, quote.date_raw):
        raise ValueError("queue did not stay within the frozen date, country and quote")
    if before["railway"]["railways"] != after["railway"]["railways"]:
        raise ValueError("unselected railway targets changed")
    target_ref = _reference(quote.province_id, quote.building_type_id)
    old_handles = {row["handle"] for row in left}
    if quote.line_handle is None:
        if len(right) == len(left) + 1 and left == right[:-1]:
            added = right[-1]
            if (added["handle"] not in old_handles and added["kind"] == "building_construction"
                    and added["reference"] == target_ref and added["amount_raw"] == 1):
                return "appended", added["handle"]
        elif quote.operation == OPERATION and len(right) == len(left):
            changed = [(a, b) for a, b in zip(left, right) if a != b]
            if len(changed) == 1:
                a, b = changed[0]
                if a["reference"] == target_ref and b == dict(a, amount_raw=a["amount_raw"] + 1):
                    return "increased", a["handle"]
    else:
        remaining = quote.expected_line_amount_raw - quote.amount
        expected = []
        for row in left:
            if row["handle"] == quote.line_handle:
                if remaining == 0:
                    continue
                row = dict(row, amount_raw=remaining)
            expected.append(dict(row, priority=len(expected)))
        if right == expected:
            return ("reduced" if remaining else "cancelled"), quote.line_handle
    raise ValueError("normal readback did not show only the selected province queue delta")


def verify_effect(quote, before, after, before_parsed, after_parsed, *, expected_date):
    """Require the exact native delta and the matching independent normal saves."""
    effect, handle = _native_delta(quote, before, after)
    prior = matching_save(quote, before, before_parsed, expected_date=expected_date)
    final = matching_save(quote, after, after_parsed, expected_date=expected_date)
    a, b = prior["target_building"], final["target_building"]
    if (a if a is not None else _ZERO_BUILDING) != (b if b is not None else _ZERO_BUILDING):
        raise ValueError("built province target changed in the paused queue operation")
    if prior["other_buildings"] != final["other_buildings"]:
        raise ValueError("unselected buildings in the province changed")
    old, new = prior["records"], final["records"]
    key = _key(handle)
    priorities = {_key(row["handle"]): row["priority"] for row in _snapshot(after)}
    if effect == "appended":
        expected_keys = set(old) | {key}
    elif effect == "cancelled":
        expected_keys = set(old) - {key}
    else:
        expected_keys = set(old)
    if set(new) != expected_keys:
        raise ValueError("complete normal save identity delta differs from the native operation")
    changed_allocation = False
    for identity in set(old) & set(new):
        expected = deepcopy(old[identity])
        expected["row"]["priority"] = priorities[identity]
        if identity == key and effect in ("increased", "reduced"):
            expected["row"]["amount"] += 1 if effect == "increased" else -quote.amount
        for field in ("active_factories", "speed"):
            changed_allocation |= expected["row"].pop(field, None) != new[identity]["row"].get(field)
        actual = deepcopy(new[identity])
        for field in ("active_factories", "speed"):
            actual["row"].pop(field, None)
        if actual != expected:
            raise ValueError("saved queue work, target or unrelated fields changed")
    allocation = allocation_ledger(old, new)
    if changed_allocation and not allocation["verified_reallocation"]:
        raise ValueError("unverified normal civilian factory reassignment")
    return dict(verified=True, effect=effect, line_handle=handle, completed=False,
                before_saved_line=old.get(key), after_saved_line=new.get(key), allocation_ledger=allocation)
