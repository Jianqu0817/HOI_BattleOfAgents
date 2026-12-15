"""Ordinary replace/append/stop navigation orders for one own task force."""
from __future__ import annotations

from copy import deepcopy

from native_army_motorization import _handle
import native_navy_repair_order as own_navy
import native_private_fields as evidence

OPERATION = 'native_navy_movement_v3'
FLAG = 'native_navy_movement'
BLOCK = 'navy_movement_native'
KIND = 'navy.task_force.route'
PROPOSAL = {'task_force_handle', 'mode', 'destination_province_id'}
FIELDS = PROPOSAL | {'expected_date', 'native_state', 'private_evidence'}
SCOPE = 'played_own_task_force_movement'
SCHEMA = 'iron.navy-movement-private.v1'
EVIDENCE_SUBDIRECTORY = 'navy_movement'
SAVED_FIELDS = ('fleet_handle', 'mission', 'location', 'detached', 'path')
NATIVE_FIELDS = {'handle', 'repair_state', 'order_target_raw', *SAVED_FIELDS}
MODES = ('replace', 'append', 'stop')
PATROL_MISSION = 1


def state(raw, country, date_raw=None):
    if (not isinstance(raw, dict) or raw.get('operation') != OPERATION or raw.get('country') != country
            or raw.get('ok') is not True or raw.get('paused') is not True or raw.get('played') is not True
            or raw.get('scope') != SCOPE or type(raw.get('date_raw')) is not int or raw['date_raw'] <= 0
            or (date_raw is not None and raw['date_raw'] != date_raw) or not isinstance(raw.get('tasks'), list)):
        raise ValueError('Task-force movement requires exact paused own task force')
    handles = set()
    for row in raw['tasks']:
        if not isinstance(row, dict) or set(row) != NATIVE_FIELDS:
            raise ValueError('Incomplete native task-force movement row')
        key = _handle(row['handle'], {51, 61})
        _handle(row['fleet_handle'], {61})
        if key in handles or type(row['detached']) is not bool:
            raise ValueError('Inconsistent task-force movement identity')
        handles.add(key)
        for name in ('mission', 'location', 'repair_state', 'order_target_raw'):
            own_navy._unsigned(row[name])
        own_navy._path(row['path'])
    return {**deepcopy(raw), 'tasks': sorted(deepcopy(raw['tasks']), key=lambda row: int(row['handle'], 16))}


def _settings(parsed, country):
    if 'navy_movement_private' in parsed:
        return parsed['navy_movement_private']
    return {key: {field: value[field] for field in SAVED_FIELDS}
            for key, value in own_navy._settings(parsed, country).items()}


def project(parsed, raw, country):
    current = state(raw, country)
    if _settings(parsed, country) != {x['handle']: {key: x[key] for key in SAVED_FIELDS} for x in current['tasks']}:
        raise ValueError('Matching save differs from own task-force navigation inventory')
    return current


def write_evidence(parsed, country, date_raw, path, source_save=None):
    return evidence.seal(SCHEMA, country, parsed['date'], date_raw, _settings(parsed, country), path, source_save)


def read_evidence(ref, country, date_raw):
    return evidence.read(ref, SCHEMA, country, date_raw)


def private_parsed(value):
    return {'date': value['date'], 'navy_movement_private': value['settings']}


def _selected(args, raw):
    key = _handle(args['task_force_handle'], {51, 61})
    for row in raw['tasks']:
        if row['handle'] == key:
            return row
    raise ValueError('No such exact own task force')


def _route_request(args, row):
    mode, target = args['mode'], args['destination_province_id']
    if mode not in MODES or row['detached'] or row['repair_state']:
        raise ValueError('Select normal movement outside repair/detachment')
    if mode == 'stop':
        if target is not None or not row['path']:
            raise ValueError('Stop takes null destination and a current route')
        return 'stop', 0, 0
    if (not own_navy._unsigned(target) or (row['path'] and target == row['path'][-1])
            or (mode == 'replace' and target == row['location']) or (mode == 'append' and not row['path'])):
        raise ValueError('Choose a different destination; append requires an existing route')
    if mode == 'append' and target in row['path']:
        raise ValueError('This destination is already on the route; use replace to shorten it')
    return 'move', target, int(mode == 'append')


def bind(target, block, country, date_raw):
    if set(target) != PROPOSAL:
        raise ValueError('Choose own task force, route mode and destination')
    args = {**deepcopy(target), 'expected_date': date_raw, 'native_state': state(block['state'], country, date_raw),
            'private_evidence': deepcopy(block['private_evidence'])}
    payload(country, args, build=True)
    return args


def payload(country, args, *, build=False):
    if set(args) != FIELDS:
        raise ValueError('Wrong task-force movement fields')
    date = args['expected_date']
    raw = state(args['native_state'], country, date)
    project(private_parsed(read_evidence(args['private_evidence'], country, date)), raw, country)
    row = _selected(args, raw)
    command, target, append = _route_request(args, row)
    path = ','.join(map(str, row['path'])) or '-'
    return OPERATION, (f"{'build' if build else 'normalPost'} {country} {date} {command} {row['fleet_handle']} "
                       f"{row['handle']} {row['location']} {row['mission']} {row['order_target_raw']} {path} {target} {append}")


def matches_receipt(args, receipt, *, posted):
    raw = args['native_state']
    row = _selected(args, raw)
    command, target, append = _route_request(args, row)
    expected = dict(operation=OPERATION, country=raw['country'], date_raw=args['expected_date'],
                    command=command, fleet_handle=row['fleet_handle'], handle=row['handle'], target=target, append=append)
    return (isinstance(receipt, dict) and receipt.get('ok') is True
            and all(receipt.get(k) == v and type(receipt[k]) is type(v) for k, v in expected.items())
            and receipt.get('constructed_verified') is True and receipt.get('can_execute') is True
            and receipt.get('posted') is posted and receipt.get('queue_accepted') is posted
            and 'movement_effect' in receipt and receipt['movement_effect'] is None)


def baseline(args, current):
    if state(current, args['native_state']['country'], args['expected_date']) != args['native_state']:
        raise ValueError('Task-force location, mission, movement or membership changed before posting')


def _path_matches(args, path, old_path):
    if args['mode'] == 'stop':
        return path == []
    return bool(path and path[-1] == args['destination_province_id'] and path != old_path and
                (args['mode'] != 'append' or path[:len(old_path)] == old_path))


def retention_target(args, current):
    row = _selected(args, current)
    return {'handle': row['handle'], 'fleet_handle': row['fleet_handle'],
            'destination': args['destination_province_id'], 'native_route': deepcopy(row['path'])}


def effect(args, current, *, before=None, after_clock=False, verified_target=None):
    try:
        raw = state(current, args['native_state']['country'])
        row = _selected(args, raw)
        if after_clock:
            if (not verified_target or verified_target['handle'] != row['handle']
                    or verified_target['fleet_handle'] != row['fleet_handle']
                    or verified_target['destination'] != args['destination_province_id']):
                return False
            route = verified_target['native_route']
            if args['mode'] == 'stop':
                if route:
                    return False
                if not row['path']:
                    return True
                # The canceled route was empty in the paused native read and save.
                # An unchanged patrol can then pick a new, disjoint course.
                old = _selected(args, state(args['native_state'], raw['country'], args['expected_date']))
                return (row['mission'] == old['mission'] == PATROL_MISSION
                        and not row['detached'] and row['repair_state'] == 0
                        and row['order_target_raw'] == 0
                        and set(row['path']).isdisjoint(old['path']))
            if row['path']:
                return len(row['path']) <= len(route) and row['path'] == route[-len(row['path']):]
            return row['location'] == args['destination_province_id']
        prior = state(before or args['native_state'], raw['country'], args['expected_date'])
        old = _selected(args, prior)
        return (raw['date_raw'] == args['expected_date'] and all(row[key] == old[key] for key in
                   NATIVE_FIELDS - {'path', 'order_target_raw'})
                and row['order_target_raw'] == 0 and _path_matches(args, row['path'], old['path'])
                and [x for x in raw['tasks'] if x['handle'] != row['handle']] ==
                    [x for x in prior['tasks'] if x['handle'] != row['handle']])
    except (KeyError, ValueError, TypeError):
        return False


def saved_checks(args, parsed, *, observed):
    country = args['native_state']['country']
    before = read_evidence(args['private_evidence'], country, args['expected_date'])
    raw = state(observed, country, args['expected_date'])
    native_path = _selected(args, raw)['path']
    current = _settings(parsed, country)
    expected = deepcopy(before['settings'])
    key = args['task_force_handle']
    was = expected[key]['path']
    expected[key]['path'] = native_path
    checks = {'same_date': parsed['date'] == before['date'], 'exact_saved_route_and_other_tasks': current == expected,
              'route_endpoint_and_mode': _path_matches(args, native_path, was)}
    return {'verified': all(checks.values()), 'checks': checks, 'actual_supply_effect': None, 'cost': None}


def collections(block, country, date_raw):
    raw = state(block['state'], country, date_raw)
    return [{'id': row['handle'], 'task_force_handle': row['handle'], 'fleet_handle': row['fleet_handle'],
             'location_province': row['location'], 'mission': row['mission'],
             'normal_route_candidate': not (row['detached'] or row['repair_state']),
             'path': row['path'], 'country': country, 'date_raw': date_raw, 'scope': SCOPE}
            for row in raw['tasks']]
