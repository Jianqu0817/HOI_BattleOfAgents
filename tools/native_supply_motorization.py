"""Experimental own-hub motorization contract; NativeGame owns durable transport."""
from copy import deepcopy
import re

OPERATION = 'native_supply_motorization_exp_v1'
_TAG = re.compile(r'[A-Z]{3}\Z')
_ID = re.compile(r'[A-Za-z0-9_.-]{1,64}\Z')
_FIELDS = ('override_present', 'motorization', 'settings_field0_raw',
           'effective_present', 'effective_motorization')


def _integer(value, maximum):
    if type(value) is not int or not 0 <= value <= maximum:
        raise ValueError('invalid native integer')
    return value


def _bound(snapshot):
    if (not isinstance(snapshot, dict) or snapshot.get('ok') is not True
            or not isinstance(snapshot.get('country'), str) or not _TAG.fullmatch(snapshot['country'])
            or snapshot.get('paused') is not True
            or snapshot.get('scope') != 'played_own_controlled_active_hubs_only'):
        raise ValueError('requires paused own-hub snapshot')
    if not _integer(snapshot.get('date_raw'), 0x7fffffff):
        raise ValueError('date_raw must be positive')
    if not _integer(snapshot.get('played_ref'), 0x7fffffff):
        raise ValueError('played_ref must be positive')


def prepare(snapshot, node, target, *, post=False):
    """Freeze all current own values and the complete two-part node identity."""
    _bound(snapshot)
    if type(post) is not bool:
        raise ValueError('post must be boolean')
    key = node.get('node_key')
    if not isinstance(key, list) or len(key) != 2:
        raise ValueError('requires complete node key')
    for value in key:
        _integer(value, 0xffffffff)
    values = [_integer(node.get(k), limit) for k, limit in zip(_FIELDS, (1, 2, 255, 1, 2))]
    if (not values[0] and values[1]) or (not values[3] and values[4]):
        raise ValueError('absent settings must retain zero fallback')
    if sum(row == node for row in snapshot.get('nodes', [])) != 1:
        raise ValueError('node must occur exactly once in snapshot')
    _integer(target, 2)
    verb = 'normalPost' if post else 'build'
    payload = ' '.join(map(str, [verb, snapshot['country'], snapshot['date_raw'], *key, *values, target]))
    return {'operation': OPERATION, 'payload': payload, 'country': snapshot['country'],
            'date_raw': snapshot['date_raw'], 'played_ref': snapshot['played_ref'], 'before': deepcopy(node), 'target': target,
            'post': post, 'experimental': True, 'ready': False}


def adapt_result(intent, receipt):
    raw = receipt.get('result', receipt) if isinstance(receipt, dict) else {}
    raw = raw if isinstance(raw, dict) else {}
    bound = (raw.get('country') == intent['country'] and raw.get('date_raw') == intent['date_raw']
             and raw.get('before') == intent['before'] and raw.get('target') == intent['target'])
    valid = bound and raw.get('constructed_verified') is True and raw.get('can_execute') is True
    status = ('submitted' if valid and intent['post'] and raw.get('posted') is True
              and raw.get('queue_accepted') is True else 'validated' if valid and not intent['post']
              and raw.get('posted') is False else 'rejected' if raw.get('ok') is False else 'unknown')
    return {'intent': deepcopy(intent), 'native_receipt': deepcopy(receipt), 'status': status,
            'actual_setting_changed': None, 'actual_supply_effect': None,
            'cost': None, 'vehicles_in_use': None}


def setting_effect(intent, after_snapshot):
    """Readback is separate from queue acceptance and from actual supply."""
    _bound(after_snapshot)
    if after_snapshot['country'] != intent['country'] or after_snapshot['date_raw'] < intent['date_raw']:
        raise ValueError('readback country/date mismatch')
    nodes = [n for n in after_snapshot.get('nodes', []) if n.get('node_key') == intent['before']['node_key']]
    if len(nodes) != 1:
        raise ValueError('node identity unavailable or ambiguous')
    after = nodes[0]
    # Reuse the current-value validator without performing transport.
    prepare(after_snapshot, after, intent['target'])
    desired = after['motorization'] == intent['target']
    return {'target_setting_observed': desired,
            'actual_setting_changed': desired and any(after[k] != intent['before'][k] for k in ('override_present', 'motorization')),
            'after': deepcopy(after), 'actual_supply_effect': None,
            'cost': None, 'vehicles_in_use': None}


class NativeSupplyMotorization:
    def __init__(self, game):
        self.game = game

    def _call(self, payload, request_id):
        if not isinstance(request_id, str) or not _ID.fullmatch(request_id):
            raise ValueError('invalid request_id')
        return self.game.call(OPERATION, payload, request_id=request_id)

    def inspect(self, country, date_raw, *, request_id):
        if not isinstance(country, str) or not _TAG.fullmatch(country):
            raise ValueError('invalid country')
        if not _integer(date_raw, 0x7fffffff):
            raise ValueError('date_raw must be positive')
        return self._call(f'list {country} {date_raw}', request_id)

    def execute(self, intent, *, request_id):
        # Reconstruct so a hand-edited payload cannot bypass typed validation.
        snapshot = {'ok': True, 'country': intent['country'], 'date_raw': intent['date_raw'],
                    'paused': True, 'played_ref': intent['played_ref'], 'scope': 'played_own_controlled_active_hubs_only',
                    'nodes': [intent['before']]}
        checked = prepare(snapshot, intent['before'], intent['target'], post=intent['post'])
        if checked != intent:
            raise ValueError('intent changed')
        return adapt_result(intent, self._call(checked['payload'], request_id))
