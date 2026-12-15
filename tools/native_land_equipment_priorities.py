"""Paused land theater / recruitment allocation priorities, bound to own saved rows."""
from __future__ import annotations

from copy import deepcopy

from army_actions import many
from native_army_motorization import _handle, _saved_handle
import native_private_fields as evidence
from native_supply_transport_priority import LABELS, _priority

OPERATION = 'native_land_equipment_priorities_v1'
FLAG = 'native_land_equipment_priorities'
BLOCK = 'land_equipment_priorities_native'
KIND = 'land.equipment.priority.set'
PROPOSAL = {'setting', 'handle', 'priority'}
FIELDS = PROPOSAL | {'expected_date', 'native_state', 'private_evidence'}
SCOPE = 'played_own_land_theater_and_recruitment_equipment'
SCHEMA = 'iron.land-equipment-priorities-private.v1'
EVIDENCE_SUBDIRECTORY = 'land_equipment_priorities'
TYPES = {'recruitment': 64, 'theater': 68}


def _setting(value):
    if not isinstance(value, str) or value not in TYPES:
        raise ValueError('Choose recruitment or theater')
    return value


def _row_map(raw, setting):
    result = {}
    if not isinstance(raw, list):
        raise ValueError('Missing own land priority inventory: ' + setting)
    for row in raw:
        if not isinstance(row, dict) or set(row) != {'handle', 'parent_handle', 'priority'}:
            raise ValueError('Incomplete land priority row')
        key = _handle(row['handle'], {TYPES[setting]})
        parent = row['parent_handle']
        if setting == 'theater':
            _handle(parent, {67})
        elif parent is not None:
            raise ValueError('Recruitment priority cannot have a theater parent')
        if key in result:
            raise ValueError('Duplicate land priority identity')
        result[key] = {'parent_handle': parent, 'priority': _priority(row['priority'])}
    return result


def _native_settings(raw):
    return {setting: _row_map(raw.get(setting), setting) for setting in TYPES}


def state(raw, country, date_raw=None):
    if (not isinstance(raw, dict) or raw.get('operation') != OPERATION or raw.get('country') != country
            or raw.get('ok') is not True or raw.get('paused') is not True or raw.get('played') is not True
            or raw.get('scope') != SCOPE or type(raw.get('date_raw')) is not int or raw['date_raw'] <= 0
            or (date_raw is not None and raw['date_raw'] != date_raw)):
        raise ValueError('Land priority needs the current paused own allocations')
    result = deepcopy(raw)
    for setting, rows in _native_settings(raw).items():
        result[setting] = [{'handle': key, **value} for key, value in sorted(rows.items())]
    return result


def _settings(parsed, country):
    if 'land_equipment_priority_private' in parsed:
        return parsed['land_equipment_priority_private']
    own = parsed['countries'][country]
    if not all(isinstance(own.get(k), dict) for k in ('theatres', 'deployment')):
        raise ValueError('Land priority requires own saved theater and recruitment registries')
    recruitment = [
        {'handle': _saved_handle(row['id'], 64), 'parent_handle': None, 'priority': row['priority']}
        for row in many(own['deployment'].get('military_deployment_conveyor'))
    ]
    theater = []
    for parent in many(own['theatres'].get('theatre')):
        parent_handle = _saved_handle(parent['id'], 67)
        theater.extend({'handle': _saved_handle(row['id'], 68), 'parent_handle': parent_handle,
                        'priority': row['priority']} for row in many(parent.get('theater_group')))
    return _native_settings({'recruitment': recruitment, 'theater': theater})


def project(parsed, raw, country):
    current = state(raw, country)
    if _settings(parsed, country) != _native_settings(current):
        raise ValueError('Matching save differs from native recruitment or theater priorities')
    return current


def write_evidence(parsed, country, date_raw, path, source_save=None):
    return evidence.seal(SCHEMA, country, parsed['date'], date_raw, _settings(parsed, country), path, source_save)


def read_evidence(ref, country, date_raw):
    value = evidence.read(ref, SCHEMA, country, date_raw)
    settings = value['settings']
    if not isinstance(settings, dict) or set(settings) != set(TYPES):
        raise ValueError('Incomplete land priorities in matching save')
    for setting in TYPES:
        _row_map([{'handle': key, **row} for key, row in settings[setting].items()], setting)
    return value


def private_parsed(value):
    return {'date': value['date'], 'land_equipment_priority_private': value['settings']}


def bind(target, block, country, date_raw):
    if set(target) != PROPOSAL:
        raise ValueError('Choose an own land priority kind, handle and rank')
    args = {**deepcopy(target), 'expected_date': date_raw, 'native_state': state(block['state'], country, date_raw),
            'private_evidence': deepcopy(block['private_evidence'])}
    payload(country, args, build=True)
    return args


def _selected(args, raw):
    setting = _setting(args['setting'])
    key = _handle(args['handle'], {TYPES[setting]})
    row = _row_map(raw[setting], setting).get(key)
    if row is None:
        raise ValueError('Land priority target not in own matching registry')
    return setting, key, row


def payload(country, args, *, build=False):
    if set(args) != FIELDS:
        raise ValueError('Wrong land priority fields')
    target, date = _priority(args['priority']), args['expected_date']
    raw = state(args['native_state'], country, date)
    saved = read_evidence(args['private_evidence'], country, date)
    project(private_parsed(saved), raw, country)
    setting, key, row = _selected(args, raw)
    if target == row['priority']:
        raise ValueError('Land priority already selected')
    return OPERATION, f"{'build' if build else 'normalPost'} {country} {date} {setting} {key} {row['priority']} {target}"


def matches_receipt(args, receipt, *, posted):
    setting, key, row = _selected(args, args['native_state'])
    return (isinstance(receipt, dict) and receipt.get('ok') is True and receipt.get('operation') == OPERATION
            and receipt.get('country') == args['native_state']['country'] and receipt.get('date_raw') == args['expected_date']
            and receipt.get('setting') == setting and receipt.get('handle') == key
            and type(receipt.get('before_priority')) is int and receipt['before_priority'] == row['priority']
            and type(receipt.get('target_priority')) is int and receipt['target_priority'] == args['priority']
            and receipt.get('constructed_verified') is True and receipt.get('can_execute') is True
            and receipt.get('posted') is posted and receipt.get('queue_accepted') is posted
            and 'actual_setting_changed' in receipt and receipt['actual_setting_changed'] is None)


def baseline(args, current):
    if state(current, args['native_state']['country'], args['expected_date']) != args['native_state']:
        raise ValueError('Land priority settings or target membership changed before posting')


def retention_target(args):
    setting, key, before = _selected(args, args['native_state'])
    return {'setting': setting, 'handle': key, 'row': {**before, 'priority': args['priority']}}


def effect(args, current, *, before=None, after_clock=False, verified_target=None):
    try:
        raw = state(current, args['native_state']['country'])
        settings = _native_settings(raw)
        target = retention_target(args)
        setting, key, row = target['setting'], target['handle'], target['row']
        if after_clock:
            return verified_target == target and settings[setting].get(key) == row
        expected = _native_settings(before or args['native_state'])
        expected[setting][key] = row
        return raw['date_raw'] == args['expected_date'] and settings == expected
    except (KeyError, ValueError, TypeError):
        return False


def saved_checks(args, parsed):
    country = args['native_state']['country']
    before = read_evidence(args['private_evidence'], country, args['expected_date'])
    current = _settings(parsed, country)
    target = retention_target(args)
    expected = deepcopy(before['settings'])
    expected[target['setting']][target['handle']] = target['row']
    checks = {'same_date': parsed['date'] == before['date'], 'exact_saved_land_priorities_and_scope': current == expected}
    return {'verified': all(checks.values()), 'checks': checks, 'actual_supply_effect': None, 'cost': None}


def collections(block, country, date_raw):
    native = state(block['state'], country, date_raw)
    return [{'id': row['handle'], 'setting': setting, 'country': country, 'date_raw': date_raw,
             **row, 'label': LABELS[row['priority']], 'scope': SCOPE}
            for setting in TYPES for row in native[setting]]
