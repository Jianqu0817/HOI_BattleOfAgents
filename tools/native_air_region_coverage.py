"""Original mission-region reachability for the selected owned wing and base."""
from __future__ import annotations

from naval_air_actions import air_wings

OPERATION = "native_air_region_coverage_v1"
SCHEMA = "iron.native-air-region-coverage.v1"
TARGETS = "air_region_wings"
INPUT = "air_region_coverage_native"
COLLECTION = "native_air_region_coverage"
OWN_FIELDS = {"wing_handle", "base_handle", "current_region", "mission_mask", "stock_wing_blocker"}
REGION_FIELDS = {"region_id", "covered_provinces", "total_provinces"}
STOCK_BLOCKERS = {2, 3, 4}


def payload(country, date_raw, wing):
    return f"catalogue {country} {date_raw} {wing}"


def project(records, country, date_raw, *, expected_wings=None, native_air=None, parsed=None):
    if not isinstance(records, list) or len(records) > 16:
        raise ValueError("Coverage requires at most 16 explicit wing IDs")
    own = {w["id"]: w for w in native_air["units"]} if native_air is not None else None
    saved = air_wings(parsed, country) if parsed is not None else None
    result, seen = [], set()
    for raw in records:
        if (not isinstance(raw, dict) or raw.get("schema") != SCHEMA or raw.get("country") != country
                or raw.get("date_raw") != date_raw or raw.get("ok") is not True or raw.get("read_only") is not True
                or not isinstance(raw.get("regions"), list)):
            raise ValueError("Air coverage does not match the frozen player and date")
        wing, quality = raw.get("wing_id"), raw.get("availability")
        if type(wing) is not int or not 0 < wing <= 0x7fffffff or wing in seen:
            raise ValueError("Air coverage requires unique native wing IDs")
        seen.add(wing)
        row = {"id": wing, "country": country, "date_raw": date_raw, "availability": quality, "regions": []}
        if quality == "not_owned_or_missing":
            if (raw["regions"] or OWN_FIELDS & raw.keys()
                    or (own is not None and wing in own) or (saved is not None and wing in saved)):
                raise ValueError("A missing wing must not expose coverage details")
            result.append(row)
            continue
        if (quality not in {"available", "stock_blocked", "unsupported_base"} or not OWN_FIELDS <= raw.keys()
                or raw["wing_handle"] != hex(wing << 32 | 69) or not isinstance(raw["base_handle"], str)
                or any(type(raw[k]) is not int or raw[k] < 0 for k in ("current_region", "mission_mask", "stock_wing_blocker"))
                or (quality == "stock_blocked" and raw["stock_wing_blocker"] not in STOCK_BLOCKERS)
                or (quality != "stock_blocked" and raw["stock_wing_blocker"] != 0)
                or (quality != "available" and raw["regions"])):
            raise ValueError("Invalid original air region scope")
        if own is not None:
            other = own.get(wing)
            if (other is None or (other["handle"], other["region"], other["current"])
                    != (raw["wing_handle"], raw["current_region"], raw["mission_mask"])):
                raise ValueError("Coverage catalogue disagrees with the separately captured wing")
        if saved is not None:
            slot = saved.get(wing)
            if slot is None or type(slot["base_id"]) is not int:
                raise ValueError("Normal save does not identify the owned wing/base")
            mission = slot["wing"].get("mission", {})
            if (raw["base_handle"], raw["current_region"], raw["mission_mask"]) != (
                    hex(slot["base_id"] << 32 | 65), mission.get("strategic_region", 0), mission.get("type", 0)):
                raise ValueError("Coverage catalogue does not match normal save wing/base/assignment")
        row.update({k: raw[k] for k in OWN_FIELDS})
        last = 0
        for region in raw["regions"]:
            if (not isinstance(region, dict) or region.keys() != REGION_FIELDS
                    or any(type(v) is not int for v in region.values())
                    or not last < region["region_id"] or not 0 < region["covered_provinces"] <= region["total_provinces"]):
                raise ValueError("Invalid original air range coverage")
            last = region["region_id"]
            row["regions"].append(dict(region))
        result.append(row)
    if expected_wings is not None and [row["id"] for row in result] != expected_wings:
        raise ValueError("Air coverage differs from the explicit selection")
    return result


def proposal_note(observed, wing, target_region):
    rows = (observed.get("information_context") or {}).get(COLLECTION, [])
    catalogues = [row for row in rows if row["id"] == wing["id"]]
    if not catalogues:
        return {"range": "unknown", "reachable": "unknown"}
    if len(catalogues) != 1:
        raise ValueError("Ambiguous frozen air region catalogue")
    catalogue = catalogues[0]
    if (catalogue["country"] != observed["country"] or catalogue["date_raw"] != observed["date_raw"]
            or catalogue.get("wing_handle") != wing["handle"] or catalogue.get("current_region") != wing["region"]
            or catalogue.get("mission_mask") != wing["current"]):
        raise ValueError("Air region catalogue does not match the frozen wing")
    if catalogue["availability"] != "available":
        raise ValueError("The selected wing has no available original air region catalogue")
    selected = next((row for row in catalogue["regions"] if row["region_id"] == target_region), None)
    if selected is None:
        raise ValueError("Target region is outside the wing's original coverage from the current base")
    return {"range": "stock_covered_provinces", "reachable": True,
            "covered_provinces": selected["covered_provinces"], "total_provinces": selected["total_provinces"]}
