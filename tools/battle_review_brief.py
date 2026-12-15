"""Decision-facing battle evidence from same-country frozen observations."""
from copy import deepcopy
import json
import re

from command_review import selected_stop_receipt
from maneuver_review import current_places
from native_turn import ARMY_KINDS, STOP_KIND, action_units
from showrunner import check_history

KEY = "battle_review"
CONTROL_KEY = "battle_province_controls"
TASK = ("先看own_observation.battle_review：本人方针、战况与控制方、相关部队和已下命令的回执。"
        "本国不再观察到旧战斗，不等于获胜或占领；控制方以独立读回为准，未读到就是未知。"
        "人员损失是对应日期本国战斗日志的累计值，旧读数不是终局战损。"
        "相关候选按触发点、在场部队和已有命令聚合，不是打法建议；未展示方向仍可查actions。")
ACTION_TASK = "也可逐字复制own_observation.battle_review.related_actions内完整候选；相关不等于建议执行。"


def enabled(show, phase, private):
    return (show.get("command_review_version") == "v2" and phase in ("intent", "decision")
            and (private is not None or show.get("review_mode") == "tactical"))


def previous_for_private(path, initial, tag):
    """Read only the previous segment's own snapshot (not the run's future captures)."""
    number = int(path.name.removeprefix("review_"))
    if number == 1:
        return initial
    prior = path.parent / f"review_{number - 1:03d}" / "capture" / "snapshots.json"
    snapshots = json.loads(prior.read_text(encoding="utf-8"))
    return snapshots[tag].get("military")


def _owned(value, country):
    if value and value.get("country") != country:
        raise ValueError("Battle review input belongs to another country")
    return value or {}


def _battle_key(row):
    return (row.get("province_id"), row.get("battle_id"), row.get("role"))


def _battle_rows(value, country):
    """Use the battle list for participation, and only matching own information for costs."""
    army = value.get("army", value)
    info = _owned(value.get("information_context"), country)
    if info and info["date"] != value["date"]:
        raise ValueError("Battle review information must match its observation date")
    ids = {unit["id"] for unit in value.get("divisions", [])
           if unit.get("country", country) == country and unit.get("logical_country", country) == country}
    available = army.get("combat_observation_available") is True and isinstance(army.get("active_battles"), list)
    if not available:
        return False, {}
    details = {_battle_key(row): row for row in info.get("battles") or []
               if set(row.get("own_division_ids", [])) <= ids}
    return True, {_battle_key(row): {**details.get(_battle_key(row), {}), **row}
                  for row in army["active_battles"] if row.get("own_division_ids")
                  and set(row["own_division_ids"]) <= ids}


def add_selected_stop_combat(receipt, observed, *, current_battles=None):
    """Join only the current own roster; an empty path alone says nothing about battle."""
    if not receipt or "stop_result" not in receipt:
        return
    country = observed["country"]
    known, battles = current_battles if current_battles is not None else _battle_rows(observed, country)
    units = {row["id"]: row for row in observed.get("divisions", [])
             if row.get("country", country) == country and row.get("logical_country", country) == country}
    result = receipt["stop_result"]
    result["combat_date_raw"] = observed["date_raw"]
    for member in result["members"]:
        uid = member["unit_id"]
        own = units.get(uid, {})
        active = [row for row in battles.values() if uid in row["own_division_ids"]] if known else []
        if active:
            status = "attacking" if any(row["role"] == "attacker" for row in active) else "defending"
            ids = [row["battle_id"] for row in active]
        elif known and own.get("combat_status") == "no_active_battle":
            status, ids = "no_active_battle", []
        else:
            status, ids = "unknown", None
        member["combat_now"] = {"status": status, "battle_ids": ids}


def _controller_tag(value):
    return value if isinstance(value, str) and re.fullmatch("[A-Z]{3}", value) else None


def frozen_controls(observed, world, *, private=None, previous=None):
    """Freeze direct province control at same-date own battle/watch locations."""
    if world.get("date_raw") != observed["date_raw"]:
        return {}
    country = observed["country"]
    _, current = _battle_rows(observed, country)
    _, prior = _battle_rows(_owned(previous, country), country)
    private = _owned(private, country)
    watch = _owned(private.get("condition_outcome") or observed.get("own_change_review"), country)
    targets = {key[0] for key in (*current, *prior)}
    targets.add((watch.get("condition") or {}).get("province_id"))
    provinces = world.get("provinces", {})
    return {str(pid): value for pid in sorted(target for target in targets if type(target) is int)
            if (value := _controller_tag(provinces.get(str(pid), {}).get("controller"))) is not None}


def _cost(row, date):
    raw = row.get("losses") or {}
    if raw.get("scope") != "own_country":
        return None
    equipment = raw.get("equipment_lost")
    return {"date": date, "scope": raw["scope"], "period": raw.get("period"),
            "manpower_lost": raw.get("manpower_lost"),
            "equipment_lost_total": sum(item["amount"] for item in equipment)
            if equipment is not None and all(type(item.get("amount")) is int for item in equipment) else None}


def _members(action):
    return action_units({"kind": action["type"], **action["args"]})


def _order(item):
    action = item["action"]
    args = action["args"]
    members = _members(action)
    verified = item.get("verification", {}).get("verified", item.get("effect_verified"))
    if verified is None and item.get("status") == "applied" and item.get("effect_status") in {"ordered", "full"}:
        verified = True
    if action["type"] == STOP_KIND:
        return {"id": action["id"], "type": action["type"],
                "units": [{k: row[k] for k in ("unit_id", "source")} for row in members],
                "status": item.get("status"), "effect_status": item.get("effect_status"),
                "effect_verified_at_dispatch": verified,
                **selected_stop_receipt(action, item)}
    readback = item.get("verification", {}).get("observations", item.get("dispatch", {})) or {}
    values = readback.get("units")
    if values is None and len(members) == 1 and "province" in readback:
        values = [{**readback, "unit_id": members[0]["unit_id"]}]
    owned = {row["unit_id"] for row in members}
    final = item.get("last_segment_effect") or {}
    return {"id": action["id"], "type": action["type"], "units": members,
            "target": args.get("target"), "status": item.get("status"), "effect_status": item.get("effect_status"),
            "effect_verified_at_dispatch": verified,
            "dispatch_readback": [{k: row[k] for k in ("unit_id", "province", "path") if k in row}
                                  for row in (values or []) if row.get("unit_id") in owned] if values is not None else None,
            "effect_observed_after_clock": final.get("effect_observed_after_clock"),
            "arrival_observed_during_clock": final.get("arrival_observed_during_clock")}


def _action_focus(action, provinces, unit_ids):
    members = _members(action)
    if any(row["unit_id"] in unit_ids for row in members):
        return 0
    if any(set(row.get("expected_path") or []) & provinces for row in members):
        return 1
    if action["args"].get("target") in provinces:
        return 2
    return None


def build(observed, phase, *, private=None, intent=None, operation=None, previous=None):
    """Bring orders, decisions and evidence next to each other without recommending an action."""
    country = observed["country"]
    private, intent, operation = (_owned(item, country) for item in (private, intent, operation))
    previous = _owned(previous, country)
    if previous and not previous["date_raw"] < observed["date_raw"]:
        raise ValueError("Battle review baseline must be earlier than the current observation")
    combat_known, active = _battle_rows(observed, country)
    _, prior = _battle_rows(previous, country)
    report = _owned(private.get("condition_outcome") or observed.get("own_change_review"), country)
    condition = report.get("condition") or {}
    trigger_province, trigger_unit = condition.get("province_id"), condition.get("unit_id")
    # The review-clock sample can identify the previous roster even when the previous player
    # call did not observe the battle; it is never used to invent a past cost.
    if condition.get("kind") == "battle_roster_changed" and report.get("status") == "triggered":
        for bid, role, ids in report.get("previous") or []:
            prior.setdefault((trigger_province, bid, role), {"own_division_ids": ids})
    keys = list(dict.fromkeys([*active, *prior]))
    keys.sort(key=lambda key: (key[0] != trigger_province,
                              trigger_unit not in (active.get(key) or prior[key])["own_division_ids"],
                              key not in active))
    if trigger_province is not None and all(key[0] != trigger_province for key in keys):
        keys.insert(0, (trigger_province, None, None))
    history = observed.get("recent_history", [])
    receipts = private.get("previous_own_orders") or [
        item for row in history[-2:] for item in row.get("execution", [])]
    has_selected_stop = any(item["action"]["type"] == STOP_KIND for item in receipts)
    if not keys and trigger_unit is None and not has_selected_stop:
        return None
    engagements, battle_units = [], {}
    places = current_places(observed)
    controllers = observed.get(CONTROL_KEY, {})
    watch_controls = observed.get("change_review_options", {}).get("province_controllers", {})
    for key in keys[:4]:
        province, battle_id, role = key
        live, earlier = active.get(key), prior.get(key)
        row = live or earlier or {}
        ordered_ids = list(dict.fromkeys([*(live or {}).get("own_division_ids", []),
                                          *(earlier or {}).get("own_division_ids", [])]))
        battle_units.update(dict.fromkeys(ordered_ids))
        place = places.get(str(province), {})
        controller = controllers.get(str(province))
        control_source = "frozen_world.provinces" if controller is not None else None
        # Older evidence can carry the same direct readback in its watch offer.
        if CONTROL_KEY not in observed:
            controller = _controller_tag(watch_controls.get(str(province)))
            control_source = "change_review_options.province_controllers" if controller is not None else None
        engagements.append({"province_id": province, "state_name": place.get("state_name"),
                            "battle_id": battle_id, "role": role,
                            "status": "active" if live else "unknown" if not combat_known
                            else "ended_for_own_country" if earlier else "no_own_active_battle",
                            "outcome": None, "controller": controller, "controller_source": control_source,
                            "own_division_ids_now": live["own_division_ids"] if live else [] if combat_known else None,
                            "own_division_ids_previously": earlier.get("own_division_ids") if earlier else None,
                            "terrain": row.get("terrain"), "own_cost_now": _cost(live, observed["date"]) if live else None,
                            "own_cost_delta": deepcopy(live.get("loss_delta_since_previous")) if live else None,
                            "last_observed_own_cost": _cost(earlier, previous["date"]) if earlier and "losses" in earlier else None})
    provinces = {row["province_id"] for row in engagements}
    if trigger_unit is not None:
        battle_units.setdefault(trigger_unit)

    check_history(history, country)
    if not intent:
        intent = _owned((history[-1].get("private_intent") if history else None), country)
    anchor_decision = operation.get("sealed_decision") or {}
    last_decision = private.get("last_own_decision")
    if not last_decision and history:
        last_decision = {"source_turn": history[-1]["turn_id"],
                         "reason": history[-1]["private_decision"].get("reason")}
    if not last_decision and anchor_decision:
        last_decision = {"source_turn": operation.get("source_turn"), "reason": anchor_decision.get("reason")}
    related_orders = []
    for item in receipts:
        if item.get("country", country) != country:
            raise ValueError("Battle review order receipt belongs to another country")
        action = item["action"]
        if action["type"] == STOP_KIND or (
                action["type"] in ARMY_KINDS and _action_focus(action, provinces, battle_units) is not None):
            order = _order(item)
            add_selected_stop_combat(order, observed, current_battles=(combat_known, active))
            related_orders.append(order)
            battle_units.update(dict.fromkeys(row["unit_id"] for row in order["units"]))

    by_id = {row["id"]: row for row in observed.get("divisions", [])
             if row.get("country", country) == country and row.get("logical_country", country) == country}
    prior_units = {row["id"]: row for row in previous.get("divisions", [])
                   if row.get("country", country) == country and row.get("logical_country", country) == country}
    metrics = ("organisation", "strength_raw", "manpower", "needed_manpower", "supply_ratio_raw")
    units = []
    for uid in battle_units:
        unit = by_id.get(uid)
        if unit is None:
            units.append({"id": uid, "observed": False})
            continue
        old = prior_units.get(uid, {})
        deltas = ({key: unit[key] - old[key] if type(unit.get(key)) in (int, float)
                   and type(old.get(key)) in (int, float) else None for key in metrics}
                  if previous else deepcopy(unit.get("changes_since_previous")))
        units.append({"id": uid, "observed": True, "changes_since_previous": deltas,
                      **{k: deepcopy(unit.get(k)) for k in ("location", "path", "combat_status", "battle_ids", *metrics)}})
    brief = {
        "country": country, "date_raw": observed["date_raw"],
        "own_policy": {**({"current_intent": {k: intent.get(k) for k in ("goal", "plan")}} if intent else {}),
                       **({"operation_anchor": {**{k: operation.get(k) for k in ("source_turn", "goal", "plan")},
                                                "sealed_reason": anchor_decision.get("reason")}}
                          if operation else {}),
                       "last_sealed_decision": deepcopy(last_decision)},
        "combat_observation_available": combat_known,
        "comparison_date_raw": previous.get("date_raw") if previous else observed.get("army", {}).get("comparison_date_raw"),
        "engagements": engagements, "engagements_total": len(keys),
        "own_divisions": units, "own_orders": related_orders,
    }
    if report:
        brief["watch"] = deepcopy(report)
    if phase == "decision":
        choices, totals = {}, {}
        for kind, candidates in observed["action_options"].items():
            if kind not in ARMY_KINDS:
                continue
            related = [(rank, action) for action in candidates
                       if (rank := _action_focus(action, provinces, battle_units)) is not None]
            if related:
                totals[kind] = len(related)
                choices[kind] = [deepcopy(action) for _, action in sorted(related, key=lambda pair: pair[0])[:6]]
        brief["related_actions"] = choices
        brief["related_action_totals"] = totals
    return brief


def project(projection, observed, phase, show, *, private=None, intent=None, operation=None, previous=None):
    """Prepend the brief; leave the ordinary observation and query collections intact."""
    if not enabled(show, phase, private):
        return projection
    brief = build(observed, phase, private=private, intent=intent, operation=operation, previous=previous)
    return {KEY: brief, **projection} if brief is not None else projection
