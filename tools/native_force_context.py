"""Own air/naval context from an already parsed matching save; no UI or RPC."""
from __future__ import annotations

from collections import Counter
from naval_air_actions import air_wings, fleets, task_forces, many, items, ident

# These mission encodings are shared with naval_air_actions' save verification.
AIR_MISSIONS = {1: ("air_superiority", "制空"), 2: ("cas", "近距支援"),
                4: ("interception", "拦截")}
NAVY_MISSIONS = {0: ("patrol", "巡逻"), 1: ("strike_force", "打击舰队"), 8: ("hold", "待命")}


def _region(identity, context):
    if type(identity) is not int or identity <= 0:
        return None
    row = context.get("map", {}).get("regions", {}).get(str(identity), {})
    key = row.get("name_key")
    return {"id": identity, "name": row.get("name") or context.get("region_names", {}).get(key),
            "name_key": key}


def _place(province, context):
    if type(province) is not int or province <= 0:
        return None
    row = context.get("map", {}).get("provinces", {}).get(str(province), {})
    sid = row.get("state")
    return {"province_id": province, "state_id": sid,
            "state_name": context.get("state_names", {}).get("STATE_" + str(sid)),
            "kind": row.get("kind")}


def _air_missions(mask):
    if type(mask) is not int:
        return None
    return [{"code": name, "name": label} for bit, (name, label) in AIR_MISSIONS.items() if mask & bit]


def force_context_from_parsed(parsed, country, context=None, native_snapshot=None):
    """Project own forces once; map names are descriptive, never executable targets.

    Native IDs/missions witness the current paused state when supplied. Save-only
    units are excluded then; a mismatch retains the native order and marks the
    saved order stale. No range or new reachable destinations are inferred.
    """
    if country not in parsed.get("countries", {}):
        raise ValueError("Force context lacks selected country: " + country)
    context = context or {}
    if native_snapshot is not None and parsed.get("date") != native_snapshot.get("date"):
        raise ValueError("Force context save date does not match native date")
    native_air = None if native_snapshot is None or "air" not in native_snapshot else {r["id"]: r for r in native_snapshot["air"].get("units", [])}
    native_navy = None if native_snapshot is None or "navy" not in native_snapshot else {r["id"]: r for r in native_snapshot["navy"].get("units", [])}
    bases = {ident(b.get("id")): b for b in many(parsed.get("strategic_air", {}).get("air_base"))}
    wings, forces = [], []
    for uid, source in sorted(air_wings(parsed, country).items()):
        if native_air is not None and uid not in native_air:
            continue
        wing = source["wing"]
        saved = wing.get("mission", {})
        native = (native_air or {}).get(uid)
        mask = native["current"] if native is not None else saved.get("type")
        rid = native.get("region") if native is not None else saved.get("strategic_region")
        fresh = native is None or (mask == saved.get("type", 0) and (rid or None) == (saved.get("strategic_region") or None))
        allowed = native.get("capability_mask") if native is not None else wing.get("allow_mission_type")
        base = bases.get(source["base_id"], {})
        sid = source["base_state"]
        wings.append({"id": uid, "name": wing.get("name"), "type": source["definition"],
                      "planes": wing.get("count"), "mission_mask": mask,
                      "missions": _air_missions(mask), "unknown_mission_bits": mask & ~7 if type(mask) is int else None,
                      "mission_region": _region(rid, context),
                      "executing_mission": saved.get("executing_mission") if fresh else None,
                      "mission_active": saved.get("active") if fresh else None,
                      "base": {"id": source["base_id"], "state_id": sid,
                               "name": context.get("state_names", {}).get("STATE_" + str(sid)),
                               "capacity": base.get("capacity")},
                      "capability_mask": allowed, "known_capabilities": _air_missions(allowed),
                      "range_km": None, "reachable_region_ids": None,
                      "saved_order_matches_native": fresh if native is not None else None})
    for fid, fleet in sorted(fleets(parsed, country).items()):
        for tid, tf in sorted(task_forces(fleet).items()):
            if tf.get("logical_country", country) != country or (native_navy is not None and tid not in native_navy):
                continue
            saved = tf.get("mission", {})
            native = (native_navy or {}).get(tid)
            code = native["current"] if native is not None else saved.get("mission")
            regions = native.get("regions", []) if native is not None else items(fleet.get("strategic_region"))
            fresh = native is None or (code == saved.get("mission") and set(regions) == set(items(fleet.get("strategic_region"))))
            definition = NAVY_MISSIONS.get(code)
            ships = many(tf.get("ship"))
            forces.append({"id": tid, "name": tf.get("name"), "fleet": {"id": fid, "name": fleet.get("name")},
                           "ship_count": len(ships), "ship_types": dict(Counter(s.get("definition", "unknown") for s in ships)),
                           "mission_code": code, "mission": {"code": definition[0], "name": definition[1]} if definition else None,
                           "regions": [_region(r, context) for r in regions],
                           "location": _place(tf.get("location"), context),
                           "home_port": _place(tf.get("home_base", fleet.get("home_base")), context),
                           "path": items(tf.get("path")) if fresh else None,
                           "range_km": None, "reachable_region_ids": None,
                           "known_capabilities": None,
                           "saved_order_matches_native": fresh if native is not None else None})
    return {"schema": "iron.own-force-context.v1", "country": country, "date": parsed.get("date"),
            "source": {"kind": "matching_text_save", "scope": "own_forces_only"},
            "air_data_available": "strategic_air" in parsed,
            "air_wings": wings, "task_forces": forces,
            "new_assignment_candidates": [],
            "unavailable": {"range": "航程未核实", "new_assignment_regions": "未验证任意地区可达性；仅保留原生命令候选",
                            "naval_capabilities": "舰种与当前任务可见，未验证其他任务能力"}}

def region_assignment_candidates(force_context, native_snapshot, map_context, *, enabled=False,
                                 own_battles=(), air_coverage=()):
    """Bounded region suggestions; opt-in wing coverage takes precedence.

    Unqueried wings use the base's land region and adjacent land regions. Naval uses
    the TF's actual sea region, or the nearest sea-province centre within 48 map
    pixels of its saved home port (a geometric suggestion, not a sea route).
    Exact expected values always come from the supplied native snapshot.
    """
    result = {"action_options": {"air.region": [], "navy.regions": []}, "context": []}
    if not enabled:
        return result
    tag = force_context.get("country")
    if (force_context.get("date") != native_snapshot.get("date")
            or any(native_snapshot.get(domain, {}).get("country", tag) != tag for domain in ("air", "navy"))):
        raise ValueError("Region candidates require matching own-country/date observations")
    regions = map_context.get("map", {}).get("regions", {})
    provinces = map_context.get("map", {}).get("provinces", {})
    graph = map_context.get("graph", {})
    by_province = {}
    for rid, region in regions.items():
        for pid in region.get("provinces", []):
            by_province.setdefault(pid, []).append(int(rid))
    land_regions = {int(rid) for rid, region in regions.items()
                    if any(provinces.get(str(pid), {}).get("kind") == "land" for pid in region.get("provinces", []))}
    battle_regions = {rid for battle in own_battles if battle.get("own_division_ids")
                      for rid in by_province.get(battle.get("province_id"), [])}
    native_air = {row["id"]: row for row in native_snapshot.get("air", {}).get("units", [])}
    native_navy = {row["id"]: row for row in native_snapshot.get("navy", {}).get("units", [])}
    risk = "航程、任务效率及实际覆盖未知；正常引擎处理分配，读回只验证命令，不证明任务生效"
    coverage_by_wing = {row["id"]: row for row in air_coverage}
    ordered_wings = sorted(force_context.get("air_wings", []), key=lambda wing: (
        wing["id"] not in coverage_by_wing, bool(native_air.get(wing["id"], {}).get("region")), wing["id"]))
    for wing in ordered_wings:
        native = native_air.get(wing["id"])
        if native is None or not wing.get("planes"):
            continue
        catalogue = coverage_by_wing.get(wing["id"])
        coverage = None
        if catalogue is not None:
            if catalogue["availability"] != "available":
                continue
            if (catalogue["country"] != tag or catalogue["wing_handle"] != native["handle"]
                    or catalogue["current_region"] != native["region"] or catalogue["mission_mask"] != native["current"]):
                raise ValueError("Air region candidates do not match the frozen wing")
            options = [row for row in catalogue["regions"] if row["region_id"] != native["region"]
                       and str(row["region_id"]) in regions]
            if not options:
                continue
            coverage = min(options, key=lambda row: (row["region_id"] not in battle_regions,
                        -row["covered_provinces"] / row["total_provinces"], row["region_id"]))
            target = coverage["region_id"]
            basis = "当前基地的原版航程覆盖"
            risks = ["覆盖省份数不等于任务效率；地区分配不证明出动"]
        else:
            sid = (wing.get("base") or {}).get("state_id")
            if sid is None:
                continue
            base_provinces = [int(pid) for pid, row in provinces.items() if row.get("state") == sid and row.get("kind") == "land"]
            home = {r for pid in base_provinces for r in by_province.get(pid, [])} & land_regions
            adjacent = {r for pid in base_provinces for other in graph.get(str(pid), [])
                        for r in by_province.get(other, [])} & land_regions
            targets = (home | adjacent) - {native.get("region", 0)}
            if not targets:
                continue
            target = min(targets, key=lambda r: (r not in battle_regions, r not in home, r))
            basis = "本国基地所在陆地区域" if target in home else "本国基地紧邻陆地区域"
            risks = [risk]
        action = {"id": f"air_region_{wing['id']}_{target}", "type": "air.region",
                  "args": {"wing_id": wing["id"], "expected_region": native.get("region", 0), "target_region": target}}
        result["action_options"]["air.region"].append(action)
        note = {"action_id": action["id"], "unit_name": wing.get("name"),
                "target": _region(target, map_context), "basis": basis,
                "own_battle_in_target": target in battle_regions, "risks": risks,
                "mission_change": False, "mission_note": "仅分配地区，不自动开启制空或近距支援任务"}
        if coverage is not None:
            note["range_coverage"] = dict(coverage)
        result["context"].append(note)
        if len(result["action_options"]["air.region"]) == 2:
            break
    used_fleets = set()
    all_forces = force_context.get("task_forces", [])
    for force in sorted(all_forces, key=lambda f: (bool(native_navy.get(f["id"], {}).get("regions")), f["id"])):
        native = native_navy.get(force["id"])
        if native is None or not force.get("ship_count"):
            continue
        fid = native.get("fleet_id")
        if type(fid) is not int or fid in used_fleets or (force.get("fleet") or {}).get("id") != fid:
            continue
        current = native.get("regions", [])
        location = (force.get("location") or {}).get("province_id")
        targets = {rid for rid in by_province.get(location, []) if regions[str(rid)].get("naval")}
        basis = "本国特遣队当前所在海域"
        # A real home port supplies a bounded geographical alternative when the
        # task force is in port; centroid proximity does not certify adjacency.
        if not targets:
            port = (force.get("home_port") or {}).get("province_id")
            xy = provinces.get(str(port), {}).get("xy")
            if xy is not None:
                nearby = []
                width = map_context.get("map", {}).get("size", [0])[0]
                for pid, row in provinces.items():
                    if row.get("kind") != "sea" or row.get("xy") is None:
                        continue
                    dx = abs(row["xy"][0] - xy[0])
                    if width:
                        dx = min(dx, width - dx)
                    distance = dx * dx + (row["xy"][1] - xy[1]) ** 2
                    if distance <= 48 ** 2:
                        nearby.append((distance, int(pid)))
                if nearby:
                    nearest = min(nearby)[1]
                    targets = {rid for rid in by_province.get(nearest, []) if regions[str(rid)].get("naval")}
                    basis = "本国真实母港附近海省的几何候选（48地图像素内，未验证连通）"
        targets -= set(current)
        if not targets or len(current) >= 32:
            continue
        target = min(targets)
        siblings = sorted(r["id"] for r in native_navy.values() if r.get("fleet_id") == fid)
        # Do not publish a parent-fleet edit against contradictory baselines.
        if any(native_navy[uid].get("regions", []) != current for uid in siblings):
            continue
        action = {"id": f"navy_regions_{force['id']}_{target}", "type": "navy.regions",
                  "args": {"task_force_id": force["id"], "expected_regions": list(current),
                           "target_regions": list(current) + [target]}}
        result["action_options"]["navy.regions"].append(action)
        result["context"].append({"action_id": action["id"], "unit_name": force.get("name"),
            "target": _region(target, map_context), "basis": basis,
            "affected_fleet_id": fid, "affected_task_force_ids": siblings,
            "risks": [risk, "地区修改作用于整个父舰队及其所有兄弟特遣队"],
            "mission_change": False, "mission_note": "仅增加舰队地区，不切换特遣队任务"})
        used_fleets.add(fid)
        if len(result["action_options"]["navy.regions"]) == 2:
            break
    return result
