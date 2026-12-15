"""Current player's normal strategic-region air-superiority tooltip data."""
from __future__ import annotations

import struct

SCHEMA = "iron.native-air-superiority.v1"
TARGETS = "air_regions"
COLLECTION = "native_air_superiority"
SCALE = 100000


def _rows(regions, country, date_raw):
    result = []
    for region, friendly, enemy in regions:
        if any(type(value) is not int for value in (region, friendly, enemy)) or region <= 0 or min(friendly, enemy) < 0:
            raise ValueError("Invalid frozen air-superiority region or power")
        total = friendly + enemy
        # Same fixed-point integer division as AIR_SUPERIORITY_BAR_TOOLTIP.
        ratio = friendly * SCALE // total if total else None
        result.append({"country": country, "date_raw": date_raw, "region_id": region,
                       "friendly_power_raw": friendly, "enemy_power_raw": enemy,
                       "total_power_raw": total, "friendly_share_raw": ratio,
                       "friendly_share_percent": ratio / 1000 if ratio is not None else None})
    return result


def project(raw, country, date_raw, *, expected_regions=None):
    if (not isinstance(raw, dict) or raw.get("schema") != SCHEMA or raw.get("country") != country
            or raw.get("date_raw") != date_raw or not isinstance(raw.get("regions"), list)):
        raise ValueError("Regional air power does not match the frozen player and date")
    if any(not isinstance(row, dict) or set(row) != {"region_id", "friendly_power_raw", "enemy_power_raw"}
           for row in raw["regions"]):
        raise ValueError("Regional air power requires the original two tooltip aggregates")
    evidence = [(row["region_id"], row["friendly_power_raw"], row["enemy_power_raw"]) for row in raw["regions"]]
    result = _rows(evidence, country, date_raw)
    actual = [row["region_id"] for row in result]
    if len(actual) != len(set(actual)) or (expected_regions is not None and actual != expected_regions):
        raise ValueError("Regional air power differs from the explicitly selected regions")
    return result


def capture(game, main, country, control, regions, *, reader_factory=None):
    from native_capture import selected_country_view, _array, _number
    from native_information_requests import validate_queries

    regions = validate_queries({country: {TARGETS: regions}}, [country])[country][TARGETS]
    date, actor = control["date_raw"], control["country_index"]
    collected = []
    with selected_country_view(game, main, country, control, reader_factory=reader_factory) as (reader, base, state, _):
        manager = _number(reader, state + 0x690)
        if not manager or _number(reader, manager) != base + 0x29D5218:
            raise RuntimeError("Native strategic-air manager is unavailable")
        slots = _array(reader, manager + 0x30, maximum=4096)
        if actor >= len(slots) or not slots[actor] or _number(reader, slots[actor]) != base + 0x29D50F8:
            raise RuntimeError("Current player's strategic-air cache is unavailable")
        area = _array(reader, state + 0x2E0, maximum=4096)
        data, capacity, count = struct.unpack("<Qii", reader.read(slots[actor] + 0xE0, 16))
        if not data or not 0 < count <= capacity <= 4096:
            raise RuntimeError("Current player's air-power table is unavailable")
        ordinals = set()
        for region in regions:
            if region >= len(area) or not area[region]:
                raise ValueError("Strategic region is not in the native map")
            pointer = area[region]
            slot = _number(reader, pointer + 0x60, "i")
            if ((_number(reader, pointer), _number(reader, pointer + 0x58, "i")) != (base + 0x29EA078, region)
                    or not 0 <= slot < count or slot in ordinals):
                raise RuntimeError("Strategic region does not match its native air-power entry")
            ordinals.add(slot)
            friendly, enemy = struct.unpack("<qq", reader.read(data + 0xA0 * slot, 16))
            collected.append({"region_id": region, "friendly_power_raw": friendly, "enemy_power_raw": enemy})
    result = {"schema": SCHEMA, "country": country, "date_raw": date, "regions": collected}
    project(result, country, date, expected_regions=regions)
    return result
