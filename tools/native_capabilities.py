"""Report actual frozen player capabilities without loading or changing a game.

Software handlers, loaded native backends and published candidates are distinct.
The report is informational: existing callers retain their original contracts.
"""
from __future__ import annotations
import native_military_access_revoke_actions as access_revoke
import native_justification_actions as justification

import argparse
import copy
import json
from pathlib import Path

from native_game import MANAGEMENT_FIELDS, management_ready
from native_information import information_brief
from native_turn import FIELDS


def capability_report(observed):
    brief = information_brief(observed)  # Also verifies own-country/date binding.
    modules = {}
    for name, block in observed.get('management_native', {}).items():
        status = block.get('capabilities') or {}
        modules[name] = {'status': copy.deepcopy(status),
                         'runtime_ready': management_ready(name, status),
                         'candidate_coverage': copy.deepcopy(block.get('coverage'))}
    menus = observed.get('action_options', {})
    result = {'schema': 'iron.native-capabilities.v1', 'identity': copy.deepcopy(brief['identity']),
            'backend': 'native', 'runtime_modules': modules,
            'software_action_types': sorted(set(FIELDS) | set(MANAGEMENT_FIELDS)),
            'software_constraints': {'country_tag_regex': '[A-Z]{3}',
                                     'dynamic_alphanumeric_country_tags': 'not_supported_by_current_control_contract'},
            'published_candidates': {kind: len(rows) for kind, rows in menus.items()},
            'read_collections': copy.deepcopy(brief['query_index']),
            'order_constraints': copy.deepcopy(observed.get('management_order_constraints', [])),
            'limitations': copy.deepcopy(observed.get('unavailable', {})),
            'notice': 'A software handler is not a loaded backend; a ready backend is not proof that every target is legal. Candidate counts describe this frozen subset only.'}
    b=observed.get('management_native',{}).get('production_lifecycle',{})
    if b.get('state',{}).get('production_backend')=='native_production_v17':
        result['runtime_production_extended']={'enabled':True,'operation':'native_production_v17','status':copy.deepcopy(b.get('capabilities')),
            'read_only_refit':True,'mio_selection':False,'active_naval_mutation':False,'naval_request_guard':'exact_current_value'}
    if 'production_active_naval'in observed.get('management_native',{}):
        block=observed['management_native']['production_active_naval']
        result['runtime_active_naval_production']={'status':copy.deepcopy(block['capabilities']),'read_only_refit':True,'zero_work_allowed':True,'same_candidate_record':'production_active19/live_acceptance.json','scope':'active no-MIO; different-definition Set and ordinary Remove; exact work/crew guards'}
    if 'diplomacy_native' in observed:
        from native_diplomacy_context import summary
        result['runtime_diplomatic_inbox'] = summary(observed['diplomacy_native'], observed['country'], observed['date_raw'])
    if 'diplomacy_actions_native' in observed:
        import native_diplomacy_actions as diplomacy_actions
        b=observed['diplomacy_actions_native']
        result['runtime_diplomacy_actions']={'operation':diplomacy_actions.OPERATION,
            'enabled_actions':[kind for kind in diplomacy_actions.FIELDS if diplomacy_actions.enabled(b,kind)],
            'supported_action_types':['ask_military_access'],'all_action_types_complete':False,
            'send_verified_field':'local_queue_post_evidence_only','delivery_status':'unknown',
            'recipient_decision':'unknown','cost_raw':None,'cooldown_raw':None}
    if 'advisor_native' in observed:
        import native_advisor_actions as advisor
        block = observed['advisor_native']
        result['runtime_advisors'] = {'status': copy.deepcopy(block['capabilities']),
            'runtime_ready': advisor.ready(block['capabilities']), 'coverage': copy.deepcopy(block.get('coverage')),
            'resource_semantics': 'complete_PP_plus_signed_CP_allocation_and_intermediate_cap_clamp',
            'unsupported': 'nonempty_applied_scripts_or_resource_changing_or_dynamic_trait_modifiers',
            'live_validated_scope': block['capabilities'].get('live_validated_scope')}
    if 'trade_native' in observed:
        from native_trade_backend import for_block
        block = observed['trade_native']
        trade = for_block(block)
        result['runtime_resource_trade'] = {'status': copy.deepcopy(block['capabilities']),
            'runtime_ready': trade.ready(block['capabilities']), 'existing_manual_positive_adjust': True,
            'candidate_scope': 'all_initialized_normal_resource_pools' if block.get('backend') else 'selected_resource_initialized_normal_rows',
            'wire_identity': 'full_native_index_including_dynamic_entities',
            'lifecycle_new_cancel': trade.ready(block['capabilities']) if block.get('backend') else trade.lifecycle_ready(block.get('lifecycle_capabilities')),
            'lifecycle_status': copy.deepcopy(block.get('lifecycle_capabilities')),
            'validation_scope': copy.deepcopy(block['capabilities'].get('validated_scope'))}
    import native_army_ef_actions as army_ef
    import native_division_template_actions as templates
    import native_recruitment_actions as recruitment
    import native_logistics_construction_actions as logistics
    import native_division_template_edit_actions as template_edit
    if justification.BLOCK in observed:
        b=observed[justification.BLOCK]
        result["runtime_justification"]={"operation":justification.OPERATION,"runtime_ready":justification.ready(b["capabilities"]),"enabled_actions":list(justification.PROPOSALS),"scope":"single_state_unique_pair","cancel_cost_raw":None,"cooldown_raw":None}
    if access_revoke.BLOCK in observed:
        b=observed[access_revoke.BLOCK]
        result["runtime_military_access_revoke"]={"operation":access_revoke.OPERATION,"runtime_ready":access_revoke.ready(b["capabilities"]),"enabled_actions":[access_revoke.KIND],"cost_raw":None,"cooldown_raw":None}
    if template_edit.BLOCK in observed:
        block=observed[template_edit.BLOCK]
        result['runtime_division_template_edit']={'status':copy.deepcopy(block['capabilities']),
            'enabled':template_edit.enabled(block),'runtime_ready':template_edit.ready(block['capabilities']),
            'enabled_actions':list(template_edit.legacy.PROPOSALS) if template_edit.enabled(block) else [],
            'scope':'normally_deletable_unused_support_removal','normal_engine_qualification':'source_slot_Save_UpdateCan',
            'positive_cost_quote_live_validated':True,'same_date_save_required':True,'edit_or_recruitment_complete':False}
    if template_edit.in_use.BLOCK in observed:
        d=template_edit.in_use;b=observed[d.BLOCK]
        result['runtime_division_template_in_use']={'status':copy.deepcopy(b['capabilities']),'enabled':d.enabled(b),'runtime_ready':d.ready(b['capabilities']),'enabled_actions':list(d.PROPOSALS) if d.enabled(b) else [],'scope':'normal_editable_own_including_used','normal_engine_qualification':'source_slot_Save_UpdateCan','same_date_save_required':True,'resource_effects_verified':False,'manpower_free_pool_balance':'unknown'}
    if recruitment.BLOCK in observed:
        block=observed[recruitment.BLOCK]
        result['runtime_recruitment']={'status':copy.deepcopy(block['capabilities']),
            'runtime_ready':recruitment.ready(block['capabilities']),'enabled':recruitment.enabled(block),
            'enabled_actions':list(recruitment.PROPOSALS) if recruitment.enabled(block) else [],
            'same_date_save_required':True,'scope':'one_training_line_normal_location_remove_deploy',
            'series_length':'raw_not_interpreted','free_manpower_total':None}
    if logistics.BLOCK in observed:
        block=observed[logistics.BLOCK]
        result['runtime_logistics']={'status':copy.deepcopy(block['capabilities']),
            'runtime_ready':logistics.ready(block['capabilities']),'enabled':logistics.enabled(block),
            'enabled_actions':list(logistics.PROPOSALS) if logistics.enabled(block) else [],
            'same_date_save_required':True,'scope':'own_existing_ports_and_single_existing_rail_edge_plus_one_or_cancel',
            'normal_mode0':'prepend','completed':False,'cost':None,'refund':None}
    if templates.BLOCK in observed:
        block = observed[templates.BLOCK]
        result['runtime_division_templates'] = {'status': copy.deepcopy(block['capabilities']),
            'runtime_ready': templates.ready(block['capabilities']), 'enabled': templates.enabled(block),
            'enabled_actions': list(templates.PROPOSALS) if templates.enabled(block) else [],
            'quote': 'normal_engine_per_selected_target', 'xp_validation': 'exact_q15',
            'positive_cost_quote_live_validated': block['capabilities'].get('positive_cost_quote_live_validated', False),
            'same_date_save_required': True, 'edit_or_recruitment': False}
    for name,d in army_ef.DOMAINS.items():
        if d['block']in observed:
            status=observed[d['block']]['capabilities'];result['runtime_army_'+name]={'status':copy.deepcopy(status),'runtime_ready':d['module'].ready(status),'enabled_actions':list(d['module'].PROPOSALS) if d['module'].ready(status)else []}
    import native_air_navy_actions as sea_air
    for name,d in sea_air.DOMAINS.items():
        if d['block']in observed:
            b=observed[d['block']]
            result['runtime_'+name]={'operation':d['operation'],'status':copy.deepcopy(b['capabilities']),'runtime_ready':sea_air.ready(b['capabilities']),'enabled_actions':list(d['features']),'discovery':copy.deepcopy(b.get('port_discovery'))}
    if 'army_tree_native' in observed:
        import native_army_tree_actions as army_tree
        status=observed['army_tree_native']['capabilities']
        result['runtime_army_group_tree']={'status':copy.deepcopy(status),'runtime_ready':army_tree.ready(status),'last_child_removal_deletes_parent':True}
    if 'registered_army_native' in observed:
        import native_army_actions as army_org
        block=observed['registered_army_native']
        result['runtime_registered_armies']={'status':copy.deepcopy(block['capabilities']),
            'enabled_actions':[kind for kind in army_org.FIELDS if army_org.enabled(block,kind)],
            'lifecycle_experimental':False,
            'inventory_scope':'all_country_registered_groups_not_global_heap'}
    if 'organization_native' in observed:
        import native_organization_actions as organization
        status=observed['organization_native'].get('capabilities')
        result['runtime_organization']={'status':copy.deepcopy(status),'runtime_ready':organization.ready(status),
                                        'inventory_scope':'nonempty_armies_and_controlled_divisions','empty_armies_complete':False}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('observation', type=Path)
    parser.add_argument('--country', help='Select one country from an observations.json mapping')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    source = json.loads(args.observation.read_text(encoding='utf-8-sig'))
    if args.country:
        source = source[args.country]
    report = capability_report(source)
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding='utf-8')
    else:
        print(text)


if __name__ == '__main__': main()
