"""Own fielded division's equipment on hand and the engine's live template target."""
from __future__ import annotations

from collections import Counter
from decimal import Decimal
import re
import struct

from army_actions import divisions, many

SCHEMA = "iron.native-division-equipment.v1"
TARGETS = "equipment_divisions"
COLLECTION = "native_division_equipment"
INPUT = "division_equipment_native"
SCALE = 100000
KEY = re.compile(r"[A-Za-z0-9_.-]{1,128}")


def _archetype(reader, base, address):
    from native_capture import _number

    if not address or _number(reader, address) != base + 0x29B5E20:
        raise RuntimeError("Equipment entry does not reference an engine archetype")
    # Normal equipment list uses this CLocalizableName (0x1ccaf14 → 0xc1f820)
    # and the merge index used by CEquipmentStock::Merge (0x1092970).
    small, length, capacity = struct.unpack("<16sQQ", reader.read(address + 0x18, 32))
    if not 0 < length <= min(capacity, 128) or capacity > 4096:
        raise RuntimeError("Current equipment archetype has no normal definition key")
    key = (small[:length] if capacity == 15 else reader.read(struct.unpack_from("<Q", small)[0], length)).decode("ascii")
    index = _number(reader, address + 0x478, "i")
    if index < 0 or not KEY.fullmatch(key):
        raise RuntimeError("Current equipment archetype identity is invalid")
    return key


def _quantities(reader, address):
    data, capacity, count = struct.unpack("<Qii", reader.read(address, 16))
    if not 0 <= count <= capacity <= 4096 or (count and not data):
        raise RuntimeError("Current equipment inventory array is malformed")
    return struct.iter_unpack("<Qq", reader.read(data, 16 * count)) if count else ()


def capture(game, main, country, control, ids, units, *, reader_factory=None):
    from native_capture import selected_country_view, _array, _number
    from native_information_requests import validate_queries

    ids = validate_queries({country: {TARGETS: ids}}, [country])[country][TARGETS]
    handles = {row["unit_id"]: int(row["handle"], 16) for row in units if row["unit_id"] in ids}
    records = {}
    with selected_country_view(game, main, country, control, reader_factory=reader_factory) as (reader, base, _, owner):
        templates = set(_array(reader, owner + 0x1B8, maximum=4096))
        for unit in _array(reader, owner + 0x290, maximum=200000):
            handle = _number(reader, unit + 0x18)
            uid = handle >> 32
            if uid not in handles:
                continue
            if uid in records or handle != handles[uid] or _number(reader, unit) != base + 0x29D6D98:
                raise RuntimeError("Requested fielded division differs from its native identity")
            if _number(reader, unit + 0x1D8, "i") != control["country_index"]:
                continue
            template = _number(reader, unit + 0x3B8)
            if not template or template not in templates or _number(reader, template + 0x1EC, "i") != control["country_index"]:
                continue
            if (_number(reader, unit + 0x348) != base + 0x27C6EC8
                    or _number(reader, template) != base + 0x29CC350
                    or _number(reader, template + 0x18) != base + 0x29CC300):
                raise RuntimeError("Fielded division's equipment or active template ABI differs")
            # Normal land equipment table 0x1ccb8a0 reads the live on-hand
            # inventory and primary CTemplateData::equipment_requirements.
            wanted = [{"archetype": _archetype(reader, base, archetype), "required_raw": amount}
                      for archetype, amount in _quantities(reader, template + 0x128)]
            current = []
            for model, amount in _quantities(reader, unit + 0x368):
                if not model or _number(reader, model) != base + 0x29CE250:
                    raise RuntimeError("Equipment inventory does not reference a normal model")
                model_handle = _number(reader, model + 8)
                definition = _number(reader, model + 0x3F0)
                if not definition or _number(reader, definition) != base + 0x29B5E20:
                    raise RuntimeError("Equipment model lacks its normal definition")
                current.append({"model_handle": hex(model_handle),
                                "archetype": _archetype(reader, base, _number(reader, definition + 0x538)),
                                "on_hand_raw": amount})
            records[uid] = {"unit_id": uid, "unit_handle": hex(handle),
                            "template_handle": hex(_number(reader, template + 8)),
                            "required": wanted, "on_hand": current}
    return {"schema": SCHEMA, "country": country, "date_raw": control["date_raw"], "units": [
        records.get(uid, {"unit_id": uid}) for uid in ids]}


def _handle(value, kind):
    if not isinstance(value, str) or not re.fullmatch(r"0x[0-9a-f]{1,16}", value):
        return 0
    number = int(value, 16)
    return number if number >> 32 and number & 0xffffffff == kind else 0


def _save_on_hand(unit):
    equipment = unit.get("equipment")
    if not isinstance(equipment, dict):
        return None
    result = Counter()
    for row in many(equipment.get("equipment")):
        if not isinstance(row, dict):
            return None
        ref, amount = row.get("id", {}), row.get("amount")
        if (not isinstance(ref, dict) or ref.get("type") != 70 or type(ref.get("id")) is not int
                or not 0 < ref["id"] <= 0xffffffff or type(amount) not in (int, float)):
            return None
        fixed = Decimal(str(amount)) * SCALE
        if not fixed.is_finite() or fixed < 0 or fixed != fixed.to_integral_value():
            return None
        result[(ref["id"] << 32) | 70] += int(fixed)
    return +result


def project(raw, country, date_raw, saved_country, matched_ids, *, expected_ids=None):
    if (not isinstance(raw, dict) or raw.get("schema") != SCHEMA or raw.get("country") != country
            or raw.get("date_raw") != date_raw or not isinstance(raw.get("units"), list)):
        raise ValueError("Division equipment witness has the wrong scope or date")
    own_units = divisions(saved_country)
    result, seen = [], set()
    for row in raw["units"]:
        uid = row.get("unit_id") if isinstance(row, dict) else None
        if type(uid) is not int or uid <= 0 or uid in seen:
            raise ValueError("Invalid fielded division target")
        seen.add(uid)
        entry = {"id": uid, "unit_id": uid, "country": country, "date_raw": date_raw}
        result.append(entry)
        saved = own_units.get(uid)
        if (set(row) == {"unit_id"} or uid not in matched_ids or not saved
                or saved.get("logical_country", country) != country):
            entry.update(availability="own_fielded_division_unavailable", equipment=None)
            continue
        saved_id = saved.get("id", {})
        if (set(row) != {"unit_id", "unit_handle", "template_handle", "on_hand", "required"}
                or not isinstance(saved_id, dict) or type(saved_id.get("type")) is not int
                or not 0 < saved_id["type"] <= 0xffffffff
                or _handle(row["unit_handle"], saved_id["type"]) >> 32 != uid
                or not _handle(row["template_handle"], 52)
                or not isinstance(row["on_hand"], list) or not isinstance(row["required"], list)):
            raise ValueError("Division equipment witness lacks exact unit and template identity")
        carried, models = Counter(), Counter()
        needed = {}
        for rows, amount, fields, amounts in (
                (row["required"], "required_raw", {"archetype", "required_raw"}, needed),
                (row["on_hand"], "on_hand_raw", {"archetype", "model_handle", "on_hand_raw"}, carried)):
            for item in rows:
                if not isinstance(item, dict) or set(item) != fields:
                    raise ValueError("Invalid equipment entry")
                key, value = item["archetype"], item[amount]
                if not isinstance(key, str) or not KEY.fullmatch(key) or type(value) is not int or value < 0:
                    raise ValueError("Invalid archetype or native equipment quantity")
                if amount == "required_raw":
                    if key in needed:
                        raise ValueError("Repeated equipment requirement")
                    needed[key] = value
                else:
                    model = _handle(item["model_handle"], 70)
                    if not model:
                        raise ValueError("Invalid carried equipment variant")
                    models[model] += value
                    amounts[key] += value
        if _save_on_hand(saved) != +models:
            entry.update(availability="saved_on_hand_unverified", equipment=None)
            continue
        entry.update(availability="available", template_handle=row["template_handle"],
                     source="normal_land_equipment_panel_and_matching_save_inventory", equipment=[
                         {"archetype": key, "on_hand": carried[key] / SCALE, "required": need / SCALE,
                          "missing": max(0, need - carried[key]) / SCALE,
                          "fill_percent": carried[key] * 100 / need if need else None}
                         for key, need in sorted(needed.items()) if need > 0])
    if expected_ids is not None and [row["unit_id"] for row in result] != expected_ids:
        raise ValueError("Division equipment results differ from requested units")
    return result
