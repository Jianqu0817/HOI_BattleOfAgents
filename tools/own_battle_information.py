"""Pure SDK/projection for paused, played-country native combat-window width.

The supplied callback owns transport and journals. This module never attaches to
or reads a process, parses a save, switches countries, or advances the clock.
"""
import re

OPERATION = 'native_battle_information_v2'
SCHEMA = 'iron.native-own-battle-information.v2'
SOURCE = 'normal_combat_window_virtual_0xd0_0x133dc00'
SCOPE = 'played_country_participating_battles_only'


def list_payload(country, date_raw):
    if not isinstance(country, str) or not re.fullmatch(r'[A-Z]{3}', country):
        raise ValueError('native battle information requires country TAG')
    if type(date_raw) is not int or not 0 < date_raw <= 0x7fffffff:
        raise ValueError('native battle information requires fresh native date')
    return f'list {country} {date_raw}'


def battle_information_rows(raw, country, date_raw):
    """Whitelist shared battle width only; never propagate extra enemy fields."""
    list_payload(country, date_raw)
    if (not isinstance(raw, dict) or raw.get('ok') is not True
            or raw.get('schema') != SCHEMA or raw.get('country') != country
            or type(raw.get('date_raw')) is not int or raw['date_raw'] != date_raw
            or raw.get('paused') is not True or raw.get('source') != SOURCE
            or raw.get('scope') != SCOPE or type(raw.get('fixed_point_scale')) is not int
            or raw['fixed_point_scale'] != 100000 or not isinstance(raw.get('battles'), list)):
        raise ValueError('native own battle country/date/scope/source mismatch')
    rows, seen = [], set()
    for battle in raw['battles']:
        if not isinstance(battle, dict):
            raise ValueError('invalid own battle row')
        handle, province, width = (battle.get(k) for k in
            ('battle_handle', 'province_id', 'actual_combat_width_raw'))
        if (not isinstance(handle, str) or not re.fullmatch(r'0x[0-9a-fA-F]{1,16}', handle)
                or not int(handle, 16) >> 32 or int(handle, 16) in seen
                or type(province) is not int or not 0 < province <= 0x7fffffff
                or type(width) is not int or not 0 < width <= 0x7fffffffffffffff):
            raise ValueError('invalid or duplicate own native battle identity/width')
        seen.add(int(handle, 16))
        rows.append({'id': handle.lower(), 'battle_handle': handle.lower(),
                     'country': country, 'date_raw': date_raw, 'province_id': province,
                     'actual_combat_width_raw': width, 'fixed_point_scale': 100000,
                     'actual_combat_width': width / 100000,
                     'source': SOURCE, 'scope': SCOPE,
                     'weather_modifier': None, 'terrain_modifier': None,
                     'supply_modifier': None})
    return rows


def collect_country(call, country, date_raw):
    """Issue one already-played/paused list call and return validated own rows."""
    raw = call(OPERATION, list_payload(country, date_raw))
    return battle_information_rows(raw, country, date_raw)
