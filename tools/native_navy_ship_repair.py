"""Native single-ship repair detachment; preserve fleet, parent, other ships and strength."""
from __future__ import annotations

from copy import deepcopy
from decimal import Decimal

from native_army_motorization import _handle, _saved_handle
from native_navy_repair_order import _unsigned
from naval_air_actions import fleets, many, task_forces
import native_private_fields as evidence

OPERATION = 'native_navy_ship_repair_v2'
FLAG = 'native_navy_ship_repair'
BLOCK = 'navy_ship_repair_native'
KIND = 'navy.ship.repair.detach'
PROPOSAL = {'task_force_handle', 'ship_handle'}
FIELDS = PROPOSAL | {'expected_date', 'native_state', 'private_evidence'}
SCOPE = 'played_own_registered_ships_for_repair'
SCHEMA = 'iron.navy-ship-repair-private.v1'
EVIDENCE_SUBDIRECTORY = 'navy_ship_repair'
TASK_FIELDS = {'handle', 'fleet_handle', 'location', 'repair_state', 'repair_parent', 'repair_target', 'nearby_port', 'ships'}
SHIP_FIELDS = {'handle', 'hp_raw', 'max_hp_raw', 'damage_raw'}
SAVED_FIELDS = ('fleet_handle', 'location', 'repair_parent', 'repair_target')


def _strength(value):
    if type(value) is not int or not 0 <= value < 2**63:
        raise ValueError('Invalid native ship strength')
    return value


def _saved_strength(value):
    if type(value) not in (int, float):
        raise ValueError('Missing saved ship strength')
    raw = Decimal(str(value)) * 100000
    if not raw.is_finite() or raw != raw.to_integral_value():
        raise ValueError('Saved ship strength must match the native fixed-point scale')
    return _strength(int(raw))


def _task_handle(row):
    if row.get('type') not in (51, 61):
        raise ValueError('Invalid saved task-force identity kind')
    return _saved_handle(row, row['type'])


def state(raw, country, date_raw=None):
    if (not isinstance(raw, dict) or raw.get('operation') != OPERATION or raw.get('country') != country
            or raw.get('ok') is not True or raw.get('paused') is not True or raw.get('played') is not True
            or raw.get('scope') != SCOPE or type(raw.get('date_raw')) is not int or raw['date_raw'] <= 0
            or (date_raw is not None and raw['date_raw'] != date_raw) or not isinstance(raw.get('tasks'), list)):
        raise ValueError('Ship repair requires the current paused own fleet inventory')
    task_ids, ship_ids = set(), set()
    result = deepcopy(raw)
    for task in result['tasks']:
        if not isinstance(task, dict) or set(task) != TASK_FIELDS or not isinstance(task['ships'], list):
            raise ValueError('Incomplete task-force repair inventory')
        key = _handle(task['handle'], {51, 61})
        _handle(task['fleet_handle'], {61})
        if key in task_ids:
            raise ValueError('Duplicate task force')
        task_ids.add(key)
        if task['repair_parent'] is not None:
            _handle(task['repair_parent'], {51, 61})
        for field in ('location', 'repair_state', 'repair_target', 'nearby_port'):
            _unsigned(task[field])
        for ship in task['ships']:
            if not isinstance(ship, dict) or set(ship) != SHIP_FIELDS:
                raise ValueError('Incomplete owned ship repair row')
            handle = _handle(ship['handle'], {51})
            if handle in ship_ids or not _strength(ship['max_hp_raw']):
                raise ValueError('Duplicate ship or missing dynamic maximum strength')
            ship_ids.add(handle)
            _strength(ship['hp_raw'])
            _unsigned(ship['damage_raw'])
        task['ships'].sort(key=lambda ship: int(ship['handle'], 16))
    result['tasks'].sort(key=lambda task: int(task['handle'], 16))
    return result


def _settings(parsed, country):
    if 'navy_ship_repair_private' in parsed:
        return parsed['navy_ship_repair_private']
    result, all_ships = {}, set()
    for fleet in fleets(parsed, country).values():
        parent_fleet = _saved_handle(fleet['id'], 61)
        for task in task_forces(fleet).values():
            task_id = _task_handle(task['id'])
            if task_id in result or task.get('logical_country') != country:
                raise ValueError('Saved task force is duplicated or not owned')
            ships = {}
            for row in many(task.get('ship')):
                ship_id = _saved_handle(row['id'], 51)
                if ship_id in all_ships:
                    raise ValueError('Duplicate ship in saved naval inventory')
                all_ships.add(ship_id)
                ships[ship_id] = _saved_strength(row['strength'])
            result[task_id] = dict(fleet_handle=parent_fleet, location=_unsigned(task['location']),
                repair_parent=_task_handle(task['repair_parent']) if 'repair_parent' in task else None,
                repair_target=_unsigned(task.get('repair_target', 0)), ships=ships)
    return result


def _native_settings(raw):
    return {task['handle']: {**{field: task[field] for field in SAVED_FIELDS},
            'ships': {x['handle']: x['hp_raw'] for x in task['ships']}} for task in raw['tasks']}


def project(parsed, raw, country):
    current = state(raw, country)
    if _settings(parsed, country) != _native_settings(current):
        raise ValueError('Matching save differs from native own naval membership or strength')
    return current


def write_evidence(parsed, country, date_raw, path, source_save=None):
    return evidence.seal(SCHEMA, country, parsed['date'], date_raw, _settings(parsed, country), path, source_save)


def read_evidence(ref, country, date_raw):
    return evidence.read(ref, SCHEMA, country, date_raw)


def private_parsed(value):
    return {'date': value['date'], 'navy_ship_repair_private': value['settings']}


def _selected(args, raw):
    parent = _handle(args['task_force_handle'], {51, 61})
    handle = _handle(args['ship_handle'], {51})
    for task in raw['tasks']:
        if task['handle'] == parent:
            for ship in task['ships']:
                if ship['handle'] == handle:
                    return task, ship
    raise ValueError('Selected ship is not in its exact own parent task force')


def _candidate(task, ship):
    return (task['repair_parent'] is None and task['repair_state'] == 0 and task['nearby_port'] > 0
            and len(task['ships']) > 1 and (ship['hp_raw'] < ship['max_hp_raw'] or ship['damage_raw'] != 0))


def bind(target, block, country, date_raw):
    if set(target) != PROPOSAL:
        raise ValueError('Select own task force and one ship for ordinary repairs')
    args = {**deepcopy(target), 'expected_date': date_raw, 'native_state': state(block['state'], country, date_raw),
            'private_evidence': deepcopy(block['private_evidence'])}
    payload(country, args, build=True)
    return args


def payload(country, args, *, build=False):
    if set(args) != FIELDS:
        raise ValueError('Wrong single-ship repair selection')
    date = args['expected_date']
    raw = state(args['native_state'], country, date)
    project(private_parsed(read_evidence(args['private_evidence'], country, date)), raw, country)
    task, ship = _selected(args, raw)
    if not _candidate(task, ship):
        raise ValueError('No eligible own ship detachment at a nearby repair port')
    return OPERATION, (f"{'build' if build else 'normalPost'} {country} {date} {task['fleet_handle']} "
        f"{task['handle']} {ship['handle']} {ship['hp_raw']} {task['nearby_port']} normal")


def matches_receipt(args, receipt, *, posted):
    raw = args['native_state']
    task, ship = _selected(args, raw)
    expected = dict(operation=OPERATION, country=raw['country'], date_raw=args['expected_date'],
                    fleet_handle=task['fleet_handle'], task_force_handle=task['handle'], ship_handle=ship['handle'],
                    hp_raw=ship['hp_raw'], nearby_port=task['nearby_port'])
    return (isinstance(receipt, dict) and receipt.get('ok') is True
            and all(receipt.get(k) == v and type(receipt[k]) is type(v) for k, v in expected.items())
            and receipt.get('constructed_verified') is True and receipt.get('can_execute') is True
            and receipt.get('posted') is posted and receipt.get('queue_accepted') is posted
            and 'repair_effect' in receipt and receipt['repair_effect'] is None)


def baseline(args, current):
    if state(current, args['native_state']['country'], args['expected_date']) != args['native_state']:
        raise ValueError('Own naval membership or repair eligibility changed before posting')


def retention_target(args, current):
    prior = {task['handle'] for task in args['native_state']['tasks']}
    task, ship = _selected(args, args['native_state'])
    children = [row for row in current['tasks'] if row['handle'] not in prior]
    if len(children) != 1:
        raise ValueError('Cannot identify the exact newly detached repair task')
    return dict(handle=children[0]['handle'], parent=task['handle'], fleet=task['fleet_handle'],
                ship=ship['handle'], port=task['nearby_port'])


def _child_matches(child, witness):
    return (child['fleet_handle'] == witness['fleet'] and child['repair_parent'] == witness['parent']
            and child['repair_state'] == 1 and child['repair_target'] == witness['port']
            and [ship['handle'] for ship in child['ships']] == [witness['ship']])


def effect(args, current, *, before=None, after_clock=False, verified_target=None):
    try:
        raw = state(current, args['native_state']['country'])
        by_handle = {row['handle']: row for row in raw['tasks']}
        if after_clock:
            w = verified_target
            if not w or w['ship'] != args['ship_handle'] or w['parent'] != args['task_force_handle']:
                return False
            return _child_matches(by_handle[w['handle']], w)
        prior = state(before or args['native_state'], raw['country'], args['expected_date'])
        task, ship = _selected(args, prior)
        w = retention_target(args, raw)
        child, actual_parent = by_handle[w['handle']], by_handle[w['parent']]
        expected_parent = {**task, 'nearby_port': actual_parent['nearby_port'],
                           'ships': [row for row in task['ships'] if row['handle'] != ship['handle']]}
        untouched = {x['handle']: x for x in prior['tasks'] if x['handle'] != w['parent']}
        return (raw['date_raw'] == args['expected_date'] and _child_matches(child, w)
                and child['location'] == task['location'] and child['ships'][0]['hp_raw'] == ship['hp_raw']
                and child['ships'][0]['damage_raw'] == ship['damage_raw'] and actual_parent == expected_parent
                and untouched == {k: v for k, v in by_handle.items() if k not in (w['parent'], w['handle'])})
    except (KeyError, ValueError, TypeError):
        return False


def saved_checks(args, parsed, *, observed):
    country = args['native_state']['country']
    prior = read_evidence(args['private_evidence'], country, args['expected_date'])
    raw = state(observed, country, args['expected_date'])
    actual = _settings(parsed, country)
    checks = {'same_date': parsed['date'] == prior['date'],
              'exact_saved_single_ship_and_new_repair_child': actual == _native_settings(raw) and effect(args, raw)}
    return {'verified': all(checks.values()), 'checks': checks, 'actual_supply_effect': None, 'cost': None}


def collections(block, country, date_raw):
    raw = state(block['state'], country, date_raw)
    return [{'id': ship['handle'], 'ship_handle': ship['handle'], 'task_force_handle': task['handle'],
             'fleet_handle': task['fleet_handle'], 'location_province': task['location'],
             'nearby_repair_port': task['nearby_port'], 'strength_raw': ship['hp_raw'],
             'maximum_strength_raw': ship['max_hp_raw'], 'strength_scale': 100000,
             'country': country, 'date_raw': date_raw, 'scope': SCOPE}
            for task in raw['tasks'] for ship in task['ships'] if _candidate(task, ship)]
