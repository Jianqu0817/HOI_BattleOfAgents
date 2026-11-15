"""Explicit own-country systems from a single already-parsed matching save.

Saved handles are read-only record identities, never native pointers or command
slot IDs. Hidden event queues, random decision state and enemy intel arrays are
deliberately not projected. This module does not query or change the game.
"""
from __future__ import annotations

import copy


def _mapping(value):
    return value if isinstance(value, dict) else {}


def _many(value):
    if value is None: return []
    if isinstance(value, dict) and set(value) == {'__items__'}:
        return _many(value['__items__'])
    return value if isinstance(value, list) else [value]


def _saved_id(value, fallback):
    if isinstance(value, dict) and type(value.get('id')) is int and type(value.get('type')) is int:
        return str(value['type']) + ':' + str(value['id'])
    return fallback


def _fields(value, names):
    return {name: copy.deepcopy(value[name]) for name in names if name in value}


def doctrine_collections(parsed, country):
    """Own current-version progression; saved track ordinals are not command IDs."""
    global_rows = _many(_mapping(parsed.get('doctrine')).get('countries'))
    own = [row for row in global_rows if isinstance(row, dict) and row.get('country') == country]
    if len(own) > 1:
        raise ValueError('Ambiguous saved doctrine country record')
    if not own:
        return None, None
    row = own[0]
    folders = None
    if 'folder' in row:
        folders, seen = [], set()
        for source in _many(row['folder']):
            if not isinstance(source, dict) or not isinstance(source.get('folder'), str):
                raise ValueError('Invalid saved doctrine folder')
            name = source['folder']
            if name in seen: raise ValueError('Duplicate saved doctrine folder')
            seen.add(name)
            tracks = None
            if 'tracks' in source:
                tracks = [{'id': name + ':' + str(index), 'saved_track_ordinal': index,
                           **_fields(track, ('sub_doctrine', 'rewards', 'mastery', 'mastery_bank', 'daily_mastery')),
                           'units': 'save_native_not_percent', 'command_identity_status': 'not_a_native_command_id'}
                          for index, track in enumerate(_many(source['tracks'])) if isinstance(track, dict)]
            folders.append({'id': name, 'country': country, 'folder': name,
                            **_fields(source, ('grand_doctrine',)), 'tracks': tracks,
                            'availability': 'observed_progression_not_engine_verified_choices'})
    bonuses = [{'id': 'own_doctrine_bonuses', 'country': country,
                **_fields(row, ('cost_reduction', 'daily_mastery', 'enable_tactic')),
                'units': 'save_native_not_quoted_costs'}]
    return folders, bonuses


def battle_equipment_changes(information, previous):
    """Compare known own cumulative logs; missing or regressed counts are unknown."""
    if information is None or information.get('battles') is None:
        return None
    old = {(r['battle_id'], r['role']): r for r in ((previous or {}).get('battles') or [])}
    result = []
    for current in information['battles']:
        prior = old.get((current['battle_id'], current['role']))
        row = {'id': str(current['battle_id']) + ':' + current['role'],
               'country': information['country'], 'battle_id': current['battle_id'], 'role': current['role'],
               'from_date': (previous or {}).get('date'), 'to_date': information['date'],
               'equipment_lost': None, 'availability': 'unknown'}
        def counts(log):
            loss = log.get('losses', {})
            rows = loss.get('equipment_lost')
            if loss.get('scope') != 'own_country' or loss.get('period') != 'battle_log_cumulative' or rows is None:
                return None
            out = {}
            for item in rows:
                identity, amount = item.get('equipment_id'), item.get('amount')
                if identity is None or identity in out or type(amount) not in (int, float) or amount < 0:
                    return None
                out[identity] = amount
            return out
        now_counts = counts(current)
        old_counts = counts(prior) if prior else None
        durations = (current.get('duration_raw'), (prior or {}).get('duration_raw'))
        if (now_counts is not None and old_counts is not None
                and all(type(v) in (int, float) for v in durations) and durations[0] >= durations[1]
                and all(identity in now_counts and now_counts[identity] >= amount for identity, amount in old_counts.items())):
            row['equipment_lost'] = [{'equipment_id': identity, 'amount': amount - old_counts.get(identity, 0)}
                                     for identity, amount in now_counts.items()]
            row['availability'] = 'available'
        result.append(row)
    return result


def build_country_systems(parsed, country, *, matched_unit_ids=None, information=None, previous_information=None):
    if country not in parsed.get('countries', {}):
        raise ValueError('Requested country is absent')
    own = _mapping(parsed['countries'][country])
    from army_actions import divisions, armies, members
    saved_units = {identity: row for identity, row in divisions(own).items()
                   if row.get('logical_country', country) == country}
    unit_scope = set(matched_unit_ids) if matched_unit_ids is not None else set(saved_units)
    if information and (information.get('country') != country or information.get('date') != parsed.get('date')):
        raise ValueError('System information must match the current country/date')
    if previous_information:
        from m0_probe import save_game_hours
        if previous_information.get('country') != country or save_game_hours(previous_information['date']) >= save_game_hours(parsed['date']):
            raise ValueError('System information baseline must be earlier and own-country')
    xp = _mapping(own.get('experience_status'))
    command_resources = [{'id': k, 'value': copy.deepcopy(v), 'unit': 'save_native',
                          'source_path': k if k in own else 'experience_status.' + k}
                         for k, v in {**{k: own[k] for k in ('command_power', 'nukes', 'convoys') if k in own},
                                      **{k: xp[k] for k in ('army_experience', 'navy_experience', 'air_experience') if k in xp}}.items()]
    deployment = _mapping(own.get('deployment'))
    recruitment = None
    if 'military_deployment_conveyor' in deployment:
        recruitment = []
        for i, source in enumerate(_many(deployment['military_deployment_conveyor'])):
            if not isinstance(source, dict): continue
            parent_id = _saved_id(source.get('id'), 'conveyor-record:' + str(i))
            lines = []
            for j, line in enumerate(_many(source.get('military_deployment_line'))):
                if not isinstance(line, dict): continue
                progress = _mapping(line.get('military_deployment'))
                lines.append({'id': _saved_id(line.get('id'), parent_id + ':line:' + str(j)),
                              'saved_handle': copy.deepcopy(line.get('id')),
                              **_fields(line, ('division_name', 'amount')),
                              **_fields(progress, ('training', 'max_training', 'max_manpower', 'equipment')),
                              'source_semantics': 'save_native_training_and_equipment_not_completed_divisions'})
            recruitment.append({'id': parent_id, 'country': country,
                                'saved_handle': copy.deepcopy(source.get('id')),
                                **_fields(source, ('division_template_id', 'name', 'amount', 'location', 'priority', 'role', 'closed')),
                                'lines': lines, 'command_identity_status': 'saved_record_not_native_handle'})
    characters = _mapping(own.get('characters'))
    roles = None
    if 'character_status' in characters:
        roles = [{'id': _saved_id(r.get('character'), 'character-record:' + str(i)), 'country': country,
                  'saved_handle': copy.deepcopy(r.get('character')),
                  **_fields(r, ('country_leader', 'advisor', 'unit_leader', 'scientist')),
                  'command_identity_status': 'saved_record_not_native_handle'}
                 for i, r in enumerate(_many(characters['character_status'])) if isinstance(r, dict)]
    occupation = _mapping(own.get('occupation_status'))
    occupied = None
    if 'occupation' in occupation:
        occupied = [{'id': target, 'country': country, 'occupied_country': target,
                     **_fields(row, ('states', 'occupation_law', 'resistance', 'compliance', 'strength_ratio', 'garrison_required')),
                     'metric_units': 'save_native_values_no_implicit_percent_conversion'}
                    for target, row in _mapping(occupation['occupation']).items() if isinstance(row, dict)]
    agency = _mapping(own.get('intelligence_agency'))
    agency_rows = [{ 'id': 'own_agency', 'country': country,
                    **_fields(agency, ('name', 'icon', 'max_operative_count', 'usable_operative_slots', 'elapsed_days_for_next_slot', 'building', 'defense')),
                    'building_semantics': 'unverified_raw_not_a_ready_flag',
                    'enemy_intel': 'not_exposed'}] if 'intelligence_agency' in own else None
    # Membership is filtered before counts/pages, just as the frozen army inventory is.
    land = _mapping(own.get('theatres'))
    theatres = None
    if 'theatre' in land:
        theatres = []
        for i, row in enumerate(_many(land['theatre'])):
            if not isinstance(row, dict): continue
            units = [r['id'] for r in _many(row.get('unit')) if isinstance(r, dict) and r.get('id') in unit_scope]
            theatres.append({'id': _saved_id(row.get('id'), 'theatre-record:' + str(i)), 'country': country,
                             'saved_handle': copy.deepcopy(row.get('id')), 'own_division_ids': units,
                             **_fields(row, ('name', 'area')),
                             'membership_scope': 'matching_own_inventory_only'})
    army_groups = None
    if 'theatre' in land:
        army_groups = [{'id': _saved_id(row.get('id'), 'army-record:' + str(identity)), 'country': country,
                        'saved_handle': copy.deepcopy(row.get('id')),
                        **_fields(row, ('name', 'leader', 'execution_type', 'training', 'stop_training_at_max_xp')),
                        'own_division_ids': [uid for uid in members(row) if uid in unit_scope],
                        'orders': [_fields(order, ('type', 'instance_id', 'creation_date', 'starting_date', 'states', 'route_is_ok'))
                                   for order in _many(row.get('order_instance')) if isinstance(order, dict)],
                        'order_semantics': 'saved_order_metadata_types_not_translated_or_live_accepted',
                        'command_identity_status': 'saved_record_not_native_handle'}
                       for identity, row in armies(own).items()]
    equipment_changes = battle_equipment_changes(information, previous_information)
    doctrine, doctrine_bonuses = doctrine_collections(parsed, country)
    templates = None
    if 'division_templates' in parsed:
        templates = [{'id': _saved_id(row.get('id'), 'template-record:' + str(index)),
                      'country': country, 'saved_handle': copy.deepcopy(row.get('id')),
                      'own_division_ids': [uid for uid, unit in saved_units.items() if uid in unit_scope
                                           and _saved_id(row.get('id'), None) is not None
                                           and _saved_id(unit.get('division_template_id'), None) == _saved_id(row.get('id'), None)]
                                          if matched_unit_ids is not None or 'division' in _mapping(own.get('units')) else None,
                      **_fields(row, ('name', 'obsolete', 'priority', 'allow_new_equipment',
                                     'allow_foreign_equipment', 'regiments', 'support', 'equipment')),
                      'command_identity_status': 'saved_record_not_native_handle',
                      'availability': 'observed_composition_not_edit_quote'}
                     for index, row in enumerate(_many(_mapping(parsed['division_templates']).get('division_template')))
                     if isinstance(row, dict) and row.get('country') == country]
    collections = {'command_resources': command_resources if command_resources or 'experience_status' in own else None,
                   'recruitment': recruitment, 'character_roles': roles, 'occupation': occupied,
                   'agency': agency_rows, 'land_theatres': theatres, 'battle_equipment_changes': equipment_changes,
                   'doctrine_folders': doctrine, 'doctrine_bonuses': doctrine_bonuses,
                   'division_templates': templates, 'army_groups': army_groups}
    summary = {'command_resources': {r['id']: r['value'] for r in command_resources},
               'recruitment_queue_count': len(recruitment) if recruitment is not None else None,
               'character_count': len(roles) if roles is not None else None,
               'occupied_country_count': len(occupied) if occupied is not None else None,
               'land_theatre_count': len(theatres) if theatres is not None else None,
               'army_group_count': len(army_groups) if army_groups is not None else None,
               'agency_operative_slots': agency.get('usable_operative_slots'),
               'grand_doctrines': {r['folder']: r.get('grand_doctrine') for r in doctrine} if doctrine is not None else None,
               'division_template_count': len(templates) if templates is not None else None,
               'battles_with_comparable_equipment_losses': sum(r['availability'] == 'available' for r in equipment_changes) if equipment_changes is not None else None}
    return {'schema': 'iron.country-systems.v1', 'country': country, 'date': parsed.get('date'),
            'source': {'kind': 'matching_parsed_text_save', 'scope': 'own_country'},
            'summary': summary, 'query_collections': collections,
            'coverage': {key: 'observed' if value is not None else 'unknown' for key, value in collections.items()},
            'unavailable': ['native_write_actions', 'doctrine_engine_choices_and_prices', 'scientist_and_project_instances',
                            'all_market_contracts', 'intelligence_visibility', 'division_template_edit_quotes']}
