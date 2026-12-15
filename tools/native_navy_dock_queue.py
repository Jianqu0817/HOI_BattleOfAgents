"""Set one ship's place in a controlled port's actual repair queue."""
from __future__ import annotations

from copy import deepcopy

from native_army_motorization import _handle, _saved_handle
from native_navy_repair_order import _settings as saved_forces, _unsigned
from native_navy_ship_repair import _settings as saved_members
from naval_air_actions import items
import native_private_fields as evidence

OPERATION = 'native_navy_dock_queue_v2'
FLAG = 'native_navy_dock_queue'
BLOCK = 'navy_dock_queue_native'
KIND = 'navy.ship.repair.queue.set'
PROPOSAL = {'task_force_handle', 'ship_handle', 'enabled'}
FIELDS = PROPOSAL | {'expected_date', 'native_state', 'private_evidence'}
SCOPE = 'played_own_dock_and_active_whole_task_force'
SCHEMA = 'iron.navy-dock-queue-private.v1'
EVIDENCE_SUBDIRECTORY = 'navy_dock_queue'


def state(raw, country, date_raw=None):
    if (not isinstance(raw, dict) or raw.get('operation') != OPERATION or raw.get('country') != country
            or raw.get('ok') is not True or raw.get('paused') is not True or raw.get('played') is not True
            or raw.get('scope') != SCOPE or type(raw.get('date_raw')) is not int or raw['date_raw'] <= 0
            or (date_raw is not None and raw['date_raw'] != date_raw) or not isinstance(raw.get('tasks'), list)):
        raise ValueError('Dock queue needs paused own controlled repair port')
    result = deepcopy(raw)
    seen, port_queues = set(), {}
    for row in result['tasks']:
        if (not isinstance(row, dict) or set(row) != {'handle', 'fleet_handle', 'repair_mode', 'port', 'dock_queue', 'ships'}
                or not isinstance(row['dock_queue'], list) or not isinstance(row['ships'], list)):
            raise ValueError('Incomplete dock queue inventory')
        key = _handle(row['handle'], {51, 61})
        _handle(row['fleet_handle'], {61})
        _unsigned(row['repair_mode'])
        known = {_handle(ship, {51}) for ship in row['dock_queue']}
        port = _unsigned(row['port'])
        if key in seen or not port or len(known) != len(row['dock_queue']) or (
                port in port_queues and port_queues[port] != row['dock_queue']):
            raise ValueError('Duplicate or inconsistent owned dock queue identity')
        seen.add(key)
        port_queues[port] = row['dock_queue']
        ships = set()
        for member in row['ships']:
            if not isinstance(member, dict) or set(member) != {'handle', 'queued', 'needs_repair'}:
                raise ValueError('Missing own ship repair information')
            handle = _handle(member['handle'], {51})
            if (handle in ships or member['queued'] is not (handle in known)
                    or type(member['needs_repair']) is not bool):
                raise ValueError('Inconsistent own ship dock queue membership')
            ships.add(handle)
        row['ships'].sort(key=lambda ship: int(ship['handle'], 16))
    result['tasks'].sort(key=lambda row: int(row['handle'], 16))
    return result


def _settings(parsed, country):
    if 'navy_dock_queue_private' in parsed:
        return parsed['navy_dock_queue_private']
    own = parsed['countries'][country]
    navy = own.get('strategic_navy', {})
    ports = {}
    for key, row in navy.get('naval_base', {}).items():
        if not isinstance(row, dict) or not str(key).isdecimal() or int(key) <= 0:
            raise ValueError('Invalid saved naval dock identity')
        ships = [_saved_handle(x, 51) for x in items(row.get('ships_in_repair'))]
        if len(set(ships)) != len(ships):
            raise ValueError('Duplicate saved repair ship')
        ports[str(key)] = {'queue': ships, 'priority': row.get('priority')}
    tasks = saved_forces(parsed, country)
    for key, row in saved_members(parsed, country).items():
        tasks[key]['ships'] = sorted(row['ships'], key=lambda x: int(x, 16))
    return {'ports': ports, 'tasks': tasks}


def _matches(raw, saved):
    return all(row['dock_queue'] == saved['ports'][str(row['port'])]['queue']
               and row['repair_mode'] == saved['tasks'][row['handle']]['repair_mode']
               and row['fleet_handle'] == saved['tasks'][row['handle']]['fleet_handle']
               and saved['tasks'][row['handle']]['location'] == saved['tasks'][row['handle']]['repair_target'] == row['port']
               and not saved['tasks'][row['handle']]['detached']
               and [s['handle'] for s in row['ships']] == saved['tasks'][row['handle']]['ships'] for row in raw['tasks'])


def project(parsed, raw, country):
    current = state(raw, country)
    if not _matches(current, _settings(parsed, country)):
        raise ValueError('Matching save differs from current dock and task force')
    return current


def write_evidence(parsed, country, date_raw, path, source_save=None):
    return evidence.seal(SCHEMA, country, parsed['date'], date_raw, _settings(parsed, country), path, source_save)


def read_evidence(ref, country, date_raw):
    return evidence.read(ref, SCHEMA, country, date_raw)


def private_parsed(value):
    return {'date': value['date'], 'navy_dock_queue_private': value['settings']}


def _selected(args, raw):
    key = _handle(args['task_force_handle'], {51, 61})
    ship_key = _handle(args['ship_handle'], {51})
    for row in raw['tasks']:
        if row['handle'] == key:
            for ship in row['ships']:
                if ship['handle'] == ship_key:
                    return row, ship
    raise ValueError('Selected ship is not in its exact owned docked task force')


def _can_change(row, ship, want):
    return (type(want) is bool and want != ship['queued'] and (ship['needs_repair'] if want else
              any(s['queued'] for s in row['ships'] if s['handle'] != ship['handle'])))


def bind(target, block, country, date_raw):
    if set(target) != PROPOSAL:
        raise ValueError('Choose task force, ship and boolean dock queue state')
    args = {**deepcopy(target), 'expected_date': date_raw, 'native_state': state(block['state'], country, date_raw),
            'private_evidence': deepcopy(block['private_evidence'])}
    payload(country, args, build=True)
    return args


def payload(country, args, *, build=False):
    if set(args) != FIELDS:
        raise ValueError('Wrong dock queue fields')
    date = args['expected_date']
    raw = state(args['native_state'], country, date)
    project(private_parsed(read_evidence(args['private_evidence'], country, date)), raw, country)
    row, ship = _selected(args, raw)
    want = args['enabled']
    if not _can_change(row, ship, want):
        raise ValueError('Invalid dock selection, no repair need or removal would end this whole repair order')
    return OPERATION, (f"{'build' if build else 'normalPost'} {country} {date} {row['fleet_handle']} "
        f"{row['handle']} {ship['handle']} {row['port']} {row['repair_mode']} {int(ship['queued'])} {int(want)}")


def matches_receipt(args, receipt, *, posted):
    raw = args['native_state']
    row, ship = _selected(args, raw)
    exact = dict(operation=OPERATION, country=raw['country'], date_raw=args['expected_date'],
                task_force_handle=row['handle'], fleet_handle=row['fleet_handle'], ship_handle=ship['handle'],
                port=row['port'], previous_queue=ship['queued'], enabled=args['enabled'], policy_before=row['repair_mode'])
    return (isinstance(receipt, dict) and receipt.get('ok') is True
            and all(receipt.get(k) == v and type(receipt[k]) is type(v) for k, v in exact.items())
            and receipt.get('constructed_verified') is True and receipt.get('can_execute') is True
            and receipt.get('posted') is posted and receipt.get('queue_accepted') is posted
            and 'repair_queue_effect' in receipt and receipt['repair_queue_effect'] is None)


def baseline(args, current):
    if state(current, args['native_state']['country'], args['expected_date']) != args['native_state']:
        raise ValueError('Own dock queue or task force changed before posting')


def retention_target(args):
    row, ship = _selected(args, args['native_state'])
    return {'task_force_handle': row['handle'], 'fleet_handle': row['fleet_handle'], 'ship_handle': ship['handle'],
            'port': row['port'], 'enabled': args['enabled'], 'repair_mode': row['repair_mode'] if args['enabled'] else 0}


def effect(args, current, *, before=None, after_clock=False, verified_target=None):
    try:
        raw = state(current, args['native_state']['country'])
        row, ship = _selected(args, raw)
        w = retention_target(args)
        if (row['port'], row['fleet_handle'], row['repair_mode'], ship['queued']) != (
                w['port'], w['fleet_handle'], w['repair_mode'], w['enabled']):
            return False
        if after_clock:
            return verified_target == w
        prior = state(before or args['native_state'], raw['country'], args['expected_date'])
        expected, selected = _selected(args, prior)
        original = set(expected['dock_queue'])
        change = {selected['handle']}
        intended = original | change if w['enabled'] else original - change
        if raw['date_raw'] != args['expected_date'] or set(row['dock_queue']) != intended:
            return False
        selected['queued'] = w['enabled']
        expected['repair_mode'] = w['repair_mode']
        for task in prior['tasks']:
            if task['port'] == w['port']:
                task['dock_queue'] = row['dock_queue']
        return raw == prior
    except (KeyError, ValueError, TypeError):
        return False


def saved_checks(args, parsed, *, observed):
    country = args['native_state']['country']
    before = read_evidence(args['private_evidence'], country, args['expected_date'])
    raw = state(observed, country, args['expected_date'])
    row, _ = _selected(args, raw)
    w = retention_target(args)
    expected = deepcopy(before['settings'])
    expected['ports'][str(w['port'])]['queue'] = row['dock_queue']
    expected['tasks'][w['task_force_handle']]['repair_mode'] = w['repair_mode']
    checks = {'same_date': parsed['date'] == before['date'],
              'exact_saved_dock_membership_and_task_policy': _settings(parsed, country) == expected and effect(args, raw)}
    return {'verified': all(checks.values()), 'checks': checks, 'actual_supply_effect': None, 'cost': None}


def collections(block, country, date_raw):
    raw = state(block['state'], country, date_raw)
    return [{'id': s['handle'], 'ship_handle': s['handle'], 'task_force_handle': row['handle'],
             'fleet_handle': row['fleet_handle'], 'port': row['port'], 'queued': s['queued'],
             'can_change': _can_change(row, s, not s['queued']),
             'removal_sets_automatic_repair_to_zero': s['queued'] and row['repair_mode'] != 0,
             'country': country, 'date_raw': date_raw, 'scope': SCOPE}
            for row in raw['tasks'] for s in row['ships']]
