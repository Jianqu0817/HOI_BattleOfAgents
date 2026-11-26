"""Complete own-controlled physical railway edges, independently checked against a normal save."""
import re

from show_context import native_date_hours

OPERATION = "native_own_railway_topology_v1"
TARGETS = "railway_network"
INPUT = "own_railway_topology_native"
COLLECTION = "logistics_railway_network"
SCHEMA = "iron.native-own-railway-topology.v1"
SCOPE = "both_endpoints_currently_controlled_by_viewer"
SOURCE = "stock_railway_manager_and_normal_geometry_slots"


def _integer(value, minimum, maximum=0x7FFFFFFF):
    return type(value) is int and minimum <= value <= maximum


def list_payload(country, date_raw):
    if not isinstance(country, str) or not re.fullmatch(r"[A-Z]{3}", country) or not _integer(date_raw, 1):
        raise ValueError("railway network requires an explicit own country and native date")
    return f"graph {country} {date_raw}"


def native_inventory(raw, country, date_raw):
    """Validate the stock receipt before reading or exposing any save data."""
    list_payload(country, date_raw)
    if (not isinstance(raw, dict) or raw.get("ok") is not True or raw.get("schema") != SCHEMA
            or raw.get("scope") != SCOPE or raw.get("source") != SOURCE
            or raw.get("country") != country or not _integer(raw.get("date_raw"), 1) or raw["date_raw"] != date_raw
            or raw.get("played") is not True or raw.get("paused") is not True):
        raise ValueError("railway network receipt does not bind the frozen own country and date")
    rows = raw.get("provinces")
    if (not isinstance(rows, list) or len(rows) > 100000
            or not _integer(raw.get("province_count"), 0) or raw["province_count"] != len(rows)):
        raise ValueError("complete native owned railway province inventory unavailable")

    provinces = {}
    for row in rows:
        pid, count = row["province_id"], row["geometry_count"]
        if not _integer(pid, 1, 99999) or pid in provinces or not _integer(count, 0, 64):
            raise ValueError("invalid unique railway province or normal geometry count")
        slots, native_edges = {}, {}
        own_neighbors = set()
        for index, neighbor in row["owned_neighbor_slots"]:
            if (not _integer(index, 0, count - 1) or index in slots or not _integer(neighbor, 1, 99999)
                    or neighbor == pid or neighbor in own_neighbors):
                raise ValueError("invalid normal geometry slot for owned railway endpoints")
            slots[index] = neighbor
            own_neighbors.add(neighbor)
        for neighbor, level in row["built_edges"]:
            if (not _integer(neighbor, 1, 99999) or neighbor not in own_neighbors
                    or neighbor in native_edges or not _integer(level, 1, 100)):
                raise ValueError("native railway edge not a unique positive own geometry pair")
            native_edges[neighbor] = level
        provinces[pid] = (count, slots, native_edges)

    for pid, (_, slots, edges) in provinces.items():
        if not set(slots.values()) <= provinces.keys():
            raise ValueError("native topology contained a non-owned endpoint")
        for neighbor, level in edges.items():
            if provinces[neighbor][2].get(pid) != level:
                raise ValueError("normal railway manager did not agree in both directions")
    return provinces


def saved_levels(saved_railways, province, geometry_count, own_slots):
    row = saved_railways.get(str(province))
    if row is None:
        return {}
    saved = row.get("rail_way", {}).get("__items__")
    if (not isinstance(saved, list) or len(saved) != geometry_count
            or any(not _integer(level, 0, 100) for level in saved)):
        raise ValueError(f"normal save railway level vector does not match geometry for province {province}")
    return {neighbor: saved[index] for index, neighbor in own_slots.items() if saved[index] > 0}


def project(parsed, raw, country, date_raw, *, native_world):
    """Yield one undirected result per positive built edge; never derive flow or capacity."""
    provinces = native_inventory(raw, country, date_raw)
    if (native_date_hours(parsed["date"]) != date_raw or not isinstance(native_world, dict)
            or native_world.get("date_raw") != date_raw
            or native_world.get("source", {}).get("kind") != "native_read_only_memory"
            or not isinstance(native_world.get("provinces"), dict)):
        raise ValueError("railway graph needs its matching normal save and native province control")
    owned = {int(key) for key, row in native_world["provinces"].items() if row.get("controller") == country}
    if provinces.keys() != owned:
        raise ValueError("native railway graph does not cover exactly the frozen controlled provinces")
    saved_railways = parsed.get("rail_way", {}).get("rail_way")
    if not isinstance(saved_railways, dict):
        raise ValueError("matching normal save lacks its physical railway level table")

    result = []
    for pid, (count, slots, native_edges) in sorted(provinces.items()):
        if saved_levels(saved_railways, pid, count, slots) != native_edges:
            raise ValueError(f"complete native and saved owned railway levels disagree at province {pid}")
        for neighbor, level in sorted(native_edges.items()):
            if pid < neighbor:
                result.append({
                    "id": f"{pid}:{neighbor}", "province_a": pid, "province_b": neighbor,
                    "built_level": level, "country": country, "date_raw": date_raw,
                    "source": "matching_normal_save_and_frozen_stock_railway_manager",
                    "scope": SCOPE, "capacity": None, "flow": None, "utilization": None,
                })
    return result
