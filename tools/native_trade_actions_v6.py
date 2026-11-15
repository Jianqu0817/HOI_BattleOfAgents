"""Explicit v6 all-resource player adapter; no transport or live game access.

Legacy v4/v5 contracts and their feature switches stay in native_trade_actions.
Positive trades use normal refreshed exporter gates; cancel binds an exact own
contract and the engine's normal own-contract cancellation route instead.
"""
from __future__ import annotations
import copy
import native_trade_actions as legacy

MODULE = legacy.MODULE
OPERATION = 'native_resource_trade_v6'
ADJUST, CREATE, CANCEL = legacy.ADJUST, legacy.CREATE, legacy.CANCEL
PROPOSALS, FIELDS, RAW = legacy.PROPOSALS, legacy.FIELDS, legacy.RAW
_int, _inventory = legacy._int, legacy._inventory
resources, target_fields, persisted = legacy.resources, legacy.target_fields, legacy.persisted


def operation(kind, *, _operation=OPERATION):
    if kind not in PROPOSALS:
        raise ValueError('unsupported trade action')
    return _operation


def ready(status, *, _operation=OPERATION):
    return (isinstance(status, dict) and status.get('operation') == _operation
            and all(status.get(k) is True for k in ('ready', 'abi_ready', 'live_validated',
                'normal_command_queue', 'all_initialized_resources', 'presentation_selection_restored',
                'normal_cancel_own_contract_route', 'fresh_positive_trade_gate')))


def enabled(block, kind, *, _operation=OPERATION):
    return kind in PROPOSALS and ready(block.get('capabilities'), _operation=_operation)


def _pools(value):
    result = {}
    for pool in value['resource_pools']:
        resource = _int(pool['resource_native_index'])
        if resource in result:
            raise ValueError('duplicate normal resource pool')
        if (pool.get('ok') is not True or pool.get('country_native_index') != value['country_native_index']
                or pool.get('date_raw') != value['date_raw']
                or pool.get('auto_import_blocks_manual') is not value['auto_import_blocks_manual']):
            raise ValueError('resource pool context mismatch')
        exporters = set()
        for row in pool['candidates']:
            exporter = _int(row['exporter_native_index'], 1)
            if exporter in exporters:
                raise ValueError('duplicate exporter in normal resource pool')
            exporters.add(exporter)
        result[resource] = pool
    if not result:
        raise ValueError('complete initialized normal resource pool required')
    return result


def snapshot(raw, *, _operation=OPERATION):
    value, candidates = copy.deepcopy(raw['snapshot']), raw['candidates']
    if (value.get('ok') is not True or candidates.get('ok') is not True
            or candidates.get('operation') != _operation
            or candidates.get('presentation_resource_restored') is not True
            or candidates.get('posted') is not False or candidates.get('gameplay_command_posted') is not False
            or candidates.get('source') != 'normal_resource_tab_callback_and_rows'
            or (value['country_native_index'], value['date_raw']) !=
               (candidates['country_native_index'], candidates['date_raw'])):
        raise ValueError('successful bound all-resource snapshot and restored presentation required')
    pools = copy.deepcopy(candidates['resource_pools'])
    if not pools:
        raise ValueError('resource pools absent')
    automatic = pools[0]['auto_import_blocks_manual']
    if type(automatic) is not bool:
        raise ValueError('automatic-import state must be boolean')
    catalog = candidates['resource_indices']
    if (not isinstance(catalog, list) or len(catalog) != len(set(catalog))
            or any(type(index) is not int or index < 0 for index in catalog)
            or set(catalog) != {pool['resource_native_index'] for pool in pools}):
        raise ValueError('resource pools differ from the complete normal tab catalog')
    value.update(country=raw['country'], paused=raw['paused'], played=raw['played'],
                 selected_resource_native_index=_int(candidates['initial_selected_resource_native_index']),
                 auto_import_blocks_manual=automatic, resource_pools=pools)
    _inventory(value)
    if value['selected_resource_native_index'] not in _pools(value):
        raise ValueError('selected resource absent from catalog')
    return value


def state(block, country, date_raw=None, own_index=None, *, _operation=OPERATION):
    value = block.get('state', {})
    if (not ready(block.get('capabilities'), _operation=_operation) or value.get('country') != country
            or date_raw is not None and value.get('date_raw') != date_raw
            or own_index is not None and value.get('country_native_index') != own_index
            or value.get('paused') is not True or value.get('played') is not True):
        raise ValueError('v6 trade requires current paused country/date/index')
    _inventory(value); _pools(value)
    return value


def collections(block, country, date_raw, *, _operation=OPERATION):
    value = state(block, country, date_raw, _operation=_operation)
    return {'native_trade_contracts': [dict(row, id=f"{row['resource_native_index']}:{row['exporter_native_index']}")
                                     for row in copy.deepcopy(value['contracts'])],
            'native_trade_candidates': [dict(row, id=f"{resource}:{row['exporter_native_index']}",
                                            resource_native_index=resource)
                       for resource, pool in _pools(value).items() for row in copy.deepcopy(pool['candidates'])]}


def bind(kind, target, current):
    if kind not in PROPOSALS or set(target) != PROPOSALS[kind]:
        raise ValueError('wrong v6 trade proposal fields')
    if current.get('paused') is not True or current.get('played') is not True:
        raise ValueError('trade requires current paused country')
    if current.get('auto_import_blocks_manual') is not False:
        raise ValueError('automatic import blocks manual trade')
    resource, exporter = _int(target['resource_native_index']), _int(target['exporter_native_index'], 1)
    quantity = 0 if kind == CANCEL else _int(target['quantity'], 1, 922337203)
    pool = _pools(current).get(resource)
    if pool is None:
        raise ValueError('resource absent from initialized normal tabs')
    # Ordinary tab cancellation enumerates own contracts, not available exporters.
    if kind != CANCEL and sum(row['exporter_native_index'] == exporter for row in pool['candidates']) != 1:
        raise ValueError('exporter absent from normal resource candidates')
    inventory = _inventory(current)
    previous = inventory.get((resource, exporter))
    if kind == CREATE and previous is not None:
        raise ValueError('new trade requires absent contract')
    if kind != CREATE and previous is None:
        raise ValueError('trade requires existing own contract')
    return dict(own_native_index=_int(current['country_native_index'], 1),
                expected_date=_int(current['date_raw'], 1), resource_native_index=resource,
                exporter_native_index=exporter, quantity=quantity,
                expected_contract_e0_raw=-1 if kind == CREATE else _int(previous['contract_e0_raw']))


def payload(country, kind, args, *, build=False, _operation=OPERATION):
    _, wire = legacy.payload(country, kind, args, build=build)
    return _operation, wire


def baseline(kind, args, current):
    if bind(kind, {key: args[key] for key in PROPOSALS[kind]}, current) != args:
        raise ValueError('trade baseline changed')


def _receipt(result, args, *, post, _operation=OPERATION):
    if (result.get('operation') != _operation or result.get('ok') is not True
            or result.get('posted') is not post or result.get('queue_accepted') is not post
            or any(result.get(k) is not True for k in ('normal_trade_eligibility_verified',
                'constructed_verified', 'engine_structural_can_execute', 'presentation_resource_restored'))):
        return False
    cancellation = args['quantity'] == 0
    if _operation == 'native_resource_trade_v7':
        source = 'normal_zero_quantity_cancel' if cancellation else 'native_normal_trade_quote'
        if result.get('quote_source') != source or cancellation and result.get('available_factories_native') is not None:
            return False
    if (result.get('normal_cancel_contract_gate') is not cancellation
            or result.get('fresh_normal_ui_gate') is not (not cancellation)):
        return False
    return all(result.get(field) == expected for field, expected in (
        ('country_native_index', args['own_native_index']), ('date_raw', args['expected_date']),
        ('resource_native_index', args['resource_native_index']), ('exporter_native_index', args['exporter_native_index']),
        ('requested_resource_quantity', args['quantity']),
        ('previous_contract_e0_raw', None if args['expected_contract_e0_raw'] == -1 else args['expected_contract_e0_raw'])))


def build_ready(result, args=None, *, _operation=OPERATION):
    return args is not None and _receipt(result, args, post=False, _operation=_operation)


def effect(kind, args, before, after, receipt, *, _operation=OPERATION):
    if kind not in FIELDS or not before or not after:
        return False
    try:
        baseline(kind, args, before)
        old, new = _inventory(before), _inventory(after)
        key = args['resource_native_index'], args['exporter_native_index']
        keys = set(old) | {key} if kind == CREATE else set(old) - {key} if kind == CANCEL else set(old)
        if (after['country_native_index'] != args['own_native_index']
                or after.get('date_raw') != args['expected_date'] or set(new) != keys
                or any(old[k] != new[k] for k in old if k != key)
                or old.get(key) == new.get(key) or not _receipt(receipt, args, post=True, _operation=_operation)):
            return False
        cost = receipt['factory_cost_fixed_raw']
        return (receipt.get('factory_cost_fixed_scale') == 100000 and type(cost) is int and cost >= 0
                and receipt['gui_factory_cost_rounded'] == (cost + 99999) // 100000
                and (cost == 0 if kind == CANCEL else new[key]['contract_e4_raw'] == receipt['gui_factory_cost_rounded']))
    except (KeyError, ValueError, TypeError):
        return False
