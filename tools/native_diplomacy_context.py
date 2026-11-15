"""Recipient-only frozen diplomacy information; no request or reply execution."""
from __future__ import annotations

import copy
import re

OPERATION = 'native_diplomacy_requests_v5'
COLLECTION = 'native_diplomacy_inbox'


def ready(status):
    return (isinstance(status, dict) and status.get('operation') == OPERATION
            and status.get('ready') is True and status.get('abi_ready') is True
            and status.get('supported_action_types') == ['ask_military_access'])


def inbox(block, country, date_raw, country_index=None):
    if (not isinstance(block, dict) or block.get('country') != country
            or not ready(block.get('capabilities'))):
        raise ValueError('diplomatic inbox lacks matching country and native capability')
    raw = block.get('inbox', {})
    index = block.get('country_index')
    if (type(index) is not int or index <= 0 or (country_index is not None and index != country_index)
            or raw.get('ok') is not True or raw.get('kind') != 'recipient_private_diplomacy_inbox'
            or raw.get('recipient_index') != index or raw.get('played_index') != index
            or raw.get('date_raw') != date_raw or raw.get('paused') is not True
            or not isinstance(raw.get('requests'), list)):
        raise ValueError('diplomatic inbox recipient/date/scope mismatch')
    requests = raw['requests']
    if (type(raw.get('native_count')) is not int or raw['native_count'] < len(requests)
            or type(raw.get('unqualified_count')) is not int or raw['unqualified_count'] < 0
            or raw['native_count'] != len(requests) + raw['unqualified_count']):
        raise ValueError('diplomatic inbox inventory is incomplete')
    seen = set()
    for row in requests:
        if (not isinstance(row, dict) or row.get('to_index') != index
                or type(row.get('from_index')) is not int or row['from_index'] <= 0
                or row.get('action_type') != 'ask_military_access'
                or row.get('private_terms_scope') != 'recipient_only'):
            raise ValueError('diplomatic request belongs to another recipient or action family')
        key = tuple(row.get(k) for k in ('incoming_handle', 'action_handle'))
        if any(not isinstance(v, str) or not re.fullmatch(r'0x[0-9a-fA-F]{1,16}', v)
               or int(v, 16) == 0 for v in key) or key in seen:
            raise ValueError('diplomatic request identity is invalid or duplicated')
        seen.add(key)
        for field in ('from', 'to'):
            label = row.get(field + '_tag')
            if row.get(field + '_tag_known') is True:
                if not isinstance(label, str) or not re.fullmatch(r'[A-Z]{3}', label):
                    raise ValueError('known diplomatic country tag is invalid')
                if field == 'to' and label != country:
                    raise ValueError('diplomatic recipient label differs from country')
    return copy.deepcopy(raw)


def summary(block, country, date_raw):
    raw = inbox(block, country, date_raw)
    return {'supported_request_count': len(raw['requests']),
            'other_native_request_count': raw['unqualified_count'],
            'all_action_types_complete': False, 'reply_action_available': False,
            'query_collection': COLLECTION,
            'preview': [{k: row.get(k) for k in ('incoming_handle', 'action_type', 'from_index', 'from_tag', 'from_tag_known')}
                        for row in raw['requests'][:8]]}
