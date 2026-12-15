"""Explicit own-country systems from a single already-parsed matching save.

Saved handles are read-only record identities, never native pointers or command
slot IDs. Hidden event queues, random decision state and enemy intel arrays are
deliberately not projected. This module does not query or change the game.
"""
from __future__ import annotations

import copy
import re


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


def garrison_support_contracts(occupation, country):
    """Read only this country's saved side of each active manpower agreement."""
    if occupation is None:
        return None
    if not isinstance(occupation,dict):
        raise ValueError("invalid saved occupation status")
    incoming = _mapping(occupation.get("foreign_manpower"))
    dates = _mapping(occupation.get("foreign_manpower_date"))
    rows = {}
    def append(role, peer, amount, date):
        if not isinstance(peer,str) or not re.fullmatch("[A-Z0-9]{3}",peer) or peer == country:
            raise ValueError("ambiguous saved garrison agreement participant")
        identity = f"{role}:{peer}"
        if identity in rows:
            raise ValueError("duplicate saved garrison agreement")
        rows[identity] = {"id": identity, "country": country, "peer": peer, "role": role,
                          "manpower": amount, "since": date}
    for record in _many(incoming.get("value")):
        if not isinstance(record,dict) or type(record.get("value")) is not int or record["value"] <= 0:
            raise ValueError("invalid saved garrison manpower amount")
        append("receiving",record.get("tag"),record["value"],None)
    for receiver in _many(occupation.get("foreign_manpower_receiver")):
        # The provider's record names the recipient and start date, not the amount.
        date = dates.get(receiver) if isinstance(receiver,str) else None
        append("providing",receiver,None,date if isinstance(date,str) else None)
    return [rows[key] for key in sorted(rows)]


def _resistance_compliance(raw, country, origin):
    if raw.get("controller", raw.get("owner")) != country:
        return {}
    record = raw.get("resistance")
    if not isinstance(record, dict) or record.get("occupied_country_tag") != origin:
        return {}
    metrics = {key: record[key] for key in ("resistance", "resistance_speed", "resistance_target",
                "base_resistance_target", "compliance", "compliance_speed")
               if type(record.get(key)) in (int, float)}
    if type(record.get("operational_status")) is bool:
        metrics["operational_status"] = record["operational_status"]
    return {"resistance_compliance": metrics} if metrics else {}


def occupation_state_rows(occupation, *, state_records=None, country=None, origin=None):
    """Project active occupied states only; saved overrides can outlive occupation."""
    if 'states' not in occupation:
        return None
    laws = _mapping(occupation.get('occupation_law_list'))
    garrisons = _mapping(occupation.get('state_garrison_data'))
    templates = _mapping(occupation.get('garrison_template_by_state'))
    rows = []
    for state in sorted({state for state in _many(occupation['states']) if type(state) is int and state > 0}):
        raw = garrisons.get(str(state))
        garrison = None
        if isinstance(raw, dict):
            garrison = {key: raw[key] for key in ('strength_ratio', 'garrison_required', 'army_manpower_need')
                        if type(raw.get(key)) in (int, float)}
            need = raw.get('equipment_need')
            if isinstance(need, dict):
                garrison['equipment_need'] = {key: value for key, value in need.items()
                                              if type(value) in (int, float)}
        law = laws.get(str(state))
        template = templates.get(str(state))
        identity = {'recorded_garrison_template': _fields(template, ('id', 'type'))} if _saved_id(template, None) else {}
        values = _resistance_compliance((state_records or {}).get(str(state), {}), country, origin) if country else {}
        rows.append({'state_id': state, 'recorded_law': law if isinstance(law, str) else None,
                     'garrison': garrison, **identity, **values})
    return rows


def subject_relations(parsed, country, own):
    if parsed.get('public_subjects') is None:
        return None
    recorded = _mapping(_mapping(own.get('diplomacy')).get('autonomy_state'))
    out = []
    for relation in parsed['public_subjects']:
        if country not in (relation['overlord'], relation['subject']):
            continue
        is_subject = relation['subject'] == country
        peer = relation['overlord'] if is_subject else relation['subject']
        # Progress and modifiers belong to the subject. Do not use another
        # participant's parsed autonomy block for the current player's query.
        progress = recorded.get('progress')
        own_current = is_subject and recorded.get('current_state') == relation['level']
        out.append({'id': peer, 'country': country, 'peer': peer,
                    'role': 'subject' if is_subject else 'overlord', 'level': relation['level'],
                    'relationship_recorded_level': relation['relationship_recorded_level'],
                    'since': relation['since'],
                    'own_autonomy_progress_raw': progress if own_current and type(progress) in (int, float) else None,
                    'own_previous_level': recorded.get('prev_state')
                    if own_current and isinstance(recorded.get('prev_state'), str) else None,
                    'own_next_level': recorded.get('next_state')
                    if own_current and isinstance(recorded.get('next_state'), str) else None})
    return out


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


def scientific_programs(own, provinces, country):
    """Project saved facilities, their own scientists, and projects actually started."""
    status = _mapping(own.get('program_status'))
    characters = _mapping(own.get('characters'))
    roles = characters.get('character_status')
    programs = status.get('program')
    pool = _mapping(status.get('project_pool')).get('project')
    breakthroughs = status.get('breakthrough')

    def identity(record, expected_type):
        if (_mapping(record).get('type') == expected_type and type(record.get('id')) is int
                and record['id'] > 0):
            return _saved_id(record, None)
        return None

    scientists = {} if roles is not None else None
    for role in _many(roles):
        if isinstance(role, dict) and role.get('scientist') is True:
            scientist = identity(role.get('character'), 73)
            if scientist:
                scientists[scientist] = {'id': scientist, 'country': country,
                                         'facility_ids': [] if programs is not None else None}

    facilities = {} if programs is not None else None
    facility_projects = {}
    for program in _many(programs):
        if not isinstance(program, dict) or program.get('country') != country:
            continue
        facility = identity(program.get('id'), 83)
        supply = _mapping(program.get('supply'))
        province = supply.get('province_id')
        building = program.get('building')
        if (not facility or supply.get('tag') != country or type(province) is not int or province <= 0
                or building not in {'air_facility', 'naval_facility', 'land_facility', 'nuclear_facility'}):
            continue
        scientist = identity(_mapping(program.get('scientist')).get('scientist'), 73)
        if scientists is not None and scientist in scientists:
            scientists[scientist]['facility_ids'].append(facility)
        else:
            scientist = None
        buildings = _mapping(_mapping(provinces.get(str(province))).get('buildings'))
        stock = _mapping(buildings.get(building))
        facility_projects[facility] = program.get('project')
        facilities[facility] = {
            'id': facility, 'country': country, 'province_id': province, 'building': building,
            'scientist_id': scientist, 'active_project': None,
            **_fields(stock, ('level', 'healthy_levels', 'partial_health')),
            **_fields(program, ('unread_prototype_rewards',)),
        }

    projects = [] if isinstance(pool, dict) else None
    for name, project in _mapping(pool).items():
        project = _mapping(project)
        project_id = identity(project.get('id'), 86)
        if not project_id or project.get('start') is not True or type(project.get('completed')) is not bool:
            continue
        facility = identity(project.get('program'), 83)
        if facility_projects.get(facility) != name:
            facility = None
        elif project['completed'] is False:
            facilities[facility]['active_project'] = name
        progress = _mapping(project.get('progress'))
        projects.append({
            'id': project_id, 'country': country, 'project_key': name, 'started': True,
            'completed': project['completed'], 'facility_id': facility,
            'progress_raw': {**_fields(progress, ('current_state',)),
                             **_fields(_mapping(progress.get('prototype_state')),
                                       ('project_progress', 'iterations', 'phase_progress'))},
        })
    breakthrough_rows = None if not isinstance(breakthroughs, dict) else [
        {'id': key, 'country': country, 'raw_amount': amount, 'unit': 'save_native_raw'}
        for key, amount in breakthroughs.items()
        if key in {'specialization_air', 'specialization_land', 'specialization_naval', 'specialization_nuclear'}
        and type(amount) in (int, float)]
    return {'research_facilities': list(facilities.values()) if facilities is not None else None,
            'scientists': list(scientists.values()) if scientists is not None else None,
            'special_projects': projects, 'research_breakthroughs': breakthrough_rows}


def build_country_systems(parsed, country, *, matched_unit_ids=None, information=None, previous_information=None,
                          include_scientific_programs=False):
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
    garrison_policy = [{'id': 'own_garrison_policy', 'country': country,
                        **_fields(occupation, ('priority', 'division_template_id'))}] if occupation else None
    occupied = None
    if 'occupation' in occupation:
        occupied = [{'id': target, 'country': country, 'occupied_country': target,
                     **_fields(row, ('states', 'occupation_law', 'resistance', 'compliance', 'strength_ratio',
                                     'garrison_required', 'division_template_id')),
                     'state_rows': occupation_state_rows(row, state_records=parsed.get('states'),
                                                        country=country, origin=target),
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
                   'garrison_policy': garrison_policy, 'garrison_support': garrison_support_contracts(own.get('occupation_status'), country),
                   'subject_relations': subject_relations(parsed, country, own),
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
    unavailable = ['native_write_actions', 'doctrine_engine_choices_and_prices', 'scientist_and_project_instances',
                   'all_market_contracts', 'intelligence_visibility', 'division_template_edit_quotes']
    if include_scientific_programs:
        science = scientific_programs(own, _mapping(parsed.get('provinces')), country)
        collections.update(science)
        facilities, projects = science['research_facilities'], science['special_projects']
        summary['special_research'] = {
            'facility_count': len(facilities) if facilities is not None else None,
            'active_program_count': sum(row['active_project'] is not None for row in facilities)
            if facilities is not None and projects is not None else None,
        }
        unavailable.remove('scientist_and_project_instances')
        unavailable.append('scientific_program_eligible_actions_and_quotes')
    return {'schema': 'iron.country-systems.v1', 'country': country, 'date': parsed.get('date'),
            'source': {'kind': 'matching_parsed_text_save', 'scope': 'own_country'},
            'summary': summary, 'query_collections': collections,
            'coverage': {key: 'observed' if value is not None else 'unknown' for key, value in collections.items()},
            'unavailable': unavailable}
