"""Normal own hub/port allied-supply setting and independent same-hour save proof."""
from __future__ import annotations

from copy import deepcopy
from native_supply_motorization_actions import _saved, read_evidence, write_evidence, private_parsed, node

OPERATION = 'native_supply_allies_v1'
FLAG = 'native_supply_allies'
BLOCK = 'supply_allies_native'
KIND = 'supply.allies.set'
PROPOSAL = {'node_key', 'enabled'}
FIELDS = PROPOSAL | {'expected_date', 'native_state', 'private_evidence'}
SCOPE = 'played_own_currently_controlled_hubs_and_ports'


def _key(key):
    if (not isinstance(key, list) or len(key) != 2 or any(type(x) is not int for x in key)
            or not 0 < key[0] <= 0xffff or key[1] not in (2, 3)):
        raise ValueError('Select a complete native hub/port key')
    return tuple(key)


def state(raw, country, date_raw=None):
    if (not isinstance(raw, dict) or raw.get('operation') != OPERATION or raw.get('country') != country
            or raw.get('ok') is not True or raw.get('paused') is not True or raw.get('played') is not True
            or raw.get('scope') != SCOPE or type(raw.get('date_raw')) is not int or raw['date_raw'] <= 0
            or (date_raw is not None and raw['date_raw'] != date_raw) or not isinstance(raw.get('nodes'), list)):
        raise ValueError('Allied supply needs frozen own controlled hubs/ports')
    seen = set()
    for row in raw['nodes']:
        if not isinstance(row, dict) or set(row) != {'node_key', 'disabled_for_allies'}:
            raise ValueError('Invalid allied supply node')
        key = _key(row['node_key'])
        if key in seen or type(row['disabled_for_allies']) is not bool:
            raise ValueError('Invalid or duplicate allied supply node')
        seen.add(key)
    return deepcopy(raw)


def _disabled(row):
    data = (row or {}).get('data', {})
    if not isinstance(data, dict) or type(data.get('disabled', False)) is not bool:
        raise ValueError('Invalid saved allied supply exclusion')
    return data.get('disabled', False)


def _name(key):
    return ':'.join(map(str, _key(key)))


def project(parsed, raw, country):
    captured = state(raw, country)
    nodes = _saved(parsed, country)['nodes']
    if any(n['disabled_for_allies'] != _disabled(nodes.get(_name(n['node_key']))) for n in captured['nodes']):
        raise ValueError('Matching save differs from native allied supply settings')
    return captured


def bind(target, block, country, date_raw):
    if set(target) != PROPOSAL or type(target['enabled']) is not bool:
        raise ValueError('Choose an exact node key and an enabled boolean')
    args = {**deepcopy(target), 'expected_date': date_raw, 'native_state': state(block['state'], country, date_raw),
            'private_evidence': deepcopy(block['private_evidence'])}
    payload(country, args, build=True)
    return args


def retention_target(args):
    return {'node_key': deepcopy(args['node_key']), 'disabled_for_allies': not args['enabled']}


def payload(country, args, *, build=False):
    if set(args) != FIELDS or type(args['enabled']) is not bool:
        raise ValueError('Wrong allied supply fields')
    date = args['expected_date']
    raw = state(args['native_state'], country, date)
    material = read_evidence(args['private_evidence'], country, date)
    project(private_parsed(material), raw, country)
    current = node(raw, args['node_key'])['disabled_for_allies']
    target = not args['enabled']
    if current == target:
        raise ValueError('Allied supply already has this setting')
    p, kind = _key(args['node_key'])
    return OPERATION, f"{'build' if build else 'normalPost'} {country} {date} {p} {kind} {int(current)} {int(target)}"


def matches_receipt(args, receipt, *, posted):
    return (isinstance(receipt, dict) and receipt.get('ok') is True
            and receipt.get('operation') == OPERATION and receipt.get('country') == args['native_state']['country']
            and receipt.get('date_raw') == args['expected_date']
            and receipt.get('before') == node(args['native_state'], args['node_key'])
            and receipt.get('target_disabled_for_allies') is (not args['enabled'])
            and receipt.get('constructed_verified') is True and receipt.get('can_execute') is True
            and receipt.get('posted') is posted and receipt.get('queue_accepted') is posted
            and 'actual_setting_changed' in receipt and receipt['actual_setting_changed'] is None)


def baseline(args, current):
    if state(current, args['native_state']['country'], args['expected_date']) != args['native_state']:
        raise ValueError('Allied supply baseline changed before posting')


def effect(args, current, *, before=None, after_clock=False, verified_target=None):
    try:
        current = state(current, args['native_state']['country'])
        target = retention_target(args)
        if after_clock:
            return target == verified_target == node(current, args['node_key'])
        if current['date_raw'] != args['expected_date']:
            return False
        expected = deepcopy(before or args['native_state'])
        node(expected, args['node_key']).update(target)
        return current == expected
    except (KeyError, ValueError, TypeError):
        return False


def saved_checks(args, parsed):
    country = args['native_state']['country']
    before = read_evidence(args['private_evidence'], country, args['expected_date'])
    old, now = before['inventory'], _saved(parsed, country)
    selected = _name(args['node_key'])

    def other(inv):
        return {name: row for name, row in inv['nodes'].items() if name != selected}

    def unchanged_fields(row):
        if row is None:
            return {}
        value = {k: deepcopy(v) for k, v in row.items() if k not in ('id', 'data')}
        data = {k: deepcopy(v) for k, v in row.get('data', {}).items() if k != 'disabled'}
        # The normal handler materializes an empty country map on the first
        # exclusion; an untouched/absent node has the same motorization map.
        if data.get('motorization_level') == {}:
            data.pop('motorization_level')
        if data:
            value['data'] = data
        return value

    old_row, now_row = old['nodes'].get(selected), now['nodes'].get(selected)
    checks = {
        'same_date': parsed['date'] == before['date'],
        'selected_allied_access': _disabled(now_row) is (not args['enabled']),
        'selected_other_settings': unchanged_fields(old_row) == unchanged_fields(now_row),
        'other_nodes': other(old) == other(now),
        'other_settings': old['other_settings'] == now['other_settings'],
    }
    return {'verified': all(checks.values()), 'checks': checks,
            'actual_supply_effect': None, 'cost': None}


def collections(block, country, date_raw):
    return [{'id': 'node:' + _name(row['node_key']), 'node_key': row['node_key'],
             'enabled': not row['disabled_for_allies'], 'country': country, 'date_raw': date_raw}
            for row in state(block['state'], country, date_raw)['nodes']]
