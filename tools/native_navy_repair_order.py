"""Own whole-task-force immediate repair order with separate saved destination evidence."""
from __future__ import annotations

from copy import deepcopy

from native_army_motorization import _handle, _saved_handle
from naval_air_actions import fleets, items, task_forces
import native_private_fields as evidence

OPERATION = 'native_navy_repair_order_v2'
FLAG = 'native_navy_repair_order'
BLOCK = 'navy_repair_order_native'
KIND = 'navy.repair.order'
PROPOSAL = {'task_force_handle', 'command'}
FIELDS = PROPOSAL | {'expected_date', 'native_state', 'private_evidence'}
SCOPE = 'played_own_task_force_repair_order'
SCHEMA = 'iron.navy-repair-order-private.v1'
EVIDENCE_SUBDIRECTORY = 'navy_repair_order'
SAVED_FIELDS = ('fleet_handle', 'mission', 'location', 'repair_mode', 'repair_target', 'path', 'detached')
NATIVE_FIELDS = {'handle', *SAVED_FIELDS, 'state_raw', 'nearby_port', 'manual_override', 'repair_needed'}


def _unsigned(value):
    if type(value) is not int or not 0 <= value <= 0xffffffff:
        raise ValueError('Expected exact unsigned native repair field')
    return value


def _path(value):
    if not isinstance(value, list) or any(_unsigned(v) == 0 for v in value):
        raise ValueError('Malformed naval movement path')
    return value


def state(raw, country, date_raw=None):
    if (not isinstance(raw, dict) or raw.get('operation') != OPERATION or raw.get('country') != country
            or raw.get('ok') is not True or raw.get('paused') is not True or raw.get('played') is not True
            or raw.get('scope') != SCOPE or type(raw.get('date_raw')) is not int or raw['date_raw'] <= 0
            or (date_raw is not None and raw['date_raw'] != date_raw) or not isinstance(raw.get('tasks'), list)):
        raise ValueError('Repair order requires exact paused own task force')
    handles = set()
    for row in raw['tasks']:
        if not isinstance(row, dict) or set(row) != NATIVE_FIELDS:
            raise ValueError('Incomplete native repair row')
        key = _handle(row['handle'], {51, 61})
        _handle(row['fleet_handle'], {61})
        if key in handles or any(type(row[k]) is not bool for k in ('detached', 'manual_override', 'repair_needed')):
            raise ValueError('Inconsistent task-force repair row')
        handles.add(key)
        for name in ('mission', 'location', 'repair_mode', 'repair_target', 'state_raw', 'nearby_port'):
            _unsigned(row[name])
        _path(row['path'])
    return {**deepcopy(raw), 'tasks': sorted(deepcopy(raw['tasks']), key=lambda row: int(row['handle'], 16))}


def _settings(parsed, country):
    if 'navy_repair_order_private' in parsed:
        return parsed['navy_repair_order_private']
    result = {}
    for fleet in fleets(parsed, country).values():
        fleet_handle = _saved_handle(fleet['id'], 61)
        for row in task_forces(fleet).values():
            identity = row['id']
            if identity['type'] not in (51, 61):
                raise ValueError('Unrecognized saved task-force identity kind')
            key = _saved_handle(identity, identity['type'])
            if key in result or row.get('logical_country') != country:
                raise ValueError('Saved task force lacks exact own identity')
            result[key] = {'fleet_handle': fleet_handle, 'mission': _unsigned(row['mission']['mission']),
                           'location': _unsigned(row['location']), 'repair_mode': _unsigned(row['repair_mode']),
                           'repair_target': _unsigned(row.get('repair_target', 0)), 'path': _path(items(row.get('path'))),
                           'detached': bool(row.get('repair_parent'))}
    return result


def project(parsed, raw, country):
    current = state(raw, country)
    if _settings(parsed, country) != {x['handle']: {key: x[key] for key in SAVED_FIELDS} for x in current['tasks']}:
        raise ValueError('Matching save differs from own task-force repair inventory')
    return current


def write_evidence(parsed, country, date_raw, path, source_save=None):
    return evidence.seal(SCHEMA, country, parsed['date'], date_raw, _settings(parsed, country), path, source_save)


def read_evidence(ref, country, date_raw):
    return evidence.read(ref, SCHEMA, country, date_raw)


def private_parsed(value):
    return {'date': value['date'], 'navy_repair_order_private': value['settings']}


def _selected(args, raw):
    match = _handle(args['task_force_handle'], {51, 61})
    for row in raw['tasks']:
        if row['handle'] == match:
            return row
    raise ValueError('No such exact own task force')


def _command(row):
    if row['detached']:
        return None
    if row['state_raw'] == 1 and row['repair_target'] and row['manual_override']:
        return 'cancel'
    if not row['state_raw'] and not row['repair_target'] and row['repair_needed'] and row['nearby_port'] and not row['path']:
        return 'start'
    return None


def _port(row, action):
    return row['nearby_port'] if action == 'start' else row['repair_target']


def _policy(row, action):
    # Stock manual cancel disables the repair policy when any ship still needs repair.
    return 0 if action == 'cancel' and row['repair_needed'] else row['repair_mode']


def bind(target, block, country, date_raw):
    if set(target) != PROPOSAL:
        raise ValueError('Choose own task-force repair start or cancel')
    args = {**deepcopy(target), 'expected_date': date_raw, 'native_state': state(block['state'], country, date_raw),
            'private_evidence': deepcopy(block['private_evidence'])}
    payload(country, args, build=True)
    return args


def payload(country, args, *, build=False):
    if set(args) != FIELDS or args['command'] not in ('start', 'cancel'):
        raise ValueError('Repair command must be start or cancel')
    date = args['expected_date']
    raw = state(args['native_state'], country, date)
    project(private_parsed(read_evidence(args['private_evidence'], country, date)), raw, country)
    row = _selected(args, raw)
    command = args['command']
    if _command(row) != command:
        raise ValueError('No eligible repair operation for this independently controlled task force')
    return OPERATION, (f"{'build' if build else 'normalPost'} {country} {date} {command} "
                       f"{row['fleet_handle']} {row['handle']} {row['repair_mode']} {_port(row, command)} normal")


def matches_receipt(args, receipt, *, posted):
    raw = args['native_state']
    row = _selected(args, raw)
    command = args['command']
    expected = dict(operation=OPERATION, country=raw['country'], date_raw=args['expected_date'],
                    command=command, fleet_handle=row['fleet_handle'], handle=row['handle'],
                    port=_port(row, command), repair_mode_before=row['repair_mode'],
                    expected_repair_mode_after=_policy(row, command))
    return (isinstance(receipt, dict) and receipt.get('ok') is True
            and all(receipt.get(k) == v and type(receipt[k]) is type(v) for k, v in expected.items())
            and receipt.get('constructed_verified') is True and receipt.get('can_execute') is True
            and receipt.get('posted') is posted and receipt.get('queue_accepted') is posted
            and 'repair_effect' in receipt and receipt['repair_effect'] is None)


def baseline(args, current):
    if state(current, args['native_state']['country'], args['expected_date']) != args['native_state']:
        raise ValueError('Repair status or task-force membership changed before posting')


def retention_target(args):
    row = _selected(args, args['native_state'])
    command = args['command']
    return {'handle': row['handle'], 'fleet_handle': row['fleet_handle'],
            'state_raw': int(command == 'start'), 'repair_target': _port(row, command) if command == 'start' else 0,
            'repair_mode': _policy(row, command)}


def effect(args, current, *, before=None, after_clock=False, verified_target=None):
    try:
        raw = state(current, args['native_state']['country'])
        row = _selected(args, raw)
        target = retention_target(args)
        if any(row[key] != value for key, value in target.items()):
            return False
        if after_clock:
            return verified_target == target
        prior = state(before or args['native_state'], raw['country'], args['expected_date'])
        old = _selected(args, prior)
        allowed = {'state_raw', 'repair_target', 'repair_mode', 'nearby_port', 'path'}
        if args['command'] == 'start':
            allowed.add('manual_override')
            mode_ok = row['manual_override']
        else:
            mode_ok = row['manual_override'] == old['manual_override'] and not row['path']
        return (raw['date_raw'] == args['expected_date'] and mode_ok
                and not row['detached']
                and all(row[key] == old[key] for key in NATIVE_FIELDS - allowed)
                and [x for x in raw['tasks'] if x['handle'] != row['handle']] ==
                    [x for x in prior['tasks'] if x['handle'] != row['handle']])
    except (KeyError, ValueError, TypeError):
        return False


def saved_checks(args, parsed):
    country = args['native_state']['country']
    before = read_evidence(args['private_evidence'], country, args['expected_date'])
    current = _settings(parsed, country)
    expected = deepcopy(before['settings'])
    target = retention_target(args)
    key = target['handle']
    # Starting a repair order can generate its own route; validate scope and separately bind actual destination.
    same_native_route_scope = bool(key in current and (
        args['command'] == 'start' or current[key]['path'] == []))
    expected[key].update(repair_target=target['repair_target'], repair_mode=target['repair_mode'],
                         path=current[key]['path'] if key in current else [])
    checks = {'same_date': parsed['date'] == before['date'], 'repair_policy_mission_and_destination': current == expected,
              'original_path_cleared_for_cancel': same_native_route_scope}
    return {'verified': all(checks.values()), 'checks': checks, 'actual_supply_effect': None, 'cost': None}


def collections(block, country, date_raw):
    raw = state(block['state'], country, date_raw)
    return [{'id': row['handle'], 'task_force_handle': row['handle'], 'fleet_handle': row['fleet_handle'],
             'command': _command(row), 'repair_target': row['repair_target'] or None, 'location_province': row['location'],
             'nearby_port': row['nearby_port'] or None, 'repair_needed': row['repair_needed'],
             'repair_mode': row['repair_mode'], 'cancel_will_disable_auto_repair': _command(row) == 'cancel' and
                row['repair_needed'] and row['repair_mode'] != 0,
             'has_movement_path': bool(row['path']), 'country': country, 'date_raw': date_raw, 'scope': SCOPE}
            for row in raw['tasks']]
