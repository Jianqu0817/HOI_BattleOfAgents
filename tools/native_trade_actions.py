"""Formal existing manual-import quantity adjustment; no game access here."""
from __future__ import annotations
import copy

MODULE = 'resource_trade'
OPERATION = 'native_resource_trade_v4'
ADJUST = 'trade.import.quantity'
CREATE = 'trade.import.create'
CANCEL = 'trade.import.cancel'
LIFECYCLE_OPERATION = 'native_resource_trade_v5'
LIFECYCLE_KINDS = {CREATE, CANCEL}
PROPOSALS = {ADJUST: {'resource_native_index', 'exporter_native_index', 'quantity'},
             CREATE: {'resource_native_index', 'exporter_native_index', 'quantity'},
             CANCEL: {'resource_native_index', 'exporter_native_index'}}
FIELDS = {kind: {'resource_native_index', 'exporter_native_index', 'quantity',
                 'own_native_index', 'expected_date', 'expected_contract_e0_raw'} for kind in PROPOSALS}
FEATURES = {ADJUST: 'existing_manual_positive_adjust', CREATE: 'new_contract', CANCEL: 'cancel_contract'}
RAW = ('contract_e0_raw', 'contract_e4_raw', 'contract_98_raw')


def operation(kind):
    return LIFECYCLE_OPERATION if kind in LIFECYCLE_KINDS else OPERATION


def lifecycle_ready(status):
    return (isinstance(status, dict) and status.get('operation') == LIFECYCLE_OPERATION
            and all(status.get(k) is True for k in ('ready', 'abi_ready', 'live_validated',
                     'normal_command_queue', 'new_contract', 'cancel_contract')))


def enabled(block, kind):
    return ready(block.get('capabilities')) and (kind == ADJUST or
        kind in LIFECYCLE_KINDS and lifecycle_ready(block.get('lifecycle_capabilities')))


def ready(status):
    return (isinstance(status, dict) and status.get('operation') == OPERATION
            and all(status.get(key) is True for key in ('ready', 'abi_ready', 'live_validated',
                                                       'normal_command_queue', 'existing_manual_positive_adjust')))


def build_ready(result, args=None):
    expected_op = LIFECYCLE_OPERATION if args and (args.get('quantity') == 0 or args.get('expected_contract_e0_raw') == -1) else OPERATION
    valid = (result.get('operation') == expected_op and result.get('ok') is True
            and all(result.get(key) is True for key in ('fresh_normal_ui_gate', 'constructed_verified',
                                                       'engine_structural_can_execute'))
            and result.get('posted') is False and result.get('queue_accepted') is False)
    if args is not None:
        valid = valid and all(result.get(field) == expected for field, expected in (
            ('country_native_index', args['own_native_index']), ('date_raw', args['expected_date']),
            ('resource_native_index', args['resource_native_index']),
            ('exporter_native_index', args['exporter_native_index']),
            ('requested_resource_quantity', args['quantity']),
            ('previous_contract_e0_raw', None if args['expected_contract_e0_raw'] == -1 else args['expected_contract_e0_raw'])))
    return valid


def state(block, country, date_raw=None, own_index=None):
    value = block.get('state', {})
    if (not ready(block.get('capabilities')) or value.get('country') != country
            or (date_raw is not None and value.get('date_raw') != date_raw)
            or (own_index is not None and value.get('country_native_index') != own_index)
            or value.get('paused') is not True or value.get('played') is not True):
        raise ValueError('trade capability/state is not bound to the current paused country/date/index')
    _inventory(value)
    return value


def collections(block, country, date_raw):
    value = state(block, country, date_raw)
    return {'native_trade_contracts': [dict(row, id=f"{row['resource_native_index']}:{row['exporter_native_index']}")
                                       for row in copy.deepcopy(value['contracts'])],
            'native_trade_candidates': [dict(row, id=row['exporter_native_index'],
                                            resource_native_index=value['selected_resource_native_index'])
                                        for row in copy.deepcopy(value['candidates'])]}


def target_fields(args, current):
    value = _inventory(current).get((args['resource_native_index'], args['exporter_native_index']))
    return {'absent': True} if value is None and args.get('quantity') == 0 else value


def persisted(args, current, verified_target):
    try:
        return (current.get('country_native_index') == args['own_native_index']
                and verified_target is not None and target_fields(args, current) == verified_target)
    except (ValueError, KeyError, TypeError):
        return False


def _int(value, minimum=0, maximum=0x7fffffff):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError('trade requires bounded native integers')
    return value


def _inventory(state):
    if state.get('scope') != 'own_existing_import_contracts':
        raise ValueError('complete own-import inspection required')
    result = {}
    for row in state['contracts']:
        key = (_int(row['resource_native_index']), _int(row['exporter_native_index'], 1))
        if key in result: raise ValueError('duplicate trade contract identity')
        result[key] = {field: _int(row[field], minimum=-0x7fffffffffffffff,
                                  maximum=0x7fffffffffffffff) for field in RAW}
    return result


def snapshot(raw):
    """Merge inspect + cached candidates and caller's paused/played context.

    raw = {snapshot: decoded_inspect, candidates: decoded_candidates,
           country: tag, paused: clock.paused, played: current_country_matches}.
    Candidate cache is discovery, never proof of current eligibility.
    """
    state = copy.deepcopy(raw['snapshot'])
    candidates = raw['candidates']
    if state.get('ok') is not True or candidates.get('ok') is not True:
        raise ValueError('successful trade inspection and candidate snapshot required')
    if (state['country_native_index'], state['date_raw']) != (candidates['country_native_index'], candidates['date_raw']):
        raise ValueError('trade candidate context differs from own inspection')
    _inventory(state)
    state.update(country=raw['country'], paused=raw['paused'], played=raw['played'],
                 selected_resource_native_index=_int(candidates['resource_native_index']),
                 auto_import_blocks_manual=candidates['auto_import_blocks_manual'],
                 candidates=copy.deepcopy(candidates['candidates']))
    return state


def bind(kind, target, state):
    if kind not in PROPOSALS or set(target) != PROPOSALS[kind]:
        raise ValueError('wrong trade proposal fields')
    if state.get('paused') is not True or state.get('played') is not True:
        raise ValueError('trade requires current paused country')
    if state.get('auto_import_blocks_manual') is not False:
        raise ValueError('automatic import blocks manual adjustment')
    resource = _int(target['resource_native_index'])
    exporter = _int(target['exporter_native_index'], 1)
    quantity = 0 if kind == CANCEL else _int(target['quantity'], 1, 922337203)
    if resource != state['selected_resource_native_index']:
        raise ValueError('trade resource is not currently selected')
    if sum(row['exporter_native_index'] == exporter for row in state['candidates']) != 1:
        raise ValueError('exporter absent or ambiguous in normal candidate rows')
    inventory = _inventory(state)
    if kind == CREATE and (resource, exporter) in inventory:
        raise ValueError('new trade requires an absent contract')
    if kind != CREATE and (resource, exporter) not in inventory:
        raise ValueError('formal trade adjustment requires an existing contract')
    args = dict(own_native_index=_int(state['country_native_index'], 1),
                expected_date=_int(state['date_raw'], 1),
                resource_native_index=resource, exporter_native_index=exporter,
                quantity=quantity,
                expected_contract_e0_raw=-1 if kind == CREATE else _int(inventory[resource, exporter]['contract_e0_raw']))
    return args


def payload(country, kind, args, *, build=False):
    # Country tags label the proposal; all wire identities use native indices,
    # including dynamic entities. Integration verifies tag/index in snapshot.
    if kind not in FIELDS or set(args) != FIELDS[kind]:
        raise ValueError('wrong trade action fields')
    own = _int(args['own_native_index'], 1)
    date = _int(args['expected_date'], 1)
    resource = _int(args['resource_native_index'])
    exporter = _int(args['exporter_native_index'], 1)
    quantity = _int(args['quantity'], 0 if kind == CANCEL else 1, 922337203)
    previous = _int(args['expected_contract_e0_raw'], -1 if kind == CREATE else 0)
    if (kind == CANCEL and quantity != 0) or (kind == CREATE and previous != -1):
        raise ValueError('trade lifecycle mode differs from its sealed baseline')
    return operation(kind), f'trade_{"build" if build else "post"} {own} {date} {resource} {exporter} {quantity} {previous}'


def baseline(kind, args, state):
    if bind(kind, {key: args[key] for key in PROPOSALS[kind]}, state) != args:
        raise ValueError('trade baseline changed')


def resources(kind, args):
    return [('trade.manual', args['own_native_index']), ('civilian_factories', args['own_native_index'])]


def effect(kind, args, before, after, receipt):
    """Native inventory + fee effect only; save resource accounting is separate.

    Contract object IDs/recalc dates are not restoration invariants: the normal
    engine command destroys/recreates the contract when changing quantity.
    """
    if kind not in FIELDS or not before or not after: return False
    try:
        baseline(kind, args, before)
        old, new = _inventory(before), _inventory(after)
        key = args['resource_native_index'], args['exporter_native_index']
        expected_keys = set(old) | {key} if kind == CREATE else set(old) - {key} if kind == CANCEL else set(old)
        if (after['country_native_index'] != args['own_native_index']
                or after.get('date_raw') != args['expected_date'] or set(new) != expected_keys): return False
        if any(old[k] != new[k] for k in old if k != key) or old.get(key) == new.get(key): return False
        if any(receipt.get(field) is not True for field in
               ('ok', 'posted', 'queue_accepted', 'fresh_normal_ui_gate', 'constructed_verified')): return False
        if receipt.get('operation') != operation(kind): return False
        for field, expected in (('country_native_index', args['own_native_index']),
                                ('date_raw', args['expected_date']),
                                ('resource_native_index', key[0]), ('exporter_native_index', key[1]),
                                ('requested_resource_quantity', args['quantity']),
                                ('previous_contract_e0_raw', None if args['expected_contract_e0_raw'] == -1 else args['expected_contract_e0_raw'])):
            if receipt.get(field) != expected: return False
        cost = receipt['factory_cost_fixed_raw']
        return (receipt.get('factory_cost_fixed_scale') == 100000 and type(cost) is int and cost >= 0
                and receipt['gui_factory_cost_rounded'] == (cost + 99999) // 100000
                and (receipt['gui_factory_cost_rounded'] == 0 if kind == CANCEL else
                     new[key]['contract_e4_raw'] == receipt['gui_factory_cost_rounded']))
    except (KeyError, TypeError, ValueError):
        return False
