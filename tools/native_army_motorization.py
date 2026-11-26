"""Own army and army-group motorization, including the normal direct-child update."""
from __future__ import annotations

from copy import deepcopy
import re

from army_actions import many
import native_private_fields as evidence

OPERATION = 'native_army_motorization_v1'
FLAG = 'native_army_motorization'
BLOCK = 'army_motorization_native'
KIND = 'army.motorization.set'
PROPOSAL = {'group_handle', 'level'}
FIELDS = PROPOSAL | {'expected_date', 'native_state', 'private_evidence'}
SCOPE = 'played_own_registered_army_or_army_group'
SCHEMA = 'iron.army-motorization-private.v1'
EVIDENCE_SUBDIRECTORY = 'army_motorization'
GROUP_FIELDS = {'group_handle', 'army_group', 'theatre_handle', 'parent_handle', 'level',
                'child_handles', 'member_handles'}


def _level(value):
    if type(value) is not int or not 0 <= value <= 2:
        raise ValueError('Army motorization level must be 0, 1 or 2')
    return value


def _handle(value, types):
    if (not isinstance(value, str) or not re.fullmatch(r'0x[0-9a-f]{1,16}', value)
            or int(value, 16) & 0xffffffff not in types or int(value, 16) >> 32 == 0):
        raise ValueError('Complete native army or theatre handle required')
    return value


def _saved_handle(row, kind):
    if (not isinstance(row, dict) or row.get('type') != kind
            or type(row.get('id')) is not int or not 0 < row['id'] <= 0xffffffff):
        raise ValueError('Saved army or theatre identity is incomplete')
    return f"0x{(row['id'] << 32) | kind:x}"


def state(raw, country, date_raw=None):
    if (not isinstance(raw, dict) or raw.get('operation') != OPERATION or raw.get('country') != country
            or raw.get('ok') is not True or raw.get('paused') is not True or raw.get('played') is not True
            or raw.get('scope') != SCOPE or type(raw.get('date_raw')) is not int or raw['date_raw'] <= 0
            or (date_raw is not None and raw['date_raw'] != date_raw) or not isinstance(raw.get('groups'), list)):
        raise ValueError('Army motorization requires paused own registered groups')
    groups = {}
    for row in raw['groups']:
        if not isinstance(row, dict) or set(row) != GROUP_FIELDS:
            raise ValueError('Incomplete registered motorization group')
        key = _handle(row['group_handle'], {53})
        _handle(row['theatre_handle'], {67})
        _level(row['level'])
        if key in groups or type(row['army_group']) is not bool:
            raise ValueError('Duplicate or untyped motorization group')
        # The shared hierarchy resolver qualified these as CArmy members;
        # this build emits both native unit-reference forms in real armies.
        for field, kinds in (('child_handles', {53}), ('member_handles', {51, 4713})):
            values = row.get(field)
            if not isinstance(values, list) or len({_handle(v, kinds) for v in values}) != len(values):
                raise ValueError('Incomplete native motorization group members')
        if row['parent_handle'] is not None:
            _handle(row['parent_handle'], {53})
        if (not row['army_group'] and row['child_handles']) or (row['army_group'] and row['member_handles']):
            raise ValueError('Ordinary and parent army roles do not match their members')
        groups[key] = row
    for key, row in groups.items():
        parent = row['parent_handle']
        if parent is not None and (parent not in groups or key not in groups[parent]['child_handles']
                                   or groups[parent]['theatre_handle'] != row['theatre_handle']):
            raise ValueError('Army parent is outside the bound hierarchy')
        if any(child not in groups or groups[child]['parent_handle'] != key for child in row['child_handles']):
            raise ValueError('Army child is outside the bound hierarchy')
    return deepcopy(raw)


def _settings(parsed, country):
    own = parsed['countries'][country]['theatres']
    result = {}
    for theatre in many(own['theatre']):
        theatre_handle = _saved_handle(theatre['id'], 67)
        for field, army_group in (('orders_group', False), ('field_marshal_group', True)):
            for row in many(theatre.get(field)):
                group = _saved_handle(row['id'], 53)
                if group in result or row.get('field_marshal_group') is not army_group:
                    raise ValueError('Saved army group is duplicated or has the wrong role')
                children = sorted((_saved_handle(child, 53) for child in many(row.get('orders_group'))), key=lambda h:int(h,16))
                result[group] = {'level': _level(row['motorization_level']), 'army_group': army_group,
                                 'theatre_handle': theatre_handle, 'child_handles': children}
    return result


def _native_settings(snapshot):
    fields = ('level', 'army_group', 'theatre_handle', 'child_handles')
    return {row['group_handle']: {k: row[k] for k in fields} for row in snapshot['groups']}


def write_evidence(parsed, country, date_raw, path, source_save=None):
    return evidence.seal(SCHEMA, country, parsed['date'], date_raw, _settings(parsed, country), path, source_save)


def read_evidence(ref, country, date_raw):
    return evidence.read(ref, SCHEMA, country, date_raw)


def private_parsed(value):
    # Auditing the durable saved material uses the same normalized saved inventory.
    return {'date': value['date'], 'army_motorization_private': value['settings']}


def project(parsed, raw, country):
    current = state(raw, country)
    if _settings(parsed, country) != _native_settings(current):
        raise ValueError('Matching save differs from registered army motorization')
    return current


def group(snapshot, key):
    _handle(key, {53})
    row = next((row for row in snapshot['groups'] if row['group_handle'] == key), None)
    if row is None:
        raise ValueError('Army is not present in the frozen own registry')
    return row


def bind(target, block, country, date_raw):
    if set(target) != PROPOSAL:
        raise ValueError('Choose only a registered group handle and motorization level')
    args = {**deepcopy(target), 'expected_date': date_raw, 'native_state': state(block['state'], country, date_raw),
            'private_evidence': deepcopy(block['private_evidence'])}
    payload(country, args, build=True)
    return args


def payload(country, args, *, build=False):
    if set(args) != FIELDS:
        raise ValueError('Wrong army motorization fields')
    date, target = args['expected_date'], _level(args['level'])
    raw = state(args['native_state'], country, date)
    before = read_evidence(args['private_evidence'], country, date)
    if before['settings'] != _native_settings(raw):
        raise ValueError('Sealed save differs from the frozen army group')
    row = group(raw, args['group_handle'])
    if row['level'] == target:
        raise ValueError('Army motorization already selected')
    return OPERATION, f"{'build' if build else 'normalPost'} {country} {date} {row['group_handle']} {row['level']} {target}"


def matches_receipt(args, receipt, *, posted):
    raw = args['native_state']
    before = group(raw, args['group_handle'])
    return (isinstance(receipt, dict) and receipt.get('ok') is True
            and receipt.get('operation') == OPERATION and receipt.get('country') == raw['country']
            and receipt.get('date_raw') == args['expected_date'] and receipt.get('group_handle') == args['group_handle']
            and receipt.get('group_child_handles') == before['child_handles']
            and type(receipt.get('previous_level')) is int and receipt['previous_level'] == before['level']
            and type(receipt.get('target_level')) is int and receipt['target_level'] == args['level']
            and receipt.get('constructed_verified') is True and receipt.get('can_execute') is True
            and receipt.get('posted') is posted and receipt.get('queue_accepted') is posted
            and 'actual_setting_changed' in receipt and receipt['actual_setting_changed'] is None)


def baseline(args, current):
    if state(current, args['native_state']['country'], args['expected_date']) != args['native_state']:
        raise ValueError('Army motorization or hierarchy changed before posting')


def retention_target(args):
    root = group(args['native_state'], args['group_handle'])
    return {h: args['level'] for h in (args['group_handle'], *root['child_handles'])}


def effect(args, current, *, before=None, after_clock=False, verified_target=None):
    try:
        current = state(current, args['native_state']['country'])
        target = retention_target(args)
        if after_clock:
            root = group(current, args['group_handle'])
            return (verified_target == target and set(root['child_handles']) == set(target) - {args['group_handle']}
                    and all(group(current, h)['level'] == value for h, value in target.items()))
        expected = deepcopy(before or args['native_state'])
        for h, value in target.items():
            group(expected, h)['level'] = value
        return current['date_raw'] == args['expected_date'] and current == expected
    except (KeyError, ValueError, TypeError):
        return False


def saved_checks(args, parsed):
    country = args['native_state']['country']
    before = read_evidence(args['private_evidence'], country, args['expected_date'])
    current = parsed.get('army_motorization_private')
    if current is None:
        current = _settings(parsed, country)
    expected = deepcopy(before['settings'])
    target = retention_target(args)
    for h, value in target.items():
        expected[h]['level'] = value
    checks = {'same_date': parsed['date'] == before['date'], 'exact_saved_army_levels_and_children': current == expected}
    return {'verified': all(checks.values()), 'checks': checks, 'actual_supply_effect': None, 'cost': None}


def collections(block, country, date_raw):
    current = state(block['state'], country, date_raw)
    return [{'id': row['group_handle'], 'country': country, 'date_raw': date_raw, 'scope': SCOPE,
             'group_handle': row['group_handle'], 'level': row['level'], 'army_group': row['army_group'],
             'affected_child_handles': row['child_handles'], 'member_count': len(row['member_handles'])}
            for row in current['groups']]
