"""Observer-bound normal-engine army intel and permitted division-count ranges."""
import re

OPERATION = 'native_country_intelligence_v2'
SCHEMA = 'iron.native-country-intelligence.v2'
SOURCE = 'normal_country_intel_ledger'
SCOPE = 'engine_permitted_country_aggregate_not_unit_contacts_or_truth'


def read_payload(country, target, date_raw):
    if any(not isinstance(tag, str) or not re.fullmatch(r'[A-Z]{3}', tag) for tag in (country, target)):
        raise ValueError('observer and target require literal uppercase TAGs')
    if type(date_raw) is not int or not 0 < date_raw <= 0x7fffffff:
        raise ValueError('positive frozen native date required')
    return f'read {country} {target} {date_raw}'


def intelligence_rows(raws, country, date_raw):
    read_payload(country, country, date_raw)
    if not isinstance(raws, list):
        raise ValueError('requested intelligence records must be a known list')
    rows, seen = [], set()
    for raw in raws:
        if not isinstance(raw, dict):
            raise ValueError('typed native intelligence record required')
        target = raw.get('target')
        read_payload(country, target, date_raw)
        if (raw.get('ok') is not True or raw.get('operation') != OPERATION or raw.get('schema') != SCHEMA
                or raw.get('country') != country or type(raw.get('date_raw')) is not int or raw['date_raw'] != date_raw
                or raw.get('paused') is not True or raw.get('source') != SOURCE or raw.get('scope') != SCOPE
                or type(raw.get('fixed_point_scale')) is not int or raw['fixed_point_scale'] != 100000
                or any(type(raw.get(key)) is not int or raw[key] <= 0 for key in ('observer_index', 'target_index'))
                or raw.get('computed_date_raw') is not None or target in seen):
            raise ValueError('native intelligence observer/date/source/identity mismatch')
        if (target == country) != (raw['observer_index'] == raw['target_index']):
            raise ValueError('native observer/target aliases disagree')
        seen.add(target)
        amount, count = raw.get('army_intel_raw'), raw.get('division_count')
        if amount is not None and (type(amount) is not int or not 0 <= amount < 2**63):
            raise ValueError('army intel must retain the engine raw value or unknown')
        if not isinstance(count, dict) or set(count) != {'availability', 'lower', 'upper'}:
            raise ValueError('engine-permitted count range required')
        if count['availability'] == 'unknown_insufficient_intel':
            if count['lower'] is not None or count['upper'] is not None:
                raise ValueError('insufficient intel must not disclose internal bounds')
        elif count['availability'] == 'known_range':
            if any(type(count[k]) is not int for k in ('lower', 'upper')) or not 0 <= count['lower'] <= count['upper']:
                raise ValueError('invalid engine-permitted count range')
        else:
            raise ValueError('unknown engine count availability')
        # Explicit projection: foreign unit arrays, true totals and other fields
        # in an unexpected backend response cannot enter a player's observation.
        rows.append(dict(id=target, country=country, target=target, date_raw=date_raw,
                         observed_date_raw=date_raw, computed_date_raw=None, source=SOURCE, scope=SCOPE,
                         fixed_point_scale=100000, army_intel_raw=amount,
                         army_intel=amount / 100000 if amount is not None else None,
                         army_intel_percent=amount / 1000 if amount is not None else None,
                         division_count=dict(count)))
    return rows
