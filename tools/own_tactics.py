"""Resolve own saved tactic IDs with a same-date engine catalog, never file order."""
import copy
import re
from pathlib import Path
import sys


def tactic_catalog(raw, expected_date_raw):
    if (not isinstance(raw, dict) or raw.get('ok') is not True or raw.get('schema') != 'iron.native-tactics.v1'
            or type(expected_date_raw) is not int or raw.get('date_raw') != expected_date_raw
            or not isinstance(raw.get('rows'),list) or not 1 <= len(raw['rows']) <= 1024):
        raise ValueError('Tactic catalog schema/date does not match native snapshot')
    result = {}
    keys = set()
    for row in raw['rows']:
        if (not isinstance(row,dict) or type(row.get('id')) is not int or row['id'] < 0
                or not isinstance(row.get('key'),str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,128}',row['key'])
                or type(row.get('is_null')) is not bool or row['id'] in result or row['key'] in keys):
            raise ValueError('Invalid or duplicate engine tactic identity')
        result[row['id']] = copy.deepcopy(row)
        keys.add(row['key'])
    return result


def load_tactic_names(game_dir, keys, mods=(), language='simp_chinese'):
    dependency = str(Path(__file__).resolve().parents[1] / '.deps' / 'hoi4-live-tools')
    if dependency not in sys.path:
        sys.path.insert(0, dependency)
    from hoi4_live.gamedata.loc import Localisation
    return Localisation(str(game_dir),[m['path'] for m in mods],language=language).get_many(keys)


def resolve_own_battle_tactics(battles, catalog, expected_date_raw, *, names=None):
    """Input battles must already be own-filtered by information_from_parsed."""
    index = tactic_catalog(catalog, expected_date_raw)
    result = copy.deepcopy(battles)
    for row in result or []:
        raw_id = row.get('tactic_id_raw')
        entry = index.get(raw_id) if type(raw_id) is int else None
        row['tactic'] = ({'id': raw_id,'key':entry['key'],'name':(names or {}).get(entry['key']),
                         'is_null':entry['is_null'],'source':'same_date_engine_tactic_registry',
                         'country_unlocked':None} if entry is not None else None)
        row['tactic_resolution'] = 'resolved_engine_registry' if entry is not None else 'unknown_id_not_in_catalog'
    return result
