"""Validate native movement build receipts without inventing a CanExecute result.

Guarded native_army_v1 builds validate identity/date/path and construct then destroy
an ordinary command. The guarded 1.19.5.0 transport and strategic builds also
call the stock probe without posting. Neither build proves execution. Journal
replay binds the operation, payload and process identity.
"""
from __future__ import annotations

import re

STRATEGIC_KIND = 'division.strategic_redeploy'
KINDS = frozenset({'division.move', 'division.stop', 'division.replace', 'division.transport', STRATEGIC_KIND})
GUARDED_KINDS = KINDS - {'division.move'}
_ARMY_FIELDS = {'ok', 'kind', 'constructed_verified', 'posted', 'queue_accepted',
                'effect_verified', 'date_raw', 'before'}
_MOVE_FIELDS = {'ok', 'kind', 'constructed_verified', 'posted', 'queue_accepted',
                'division', 'queue', 'target', 'before'}


def _integer(value, minimum=1, maximum=0xffffffff):
    return type(value) is int and minimum <= value <= maximum


def _handle(value):
    if not isinstance(value, str) or not re.fullmatch(r'0x[0-9a-fA-F]{1,16}', value):
        return None
    number = int(value, 16)
    return number if number else None


def _path(value):
    return isinstance(value, list) and len(value) <= 8192 and all(_integer(p, maximum=1000000) for p in value)


def build_ready(receipt, kind, args, *, units=None):
    return receipt_ready(receipt, kind, args, units=units, posted=False)


def receipt_ready(receipt, kind, args, *, posted, units=None):
    """Match the original native receipt for this exact guarded command.

    Optional units are the frozen native division roster. When it contains a full
    handle, bind both handle words; older callers with no full handle retain their
    original unit-ID/source/path contract.
    """
    if kind not in KINDS or not isinstance(receipt, dict) or not isinstance(args, dict):
        return False
    guarded = kind in GUARDED_KINDS
    strategic = kind == STRATEGIC_KIND
    checked_transport = kind == 'division.transport' and 'can_execute' in receipt
    if posted and not (strategic or checked_transport):
        return False
    fields = _ARMY_FIELDS if guarded else _MOVE_FIELDS
    if strategic:
        fields = fields | {'can_execute', 'probe_snapshot_unchanged', 'full_route_preflight_verified', 'target'}
        if (receipt.get('can_execute') is not True or receipt.get('probe_snapshot_unchanged') is not True
                or receipt.get('full_route_preflight_verified') is not True
                or type(receipt.get('target')) is not int or receipt['target'] != args.get('target')):
            return False
    if checked_transport:
        fields = fields | {'can_execute', 'probe_snapshot_unchanged', 'target'}
        if (receipt.get('can_execute') is not True or receipt.get('probe_snapshot_unchanged') is not True
                or type(receipt.get('target')) is not int or receipt['target'] != args.get('target')):
            return False
    if set(receipt) != fields:
        return False
    if (receipt.get('ok') is not True or receipt.get('constructed_verified') is not True
            or receipt.get('posted') is not posted or receipt.get('queue_accepted') is not posted):
        return False
    expected_kind = 'native_army_strategic' if strategic else 'native_army_' + kind.split('.')[1] if guarded else 'native_move'
    if receipt.get('kind') != expected_kind:
        return False
    uid, source = args.get('unit_id'), args.get('source')
    expected_path = args.get('expected_path') if guarded else []
    if not _integer(uid) or not _integer(source, maximum=1000000) or not _path(expected_path):
        return False
    if kind != 'division.stop':
        target = args.get('target')
        if not _integer(target, maximum=1000000) or target == source:
            return False
    if guarded:
        if (not _integer(args.get('expected_date'), maximum=0x7fffffff)
                or type(receipt.get('date_raw')) is not int or receipt['date_raw'] != args['expected_date']
                or receipt.get('effect_verified') is not False):
            return False
        if kind == 'division.transport' and expected_path:
            return False
        before = receipt.get('before')
        if not isinstance(before, list) or len(before) != 1:
            return False
        before = before[0]
    else:
        if (type(receipt.get('target')) is not int or receipt['target'] != args['target']
                or _handle(receipt.get('division')) is None or _handle(receipt.get('queue')) is None):
            return False
        before = receipt.get('before')
    if not isinstance(before, dict) or set(before) != {'handle', 'province', 'path'}:
        return False
    handle = _handle(before.get('handle'))
    if (handle is None or not handle & 0xffffffff or handle >> 32 != uid or (not guarded and handle & 0xffffffff != 51)
            or type(before.get('province')) is not int or before['province'] != source
            or not _path(before.get('path')) or before['path'] != expected_path):
        return False
    if units is not None:
        if not isinstance(units, list):
            return False
        selected = [row for row in units if isinstance(row, dict) and row.get('unit_id') == uid]
        if len(selected) != 1:
            return False
        unit = selected[0]
        if (type(unit.get('province')) is not int or unit['province'] != source
                or unit.get('path') != expected_path
                or ('handle' in unit and _handle(unit['handle']) != handle)):
            return False
    return True
