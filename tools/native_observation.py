"""Pure adapter from frozen NativeGame snapshots to the existing country-agent contract."""
from __future__ import annotations
import native_military_access_revoke_actions as access_revoke
import native_justification_actions as justification
import native_division_template_actions as templates
import native_recruitment_actions as recruitment
import native_logistics_construction_actions as logistics
import native_division_template_edit_actions as template_edit

import copy
from collections import deque
import hashlib
import json
import re

import native_production_backend as production_backend
import native_production_active_naval_actions as active_naval
from native_game import BILATERAL_ACTIONS, DIPLOMATIC_RELATION_ACTIONS, MANAGEMENT_FIELDS, MANAGEMENT_MODULES, management_module, management_payload, management_resources, management_ready, management_action_ready, management_snapshot, validate_management_order, MANAGEMENT_ORDER_CONSTRAINT
import battle_stop_selection as battle_stop
from native_turn import FIELDS, SCHEMA, validate_plan, GROUP_KIND, GROUP_LIMIT, ARMY_KINDS, STRATEGIC_KIND, action_units
from showrunner import check_history
import native_army_receipts as army_receipts
import native_army_actions as army_org
import native_army_tree_actions as army_tree
import native_army_ef_actions as army_ef
import native_air_navy_actions as sea_air
import native_trade_actions as trade
import native_trade_backend as trade_backend
import native_advisor_actions as advisor
import native_diplomacy_actions as diplomacy_actions

import player_change_review as change_review

IDENTITY = ("match_id", "turn_id", "country", "date", "observation_id")


def _digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":")).encode("utf-8")).hexdigest()


def _rows(snapshots, key, country, field="units"):
    value = snapshots.get(key, {})
    if not isinstance(value, dict) or value.get("country", country) != country or value.get("ok", True) is not True:
        raise ValueError("Snapshot belongs to another country or failed: " + key)
    rows = value.get(field, [])
    if not isinstance(rows, list):
        raise ValueError("Snapshot rows must be a list: " + key)
    id_key = "unit_id" if key == "divisions" else "id"
    if field == "units" and len({row[id_key] for row in rows}) != len(rows):
        raise ValueError("Ambiguous native unit identity: " + key)
    return rows


def _war_move_choices(tag, units, state, context, enemies, *, alternatives):
    """Rank real adjacent moves by own-land distance to confirmed enemy control.

    Enemy provinces are distance zero. The search crosses only own passable land,
    so neutral borders, sea crossings and unverified military access add no route.
    """
    from army_actions import _controller, _passable
    index, graph = context["map"], context["graph"]
    controllers = {int(pid): _controller(state, int(pid), index)
                   for pid in index.get("provinces", {})}
    distances = {pid: 0 for pid, controller in controllers.items()
                 if controller in enemies and _passable(pid, context)}
    queue = deque(distances)
    while queue:
        current = queue.popleft()
        for neighbour in graph.get(str(current), []):
            if (neighbour not in distances and controllers.get(neighbour) == tag
                    and _passable(neighbour, context)):
                distances[neighbour] = distances[current] + 1
                queue.append(neighbour)
    unreachable = float("inf")
    choices, origin_counts = [], {}
    for unit in sorted(units, key=lambda row: row["unit_id"]):
        origin = unit["province"]
        if unit.get("path") or not _passable(origin, context):
            continue
        targets = sorted({target for target in graph.get(str(origin), [])
                          if target != origin and _passable(target, context)
                          and controllers.get(target) in enemies | {tag}},
                         key=lambda target: (distances.get(target, unreachable), target))
        if not targets:
            continue
        position = origin_counts.get(origin, 0)
        origin_counts[origin] = position + 1
        # Equal-distance fronts each get a division before a stack gets a second.
        choices.append((distances.get(origin, unreachable), position, origin, unit, targets))
    choices.sort(key=lambda row: (row[0], row[1], row[2], row[3]["unit_id"]))
    # Offer different divisions first, then alternative adjacent targets when room
    # remains. The request validator still permits only one move per division.
    moves = [(unit, target) for offset in range(max((len(row[4]) for row in choices), default=0) if alternatives else 1)
             for _, _, _, unit, targets in choices for target in targets[offset:offset + 1]]
    return moves, distances


def _balanced_war_choices(choices, tag, state, context, enemies, limit):
    """Reserve real own-land alternatives instead of filling every slot with attacks."""
    from army_actions import _controller
    own = [(unit, target) for unit, target in choices if _controller(state, target, context["map"]) == tag]
    attacks = [(unit, target) for unit, target in choices if _controller(state, target, context["map"]) in enemies]

    def diverse(rows):
        # Distinct destinations first, then distinct units; retain all exact
        # alternatives for later slots without inventing army-level commands.
        result, targets = [], set()
        for row in rows:
            if row[1] not in targets:
                result.append(row); targets.add(row[1])
        used = {(row[0]["unit_id"], row[1]) for row in result}
        result.extend(row for row in rows if (row[0]["unit_id"], row[1]) not in used)
        return result

    own, attacks = diverse(own), diverse(attacks)
    home_budget = min(len(own), max(1, limit // 3))
    selected = attacks[:limit - home_budget] + own[:home_budget]
    used = {(unit["unit_id"], target) for unit, target in selected}
    selected.extend((unit, target) for unit, target in attacks + own
                    if (unit["unit_id"], target) not in used)
    return selected[:limit]


def strategic_land_choices(tag, units, state, context, access_countries, enemies, limit):
    """Reachable friendly front/ally redeployments; never cross neutral or sea."""
    from army_actions import _controller, _passable
    graph, index = context["graph"], context["map"]
    friendly = {tag} | set(access_countries)
    controllers = {int(pid): _controller(state, int(pid), index) for pid in index.get("provinces", {})}
    fronts = {pid for pid, owner in controllers.items() if owner in friendly
              and any(controllers.get(n) in enemies for n in graph.get(str(pid), []))}
    result, origins = [], set()
    for unit in sorted(units, key=lambda row: row["unit_id"]):
        source = unit["province"]
        if unit.get("path") or source in origins or source in fronts: continue
        origins.add(source)
        distance, queue = {source: 0}, deque([source])
        while queue:
            p = queue.popleft()
            for n in graph.get(str(p), []):
                if n not in distance and controllers.get(n) in friendly and _passable(n, context):
                    distance[n] = distance[p] + 1; queue.append(n)
        destinations = [p for p, d in distance.items() if d > 1 and (p in fronts or controllers.get(p) in set(access_countries))]
        if not destinations: continue
        target = min(destinations, key=lambda p: (p not in fronts, distance[p], p))
        result.append((unit, target, distance[target], "friendly_front_reinforcement" if target in fronts else "allied_land_redeployment"))
        if len(result) >= limit: break
    return result


MILITARY_FIELDS = ("organisation", "strength_raw", "manpower", "needed_manpower",
                   "supply_ratio_raw", "last_combat_date")


def military_projection(tag, snapshots, divisions):
    """Validate and project the own-only save supplement; preserve unknowns."""
    supplement = snapshots["military"]
    control = snapshots["control"].get("state", snapshots["control"])
    if (supplement.get("country") != tag or supplement.get("date_raw") != control["date_raw"]
            or supplement.get("date") != snapshots.get("date")):
        raise ValueError("Military supplement does not match native country/date")
    saved = {row["id"]: row for row in supplement.get("divisions", [])}
    ids = {row["unit_id"] for row in divisions}
    if len(saved) != len(supplement.get("divisions", [])) or set(saved) - ids:
        raise ValueError("Military supplement contains ambiguous or foreign units")
    available = supplement.get("availability") == "available"
    combat_available = available and supplement.get("combat_observation_available") is True
    battles = copy.deepcopy(supplement.get("active_battles")) if combat_available else None
    if combat_available and (not isinstance(battles, list) or any(
            row.get("role") not in ("attacker", "defender") or not row.get("own_division_ids")
            or set(row["own_division_ids"]) - set(saved) for row in battles)):
        raise ValueError("Military battles contain foreign or unverified unit identities")
    previous = supplement.get("previous", {})
    if previous and (previous.get("country") != tag or type(previous.get("date_raw")) is not int
                     or previous["date_raw"] >= control["date_raw"]):
        raise ValueError("Military baseline must be earlier and own-country")
    prior = {row["id"]: row for row in previous.get("divisions", [])}
    prior_battles = previous.get("active_battles")
    prior_known = previous.get("combat_observation_available") is True and isinstance(prior_battles, list)
    units = []
    for native in divisions:
        uid = native["unit_id"]
        own = saved.get(uid) if available else None
        if own is not None and own.get("location") != native["province"]:
            raise ValueError("Military unit location does not match native identity")
        row = {"id": uid, "location": native["province"], "path": native.get("path", []),
               **{key: copy.deepcopy((own or {}).get(key)) for key in MILITARY_FIELDS}}
        current = [battle for battle in (battles or []) if uid in battle["own_division_ids"]]
        old = [battle for battle in (prior_battles or []) if uid in battle["own_division_ids"]]
        known = combat_available and own is not None
        row["combat_status"] = ("attacking" if any(b["role"] == "attacker" for b in current)
                                else "defending" if current else "no_active_battle" if known else "unknown")
        row["battle_ids"] = [b["battle_id"] for b in current] if known else None
        row["battle_ended_since_previous"] = (bool({b["battle_id"] for b in old} - {b["battle_id"] for b in current})
                                              if known and prior_known and uid in prior else None)
        before = prior.get(uid, {})
        row["changes_since_previous"] = {key: row[key] - before[key]
            if type(row[key]) in (int, float) and type(before.get(key)) in (int, float) else None
            for key in MILITARY_FIELDS if key != "last_combat_date"}
        units.append(row)
    return units, {"active_battles": battles, "combat_observation_available": combat_available,
                   "military_source": copy.deepcopy(supplement.get("source")),
                   "military_availability": supplement.get("availability", "unknown"),
                   "military_unavailable_reason": supplement.get("reason"),
                   "comparison_date_raw": previous.get("date_raw"),
                   "metric_units": "organisation/strength_raw/supply_ratio_raw are save-native raw values, not percentages; manpower is personnel; null means unknown"}


def build_observation(tag, snapshots, match_id, turn_id, source, state=None,
                      map_context=None, history=None, move_limit=2, review_options=(), review_default=None,
                      force_orders=False, full_stop_candidates=False, enable_management_actions=False, maneuver_review=False,
                      player_change_review=False, own_change_review=None):
    """Build bounded candidates without reading or changing the running game.

    `snapshots` contains control, divisions, air, navy, optional goals/diplomacy.
    Parsed ownership is usable only with an explicitly matching state_date_raw.
    All returned candidate actions are exact {id,type,args} choices, not schemas.
    """
    if type(move_limit) is not int or not 1 <= move_limit <= 24:
        raise ValueError("move candidate limit must be 1..24")
    if type(full_stop_candidates) is not bool:
        raise ValueError("full_stop_candidates must be boolean")
    if not isinstance(tag, str) or not re.fullmatch(r"[A-Z]{3}", tag):
        raise ValueError("Invalid country")
    control = snapshots.get("control", snapshots.get("status", {}))
    control = control.get("state", control)
    if control.get("paused") is not True or type(control.get("date_raw")) is not int:
        raise ValueError("Observation requires a frozen native date")
    if control.get("ai_enabled") is not False:
        raise ValueError("Native AI must be disabled before agent observation")
    if control.get("country", tag) != tag:
        raise ValueError("Control snapshot belongs to another country")
    if not isinstance(match_id, str) or not match_id or type(turn_id) is not int or turn_id < 1:
        raise ValueError("Invalid match/turn identity")
    recent = copy.deepcopy(history or [])
    check_history(recent, tag)
    divisions = _rows(snapshots, "divisions", tag)
    air = _rows(snapshots, "air", tag)
    navy = _rows(snapshots, "navy", tag)
    order_capability = snapshots.get("native_order_capabilities", {})
    orders_ready = (order_capability.get("operation") == "native_army_v1" and order_capability.get("ready") is True
                    and order_capability.get("division_stop") is True and order_capability.get("division_replace") is True)
    group_capability = order_capability.get("army_redeploy", {})
    groups_ready = orders_ready and group_capability.get("ready") is True and group_capability.get("kind") == GROUP_KIND and group_capability.get("maximum_units") == GROUP_LIMIT
    trade = trade_backend.for_block(snapshots.get('trade_native', {}))
    menu = {kind: [] for kind in FIELDS if kind != battle_stop.KIND and (kind not in justification.FIELDS or justification.BLOCK in snapshots) and (kind not in DIPLOMATIC_RELATION_ACTIONS or DIPLOMATIC_RELATION_ACTIONS[kind].BLOCK in snapshots) and (kind not in sea_air.FIELDS or sea_air.domain(kind)['block']in snapshots) and (kind not in diplomacy_actions.FIELDS or diplomacy_actions.enabled(snapshots.get('diplomacy_actions_native',{}),kind)) and (kind not in advisor.FIELDS or 'advisor_native' in snapshots) and (kind not in trade.FIELDS or trade.enabled(snapshots.get('trade_native', {}), kind)) and ((kind == GROUP_KIND and groups_ready) or (kind != GROUP_KIND and (orders_ready or kind not in {"division.stop", "division.replace", "division.transport"})))}
    if (order_capability.get("division_strategic_redeployment") is not True
            or order_capability.get("strategic_full_route_guard") is not True):
        menu.pop(STRATEGIC_KIND, None)

    if type(enable_management_actions) is not bool: raise ValueError("enable_management_actions must be boolean")
    if enable_management_actions:
        for module, block in snapshots.get("management_native", {}).items():
            if module not in MANAGEMENT_MODULES: raise ValueError("unknown management module")
            candidates = block.get("candidates", [])
            if not candidates: continue
            if not management_ready(module, block.get("capabilities")): raise ValueError("management backend is not live ready")
            raw = block.get("state", {})
            native = management_snapshot(module, raw)
            if native.get("country") != tag or native.get("date_raw") != control["date_raw"] or native.get("paused") is not True:
                raise ValueError("management snapshot belongs to another country/date")
            for candidate in candidates:
                if not isinstance(candidate, dict) or set(candidate) != {"id", "type", "args", "evidence"}: raise ValueError("management candidate needs native evidence")
                kind, args, evidence = candidate["type"], candidate["args"], candidate["evidence"]
                if kind not in MANAGEMENT_FIELDS or management_module(kind) != module: raise ValueError("wrong management candidate module")
                if evidence != {"country": tag, "date_raw": control["date_raw"], "guard_verified": True, "can_execute": True}: raise ValueError("management guard/CanExecute evidence is missing or stale")
                if not management_action_ready(kind, block["capabilities"]): raise ValueError("management action feature is not ready")
                management_payload(tag, kind, args, production_adapter=production_backend.for_state(native))
                if args["expected_date"] != control["date_raw"]: raise ValueError("stale management candidate date")
                from native_turn import NativeTurn
                NativeTurn.check_baseline({"id": candidate["id"], "kind": kind, **args}, native)
                if not isinstance(candidate["id"], str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", candidate["id"]): raise ValueError("invalid management action ID")
                menu.setdefault(kind, []).append(copy.deepcopy({k: candidate[k] for k in ("id", "type", "args")}))

    def offer(kind, **args):
        if (kind == "division.stop" and full_stop_candidates
                or len(menu[kind]) < (move_limit if kind == "division.move" else 2)):
            suffix = kind.replace(".", "_")
            menu[kind].append({"id": f"{turn_id}-{tag}-{suffix}-{len(menu[kind]) + 1}",
                               "type": kind, "args": args})

    fresh_state = state is not None and snapshots.get("state_date_raw") == control["date_raw"]
    own = (state or {}).get("countries", {}).get(tag, {}) if fresh_state else {}
    wars = []
    if fresh_state:
        from army_actions import own_wars
        wars = own_wars(own, tag)
        known = {row["enemy"] for row in wars}
        for relation in state.get("public_wars", []):
            pair = (relation["first"], relation["second"])
            if tag in pair:
                enemy = pair[1] if pair[0] == tag else pair[0]
                if enemy != tag and enemy not in known:
                    wars.append({"enemy": enemy, "since": relation.get("start_date")})
                    known.add(enemy)
    context = map_context or {}
    move_context = []
    if fresh_state and context.get("graph") and context.get("map"):
        from army_actions import _controller, _passable
        enemies = {war["enemy"] for war in wars}
        allowed = {tag} | enemies
        units = sorted(divisions, key=lambda row: row["unit_id"])
        if enemies:
            choices, distances = _war_move_choices(tag, units, state, context, enemies,
                                                  alternatives=move_limit > 2)

            def location(pid):
                sid = context["map"].get("provinces", {}).get(str(pid), {}).get("state")
                return {"province": pid, "state_id": sid,
                        "state_name": context.get("state_names", {}).get("STATE_" + str(sid)),
                        "controller": _controller(state, pid, context["map"]),
                        "own_land_steps_to_enemy": distances.get(pid)}

            if "military" in snapshots:
                choices = _balanced_war_choices(choices, tag, state, context, enemies, move_limit)
            for unit, target in choices[:move_limit]:
                origin = unit["province"]
                offer("division.move", unit_id=unit["unit_id"], source=origin, target=target)
                move_context.append({"action_id": menu["division.move"][-1]["id"],
                                     "source": location(origin), "target": location(target)})
        else:
            if move_limit > 2 and units:
                start = (turn_id - 1) * move_limit % len(units)
                units = units[start:] + units[:start]
            for unit in units:
                origin = unit["province"]
                if unit.get("path") or not _passable(origin, context):
                    continue
                targets = sorted(context["graph"].get(str(origin), []),
                                 key=lambda target: (_controller(state, target, context["map"]) == tag, target))
                for target in targets:
                    if target != origin and _passable(target, context) and _controller(state, target, context["map"]) in allowed:
                        offer("division.move", unit_id=unit["unit_id"], source=origin, target=target)
                        break
                if len(menu["division.move"]) >= move_limit:
                    break
    # New campaigns may expose every active cancellation; default retains the
    # historical two-stop menu. Replacements still require same-date legal land.
    route_context = snapshots.get("military", {}).get("supply_route_context", {})
    if route_context and (route_context.get("country") != tag or route_context.get("date_raw") != control["date_raw"]):
        raise ValueError("Route context does not match native country/date")
    access = route_context.get("military_access_countries", [])
    if orders_ready and fresh_state and context.get("graph") and context.get("map"):
        strategic = strategic_land_choices(tag, divisions, state, context, access, {war["enemy"] for war in wars}, max(1, move_limit // 3))
        if strategic:
            budget = min(len(strategic), move_limit)
            menu["division.move"] = menu["division.move"][:move_limit-budget]
            retained = {row["id"] for row in menu["division.move"]}
            move_context = [row for row in move_context if row["action_id"] in retained]
            for unit, target, steps, purpose in strategic:
                offer("division.move", unit_id=unit["unit_id"], source=unit["province"], target=target)
                move_context.append({"action_id": menu["division.move"][-1]["id"], "purpose": purpose,
                    "friendly_land_steps": steps, "source": {"province": unit["province"]},
                    "target": {"province": target, "controller": _controller(state, target, context["map"])}})
    for unit in sorted(divisions, key=lambda row: row["unit_id"]) if orders_ready else []:
        if not unit.get("path"): continue
        args = {"unit_id": unit["unit_id"], "source": unit["province"],
                "expected_path": list(unit["path"]), "expected_date": control["date_raw"]}
        offer("division.stop", **args)
        if fresh_state and context.get("graph") and context.get("map"):
            from army_actions import _controller, _passable
            allowed = {tag} | set(access) | {war["enemy"] for war in wars}
            for target in sorted(context["graph"].get(str(unit["province"]), [])):
                if (target != unit["province"] and target not in unit["path"] and _passable(target, context)
                        and _controller(state, target, context["map"]) in allowed):
                    offer("division.replace", **args, target=target)
                    break
    if orders_ready and order_capability.get("division_transport") is True and fresh_state and context.get("graph") and context.get("map"):
        # Port-to-port sea lift; inland units must first reach an owned port.
        from army_actions import _controller, _passable
        ports = sorted(route_context.get("own_ports", []), key=lambda row: (-row["level"], row["province"]))
        port_ids = {row["province"] for row in ports}
        for unit in sorted(divisions, key=lambda row: row["unit_id"]):
            origin = unit["province"]
            if unit.get("path") or origin not in port_ids or _controller(state, origin, context["map"]) != tag: continue
            reachable, queue = {origin}, deque([origin])
            while queue:
                p = queue.popleft()
                for n in context["graph"].get(str(p), []):
                    if n not in reachable and _controller(state, n, context["map"]) in {tag} | set(access) and _passable(n, context):
                        reachable.add(n); queue.append(n)
            for port in ports:
                target = port["province"]
                if target not in reachable and _controller(state, target, context["map"]) == tag:
                    offer("division.transport", unit_id=unit["unit_id"], source=origin, target=target,
                          expected_path=[], expected_date=control["date_raw"])
                    break
            if len(menu["division.transport"]) >= 2: break
    # Region reachability has not been proven for arbitrary target regions. Keep
    # existing assignments and offer only supported mission changes on them.
    for wing in sorted(air, key=lambda row: row["id"]):
        if not wing.get("region"):
            continue
        try:
            ground = sea_air.ground_command_baseline(snapshots.get(sea_air.AIR_TRANSFER_BLOCK, {}),
                                                    tag, control['date_raw'], wing['id'])
        except ValueError:
            continue
        offered_bits = sea_air.COMMON_AIR_MISSIONS if ground else (1, 2, 4)
        for bit in offered_bits:
            if wing["capability_mask"] & bit and not wing["current"] & bit:
                offer("air.mission", wing_id=wing["id"], expected_mask=wing["current"],
                      mission_bit=bit, enabled=True, **ground)
                break
    for fleet in sorted(navy, key=lambda row: row["id"]):
        if fleet.get("regions"):
            target = 1 if fleet["current"] != 1 else 2
            offer("navy.mission", task_force_id=fleet["id"],
                  expected_type=fleet["current"], mission_type=target)
    for recipient, relation in sorted(snapshots.get("diplomacy", {}).items()):
        if relation.get("at_war") or relation.get("actor_index") != control.get("country_index"):
            continue
        for goal in relation.get("goals", []):
            if (goal.get("available") and goal.get("actor_index") == control.get("country_index")
                    and goal.get("recipient_index") == relation.get("recipient_index")):
                offer("diplomacy.declare_war", recipient=recipient, goal_handle=goal["handle"])
    if orders_ready:
        # Legacy native_move intentionally retains its original fixed-registry
        # contract. New dynamic-registry armies use the fully guarded sidecar.
        by_id = {row["unit_id"]: row for row in divisions}
        retained = []
        for candidate in menu["division.move"]:
            unit = by_id[candidate["args"]["unit_id"]]
            handle = unit.get("handle")
            if handle is not None and int(handle, 16) & 0xffffffff != 51:
                converted = {"id": candidate["id"].replace("division_move", "division_replace"),
                    "type": "division.replace", "args": {**candidate["args"], "expected_path": list(unit.get("path", [])),
                                                         "expected_date": control["date_raw"]}}
                # Avoid colliding with independently offered active-order changes.
                converted["id"] += "-guarded"
                menu["division.replace"].append(converted)
                for row in move_context:
                    if row["action_id"] == candidate["id"]: row["action_id"] = converted["id"]
            else:
                retained.append(candidate)
        menu["division.move"] = retained
    if groups_ready and fresh_state and context.get("graph") and context.get("map"):
        # Inherit the existing front/strategic choice ordering and purpose. A
        # group cannot introduce a destination absent from legal single orders.
        from army_actions import _controller
        available = {candidate["id"]: candidate for kind in ("division.move", "division.replace") for candidate in menu[kind]}
        contexts = {row["action_id"]: row for row in move_context}
        ranked = [available[row["action_id"]] for row in move_context if row["action_id"] in available]
        ranked_ids = {row["id"] for row in ranked}
        ranked.extend(row for row in available.values() if row["id"] not in ranked_ids)
        known_org = {row["id"]: row.get("organisation") for row in snapshots.get("military", {}).get("divisions", [])}

        def organisation_rank(unit):
            org = known_org.get(unit["unit_id"])
            return (type(org) not in (int, float), -org if type(org) in (int, float) else 0, unit["unit_id"])

        def group_place(pid):
            sid = context["map"].get("provinces", {}).get(str(pid), {}).get("state")
            return {"province":pid, "state_id":sid, "state_name":context.get("state_names", {}).get("STATE_"+str(sid)),
                    "controller":_controller(state,pid,context["map"])}

        grouped = {}
        for unit in sorted(divisions, key=organisation_rank):
            grouped.setdefault((unit["province"], tuple(unit.get("path", []))), []).append(unit)
        offered = set()
        for candidate in ranked:
            origin, target = candidate["args"]["source"], candidate["args"]["target"]
            key = (origin, tuple(candidate["args"].get("expected_path", [])))
            if key in offered or target in key[1]: continue
            offered.add(key)
            members = grouped.get(key, [])
            if len(members)<2: continue
            # Small stacks split into two selectable readiness cohorts (11 -> 6+5).
            # Large stacks stay balanced and never exceed the explicit 12 cap.
            count = 2 if 4 <= len(members) <= GROUP_LIMIT else (len(members)+GROUP_LIMIT-1)//GROUP_LIMIT
            chunk_size = (len(members)+count-1)//count
            inherited = contexts.get(candidate["id"], {})
            purpose = inherited.get("purpose") or ("attack_confirmed_enemy" if _controller(state,target,context["map"]) in {war["enemy"] for war in wars} else "friendly_redeployment")
            for offset in range(0,len(members),chunk_size):
                roster=members[offset:offset+chunk_size]
                if len(roster)<2: continue
                if len(menu[GROUP_KIND])>=6: break
                i=len(menu[GROUP_KIND])+1
                action={"id":f"{turn_id}-{tag}-army_redeploy-{i}","type":GROUP_KIND,
                    "args":{"units":[{"unit_id":u["unit_id"],"source":origin,"expected_path":list(u.get("path",[]))} for u in roster],
                            "target":target,"expected_date":control["date_raw"]}}
                menu[GROUP_KIND].append(action)
                move_context.append({"action_id":action["id"],"source":group_place(origin),"target":group_place(target),
                    "purpose":purpose,"explicit_unit_ids":[u["unit_id"] for u in roster],
                    "member_selection":"known_organisation_descending_unknown_last"})
            if len(menu[GROUP_KIND])>=6: break
    politics = own.get("politics", {})
    data = {
        "schema_version": 1, "match_id": match_id, "turn_id": turn_id, "country": tag,
        "date": str(snapshots.get("date", control["date_raw"])), "date_raw": control["date_raw"],
        "execution_backend": "native", "source": source, "observation_mode": "native_country",
        "political_power": politics.get("political_power"), "government": politics.get("ruling_party"),
        "focus": own.get("focus", {}), "research": {"visible_slots": []},
        "military_production": [], "construction": [], "owned_states": [],
        "divisions": [{"id": row["unit_id"], "location": row["province"], "path": row.get("path", [])}
                      for row in divisions],
        "army": {"wars": wars, "division_count": len(divisions)},
        "diplomacy": {"wars": wars},
        "naval_air": {"air_wings": [{key: row[key] for key in ("id", "current", "capability_mask", "region")} for row in air],
                      "task_forces": [{key: row[key] for key in ("id", "current", "fleet_id", "regions")} for row in navy]},
        "action_options": menu, "recent_history": recent[-2:],
        "unavailable": {"economy": "Native economy commands are not exposed in this adapter",
                        "regions": "Arbitrary region reachability is not verified",
                        "ownership": None if fresh_state else "No same-date parsed ownership snapshot"},
    }
    if enable_management_actions:
        data['management_order_constraints'] = [copy.deepcopy(MANAGEMENT_ORDER_CONSTRAINT)]
        data['management_native'] = copy.deepcopy(snapshots.get('management_native', {}))
        if "construction" in data["management_native"]:
            from native_game import CONSTRUCTION_ORDER_CONSTRAINT
            data["management_order_constraints"].append(copy.deepcopy(CONSTRUCTION_ORDER_CONSTRAINT))
        if 'decisions' in data['management_native']:
            from native_game import DECISION_ORDER_CONSTRAINT
            data['management_order_constraints'].append(copy.deepcopy(DECISION_ORDER_CONSTRAINT))
        data['management_candidate_coverage'] = {name: copy.deepcopy(block.get('coverage')) for name, block in data['management_native'].items()}
        data['unavailable']['economy'] = 'Only native-built explicit proposal subset is selectable; inventories and static catalogs are queryable, not legal candidate sets'
    if orders_ready:
        data["army"]["native_order_capabilities"] = copy.deepcopy(order_capability)
    if 'diplomacy_native' in snapshots:
        from native_diplomacy_context import inbox
        block = snapshots['diplomacy_native']
        inbox(block, tag, data['date_raw'], control['country_index'])
        data['diplomacy_native'] = copy.deepcopy(block)
    if 'diplomacy_actions_native' in snapshots:
        block=snapshots['diplomacy_actions_native']
        diplomacy_actions.state(block,tag,data['date_raw'],control['country_index'])
        data['diplomacy_actions_native']=copy.deepcopy(block)
    if 'advisor_native' in snapshots:
        block = snapshots['advisor_native']
        advisor.state(block, tag, data['date_raw'], control['country_index'])
        data['advisor_native'] = copy.deepcopy(block)
    if 'trade_native' in snapshots:
        trade = trade_backend.for_block(snapshots['trade_native'])
        block = snapshots['trade_native']
        trade.state(block, tag, data['date_raw'], control['country_index'])
        data['trade_native'] = copy.deepcopy(block)
    for block_name in sea_air.BLOCKS:
        if block_name in snapshots:
            block=snapshots[block_name];sea_air.state(block['state'],tag,data['date_raw'])
            data[block_name]=copy.deepcopy(block)
    if justification.BLOCK in snapshots:
        block=snapshots[justification.BLOCK];justification.state(block,tag,data["date_raw"],control["country_index"]);data[justification.BLOCK]=copy.deepcopy(block)
    for cancellation in dict.fromkeys(DIPLOMATIC_RELATION_ACTIONS.values()):
        if cancellation.BLOCK in snapshots:
            block = snapshots[cancellation.BLOCK]
            data[cancellation.BLOCK] = cancellation.state(block, tag, data["date_raw"], control["country_index"])
    for d in template_edit.DOMAINS:
        if d.BLOCK in snapshots:
            block=snapshots[d.BLOCK];d.state(block,tag,data['date_raw']);data[d.BLOCK]=copy.deepcopy(block)
    if recruitment.BLOCK in snapshots:
        block=snapshots[recruitment.BLOCK];recruitment.state(block,tag,data["date_raw"]);data[recruitment.BLOCK]=copy.deepcopy(block)
    if logistics.BLOCK in snapshots:
        block=snapshots[logistics.BLOCK];logistics.state(block,tag,data["date_raw"]);data[logistics.BLOCK]=copy.deepcopy(block)
    if templates.BLOCK in snapshots:
        block=snapshots[templates.BLOCK];templates.state(block,tag,data["date_raw"]);data[templates.BLOCK]=copy.deepcopy(block)
    for d in army_ef.DOMAINS.values():
        if d['block']in snapshots:
            block=snapshots[d['block']];army_ef.state(next(iter(d['module'].FIELDS)),block,tag,data['date_raw']);data[d['block']]=copy.deepcopy(block)
    if 'army_tree_native' in snapshots:
        block=snapshots['army_tree_native']
        army_org.state(block['state'],tag,data['date_raw'])
        data['army_tree_native']=copy.deepcopy(block)
    if 'registered_army_native' in snapshots:
        block=snapshots['registered_army_native']
        army_org.state(block['state'],tag,data['date_raw'])
        data['registered_army_native']=copy.deepcopy(block)
    if 'organization_native' in snapshots:
        import native_organization_actions as organization
        block=snapshots['organization_native']
        organization.state(block['state'],tag,data['date_raw'])
        data['organization_native']=copy.deepcopy(block)
    if "military" in snapshots:
        data["divisions"], military = military_projection(tag, snapshots, divisions)
        data["army"].update(military)
        if "information_context" in snapshots["military"]:
            data["information_context"] = copy.deepcopy(snapshots["military"]["information_context"])
        from native_air_region_coverage import COLLECTION as AIR_REGION_COVERAGE
        coverage = (data.get('information_context') or {}).get(AIR_REGION_COVERAGE, [])
        if coverage:
            data['unavailable']['regions'] = 'Original reachability is limited to explicitly queried air wings'
        fc = snapshots["military"].get("force_context")
        if fc is not None:
            if fc.get("country") != tag or fc.get("date") != snapshots.get("date"):
                raise ValueError("Force context does not match native country/date")
            data["naval_air"]["force_context"] = copy.deepcopy(fc)
            if force_orders:
                from native_force_context import region_assignment_candidates
                suggested = region_assignment_candidates(fc, snapshots, context, enabled=True,
                                                          own_battles=data['army'].get('active_battles') or [], air_coverage=coverage)
                notes = {row['action_id']: row for row in suggested['context']}
                data['naval_air']['order_context'] = []
                for kind, choices in suggested['action_options'].items():
                    for candidate in choices:
                        offer(kind, **candidate['args'])
                        data['naval_air']['order_context'].append({**copy.deepcopy(notes[candidate['id']]),
                                                                  'action_id': menu[kind][-1]['id']})
        if route_context:
            data["army"]["supply_route_context"] = copy.deepcopy(route_context)

    if maneuver_review and fresh_state and context.get("map"):
        from maneuver_review import capture_places
        capture_places(data["army"], menu, data["divisions"], recent, state, context)
    if move_context:
        data["army"]["move_context"] = move_context
    if player_change_review:
        data[change_review.OFFER] = change_review.make_offer(
            data, snapshots.get("military", {}), state if fresh_state else {}, recent, ARMY_KINDS)
        if own_change_review is not None:
            if own_change_review.get("country") != tag:
                raise ValueError("change review outcome belongs to another country")
            data[change_review.OUTCOME] = copy.deepcopy(own_change_review)
    if review_options:
        data["review_options_hours"] = list(review_options)
    if review_default is not None:
        if type(review_default) is not int or review_default not in review_options:
            raise ValueError("Default review must be one of the published choices")
        data["review_default_hours"] = review_default
    data["state_fingerprint"] = _digest({key: data[key] for key in ("date_raw", "divisions", "naval_air", "action_options")})
    data["observation_id"] = _digest(data)
    return data


def validate_request(request, observed):
    """Only exact published candidates can reach the native executor."""
    required = set(IDENTITY) | {"actions", "reason"}
    if not isinstance(request, dict) or set(request) - {"review_after_hours", change_review.FIELD, change_review.POLICY} != required:
        raise ValueError("Request requires exactly identity, actions and reason")
    if "review_after_hours" in request and (type(request["review_after_hours"]) is not int
            or request["review_after_hours"] not in observed.get("review_options_hours", [])):
        raise ValueError("Review time must be one of the published choices")
    for key in IDENTITY:
        if type(request.get(key)) is not type(observed[key]) or request[key] != observed[key]:
            raise ValueError("Request does not match observation: " + key)
    if observed.get("execution_backend") != "native":
        raise ValueError("Expected native observation")
    candidate = dict(observed); claimed = candidate.pop("observation_id")
    if _digest(candidate) != claimed:
        raise ValueError("Observation content changed after identity was frozen")
    change_review.review_policy(request, observed)
    if change_review.FIELD in request:
        change_review.seal(request, observed)
    actions = request["actions"]
    if not isinstance(actions, list) or len(actions) > 6 or not isinstance(request["reason"], str):
        raise ValueError("Request permits a reason and zero to six actions")
    guards, identifiers = set(), set()
    for action in actions:
        if not isinstance(action, dict) or set(action) != {"id", "type", "args"}:
            raise ValueError("Action requires exactly id, type and args")
        kind = action["type"]
        if (not isinstance(kind, str) or kind not in {**FIELDS, **MANAGEMENT_FIELDS}
                or not (battle_stop.is_bound(action, observed) if kind == battle_stop.KIND else
                        _digest(action) in {_digest(row) for row in observed["action_options"].get(kind, [])})):
            raise ValueError("Action is not an exact observed native candidate")
        args = action["args"]
        identity = args.get("unit_id", args.get("wing_id", args.get("task_force_id", args.get("recipient"))))
        affected = [("division.order", row["unit_id"]) for row in action_units({"kind":kind, **args})] if kind in ARMY_KINDS else [(kind,identity)]
        if kind in MANAGEMENT_FIELDS: affected = management_resources(kind, args)
        if kind in diplomacy_actions.FIELDS: affected=diplomacy_actions.resources(kind,args)
        if kind in trade.FIELDS: affected = trade.resources(kind, args)
        if kind in sea_air.FIELDS:affected=sea_air.resources(kind,args)
        if kind in justification.FIELDS:affected=justification.resources(kind,args)
        if kind in DIPLOMATIC_RELATION_ACTIONS:affected=DIPLOMATIC_RELATION_ACTIONS[kind].resources(kind,args)
        if kind in template_edit.FIELDS:affected=template_edit.resources(kind,args)
        if kind in templates.FIELDS:affected=templates.resources(kind,args)
        if kind in recruitment.FIELDS:affected=recruitment.resources(kind,args)
        if kind in logistics.FIELDS:affected=logistics.resources(kind,args)
        if kind in army_ef.FIELDS:affected=army_ef.resources(kind,args)
        if kind in army_tree.FIELDS:affected=army_tree.resources(kind,args)
        if kind in army_org.FIELDS:
            affected=army_org.resources(kind,args)
        if kind == 'army.create':
            from native_organization_actions import resources
            affected=resources(args)
        if kind in sea_air.GROUND_COMMANDS and (observed.get("proposal_revision") or sea_air.GROUND_BASELINE in args):
            affected = [("air.command", args["wing_id"])]
        elif kind.startswith("navy.") and kind not in sea_air.FIELDS and observed.get("proposal_revision"):
            affected = [("navy.command", args["task_force_id"])]
            if kind == "navy.regions":
                fleets = observed.get("proposal_revision", {}).get("navy_parent_fleet_by_task_force", {})
                fleet_id = fleets.get(str(args["task_force_id"]))
                if fleet_id is not None:
                    affected.append(("navy.parent_fleet.regions", fleet_id))
        affected=[justification.normalize_resource(r)for r in affected]
        if action["id"] in identifiers or any(guard in guards for guard in affected) or len(set(affected)) != len(affected):
            raise ValueError("Duplicate action or guarded native field")
        guards.update(affected); identifiers.add(action["id"])
    validate_management_order([action["type"] for action in actions])
    sea_air.validate_navy_mutation_batch(action["type"] for action in actions)
    sea_air.validate_air_training_batch(action["type"] for action in actions)
    sea_air.validate_construction_queue_batch(action["type"] for action in actions)
    sea_air.validate_army_inventory_batch(action["type"] for action in actions)
    sea_air.validate_production_inventory_batch(action["type"] for action in actions)
    sea_air.validate_scientist_focus_batch(action["type"] for action in actions)
    return actions


def merge_proposal_candidates(observed, proposal_record):
    """Append only actually built candidates and freeze a new observation identity.

    The original menu remains intact. A candidate build is a non-posted receipt,
    not permission to bypass the normal exact-candidate seal or NativeTurn checks.
    """
    if not isinstance(observed, dict) or observed.get("execution_backend") != "native":
        raise ValueError("proposal candidates require a native observation")
    trade = trade_backend.for_block(observed.get('trade_native', {}))
    base = copy.deepcopy(observed)
    claimed = base.pop("observation_id", None)
    if not isinstance(claimed, str) or _digest(base) != claimed:
        raise ValueError("proposal candidates require an intact frozen base observation")
    if (not isinstance(proposal_record, dict) or proposal_record.get("schema") != "iron.native-proposals.v1"
            or proposal_record.get("status") not in {"built", "rejected"}):
        raise ValueError("proposal build record is incomplete")
    tag = observed["country"]
    date_raw = observed["date_raw"]
    expected_identity = {key: observed[key] for key in ("match_id", "turn_id", "country", "date", "observation_id")}
    if proposal_record.get("base_identity") != expected_identity or proposal_record.get("country") != tag:
        raise ValueError("proposal build record belongs to another frozen observation")
    built = []
    for row in proposal_record.get("results", []):
        if row.get("status") != "built":
            continue
        candidate = row.get("candidate")
        receipt = row.get("build_receipt")
        if (not isinstance(candidate, dict) or set(candidate) != {"id", "type", "args"}
                or not isinstance(receipt, dict) or (not army_receipts.build_ready(receipt,candidate.get("type"),candidate.get("args",{}),units=(proposal_record.get("native_snapshot") or {}).get("divisions",{}).get("units")) if candidate.get("type") in army_receipts.KINDS else not justification.build_ready(receipt,candidate.get("args",{}),country=tag,kind=candidate.get("type")) if candidate.get("type") in justification.FIELDS else not DIPLOMATIC_RELATION_ACTIONS[candidate["type"]].build_ready(receipt,candidate.get("args",{}),country=tag) if candidate.get("type") in DIPLOMATIC_RELATION_ACTIONS else not diplomacy_actions.build_ready(receipt,candidate.get("args",{}),country=tag) if candidate.get("type") in diplomacy_actions.FIELDS else not template_edit.build_ready(receipt,candidate.get("type"),candidate.get("args",{})) if candidate.get("type") in template_edit.FIELDS else not logistics.build_ready(receipt,candidate.get("type"),candidate.get("args",{})) if candidate.get("type") in logistics.FIELDS else not recruitment.build_ready(receipt,candidate.get("type"),candidate.get("args",{})) if candidate.get("type") in recruitment.FIELDS else not templates.build_ready(receipt,candidate.get("type"),candidate.get("args",{})) if candidate.get("type") in templates.FIELDS else not army_ef.build_ready(receipt,candidate.get("type"),candidate.get("args",{})) if candidate.get("type")in army_ef.QUALIFIED_FIELDS else not BILATERAL_ACTIONS[candidate["type"]].matches_receipt(candidate["type"], candidate["args"], receipt, posted=False) if candidate.get("type") in BILATERAL_ACTIONS else receipt.get("constructed_verified") is not True)
                or (False if candidate.get("type") in army_receipts.KINDS or candidate.get("type") in DIPLOMATIC_RELATION_ACTIONS else not diplomacy_actions.build_ready(receipt,candidate.get("args",{}),country=tag) if candidate.get("type") in diplomacy_actions.FIELDS else not advisor.build_ready(receipt, candidate.get("args", {}), country=tag) if candidate.get("type") in advisor.FIELDS else not trade.build_ready(receipt, candidate.get("args", {})) if candidate.get("type") in trade.FIELDS else receipt.get("can_execute") is not True) or (receipt.get("post_attempted") if candidate.get("type") in DIPLOMATIC_RELATION_ACTIONS else receipt.get("posted")) is not False):
            raise ValueError("proposal record contains a build without a verified non-posted receipt")
        built.append(candidate)
    accepted = proposal_record.get("accepted_candidates", [])
    if accepted != built:
        raise ValueError("accepted candidates do not match verified build receipts")
    record_id = proposal_record.get("record_id", proposal_record.get("country"))
    current_id = observed.get("proposal_revision", {}).get("proposal_record")
    if current_id == record_id and observed.get("proposal_revision", {}).get("base_observation_id") == claimed:
        return copy.deepcopy(observed)

    from native_turn import NativeTurn
    native_snapshot = proposal_record.get("native_snapshot") or {}
    native_region_ids = set(proposal_record.get("native_region_ids", []))
    for candidate in built:
        kind, args = candidate["type"], candidate["args"]
        if kind == battle_stop.KIND or kind not in {**FIELDS, **MANAGEMENT_FIELDS}:
            raise ValueError("proposal build returned an unsupported action type")
        if not isinstance(candidate["id"], str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", candidate["id"]):
            raise ValueError("proposal candidate has an invalid action ID")
        expected_fields = (set(MANAGEMENT_FIELDS[kind]) if kind in MANAGEMENT_FIELDS else set(FIELDS[kind]))
        transfer_block = native_snapshot.get(sea_air.AIR_TRANSFER_BLOCK, {})
        if kind in sea_air.GROUND_COMMANDS and transfer_block.get(sea_air.GROUND_VERSION) == 1:
            expected_fields.add(sea_air.GROUND_BASELINE)
        if not isinstance(args, dict) or set(args) != expected_fields:
            raise ValueError("proposal candidate fields do not match the native action contract")
        sealed_action = {"id": candidate["id"], "kind": kind, **args}
        shape = {"schema": SCHEMA, "label": "proposal-candidate-check", "step_hours": 1,
                 "disable_ai": True,
                 "countries": [{"tag": tag, "actions": [sealed_action]}, {"tag": "ZZZ", "actions": []}]}
        if kind in MANAGEMENT_FIELDS:
            shape["enable_management_actions"] = True
        if kind in sea_air.FIELDS:shape[sea_air.domain(kind)['flag']]=True
        if kind in justification.FIELDS:shape[justification.FLAG]=True
        if kind in DIPLOMATIC_RELATION_ACTIONS:shape[DIPLOMATIC_RELATION_ACTIONS[kind].FLAG]=True
        if kind in template_edit.FIELDS:shape[template_edit.domain(kind)['flag']]=True
        if kind in templates.FIELDS:shape[templates.FLAG]=True
        if kind in recruitment.FIELDS:shape[recruitment.FLAG]=True
        if kind in logistics.FIELDS:shape[logistics.FLAG]=True
        if kind in army_ef.FIELDS:shape[army_ef.domain(kind)['flag']]=True
        if kind in army_tree.FIELDS:shape['native_army_tree']=True
        if kind in diplomacy_actions.FIELDS: shape[diplomacy_actions.FLAGS[kind]]=True
        if kind in advisor.FIELDS: shape['native_advisors'] = True
        if kind in trade.FIELDS: shape.update(trade_backend.plan_flags(observed['trade_native'], [kind]))
        if kind in production_backend.legacy.FIELDS and production_backend.for_raw(observed.get("management_native",{}).get("production_lifecycle",{}).get("state",{})) is production_backend.extended:shape[production_backend.FLAG]=True
        if kind in active_naval.FIELDS:shape[active_naval.FLAG]=True
        validate_plan(shape)
        if candidate["id"] in {row["id"] for rows in observed["action_options"].values() for row in rows}:
            raise ValueError("proposal candidate ID collides with an existing frozen choice")
        if kind in MANAGEMENT_FIELDS:
            if args.get("expected_date") != date_raw:
                raise ValueError("management proposal candidate date is stale")
            module = management_module(kind)
            block = observed.get("management_native", {}).get(module, {})
            state_raw = block.get("state", {})
            state = management_snapshot(module, state_raw)
            if (state.get("country") != tag or state.get("date_raw") != date_raw or state.get("paused") is not True
                    or not management_action_ready(kind, block.get("capabilities"))):
                raise ValueError("management proposal candidate lacks matching native state/capability")
            management_payload(tag, kind, args, build=True, production_adapter=production_backend.for_state(state))
            NativeTurn.check_baseline({"id": candidate["id"], "kind": kind, **args}, state)
        elif kind in diplomacy_actions.FIELDS:
            block=observed.get('diplomacy_actions_native',{})
            if block!=native_snapshot.get('diplomacy_actions_native'):raise ValueError('diplomacy candidate lacks frozen state')
            matching=[r for r in proposal_record['results'] if r.get('candidate')==candidate]
            if len(matching)!=1:raise ValueError('diplomacy proposal record missing or ambiguous')
            extra=matching[0].get('sender_target_baseline')
            if extra is not None:
                if kind!=diplomacy_actions.SEND:raise ValueError('only send can supplement an external target')
                block=diplomacy_actions.extend_sender_target(block,args['recipient'],extra)
            control=native_snapshot['control'].get('state',native_snapshot['control'])
            target={k:args[k] for k in diplomacy_actions.PROPOSALS[kind]}
            if diplomacy_actions.bind(kind,target,block,country=tag,date_raw=date_raw,own_index=control['country_index'])!=args:raise ValueError('diplomacy candidate differs from frozen pending/pair')
        elif kind in advisor.FIELDS:
            block = observed.get('advisor_native', {})
            if block != native_snapshot.get('advisor_native'): raise ValueError('advisor proposal lacks its frozen capability/state')
            control = native_snapshot['control'].get('state', native_snapshot['control'])
            current = advisor.state(block, tag, date_raw, control['country_index'])
            advisor.baseline_state(kind, args, current)
            matching = [r for r in proposal_record['results'] if r.get('candidate') == candidate]
            if len(matching) != 1: raise ValueError('advisor quote record missing or ambiguous')
            advisor.baseline(kind, args, matching[0]['quote_receipt'], country=tag)
        elif kind in trade.FIELDS:
            block = observed.get('trade_native', {})
            if block != native_snapshot.get('trade_native') or not trade.enabled(block, kind):
                raise ValueError('trade proposal lacks frozen native capability/state')
            control = native_snapshot['control'].get('state', native_snapshot['control'])
            trade.baseline(kind, args, trade.state(block, tag, date_raw, control['country_index']))
        elif kind in sea_air.FIELDS:
            block_name=sea_air.domain(kind)['block'];block=observed.get(block_name,{})
            if block!=native_snapshot.get(block_name)or not sea_air.ready(block.get('capabilities'),kind):raise ValueError('sea/air candidate lacks frozen state')
            sea_air.baseline(kind,args,sea_air.state(block['state'],tag,date_raw))
            if kind in sea_air.SUPPLY_SETTINGS:
                proposed = {key: args[key] for key in sea_air.PROPOSALS[kind]}
                if sea_air.bind(kind, proposed, block, tag, date_raw) != {key: args[key] for key in sea_air.FIELDS[kind]}:
                    raise ValueError('supply target differs from frozen own node inventory')
            if kind==sea_air.HOME and sea_air.home.bind({k:args[k]for k in sea_air.home.PROPOSAL},block,tag,date_raw)!={k:args[k]for k in sea_air.FIELDS[kind]}:raise ValueError('home target differs from frozen controlled port catalog')
            if kind==sea_air.TRANSFER and sea_air.transfer.bind({k:args[k]for k in sea_air.transfer.PROPOSAL},block,tag,date_raw)!={k:args[k]for k in sea_air.FIELDS[kind]}:raise ValueError('transfer target differs from frozen own base catalog')
            if kind in sea_air.LIFECYCLE and args['private_evidence']!=block.get('private_evidence'):raise ValueError('sea/air private evidence differs from capture')
            if kind in (sea_air.DEPLOY,sea_air.transfer_cancel.KIND) or kind in sea_air.attachment.FIELDS:
                target={key:args[key] for key in sea_air.PROPOSALS[kind]}
                if sea_air.bind(kind,target,block,tag,date_raw)!={key:args[key] for key in sea_air.FIELDS[kind]}:
                    raise ValueError('air inventory or target differs from capture')
        elif kind in justification.FIELDS:
            block=observed.get(justification.BLOCK,{})
            if block!=native_snapshot.get(justification.BLOCK):raise ValueError("justification candidate lacks captured own baseline")
            matches=[r for r in proposal_record['results']if r.get('candidate')==candidate]
            if len(matches)!=1:raise ValueError("justification proposal record missing or ambiguous")
            block=justification.revise_result(block,matches[0],args['recipient'])
            target={k:args[k]for k in justification.PROPOSALS[kind]}
            if justification.bind(kind,target,block,country=tag,date_raw=date_raw,own_index=block['country_index'])!=args:raise ValueError("justification candidate guards differ")
        elif cancellation := DIPLOMATIC_RELATION_ACTIONS.get(kind):
            block = observed.get(cancellation.BLOCK, {})
            if block != native_snapshot.get(cancellation.BLOCK):
                raise ValueError("military access candidate lacks frozen state")
            matching = [record for record in proposal_record['results'] if record.get('candidate') == candidate]
            if len(matching) != 1:
                raise ValueError("military access candidate lacks build record")
            extra = matching[0].get('renounce_target_baseline')
            if cancellation is access_revoke and extra is not None:
                block = access_revoke.extend_target(block, args['recipient'], extra)
            target = {key: args[key] for key in cancellation.PROPOSALS[kind]}
            if cancellation.bind(kind, target, block, country=tag, date_raw=date_raw, own_index=block["country_index"]) != args:
                raise ValueError("military access candidate guards differ")
        elif kind in template_edit.FIELDS:
            block=observed.get(template_edit.domain(kind)['block'],{})
            if block!=native_snapshot.get(template_edit.domain(kind)['block']) or not template_edit.enabled(block):raise ValueError("template candidate lacks explicit frozen own state")
            template_edit.baseline(kind,args,template_edit.state(block,tag,date_raw))
            matches=[r for r in proposal_record["results"] if r.get("candidate")==candidate]
            if len(matches)!=1 or matches[0].get("quote_receipt")!=args["quote"]:raise ValueError("template quote source differs from build record")
            if kind in template_edit.in_use.FIELDS and matches[0].get('catalog_receipt')!=args['catalog']:raise ValueError('Template catalog source differs from normal read receipt')
        elif kind in templates.FIELDS:
            block=observed.get(templates.BLOCK,{})
            if block!=native_snapshot.get(templates.BLOCK) or not templates.enabled(block):raise ValueError("template candidate lacks explicit frozen own state")
            templates.baseline(kind,args,templates.state(block,tag,date_raw))
            matches=[r for r in proposal_record["results"] if r.get("candidate")==candidate]
            if len(matches)!=1 or matches[0].get("quote_receipt")!=args["quote"]:raise ValueError("template quote source differs from build record")
        elif kind in recruitment.FIELDS:
            block=observed.get(recruitment.BLOCK,{})
            if block!=native_snapshot.get(recruitment.BLOCK) or not recruitment.enabled(block):raise ValueError("recruitment candidate lacks explicit frozen own state")
            recruitment.baseline(kind,args,recruitment.state(block,tag,date_raw))
            matches=[r for r in proposal_record["results"] if r.get("candidate")==candidate]
            if len(matches)!=1 or matches[0].get("quote_receipt")!=args["quote"]:raise ValueError("recruitment quote source differs from build record")
        elif kind in logistics.FIELDS:
            block=observed.get(logistics.BLOCK,{})
            if block!=native_snapshot.get(logistics.BLOCK) or not logistics.enabled(block):raise ValueError("logistics candidate lacks explicit frozen own state")
            logistics.baseline(kind,args,logistics.state(block,tag,date_raw))
            matches=[r for r in proposal_record["results"] if r.get("candidate")==candidate]
            if len(matches)!=1 or matches[0].get("quote_receipt")!=args["quote"]:raise ValueError("logistics quote source differs from build record")
        elif kind in army_ef.FIELDS:
            d=army_ef.domain(kind);block=observed.get(d['block'],{})
            if block!=native_snapshot.get(d['block']) or not army_ef.ready(block.get('capabilities'),kind):raise ValueError('army E/F candidate lacks frozen native state')
            army_ef.baseline(kind,args,army_ef.state(kind,block,tag,date_raw))
            if kind == army_ef.ability.KIND:
                matches=[r for r in proposal_record['results'] if r.get('candidate')==candidate]
                if len(matches)!=1 or matches[0].get('quote_receipt')!=args['quote']:
                    raise ValueError('army ability quote source differs from the original build record')
                block={**block,'quote':args['quote']}
            if d['module'] in (army_ef.paradrop, army_ef.template_assignment, army_ef.amphibious, army_ef.fallback, army_ef.ability):
                selected = {key: args[key] for key in army_ef.PROPOSALS[kind]}
                if army_ef.bind(kind,selected,block,tag,date_raw) != args:
                    raise ValueError('selected army action differs from the sealed observation')
        elif kind in army_tree.FIELDS:
            block=observed.get('army_tree_native',{})
            if block!=native_snapshot.get('army_tree_native') or not army_tree.ready(block.get('capabilities')):raise ValueError('ArmyGroup candidate lacks frozen native state')
            army_tree.baseline(kind,args,army_org.state(block['state'],tag,date_raw))
        elif kind in army_org.FIELDS:
            block=observed.get('registered_army_native',{})
            if block!=native_snapshot.get('registered_army_native') or not army_org.enabled(block,kind):
                raise ValueError('registered army proposal lacks frozen native capability/state')
            army_org.baseline(kind,args,army_org.state(block['state'],tag,date_raw))
        elif kind == 'army.create':
            import native_organization_actions as organization
            block=observed.get('organization_native',{})
            if block!=native_snapshot.get('organization_native') or not organization.ready(block.get('capabilities')):
                raise ValueError('army proposal lacks its frozen native organization capability/state')
            state=organization.state(block.get('state'),tag,date_raw)
            organization.baseline(args,state)
        else:
            if kind in ARMY_KINDS - {"division.move", GROUP_KIND} and args.get("expected_date") != date_raw:
                raise ValueError("army proposal candidate date is stale")
            if kind == "division.move" and args["unit_id"] not in {row["id"] for row in observed.get("divisions", [])}:
                raise ValueError("movement proposal does not name an observed owned division")
            if kind in ARMY_KINDS - {"division.move", GROUP_KIND}:
                selected = [row for row in observed.get("divisions", []) if row.get("id") == args["unit_id"]]
                if len(selected) != 1:
                    raise ValueError("army proposal division is absent or ambiguous")
                unit = selected[0]
                if unit["location"] != args["source"] or list(unit.get("path", [])) != args["expected_path"]:
                    raise ValueError("army proposal identity does not match the frozen unit location/path")
            if kind in {"air.mission", "air.region", "navy.mission", "navy.regions"}:
                domain = "air" if kind.startswith("air.") else "navy"
                raw = native_snapshot.get(domain, {})
                if raw.get("country", tag) != tag or not isinstance(raw.get("units"), list):
                    raise ValueError("force proposal lacks its matching native own-country snapshot")
                identity_key = "wing_id" if domain == "air" else "task_force_id"
                selected = [row for row in raw["units"] if row.get("id") == args.get(identity_key)]
                if len(selected) != 1:
                    raise ValueError("force proposal unit is absent or ambiguous in its native snapshot")
                if kind in sea_air.GROUND_COMMANDS:
                    ground = sea_air.ground_command_baseline(transfer_block, tag, date_raw, args['wing_id'])
                    if ground and ground[sea_air.GROUND_BASELINE] != args[sea_air.GROUND_BASELINE]:
                        raise ValueError('air proposal current base differs from its frozen own wing')
                NativeTurn.check_baseline({"id": candidate["id"], "kind": kind, **args}, selected[0])
                if kind == "air.region" and args["target_region"] not in native_region_ids:
                    raise ValueError("air proposal target is absent from its recorded native region index")
                if kind == "navy.regions":
                    if set(args["target_regions"]) - native_region_ids:
                        raise ValueError("naval target region is absent from its recorded native region index")
                    fleet_id = selected[0].get("fleet_id")
                    siblings = [row for row in raw["units"] if row.get("fleet_id") == fleet_id]
                    if not siblings or any(list(row.get("regions", [])) != args["expected_regions"] for row in siblings):
                        raise ValueError("naval parent-fleet sibling baseline is missing or inconsistent")

    result = copy.deepcopy(observed)
    for candidate in built:
        result["action_options"].setdefault(candidate["type"], []).append(copy.deepcopy(candidate))
        if candidate['type']in justification.FIELDS:
            matches=[r for r in proposal_record['results']if r.get('candidate')==candidate]
            result[justification.BLOCK]=justification.revise_result(result[justification.BLOCK],matches[0],candidate['args']['recipient'])
        if candidate['type'] in access_revoke.FIELDS:
            matching=[r for r in proposal_record['results'] if r.get('candidate')==candidate]
            extra=matching[0].get('renounce_target_baseline')
            if extra is not None:
                result[access_revoke.BLOCK]=access_revoke.extend_target(result[access_revoke.BLOCK],candidate['args']['recipient'],extra)
        if candidate['type']==diplomacy_actions.SEND:
            matching=[r for r in proposal_record['results'] if r.get('candidate')==candidate]
            extra=matching[0].get('sender_target_baseline')
            if extra is not None:
                result['diplomacy_actions_native']=diplomacy_actions.extend_sender_target(
                    result['diplomacy_actions_native'],candidate['args']['recipient'],extra)
    if any(candidate["type"] in {"construction.priority", "construction.remove", "construction.enqueue_state"}
           for candidate in built):
        from native_game import CONSTRUCTION_ORDER_CONSTRAINT
        constraints = result.setdefault("management_order_constraints", [copy.deepcopy(MANAGEMENT_ORDER_CONSTRAINT)])
        if CONSTRUCTION_ORDER_CONSTRAINT not in constraints:
            constraints.append(copy.deepcopy(CONSTRUCTION_ORDER_CONSTRAINT))
    if any(candidate['type'] == 'decision.select' for candidate in built):
        from native_game import DECISION_ORDER_CONSTRAINT
        constraints = result.setdefault('management_order_constraints', [copy.deepcopy(MANAGEMENT_ORDER_CONSTRAINT)])
        if DECISION_ORDER_CONSTRAINT not in constraints:
            constraints.append(copy.deepcopy(DECISION_ORDER_CONSTRAINT))
    result["proposal_revision"] = {"schema": "iron.proposed-observation.v1",
                                   "base_observation_id": claimed,
                                   "proposal_record": record_id,
                                   "added_candidate_ids": [candidate["id"] for candidate in built],
                                   "navy_parent_fleet_by_task_force": {
                                       str(row["id"]): row["fleet_id"]
                                       for row in native_snapshot.get("navy", {}).get("units", [])
                                       if type(row.get("fleet_id")) is int}}
    result["state_fingerprint"] = _digest({key: result[key] for key in ("date_raw", "divisions", "naval_air", "action_options")})
    result.pop("observation_id", None)
    result["observation_id"] = _digest(result)
    return result


def to_native_plan(requests, observations, *, step_hours=24, label="native-model-turn", save_basename=None, shared_players=None):
    """Translate validated sealed requests; ordering follows observations."""
    if set(requests) != set(observations):
        raise ValueError("Requests and observations must cover the same countries")
    identities = {(value["match_id"], value["turn_id"], value["date_raw"]) for value in observations.values()}
    if len(identities) != 1:
        raise ValueError("Countries do not share a frozen native turn")
    countries = []
    review_options = next(iter(observations.values())).get("review_options_hours", [])
    if any(row.get("review_options_hours", []) != review_options for row in observations.values()):
        raise ValueError("Countries must share the same review window")
    if review_options and max(review_options) != step_hours:
        raise ValueError("Review window does not match the announced time budget")
    for tag, observed in observations.items():
        if observed["country"] != tag:
            raise ValueError("Observation key does not match country")
        actions = validate_request(requests[tag], observed)
        if shared_players is None and requests[tag].get(change_review.POLICY, "timed") != "timed":
            raise ValueError("an untimed review needs the private clock")
        countries.append({"tag": tag, "actions": [{"id": row["id"], "kind": row["type"], **row["args"]} for row in actions]})
    if review_options:
        defaults = {row.get("review_default_hours", review_options[0]) for row in observations.values()}
        if len(defaults) != 1 or next(iter(defaults)) not in review_options:
            raise ValueError("Countries must share a valid default review window")
        default = next(iter(defaults))
        step_hours = min(request.get("review_after_hours", default) for request in requests.values())
    if shared_players is not None:
        if not set(observations) <= set(shared_players):
            raise ValueError("A private decision must be from a participant")
        by_tag = {row["tag"]: row for row in countries}
        countries = [by_tag.get(tag, {"tag": tag, "actions": []}) for tag in shared_players]
    plan = {"schema": SCHEMA, "label": label, "step_hours": step_hours, "disable_ai": True, "countries": countries}
    conditions = {tag: change_review.seal(requests[tag], observed)
                  for tag, observed in observations.items() if change_review.FIELD in requests[tag]}
    if conditions:
        plan[change_review.PLAN] = conditions
    if save_basename is not None:
        plan["save_basename"] = save_basename
    if any(action["kind"] in MANAGEMENT_FIELDS for country in countries for action in country["actions"]): plan["enable_management_actions"] = True
    production_backends={production_backend.for_raw(observations[c['tag']].get('management_native',{}).get('production_lifecycle',{}).get('state',{})).OPERATION
        for c in countries if any(a['kind']in production_backend.legacy.FIELDS for a in c['actions'])}
    if len(production_backends)>1:raise ValueError('one sealed turn cannot mix legacy8 and extended17 production actions')
    if production_backend.extended.OPERATION in production_backends:plan[production_backend.FLAG]=True
    if any(a['kind']in active_naval.FIELDS for c in countries for a in c['actions']):plan[active_naval.FLAG]=True
    for country in countries:
        for action in country['actions']:
            if action['kind'] in diplomacy_actions.FIELDS: plan[diplomacy_actions.FLAGS[action['kind']]]=True
    if any(action['kind'] in advisor.FIELDS for country in countries for action in country['actions']): plan['native_advisors'] = True
    trade_blocks = [observations[c['tag']]['trade_native'] for c in countries
                    if any(a['kind'] in trade.FIELDS for a in c['actions'])]
    if trade_blocks:
        backends = {trade_backend.for_block(block).OPERATION for block in trade_blocks}
        if len(backends) != 1: raise ValueError('cannot mix trade backends within one sealed plan')
        plan.update(trade_backend.plan_flags(trade_blocks[0], [a['kind'] for c in countries for a in c['actions']]))
    for d in sea_air.DOMAINS.values():
        if any(action['kind']in d['features']for country in countries for action in country['actions']):plan[d['flag']]=True
    for country in countries:
        for action in country['actions']:
            if action['kind']in justification.FIELDS:plan[justification.FLAG]=True
            if action['kind'] in DIPLOMATIC_RELATION_ACTIONS:plan[DIPLOMATIC_RELATION_ACTIONS[action['kind']].FLAG]=True
            if action['kind']in template_edit.FIELDS:plan[template_edit.domain(action['kind'])['flag']]=True
            if action['kind']in templates.FIELDS:plan[templates.FLAG]=True
            if action['kind']in recruitment.FIELDS:plan[recruitment.FLAG]=True
            if action['kind']in logistics.FIELDS:plan[logistics.FLAG]=True
            if action['kind']in army_ef.FIELDS:plan[army_ef.domain(action['kind'])['flag']]=True
    if any(action['kind'] in army_tree.FIELDS for country in countries for action in country['actions']):plan['native_army_tree']=True
    return validate_plan(plan)
