"""Turn player-directed targets into native-built, non-posted candidates.

The model supplies intent and targets only. This module binds them to a frozen
own-country observation, fills current-state guards, and records each build.
No method in this module posts a command.
"""
from __future__ import annotations
import native_military_access_revoke_actions as access_revoke
import native_justification_actions as justification
import native_division_template_actions as templates
import native_recruitment_actions as recruitment
import native_logistics_construction_actions as logistics
import native_division_template_edit_actions as template_edit

import copy
import json
from pathlib import Path
import re

from native_game import (MANAGEMENT_FIELDS, MANAGEMENT_MODULES, BILATERAL_ACTIONS, DIPLOMATIC_RELATION_ACTIONS, management_action_ready,
                         management_module, management_payload, management_snapshot, construction_target_amount)
import native_production_actions as lifecycle
import native_production_backend as production_backend
import native_production_active_naval_actions as active_naval
import native_army_receipts as army_receipts
import native_army_actions as army_org
import native_army_tree_actions as army_tree
import native_army_ef_actions as army_ef
import native_air_navy_actions as sea_air
import native_trade_actions as trade
import native_trade_backend as trade_backend
import native_advisor_actions as advisor
import native_diplomacy_actions as diplomacy_actions
from native_rpc import NativeRpcError


import native_occupation_actions as occupation
import native_garrison_support_actions as support
import native_conditional_peace_actions as surrender

PLAYER_PROPOSAL_FIELDS = {
    **occupation.PROPOSALS,
    **support.PROPOSALS,
    **surrender.PROPOSALS,
    **lifecycle.PROPOSALS,
    **active_naval.PROPOSALS,
    **army_org.PROPOSALS,
    **army_tree.PROPOSALS,
    **army_ef.PROPOSALS,
    **templates.PROPOSALS,
    **recruitment.PROPOSALS,
    **logistics.PROPOSALS,
    **template_edit.PROPOSALS,
    **{kind: domain.PROPOSALS[kind] for kind, domain in DIPLOMATIC_RELATION_ACTIONS.items()},
    **justification.PROPOSALS,
    **sea_air.PROPOSALS,
    **trade.PROPOSALS,
    **advisor.PROPOSALS,
    **diplomacy_actions.PROPOSALS,
    'army.create': {'unit_ids'},
    "research.select": {"slot_id", "technology"},
    "research.replace": {"slot_id", "technology"},
    "focus.select": {"focus"},
    "production.factories": {"line_handle", "delta"},
    "production.priority": {"line_handle", "priority"},
    "politics.law": {"idea"},
    "construction.priority": {"line_handle", "priority"},
    "construction.remove": {"line_handle", "amount"},
    "construction.enqueue_state": {"state_id", "building_type_id", "amount"},
    "decision.select": {"decision"},
    "focus.continuous.select": {"focus"},
    "focus.continuous.drop": set(),
    "division.move": {"unit_id", "target"},
    "division.replace": {"unit_id", "target"},
    army_receipts.STRATEGIC_KIND: {"unit_id", "target"},
    "division.transport": {"unit_id", "target"},
    "division.stop": {"unit_id"},
    "air.mission": {"wing_id", "mission_bit", "enabled"},
    "air.region": {"wing_id", "target_region"},
    "navy.mission": {"task_force_id", "mission_type"},
    "navy.regions": {"task_force_id", "target_regions"},
}
PROPOSAL_LIMIT = 6
NAVAL_MISSION_TYPES = {0, 1, 2, 3, 4, 5, 6, 7, 9}


def validate_proposals(value):
    if not isinstance(value, list) or len(value) > PROPOSAL_LIMIT:
        raise ValueError(f"proposals must be a list of at most {PROPOSAL_LIMIT} targets")
    # Keep individual invalid targets so the refusal is durable and attributable;
    # the envelope itself still has one bounded, explicit shape.
    return copy.deepcopy(value)


def _validate_one(proposal):
    if not isinstance(proposal, dict) or set(proposal) != {"type", "args"}:
        raise ValueError("each proposal requires exactly type and args")
    kind = proposal["type"]
    if kind not in PLAYER_PROPOSAL_FIELDS:
        raise ValueError("unsupported proposal type: " + str(kind))
    if not isinstance(proposal["args"], dict) or set(proposal["args"]) != PLAYER_PROPOSAL_FIELDS[kind]:
        raise ValueError("wrong proposal target fields for " + kind)
    return kind, proposal["args"]


def _read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def _confirmed_build_rejection(error, request_id):
    """A dispatched, explicitly non-posted CanExecute refusal is player feedback."""
    try:
        envelope = json.loads(str(error))
    except (ValueError, TypeError):
        return None
    if not isinstance(envelope, dict):
        return None
    result = envelope.get('result')
    error_text = str(result.get('error') or '') if isinstance(result, dict) else ''
    if (envelope.get('id') != request_id or envelope.get('ok') is not True
            or envelope.get('kind') != 'registered_operation'
            or not envelope.get('main_thread_id')
            or envelope.get('thread_id') != envelope['main_thread_id']
            or not isinstance(result, dict) or result.get('ok') is not False
            or result.get('posted') is not False
            or not error_text.startswith('engine CanExecute rejected')):
        return None
    return copy.deepcopy(result)


def _confirmed_quote_rejection(error):
    """A dispatched, non-mutating law-quote refusal is determinate player feedback.

    The politics quote replies ok:false with can_execute/posted/queue_accepted all
    false and carries no error string, so the build-rejection criteria above never
    match. Its old/new law shape binds the receipt to this one operation.
    """
    try:
        envelope = json.loads(str(error))
    except (ValueError, TypeError):
        return None
    if not isinstance(envelope, dict):
        return None
    result = envelope.get('result')
    if (envelope.get('ok') is not True
            or envelope.get('kind') != 'registered_operation'
            or not envelope.get('main_thread_id')
            or envelope.get('thread_id') != envelope['main_thread_id']
            or not isinstance(result, dict)
            or result.get('ok') is not False
            or result.get('can_execute') is not False
            or result.get('posted') is not False
            or result.get('queue_accepted') is not False
            or not isinstance(result.get('old'), dict) or not isinstance(result.get('new'), dict)
            or not (isinstance(result['old'].get('id'), str) and isinstance(result['old'].get('slot'), str))
            or not (isinstance(result['new'].get('id'), str) and isinstance(result['new'].get('slot'), str))
            or not isinstance((result.get('before') or {}).get('laws'), list)):
        return None
    return copy.deepcopy(result)


def reconcile_saved_build_rejection(record, game, country, production_adapter=None):
    """Repair the old blocked classification from its exact saved receipt, no RPC."""
    if record.get('status') != 'blocked' or not record.get('results'):
        return
    if record.get('error'):
        quote = _confirmed_quote_rejection(record['error'])
        if quote is not None:
            # A confirmed law-quote refusal was mis-filed as blocked before the
            # quote fix existed. Hand the record back as 'building': the resume
            # pre-check only continues from that state, and the replay loop below
            # skips its already-rejected rows without repeating any RPC.
            for row in record['results']:
                if row.get('status') not in {'built', 'rejected'}:
                    row.update(status='rejected',
                               reason='law quote CanExecute rejected (confirmed quote refusal)')
            record['reconciled_quote_error'] = {'method': 'saved_confirmed_quote_refusal.v1',
                                                'error': record.pop('error', None)}
            record['status'] = 'building'
            return
    if production_adapter is None:
        production_adapter = production_backend.for_raw(record.get('base_observation', {}).get(
            'management_native', {}).get(lifecycle.MODULE, {}).get('state', {}))
    row = record['results'][-1]
    candidate = row.get('candidate') or {}
    if row.get('status') != 'building' or candidate.get('type') not in MANAGEMENT_FIELDS:
        return
    request_id = row.get('request_id')
    if not isinstance(request_id, str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,64}', request_id):
        return
    path = Path(game.journal) / (request_id + '.json')
    if not path.exists():
        return
    saved = _read(path)
    op, payload = management_payload(country, candidate['type'], candidate['args'], build=True,
                                     production_adapter=production_adapter)
    if saved.get('intent') != {'pid': game.pid, 'creation_time': game.creation_time,
                              'operation': op, 'payload': payload, 'request_id': request_id}:
        return
    receipt = _confirmed_build_rejection(json.dumps(saved.get('receipt')), request_id)
    if receipt is None:
        return
    row.update(status='rejected', reason=receipt['error'], build_receipt=receipt)
    record['build_receipts'].append({'proposal_index': row['index'], 'request_id': request_id,
                                     'receipt': copy.deepcopy(receipt)})
    record['reconciled_build_error'] = {'error': record.pop('error', None), 'request_id': request_id,
                                       'method': 'saved_nonposted_can_execute_refusal.v1'}
    record['status'] = 'building'


def _one(rows, field, value, label):
    selected = [row for row in rows if row.get(field) == value]
    if len(selected) != 1:
        raise ValueError(label + " is absent or ambiguous in the frozen native snapshot")
    return selected[0]


def _safe_int(value, label, *, minimum=1, maximum=0x7fffffff):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f"{label} must be an integer in {minimum}..{maximum}")
    return value


def _management_args(kind, target, block, tag, date_raw, quote):
    raw = block.get("state", {})
    state = management_snapshot(management_module(kind), raw)
    if state.get("country") != tag or state.get("date_raw") != date_raw or state.get("paused") is not True:
        raise ValueError("management state does not match the frozen player/date")
    args = copy.deepcopy(target)
    args["expected_date"] = date_raw
    if kind in occupation.FIELDS: return occupation.bind(kind, target, state)
    if domain := BILATERAL_ACTIONS.get(kind): return domain.bind(kind, target, state)
    if kind in active_naval.FIELDS:return active_naval.bind(kind,target,state)
    if kind in lifecycle.FIELDS:
        return production_backend.for_state(state).bind(kind, target, state)
    if kind in {"research.select", "research.replace"}:
        slot = _one(state.get("slots", []), "slot_id", args["slot_id"], "research slot")
        args["expected_technology"] = slot["technology"]
    elif kind == "focus.select":
        args["expected_focus"] = state["current_focus"]
    elif kind.startswith("production."):
        line = _one(state.get("lines", []), "handle", args["line_handle"], "production line")
        key = "expected_requested" if kind == "production.factories" else "expected_priority"
        args[key] = line["requested_factories"] if kind == "production.factories" else line["priority"]
    elif kind == 'construction.enqueue_state':
        _one(state.get('buildings', []), 'building_type_id', args['building_type_id'], 'runtime building type')
        args.update(expected_queue_count=len(state['lines']), expected_target_amount=construction_target_amount(state, args))
    elif kind.startswith("construction."):
        line = _one(state.get("lines", []), "handle", args["line_handle"], "construction line")
        key = "expected_priority" if kind == "construction.priority" else "expected_amount"
        args[key] = line["priority"] if kind == "construction.priority" else line["amount_raw"]
    elif kind == 'decision.select':
        wanted = _one(state.get('decisions', []), 'id', args['decision'], 'native normal decision')
        if wanted.get('cost_known') is not True: raise ValueError('native decision cost is unknown')
        args.update(expected_pp_raw=state['political_power_raw'], expected_cost_raw=wanted['cost_raw'])
    elif kind.startswith('focus.continuous.'):
        args.update(expected_regular_focus=state.get('regular_focus_id') or '-',
                    expected_continuous_focus=state.get('continuous_focus_id') or '-',
                    expected_pp_raw=state['political_power_raw'])
    else:
        wanted = _one(state.get("laws", []), "id", args["idea"], "target law")
        if wanted.get("owned") is True:
            raise ValueError("target law is already active")
        slot = wanted.get("slot")
        if not isinstance(slot, str) or not slot:
            raise ValueError("target law has no verified law slot")
        current = [row for row in state.get("laws", []) if row.get("slot") == slot and row.get("owned") is True]
        if len(current) != 1:
            raise ValueError("current law is absent or ambiguous for the target slot")
        args["expected_idea"] = current[0]["id"]
        args["expected_pp_raw"] = state["political_power_raw"]
        try:
            quote_result = quote(MANAGEMENT_MODULES["politics"], f"law_quote {tag} {args['expected_idea']} {args['idea']}")
        except RuntimeError as error:
            quote_result = _confirmed_quote_rejection(error)
            if quote_result is None:
                raise
        if quote_result.get("can_execute") is not True:
            raise ValueError("law quote CanExecute rejected")
        args["expected_cost_raw"] = quote_result["cost_raw"]
    # Reuse the executable contract's strict field/range/ID checks before any RPC.
    management_payload(tag, kind, args, build=True)
    return args


def _army_args(kind, target, observed):
    unit_id = _safe_int(target["unit_id"], "unit_id")
    unit = _one(observed.get("divisions", []), "id", unit_id, "division")
    source = _safe_int(unit.get("location"), "current source")
    target_province = target.get("target")
    capability = observed.get("army", {}).get("native_order_capabilities", {})
    if kind == "division.stop":
        path = copy.deepcopy(unit.get("path", []))
        if not path:
            raise ValueError("division.stop requires a currently observed order path")
        if capability.get("ready") is not True or capability.get("division_stop") is not True:
            raise ValueError("native division-stop capability is not ready")
        return kind, {"unit_id": unit_id, "source": source, "expected_path": path,
                      "expected_date": observed["date_raw"]}, {"unit_id": unit_id, "source": source,
                      "expected_path": path, "expected_date": observed["date_raw"]}
    target_province = _safe_int(target_province, "target")
    if target_province == source:
        raise ValueError("target equals current source")
    path = copy.deepcopy(unit.get("path", []))
    if kind == "division.move":
        if path:
            raise ValueError("division.move requires no active path; use division.replace for a current order")
        if capability.get("ready") is True and capability.get("division_replace") is True:
            final_kind = "division.replace"
            args = {"unit_id": unit_id, "source": source, "target": target_province,
                    "expected_path": path, "expected_date": observed["date_raw"]}
            return final_kind, args, args
        args = {"unit_id": unit_id, "source": source, "target": target_province}
        return kind, args, args
    if capability.get("ready") is not True:
        raise ValueError("native army-order capability is not ready")
    if kind == army_receipts.STRATEGIC_KIND:
        if (capability.get("division_strategic_redeployment") is not True
                or capability.get("strategic_full_route_guard") is not True):
            raise ValueError("native strategic redeployment capability is not ready")
        args = {"unit_id": unit_id, "source": source, "target": target_province,
                "expected_path": path, "expected_date": observed["date_raw"]}
        return kind, args, args
    if kind == "division.replace":
        if capability.get("division_replace") is not True:
            raise ValueError("native division-replace capability is not ready")
        if not path:
            raise ValueError("division.replace requires a currently observed order path")
        args = {"unit_id": unit_id, "source": source, "target": target_province,
                "expected_path": path, "expected_date": observed["date_raw"]}
    else:
        if path:
            raise ValueError("division.transport requires a division with no active path")
        if capability.get("division_transport") is not True:
            raise ValueError("native division-transport capability is not ready")
        args = {"unit_id": unit_id, "source": source, "target": target_province,
                "expected_path": [], "expected_date": observed["date_raw"]}
    return kind, args, args


def _native_region_ids(map_context):
    regions = (map_context or {}).get("map", {}).get("regions")
    if not isinstance(regions, dict):
        raise ValueError("native region index is unavailable")
    result = set()
    for value in regions:
        try:
            identity = int(value)
        except (TypeError, ValueError):
            continue
        if identity > 0:
            result.add(identity)
    if not result:
        raise ValueError("native region index is empty")
    return result


def _force_args(kind, target, observed, native_snapshot, map_context):
    from native_turn import NativeTurn

    tag, date_raw = observed["country"], observed["date_raw"]
    for d in template_edit.DOMAINS:
        if observed.get(d.BLOCK)!=native_snapshot.get(d.BLOCK):raise ValueError('Template domain differs from its frozen snapshot')
        if d.BLOCK in observed:d.state(observed[d.BLOCK],tag,date_raw)
    table = "air" if kind.startswith("air.") else "navy"
    block = native_snapshot.get(table, {})
    if block.get("country", tag) != tag or not isinstance(block.get("units"), list):
        raise ValueError("own force snapshot is unavailable or belongs to another country")
    identity_key = "wing_id" if table == "air" else "task_force_id"
    unit = _one(block["units"], "id", target[identity_key], "own " + table[:-1])
    ground = (sea_air.ground_command_baseline(native_snapshot.get(sea_air.AIR_TRANSFER_BLOCK, {}), tag, date_raw, unit['id'])
              if kind in sea_air.GROUND_COMMANDS else {})
    if kind == "air.mission":
        bit = _safe_int(target["mission_bit"], "mission_bit", maximum=0x7fffffff)
        if bit & (bit - 1) or type(target["enabled"]) is not bool:
            raise ValueError("mission_bit must be one raw power-of-two bit and enabled must be boolean")
        capability_mask = unit.get("capability_mask")
        if type(capability_mask) is not int or not capability_mask & bit:
            raise ValueError("requested raw mission bit is not confirmed by the native capability mask")
        args = {"wing_id": unit["id"], "expected_mask": unit["current"],
                "mission_bit": bit, "enabled": target["enabled"], **ground}
        note = {"mission_bit": bit, "mission_bit_name": sea_air.COMMON_AIR_MISSIONS.get(bit, "unknown_raw_id") if ground else "unknown_raw_id",
                "capability_mask": capability_mask, "range": "unknown",
                "effect": "build confirms only the command constructor; mission execution remains unobserved"}
        NativeTurn.check_baseline({"id": "proposal", "kind": kind, **args}, unit)
        return kind, args, note, {"air.mission": unit["id"]}
    if kind == "air.region":
        target_region = _safe_int(target["target_region"], "target_region")
        valid_regions = _native_region_ids(map_context)
        if target_region not in valid_regions:
            raise ValueError("target_region is not a valid native region ID")
        args = {"wing_id": unit["id"], "expected_region": unit.get("region", 0),
                "target_region": target_region, **ground}
        from native_air_region_coverage import proposal_note
        note = {"target_region": target_region, **proposal_note(observed, unit, target_region),
                "effect": "region assignment does not activate a mission or prove sorties"}
        NativeTurn.check_baseline({"id": "proposal", "kind": kind, **args}, unit)
        return kind, args, note, {"air.region": unit["id"]}
    if kind == "navy.mission":
        mission = target["mission_type"]
        if type(mission) is not int or mission not in NAVAL_MISSION_TYPES:
            raise ValueError("mission_type must be one of the native command's supported raw mission IDs")
        args = {"task_force_id": unit["id"], "expected_type": unit["current"],
                "mission_type": mission}
        note = {"mission_type": mission, "mission_name": "unknown_raw_id",
                "range": "unknown", "reachable": "unknown",
                "effect": "build confirms only the native mission command"}
        NativeTurn.check_baseline({"id": "proposal", "kind": kind, **args}, unit)
        return kind, args, note, {"navy.mission": unit["id"]}
    regions = target["target_regions"]
    if not isinstance(regions, list) or len(regions) > 32 or any(type(value) is not int or value <= 0 for value in regions):
        raise ValueError("target_regions must contain at most 32 positive native region IDs")
    if len(set(regions)) != len(regions):
        raise ValueError("target_regions contains duplicate region IDs")
    valid_regions = _native_region_ids(map_context)
    if set(regions) - valid_regions:
        raise ValueError("target_regions contains an unknown native region ID")
    current = list(unit.get("regions", []))
    if len(current) > 32 or regions == current:
        raise ValueError("target_regions is unchanged or current assignment exceeds native command capacity")
    fleet_id = unit.get("fleet_id")
    if type(fleet_id) is not int or fleet_id <= 0:
        raise ValueError("task force has no verified parent fleet identity")
    siblings = [row["id"] for row in block["units"] if row.get("fleet_id") == fleet_id]
    if any(list(row.get("regions", [])) != current for row in block["units"] if row.get("fleet_id") == fleet_id):
        raise ValueError("parent fleet sibling region baselines disagree")
    args = {"task_force_id": unit["id"], "expected_regions": current,
            "target_regions": copy.deepcopy(regions)}
    note = {"affected_fleet_id": fleet_id, "affected_task_force_ids": sorted(siblings),
            "range": "unknown", "reachable": "unknown",
            "effect": "region assignment applies to the parent fleet and all sibling task forces"}
    NativeTurn.check_baseline({"id": "proposal", "kind": kind, **args}, unit)
    return kind, args, note, {"navy.regions": unit["id"], "navy.parent_fleet.regions": fleet_id}


def _invoke_build(game, tag, kind, args, request_id, *, trade_adapter=trade, production_adapter=lifecycle):
    if kind in diplomacy_actions.FIELDS:
        op, wire = diplomacy_actions.payload(tag, kind, args, build=True)
        return game.call(op, wire, request_id=request_id)
    if kind in advisor.FIELDS:
        op, wire = advisor.payload(tag, kind, args, build=True)
        return game.call(op, wire, request_id=request_id)
    if kind in trade.FIELDS:
        op, wire = trade_adapter.payload(tag, kind, args, build=True)
        return game.call(op, wire, request_id=request_id)
    if kind in sea_air.FIELDS:
        op,wire=sea_air.payload(tag,kind,args,build=True)
        return game.call(op,wire,request_id=request_id)
    if kind in justification.FIELDS:
        op,wire=justification.payload(tag,kind,args,build=True)
        return game.call(op,wire,request_id=request_id)
    if cancellation := DIPLOMATIC_RELATION_ACTIONS.get(kind):
        op,wire=cancellation.payload(tag,kind,args,build=True)
        return game.call(op,wire,request_id=request_id)
    if kind in template_edit.FIELDS:
        op,wire=template_edit.payload(tag,kind,args,build=True)
        return game.call(op,wire,request_id=request_id)
    if kind in templates.FIELDS:
        op,wire=templates.payload(tag,kind,args,build=True)
        return game.call(op,wire,request_id=request_id)
    if kind in recruitment.FIELDS:
        op,wire=recruitment.payload(tag,kind,args,build=True)
        return game.call(op,wire,request_id=request_id)
    if kind in logistics.FIELDS:
        op,wire=logistics.payload(tag,kind,args,build=True)
        return game.call(op,wire,request_id=request_id)
    if kind in army_ef.FIELDS:
        op,wire=army_ef.payload(tag,kind,args,build=True)
        return game.call(op,wire,request_id=request_id)
    if kind in army_tree.FIELDS:
        op,wire=army_tree.payload(tag,kind,args,build=True)
        return game.call(op,wire,request_id=request_id)
    if kind in army_org.FIELDS:
        op,wire=army_org.payload(tag,kind,args,build=True)
        return game.call(op,wire,request_id=request_id)
    if kind=='army.create':
        from native_organization_actions import payload
        op,wire=payload(tag,args,build=True)
        return game.call(op,wire,request_id=request_id)
    if kind in MANAGEMENT_FIELDS:
        op, payload = management_payload(tag, kind, args, build=True, production_adapter=production_adapter)
        return game.call(op, payload, request_id=request_id)
    if kind == "division.move":
        return game.move(tag, args["unit_id"], args["source"], args["target"],
                         request_id=request_id, construct_only=True)
    if kind == "division.stop":
        return game.army_stop(tag, [{key: args[key] for key in ("unit_id", "source", "expected_path")}],
                              args["expected_date"], request_id=request_id, construct_only=True)
    if kind == "division.replace":
        return game.army_replace(tag, args["unit_id"], args["source"], args["expected_path"], args["target"],
                                 args["expected_date"], request_id=request_id, construct_only=True)
    if kind == army_receipts.STRATEGIC_KIND:
        from native_turn import NativeTurn
        op, wire = NativeTurn.payload(tag, {"kind":kind, **args}, build=True)
        return game.call(op, wire, request_id=request_id)
    if kind == "division.transport":
        return game.army_transport(tag, args["unit_id"], args["source"], args["target"], args["expected_date"],
                                   request_id=request_id, construct_only=True)
    if kind in sea_air.GROUND_COMMANDS and sea_air.GROUND_BASELINE in args:
        live = game.call(sea_air.transfer.OPERATION, f"list {tag}", request_id=request_id.removesuffix(".build") + ".base")
        sea_air.verify_ground_command(live, tag, args)
    if kind == "air.mission":
        return game.air_mission(tag, args["wing_id"], args["expected_mask"], args["mission_bit"], args["enabled"],
                                request_id=request_id, construct_only=True)
    if kind == "air.region":
        return game.air_region(tag, args["wing_id"], args["expected_region"], args["target_region"],
                               request_id=request_id, construct_only=True)
    if kind == "navy.mission":
        return game.navy_mission(tag, args["task_force_id"], args["expected_type"], args["mission_type"],
                                 request_id=request_id, construct_only=True)
    if kind == "navy.regions":
        return game.navy_regions(tag, args["task_force_id"], args["expected_regions"], args["target_regions"],
                                 request_id=request_id, construct_only=True)
    raise ValueError("unsupported native build type: " + kind)


def _detect_conflicts(accepted, current, candidate_kind, args, resource_keys=None):
    """Reject candidates that compete for the same slot, line, law slot, or unit."""
    if resource_keys is not None:
        resources = set(resource_keys.items()) if isinstance(resource_keys, dict) else set(resource_keys)
    elif candidate_kind in MANAGEMENT_FIELDS:
        if candidate_kind in {"research.select", "research.replace"}:
            resources = {("research.slot", args["slot_id"]), ("research.technology", args["technology"])}
        elif candidate_kind == "focus.select":
            resources = {("focus", None)}
        elif candidate_kind.startswith('focus.continuous.'):
            resources = {('focus', None), ('political_power', None)}
        elif candidate_kind in occupation.FIELDS:
            resources = set(occupation.resources(candidate_kind, args))
        elif domain := BILATERAL_ACTIONS.get(candidate_kind):
            resources = set(domain.resources(candidate_kind, args))
        elif candidate_kind in lifecycle.FIELDS or candidate_kind in active_naval.FIELDS:
            resources = {('production.lifecycle', None)}
        elif candidate_kind.startswith("production."):
            resources = {("production.line", args["line_handle"])}
        elif candidate_kind == 'construction.enqueue_state':
            resources = {('construction.enqueue', None)}
        elif candidate_kind.startswith("construction."):
            resources = {("construction.line", args["line_handle"])}
        elif candidate_kind == 'decision.select':
            resources = {('decision.select', None), ('political_power', None)}
        else:
            slot = current["slot"]
            resources = {("politics.law.slot", slot), ('political_power', None)}
    elif candidate_kind in {"air.mission", "air.region"}:
        resources = {(candidate_kind, args["wing_id"])}
    elif candidate_kind == "navy.mission":
        resources = {(candidate_kind, args["task_force_id"])}
    elif candidate_kind == "navy.regions":
        resources = {(candidate_kind, args["task_force_id"]),
                     ("navy.parent_fleet.regions", current["fleet_id"])}
    else:
        resources = {("division.order", args["unit_id"])}
    kinds = [candidate_kind, *(row['type'] for row in accepted)]
    sea_air.validate_navy_mutation_batch(kinds)
    sea_air.validate_air_training_batch(kinds)
    sea_air.validate_construction_queue_batch(kinds)
    sea_air.validate_army_inventory_batch(kinds)
    sea_air.validate_production_inventory_batch(kinds)
    sea_air.validate_scientist_focus_batch(kinds)
    for row in accepted:
        if (candidate_kind == advisor.KIND or row['type'] == advisor.KIND) and (candidate_kind == 'focus.select' or row['type'] == 'focus.select'):
            raise ValueError('advisor change conflicts with focus PP/CP side effects in the same frozen batch')
        if (candidate_kind in lifecycle.FIELDS or row['type'] in lifecycle.FIELDS or candidate_kind in active_naval.FIELDS or row['type']in active_naval.FIELDS) and candidate_kind.startswith('production.') and row['type'].startswith('production.'):
            raise ValueError('a lifecycle action cannot share a proposal batch with another production action')
        if candidate_kind.startswith('construction.') and row['type'].startswith('construction.') and 'construction.enqueue_state' in (candidate_kind, row['type']):
            raise ValueError('state enqueue cannot share a batch with another construction action')
        # Durable JSON turns each resource tuple into a list on resume.
        compare={justification.normalize_resource(r)for r in resources};prior={justification.normalize_resource(tuple(item))for item in row['resources']}
        if (candidate_kind in sea_air.FIELDS or row['type'] in sea_air.FIELDS
                or sea_air.GROUND_BASELINE in args or sea_air.GROUND_BASELINE in row.get('args', {})):
            def canonical(values):
                return {('air.command'if k in ('air.mission','air.region')else'navy.command'if k in ('navy.mission','navy.regions')else k,v)for k,v in values}
            compare=canonical(compare);prior=canonical(prior)
        if compare.intersection(prior):
            raise ValueError("proposal conflicts with an earlier proposal for the same guarded object")
    return sorted(resources, key=lambda item: (item[0], str(item[1])))


def _precheck_frozen(game, tag, observed, request_prefix):
    if observed.get("execution_backend") != "native" or observed.get("country") != tag:
        raise ValueError("proposal requires this country's native observation")
    from native_observation import _digest
    content = copy.deepcopy(observed)
    claimed = content.pop("observation_id", None)
    if not isinstance(claimed, str) or _digest(content) != claimed:
        raise ValueError("proposal source observation is not the frozen version")
    state = game.country_status(tag, request_id=request_prefix + ".verify")["state"]
    if (state.get("country", state.get("tag")) != tag or state.get("country_index") != state.get("played_index")
            or state.get("paused") is not True or state.get("date_raw") != observed.get("date_raw")):
        raise RuntimeError("propose/build requires current control at the same paused native date")


def _validate_base_snapshot(observed, snapshot):
    if observed.get(justification.BLOCK)!=snapshot.get(justification.BLOCK):raise ValueError("justification differs from captured state")
    for cancellation in dict.fromkeys(DIPLOMATIC_RELATION_ACTIONS.values()):
        if observed.get(cancellation.BLOCK) != snapshot.get(cancellation.BLOCK):
            raise ValueError("diplomatic pair differs from captured state")
    tag, date_raw = observed["country"], observed["date_raw"]
    trade = trade_backend.for_block(observed.get("trade_native", {}))
    if observed.get('diplomacy_actions_native') != snapshot.get('diplomacy_actions_native'):
        raise ValueError('diplomacy action state differs from frozen capture')
    if observed.get('advisor_native') != snapshot.get('advisor_native'):
        raise ValueError('advisor state differs from frozen capture')
    if 'advisor_native' in observed:
        control = snapshot['control'].get('state', snapshot['control'])
        advisor.state(observed['advisor_native'], tag, date_raw, control['country_index'])
    if observed.get('trade_native') != snapshot.get('trade_native'):
        raise ValueError('trade state differs from frozen capture')
    if 'trade_native' in observed:
        control = snapshot['control'].get('state', snapshot['control'])
        trade.state(observed['trade_native'], tag, date_raw, control['country_index'])
    for block_name in sea_air.BLOCKS:
        if observed.get(block_name)!=snapshot.get(block_name):raise ValueError('sea/air state differs from frozen capture')
        if block_name in observed:sea_air.state(observed[block_name]['state'],tag,date_raw)
    for d in army_ef.DOMAINS.values():
        if observed.get(d['block'])!=snapshot.get(d['block']):raise ValueError('army E/F state differs from frozen capture')
        if d['block']in observed:
            current=army_ef.state(next(iter(d['module'].FIELDS)),observed[d['block']],tag,date_raw)
            if army_ef.membership_identities(d,current)!={(u['unit_id'],int(u['handle'],16))for u in snapshot['divisions']['units']}:raise ValueError('army E/F membership differs from native divisions')
    if observed.get('army_tree_native') != snapshot.get('army_tree_native'):raise ValueError('ArmyGroup state differs from frozen capture')
    if 'army_tree_native' in observed:
        value=army_org.state(observed['army_tree_native']['state'],tag,date_raw)
        if {(u['unit_id'],int(u['unit_handle'],16)) for u in value['membership']['units']} != {(u['unit_id'],int(u['handle'],16)) for u in snapshot['divisions']['units']}:raise ValueError('ArmyGroup membership differs from native divisions')
    if observed.get('registered_army_native') != snapshot.get('registered_army_native'):
        raise ValueError('registered army state differs from frozen capture')
    if 'registered_army_native' in observed:
        value=army_org.state(observed['registered_army_native']['state'],tag,date_raw)
        if {(u['unit_id'],int(u['unit_handle'],16)) for u in value['membership']['units']} != {(u['unit_id'],int(u['handle'],16)) for u in snapshot['divisions']['units']}:
            raise ValueError('registered army units disagree with native divisions')
    if observed.get('organization_native')!=snapshot.get('organization_native'):
        raise ValueError('army organization state differs from frozen native snapshot')
    if 'organization_native' in observed:
        import native_organization_actions as organization
        org=organization.state(observed['organization_native'].get('state'),tag,date_raw)
        native_units={(r['unit_id'],int(r['handle'],16)) for r in snapshot['divisions']['units']}
        if {(r['unit_id'],int(r['unit_handle'],16)) for r in org['units']}!=native_units:
            raise ValueError('organization units disagree with the matching native division inventory')
    control = snapshot.get("control", {})
    control = control.get("state", control)
    if (control.get("country", tag) != tag or control.get("date_raw") != date_raw
            or control.get("paused") is not True or control.get("country_index") != control.get("played_index")):
        raise ValueError("proposal native snapshot is not the selected country's paused base date")
    if snapshot.get("management_native", {}) != observed.get("management_native", {}):
        raise ValueError("proposal management state differs from its base observation")
    raw_divisions = snapshot.get("divisions", {}).get("units", [])
    projection = [{"id": row["unit_id"], "location": row["province"], "path": copy.deepcopy(row.get("path", []))}
                  for row in raw_divisions]
    if projection != [{key: row[key] for key in ("id", "location", "path")}
                      for row in observed.get("divisions", [])]:
        raise ValueError("proposal division snapshot differs from its base observation")
    for domain in ("air", "navy"):
        block = snapshot.get(domain, {})
        if block.get("country", tag) != tag or not isinstance(block.get("units", []), list):
            raise ValueError("proposal force snapshot belongs to another country")


def build_player_proposals(game, directory, tag, proposals, observed, *, request_prefix, audit_context=None):
    """Build proposals serially against the selected country; persist every outcome.

    The caller owns country switching and serializes calls that share the game
    thread. Unknown transport outcomes are recorded and re-raised, never retried.
    """
    from native_game import management_ready
    production_adapter=production_backend.for_raw(observed.get('management_native',{}).get(lifecycle.MODULE,{}).get('state',{}))
    from native_turn import NativeTurn

    trade = trade_backend.for_block(observed.get("trade_native", {}))
    rows = validate_proposals(proposals)
    if not isinstance(request_prefix, str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,45}', request_prefix):
        raise ValueError('proposal request prefix must contain 1..45 safe characters')
    base_identity = {key: copy.deepcopy(observed[key]) for key in ("match_id", "turn_id", "country", "date", "observation_id")}
    record_dir = Path(directory) / "native_proposals"
    input_path = record_dir / (tag + ".json")
    map_context = (audit_context or {}).get("map_context")
    region_ids = sorted(_native_region_ids(map_context)) if isinstance(map_context, dict) and map_context.get("map", {}).get("regions") else []
    input_record = {"schema": "iron.native-proposals.v1", "country": tag,
                    "record_id": "native_proposals/" + tag + ".json",
                    "request_prefix": request_prefix,
                    "base_identity": base_identity, "proposals": rows,
                    "base_observation": copy.deepcopy((audit_context or {}).get("base_observation", observed)),
                    "native_snapshot": copy.deepcopy((audit_context or {}).get("native_snapshot")),
                    "native_region_ids": region_ids}
    if input_path.exists():
        old = _read(input_path)
        if (old.get("base_identity") != base_identity or old.get("proposals") != rows
                or old.get("base_observation") != input_record["base_observation"]
                or old.get("native_snapshot") != input_record["native_snapshot"]
                or old.get("native_region_ids") != region_ids
                or ('request_prefix' in old and old['request_prefix'] != request_prefix)):
            raise ValueError("proposal replay differs from the persisted player input")
        if old.get("status") in {"built", "rejected"}:
            return copy.deepcopy(old)
        record = old
    else:
        record = {**input_record, "status": "building", "results": [], "build_receipts": []}
        _write(input_path, record)
    reconcile_saved_build_rejection(record, game, tag, production_adapter)
    if record.get("status") in {"blocked", "transport_error"}:
        raise RuntimeError(record.get("error") or record.get("transport_error", {}).get("message")
                           or "proposal build is unresolved; reconcile its saved request")
    try:
        _validate_base_snapshot(observed, record.get("native_snapshot") or {})
    except (ValueError, KeyError, TypeError) as error:
        record.update(status="blocked", error=str(error))
        _write(input_path, record)
        raise
    try:
        _precheck_frozen(game, tag, observed, request_prefix)
    except NativeRpcError as error:
        record.update(status="transport_error", transport_error={"request_id": error.request_id,
                       "outcome": error.outcome, "message": str(error)})
        _write(input_path, record)
        raise
    except RuntimeError as error:
        record.update(status="blocked", error=str(error))
        _write(input_path, record)
        raise
    date_raw = observed["date_raw"]
    accepted = []
    seen = set()
    for index, proposal in enumerate(rows, 1):
        if index <= len(record.get("results", [])):
            prior = record["results"][index - 1]
            if prior.get("status") in {"built", "rejected"}:
                if prior.get("status") == "built": accepted.append(prior["candidate"] | {"resources": prior["resources"]})
                continue
            raise RuntimeError("proposal build is unresolved; reconcile its recorded request before continuing")
        result = {"index": index, "proposal": copy.deepcopy(proposal), "status": "rejected",
                  "candidate": None, "request_id": None, "build_receipt": None, "notes": None}
        try:
            kind, supplied = _validate_one(proposal)
            target = copy.deepcopy(supplied)
            if kind in MANAGEMENT_FIELDS:
                module = management_module(kind)
                block = observed.get("management_native", {}).get(module)
                if block is None:
                    raise ValueError("same-date native management snapshot is unavailable")
                capability = block.get("capabilities")
                if not management_ready(module, capability) or not management_action_ready(kind, capability):
                    raise ValueError("native management action is not live ready")
                args = _management_args(kind, target, block, tag, date_raw,
                                        lambda op, payload: game.call(op, payload, request_id=f"{request_prefix}.p{index:02d}.quote"))
                raw = block.get("state", {})
                state = management_snapshot(module, raw)
                NativeTurn.check_baseline({"id": "proposal", "kind": kind, **args}, state)
                if kind == "politics.law": extra = state.get("laws", [])
                else: extra = []
                proposal_state = next((r for r in extra if r.get("id") == args.get("idea")), {})
                resources = _detect_conflicts(accepted, proposal_state, kind, args)
            elif kind in diplomacy_actions.FIELDS:
                control=record['native_snapshot']['control'].get('state',record['native_snapshot']['control'])
                block=observed.get('diplomacy_actions_native',{})
                if not diplomacy_actions.enabled(block,kind):raise ValueError('diplomacy action requires its separate explicit opt-in')
                diplomacy_actions.check_process(game,block['process_identity'])
                if kind==diplomacy_actions.SEND and target['recipient'] not in block.get('outgoing',{}):
                    reads={key:game.call(diplomacy_actions.OPERATION,wire,request_id=f'{request_prefix}.p{index:02d}.target.{dict(identity="id",outgoing="out",relation="rel")[key] if len(request_prefix)==45 else key}')
                           for key,wire in diplomacy_actions.supplement_wires(tag,target['recipient'],date_raw)}
                    result['sender_target_baseline']=copy.deepcopy(reads)
                    block=diplomacy_actions.extend_sender_target(block,target['recipient'],reads)
                args=diplomacy_actions.bind(kind,target,block,country=tag,date_raw=date_raw,own_index=control['country_index'])
                resources=_detect_conflicts(accepted,{},kind,args,diplomacy_actions.resources(kind,args))
            elif kind in advisor.FIELDS:
                control = record['native_snapshot']['control'].get('state', record['native_snapshot']['control'])
                current = advisor.state(observed.get('advisor_native', {}), tag, date_raw, control['country_index'])
                if target['role'] != current['role']: raise ValueError('runtime advisor role was not captured in this frozen observation')
                op, wire = advisor.quote_payload(tag, target)
                try:
                    quote = game.call(op, wire, request_id=f'{request_prefix}.p{index:02d}.quote')
                except NativeRpcError:
                    raise
                except RuntimeError as error:
                    reason = advisor.quote_rejection(error)
                    if reason is None: raise
                    raise ValueError(reason) from error
                result['quote_receipt'] = copy.deepcopy(quote)
                args = advisor.bind(kind, target, quote, country=tag, date_raw=date_raw, own_index=control['country_index'])
                advisor.baseline_state(kind, args, current)
                resources = _detect_conflicts(accepted, {}, kind, args, advisor.resources(kind, args))
            elif kind in trade.FIELDS:
                if not trade.enabled(observed.get('trade_native', {}), kind):
                    raise ValueError('trade action requires its explicit frozen capability')
                args = trade.bind(kind, target, trade.state(observed.get('trade_native', {}), tag, date_raw))
                resources = _detect_conflicts(accepted, {}, kind, args, trade.resources(kind, args))
            elif kind in sea_air.FIELDS:
                args=sea_air.bind(kind,target,observed.get(sea_air.domain(kind)['block'],{}),tag,date_raw)
                resources=_detect_conflicts(accepted,{},kind,args,sea_air.resources(kind,args))
                note={'scope':sea_air.domain(kind)['block'],'cost':'unknown','arrival':'unknown','support':'unknown','same_date_stock_save_required':kind in sea_air.LIFECYCLE,'same_date_fleet_save_required':kind==sea_air.HOME,'same_date_node_settings_save_required':kind in sea_air.SUPPLY_SETTINGS}
                if kind == sea_air.TRANSFER:
                    load = sea_air.transfer.forecast(args)
                    if load is not None:
                        result['notes'] = {**note, 'airport_load': load}
                if kind == sea_air.air_training.KIND:
                    wing = next(row for row in args['native_state']['wings'] if row['wing_handle'] == args['wing_handle'])
                    note['missions_cleared_on_start'] = (wing['current_mask'] & ~sea_air.air_training.TRAINING_BIT
                                                         if args['mode'] != 'stop' else 0)
                    result['notes'] = note
                if kind in sea_air.air_reinforcement.FIELDS:
                    setting = sea_air.air_reinforcement.SETTINGS[kind]
                    result['notes'] = {'scope': note['scope'], 'setting': setting, 'option': args[setting],
                                       'same_date_stock_save_required': True}
            elif kind in justification.FIELDS:
                block=observed.get(justification.BLOCK,{})
                justification.check_process(game,block["process_identity"])
                wires=[]if target['recipient']in block['recipients']else justification.supplement_wires(tag,target['recipient'],date_raw)
                if kind==justification.CREATE:wires+=justification.quote_wires(tag,target,date_raw)
                result['justification_revision_request_ids']={key:f"{request_prefix}.p{index:02d}.justification.{key}"for key,_,_ in wires}
                reads={key:game.call(op,wire,request_id=result['justification_revision_request_ids'][key])for key,op,wire in wires}
                result['justification_revision_reads']=copy.deepcopy(reads)
                if target['recipient']not in block['recipients']:block=justification.extend_target(block,target['recipient'],{key:reads[key]for key in('identity','states')})
                if kind==justification.CREATE:block=justification.with_quote(block,tag,reads['quote'])
                args=justification.bind(kind,target,block,country=tag,date_raw=date_raw,own_index=block['country_index'])
                resources=_detect_conflicts(accepted,{},kind,args,justification.resources(kind,args))
            elif cancellation := DIPLOMATIC_RELATION_ACTIONS.get(kind):
                block = observed.get(cancellation.BLOCK)
                if block is None:
                    raise ValueError("diplomatic withdrawal requires explicit opt-in")
                cancellation.check_process(game, block["process_identity"])
                if cancellation is access_revoke and target['recipient'] not in block['pairs']:
                    wires=access_revoke.supplement_wires(tag,target['recipient'],date_raw)
                    result['renounce_target_request_ids']={key:f"{request_prefix}.p{index:02d}.target.{dict(identity='id',relation='rel')[key]}" for key,_,_ in wires}
                    reads={key:game.call(op,wire,request_id=result['renounce_target_request_ids'][key]) for key,op,wire in wires}
                    result['renounce_target_baseline']=copy.deepcopy(reads)
                    block=access_revoke.extend_target(block,target['recipient'],reads)
                args = cancellation.bind(kind, target, block, country=tag, date_raw=date_raw, own_index=block["country_index"])
                resources = _detect_conflicts(accepted, {}, kind, args, cancellation.resources(kind, args))
            elif kind in template_edit.FIELDS:
                block=observed.get(template_edit.domain(kind)['block'],{})
                block=template_edit.prepare_quote(kind,target,block,tag,date_raw,lambda op,wire:game.call(op,wire,request_id=f'{request_prefix}.p{index:02d}.catalog'))
                if kind in template_edit.in_use.FIELDS and block.get('catalogs'):result['catalog_receipt']=copy.deepcopy(block['catalogs'][0])
                op,wire=template_edit.quote_payload(tag,kind,target,block,date_raw)
                quote=game.call(op,wire,request_id=f"{request_prefix}.p{index:02d}.quote")
                result["quote_receipt"]=copy.deepcopy(quote)
                args=template_edit.bind(kind,target,block,tag,date_raw,quote)
                resources=_detect_conflicts(accepted,{},kind,args,template_edit.resources(kind,args))
            elif kind in templates.FIELDS:
                block=observed.get(templates.BLOCK,{})
                op,wire=templates.quote_payload(tag,kind,target,block,date_raw)
                quote=game.call(op,wire,request_id=f"{request_prefix}.p{index:02d}.quote")
                result["quote_receipt"]=copy.deepcopy(quote)
                args=templates.bind(kind,target,block,tag,date_raw,quote)
                resources=_detect_conflicts(accepted,{},kind,args,templates.resources(kind,args))
            elif kind in recruitment.FIELDS:
                block=observed.get(recruitment.BLOCK,{})
                op,wire=recruitment.quote_payload(tag,kind,target,block,date_raw)
                quote=game.call(op,wire,request_id=f"{request_prefix}.p{index:02d}.quote")
                result["quote_receipt"]=copy.deepcopy(quote)
                args=recruitment.bind(kind,target,block,tag,date_raw,quote)
                resources=_detect_conflicts(accepted,{},kind,args,recruitment.resources(kind,args))
            elif kind in logistics.FIELDS:
                block=observed.get(logistics.BLOCK,{})
                op,wire=logistics.quote_payload(tag,kind,target,block,date_raw)
                quote=game.call(op,wire,request_id=f"{request_prefix}.p{index:02d}.quote")
                result["quote_receipt"]=copy.deepcopy(quote)
                args=logistics.bind(kind,target,block,tag,date_raw,quote)
                resources=_detect_conflicts(accepted,{},kind,args,logistics.resources(kind,args))
            elif kind in army_ef.FIELDS:
                block=observed.get(army_ef.domain(kind)['block'],{})
                if kind == army_ef.ability.KIND:
                    op,wire=army_ef.ability.quote_payload(tag,target,block,date_raw)
                    quote=game.call(op,wire,request_id=f'{request_prefix}.p{index:02d}.quote')
                    result['quote_receipt']=copy.deepcopy(quote)
                    block={**block,'quote':quote}
                args=army_ef.bind(kind,target,block,tag,date_raw)
                resources=_detect_conflicts(accepted,{},kind,args,army_ef.resources(kind,args))
            elif kind in army_tree.FIELDS:
                args=army_tree.bind(kind,target,observed.get('army_tree_native',{}),tag,date_raw)
                resources=_detect_conflicts(accepted,{},kind,args,army_tree.resources(kind,args))
            elif kind in army_org.FIELDS:
                args=army_org.bind(kind,target,observed.get('registered_army_native',{}),tag,date_raw)
                resources=_detect_conflicts(accepted,{},kind,args,army_org.resources(kind,args))
            elif kind=='army.create':
                import native_organization_actions as organization
                block=observed.get('organization_native',{})
                if not organization.ready(block.get('capabilities')):raise ValueError('army organization backend is not live ready')
                args=organization.bind(block.get('state'),tag,date_raw,target['unit_ids'])
                resources=_detect_conflicts(accepted,{},kind,args,organization.resources(args))
            elif kind in {"air.mission", "air.region", "navy.mission", "navy.regions"}:
                kind, args, notes, resource_keys = _force_args(
                    kind, target, observed, record.get("native_snapshot") or {}, map_context)
                resources = _detect_conflicts(accepted, {}, kind, args, resource_keys)
                result["notes"] = notes
            else:
                final_kind, args, native_args = _army_args(kind, target, observed)
                resources = _detect_conflicts(accepted, {}, final_kind, native_args)
                kind = final_kind
            candidate_id = f"{observed['turn_id']}-{tag}-proposal-{index}"
            candidate = {"id": candidate_id, "type": kind, "args": args}
            if candidate_id in seen or candidate_id in {item["id"] for actions in observed.get("action_options", {}).values() for item in actions}:
                raise ValueError("proposal candidate ID collides with an existing candidate")
            seen.add(candidate_id)
            if kind in MANAGEMENT_FIELDS:
                op, payload = management_payload(tag, kind, args, build=True, production_adapter=production_adapter)
                # The payload is already checked above; keep this assertion adjacent to dispatch.
            elif kind in diplomacy_actions.FIELDS:
                op,payload=diplomacy_actions.payload(tag,kind,args,build=True)
            elif kind in advisor.FIELDS:
                op, payload = advisor.payload(tag, kind, args, build=True)
            elif kind in trade.FIELDS:
                op, payload = trade.payload(tag, kind, args, build=True)
            elif kind in sea_air.FIELDS:
                op,payload=sea_air.payload(tag,kind,args,build=True)
            elif kind in justification.FIELDS:
                op,payload=justification.payload(tag,kind,args,build=True)
            elif cancellation := DIPLOMATIC_RELATION_ACTIONS.get(kind):
                op,payload=cancellation.payload(tag,kind,args,build=True)
            elif kind in template_edit.FIELDS:
                op,payload=template_edit.payload(tag,kind,args,build=True)
            elif kind in templates.FIELDS:
                op,payload=templates.payload(tag,kind,args,build=True)
            elif kind in recruitment.FIELDS:
                op,payload=recruitment.payload(tag,kind,args,build=True)
            elif kind in logistics.FIELDS:
                op,payload=logistics.payload(tag,kind,args,build=True)
            elif kind in army_ef.FIELDS:
                op,payload=army_ef.payload(tag,kind,args,build=True)
            elif kind in army_tree.FIELDS:
                op,payload=army_tree.payload(tag,kind,args,build=True)
            elif kind in army_org.FIELDS:
                op,payload=army_org.payload(tag,kind,args,build=True)
            elif kind=='army.create':
                import native_organization_actions as organization
                op,payload=organization.payload(tag,args,build=True)
            elif kind==army_receipts.STRATEGIC_KIND:
                op,payload=NativeTurn.payload(tag,{"kind":kind,**args},build=True)
            else:
                op = None
            request_id = f"{request_prefix}.p{index:02d}.build"
            result.update(status="building", candidate=candidate, resources=resources,
                          request_id=request_id, operation=op)
            record.setdefault("results", []).append(result)
            _write(input_path, record)
            journal = Path(game.journal) / (request_id + ".json")
            if journal.exists():
                prior_journal = _read(journal)
                if "receipt" not in prior_journal:
                    raise RuntimeError("proposal build outcome is unresolved; request was not resent: " + request_id)
            try:
                receipt = _invoke_build(game, tag, kind, args, request_id, trade_adapter=trade, production_adapter=production_adapter)
            except RuntimeError as error:
                receipt = _confirmed_build_rejection(error, request_id)
                if receipt is None:
                    raise
            result["build_receipt"] = copy.deepcopy(receipt)
            if ((kind in sea_air.SEA_AIR_RECEIPT_BOUND and not sea_air.matches_setting_receipt(kind, args, receipt, posted=False)) or (kind in occupation.FIELDS and not occupation.matches_receipt(kind, args, receipt, posted=False)) or (not army_receipts.build_ready(receipt,kind,args,units=(record.get("native_snapshot") or {}).get("divisions",{}).get("units")) if kind in army_receipts.KINDS else not justification.build_ready(receipt,args,country=tag,kind=kind) if kind in justification.FIELDS else not DIPLOMATIC_RELATION_ACTIONS[kind].build_ready(receipt,args,country=tag) if kind in DIPLOMATIC_RELATION_ACTIONS else not diplomacy_actions.build_ready(receipt,args,country=tag) if kind in diplomacy_actions.FIELDS else not template_edit.build_ready(receipt,kind,args) if kind in template_edit.FIELDS else not logistics.build_ready(receipt,kind,args) if kind in logistics.FIELDS else not recruitment.build_ready(receipt,kind,args) if kind in recruitment.FIELDS else not templates.build_ready(receipt,kind,args) if kind in templates.FIELDS else not army_ef.build_ready(receipt,kind,args) if kind in army_ef.QUALIFIED_FIELDS else not BILATERAL_ACTIONS[kind].matches_receipt(kind, args, receipt, posted=False) if kind in BILATERAL_ACTIONS else receipt.get("constructed_verified") is not True) or (False if kind in army_receipts.KINDS or kind in DIPLOMATIC_RELATION_ACTIONS else not diplomacy_actions.build_ready(receipt,args,country=tag) if kind in diplomacy_actions.FIELDS else not advisor.build_ready(receipt, args, country=tag) if kind in advisor.FIELDS else not trade.build_ready(receipt, args) if kind in trade.FIELDS else receipt.get("can_execute") is not True)
                    or (receipt.get("post_attempted") if kind in DIPLOMATIC_RELATION_ACTIONS else receipt.get("posted")) is not False):
                result.update(status="rejected", reason=receipt.get('error') or ("native army build did not verify its guarded non-posted construction receipt" if kind in army_receipts.KINDS else "native build did not verify a non-posted executable command"))
                record["build_receipts"].append({"proposal_index": index, "request_id": request_id, "receipt": copy.deepcopy(receipt)})
                _write(input_path, record)
                continue
            result["status"] = "built"
            record["build_receipts"].append({"proposal_index": index, "request_id": request_id, "receipt": copy.deepcopy(receipt)})
            accepted.append({**candidate, "resources": resources})
            _write(input_path, record)
        except NativeRpcError as error:
            result.update(status="transport_error", reason=str(error), outcome=error.outcome,
                          request_id=error.request_id)
            if not record.get("results") or record["results"][-1].get("index") != index:
                record.setdefault("results", []).append(result)
            record.update(status="transport_error", transport_error={"request_id": error.request_id,
                           "outcome": error.outcome, "message": str(error)})
            _write(input_path, record)
            raise
        except RuntimeError as error:
            if not record.get("results") or record["results"][-1].get("index") != index:
                record.setdefault("results", []).append(result)
            record.update(status="blocked", error=str(error))
            _write(input_path, record)
            raise
        except (ValueError, KeyError, TypeError) as error:
            result.update(status="rejected", reason=str(error))
            if not record.get("results") or record["results"][-1].get("index") != index:
                record.setdefault("results", []).append(result)
            _write(input_path, record)
    record["status"] = "built" if any(row.get("status") == "built" for row in record.get("results", [])) else "rejected"
    record["accepted_candidates"] = [{key: copy.deepcopy(value) for key, value in row["candidate"].items() if key != "resources"}
                                     for row in record.get("results", []) if row.get("status") == "built"]
    _write(input_path, record)
    record["system_notes"] = [
        "空军 mission_bit 是原生位掩码ID；未命名的位保持原始数字。已查询联队可使用原版可达空域；未查询者的航程与海军航程保持未知。任务设置不等于实际出动。",
        "air.region 只改地区分配，不会启用任务。",
        "navy.regions 修改整个父舰队的地区集合，影响记录中列出的全部兄弟特遣队。",
    ]
    _write(input_path, record)
    return copy.deepcopy(record)


def rebuild_proposed_observation(record):
    """Audit helper: reconstruct the exact proposed version from durable inputs."""
    if not isinstance(record, dict) or record.get("schema") != "iron.native-proposals.v1":
        raise ValueError("invalid native proposal record")
    base = record.get("base_observation")
    snapshot = record.get("native_snapshot")
    proposed = record.get("proposed_observation")
    if not isinstance(base, dict) or not isinstance(snapshot, dict) or not isinstance(proposed, dict):
        raise ValueError("proposal record lacks its base, native snapshot, or proposed observation")
    if record.get("base_identity") != {key: base.get(key) for key in ("match_id", "turn_id", "country", "date", "observation_id")}:
        raise ValueError("proposal record base identity does not match its frozen observation")
    _validate_base_snapshot(base, snapshot)
    from native_observation import merge_proposal_candidates
    rebuilt = merge_proposal_candidates(base, record)
    if rebuilt != proposed:
        raise ValueError("proposal record does not reconstruct its exact proposed observation")
    revision = record.get("revision", {})
    if (revision.get("base_observation_id") != base["observation_id"]
            or revision.get("proposed_observation_id") != proposed["observation_id"]
            or revision.get("added_candidate_ids") != proposed.get("proposal_revision", {}).get("added_candidate_ids")):
        raise ValueError("proposal record revision links are inconsistent")
    return rebuilt


def proposal_delivery(record):
    """The exact player-only result projection delivered by model_trial."""
    return {'schema': 'iron.native-proposals.v1',
        'base_identity': copy.deepcopy(record.get('base_identity')),
        'proposed_identity': copy.deepcopy(record.get('proposed_identity')),
        'accepted_candidates': copy.deepcopy(record.get('accepted_candidates', [])),
        'rejected_proposals': [{key: copy.deepcopy(row[key]) for key in ('index', 'proposal', 'reason') if key in row}
            for row in record.get('results', []) if row.get('status') == 'rejected'],
        'candidate_notes': [{'candidate_id': row['candidate']['id'], 'notes': copy.deepcopy(row['notes'])}
            for row in record.get('results', []) if row.get('status') == 'built' and row.get('notes')],
        'system_notes': copy.deepcopy(record.get('system_notes', [])),
        'coverage': {'proposed': len(record['proposals']), 'built': len(record.get('accepted_candidates', [])),
            'rejected': sum(row.get('status') == 'rejected' for row in record.get('results', []))}}
