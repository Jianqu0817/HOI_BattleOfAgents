"""Normal national equipment allocation priorities for reinforcement and upgrades."""
from __future__ import annotations

from copy import deepcopy
import native_private_fields as evidence

from native_supply_transport_priority import LABELS, _priority

OPERATION = 'native_country_equipment_priorities_v1'
FLAG = 'native_country_equipment_priorities'
BLOCK = 'country_equipment_priorities_native'
KIND = 'equipment.priority.set'
PROPOSAL = {'setting', 'priority'}
FIELDS = PROPOSAL | {'expected_date', 'native_state', 'private_evidence'}
SCOPE = 'played_own_national_reinforcement_and_upgrade_equipment'
SCHEMA = 'iron.country-equipment-priorities-private.v1'
EVIDENCE_SUBDIRECTORY = 'equipment_priorities'
KEYS = {'reinforcement': 'reinforcement_priority', 'upgrades': 'upgrades_priority'}


def state(raw, country, date_raw=None):
    if (not isinstance(raw, dict) or raw.get('operation') != OPERATION or raw.get('country') != country
            or raw.get('ok') is not True or raw.get('paused') is not True or raw.get('played') is not True
            or raw.get('scope') != SCOPE or type(raw.get('date_raw')) is not int or raw['date_raw'] <= 0
            or (date_raw is not None and raw['date_raw'] != date_raw)):
        raise ValueError('Equipment priority needs the paused own national setting')
    for key in KEYS.values():
        _priority(raw.get(key))
    return deepcopy(raw)


def _settings(parsed, country):
    own = parsed['countries'][country]
    # Standard reinforcement-policy serialization omits priority=1 (medium).
    result = {}
    for setting, field in KEYS.items():
        row = own.get(setting)
        if not isinstance(row, dict):
            raise ValueError('Missing own saved equipment priority object: ' + setting)
        result[field] = _priority(row.get('priority', 1))
    return result


def write_evidence(parsed, country, date_raw, path, source_save=None):
    return evidence.seal(SCHEMA, country, parsed['date'], date_raw, _settings(parsed, country), path, source_save)


def read_evidence(ref, country, date_raw):
    value = evidence.read(ref, SCHEMA, country, date_raw)
    if set(value['settings']) != set(KEYS.values()):
        raise ValueError('Incomplete saved equipment priorities')
    for item in value['settings'].values():
        _priority(item)
    return value


def private_parsed(value):
    return {'date': value['date'], 'countries': {value['country']:
            {setting: {'priority': value['settings'][field]} for setting, field in KEYS.items()}}}


def project(parsed, raw, country):
    current = state(raw, country)
    if _settings(parsed, country) != {key: current[key] for key in KEYS.values()}:
        raise ValueError('Matching save differs from native country equipment priorities')
    return current


def bind(target, block, country, date_raw):
    if set(target) != PROPOSAL:
        raise ValueError('Choose reinforcement or upgrades and its priority')
    args = {**deepcopy(target), 'expected_date': date_raw, 'native_state': state(block['state'], country, date_raw),
            'private_evidence': deepcopy(block['private_evidence'])}
    payload(country, args, build=True)
    return args


def _field(setting):
    if not isinstance(setting, str) or setting not in KEYS:
        raise ValueError('Equipment setting must be reinforcement or upgrades')
    return KEYS[setting]


def payload(country, args, *, build=False):
    if set(args) != FIELDS:
        raise ValueError('Wrong equipment priority fields')
    setting = args['setting']
    field = _field(setting)
    target, date = _priority(args['priority']), args['expected_date']
    raw = state(args['native_state'], country, date)
    before = read_evidence(args['private_evidence'], country, date)
    project(private_parsed(before), raw, country)
    if target == raw[field]:
        raise ValueError('Equipment priority already selected')
    return OPERATION, f"{'build' if build else 'normalPost'} {country} {date} {setting} {raw[field]} {target}"


def matches_receipt(args, receipt, *, posted):
    field = _field(args['setting'])
    return (isinstance(receipt, dict) and receipt.get('ok') is True
            and receipt.get('operation') == OPERATION and receipt.get('country') == args['native_state']['country']
            and receipt.get('date_raw') == args['expected_date'] and receipt.get('setting') == args['setting']
            and type(receipt.get('before_priority')) is int and receipt['before_priority'] == args['native_state'][field]
            and type(receipt.get('target_priority')) is int and receipt['target_priority'] == args['priority']
            and receipt.get('constructed_verified') is True and receipt.get('can_execute') is True
            and receipt.get('posted') is posted and receipt.get('queue_accepted') is posted
            and 'actual_setting_changed' in receipt and receipt['actual_setting_changed'] is None)


def baseline(args, current):
    if state(current, args['native_state']['country'], args['expected_date']) != args['native_state']:
        raise ValueError('National equipment priority baseline changed')


def retention_target(args):
    return {_field(args['setting']): args['priority']}


def effect(args, current, *, before=None, after_clock=False, verified_target=None):
    try:
        current = state(current, args['native_state']['country'])
        target = retention_target(args)
        field = next(iter(target))
        if after_clock:
            return verified_target == target and current[field] == target[field]
        expected = deepcopy(before or args['native_state'])
        expected.update(target)
        return current['date_raw'] == args['expected_date'] and current == expected
    except (KeyError, ValueError, TypeError):
        return False


def saved_checks(args, parsed):
    country = args['native_state']['country']
    before = read_evidence(args['private_evidence'], country, args['expected_date'])
    current = _settings(parsed, country)
    target = retention_target(args)
    field = next(iter(target))
    checks = {'same_date': parsed['date'] == before['date'], 'selected_equipment_priority': current[field] == target[field],
              'other_priority_unchanged': all(current[k] == v for k, v in before['settings'].items() if k != field)}
    return {'verified': all(checks.values()), 'checks': checks, 'actual_supply_effect': None, 'cost': None}


def collections(block, country, date_raw):
    current = state(block['state'], country, date_raw)
    return [{'id': setting, 'setting': setting, 'country': country, 'date_raw': date_raw,
             'priority': current[field], 'label': LABELS[current[field]], 'scope': SCOPE}
            for setting, field in KEYS.items()]
