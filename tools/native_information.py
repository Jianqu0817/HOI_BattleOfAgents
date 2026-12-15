"""Player-scoped information and bounded queries over frozen observations.

No game client, save selection, or model transport lives here. Unknown stays None.
"""
import argparse
import native_military_access_revoke_actions as access_revoke
import native_military_access_granted_revoke as granted_revoke
import native_diplomatic_guarantee_revoke as guarantee
import native_diplomatic_guarantee_create as guarantee_create
import native_diplomatic_improve_relations as improve_relations
import own_railway_topology as railway
import native_air_telemetry as air_telemetry
import native_air_combat_report as air_combat
import native_air_region_coverage as air_coverage
import native_justification_actions as justification
import copy
import native_division_template_actions as templates
import native_recruitment_actions as recruitment
import native_logistics_construction_actions as logistics_build
import native_division_template_edit_actions as template_edit
import json
from collections import Counter
from pathlib import Path

from army_actions import many, items, ident, divisions
from naval_air_actions import air_wings

IDENTITY = ('match_id', 'turn_id', 'country', 'date', 'observation_id')


def equipment_rows(value):
    return [{'equipment_id': ident(r.get('id')), 'amount': r.get('amount')}
            for r in many((value or {}).get('equipment')) if isinstance(r, dict)]


def native_snapshot_date(snapshot):
    """Accept the established capture shape and legacy direct fixtures."""
    if snapshot is None:return None
    control=snapshot.get('control',{});control=control.get('state',control)
    values=[value for value in (snapshot.get('state_date_raw'),snapshot.get('date_raw'),control.get('date_raw'))if value is not None]
    if values and any(value!=values[0]for value in values[1:]):raise ValueError('Conflicting native snapshot dates')
    return values[0]if values else None


def information_from_parsed(parsed, country, *, matched_ids=None, previous=None, native_snapshot=None, unit_requirements=None, tactics_native=None, tactic_names=None, railway_neighbors_native=None, native_supply_flows=None, native_supply_hubs=None, native_supply_availability=None, native_equipment_needs=None, native_model_labels=None, battle_information_native=None, battle_unit_modifiers_native=None, country_intelligence_native=None, native_world=None, air_superiority_native=None, division_equipment_native=None, visible_land_contacts_native=None, own_railway_topology_native=None, air_telemetry_native=None, air_region_coverage_native=None, air_combat_report_native=None):
    expected_native_date=native_snapshot_date(native_snapshot)
    if native_snapshot is not None and native_snapshot.get('date') != parsed.get('date'):
        raise ValueError('Information save date does not match native snapshot')
    own = parsed['countries'][country]
    owned = {uid for uid, unit in divisions(own).items() if unit.get('logical_country', country) == country}
    if matched_ids is not None:
        owned &= set(matched_ids)
    from m0_probe import save_game_hours
    if previous and (previous.get('country') != country or save_game_hours(previous['date']) >= save_game_hours(parsed['date'])):
        raise ValueError('Information baseline must be earlier and own-country')
    old = {(r['battle_id'], r['role']): r for r in ((previous or {}).get('battles') or [])}
    battles = []
    for battle in many(parsed.get('combat', {}).get('land_combat')):
        for side in ('attacker', 'defender'):
            data = battle.get(side, {})
            members = {ident(r) for r in many(data.get('unit'))} & owned
            if not members:
                continue
            # Side-wide logs can include allies: only disclose an exactly own-tag log.
            log = data.get('log', {}).get('combat_side_data', {})
            scoped = set(items(log.get('tags'))) == {country}
            losses = {'scope': 'own_country' if scoped else 'unknown_mixed_or_missing_tags',
                      'period': 'battle_log_cumulative',
                      'manpower_lost': log.get('manpower_lost') if scoped else None,
                      'equipment_lost': equipment_rows(log['equipment_lost']) if scoped and 'equipment_lost' in log else None}
            row = {'battle_id': ident(battle.get('id')), 'province_id': battle.get('location'),
                   'role': side, 'terrain': battle.get('terrain'), 'own_division_ids': sorted(members),
                   'front_ids': sorted({ident(r) for r in many(data.get('front'))} & members) if 'front' in data else None,
                   'reserve_ids': sorted({ident(r) for r in many(data.get('reserves'))} & members) if 'reserves' in data else None,
                   'tactic_id_raw': data.get('tactic'), 'duration_raw': battle.get('duration'),
                   'losses': losses, 'loss_delta_since_previous': None}
            before = old.get((row['battle_id'], side), {})
            prior_loss = before.get('losses', {})
            if (scoped and prior_loss.get('scope') == 'own_country'
                    and type(losses['manpower_lost']) in (int, float)
                    and type(prior_loss.get('manpower_lost')) in (int, float)
                    and losses['manpower_lost'] >= prior_loss['manpower_lost']
                    and type(before.get('duration_raw')) in (int, float)
                    and row['duration_raw'] >= before['duration_raw']):
                row['loss_delta_since_previous'] = {'manpower_lost': losses['manpower_lost'] - prior_loss['manpower_lost'],
                                                     'from_date': previous['date'], 'to_date': parsed['date']}
            battles.append(row)
    if tactics_native is not None:
        from own_tactics import resolve_own_battle_tactics
        battles = resolve_own_battle_tactics(battles, tactics_native, expected_native_date, names=tactic_names)
    fuel = own.get('fuel_status', {})
    old_fuel = (previous or {}).get('resources', {}).get('fuel', {}).get('amount')
    amount = fuel.get('fuel')
    production = own.get('production', {})
    stocks = equipment_rows(production.get('equipments')) if 'equipments' in production else None
    air = []
    native_air = None if native_snapshot is None else {r['id']: r for r in native_snapshot.get('air', {}).get('units', [])}
    for uid, source in air_wings(parsed, country).items():
        if native_air is not None and uid not in native_air: continue
        mission = source['wing'].get('mission', {})
        fresh = native_air is None or (native_air[uid]['current'] == mission.get('type', 0) and (native_air[uid].get('region') or None) == (mission.get('strategic_region') or None))
        mission_mask = mission.get('type', 0)
        cached_report = (fresh and type(mission_mask) is int and mission_mask > 0 and not mission_mask & 2048
                         and mission.get('active') is True and bool(mission.get('strategic_region')))
        air.append({'id': uid, 'saved_order_matches_native': fresh, 'planes': source['wing'].get('count'),
                    'performance_source': 'saved_last_calculation' if cached_report else None,
                    **{k: mission.get(k) if fresh else None for k in ('type', 'active', 'strategic_region', 'missions_done')},
                    **{k: mission.get(k) if cached_report else None for k in ('executing_mission', 'effectiveness',
                          'effective_planes_count', 'effective_air_superiority')}})
    result = {'schema': 'iron.own-information.v1', 'country': country, 'date': parsed['date'],
            'source': {'kind': 'matching_text_save', 'scope': 'own_only'},
            'battles': battles if 'combat' in parsed else None,
            'air_execution': air if 'strategic_air' in parsed else None,
            'resources': {'fuel': {'amount': amount, 'capacity': fuel.get('max_fuel'),
                                  'delta_since_previous': amount - old_fuel if type(amount) in (int,float) and type(old_fuel) in (int,float) else None,
                                  'comparison_date': previous.get('date') if previous else None},
                          'equipment_stockpile': stocks},
            'economy': {'production_lines': [dict(kind=kind, **{k: r.get(k) for k in ('id','active_factories','requested_factories','equipment_variant_index')})
                         for kind in ('military_lines','naval_lines','general_lines') for r in many(production.get(kind))],
                        'research_slot_count': own.get('research_slot'),
                        'focus_progress_raw': own.get('focus', {}).get('progress')},
            'units_notice': '组织度、兵力、补给为原始量，不是百分比；损失为本战斗日志累计，缺失不是零；战斗消失不代表胜利。',
            'unavailable': ['enemy_visibility', 'live_combat_modifiers', 'supply_network_bottlenecks',
                            'equipment_template_deficits', 'naval_effect_reports', 'new_economic_actions']}
    if battle_information_native is not None:
        from own_battle_information import battle_information_rows
        result['native_battle_widths'] = battle_information_rows(battle_information_native, country, expected_native_date)
    if battle_unit_modifiers_native is not None:
        from own_battle_unit_modifiers import modifier_rows
        result['native_battle_unit_modifiers'] = modifier_rows(battle_unit_modifiers_native, country, expected_native_date)
    if division_equipment_native is not None:
        from native_division_equipment import COLLECTION, project
        result[COLLECTION] = project(division_equipment_native, country, expected_native_date, own, owned)
        if any(row['availability'] == 'available' for row in result[COLLECTION]):
            result['unavailable'] = ['equipment_deficits_outside_selected_owned_divisions'
                                     if name == 'equipment_template_deficits' else name
                                     for name in result['unavailable']]
    if air_region_coverage_native is not None:
        result[air_coverage.COLLECTION] = air_coverage.project(
            air_region_coverage_native, country, expected_native_date, native_air=native_snapshot['air'], parsed=parsed)
    if air_telemetry_native is not None:
        result[air_telemetry.COLLECTION] = air_telemetry.project(
            air_telemetry_native, country, expected_native_date, native_air=native_snapshot['air'], parsed=parsed)
    if air_combat_report_native is not None:
        result[air_combat.COLLECTION] = air_combat.project(air_combat_report_native, parsed, country, expected_native_date)
    if air_superiority_native is not None:
        from native_air_superiority import COLLECTION, project
        result[COLLECTION] = project(air_superiority_native, country, expected_native_date)
    if country_intelligence_native is not None:
        from country_intelligence import intelligence_rows
        result['native_country_intelligence'] = intelligence_rows(country_intelligence_native, country, expected_native_date)
        result['unavailable'] = [name for name in result['unavailable'] if name != 'enemy_visibility']
        result['unavailable'].append('enemy_unit_contacts_and_exact_foreign_force_state')
    if visible_land_contacts_native is not None:
        import native_visible_contacts as contacts
        result[contacts.COLLECTION] = contacts.project(visible_land_contacts_native, country, expected_native_date,
                                                       previous=previous)
        result['unavailable'] = [name for name in result['unavailable']
                                 if name not in ('enemy_visibility', 'enemy_unit_contacts_and_exact_foreign_force_state')]
        result['unavailable'].extend(('enemy_contacts_outside_selected_visible_provinces', 'exact_foreign_force_state'))
    if parsed.get('logistics_requested') or 'supply_system_2' in parsed:
        from own_logistics import logistics_from_parsed
        result['logistics'] = logistics_from_parsed(parsed, country, matched_ids=owned, unit_requirements=unit_requirements,
            railway_neighbors_native=railway_neighbors_native, expected_date_raw=expected_native_date, native_world=native_world)
    if own_railway_topology_native is not None:
        if 'logistics' not in result:
            raise ValueError('Own railway topology needs the same-hour logistics save')
        edges = railway.project(parsed, own_railway_topology_native, country, expected_native_date, native_world=native_world)
        result['logistics']['query_collections'][railway.TARGETS] = edges
        result['logistics']['summary'][railway.TARGETS] = len(edges)
    if any(value is not None for value in (native_supply_flows, native_supply_hubs,
                                           native_supply_availability, native_equipment_needs)):
        from own_native_logistics import native_logistics_collections
        if 'logistics' not in result:
            raise ValueError('Native logistics supplement requires opted-in logistics context')
        collections = native_logistics_collections(country, expected_native_date,
            supply_flows=native_supply_flows, supply_hubs=native_supply_hubs,
            supply_availability=native_supply_availability,
            equipment_needs=native_equipment_needs, model_labels=native_model_labels)
        result['logistics']['query_collections'].update(collections)
        result['logistics']['summary'].update({key:len(value) for key,value in collections.items()})
        if native_supply_hubs is not None:
            result['unavailable'] = ['supply_bottlenecks_outside_selected_hubs'
                                     if name == 'supply_network_bottlenecks' else name
                                     for name in result['unavailable']]
    return result


def _collections(observed):
    tag = observed['country']
    info = observed.get('information_context') or {}
    if info and (info.get('country') != tag or info.get('date') != observed['date']):
        raise ValueError('Information context belongs to another country/date')
    # Explicit allowlist: never recursively return arbitrary observation fields.
    units = [copy.deepcopy(r) for r in observed.get('divisions', []) if r.get('country', tag) == tag and r.get('logical_country', tag) == tag]
    own_ids = {r['id'] for r in units}
    battles = copy.deepcopy(info.get('battles'))
    if battles is not None:
        battles = [r for r in battles if set(r.get('own_division_ids', [])) <= own_ids]
    zones = [{'province_id': p, 'division_ids': [r['id'] for r in units if r.get('location') == p]}
             for p in sorted({r['location'] for r in units})]
    force = observed.get('naval_air', {}).get('force_context') or {}
    if force and (force.get('country') != tag or force.get('date') != observed['date']):
        raise ValueError('Force context belongs to another country/date')
    resources = info.get('resources', {})
    result = {'units': units, 'battles': battles, 'theaters': zones,
            'resources': [{'category': 'fuel', 'value': copy.deepcopy(resources.get('fuel'))}] if info else None,
            'equipment': copy.deepcopy(resources.get('equipment_stockpile')),
            'air': copy.deepcopy(info.get('air_execution')),
            'air_inventory': copy.deepcopy(force.get('air_wings')),
            'navy': copy.deepcopy(force.get('task_forces')),
            'economy': ([{'category': 'overview', 'research_slot_count': info['economy'].get('research_slot_count'), 'focus_progress_raw': info['economy'].get('focus_progress_raw')}] + copy.deepcopy(info['economy'].get('production_lines', []))) if 'economy' in info else None,
            'actions': [copy.deepcopy(r) for rows in observed.get('action_options', {}).values() for r in rows]}
    from native_visible_contacts import COLLECTION as VISIBLE_CONTACTS
    for collection in ('native_battle_widths', 'native_battle_unit_modifiers', 'native_country_intelligence',
                       'native_air_superiority', 'native_division_equipment', VISIBLE_CONTACTS, air_telemetry.COLLECTION, air_coverage.COLLECTION, air_combat.COLLECTION):
        if collection not in info:
            continue
        values = info[collection]
        if not isinstance(values, list):
            raise ValueError(collection + ' must be a known list when requested')
        own_values = [copy.deepcopy(r) for r in values if r.get('country') == tag]
        if any(r.get('date_raw') != observed['date_raw'] for r in own_values):
            raise ValueError(collection + ' belongs to another frozen date')
        result[collection] = own_values
    management = info.get('country_management')
    if management is not None:
        if management.get('country') != tag or management.get('date') != observed['date']:
            raise ValueError('Country management belongs to another country/date')
        for name, values in management.get('query_collections', {}).items():
            key = 'management_' + name
            if values is not None and not isinstance(values, list):
                raise ValueError('Country management query collection must be a list or unknown')
            result[key] = [copy.deepcopy(r) for r in values if r.get('country', tag) == tag] if values is not None else None
    systems = info.get('country_systems')
    if systems is not None:
        if systems.get('country') != tag or systems.get('date') != observed['date']:
            raise ValueError('Country systems belongs to another country/date')
        for name, values in systems.get('query_collections', {}).items():
            if values is not None and not isinstance(values, list):
                raise ValueError('Country systems collection must be a list or unknown')
            result['systems_' + name] = [copy.deepcopy(r) for r in values if r.get('country', tag) == tag] if values is not None else None
    logistics = info.get('logistics')
    if logistics is not None:
        if logistics.get('country') != tag or logistics.get('date') != observed['date']:
            raise ValueError('Logistics belongs to another country/date')
        from own_native_logistics import HUB_INPUT, AVAILABILITY_INPUT
        for name, values in logistics.get('query_collections', {}).items():
            if values is not None and not isinstance(values, list):
                raise ValueError('Logistics query collection must be a list or unknown')
            own = [copy.deepcopy(r) for r in values if r.get('country') == tag] if values is not None else None
            if name in (HUB_INPUT, AVAILABILITY_INPUT, railway.TARGETS) and any(
                    r.get('date_raw') != observed['date_raw'] for r in own or ()):
                raise ValueError('Native supply belongs to another frozen date')
            result['logistics_' + name] = own
    if 'management_native' in observed:
        from management_candidates import native_query_collections
        from native_game import management_snapshot
        for module, block in observed['management_native'].items():
            raw = block.get('state')
            state = management_snapshot(module, raw) if isinstance(raw, dict) else None
            if state and (state.get('country') != tag or state.get('date_raw') != observed['date_raw']):
                raise ValueError('Native management query state belongs to another country/date')
        result.update(native_query_collections(observed['management_native']))
        labels = info.get('production_model_labels')
        if labels is not None:
            if labels.get('country') != tag or labels.get('date') != observed['date']:
                raise ValueError('production model labels belong to another country/date')
            by_id = {row['id']: row for row in labels['rows']}
            for row in (result.get('native_production_models') or [])+(result.get('native_active_naval_models') or []):
                row['label'] = copy.deepcopy(by_id.get(row['handle']))
    if 'diplomacy_native' in observed:
        from native_diplomacy_context import COLLECTION, inbox
        result[COLLECTION] = [{**row, 'id': row['incoming_handle'], 'type': row['action_type']}
                              for row in inbox(observed['diplomacy_native'], tag, observed['date_raw'])['requests']]
    if 'diplomacy_actions_native' in observed:
        b=observed['diplomacy_actions_native']
        result['native_diplomacy_outgoing']=[dict(id=tag,recipient=tag,**copy.deepcopy(pair),
            historical_submission_sources=copy.deepcopy(b.get('outgoing_target_index',{}).get('targets',{}).get(tag,[])),
            historical_target_index_schema=b.get('outgoing_target_index',{}).get('schema'))
            for tag,pair in b.get('outgoing',{}).items()]
        if 'inbox' in b:result['native_diplomacy_pending']=[dict(id=r['incoming_handle'],**copy.deepcopy(r)) for r in b['inbox']['requests']]
    if 'advisor_native' in observed:
        from native_advisor_actions import collections
        result.update(collections(observed['advisor_native'], tag, observed['date_raw']))
    if 'trade_native' in observed:
        from native_trade_backend import for_block
        result.update(for_block(observed['trade_native']).collections(observed['trade_native'], tag, observed['date_raw']))
    import native_air_navy_actions as sea_air
    for domain_name,d in sea_air.DOMAINS.items():
        if d['block']in observed:
            rows=sea_air.collections(observed[d['block']],tag,observed['date_raw'])
            if isinstance(rows,dict):result.update(rows)
            else:result['native_'+domain_name]=rows
            if domain_name=='navy_home':result['native_navy_home_ports']=copy.deepcopy(observed[d['block']].get('ports',[]))
            if domain_name == 'air_lifecycle' and 'deployment' in observed[d['block']]:
                deploy = observed[d['block']]['deployment']
                result['native_air_deployment_bases'] = copy.deepcopy(deploy['bases'])
                result['native_air_deployment_aircraft'] = copy.deepcopy(deploy['aircraft'])
            if domain_name == 'air_transfer':
                block = observed[d['block']]
                result['native_air_transfer_bases'] = copy.deepcopy(block.get('bases', []))
                if block.get(sea_air.GROUND_VERSION) == 1:
                    for row in rows:
                        try:
                            sea_air.transfer.stationary_ground_wing(block, tag, observed['date_raw'], row.get('wing_id'))
                        except ValueError:
                            row['ground_orders_ready'] = False
                        else:
                            row['ground_orders_ready'] = True
    import native_army_ef_actions as army_ef
    if justification.BLOCK in observed:result.update(justification.collections(observed[justification.BLOCK],tag,observed["date_raw"]))
    if access_revoke.BLOCK in observed:result.update(access_revoke.collections(observed[access_revoke.BLOCK],tag,observed["date_raw"]))
    if granted_revoke.BLOCK in observed:
        result.update(granted_revoke.collections(observed[granted_revoke.BLOCK], tag, observed["date_raw"]))
    for domain in (guarantee, guarantee_create, improve_relations):
        if domain.BLOCK in observed:
            result.update(domain.collections(observed[domain.BLOCK], tag, observed["date_raw"]))
    for d in template_edit.DOMAINS:
        if d.BLOCK in observed:result.update(d.collections(observed[d.BLOCK],tag,observed['date_raw']))
    if recruitment.BLOCK in observed:result.update(recruitment.collections(observed[recruitment.BLOCK],tag,observed["date_raw"]))
    if logistics_build.BLOCK in observed:result.update(logistics_build.collections(observed[logistics_build.BLOCK],tag,observed["date_raw"]))
    if templates.BLOCK in observed:result.update(templates.collections(observed[templates.BLOCK],tag,observed["date_raw"]))
    for d in army_ef.DOMAINS.values():
        if d['block']in observed:result.update(army_ef.collections(d,observed[d['block']],tag,observed['date_raw']))
    if 'army_tree_native' in observed and 'registered_army_native' not in observed:
        from native_army_actions import collections
        result.update(collections(observed['army_tree_native'],tag,observed['date_raw']))
    if 'registered_army_native' in observed:
        from native_army_actions import collections
        result.update(collections(observed['registered_army_native'],tag,observed['date_raw']))
    if 'organization_native' in observed:
        from native_organization_actions import collections
        result.update(collections(observed['organization_native'].get('state'),tag,observed['date_raw']))
    return result


def frozen_query(observed, identity, query, *, maneuver_review=False):
    if set(identity) != set(IDENTITY) or any(identity[k] != observed[k] for k in IDENTITY):
        raise ValueError('Frozen query identity does not match bound observation')
    if not isinstance(query, dict): raise ValueError('Query must be an object')
    if set(query) - {'collection','ids','province_id','offset','limit','action_type'}:
        raise ValueError('Unsupported query fields')
    collection = query.get('collection')
    rows = _collections(observed)
    if collection not in rows:
        raise ValueError('Unknown query collection')
    offset, limit = query.get('offset', 0), query.get('limit', 20)
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 50:
        raise ValueError('Pagination requires offset >= 0 and limit 1..50')
    values = rows[collection]
    if values is not None:
        if 'ids' in query:
            if not isinstance(query['ids'], list): raise ValueError('ids must be a list')
            if collection == 'native_air_superiority':
                values = [r for r in values if r['region_id'] in query['ids']]
            else:
                values = [r for r in values if r.get('id', r.get('battle_id', r.get('equipment_id'))) in query['ids']]
        if 'province_id' in query:
            province = query['province_id']
            if collection == railway.COLLECTION:
                if type(province) is not int or province <= 0:
                    raise ValueError('Railway endpoint filter requires a positive province ID')
                values = [row for row in values if province in (row['province_a'], row['province_b'])]
            else:
                values = [r for r in values if r.get('location', r.get('province_id')) == province]
        if 'action_type' in query:
            values = [r for r in values if r.get('type') == query['action_type']]
    total = len(values) if values is not None else None
    result = {'identity': copy.deepcopy(identity), 'source': 'frozen_own_observation', 'collection': collection,
            'availability': 'available' if values is not None else 'unknown', 'total': total,
            'offset': offset, 'limit': limit, 'rows': values[offset:offset+limit] if values is not None else None,
            'next_offset': offset+limit if total is not None and offset+limit < total else None}
    if maneuver_review and collection == 'actions':
        from maneuver_review import add_route_notes
        add_route_notes(result, observed, result['rows'], rows['units'])
    return result


def query_bundle(observed, queries, *, maneuver_review=False):
    if not isinstance(queries, list) or len(queries) > 3:
        raise ValueError('Frozen query round requires at most three queries')
    identity = {key: observed[key] for key in IDENTITY}
    return {'identity': identity, 'requests': copy.deepcopy(queries),
            'results': [frozen_query(observed, identity, query, maneuver_review=maneuver_review) for query in queries],
            'notice': '仅供本国的冻结只读明细；未执行任何动作。后续页可用冻结查询CLI完整取得。'}


def native_request_queries(observed, queries, show):
    """Bound v2 maneuver query recovery to the first three frozen reads."""
    from player_change_review import maneuver_only
    bounded = maneuver_only(show) and show.get('command_review_version') == 'v2'
    overflow = isinstance(queries, list) and len(queries) > 3 and bounded
    bundle = query_bundle(observed, queries[:3] if overflow else queries,
                          maneuver_review=show.get('maneuver_review', False))
    if overflow:
        bundle['not_executed'] = copy.deepcopy(queries[3:])
        bundle['notice'] += ' 本轮只读查询最多三项，已按原顺序执行前三项；not_executed 列出未执行项，不代表查询无结果。'
    return bundle


def execution_summary(entry, *, observed=None):
    """Keep the nested order identity and effect state, not its guard snapshots."""
    from command_review import STOP_KIND, selected_stop_receipt
    action = entry.get('action', {})
    args = {k: copy.deepcopy(v) for k, v in action.get('args', {}).items()
            if not k.startswith('expected_')}
    if 'units' in args:
        args['units'] = [{k: row[k] for k in ('unit_id', 'source') if k in row}
                         for row in args['units']]
    resources={}
    if action.get('type') == STOP_KIND:
        resources = selected_stop_receipt(action, entry)
        if observed is not None:
            from battle_review_brief import add_selected_stop_combat
            add_selected_stop_combat(resources, observed)
    if action.get('type') in logistics_build.FIELDS:
        args={k:copy.deepcopy(action.get('args',{}).get(k))for k in logistics_build.PROPOSALS[action['type']]}
        resources=dict(created_logistics=copy.deepcopy(entry.get('created_logistics')),completed=False,cost=None,refund=None,
                       removed_saved_line=copy.deepcopy(entry.get('logistics_impact',{}).get('removed_saved_line')))
        terminal = entry.get('logistics_terminal')
        if isinstance(terminal, dict):
            resources.update(construction_status=terminal.get('status', 'unknown'),
                             completed=terminal.get('verified') is True and terminal.get('completed') is True,
                             target_level=terminal.get('target_level'), actual_level=terminal.get('actual_level'))
        impact = entry.get('logistics_impact', {})
        if impact.get('normal_cic_reallocation_verified') is True:
            ledger = impact['allocation_ledger']
            changes = [row for row in ledger['rows'] if row.get('delta') and
                       (row['delta'].get('active_factories') or row['delta'].get('speed') not in ('0', '0.0'))]
            resources['factory_reallocation'] = {
                'verified': True, 'active_before': ledger['total_active_factories_before'],
                'active_after': ledger['total_active_factories_after'], 'changed_line_count': len(changes),
                'preview': copy.deepcopy(changes[:4])}
    if action.get('type') in recruitment.FIELDS:
        args={k:copy.deepcopy(action.get('args',{}).get(k)) for k in recruitment.PROPOSALS[action['type']]}
        resources=dict(created_recruitment=copy.deepcopy(entry.get('created_recruitment')),
            equipment_conservation_verified=entry.get('equipment_conservation_verified',False),
            equipment_accounting_status=entry.get('recruitment_impact',{}).get('equipment_accounting_status','unknown'),
            free_manpower_total=None,free_manpower_status='unknown',effect_scope=entry.get('effect_scope'))
    if action.get('type') in template_edit.in_use.FIELDS:
        args={k:copy.deepcopy(action.get('args',{}).get(k)) for k in template_edit.in_use.PROPOSALS[action['type']]}
        resources=dict(resource_effects_verified=entry.get('resource_effects_verified',False),actual_allocation_changed=entry.get('actual_allocation_changed'),
            equipment_total_changes=[r for r in entry.get('equipment_ledger',{}).get('models',[]) if r.get('exact_delta')!=0],
            equipment_exact_conservation=entry.get('equipment_ledger',{}).get('exact_conservation'),
            manpower_balance=entry.get('manpower_ledger',{}).get('full_manpower_balance','unknown'),manpower_by_tag=entry.get('manpower_ledger',{}).get('by_tag'))
    for domain in (guarantee, guarantee_create):
        if action.get('type') == domain.KIND:
            args = {'recipient': args['recipient']}
            resources = {domain.MODULE: copy.deepcopy(entry.get(domain.MODULE))}
    if action.get('type') in improve_relations.KINDS:
        args = {'recipient': args['recipient']}
        resources = {'diplomatic_improve_relations': copy.deepcopy(entry.get('diplomatic_improve_relations'))}
    from native_air_navy_actions import PROJECT_SETTINGS, navy_exercise, scientific_project
    if action.get('type') in navy_exercise.FIELDS:
        args = {key: args[key] for key in navy_exercise.PROPOSALS[action['type']] if key in args}
        resources = {'navy_exercise': copy.deepcopy(entry.get('navy_exercise'))}
    if project := PROJECT_SETTINGS.get(action.get('type')):
        kind = action['type']
        args = {key: args[key] for key in project.PROPOSALS[kind] if key in args}
        field = 'scientific_project_start' if kind == scientific_project.START else 'scientific_project_transition'
        resources = {field: copy.deepcopy(entry.get(field))}
    return {'id': action.get('id'), 'type': action.get('type'), 'args': args, **resources,
            **{k: entry.get(k) for k in ('status', 'effect_status', 'effect_verified', 'submission_verified', 'submission_scope', 'delivery_status', 'recipient_decision', 'access_effect_verified')}}


def recent_outcomes(observed, phase):
    from command_review import FIELD, STOP_KIND, project
    result = []
    for record in observed.get('recent_history', [])[-2:]:
        decision = record.get('private_decision') or {}
        row = {'turn_id': record.get('turn_id'), 'reason': decision.get('reason')}
        if FIELD in record:
            if phase not in ('intent', 'decision'):
                continue
            row['execution'] = project(record[FIELD], decision, observed['country'])
            for receipt in row['execution']:
                if receipt['type'] == STOP_KIND:
                    from battle_review_brief import add_selected_stop_combat
                    add_selected_stop_combat(receipt, observed)
        else:
            row['execution'] = [execution_summary(e) for e in record.get('execution', [])]
        result.append(row)
    return result


def information_brief(observed, phase='decision', *, maneuver_review=False):
    rows = _collections(observed)
    units = rows['units']
    info = observed.get('information_context') or {}
    battles = rows['battles']
    changes = [dict(id=r['id'], location=r.get('location'), changes=r.get('changes_since_previous'),
                    battle_ended=r.get('battle_ended_since_previous')) for r in units
               if r.get('battle_ended_since_previous') or any(v not in (None,0) for v in r.get('changes_since_previous', {}).values())]
    # Trend warnings use observed declines only, not guessed normalized thresholds.
    declining = [r['id'] for r in units if (r.get('changes_since_previous', {}).get('organisation') or 0) < 0]
    menu = observed.get('action_options', {})
    result = {'identity': {k: observed[k] for k in IDENTITY}, 'execution_backend': 'native',
            'army_order_capabilities': copy.deepcopy(observed.get('army', {}).get('native_order_capabilities', {})),
            'phase': phase, 'division_count': len(units), 'combat_status_counts': dict(Counter(r.get('combat_status', 'unknown') for r in units)),
            'battles': [{k: r.get(k) for k in ('battle_id','province_id','role','terrain','tactic_id_raw','tactic','tactic_resolution','loss_delta_since_previous')}
                        | {'losses': {k: r.get('losses', {}).get(k) for k in ('scope','period','manpower_lost')}}
                        | {'front_count': len(r['front_ids']) if r.get('front_ids') is not None else None,
                           'reserve_count': len(r['reserve_ids']) if r.get('reserve_ids') is not None else None}
                        for r in (battles or [])] if battles is not None else None,
            'changes': {'total': len(changes), 'preview': changes[:8], 'organisation_declining_count': len(declining),
                        'organisation_declining_ids_preview': declining[:12]},
            'economy_summary': ({'research_slot_count': info.get('economy', {}).get('research_slot_count'),
                                 'production_line_counts': dict(Counter(r['kind'] for r in info.get('economy', {}).get('production_lines', [])))}
                                if phase in ('intent', 'decision') else None),
            'resources': {'fuel': copy.deepcopy((observed.get('information_context') or {}).get('resources', {}).get('fuel'))},
            'query_index': {k: {'total': len(v) if v is not None else None, 'availability': 'available' if v is not None else 'unknown'} for k,v in rows.items()},
            'query_contract': {'identity': {k: observed[k] for k in IDENTITY}, 'collections': list(rows),
                               'filters': ['ids','province_id','action_type'], 'pagination': 'offset, limit 1..50',
                               'notice': '完整本国清单、战斗、资源、动作可分页查询；摘要预览不代表全集；只读，不下令。'},
            'action_options': {k: copy.deepcopy(v[:4]) for k,v in menu.items() if v} if phase == 'decision' else {},
            'action_menu_notice': '仅展示每类前4条完整候选；actions查询可取得其余完整{id,type,args}。只复制已取得候选。',
            'recent_outcomes': recent_outcomes(observed, phase),
            'unavailable': copy.deepcopy(observed.get('unavailable')), 'units_notice': (observed.get('information_context') or {}).get('units_notice')}
    from native_visible_contacts import COLLECTION as VISIBLE_CONTACTS, LOWER_BOUND
    if phase in ('intent', 'decision') and VISIBLE_CONTACTS in rows:
        result['land_contacts'] = {
            'rows': [{k: row[k] for k in ('province_id', LOWER_BOUND, 'last_confirmed')}
                     for row in rows[VISIBLE_CONTACTS]][:8],
            'scope': '仅计可见且已识别的交战方陆师下限；null 不表示无敌军，历史接触不代表现位置。',
        }
    from own_native_logistics import HUB_COLLECTION, AVAILABILITY_COLLECTION
    if phase in ('intent', 'decision') and AVAILABILITY_COLLECTION in rows:
        result['province_supply'] = {
            'rows': [{k: row[k] for k in ('province_id', 'remaining')} for row in rows[AVAILABILITY_COLLECTION]][:8],
            'scope': '本国控制省份的原版剩余补给，含当前视角允许的来源；不是部队补给率。',
        }
    if phase in ('intent', 'decision') and HUB_COLLECTION in rows:
        result['supply_hubs'] = {
            'rows': [{'province_id': row['province_id'],
                      'connection': (row['hub'] or {}).get('connection'),
                      'connection_supply': (row['hub'] or {}).get('connection_supply'),
                      'bottleneck_count': (None if (row['hub'] or {}).get('bottlenecks') is None
                                           else len(row['hub']['bottlenecks']))}
                     for row in rows[HUB_COLLECTION]][:8],
            'scope': '原版补给中心首都连接，不等于该省可用补给；线路瓶颈详见冻结查询。',
        }
    if phase in ('intent', 'decision') and 'native_division_equipment' in rows:
        equipment = rows['native_division_equipment']
        result['division_equipment'] = {
            'requested_divisions': len(equipment),
            'available_divisions': sum(row['availability'] == 'available' for row in equipment),
            'shortage_preview': [
                {'unit_id': row['unit_id'], 'missing': [
                    {k: item[k] for k in ('archetype', 'missing', 'required')}
                    for item in row['equipment'] if item['missing'] > 0]}
                for row in equipment if any(item['missing'] > 0 for item in (row['equipment'] or []))][:6],
        }
    if phase in ('intent', 'decision') and air_coverage.COLLECTION in rows:
        result['air_region_coverage'] = {
            'rows': [{'id': row['id'], 'availability': row['availability'],
                      'reachable_regions': len(row['regions']),
                      'region_preview': row['regions'][:4]} for row in rows[air_coverage.COLLECTION]][:8],
            'scope': '从当前基地按原版航程计算；按联队查询完整可达空域，覆盖省份数不等于任务效率。',
        }
    if phase in ('intent', 'decision') and air_telemetry.COLLECTION in rows:
        result['air_telemetry'] = {
            'rows': [{key: row[key] for key in ('id', 'availability', 'efficiency_percent', 'effective_aircraft')}
                     for row in rows[air_telemetry.COLLECTION]][:8],
            'scope': '原版按当前联队和空域计算；有效飞机数不等于已经出击，有任务但不具备有效条件时不显示旧数据。',
        }
    if phase in ('intent', 'decision') and air_combat.COLLECTION in rows:
        result['air_combat_reports'] = air_combat.summary(rows[air_combat.COLLECTION])
    if phase in ('intent', 'decision') and 'native_air_superiority' in rows:
        result['air_superiority'] = {
            'rows': [{k: row[k] for k in ('region_id', 'friendly_share_percent')}
                     for row in rows['native_air_superiority']],
            'scope': '原版空域面板：友侧（含盟友）空中力量 ÷ 双方合计；不等于飞机数，空域无统计时为 null。',
        }
    if phase in ('intent', 'decision'):
        import player_change_review as change_review
        from battle_stop_selection import KEY as stop_options
        if phase == 'decision' and stop_options in observed:
            result[stop_options] = copy.deepcopy(observed[stop_options])
        if phase == 'decision' and change_review.OFFER in observed:
            result[change_review.OFFER] = change_review.offer_brief(observed[change_review.OFFER])
        own_reviews = [row for record in observed.get("recent_history", [])[-2:]
                       for row in record.get("own_private_reviews", [])][-6:]
        if own_reviews:
            tag = observed["country"]
            if any(row["decision"]["country"] != tag or any(e["country"] != tag for e in row["actions"])
                   for row in own_reviews):
                raise ValueError("Private review history belongs to another country")
            result["own_private_reviews"] = [
                {"start_raw": row["start_raw"], "reason": row["reason"],
                 "execution": [execution_summary(e, observed=observed) for e in row["actions"]]} for row in own_reviews]
        if change_review.OUTCOME in observed:
            result[change_review.OUTCOME] = change_review.own_result(
                {change_review.REPORT: {observed['country']: observed[change_review.OUTCOME]}}, observed['country'])
    if maneuver_review and phase in ('intent', 'decision'):
        from maneuver_review import previous_review, add_route_notes
        review = previous_review(observed, units)
        if review:
            result['maneuver_review'] = review
        if phase == 'decision':
            added = set(observed.get('proposal_revision', {}).get('added_candidate_ids', []))
            visible = [a for choices in menu.values() for i, a in enumerate(choices) if i < 4 or a['id'] in added]
            add_route_notes(result, observed, visible, units)
    # Preserve only this player's bounded confirmed event digest, including the
    # older own-memory records that the ordinary recent-outcomes preview omits.
    event_choices = {}
    memory = observed.get('own_memory') or {}
    older = memory.get('records', [])
    if any(record.get('own_event_choices') for record in older) and (
            memory.get('country') != observed['country'] or memory.get('visibility') != 'player_private'):
        raise ValueError("Event choice memory belongs to another country")
    for record in list(older) + observed.get('recent_history', [])[-2:]:
        for choice in record.get('own_event_choices', []):
            if choice.get('country') != observed['country'] or choice.get('visibility') != 'player_private':
                raise ValueError("Event choice memory belongs to another country")
            event_choices[choice['source']['request_id']] = copy.deepcopy(choice)
    if event_choices:
        result['own_event_choices'] = list(event_choices.values())[-16:]
    if observed.get('management_native',{}).get('production_lifecycle',{}).get('state',{}).get('production_backend')=='native_production_v17':
        block=observed['management_native']['production_lifecycle']
        from native_game import management_snapshot
        production=management_snapshot('production_lifecycle',block['state'])
        result['production_native']={'operation':'native_production_v17','line_count':production.get('queue_count'),
            'model_count':len(production.get('models',[])),'mio_runtime_count':len(production.get('mio_runtime_inventory',{}).get('organisations',[])),
            'refit_count':sum(r.get('native_type')==71 for r in production.get('lines',[])),
            'efficiency_preview':production.get('efficiency',{}).get('lines',[])[:3],'write_scope':'no-MIO; naval active0 with exact requested guard; refit read-only'}
    if 'production_active_naval'in observed.get('management_native',{}):
        from native_game import management_snapshot
        active=management_snapshot('production_active_naval',observed['management_native']['production_active_naval']['state'])
        result['active_naval_production']={'operation':'native_production_active_naval_v19','naval_work_preview':[r for r in active['lines']if r.get('native_type')==57][:3],'full_work_query':'native_active_naval_work','model_query':'native_active_naval_models','loss_semantics':'exact industrial work; no refund inferred','same_definition_set':False}
    if template_edit.in_use.BLOCK in observed:
        result['division_template_in_use']={'operation':template_edit.in_use.OPERATION,'query':'native_division_template_in_use','candidate_query':'native_division_template_in_use_candidates','scope':'normal_editable_own_same_group_regiment_and_support','quote':'normal_engine_exact_XP','resource_effects_verified':False,'notice':'模板/链接/费用与实际装备返还、人力需求分开；资源总量与freepool未知如实报告。'}
    if template_edit.BLOCK in observed:
        result["division_template_edit"]={"operation":template_edit.OPERATION,"query":"native_division_template_edit","scope":"normally_deletable_unused_support_removal","quote":"normal_engine_exact_XP","positive_cost_quote_live_validated":True}
    if logistics_build.BLOCK in observed:
        result['logistics_construction']={'operation':logistics_build.OPERATION,'queries':['native_logistics_ports','native_logistics_queue','native_logistics_railways'],
            'scope':'own_existing_port_and_single_existing_rail_edge_plus_one_or_cancel','mode0':'prepend_old_priorities_plus_one','completed':False,'cost':None,'refund':None}
    if recruitment.BLOCK in observed:
        current=recruitment.state(observed[recruitment.BLOCK],observed['country'],observed['date_raw'])
        result['recruitment']={'operation':recruitment.OPERATION,'queue_count':len(current['native']['conveyors']),
            'query':'native_recruitment','template_query':'native_recruitment_templates',
            'line_query':'native_recruitment_lines','line_pagination':'Use overview lines_offset as offset; limit=min(line_count,50), then next_offset within this conveyor range',
            'scope':'one_training_line_create_normal_location_remove_deploy','series_length':'raw_not_interpreted',
            'free_manpower_total':None,'free_manpower_status':'unknown'}
    if templates.BLOCK in observed:
        native=templates.state(observed[templates.BLOCK],observed['country'],observed['date_raw'])['native']
        result['division_template_lifecycle']={'operation':templates.OPERATION,'template_count':len(native['templates']),
            'query':'native_division_templates','quote':'normal_engine_at_build_not_assumed_free','delete':'normal_unused_eligibility','positive_cost_quote_live_validated':False}
    if 'management_order_constraints' in observed:
        result['management_order_constraints'] = copy.deepcopy(observed['management_order_constraints'])
    if 'management_candidate_coverage' in observed:
        result['management_candidate_coverage'] = copy.deepcopy(observed['management_candidate_coverage'])
    if 'country_management' in info:
        result['country_management'] = copy.deepcopy(info['country_management'].get('summary'))
    if 'logistics' in info:
        result['logistics'] = copy.deepcopy(info['logistics'].get('summary'))
    if 'country_systems' in info:
        result['country_systems'] = copy.deepcopy(info['country_systems'].get('summary'))
    if justification.BLOCK in observed:
        result["war_goal_justification"]={"operation":justification.OPERATION,"query":"native_justifications","actions":list(justification.PROPOSALS),"scope":"normal_single_state_unique_own_instance","quote":"normal_engine_dynamic_PP","cancel_cost_raw":None,"cooldown_raw":None}
    if access_revoke.BLOCK in observed:
        result["military_access_renounce"]={"operation":access_revoke.OPERATION,"query":access_revoke.FLAG,"proposal":{"type":access_revoke.KIND,"args":{"recipient":"TAG"}},"direction":"放弃本国进入对方的许可","cost_raw":None,"cooldown_raw":None}
    if 'diplomacy_actions_native' in observed:
        b=observed['diplomacy_actions_native']
        result['diplomacy_actions']={'enabled':copy.deepcopy(b['enabled']), 'send_targets':list(b.get('outgoing',{})), 'additional_native_TAG_targets':'same_date_sender_only_supplement_at_proposal',
            'pending_query_collection':'native_diplomacy_pending', 'outgoing_query_collection':'native_diplomacy_outgoing',
            'send_proposal':{'type':'diplomacy.access.send','args':{'recipient':'TAG'}},
            'reply_proposal':{'type':'diplomacy.access.reply','args':{'incoming_handle':'0x...','decision':'accept|reject'}},
            'cost_raw':None,'cooldown_raw':None,'delivery_status':'unknown','recipient_decision':'unknown'}
    if 'diplomacy_native' in observed:
        from native_diplomacy_context import summary
        result['diplomatic_inbox'] = summary(observed['diplomacy_native'], observed['country'], observed['date_raw'])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('observation', type=Path)
    parser.add_argument('--identity', required=True, help='Exact identity JSON, including country/date/observation_id')
    parser.add_argument('--query', required=True, help='Query JSON')
    parser.add_argument('--maneuver-review', action='store_true', help='Include player-view maneuver notes beside queried game actions')
    args = parser.parse_args()
    observed = json.loads(args.observation.read_text(encoding='utf-8'))
    print(json.dumps(frozen_query(observed, json.loads(args.identity), json.loads(args.query), maneuver_review=args.maneuver_review), ensure_ascii=False, indent=2))


if __name__ == '__main__': main()

