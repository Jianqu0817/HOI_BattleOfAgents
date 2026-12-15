"""Bound explicit management proposals by fresh native state and read-only builds.

Static catalogs describe targets, never their current legality. No posts live here.
"""
from __future__ import annotations

import copy
import re

from native_rpc import NativeRpcError
import native_production_actions as lifecycle
import native_production_backend as production_backend
import native_production_active_naval_actions as active_naval
import native_occupation_actions as occupation
import native_garrison_support_actions as support
import native_conditional_peace_actions as surrender

from native_game import (MANAGEMENT_FIELDS, MANAGEMENT_MODULES, BILATERAL_MODULES, BILATERAL_ACTIONS, NativeResultRejected, management_module,
                         management_payload, management_ready, management_action_ready, management_snapshot, construction_target_amount)

PROPOSAL_FIELDS = {
    **occupation.PROPOSALS,
    **support.PROPOSALS,
    **surrender.PROPOSALS,
    **lifecycle.PROPOSALS,
    **active_naval.PROPOSALS,
    'research.select': {'slot_id', 'technology'},
    'research.replace': {'slot_id', 'technology'},
    'focus.select': {'focus'},
    'production.factories': {'line_handle', 'delta'},
    'production.priority': {'line_handle', 'priority'},
    'politics.law': {'expected_idea', 'idea'},
    'construction.priority': {'line_handle', 'priority'},
    'construction.remove': {'line_handle', 'amount'},
    'construction.enqueue_state': {'state_id', 'building_type_id', 'amount'},
    'decision.select': {'decision'},
    'focus.continuous.select': {'focus'},
    'focus.continuous.drop': set(),
}


def validate_proposals(proposals, tags):
    if proposals is None: return {}
    if not isinstance(proposals, dict) or set(proposals) - set(tags):
        raise ValueError('management_proposals must map selected country tags to proposal lists')
    for rows in proposals.values():
        if not isinstance(rows, list) or len(rows) > 24:
            raise ValueError('each country permits at most 24 management proposals')
        for row in rows:
            if not isinstance(row, dict) or set(row) != {'type', 'args'} or row.get('type') not in PROPOSAL_FIELDS:
                raise ValueError('management proposal requires a supported type and args')
            if not isinstance(row['args'], dict) or set(row['args']) != PROPOSAL_FIELDS[row['type']]:
                raise ValueError('wrong management proposal fields')
    return proposals


def _one(rows, field, value):
    selected = [row for row in rows if row.get(field) == value]
    if len(selected) != 1: raise ValueError('proposal object is absent or ambiguous in native snapshot')
    return selected[0]


def capture_management(call, tag, date_raw, proposals, turn_id, *, extra_modules=(), native_production_extended=False, native_production_active_naval=False, occupied_targets=None, subject_scope=None, support_peers=None, peace_peers=None, process_identity=None):
    """call is capture's journaled (method, *args) adapter; use builds only."""
    if any(r["type"]in active_naval.FIELDS for r in proposals) and not native_production_active_naval:raise ValueError("active naval proposals require separate opt-in")
    for row in proposals:
        occupation.validate_proposal_scope(row["type"], row["args"], occupied_targets, subject_scope)
        support.validate_proposal_scope(row["type"], row["args"], support_peers)
        surrender.validate_proposal_scope(row["type"], row["args"], peace_peers)
    if occupied_targets is not None or subject_scope is not None:
        extra_modules = (*extra_modules, occupation.MODULE)
    peers = {support.MODULE: support_peers, surrender.MODULE: peace_peers}
    extra_modules = (*extra_modules, *(name for name, scope in peers.items() if scope is not None))
    result = {}
    # Preserve the original enabled-management capture contract. New native
    # modules are read only when requested explicitly, not just because code exists.
    modules = list(dict.fromkeys(('research_focus', 'production', 'politics', *extra_modules,
                                 *(management_module(row['type']) for row in proposals))))
    for module in modules:
        adapter=production_backend.for_plan({production_backend.FLAG:native_production_extended})
        operation = adapter.OPERATION if module==lifecycle.MODULE else MANAGEMENT_MODULES[module]
        capability = call('call', operation, 'status')
        block = {'capabilities': capability, 'candidates': [],
                 'coverage': {'mode': 'explicit_proposal_subset', 'exhaustive': False,
                              'proposed': 0, 'build_attempted': 0, 'accepted': 0},
                 'rejected_proposals': []}
        result[module] = block
        wanted = [(i, row) for i, row in enumerate(proposals) if management_module(row['type']) == module]
        block['coverage']['proposed'] = len(wanted)
        snapshot_only = (module in {"research_focus","politics"} and isinstance(capability,dict) and capability.get("operation")==operation
                         and capability.get("abi_ready") is True and capability.get("read_only") is True
                         and capability.get("snapshot_read") is True)
        if (not management_ready(module, capability) and not snapshot_only
                or module==lifecycle.MODULE and capability.get("operation")!=operation):
            block['coverage']['state'] = 'backend_not_ready'
            if wanted: raise RuntimeError('proposed management backend is not live ready: ' + module)
            continue
        verb = 'line_targets ' if module == 'construction_add' else ('inspect ' if module in {'research_focus', 'progression', 'research_replace'} else 'list ')
        if module == occupation.MODULE:
            raw = occupation.collect(tag, call('country_status', tag)["state"], occupied_targets,
                lambda peer: call('country_status', peer)["state"],
                lambda wire: call('call', operation, wire), include_catalog=True, features=capability,
                subject_scope=subject_scope)
        elif domain := BILATERAL_MODULES.get(module):
            if not peers[module] or not isinstance(process_identity, dict):
                raise ValueError("Bilateral native capture requires configured peers and session identity")
            raw = domain.collect(tag, call('country_status', tag)["state"], peers[module],
                lambda peer: call('country_status', peer)["state"],
                lambda wire: call('call', operation, wire), process_identity)
        else:
            try:
                raw = production_backend.collect(lambda op,wire:call('call',op,wire),tag) if module==lifecycle.MODULE and native_production_extended else call('call', operation, verb + tag)
            except NativeResultRejected as error:
                rejection = error.receipt["result"]
                # Legacy production requires a complete line inventory. A real
                # rejection leaves that domain unavailable, not the rest of this seat.
                if (module != "production" or wanted
                        or rejection.get("error") != "owned production snapshot unavailable"
                        or rejection.get("posted") is not False):
                    raise
                block["coverage"]["state"] = "snapshot_unavailable"
                block["unavailable_receipt"] = error.receipt
                continue
        if module == active_naval.MODULE:raw['catalog']=call('call',operation,'models '+tag)
        if module == 'construction_add': raw = {**raw, 'catalog': call('call', operation, 'building_catalog')}
        if module == lifecycle.MODULE and not native_production_extended: raw = {**raw, 'catalog': call('call', operation, 'models ' + tag)}
        state = management_snapshot(module, raw)
        if state.get('country') != tag or state.get('date_raw') != date_raw or state.get('paused') is not True:
            raise RuntimeError('native management snapshot country/date/pause mismatch')
        block['state'] = raw
        block['coverage']['state'] = 'native_snapshot'
        for index, proposal in wanted:
            kind = proposal['type']
            args = copy.deepcopy(proposal['args'])
            try:
                if not management_action_ready(kind, capability): raise ValueError('native action feature is not ready')
                args['expected_date'] = date_raw
                if kind in occupation.FIELDS: args = occupation.bind(kind, proposal["args"], state)
                elif domain := BILATERAL_ACTIONS.get(kind): args = domain.bind(kind, proposal["args"], state)
                elif kind in active_naval.FIELDS:args=active_naval.bind(kind,proposal["args"],state)
                elif kind in lifecycle.FIELDS:
                    args = adapter.bind(kind, proposal['args'], state)
                elif kind in {'research.select', 'research.replace'}:
                    args['expected_technology'] = _one(state.get('slots', []), 'slot_id', args['slot_id'])['technology']
                elif kind == 'focus.select': args['expected_focus'] = state['current_focus']
                elif kind == 'construction.enqueue_state':
                    args.update(expected_queue_count=len(state['lines']), expected_target_amount=construction_target_amount(state, args))
                elif kind.startswith(('production.', 'construction.')):
                    # Keep full typed native handles; an ID or GUI index is not a handle.
                    line = _one(state.get('lines', []), 'handle', args['line_handle'])
                    if kind == 'production.factories': args['expected_requested'] = line['requested_factories']
                    elif kind == 'construction.remove': args['expected_amount'] = line['amount_raw']
                    else: args['expected_priority'] = line['priority']
                elif kind == 'decision.select':
                    target = _one(state.get('decisions', []), 'id', args['decision'])
                    if target.get('cost_known') is not True: raise ValueError('native decision cost is unknown')
                    args.update(expected_pp_raw=state['political_power_raw'], expected_cost_raw=target['cost_raw'])
                elif kind.startswith('focus.continuous.'):
                    args.update(expected_regular_focus=state.get('regular_focus_id') or '-',
                                expected_continuous_focus=state.get('continuous_focus_id') or '-',
                                expected_pp_raw=state['political_power_raw'])
                else:
                    if any(not isinstance(args[k], str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,160}', args[k]) for k in ('expected_idea', 'idea')): raise ValueError('invalid law engine ID')
                    args['expected_pp_raw'] = state['political_power_raw']
                    quote = call('call', operation, f"law_quote {tag} {args['expected_idea']} {args['idea']}")
                    if quote.get('can_execute') is not True: raise ValueError('law quote CanExecute rejected')
                    args['expected_cost_raw'] = quote['cost_raw']
                op, payload = management_payload(tag, kind, args, build=True, production_adapter=adapter)
                from native_turn import NativeTurn
                NativeTurn.check_baseline({'id': 'proposal', 'kind': kind, **args}, state)
                block['coverage']['build_attempted'] += 1
                built = call('call', op, payload)
                valid = (BILATERAL_ACTIONS[kind].matches_receipt(kind, args, built, posted=False) if kind in BILATERAL_ACTIONS else
                         built.get('constructed_verified') is True and built.get('can_execute') is True and
                         built.get('posted') is False and (kind not in occupation.FIELDS or
                         occupation.matches_receipt(kind, args, built, posted=False)))
                if not valid:
                    raise ValueError('native build did not verify a non-posted executable command')
                block['candidates'].append({'id': f'{turn_id}-{tag}-mgmt-{index + 1}', 'type': kind, 'args': args,
                    'evidence': {'country': tag, 'date_raw': date_raw, 'guard_verified': True, 'can_execute': True}})
                block['coverage']['accepted'] += 1
            except NativeRpcError:
                raise
            except (ValueError, RuntimeError) as error:
                block['rejected_proposals'].append({'proposal': copy.deepcopy(proposal), 'reason': str(error)})
    return result


def native_query_collections(blocks):
    """Complete native inventories, kept out of the compact player summary."""
    result = {}
    for module, block in blocks.items():
        raw = block.get('state')
        state = management_snapshot(module, raw) if isinstance(raw, dict) else None
        result['native_' + module + '_state'] = [dict(copy.deepcopy(state), id=module)] if state else None
        if module == lifecycle.MODULE:
            result['native_production_lifecycle_lines'] = [dict(copy.deepcopy(r), id=r['handle']) for r in state['lines']] if state else None
            result['native_production_models'] = [dict(copy.deepcopy(r), id=r['handle']) for r in state.get('models', [])] if state else None
            if state and state.get('production_backend'):
                result['native_production_efficiency']=[dict(copy.deepcopy(r),id=r['line_handle'])for r in state.get('efficiency',{}).get('lines',[])]
                result['native_production_mios']=[dict(copy.deepcopy(r),id=r['handle'],eligibility_variant_handle=state.get('mio_runtime_inventory',{}).get('variant_handle'))for r in state.get('mio_runtime_inventory',{}).get('organisations',[])]
                result['native_production_mio_assignments']=[dict(copy.deepcopy(r),id=r.get('line_handle'))for r in state.get('line_assignments',[])]
                result['native_production_refits']=[dict(copy.deepcopy(r),id=r['handle'])for r in state.get('lines',[])if r.get('native_type')==71]
        elif module==active_naval.MODULE:
            result['native_active_naval_work']=[dict(copy.deepcopy(r),id=r['handle'])for r in state.get('lines',[])if r.get('native_type')==57] if state else None
            result['native_active_naval_models']=[dict(copy.deepcopy(r),id=r['handle'])for r in state.get('models',[])if r.get('factory_category')=='naval'] if state else None
        elif module == occupation.MODULE:
            result['native_occupation_targets'] = [dict(row, id=tag) for tag, row in state['targets'].items()
                                                   if row['active_states'] > 0] if state and not state.get("subject_only") else None
            subjects = state.get("subjects") if state else None
            if subjects is not None:
                result['native_release_targets'] = [dict(row, id=tag) for tag, row in subjects["release"].items()
                                                    if row["state_ids"]]
                promotion = subjects.get("promotion")
                if promotion is not None:
                    result['native_own_autonomy_promotion'] = [dict(promotion, id=promotion["overlord"])]
                if "reduction" in subjects:
                    result['native_overlord_autonomy_reduction'] = [
                        {"id": tag, **{key: info[key] for key in ("current_level", "next_level", "cost_raw", "owned_states")}}
                        for tag, info in subjects["reduction"].items()]
            result['native_occupation_policy_keys'] = [{"id": key} for key in state["policy_keys"]] if state and "policy_keys" in state else None
            result['native_occupation_states'] = ([{"id": f"{tag}:{sid}", "target": tag, "state_id": int(sid), **scoped}
                for tag, row in state["targets"].items() for sid, scoped in row.get("states", {}).items()]
                if state and block.get("capabilities", {}).get(occupation.FEATURES[occupation.STATE_LAW]) else None)
            result['native_garrison_template_candidates'] = (
                [{"id": f"52:{tid}", "template": {"type": 52, "id": tid}} for tid in state["template_ids"]]
                if state and "template_ids" in state else None)
        elif module == 'research_replace': result['native_replace_research_slots'] = [dict(copy.deepcopy(r), id=r['slot_id']) for r in state['slots']] if state else None
        elif module == 'research_focus':
            result['native_research_slots'] = [dict(copy.deepcopy(r), id=r['slot_id']) for r in state['slots']] if state else None
            result['native_focus'] = [{'id': state['current_focus'], 'current_focus': state['current_focus']}] if state else None
        elif module == 'production': result['native_production_lines'] = [dict(copy.deepcopy(r), id=r['handle']) for r in state['lines']] if state else None
        elif module == 'construction_add':
            result['native_construction_targets'] = [dict(copy.deepcopy(r), id=r['handle']) for r in state.get('lines', [])] if state else None
            result['native_building_types'] = [dict(copy.deepcopy(r), id=r['building_type_id']) for r in state.get('buildings', [])] if state else None
        elif module == 'construction': result['native_construction_lines'] = [dict(copy.deepcopy(r), id=r['handle']) for r in state['lines']] if state else None
        elif module == 'politics': result['native_laws'] = copy.deepcopy(state.get('laws')) if state else None
        elif module == 'decisions': result['native_decisions'] = copy.deepcopy(state.get('decisions')) if state else None
        elif module == 'progression': result['native_continuous_focuses'] = copy.deepcopy(state.get('continuous_focuses')) if state else None
    return result
