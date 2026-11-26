"""End a manually ordered whole-force repair by removing its last queued ship."""
from copy import deepcopy

import native_navy_dock_queue as dock
import native_private_fields as evidence


OPERATION = 'native_navy_dock_queue_v5'
FLAG = 'native_navy_dock_last'
BLOCK = 'navy_dock_last_native'
KIND = 'navy.ship.repair.queue.remove_last'
PROPOSAL = {'task_force_handle', 'ship_handle'}
FIELDS = PROPOSAL | {'expected_date', 'native_state', 'private_evidence'}
SCOPE = 'played_own_dock_manual_whole_task_force_order'
SCHEMA = 'iron.navy-dock-last-private.v1'
EVIDENCE_SUBDIRECTORY = 'navy_dock_last'


def state(raw, country, date_raw=None):
    if (not isinstance(raw, dict) or raw.get('operation') != OPERATION or raw.get('scope') != SCOPE
            or not isinstance(raw.get('tasks'), list)):
        raise ValueError('Final-ship removal needs the current private manual repair inventory')
    states = {}
    value = {**deepcopy(raw), 'operation': dock.OPERATION, 'scope': dock.SCOPE}
    for row in value['tasks']:
        if (not isinstance(row, dict) or not isinstance(row.get('handle'), str)
                or type(row.get('repair_state')) is not int or row['repair_state'] not in (0, 1)):
            raise ValueError('Manual dock task needs an exact active or ended state')
        # The v2 normalizer also checks the uniqueness of every handle.
        states[row['handle']] = row.pop('repair_state')
    checked = dock.state(value, country, date_raw)
    for row in checked['tasks']:
        row['repair_state'] = states[row['handle']]
        if not row['repair_state'] and (row['repair_mode'] or any(s['queued'] for s in row['ships'])):
            raise ValueError('An ended manual repair still has an active policy or queued member')
    return {**checked, 'operation': OPERATION, 'scope': SCOPE}


def project(parsed, raw, country):
    current = state(raw, country)
    saved = dock._settings(parsed, country)
    for row in current['tasks']:
        task = saved['tasks'].get(row['handle'], {})
        port = saved['ports'].get(str(row['port']))
        expected_target = row['port'] if row['repair_state'] else 0
        if (port is None or row['dock_queue'] != port['queue'] or task.get('detached') is not False
                or (task.get('fleet_handle'), task.get('location'), task.get('repair_target'),
                    task.get('repair_mode'), task.get('ships')) !=
                (row['fleet_handle'], row['port'], expected_target, row['repair_mode'],
                 [s['handle'] for s in row['ships']])):
            raise ValueError('Manual repair order or its port differs from the same-date save')
    return current


def write_evidence(parsed, country, date_raw, path, source_save=None):
    return evidence.seal(SCHEMA, country, parsed['date'], date_raw, dock._settings(parsed, country), path, source_save)


def read_evidence(ref, country, date_raw):
    return evidence.read(ref, SCHEMA, country, date_raw)


private_parsed = dock.private_parsed


def _is_last(row, ship):
    return row['repair_state'] == 1 and ship['queued'] is True and sum(s['queued'] for s in row['ships']) == 1


def bind(target, block, country, date_raw):
    if set(target) != PROPOSAL:
        raise ValueError('Choose the exact own task force and its last ship')
    args = {**deepcopy(target), 'expected_date': date_raw, 'native_state': state(block['state'], country, date_raw),
            'private_evidence': deepcopy(block['private_evidence'])}
    payload(country, args, build=True)
    return args


def payload(country, args, *, build=False):
    if set(args) != FIELDS:
        raise ValueError('Wrong final-ship removal fields')
    date = args['expected_date']
    raw = state(args['native_state'], country, date)
    project(private_parsed(read_evidence(args['private_evidence'], country, date)), raw, country)
    row, ship = dock._selected(args, raw)
    if not _is_last(row, ship):
        raise ValueError('Only the last queued ship in a manually ordered whole task-force repair can end it')
    return OPERATION, (f"{'build_last' if build else 'post_last'} {country} {date} {row['fleet_handle']} "
                       f"{row['handle']} {ship['handle']} {row['port']} {row['repair_mode']} 1 0")


def matches_receipt(args, receipt, *, posted):
    raw = args['native_state']
    row, ship = dock._selected(args, raw)
    exact = dict(operation=OPERATION, country=raw['country'], date_raw=args['expected_date'],
                 task_force_handle=row['handle'], fleet_handle=row['fleet_handle'], ship_handle=ship['handle'],
                 port=row['port'], previous_queue=True, enabled=False, terminal_last_ship=True,
                 policy_before=row['repair_mode'], constructed_verified=True, can_execute=True,
                 posted=posted, queue_accepted=posted, repair_queue_effect=None, ok=True)
    return isinstance(receipt, dict) and all(
        k in receipt and receipt[k] == v and type(receipt[k]) is type(v) for k, v in exact.items())


def baseline(args, current):
    if state(current, args['native_state']['country'], args['expected_date']) != args['native_state']:
        raise ValueError('Manual dock order or its queue changed before posting')


def retention_target(args):
    row, ship = dock._selected(args, args['native_state'])
    return {'task_force_handle': row['handle'], 'fleet_handle': row['fleet_handle'], 'ship_handle': ship['handle'],
            'port': row['port'], 'repair_state': 0, 'repair_target': 0, 'repair_mode': 0, 'queued': False}


def effect(args, current, *, before=None, after_clock=False, verified_target=None):
    try:
        raw = state(current, args['native_state']['country'])
        row, ship = dock._selected(args, raw)
        target = retention_target(args)
        if ((row['fleet_handle'], row['port'], row['repair_state'], row['repair_mode'], ship['queued'])
                != (target['fleet_handle'], target['port'], 0, 0, False)):
            return False
        if after_clock:
            return verified_target == target
        prior = state(before or args['native_state'], raw['country'], args['expected_date'])
        original, selected = dock._selected(args, prior)
        if (raw['date_raw'] != args['expected_date'] or not _is_last(original, selected)
                or set(row['dock_queue']) != set(original['dock_queue']) - {ship['handle']}):
            return False
        selected['queued'] = False
        original.update(repair_mode=0, repair_state=0)
        for previous in prior['tasks']:
            if previous['port'] == row['port']:
                previous['dock_queue'] = row['dock_queue']
        return raw == prior
    except (KeyError, ValueError, TypeError):
        return False


def saved_checks(args, parsed, *, observed):
    country, date = args['native_state']['country'], args['expected_date']
    before = read_evidence(args['private_evidence'], country, date)
    current = state(observed, country, date)
    row, _ = dock._selected(args, current)
    expected = deepcopy(before['settings'])
    expected['ports'][str(row['port'])]['queue'] = row['dock_queue']
    expected['tasks'][row['handle']].update(repair_mode=0, repair_target=0)
    checks = {'same_date': parsed['date'] == before['date'],
              'exact_saved_port_and_ended_whole_task_force': dock._settings(parsed, country) == expected
              and effect(args, current)}
    return {'verified': all(checks.values()), 'checks': checks, 'actual_supply_effect': None, 'cost': None}


def collections(block, country, date_raw):
    raw = state(block['state'], country, date_raw)
    return [{'id': s['handle'], 'ship_handle': s['handle'], 'task_force_handle': row['handle'],
             'port': row['port'], 'ends_whole_manual_repair': True, 'country': country, 'date_raw': date_raw,
             'scope': SCOPE}
            for row in raw['tasks'] for s in row['ships'] if _is_last(row, s)]
