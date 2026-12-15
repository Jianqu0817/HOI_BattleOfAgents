"""Frozen regional air combat: stock chart totals and own dated combat entries."""
from own_logistics import own_air_history

OPERATION = "native_air_combat_report_v1"
SCHEMA = "iron.native-air-combat-report.v1"
TARGETS = "air_combat_regions"
INPUT = "air_combat_report_native"
COLLECTION = "native_air_combat_reports"
PERIODS = ("days", "months", "years")
SCALE = 100000

# Original AIRVIEW_DETAILS_CHANNEL_1..24, in chart table order.
SIDE_COLUMNS = (
    "buildings_bombed", "troop_bombing_damage", "ships_bombed",
    "fighters_lost", "bombers_lost", "close_support_aircraft_lost", "transports_lost",
    "bombers_disrupted", "trains_lost", "trucks_lost", "railway_guns_lost", "missiles_lost",
)


def payload(country, date_raw, regions):
    return " ".join(["regions", country, str(date_raw), *map(str, regions)])


def chart_rows(raw, country, date_raw, *, expected_regions=None):
    if (not isinstance(raw, dict) or raw.get("schema") != SCHEMA or raw.get("country") != country
            or raw.get("date_raw") != date_raw or raw.get("read_only") is not True or raw.get("ok") is not True
            or not isinstance(raw.get("regions"), list)):
        raise ValueError("air combat chart must belong to the frozen current player and date")
    rows = []
    for row in raw["regions"]:
        if (not isinstance(row, dict) or set(row) != {"region_id", "totals"}
                or type(row["region_id"]) is not int or row["region_id"] <= 0):
            raise ValueError("invalid original air combat region")
        region = row["region_id"]
        periods = None
        if row["totals"] is not None:
            if not isinstance(row["totals"], list) or len(row["totals"]) != len(PERIODS):
                raise ValueError("missing original time-aggregation bands")
            periods = {}
            for period, entry in zip(PERIODS, row["totals"]):
                if (not isinstance(entry, dict) or set(entry) != {"samples", "values_raw"}
                        or type(entry["samples"]) is not int or not 0 <= entry["samples"] <= 1000
                        or not isinstance(entry["values_raw"], list) or len(entry["values_raw"]) != 2*len(SIDE_COLUMNS)
                        or any(type(value) is not int or value < 0 for value in entry["values_raw"])):
                    raise ValueError("incomplete or invalid stock combat chart")
                raw_values = entry["values_raw"]
                friendly = raw_values[:len(SIDE_COLUMNS)]
                enemy = raw_values[len(SIDE_COLUMNS):]
                enemy_names = (*SIDE_COLUMNS[:2], "ships_sunk", *SIDE_COLUMNS[3:])
                periods[period] = {
                    "samples": entry["samples"], "friendly_raw": dict(zip(SIDE_COLUMNS, friendly)),
                    "enemy_raw": dict(zip(enemy_names, enemy)),
                }
        rows.append({"id": region, "region_id": region, "country": country, "date_raw": date_raw,
                     "availability": "available" if periods is not None else "no_history",
                     "fixed_point_scale": SCALE, "periods": periods})
    identities = [row["id"] for row in rows]
    if len(identities) != len(set(identities)) or (expected_regions is not None and identities != expected_regions):
        raise ValueError("air combat chart differs from explicitly selected regions")
    return rows


def project(raw, parsed, country, date_raw):
    from show_context import native_date_hours

    if native_date_hours(parsed["date"]) != date_raw:
        raise ValueError("air combat history save is not from the current paused hour")
    rows = chart_rows(raw, country, date_raw)
    requested = {row["region_id"]: [] for row in rows}
    for record in own_air_history(parsed, country) or []:
        region = record["region_id"]
        if not str(region).isdecimal() or int(region) not in requested:
            continue
        if (type(record["time_raw"]) is not int or not 0 < record["time_raw"] <= date_raw
                or type(record["wing_id"]) is not int or record["wing_id"] <= 0
                or type(record["count"]) is not int or record["count"] <= 0
                or type(record["mission_raw"]) is not int or record["mission_raw"] <= 0):
            continue
        requested[int(region)].append(record)
    for row in rows:
        records = requested[row["region_id"]]
        latest = max((record["time_raw"] for record in records), default=None)
        row["latest_own_recorded_sortie"] = None if latest is None else {
            "time_raw": latest,
            "wing_records": [
                {"wing_id": record["wing_id"], "mission_mask": record["mission_raw"],
                 "recorded_aircraft": record["count"], "ground_attack": record["ground_attack"]}
                for record in records if record["time_raw"] == latest
            ],
        }
    return rows


def summary(rows):
    compact = []
    lost = ("fighters_lost", "bombers_lost", "close_support_aircraft_lost", "transports_lost")
    for row in rows[:8]:
        days = row["periods"]["days"] if row["periods"] else None
        sortie = row["latest_own_recorded_sortie"]
        compact.append({
            "region_id": row["region_id"], "availability": row["availability"],
            "latest_own_sortie_raw": sortie["time_raw"] if sortie else None,
            "friendly_aircraft_losses_raw": sum(days["friendly_raw"][field] for field in lost) if days else None,
            "enemy_aircraft_losses_raw": sum(days["enemy_raw"][field] for field in lost) if days else None,
            "enemy_troop_bombing_damage_raw": days["enemy_raw"]["troop_bombing_damage"] if days else None,
        })
    return {"rows": compact, "fixed_point_scale": SCALE,
            "scope": "原版空域图表的日统计桶合计，友敌栏按当前玩家原版视角；最近出击记录只含本国，不把编队架数当飞行架次。"}
