"""Owned wing telemetry from the native mission calculators, not saved caches."""
from __future__ import annotations

from naval_air_actions import air_wings

OPERATION = "native_air_telemetry_v1"
SCHEMA = "iron.native-air-telemetry.v1"
TARGETS = "air_wings"
INPUT = "air_telemetry_native"
COLLECTION = "native_air_telemetry"
PERFORMANCE = ("efficiency_raw", "effective_aircraft", "engine_executing_mission_bit")
UNAVAILABLE = {"exercise", "transferring", "no_mission", "no_region", "inactive",
               "no_aircraft", "unsupported_base", "stock_ineligible"}
OWN_FIELDS = {"wing_id", "wing_handle", "base_handle", "availability", "assigned_mission_mask",
              "region_id", "aircraft_count", "mission_active_flag", "period_raw", *PERFORMANCE}


def payload(country, date_raw, wings):
    return " ".join(["wings", country, str(date_raw), *map(str, wings)])


def project(raw, country, date_raw, *, expected_wings=None, native_air=None, parsed=None):
    if (not isinstance(raw, dict) or raw.get("schema") != SCHEMA or raw.get("country") != country
            or raw.get("date_raw") != date_raw or raw.get("ok") is not True or raw.get("read_only") is not True
            or not isinstance(raw.get("wings"), list) or len(raw["wings"]) > 16):
        raise ValueError("Air telemetry does not match the frozen player and date")
    own = {w["id"]: w for w in native_air["units"]} if native_air is not None else None
    saved = air_wings(parsed, country) if parsed is not None else None
    result, seen = [], set()
    for row in raw["wings"]:
        if not isinstance(row, dict):
            raise ValueError("Invalid wing telemetry row")
        wing = row.get("wing_id")
        if type(wing) is not int or not 0 < wing <= 0x7fffffff or wing in seen:
            raise ValueError("Wing telemetry requires unique native IDs")
        seen.add(wing)
        quality = row.get("availability")
        if quality == "not_owned_or_missing":
            if (row.keys() != {"wing_id", "availability"} or (own is not None and wing in own)
                    or (saved is not None and wing in saved)):
                raise ValueError("A missing wing must not expose data or contradict the frozen roster")
            result.append({"id": wing, "country": country, "date_raw": date_raw, "availability": quality,
                           "efficiency_percent": None, **dict.fromkeys(PERFORMANCE)})
            continue
        if (quality not in UNAVAILABLE | {"available"} or row.keys() != OWN_FIELDS
                or row["wing_handle"] != hex(wing << 32 | 69)
                or not isinstance(row["base_handle"], str)
                or type(row["mission_active_flag"]) is not bool
                or any(type(row[key]) is not int or row[key] < 0
                       for key in ("assigned_mission_mask", "region_id", "aircraft_count", "period_raw"))
                or row["period_raw"] > 2):
            raise ValueError("Invalid own-wing telemetry")
        mask, region = row["assigned_mission_mask"], row["region_id"]
        if own is not None:
            other = own.get(wing)
            if (other is None or (other["handle"], other["current"], other["region"])
                    != (row["wing_handle"], mask, region)):
                raise ValueError("Wing telemetry differs from the separately captured native wing")
        if saved is not None:
            slot = saved.get(wing)
            if slot is None or type(slot["base_id"]) is not int:
                raise ValueError("Normal save does not identify the owned wing and its base")
            record, reported = slot["wing"], slot["wing"].get("mission", {})
            if (mask, region, row["aircraft_count"], row["period_raw"], row["mission_active_flag"]) != (
                    reported.get("type", 0), reported.get("strategic_region", 0), record.get("count"),
                    reported.get("period"), reported.get("active")) or row["base_handle"] != hex(slot["base_id"] << 32 | 65):
                raise ValueError("Normal save and native telemetry do not describe the same own wing state")
        efficiency, aircraft, executing = (row[key] for key in PERFORMANCE)
        if quality == "available":
            if (not mask or mask & 2048 or not region or not row["aircraft_count"] or not row["mission_active_flag"]
                    or type(efficiency) is not int or not 0 <= efficiency <= 100000000
                    or type(aircraft) is not int or aircraft < 0
                    or (executing is not None and (type(executing) is not int or executing <= 0
                        or executing & (executing - 1) or not mask & executing))):
                raise ValueError("Available telemetry requires an active regional assignment and native quantities")
        elif any(value is not None for value in (efficiency, aircraft, executing)):
            raise ValueError("Unavailable telemetry must not preserve stale performance")
        result.append({"id": wing, "country": country, "date_raw": date_raw,
                       **{key: value for key, value in row.items() if key != "wing_id"},
                       "efficiency_percent": efficiency / 1000 if efficiency is not None else None})
    if expected_wings is not None and [row["id"] for row in result] != expected_wings:
        raise ValueError("Wing telemetry differs from the explicit selection")
    return result
