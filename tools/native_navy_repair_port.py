"""Start an ordinary repair order at an explicitly selected controlled naval base."""
from copy import deepcopy

from native_army_motorization import _handle
from native_navy_repair_order import SAVED_FIELDS, _settings as saved_tasks, _unsigned
import native_navy_repair_order as order
import native_private_fields as evidence

OPERATION = 'native_navy_repair_port_v2'
FLAG = 'native_navy_repair_port'
BLOCK = 'navy_repair_port_native'
KIND = 'navy.repair.order.start_at_port'
PROPOSAL = {'task_force_handle', 'port_province'}
FIELDS = PROPOSAL | {'expected_date', 'native_state', 'private_evidence'}
SCOPE = 'played_own_task_force_explicit_repair_port'
SCHEMA = 'iron.navy-repair-port-private.v1'
EVIDENCE_SUBDIRECTORY = 'navy_repair_port'


def state(raw, country, date_raw=None):
    if not isinstance(raw, dict) or raw.get('operation') != OPERATION or raw.get('scope') != SCOPE:
        raise ValueError('Explicit repair needs the current own repair inventory')
    current = order.state({**raw, 'operation': order.OPERATION, 'scope': order.SCOPE}, country, date_raw)
    return {**current, 'operation': OPERATION, 'scope': SCOPE}


def _settings(parsed, country):
    if 'navy_repair_port_private' in parsed:
        return parsed['navy_repair_port_private']
    bases = parsed['countries'][country].get('strategic_navy', {}).get('naval_base', {})
    return {'tasks': saved_tasks(parsed, country), 'known_ports': sorted(_unsigned(int(port)) for port in bases)}


def _task_values(raw):
    return {row['handle']: {field: row[field] for field in SAVED_FIELDS} for row in raw['tasks']}


def project(parsed, raw, country):
    current = state(raw, country)
    if _task_values(current) != _settings(parsed, country)['tasks']:
        raise ValueError('Matching save differs from own repair route or task-force inventory')
    return current


def write_evidence(parsed, country, date_raw, path, source_save=None):
    return evidence.seal(SCHEMA, country, parsed['date'], date_raw, _settings(parsed, country), path, source_save)


def read_evidence(ref, country, date_raw):
    return evidence.read(ref, SCHEMA, country, date_raw)


def private_parsed(value):
    return {'date': value['date'], 'navy_repair_port_private': value['settings']}


def _candidate(row):
    return (row['repair_needed'] and not row['detached'] and not row['state_raw'] and not row['repair_target']
            and row['location'] > 0 and not row['mission'])


def _selected(args, raw):
    target = _handle(args['task_force_handle'], {51, 61})
    for row in raw['tasks']:
        if row['handle'] == target and _candidate(row):
            return row
    raise ValueError('Choose an independently managed idle-mission task force needing repair')


def bind(target, block, country, date_raw):
    if set(target) != PROPOSAL:
        raise ValueError('Choose the exact own task force and an alternative naval base')
    args = {**deepcopy(target), 'expected_date': date_raw, 'native_state': state(block['state'], country, date_raw),
            'private_evidence': deepcopy(block['private_evidence'])}
    payload(country, args, build=True)
    return args


def payload(country, args, *, build=False):
    if set(args) != FIELDS:
        raise ValueError('Wrong explicit repair-port fields')
    date = args['expected_date']
    raw = state(args['native_state'], country, date)
    prior = read_evidence(args['private_evidence'], country, date)
    project(private_parsed(prior), raw, country)
    task = _selected(args, raw)
    target = _unsigned(args['port_province'])
    if not target or target == task['location'] or target not in prior['settings']['known_ports']:
        raise ValueError('Choose a different naval base from the own save catalog; native build checks control and access')
    path = ','.join(map(str, task['path'])) or '-'
    return OPERATION, (f"{'build' if build else 'normalPost'} {country} {date} {task['fleet_handle']} "
                       f"{task['handle']} {task['repair_mode']} {target} {task['location']} {task['mission']} {path}")


def matches_receipt(args, receipt, *, posted):
    raw = args['native_state']
    task = _selected(args, raw)
    exact = dict(operation=OPERATION, country=raw['country'], date_raw=args['expected_date'],
                 handle=task['handle'], fleet_handle=task['fleet_handle'], port=args['port_province'],
                 location_before=task['location'], repair_mode_before=task['repair_mode'], mission=task['mission'],
                 path_before=task['path'], constructed_verified=True, can_execute=True,
                 posted=posted, queue_accepted=posted, repair_effect=None, ok=True)
    return isinstance(receipt, dict) and all(
        key in receipt and receipt[key] == value and type(receipt[key]) is type(value)
        for key, value in exact.items())


def baseline(args, current):
    if state(current, args['native_state']['country'], args['expected_date']) != args['native_state']:
        raise ValueError('Own fleet, repair state or current route changed before posting')


def retention_target(args):
    task = _selected(args, args['native_state'])
    return dict(handle=task['handle'], fleet_handle=task['fleet_handle'], port=args['port_province'],
                repair_mode=task['repair_mode'], mission=task['mission'])


def effect(args, current, *, before=None, after_clock=False, verified_target=None):
    try:
        w = retention_target(args)
        raw = state(current, args['native_state']['country'])
        if after_clock:
            active = next((row for row in raw['tasks'] if row['handle'] == w['handle']), {})
            return (verified_target == w and raw['date_raw'] > args['expected_date']
                    and not active['detached'] and active['manual_override'] and active['state_raw'] == 1
                    and (active['fleet_handle'], active['repair_target'], active['repair_mode'], active['mission']) ==
                    (w['fleet_handle'], w['port'], w['repair_mode'], w['mission'])
                    and ((bool(active['path']) and active['path'][-1] == w['port'])
                         or (not active['path'] and active['location'] == w['port'])))
        prior = state(before or args['native_state'], raw['country'], args['expected_date'])
        task = _selected(args, prior)
        task.update(state_raw=1, repair_target=w['port'], manual_override=True, nearby_port=0)
        return raw == prior
    except (KeyError, TypeError, ValueError):
        return False


def saved_checks(args, parsed, *, observed):
    country, date = args['native_state']['country'], args['expected_date']
    prior = read_evidence(args['private_evidence'], country, date)
    raw = state(observed, country, date)
    w = retention_target(args)
    expected = deepcopy(prior['settings'])
    expected['tasks'][w['handle']]['repair_target'] = w['port']
    checks = {'same_date': parsed['date'] == prior['date'],
              'exact_saved_port_and_prior_route': _settings(parsed, country) == expected
              and _task_values(raw) == expected['tasks'] and effect(args, raw)}
    return {'verified': all(checks.values()), 'checks': checks, 'actual_supply_effect': None, 'cost': None}


def collections(block, country, date_raw):
    raw = state(block['state'], country, date_raw)
    ports = read_evidence(block['private_evidence'], country, date_raw)['settings']['known_ports']
    return [{'id': task['handle'], 'task_force_handle': task['handle'], 'fleet_handle': task['fleet_handle'],
             'location_province': task['location'], 'current_route': task['path'],
             'candidate_repair_ports': [port for port in ports if port != task['location']],
             'control_and_access_checked_on_build': True, 'country': country, 'date_raw': date_raw, 'scope': SCOPE}
            for task in raw['tasks'] if _candidate(task) and any(port != task['location'] for port in ports)]
