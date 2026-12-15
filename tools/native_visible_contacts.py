"""Player-visible province contacts; unknown never asserts that a province is clear."""
from __future__ import annotations

TARGETS = 'land_contact_provinces'
INPUT = 'visible_land_contacts_native'
COLLECTION = 'native_visible_land_contacts'
OPERATION = 'native_visible_contacts_v1'
SCHEMA = 'iron.native-visible-land-contacts.v1'
SOURCE = 'visible_province_and_normal_known_land_counters'
LOWER_BOUND = 'confirmed_visible_divisions_lower_bound'


def _amount(value):
    return type(value) is int and 0 < value <= 4096


def project(records, country, date_raw, *, expected_provinces=None, previous=None):
    if not isinstance(records, list) or len(records) > 16 or type(date_raw) is not int or date_raw <= 0:
        raise ValueError('Expected bounded, dated native contact records')
    rows, seen = [], set()
    old = {(row['province_id']): row for row in (previous or {}).get(COLLECTION, ())
           if row.get('country') == country and row.get('source') == SOURCE
           and type(row.get('date_raw')) is int and row['date_raw'] < date_raw}
    for raw in records:
        if (not isinstance(raw, dict) or raw.get('ok') is not True or raw.get('schema') != SCHEMA
                or raw.get('source') != SOURCE or raw.get('country') != country
                or type(raw.get('date_raw')) is not int or raw['date_raw'] != date_raw or LOWER_BOUND not in raw):
            raise ValueError('Native contact record does not match the played country/date')
        province, amount = raw.get('province_id'), raw[LOWER_BOUND]
        if (type(province) is not int or province <= 0 or province in seen
                or (amount is not None and not _amount(amount))):
            raise ValueError('Invalid or duplicate native contact province')
        seen.add(province)
        history = None
        if amount is not None:
            history = {'date_raw': date_raw, LOWER_BOUND: amount}
        else:
            earlier = old.get(province)
            value = earlier.get('last_confirmed') if earlier is not None else None
            if (isinstance(value, dict) and type(value.get('date_raw')) is int
                    and 0 < value['date_raw'] <= earlier['date_raw'] and _amount(value.get(LOWER_BOUND))):
                history = {'date_raw': value['date_raw'], LOWER_BOUND: value[LOWER_BOUND]}
        rows.append({'id': province, 'province_id': province, 'country': country, 'date_raw': date_raw,
                     'availability': 'observed' if amount is not None else 'unknown',
                     LOWER_BOUND: amount, 'last_confirmed': history, 'source': SOURCE})
    if expected_provinces is not None and [row['province_id'] for row in rows] != expected_provinces:
        raise ValueError('Native contact receipt differs from its requested provinces')
    return rows
