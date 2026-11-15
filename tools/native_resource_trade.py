"""Experimental normal-resource-import discovery, native quote and build-only ABI.

Country identity uses the currently played native index, so dynamic entities such
as D01 need no change to legacy three-letter-tag APIs. v1/v2 have no post route; v3 uses a fresh normal gate and explicit post=True.
"""
from __future__ import annotations
import re

OPERATION = 'native_resource_trade_exp_v1'
OPERATION_V2 = 'native_resource_trade_exp_v2'
OPERATION_V3 = 'native_resource_trade_exp_v3'
OPERATION_V4 = 'native_resource_trade_v4'
OPERATION_V5 = 'native_resource_trade_v5'
OPERATION_V6 = 'native_resource_trade_v6'
OPERATION_V7 = 'native_resource_trade_v7'
MAX_QUANTITY = 922337203  # Native quote multiplies quantity by 100000 twice.
_REQUEST_ID = re.compile(r'[A-Za-z0-9_.-]{1,64}\Z')


def _integer(value, name, maximum, minimum=0):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f'{name} must be an integer in {minimum}..{maximum}')
    return value


class NativeResourceTrade:
    def __init__(self, game, *, operation=OPERATION):
        if operation not in (OPERATION, OPERATION_V2, OPERATION_V3, OPERATION_V4, OPERATION_V5, OPERATION_V6, OPERATION_V7):
            raise ValueError("unsupported resource trade operation")
        self.game = game
        self.operation = operation

    def _call(self, payload, request_id):
        if not isinstance(request_id, str) or not _REQUEST_ID.fullmatch(request_id):
            raise ValueError('request_id must contain 1..64 safe characters')
        return self.game.call(self.operation, payload, request_id=request_id)

    def status(self, *, request_id):
        return self._call('status', request_id)

    def inspect(self, own_native_index, *, request_id):
        own = _integer(own_native_index, 'own_native_index', 0x7fffffff, 1)
        return self._call(f'inspect {own}', request_id)

    def candidates(self, own_native_index, *, request_id):
        if self.operation not in (OPERATION_V2, OPERATION_V3, OPERATION_V4, OPERATION_V5, OPERATION_V6, OPERATION_V7):
            raise ValueError('normal UI candidates require experimental v2')
        own = _integer(own_native_index, 'own_native_index', 0x7fffffff, 1)
        return self._call(f'candidates {own}', request_id)

    def resources(self, own_native_index, *, request_id):
        """Read the initialized normal tradable-resource catalog (v6 only)."""
        return self._all_resource_call('resources', own_native_index, request_id)

    def all_candidates(self, own_native_index, *, request_id):
        """Refresh each normal resource tab and restore the presentation tab."""
        return self._all_resource_call('all_candidates', own_native_index, request_id)

    def _all_resource_call(self, verb, own_native_index, request_id):
        if self.operation not in (OPERATION_V6, OPERATION_V7):
            raise ValueError('all-resource discovery requires v6 or v7')
        own = _integer(own_native_index, 'own_native_index', 0x7fffffff, 1)
        return self._call(f'{verb} {own}', request_id)

    def quote(self, own_native_index, contract_ordinal, quantity, *, request_id):
        return self._contract_call('quote', own_native_index, contract_ordinal, quantity, request_id)

    def build(self, own_native_index, contract_ordinal, quantity, *, request_id):
        """Construct, verify and destroy a command; never queue or execute it."""
        return self._contract_call('build', own_native_index, contract_ordinal, quantity, request_id)

    def set_import_quantity(self, own_native_index, expected_date_raw,
                            resource_native_index, exporter_native_index, quantity,
                            expected_contract_e0_raw, *, request_id, post=False):
        """Fresh normal-UI gate and native quote; post explicitly opts into queuing.

        Use -1 for an absent contract, otherwise the exact observed native e0 raw.
        v3..v5 require the selected resource and initialized normal UI row.
        v6 selects/restores a normal resource tab; cancellation uses an own contract.
        """
        if self.operation not in (OPERATION_V3, OPERATION_V4, OPERATION_V5, OPERATION_V6, OPERATION_V7):
            raise ValueError('fresh-gated trade changes require experimental v3')
        if type(post) is not bool:
            raise ValueError('post must be boolean')
        own = _integer(own_native_index, 'own_native_index', 0x7fffffff, 1)
        date = _integer(expected_date_raw, 'expected_date_raw', 0x7fffffff, 1)
        resource = _integer(resource_native_index, 'resource_native_index', 0x7fffffff)
        exporter = _integer(exporter_native_index, 'exporter_native_index', 0x7fffffff, 1)
        amount = _integer(quantity, 'quantity', MAX_QUANTITY)
        previous = _integer(expected_contract_e0_raw, 'expected_contract_e0_raw', 0x7fffffff, -1)
        if self.operation == OPERATION_V4 and (amount == 0 or previous == -1):
            raise ValueError('formal v4 supports existing positive-quantity adjustments only')
        verb = 'trade_post' if post else 'trade_build'
        return self._call(f'{verb} {own} {date} {resource} {exporter} {amount} {previous}', request_id)

    def _contract_call(self, verb, own_native_index, contract_ordinal, quantity, request_id):
        own = _integer(own_native_index, 'own_native_index', 0x7fffffff, 1)
        ordinal = _integer(contract_ordinal, 'contract_ordinal', 99999)
        amount = _integer(quantity, 'quantity', MAX_QUANTITY)
        return self._call(f'{verb} {own} {ordinal} {amount}', request_id)
