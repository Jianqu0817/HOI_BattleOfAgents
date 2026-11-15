"""Pure SDK for own units' cached normal battle-tooltip modifier rows.

No process access, combat recomputation, save parsing, country switching or clock.
"""
from own_battle_information import list_payload

OPERATION = 'native_battle_unit_modifiers_v1'
SCHEMA = 'iron.native-own-battle-unit-modifiers.v1'
SOURCE = 'normal_unit_combat_tooltip_cached_modifier_rows'
SCOPE = 'played_country_own_participating_units_only'
MODIFIERS = {'weather': (28, 'BM_WEATHER'), 'terrain': (27, 'BM_TERRAIN'),
             'supply': (17, 'BM_SUPPLY')}


def modifier_rows(raw, country, date_raw):
    """Bind a same-date own receipt; null is never filled with zero."""
    import re
    list_payload(country, date_raw)
    if (not isinstance(raw, dict) or raw.get('ok') is not True
            or raw.get('schema') != SCHEMA or raw.get('country') != country
            or type(raw.get('date_raw')) is not int or raw['date_raw'] != date_raw
            or raw.get('paused') is not True or raw.get('source') != SOURCE
            or raw.get('scope') != SCOPE or type(raw.get('fixed_point_scale')) is not int
            or raw['fixed_point_scale'] != 100000 or not isinstance(raw.get('units'), list)):
        raise ValueError('own unit modifier country/date/scope/source mismatch')
    rows, seen = [], set()
    for unit in raw['units']:
        if not isinstance(unit, dict):
            raise ValueError('invalid own unit modifier row')
        handles = [unit.get(k) for k in ('unit_handle', 'battle_handle')]
        if any(not isinstance(h, str) or not re.fullmatch(r'0x[0-9a-fA-F]{1,16}', h)
               or not int(h, 16) >> 32 for h in handles):
            raise ValueError('complete native unit/battle handles required')
        pair = tuple(int(h, 16) for h in handles)
        if pair in seen:
            raise ValueError('duplicate unit/battle modifier row')
        seen.add(pair)
        unit_handle, battle_handle = (hex(h) for h in pair)
        province, role = unit.get('province_id'), unit.get('role')
        attribution, modifiers = unit.get('cache_attribution'), unit.get('modifiers')
        if (type(province) is not int or province <= 0 or role not in ('attacker', 'defender')
                or attribution not in ('single_current_battle', 'unsupported_multiple_current_battles')
                or not isinstance(modifiers, dict) or set(modifiers) != set(MODIFIERS)):
            raise ValueError('invalid own battle modifier context')
        projected = {}
        for name, (expected_id, expected_key) in MODIFIERS.items():
            value = modifiers[name]
            if value is None:
                projected[name] = None
                continue
            if (attribution != 'single_current_battle' or not isinstance(value, dict)
                    or type(value.get('engine_modifier_id')) is not int
                    or value['engine_modifier_id'] != expected_id or value.get('key') != expected_key
                    or any(type(value.get(k)) is not int or not -(2**63) <= value[k] < 2**63
                           for k in ('attack_delta_raw', 'defence_delta_raw'))):
                raise ValueError('invalid independent modifier identity/value')
            projected[name] = {'engine_modifier_id': expected_id, 'key': expected_key,
                              'attack_delta_raw': value['attack_delta_raw'],
                              'defence_delta_raw': value['defence_delta_raw'],
                              'attack_delta': value['attack_delta_raw'] / 100000,
                              'defence_delta': value['defence_delta_raw'] / 100000,
                              'attack_delta_percent': value['attack_delta_raw'] / 1000,
                              'defence_delta_percent': value['defence_delta_raw'] / 1000}
        rows.append({'id': f'{unit_handle}@{battle_handle}', 'unit_handle': unit_handle,
                     'battle_handle': battle_handle, 'province_id': province, 'role': role,
                     'country': country, 'date_raw': date_raw, 'observed_date_raw': date_raw,
                     'computed_date_raw': None, 'fixed_point_scale': 100000,
                     'source': SOURCE, 'scope': SCOPE, 'cache_attribution': attribution,
                     'modifiers': projected})
    return rows


def collect_country(call, country, date_raw):
    return modifier_rows(call(OPERATION, list_payload(country, date_raw)), country, date_raw)
