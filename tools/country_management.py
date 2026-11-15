"""Own-country, read-only economic projection from an already parsed matching save.

build_country_management(parsed, country, *, previous=None, static_index=None)
requires parsed['countries'][country]; it never searches other countries or guesses
resource units, stable research-slot IDs, daily output, trigger results or manpower.
"""
import copy

SCHEMA = 'iron.country_management.v1'


def many(value):
    if value is None: return []
    return value if isinstance(value, list) else [value]


def items(value):
    return many(value.get('__items__', [])) if isinstance(value, dict) else many(value)


def mapping(value):
    return value if isinstance(value, dict) else {}


def handle_key(value):
    value = mapping(value)
    return (value.get('type'), value.get('id'))


def number(value):
    return type(value) in (int, float)


def measured(value, path, unit='unknown', understood=True):
    return {'value': copy.deepcopy(value), 'path': path, 'unit': unit,
            'status': 'unknown' if value is None or not understood else 'observed',
            'semantics': 'confirmed' if understood else 'unverified_raw'}


def named(iid, index, section):
    definition = index.get(section, {}).get(iid)
    return {'id': iid, 'name': index.get('names', {}).get(iid),
            'definition': copy.deepcopy(definition), 'availability': 'not_engine_verified'}


def build_country_management(parsed, country, *, previous=None, static_index=None):
    if country not in parsed.get('countries', {}):
        raise ValueError('Requested own country is absent')
    if previous and (previous.get('country') != country or previous.get('date') == parsed.get('date')):
        raise ValueError('Previous projection must be a different date of the same country')
    own = mapping(parsed['countries'][country])
    index = static_index or {}
    politics_raw = mapping(own.get('politics'))
    idea_ids = items(politics_raw.get('ideas'))
    ideas = []
    for iid in idea_ids:
        if not isinstance(iid, str): continue
        row = named(iid, index, 'ideas')
        row['category'] = (row['definition'] or {}).get('category', 'unknown')
        ideas.append(row)
    politics = {'political_power': measured(politics_raw.get('political_power'), 'politics.political_power', 'political_power'),
                'ruling_party': politics_raw.get('ruling_party'),
                'stability': measured(own.get('stability'), 'stability', 'ratio'),
                'war_support': measured(own.get('war_support'), 'war_support', 'ratio'),
                'manpower_reserve': measured(None, 'manpower', 'persons', False),
                'manpower_raw': copy.deepcopy(own.get('manpower')),
                'ideas': ideas if 'ideas' in politics_raw else None, 'raw': copy.deepcopy(politics_raw) if 'politics' in own else None,
                'decisions_raw': copy.deepcopy(own.get('decision_status'))}
    technology = mapping(own.get('technology'))
    slots = []
    for tid, values in mapping(technology.get('slots')).items():
        if tid.startswith('_'): continue
        for occurrence, value in enumerate(many(values)):
            slots.append({'technology': None if tid == 'empty' else named(tid, index, 'technologies'),
                          'empty': tid == 'empty', 'native_slot_id': None,
                          'technology_record_raw': copy.deepcopy(mapping(technology.get('technologies')).get(tid)),
                          'record_key': tid, 'record_occurrence': occurrence,
                          'id': 'research-record:' + tid + ':' + str(occurrence),
                          'id_kind': 'read_only_record_key_not_native_slot',
                          'raw': copy.deepcopy(value), 'progress': None,
                          'progress_status': 'unknown', 'availability': 'not_engine_verified'})
    researched = []
    uncertain_technologies = []
    in_progress_ids = {r['record_key'] for r in slots if not r['empty']}
    for tid, value in mapping(technology.get('technologies')).items():
        if not tid.startswith('_'):
            row = dict(named(tid, index, 'technologies'), raw=copy.deepcopy(value))
            level = mapping(value).get('level')
            if number(level) and level > 0:
                researched.append(row)
            elif tid not in in_progress_ids:
                uncertain_technologies.append(row)
    research = {'slot_count': own.get('research_slot'),
                'observed_slot_records': len(slots) if 'slots' in technology else None,
                'idle_slot_count': sum(s['empty'] for s in slots) if 'slots' in technology else None,
                'slots': slots if 'slots' in technology else None,
                'researched': researched if 'technologies' in technology else None,
                'unclassified_technology_records': uncertain_technologies if 'technologies' in technology else None,
                'raw': copy.deepcopy(technology) if 'technology' in own else None,
                'slot_identity_status': 'unmapped_not_command_targets'}
    focus_raw = mapping(own.get('focus'))
    tree_id = own.get('focus_tree')
    tree = index.get('focus_trees', {}).get(tree_id)
    focus = {'tree_id': tree_id, 'current': named(focus_raw['current'], index, 'focuses') if focus_raw.get('current') else None,
             'completed': [named(iid, index, 'focuses') for iid in items(focus_raw.get('completed')) if isinstance(iid, str)] if 'completed' in focus_raw else None,
             'paused': focus_raw.get('paused'),
             'progress': measured(focus_raw.get('progress'), 'focus.progress', 'unknown', False),
             'raw': copy.deepcopy(own.get('focus')),
             'static_tree': copy.deepcopy(tree) if tree is not None else None,
             'static_options': [named(iid, index, 'focuses') for iid in tree.get('focuses', {})] if tree is not None else None,
             'availability': 'not_engine_verified'}
    production_raw = mapping(own.get('production'))
    production = {'military_lines': None, 'naval_lines': None, 'allocation': {},
                  'effective_available_capacity': measured(None, None, 'factories', False),
                  'daily_output': measured(None, None, 'equipment_per_day', False)}
    # Resolve only the variants referenced by this country's own production.
    own_variants = {}
    referenced = {handle_key(r.get('equipment_variant_index')) for kind in ('military_lines', 'naval_lines')
                  for r in many(production_raw.get(kind)) if isinstance(r, dict)
                  and all(part is not None for part in handle_key(r.get('equipment_variant_index')))}
    for equipment_type, variants in mapping(parsed.get('equipments')).items():
        for variant in many(variants):
            if isinstance(variant, dict) and handle_key(variant.get('id')) in referenced:
                own_variants[handle_key(variant['id'])] = {'type_id': equipment_type, 'name': variant.get('name') or index.get('names', {}).get(equipment_type)}
    bottlenecks = []
    shortages_complete = all(kind in production_raw and production_raw[kind] is not None
                             for kind in ('military_lines', 'naval_lines'))
    for kind in ('military_lines', 'naval_lines'):
        rows = []
        for position, raw in enumerate(many(production_raw.get(kind))):
            if not isinstance(raw, dict):
                shortages_complete = False
                continue
            if ('resources' not in raw or raw['resources'] is None
                    or any(not isinstance(r, dict) or (r.get('resource') and not number(r.get('need')))
                           for r in items(raw.get('resources')))):
                shortages_complete = False
            active, requested = raw.get('active_factories'), raw.get('requested_factories')
            resources = [copy.deepcopy(r) for r in items(raw.get('resources')) if isinstance(r, dict) and r.get('resource')]
            row = {key: copy.deepcopy(raw.get(key)) for key in ('id', 'equipment_variant_index', 'priority', 'active_factories', 'requested_factories')}
            row.update({'equipment': copy.deepcopy(own_variants.get(handle_key(raw.get('equipment_variant_index')))),
                        'saved_order': position, 'raw': copy.deepcopy(raw), 'resources': resources,
                        'allocation_gap': requested - active if number(active) and number(requested) else None,
                        'factory_efficiency': {'raw': copy.deepcopy(raw.get('factory_efficiencies')), 'aggregate': None, 'status': 'unverified_array_extent'},
                        'output_semantics': 'speed_cost_produced_retained_raw_not_daily_output'})
            rows.append(row)
            missing = [r for r in resources if number(r.get('need')) and r['need'] > 0]
            if missing: bottlenecks.append({'kind': kind, 'line_id': copy.deepcopy(raw.get('id')), 'resources': missing})
        production[kind] = rows if kind in production_raw else None
        production['allocation'][kind] = {
            'active': sum(r['active_factories'] for r in rows) if kind in production_raw and all(number(r['active_factories']) for r in rows) else None,
            'requested': sum(r['requested_factories'] for r in rows) if kind in production_raw and all(number(r['requested_factories']) for r in rows) else None,
            'known_gaps': sum(r['allocation_gap'] for r in rows if r['allocation_gap'] is not None),
            'unknown_active_lines': sum(r['active_factories'] is None for r in rows)}
    construction = []
    general = mapping(production_raw.get('general_lines'))
    for position, raw in enumerate(many(general.get('building'))):
        if not isinstance(raw, dict): continue
        building = mapping(raw.get('building'))
        bid = building.get('template')
        definition = index.get('buildings', {}).get(bid, {})
        building_definition = mapping(definition.get('raw'))
        # Only a static province=yes flag establishes province-level location.
        cap = mapping(building_definition.get('level_cap'))
        location_kind = 'province' if 'province_max' in cap else 'state' if 'state_max' in cap else 'unknown'
        repair = raw.get('to_repair')
        construction.append({'id': copy.deepcopy(raw.get('id')), 'saved_order': position, 'priority': raw.get('priority'),
                             'building': named(bid, index, 'buildings'), 'location_raw': building.get('location'),
                             'location_kind': location_kind, 'kind': 'repair' if number(repair) and repair > 0 else 'construction' if number(raw.get('amount')) and raw['amount'] > 0 else 'unknown',
                             'raw': copy.deepcopy(raw), 'progress_percent': None})
    owned_buildings = []
    for sid, state in mapping(parsed.get('states')).items():
        if isinstance(state, dict) and state.get('owner') == country:
            owned_buildings.append({'id': str(sid), 'state_id': sid, 'buildings_raw': copy.deepcopy(state.get('buildings')),
                                    'capacity_semantics': 'owned_levels_not_effective_available_factories'})
    resources_raw = mapping(own.get('resources'))
    resource_fields = ('produced', 'imported', 'exported', 'to_export', 'base_export', 'to_use', 'origin', 'export',
                       'transfer_overlord_subject', 'auto_import_enabled', 'max_factories_for_auto_import')
    resources = {'raw': {k: copy.deepcopy(resources_raw[k]) for k in resource_fields if k in resources_raw},
                 'status': 'observed_raw' if 'resources' in own else 'unknown', 'unit': 'save_resource_units',
                 'production_shortages': bottlenecks,
                 'production_shortages_status': 'complete' if shortages_complete else 'partial_or_unknown',
                 'balance': None,
                 'balance_status': 'unknown_to_use_array_semantics_unverified'}
    summary = {'idle_research_slots': research['idle_slot_count'], 'research_slot_count': research['slot_count'],
               'focus_current': focus_raw.get('current'), 'focus_paused': focus['paused'],
               'political_power': politics_raw.get('political_power'), 'stability_raw': own.get('stability'), 'war_support_raw': own.get('war_support'),
               'construction_entries': len(construction) if 'building' in general else None,
               'allocation': copy.deepcopy(production['allocation']), 'resource_shortage_lines': len(bottlenecks) if shortages_complete else None}
    # Query IDs are stable saved handles for lines; research keys only identify
    # records within this frozen projection and must never become command slots.
    def query_rows(rows):
        if rows is None: return None
        result = copy.deepcopy(rows)
        for position, row in enumerate(result):
            if isinstance(row.get('id'), dict):
                row['native_handle'] = row['id']
                row['id'] = str(row['id'].get('type')) + ':' + str(row['id'].get('id'))
            elif row.get('id') is None:
                row['id'] = 'record:' + str(position)
        return result
    collections = {'ideas': politics['ideas'], 'research_slots': research['slots'], 'researched_technologies': research['researched'],
                   'completed_focuses': focus['completed'], 'focus_static_options': focus['static_options'],
                   'technology_static_catalog': [named(tid, index, 'technologies') for tid in index['technologies']] if 'technologies' in index else None,
                   'military_production': production['military_lines'], 'naval_production': production['naval_lines'],
                   'construction_queue': construction if 'building' in general else None,
                   'owned_state_buildings': owned_buildings if 'states' in parsed else None,
                   'resource_shortages': [dict(r, id=str(r['line_id'].get('type')) + ':' + str(r['line_id'].get('id'))) for r in bottlenecks] if shortages_complete else None,
                   'resource_observations': [{'id': k, 'field': k, 'raw': v} for k,v in resources['raw'].items()] if 'resources' in own else None}
    collections = {key: query_rows(rows) for key, rows in collections.items()}
    return {'schema': SCHEMA, 'country': country, 'date': parsed.get('date'),
            'source': {'kind': 'matching_parsed_text_save', 'scope': 'own_country', 'static': copy.deepcopy(index.get('source'))},
            'coverage': {'politics': 'observed' if 'politics' in own else 'unknown',
                         'research': 'observed' if 'technology' in own else 'unknown',
                         'focus': 'observed' if 'focus' in own else 'unknown',
                         'production': 'observed' if 'production' in own else 'unknown',
                         'construction': 'observed' if 'building' in general else 'unknown',
                         'resources': resources['status'], 'engine_availability': 'not_checked',
                         'unknown': ['manpower_reserve', 'effective_available_factories', 'daily_output', 'research_slot_native_id', 'research_progress_percent', 'focus_progress_percent'],
                         'static_errors': copy.deepcopy(index.get('errors', []))},
            'politics': politics, 'research': research, 'focus': focus, 'production': production,
            'construction': {'queue': construction if 'building' in general else None, 'owned_buildings': owned_buildings if 'states' in parsed else None, 'owned_buildings_status': 'owned_levels_not_available_capacity' if 'states' in parsed else 'unknown_states_not_supplied'},
            'resources': resources, 'summary': summary, 'query_collections': copy.deepcopy(collections)}
