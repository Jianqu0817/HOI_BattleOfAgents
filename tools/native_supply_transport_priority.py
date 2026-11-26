"""Own national logistics truck allocation priority, not railway-node priority."""
from __future__ import annotations

from copy import deepcopy
from decimal import Decimal
from native_supply_motorization_actions import _saved, read_evidence, write_evidence, private_parsed

OPERATION = 'native_supply_transport_priority_v1'
FLAG = 'native_supply_transport_priority'
BLOCK = 'supply_transport_priority_native'
KIND = 'supply.transport.priority.set'
PROPOSAL = {'priority'}
FIELDS = PROPOSAL | {'expected_date', 'native_state', 'private_evidence'}
SCOPE = 'played_own_national_supply_truck_reinforcement'
LABELS = ('low', 'medium', 'high')


def _priority(value):
    if type(value) is not int or not 0 <= value < len(LABELS):
        raise ValueError('Supply truck priority must be 0 (low), 1 (medium) or 2 (high)')
    return value


def state(raw, country, date_raw=None):
    if (not isinstance(raw, dict) or raw.get('operation') != OPERATION or raw.get('country') != country
            or raw.get('ok') is not True or raw.get('paused') is not True or raw.get('played') is not True
            or raw.get('scope') != SCOPE or type(raw.get('date_raw')) is not int or raw['date_raw'] <= 0
            or (date_raw is not None and raw['date_raw'] != date_raw)
            or type(raw.get('truck_buffer_raw')) is not int):
        raise ValueError('Supply transport priority needs the paused own national setting')
    _priority(raw.get('priority'))
    return deepcopy(raw)


def _settings(parsed, country):
    own = _saved(parsed, country)['transport']
    buffer = own.get('buffer')
    if type(buffer) not in (int, float) or not Decimal(str(buffer)).is_finite():
        raise ValueError('Missing own saved truck buffer')
    raw = Decimal(str(buffer)) * 100000
    if raw != raw.to_integral_value():
        raise ValueError('Saved buffer is not an exact engine fixed-point value')
    # Native supply-priority deserialization starts at medium (0x1643cb7);
    # the save writer at 0x1643d27 omits exactly that default, not low or high.
    return _priority(own.get('priority', 1)), int(raw)


def project(parsed, raw, country):
    current = state(raw, country)
    if _settings(parsed, country) != (current['priority'], current['truck_buffer_raw']):
        raise ValueError('Matching save differs from native supply truck settings')
    return current


def bind(target, block, country, date_raw):
    if set(target) != PROPOSAL:
        raise ValueError('Choose only the national truck priority')
    args = {'priority': _priority(target['priority']), 'expected_date': date_raw,
            'native_state': state(block['state'], country, date_raw), 'private_evidence': deepcopy(block['private_evidence'])}
    payload(country, args, build=True)
    return args


def payload(country, args, *, build=False):
    if set(args) != FIELDS:
        raise ValueError('Wrong supply truck priority fields')
    target, date = _priority(args['priority']), args['expected_date']
    raw = state(args['native_state'], country, date)
    before = read_evidence(args['private_evidence'], country, date)
    project(private_parsed(before), raw, country)
    if target == raw['priority']:
        raise ValueError('Supply truck priority already selected')
    return OPERATION, f"{'build' if build else 'normalPost'} {country} {date} {raw['priority']} {target}"


def matches_receipt(args, receipt, *, posted):
    return (isinstance(receipt, dict) and receipt.get('ok') is True
            and receipt.get('operation') == OPERATION and receipt.get('country') == args['native_state']['country']
            and receipt.get('date_raw') == args['expected_date']
            and type(receipt.get('before_priority')) is int and receipt['before_priority'] == args['native_state']['priority']
            and type(receipt.get('target_priority')) is int and receipt['target_priority'] == args['priority']
            and receipt.get('constructed_verified') is True and receipt.get('can_execute') is True
            and receipt.get('posted') is posted and receipt.get('queue_accepted') is posted
            and 'actual_setting_changed' in receipt and receipt['actual_setting_changed'] is None)


def baseline(args, current):
    if state(current, args['native_state']['country'], args['expected_date']) != args['native_state']:
        raise ValueError('National truck priority baseline changed')


def retention_target(args):
    return {'priority': args['priority']}


def effect(args, current, *, before=None, after_clock=False, verified_target=None):
    try:
        current = state(current, args['native_state']['country'])
        if after_clock:
            return retention_target(args) == verified_target and current['priority'] == args['priority']
        expected = deepcopy(before or args['native_state'])
        expected['priority'] = args['priority']
        return current['date_raw'] == args['expected_date'] and current == expected
    except (KeyError, ValueError, TypeError):
        return False


def saved_checks(args, parsed):
    country = args['native_state']['country']
    before = read_evidence(args['private_evidence'], country, args['expected_date'])
    priority, buffer_raw = _settings(parsed, country)
    checks = {'same_date': parsed['date'] == before['date'], 'selected_national_truck_priority': priority == args['priority'],
              'truck_buffer_unchanged': buffer_raw == args['native_state']['truck_buffer_raw']}
    return {'verified': all(checks.values()), 'checks': checks, 'actual_supply_effect': None, 'cost': None}


def collections(block, country, date_raw):
    current = state(block['state'], country, date_raw)
    return [{'id': 'national_supply_truck_priority', 'country': country, 'date_raw': date_raw,
             'priority': current['priority'], 'label': LABELS[current['priority']], 'scope': SCOPE}]
