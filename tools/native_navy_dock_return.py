"""Stop a damaged detached ship's repair and return it to its co-docked parent."""
from copy import deepcopy

import native_navy_dock_queue as dock
import native_navy_repair_order as order
import native_navy_ship_repair as ships
import native_private_fields as evidence
from native_army_motorization import _handle

OPERATION = 'native_navy_dock_return_v2'
FLAG = 'native_navy_dock_return'
BLOCK = 'navy_dock_return_native'
KIND = 'navy.ship.repair.dock.return'
PROPOSAL = {'task_force_handle', 'ship_handle'}
FIELDS = PROPOSAL | {'expected_date', 'native_state', 'private_evidence'}
SCOPE = 'played_own_dock_detached_single_ship_repair'
SCHEMA = 'iron.navy-dock-return-private.v1'
EVIDENCE_SUBDIRECTORY = 'navy_dock_return'
EXTRA_FIELDS = {'repair_mode', 'mission', 'path'}


def state(raw, country, date_raw=None):
    if (not isinstance(raw, dict) or raw.get('operation') != OPERATION or raw.get('scope') != SCOPE
            or not isinstance(raw.get('tasks'), list) or not isinstance(raw.get('port_queues'), dict)):
        raise ValueError('Dock return requires the current own repair inventory and controlled dock queues')
    base = {**deepcopy(raw), 'operation': ships.OPERATION, 'scope': ships.SCOPE}
    extra = {}
    for row in base['tasks']:
        if not isinstance(row, dict) or set(row) != ships.TASK_FIELDS | EXTRA_FIELDS:
            raise ValueError('Incomplete detached dock return row')
        extra[_handle(row['handle'], {51, 61})] = {
            'mission': order._unsigned(row.pop('mission')),
            'repair_mode': order._unsigned(row.pop('repair_mode')),
            'path': order._path(row.pop('path'))}
    checked = ships.state(base, country, date_raw)
    own_ships = set()
    for row in checked['tasks']:
        row.update(extra[row['handle']])
        own_ships.update(s['handle'] for s in row['ships'])
    for port, queue in checked['port_queues'].items():
        if (not isinstance(port, str) or not port.isdecimal() or str(int(port)) != port
                or not order._unsigned(int(port)) or not isinstance(queue, list)
                or any(_handle(h, {51}) not in own_ships for h in queue)
                or len(set(queue)) != len(queue)):
            raise ValueError('Invalid or unowned repair queue')
    return {**checked, 'operation': OPERATION, 'scope': SCOPE}


def _settings(parsed, country):
    if 'navy_dock_return_private' in parsed:
        return parsed['navy_dock_return_private']
    saved = dock._settings(parsed, country)
    for handle, row in ships._settings(parsed, country).items():
        saved['tasks'][handle].update(repair_parent=row['repair_parent'], ships=row['ships'])
    return saved


def _task_settings(raw):
    return {r['handle']: {**{k: r[k] for k in ('fleet_handle', 'mission', 'location', 'repair_mode',
                                              'repair_target', 'path', 'repair_parent')},
            'detached': r['repair_parent'] is not None, 'ships': {s['handle']: s['hp_raw'] for s in r['ships']}}
            for r in raw['tasks']}


def _matches(current, saved):
    return (saved['tasks'] == _task_settings(current)
            and all(port in saved['ports'] and saved['ports'][port]['queue'] == queue
                    for port, queue in current['port_queues'].items()))


def project(parsed, raw, country):
    current = state(raw, country)
    if not _matches(current, _settings(parsed, country)):
        raise ValueError('Matching save differs from the live own task forces or dock queues')
    return current


def write_evidence(parsed, country, date_raw, path, source_save=None):
    return evidence.seal(SCHEMA, country, parsed['date'], date_raw, _settings(parsed, country), path, source_save)


def read_evidence(ref, country, date_raw):
    return evidence.read(ref, SCHEMA, country, date_raw)


def private_parsed(value):
    return {'date': value['date'], 'navy_dock_return_private': value['settings']}


def _candidate(child, ship, parent, queues):
    port = child['location']
    return bool(parent and child['repair_parent'] == parent['handle']
                and child['handle'] != parent['handle']
                and child['fleet_handle'] == parent['fleet_handle']
                and not parent['repair_parent'] and not parent['repair_state'] and not parent['repair_target']
                and not parent['mission'] and not parent['path'] and parent['location'] == port
                and child['repair_state'] == 1 and child['repair_target'] == port and port
                and not child['repair_mode'] and not child['mission'] and not child['path'] and child['ships'] == [ship]
                and (ship['hp_raw'] < ship['max_hp_raw'] or ship['damage_raw'])
                and ship['handle'] in queues.get(str(port), ()))


def _selected(args, raw):
    child, ship = ships._selected(args, raw)
    parent = next((row for row in raw['tasks'] if row['handle'] == child['repair_parent']), None)
    if not _candidate(child, ship, parent, raw['port_queues']):
        raise ValueError('Choose a still-damaged detached ship queued at the same own dock as its idle original parent')
    return child, ship, parent


def bind(target, block, country, date_raw):
    if set(target) != PROPOSAL:
        raise ValueError('Choose the exact detached repair task and its only ship')
    args = {**deepcopy(target), 'expected_date': date_raw, 'native_state': state(block['state'], country, date_raw),
            'private_evidence': deepcopy(block['private_evidence'])}
    payload(country, args, build=True)
    return args


def payload(country, args, *, build=False):
    if set(args) != FIELDS:
        raise ValueError('Wrong detached dock return fields')
    date = args['expected_date']
    raw = state(args['native_state'], country, date)
    project(private_parsed(read_evidence(args['private_evidence'], country, date)), raw, country)
    child, ship, parent = _selected(args, raw)
    return OPERATION, (f"{'build' if build else 'normalPost'} {country} {date} {child['fleet_handle']} "
                       f"{child['handle']} {parent['handle']} {ship['handle']} {child['location']} "
                       f"{ship['hp_raw']} {parent['repair_mode']}")


def matches_receipt(args, receipt, *, posted):
    raw = args['native_state']
    child, ship, parent = _selected(args, raw)
    expected = dict(operation=OPERATION, country=raw['country'], date_raw=args['expected_date'],
                    fleet_handle=child['fleet_handle'], task_force_handle=child['handle'],
                    repair_parent=parent['handle'], ship_handle=ship['handle'], port=child['location'],
                    hp_raw=ship['hp_raw'], parent_policy_before=parent['repair_mode'],
                    constructed_verified=True, can_execute=True, posted=posted, queue_accepted=posted,
                    return_effect=None, ok=True)
    return isinstance(receipt, dict) and all(
        key in receipt and receipt[key] == value and type(receipt[key]) is type(value)
        for key, value in expected.items())


def baseline(args, current):
    if state(current, args['native_state']['country'], args['expected_date']) != args['native_state']:
        raise ValueError('Own detached repair or dock queue changed before posting')


def retention_target(args):
    child, ship, parent = _selected(args, args['native_state'])
    return dict(task_force_handle=child['handle'], ship_handle=ship['handle'], fleet_handle=child['fleet_handle'],
                repair_parent=parent['handle'], port=child['location'], parent_policy=0)


def effect(args, current, *, before=None, after_clock=False, verified_target=None):
    try:
        witness = retention_target(args)
        raw = state(current, args['native_state']['country'])
        by_handle = {row['handle']: row for row in raw['tasks']}
        port_key = str(witness['port'])
        if after_clock:
            parent = by_handle[witness['repair_parent']]
            return (verified_target == witness and raw['date_raw'] > args['expected_date']
                    and witness['task_force_handle'] not in by_handle
                    and parent['fleet_handle'] == witness['fleet_handle'] and parent['location'] == witness['port']
                    and parent['repair_mode'] == witness['parent_policy']
                    and any(s['handle'] == witness['ship_handle'] for s in parent['ships'])
                    and witness['ship_handle'] not in raw['port_queues'][port_key])
        prior = state(before or args['native_state'], raw['country'], args['expected_date'])
        child, ship, parent = _selected(args, prior)
        child.update(repair_state=4, repair_target=0)
        parent['repair_mode'] = 0
        prior['port_queues'][port_key].remove(ship['handle'])
        return raw == prior
    except (KeyError, TypeError, ValueError):
        return False


def saved_checks(args, parsed, *, observed):
    country, date = args['native_state']['country'], args['expected_date']
    prior = read_evidence(args['private_evidence'], country, date)
    raw = state(observed, country, date)
    w = retention_target(args)
    expected = deepcopy(prior['settings'])
    expected['tasks'][w['task_force_handle']]['repair_target'] = 0
    expected['tasks'][w['repair_parent']]['repair_mode'] = 0
    expected['ports'][str(w['port'])]['queue'].remove(w['ship_handle'])
    checks = {'same_date': parsed['date'] == prior['date'],
              'exact_saved_child_parent_and_removed_queue': _settings(parsed, country) == expected
              and _matches(raw, expected) and effect(args, raw)}
    return {'verified': all(checks.values()), 'checks': checks, 'actual_supply_effect': None, 'cost': None}


def collections(block, country, date_raw):
    raw = state(block['state'], country, date_raw)
    by_handle = {row['handle']: row for row in raw['tasks']}
    return [{'id': ship['handle'], 'ship_handle': ship['handle'], 'task_force_handle': child['handle'],
             'repair_parent': child['repair_parent'], 'fleet_handle': child['fleet_handle'],
             'port': child['location'], 'strength_raw': ship['hp_raw'], 'maximum_strength_raw': ship['max_hp_raw'],
             'strength_scale': 100000, 'removal_sets_parent_automatic_repair_to_zero': True,
             'country': country, 'date_raw': date_raw, 'scope': SCOPE}
            for child in raw['tasks'] for ship in child['ships']
            if _candidate(child, ship, by_handle.get(child['repair_parent']), raw['port_queues'])]
