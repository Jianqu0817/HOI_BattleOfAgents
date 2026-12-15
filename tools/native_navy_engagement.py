"""Exact own task-force engagement rules, including the ordinary mission floor."""
from __future__ import annotations

from copy import deepcopy

from native_army_motorization import _handle, _saved_handle
from naval_air_actions import fleets, task_forces
import native_private_fields as evidence

OPERATION = 'native_navy_engagement_v2'
FLAG = 'native_navy_engagement'
BLOCK = 'navy_engagement_native'
KIND = 'navy.engagement.set'
PROPOSAL = {'task_force_handle', 'rule'}
FIELDS = PROPOSAL | {'expected_date', 'native_state', 'private_evidence'}
SCOPE = 'played_own_task_force_engagement_policy'
SCHEMA = 'iron.navy-engagement-private.v1'
EVIDENCE_SUBDIRECTORY = 'navy_engagement'
LABELS = ('do_not_engage', 'engage_at_low_risk', 'engage_at_medium_risk', 'engage_at_high_risk', 'always_engage')
ROW_FIELDS = {'handle', 'fleet_handle', 'mission', 'rule', 'minimum', 'detached', 'repair_active', 'mode_override_raw'}


def _rule(value):
    if type(value) is not int or not 0 <= value < len(LABELS):
        raise ValueError('Choose the normal naval engagement rule 0..4')
    return value


def state(raw, country, date_raw=None):
    if (not isinstance(raw, dict) or raw.get('operation') != OPERATION or raw.get('country') != country
            or raw.get('ok') is not True or raw.get('paused') is not True or raw.get('played') is not True
            or raw.get('scope') != SCOPE or type(raw.get('date_raw')) is not int or raw['date_raw'] <= 0
            or (date_raw is not None and raw['date_raw'] != date_raw)
            or not isinstance(raw.get('tasks'), list)):
        raise ValueError('Naval engagement requires own paused task forces')
    tasks = set()
    for item in raw['tasks']:
        if not isinstance(item, dict) or set(item) != ROW_FIELDS:
            raise ValueError('Incomplete own naval engagement row')
        key = _handle(item['handle'], {51, 61})
        _handle(item['fleet_handle'], {61})
        _rule(item['rule'])
        if (key in tasks or type(item['mission']) is not int or item['mission'] < 0
                or type(item['minimum']) is not int or not 0 <= item['minimum'] <= 1
                or type(item['mode_override_raw']) is not int or not 0 <= item['mode_override_raw'] <= 1
                or type(item['detached']) is not bool or type(item['repair_active']) is not bool):
            raise ValueError('Inconsistent native engagement identity or policy')
        tasks.add(key)
    return {**deepcopy(raw), 'tasks': sorted(deepcopy(raw['tasks']), key=lambda row: int(row['handle'], 16))}


def _settings(parsed, country):
    if 'navy_engagement_private' in parsed:
        return parsed['navy_engagement_private']
    result = {}
    for fleet in fleets(parsed, country).values():
        fleet_handle = _saved_handle(fleet['id'], 61)
        for row in task_forces(fleet).values():
            identity = row['id']
            if identity['type'] not in (51, 61):
                raise ValueError('Unrecognized saved task-force identity kind')
            key = _saved_handle(identity, identity['type'])
            mission = row['mission']
            if key in result or row.get('logical_country') != country:
                raise ValueError('Saved task force lacks exact own identity')
            result[key] = {'fleet_handle': fleet_handle, 'mission': mission['mission'],
                           'rule': _rule(mission['navy_engagement_rule']), 'detached': bool(row.get('repair_parent'))}
    return result


def _native_settings(raw):
    return {row['handle']: {key: row[key] for key in ('fleet_handle', 'mission', 'rule', 'detached')}
            for row in raw['tasks']}


def project(parsed, raw, country):
    current = state(raw, country)
    if _settings(parsed, country) != _native_settings(current):
        raise ValueError('Matching save differs from native force, mission or engagement policy')
    return current


def write_evidence(parsed, country, date_raw, path, source_save=None):
    return evidence.seal(SCHEMA, country, parsed['date'], date_raw, _settings(parsed, country), path, source_save)


def read_evidence(ref, country, date_raw):
    return evidence.read(ref, SCHEMA, country, date_raw)


def private_parsed(value):
    return {'date': value['date'], 'navy_engagement_private': value['settings']}


def _selected(args, raw):
    target = _handle(args['task_force_handle'], {51, 61})
    for row in raw['tasks']:
        if row['handle'] == target:
            return row
    raise ValueError('No such own task force')


def bind(target, block, country, date_raw):
    if set(target) != PROPOSAL:
        raise ValueError('Choose a single own task force and naval engagement rule')
    args = {**deepcopy(target), 'expected_date': date_raw, 'native_state': state(block['state'], country, date_raw),
            'private_evidence': deepcopy(block['private_evidence'])}
    payload(country, args, build=True)
    return args


def payload(country, args, *, build=False):
    if set(args) != FIELDS:
        raise ValueError('Wrong naval engagement fields')
    target, date = _rule(args['rule']), args['expected_date']
    s = state(args['native_state'], country, date)
    project(private_parsed(read_evidence(args['private_evidence'], country, date)), s, country)
    row = _selected(args, s)
    if row['detached'] or row['repair_active'] or target < row['minimum'] or target == row['rule']:
        raise ValueError('Task force is detached, on immediate repair, or rule is unavailable for its current mission')
    return OPERATION, (f"{'build' if build else 'normalPost'} {country} {date} {row['fleet_handle']} "
                       f"{row['handle']} {row['mission']} {row['rule']} {target}")


def matches_receipt(args, receipt, *, posted):
    base = args['native_state']
    row = _selected(args, base)
    expected = dict(operation=OPERATION, country=base['country'], date_raw=args['expected_date'], handle=row['handle'],
                    fleet_handle=row['fleet_handle'], mission=row['mission'], before_rule=row['rule'], target_rule=args['rule'])
    return (isinstance(receipt, dict) and receipt.get('ok') is True
            and all(receipt.get(k) == v and type(receipt[k]) is type(v) for k, v in expected.items())
            and receipt.get('constructed_verified') is True and receipt.get('can_execute') is True
            and receipt.get('posted') is posted and receipt.get('queue_accepted') is posted
            and 'actual_setting_changed' in receipt and receipt['actual_setting_changed'] is None)


def baseline(args, current):
    if state(current, args['native_state']['country'], args['expected_date']) != args['native_state']:
        raise ValueError('Naval force, mission or policy changed before posting')


def retention_target(args):
    row = _selected(args, args['native_state'])
    return {'handle': row['handle'], 'fleet_handle': row['fleet_handle'], 'rule': args['rule']}


def effect(args, current, *, before=None, after_clock=False, verified_target=None):
    try:
        raw = state(current, args['native_state']['country'])
        row = _selected(args, raw)
        target = retention_target(args)
        if after_clock:
            return verified_target == target and all(row[key] == val for key, val in target.items())
        expected = deepcopy(before or args['native_state'])
        _selected(args, expected).update(rule=args['rule'], mode_override_raw=0)
        return raw['date_raw'] == args['expected_date'] and raw == expected
    except (KeyError, ValueError, TypeError):
        return False


def saved_checks(args, parsed):
    country = args['native_state']['country']
    before = read_evidence(args['private_evidence'], country, args['expected_date'])
    target = retention_target(args)
    expected = deepcopy(before['settings'])
    expected[target['handle']]['rule'] = args['rule']
    checks = {'same_date': parsed['date'] == before['date'],
              'exact_saved_task_force_rule_and_scope': _settings(parsed, country) == expected}
    return {'verified': all(checks.values()), 'checks': checks, 'actual_supply_effect': None, 'cost': None}


def collections(block, country, date_raw):
    current = state(block['state'], country, date_raw)
    return [{'id': row['handle'], 'task_force_handle': row['handle'], 'fleet_handle': row['fleet_handle'],
             'mission': row['mission'], 'rule': row['rule'], 'label': LABELS[row['rule']],
             'selectable_rules': [] if row['detached'] or row['repair_active'] else
                                 [rule for rule in range(row['minimum'], len(LABELS)) if rule != row['rule']],
             'detached_for_repair': row['detached'], 'repair_active': row['repair_active'], 'country': country, 'date_raw': date_raw, 'scope': SCOPE}
            for row in current['tasks']]
