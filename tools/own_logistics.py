"""Own logistics and historical reports from one matching parsed save.

Pure projection only. Saved reinforcement requests are dated requests, not a
current full-strength calculation. Unknown engine encodings remain unknown.
"""
from collections import Counter
import copy
from pathlib import Path
import sys

from army_actions import divisions, ident, items, many


def _map(value):
    return value if isinstance(value, dict) else {}


def _rows(value):
    return [r for r in many(value) if isinstance(r, dict)]


def _equipment(value, model_names=None):
    return [{'equipment_id': ident(r.get('id')), 'equipment_definition': (model_names or {}).get(ident(r.get('id'))), 'amount': r.get('amount')}
            for r in _rows(_map(value).get('equipment'))]


def load_unit_requirements(game_dir, mods=()):
    """Read effective HLT scriptdb definitions; no engine or trigger evaluation."""
    dependency = str(Path(__file__).resolve().parents[1] / '.deps' / 'hoi4-live-tools')
    if dependency not in sys.path:
        sys.path.insert(0, dependency)
    from hoi4_live.gamedata import scriptdb
    definitions = {}
    for path in scriptdb.effective_files('common/units', str(game_dir), list(mods)):
        for block in many(scriptdb.parse_file(path).get('sub_units')):
            for key, raw in _map(block).items():
                if not isinstance(raw, dict):
                    continue
                need = raw.get('need')
                definitions[key] = {'need': copy.deepcopy(need) if isinstance(need, dict) else None,
                                    'source_file': str(path)}
    return {'definitions': definitions, 'source': {'game_dir': str(game_dir), 'mods': list(mods),
            'kind': 'effective_static_unit_base_requirements', 'engine_modifiers_applied': False}}


def _template_requirements(template, static):
    components = Counter()
    for field in ('regiments', 'support'):
        for key, value in _map(template.get(field)).items():
            components[key] += len(many(value))
    result, missing = Counter(), []
    for key, count in components.items():
        need = _map((static or {}).get('definitions')).get(key, {}).get('need')
        if not isinstance(need, dict) or any(type(v) not in (int, float) for v in need.values()):
            missing.append(key)
            continue
        for equipment, amount in need.items():
            result[equipment] += count * amount
    return {'components': dict(components), 'base_equipment_need': dict(result) if components and not missing else None,
            'unresolved_components': missing, 'semantics': 'static_base_per_template_not_live_deficit',
            'engine_modifiers_applied': False}


def logistics_from_parsed(parsed, country, *, matched_ids=None, unit_requirements=None, railway_neighbors_native=None, expected_date_raw=None, native_world=None):
    own = parsed['countries'][country]
    # Resolve only model identities already referenced by own records; never expose global inventories.
    model_names = {ident(row.get('id')): kind for kind, definitions in _map(parsed.get('equipments')).items()
                   for row in _rows(definitions) if ident(row.get('id')) is not None}
    units = {uid: row for uid, row in divisions(own).items()
             if row.get('logical_country', country) == country and (matched_ids is None or uid in matched_ids)}
    supply = _map(_map(parsed.get('supply_system_2')).get('countries')).get(country)
    supply_rows = None
    nodes = None
    if isinstance(supply, dict):
        trucks = [{'equipment_id': ident(row.get('id')), 'count': row.get('count'), 'damage_raw': row.get('damage')}
                  for row in items(supply.get('truck')) if isinstance(row, dict)] if 'truck' in supply else None
        counts = [row['count'] for row in trucks] if trucks is not None else None
        assigned = sum(counts) if counts is not None and all(type(v) in (int, float) for v in counts) else None
        wanted = supply.get('wanted_supply_trucks')
        supply_rows = [{'id': 'own_supply_transport', 'country': country, 'priority_raw': supply.get('priority'),
                        'buffer_raw': supply.get('buffer'), 'trucks': trucks, 'assigned_trucks': assigned,
                        'wanted_supply_trucks': wanted,
                        'unfilled_truck_assignment': max(0, wanted - assigned) if type(wanted) in (int,float) and assigned is not None else None,
                        'semantics': 'saved_transport_assignment_not_proven_route_bottleneck',
                        'daily_loss_period': None, 'daily_loss_ring_decoding': 'unknown_not_exposed'}]
        nodes = [{'id': 'node:' + ':'.join(map(str, items(row.get('id')))), 'country': country,
                  'saved_node_identity': copy.deepcopy(items(row.get('id'))),
                  'disabled': _map(row.get('data')).get('disabled'),
                  'motorization_level_raw': copy.deepcopy(_map(row.get('data')).get('motorization_level')),
                  'province_id': None, 'route_capacity': None, 'bottleneck': None,
                  'identity_semantics': 'saved_node_pair_not_decoded_as_province'}
                 for row in _rows(_map(supply.get('settings')).get('node'))] if 'settings' in supply else None
    unit_rows, requests = [], []
    for uid, row in sorted(units.items()):
        template = ident(row.get('division_template_id'))
        unit_rows.append({'id': uid, 'country': country, 'province_id': row.get('location'), 'template_id': template,
                          **{key + '_raw': row.get(key) for key in ('army_current_supply_ratio','max_supply','supply_gain','motorization_level')},
                          'equipment_on_hand': _equipment(row.get('equipment'), model_names) if 'equipment' in row else None,
                          'units': 'save_native_not_percent', 'route_bottleneck': None})
        saved = _map(row.get('requests'))
        for kind in ('reinforcement','upgrades'):
            for index, request in enumerate(_rows(_map(saved.get(kind)).get('request'))):
                requests.append({'id': f'{uid}:{kind}:{index}', 'country': country, 'division_id': uid,
                                 'template_id': template, 'kind': kind, 'request_date': request.get('date', saved.get('date')),
                                 'equipment_variant_id': ident(request.get('equipment_variant_index')),
                                 'equipment_definition': model_names.get(ident(request.get('equipment_variant_index'))),
                                 **{k + '_raw': request.get(k) for k in ('request','total','progress','total_progress','status')},
                                 'need_by_archetype': copy.deepcopy(request.get('need')),
                                 'produced': _equipment(request.get('produced'), model_names) if 'produced' in request else None,
                                 'semantics': 'dated_saved_request_not_current_template_deficit'})
    templates = None
    if 'division_templates' in parsed:
        templates = [{'id': ident(row.get('id')), 'country': country,
                      'own_division_ids': [uid for uid, u in units.items() if ident(u.get('division_template_id')) == ident(row.get('id'))],
                      **_template_requirements(row, unit_requirements)}
                     for row in _rows(_map(parsed['division_templates']).get('division_template')) if row.get('country') == country]
    air = own_air_history(parsed, country, model_names)
    naval = None
    if 'naval_combat_result' in parsed:
        naval = []
        for report in _rows(parsed['naval_combat_result']):
            if country not in items(report.get('shown_to_countries')):
                continue
            for side in ('attacker', 'defender'):
                data = _map(report.get(side))
                if country not in items(data.get('countries')):
                    continue
                ships = []
                for ship in _rows(data.get('ship')):
                    cached = _map(ship.get('cached_info'))
                    if cached.get('tag') == country:
                        ships.append({'ship_id': ident(ship.get('unique_id')), 'name': cached.get('ship'),
                                      'strength_raw': cached.get('strength'), 'type_raw': cached.get('type'),
                                      'equipment_variant_id': ident(cached.get('highest_eq_variant'))})
                naval.append({'id': str(ident(report.get('id'))) + ':' + side, 'country': country,
                              'report_id': ident(report.get('id')), 'province_id': report.get('location'),
                              'report_date': report.get('date'), 'role': side, 'own_ships': ships,
                              'port_strike': report.get('port_strike'), 'naval_strike': report.get('naval_strike'),
                              'permission': 'explicit_saved_shown_to_country_and_own_ship_tag',
                              'period': 'historical_report_not_current_strength_or_turn_loss',
                              'enemy_details': None})
    has_units = 'division' in _map(own.get('units'))
    collections = {'supply_transport': supply_rows, 'supply_nodes': nodes, 'unit_logistics': unit_rows if has_units else None,
                   'equipment_requests': requests if has_units else None, 'template_base_requirements': templates,
                   'air_own_history': air, 'naval_own_reports': naval}
    if railway_neighbors_native is not None:
        from own_railways import own_railways
        collections['railways'] = own_railways(parsed, country, railway_neighbors_native, expected_date_raw, native_world=native_world)
    return {'schema': 'iron.own-logistics.v1', 'country': country, 'date': parsed.get('date'),
            'query_collections': collections,
            'summary': {key: len(value) if value is not None else None for key,value in collections.items()},
            'static_requirements_source': copy.deepcopy((unit_requirements or {}).get('source')),
            'unavailable': ['railway_adjacency_encoding_and_capacity', 'proven_supply_route_bottlenecks',
                            'current_full_equipment_deficits', 'tactic_id_to_engine_name', 'live_combat_width_and_modifiers',
                            'native_enemy_visibility', 'enemy_air_history_and_naval_report_details']}


def own_air_history(parsed, country, model_names=None):
    """Normal saved air combat panel entries, restricted to the current country’s wings."""
    model_names = {} if model_names is None else model_names
    air = None
    own_air = _map(_map(parsed.get('strategic_air')).get(country))
    if 'combat_history' in own_air:
        air = []
        for region, history in _map(own_air['combat_history']).items():
            if not isinstance(history, dict) or history.get('tag') != country:
                continue
            for i, row in enumerate(_rows(history.get('friend'))):
                if row.get('tag') != country:
                    continue
                air.append({'id': f'{region}:{i}', 'country': country, 'region_id': region,
                            'wing_id': row.get('id'), 'time_raw': row.get('time'), 'mission_raw': row.get('mission'),
                            'count': row.get('count'), 'equipment': _equipment(row.get('equipment'), model_names) if 'equipment' in row else None,
                            'ground_attack': row.get('ground_attack'), 'destination_raw': row.get('destination'),
                            'period': 'historical_event_at_time_raw_not_current_force_or_period_loss',
                            'source': f'strategic_air.{country}.combat_history.{region}.friend'})
    return air


def main():
    import argparse
    import json
    parser = argparse.ArgumentParser(description='Read-only own logistics from a frozen text save or existing parsed JSON')
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--save', type=Path)
    source.add_argument('--parsed-json', type=Path)
    parser.add_argument('--country', required=True)
    parser.add_argument('--game-dir', type=Path, help='Optional static base requirements; caller must match the save profile')
    parser.add_argument('--mods-json', type=Path, help='HLT effective mod descriptors for the selected save profile')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.resolve() == (args.save or args.parsed_json).resolve():
        parser.error('output must not overwrite the frozen source')
    if args.mods_json and not args.game_dir:
        parser.error('--mods-json requires --game-dir')
    if args.save:
        from parse_save import load_save
        parsed = load_save(args.save, [args.country], country_systems=True, logistics=True)
    else:
        parsed = json.loads(args.parsed_json.read_text(encoding='utf-8-sig'))
    mods = json.loads(args.mods_json.read_text(encoding='utf-8-sig')) if args.mods_json else []
    static = load_unit_requirements(args.game_dir, mods) if args.game_dir else None
    result = logistics_from_parsed(parsed, args.country, unit_requirements=static)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'country':result['country'],'date':result['date'],'summary':result['summary'], 'output':str(args.output)},ensure_ascii=False))


if __name__ == '__main__':
    main()
