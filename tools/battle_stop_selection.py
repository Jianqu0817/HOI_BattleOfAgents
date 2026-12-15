"""Bind a player's same-battle stop selection to this observation's single-unit guards."""
from copy import deepcopy

KEY = "battle_stop_options"
KIND = "army.stop_selected"
TASK = ('同场停攻另有一种填法：在actions里写一个对象 '
        '{"type":"army.stop_selected","battle_id":战斗编号,"unit_ids":[自己点选的师编号]}。'
        '只从该场battle_stop_options的units里选，选一师、部分或全部都算一道命令；'
        '不改令仍交actions=[]。未点名的师保持原令。')


def roster(observed):
    army = observed.get("army") or {}
    capability = army.get("native_order_capabilities") or {}
    limit = capability.get("batch_stop_limit")
    if not (capability.get("operation") == "native_army_v1" and capability.get("ready") is True
            and capability.get("division_stop") is True and type(limit) is int and limit >= 2):
        return []
    stops = {row["args"]["unit_id"]: row["args"] for row in observed["action_options"].get("division.stop", [])}
    units = {row["id"]: row for row in observed["divisions"]}
    info = observed.get("information_context") or {}
    sides = {(r["battle_id"], r["province_id"], r["role"]): r for r in info.get("battles") or []
             if info.get("country") == observed["country"] and info.get("date") == observed["date"]}
    options = []
    for battle in army.get("active_battles") or []:
        bid = battle.get("battle_id")
        if type(bid) is not int:
            continue
        side = sides.get((bid, battle["province_id"], battle["role"]), {})
        members = []
        for uid in sorted(set(battle["own_division_ids"])):
            guard, unit = stops.get(uid), units.get(uid)
            if not guard or not unit or not guard["expected_path"] or (
                    guard["expected_date"], guard["source"], guard["expected_path"]) != (
                    observed["date_raw"], unit["location"], unit["path"]):
                continue
            position = ("front" if uid in (side.get("front_ids") or []) else
                        "reserve" if uid in (side.get("reserve_ids") or []) else "unknown")
            members.append({"unit_id": uid, "source": guard["source"], "position": position,
                            "organisation": unit.get("organisation"),
                            "organisation_change": (unit.get("changes_since_previous") or {}).get("organisation")})
        if members:
            options.append({"battle_id": bid, "province_id": battle["province_id"], "role": battle["role"],
                            "comparison_date_raw": army.get("comparison_date_raw"),
                            "max_selected": min(limit, 64), "units": members})
    return options


def compile_selection(observed, selection):
    if set(selection) != {"type", "battle_id", "unit_ids"} or selection.get("type") != KIND:
        raise ValueError("Stop selection requires only type, battle_id and unit_ids")
    bid, ids = selection["battle_id"], selection["unit_ids"]
    options = [o for o in observed.get(KEY, []) if o["battle_id"] == bid]
    if type(bid) is not int or len(options) != 1:
        raise ValueError("Stop selection must name one offered battle")
    option = options[0]
    if (not isinstance(ids, list) or not 1 <= len(ids) <= option["max_selected"]
            or any(type(i) is not int for i in ids) or len(set(ids)) != len(ids)
            or not set(ids) <= {u["unit_id"] for u in option["units"]}):
        raise ValueError("Select distinct eligible divisions from the same battle")
    by_id = {row["args"]["unit_id"]: row for row in observed["action_options"]["division.stop"]}
    chosen = [by_id[i] for i in sorted(ids)]
    if len(chosen) == 1:
        return deepcopy(chosen[0])
    from native_observation import _digest
    guards = [{k: deepcopy(row["args"][k]) for k in ("unit_id", "source", "expected_path")} for row in chosen]
    token = _digest([observed["observation_id"], bid, sorted(ids)])[:20]
    return {"id": f"stop-{bid}-{token}", "type": KIND,
            "args": {"units": guards, "expected_date": observed["date_raw"]}}


def bind(request, observed):
    actions = request.get("actions")
    if not isinstance(actions, list):
        return request
    return {**request, "actions": [compile_selection(observed, a) if isinstance(a, dict)
                                   and a.get("type") == KIND else a for a in actions]}


def is_bound(action, observed):
    """Only a group exactly reproducible from this frozen battle and guards is executable."""
    units = (action.get("args") or {}).get("units") if isinstance(action.get("args"), dict) else None
    if not isinstance(units, list) or len(units) < 2 or not all(isinstance(u, dict) for u in units):
        return False
    from native_observation import _digest
    ids = [u.get("unit_id") for u in units]
    for option in observed.get(KEY, []):
        try:
            expected = compile_selection(observed, {"type": KIND, "battle_id": option["battle_id"], "unit_ids": ids})
        except ValueError:
            continue
        if _digest(action) == _digest(expected):
            return True
    return False
