"""Pure typed payloads for independent native logistics construction experiments."""
from dataclasses import dataclass
from copy import deepcopy
import re

OPERATION = 'native_logistics_construction_exp_v1'

@dataclass(frozen=True)
class ProvinceQuote:
    country: str
    date_raw: int
    queue_count: int
    province_id: int
    building_type_id: int
    target_amount: int

    def payload(self, *, post=False):
        if not re.fullmatch('[A-Z]{3}', self.country):
            raise ValueError('country must be a native country tag')
        if type(post) is not bool:
            raise ValueError('post must be boolean')
        for name in ('date_raw', 'queue_count', 'province_id', 'building_type_id', 'target_amount'):
            v = getattr(self, name)
            if type(v) is not int or v < 0 or v > (0x7fffffffffffffff if name == 'target_amount' else 0x7fffffff):
                raise ValueError('invalid native integer')
        if min(self.date_raw, self.province_id, self.building_type_id) <= 0:
            raise ValueError('positive date and IDs required')
        return f'construction_enqueue_province_{"post" if post else "build"} {self.country} {self.date_raw} {self.queue_count} {self.target_amount} {self.province_id} {self.building_type_id} 1'


def quote_province(raw, province_id, building_type_id):
    if not isinstance(raw, dict) or raw.get('ok') is not True or raw.get('targets_complete') is not True:
        raise ValueError('requires complete normal target getter snapshot')
    s = raw.get('snapshot', {})
    if s.get('played') is not True or s.get('paused') is not True or not isinstance(s.get('lines'), list) or s.get('queue_count') != len(s['lines']):
        raise ValueError('requires complete paused played-country queue')
    total = 0
    seen = set()
    for line in s['lines']:
        handle = line.get('handle')
        if not isinstance(handle, str) or not re.fullmatch('0x[0-9a-fA-F]{1,16}', handle) or handle in seen:
            raise ValueError('requires unique complete queue handles')
        seen.add(handle)
        if line.get('kind') == 'building_construction':
            r = line.get('reference')
            amount = line.get('amount_raw')
            if not isinstance(r, dict) or type(amount) is not int or amount < 0:
                raise ValueError('incomplete building target')
            if r == dict(location_kind='province', location_id=province_id, building_type_id=building_type_id, slot_id=0):
                total += amount
    q = ProvinceQuote(s.get('country'), s.get('date_raw'), len(s['lines']), province_id, building_type_id, total)
    q.payload()
    return q


class NativeLogisticsConstruction:
    def __init__(self, native):
        self.native = native

    def _call(self, payload, request_id):
        if not isinstance(request_id, str) or not re.fullmatch('[A-Za-z0-9_.-]{1,64}', request_id):
            raise ValueError('requires a durable caller request ID')
        return self.native.call(OPERATION, payload, request_id=request_id)

    def targets(self, country, *, request_id):
        if not re.fullmatch('[A-Z]{3}', country): raise ValueError('invalid country')
        return self._call(f'line_targets {country}', request_id)

    def build(self, quote, *, request_id):
        return self._call(quote.payload(), request_id)

    def post(self, quote, *, request_id):
        return self._call(quote.payload(post=True), request_id)


def province_readback(quote, raw):
    q = quote_province(deepcopy(raw), quote.province_id, quote.building_type_id)
    if q.country != quote.country or q.date_raw != quote.date_raw:
        raise ValueError('readback country or paused date mismatch')
    return {'queued_level_observed': q.target_amount == quote.target_amount + 1,
            'before_target_amount': quote.target_amount, 'after_target_amount': q.target_amount,
            'completed': False, 'cost': None, 'completion_time': None}

RAILWAY_OPERATION = 'native_logistics_railway_exp_v2'

@dataclass(frozen=True)
class RailwayQuote:
    country: str
    date_raw: int
    queue_count: int
    target_aggregate: int
    province_a: int
    province_b: int
    level: int
    target_level: int

    def payload(self, *, post=False):
        if not isinstance(self.country, str) or not re.fullmatch('[A-Z]{3}', self.country) or type(post) is not bool:
            raise ValueError('invalid country or post mode')
        for name in ('date_raw', 'queue_count', 'target_aggregate', 'province_a', 'province_b', 'level', 'target_level'):
            n = getattr(self, name)
            if type(n) is not int or n < 0 or n > (0x7fffffffffffffff if name == 'target_aggregate' else 0x7fffffff):
                raise ValueError('invalid native railway integer')
        if self.target_aggregate != 0:
            raise ValueError('edge already has a queued railway upgrade')
        if min(self.date_raw, self.province_a, self.province_b, self.level) <= 0 or self.province_a == self.province_b or self.target_level != self.level + 1:
            raise ValueError('requires one existing-edge level upgrade')
        return ' '.join(map(str, [f'railway_{"post" if post else "build"}', self.country,
                                  self.date_raw, self.queue_count, self.target_aggregate,
                                  self.province_a, self.province_b, self.level, self.target_level]))


def quote_railway(raw):
    if not isinstance(raw, dict) or raw.get('ok') is not True or raw.get('paused') is not True or raw.get('source') != 'native_CRailwayManager_existing_symmetric_edge':
        raise ValueError('requires a real paused own symmetric railway edge quote')
    q = RailwayQuote(**{name: raw.get(name) for name in RailwayQuote.__dataclass_fields__})
    q.payload()
    return q


def railway_readback(quote, raw):
    if (not isinstance(raw, dict) or raw.get('ok') is not True or raw.get('country') != quote.country
            or raw.get('date_raw') != quote.date_raw or raw.get('paused') is not True
            or raw.get('railway_targets_complete') is not True or not isinstance(raw.get('railways'), list)):
        raise ValueError('requires complete matching native railway queue readback')
    total = 0
    matches = []
    seen = set()
    for row in raw['railways']:
        h = row.get('handle')
        if not isinstance(h, str) or not re.fullmatch('0x[0-9a-fA-F]{1,16}', h) or int(h,16) in seen:
            raise ValueError('requires unique complete railway handles')
        seen.add(int(h,16))
        if type(row.get('to_level')) is not int or row['to_level'] < 0 or not isinstance(row.get('path'),list):
            raise ValueError('invalid railway target row')
        if row['path'] in ([quote.province_a, quote.province_b], [quote.province_b, quote.province_a]):
            total += row['to_level']
            if row['to_level'] == quote.target_level and row.get('from_level') == quote.level:
                matches.append(deepcopy(row))
    return {'queued_upgrade_observed': bool(matches) and total == quote.target_aggregate + quote.target_level,
            'matching_lines': matches, 'before_target_aggregate': quote.target_aggregate,
            'after_target_aggregate': total, 'completed': False, 'cost': None, 'completion_time': None}


class NativeLogisticsRailway:
    def __init__(self, native):
        self.native = native

    def _call(self, payload, request_id):
        if not isinstance(request_id, str) or not re.fullmatch('[A-Za-z0-9_.-]{1,64}', request_id):
            raise ValueError('requires a durable caller request ID')
        return self.native.call(RAILWAY_OPERATION, payload, request_id=request_id)

    def quote(self, country, province_a, province_b, *, request_id):
        # Validate identity without using a made-up level to assert engine legality.
        if not isinstance(country,str) or not re.fullmatch('[A-Z]{3}',country): raise ValueError('invalid country')
        if any(type(p) is not int or not 0 < p < 0x7fffffff for p in (province_a, province_b)) or province_a == province_b:
            raise ValueError('requires two positive distinct province IDs')
        return self._call(f'railway_quote {country} {province_a} {province_b}', request_id)

    def targets(self, country, *, request_id):
        if not isinstance(country,str) or not re.fullmatch('[A-Z]{3}', country): raise ValueError('invalid country')
        return self._call(f'railway_targets {country}', request_id)

    def build(self, quote, *, request_id):
        return self._call(quote.payload(), request_id)

    def post(self, quote, *, request_id):
        return self._call(quote.payload(post=True), request_id)


@dataclass(frozen=True)
class RailwayCancelQuote:
    country: str
    date_raw: int
    queue_count: int
    handle: str
    from_level: int
    to_level: int
    province_a: int
    province_b: int

    def payload(self, *, post=False):
        # Reuse all native integer and own single-edge identity validation.
        RailwayQuote(self.country, self.date_raw, self.queue_count, 0,
                     self.province_a, self.province_b, self.from_level, self.to_level).payload(post=post)
        if not isinstance(self.handle,str) or not re.fullmatch('0x[0-9a-fA-F]{1,16}',self.handle) or int(self.handle,16) >> 32 == 0:
            raise ValueError('requires complete typed railway line handle')
        return ' '.join(map(str,[f'railway_cancel_{"post" if post else "build"}',self.country,
                                 self.date_raw,self.queue_count,self.handle,self.from_level,
                                 self.to_level,self.province_a,self.province_b]))


def quote_railway_cancel(raw, handle):
    if (not isinstance(raw,dict) or raw.get('ok') is not True or raw.get('paused') is not True
            or raw.get('railway_targets_complete') is not True or not isinstance(raw.get('railways'),list)):
        raise ValueError('requires complete paused own railway targets')
    rows=[r for r in raw['railways'] if r.get('handle')==handle]
    if len(rows)!=1 or not isinstance(rows[0].get('path'),list) or len(rows[0]['path'])!=2:
        raise ValueError('cancel requires unique observed two-node railway line')
    r=rows[0]
    q=RailwayCancelQuote(raw.get('country'),raw.get('date_raw'),raw.get('queue_count'),
                         handle,r.get('from_level'),r.get('to_level'),*r['path'])
    q.payload()
    return q


def railway_mixed_readback(quote, before, after, railway_after):
    """Normal mode0 prepends one railway row, shifting every old priority by one."""
    effect = railway_readback(quote, railway_after)
    for raw in (before, after):
        if (not isinstance(raw,dict) or raw.get('ok') is not True or raw.get('targets_complete') is not True
                or not isinstance(raw.get('snapshot'),dict)):
            raise ValueError('requires complete normal mixed queue targets')
        s=raw['snapshot']
        if (s.get('country')!=quote.country or s.get('date_raw')!=quote.date_raw or s.get('paused') is not True
                or s.get('played') is not True or not isinstance(s.get('lines'),list)
                or s.get('queue_count')!=len(s['lines'])):
            raise ValueError('mixed queue country/date/complete identity mismatch')
    old=before['snapshot']['lines'];new=after['snapshot']['lines']
    exact=(len(old)==quote.queue_count and len(new)==len(old)+1 and effect['queued_upgrade_observed'])
    handles={int(r['handle'],16) for r in effect['matching_lines']}
    if exact:
        front=new[0]
        exact=(front.get('kind')=='railway_construction' and front.get('priority')==0
               and isinstance(front.get('handle'),str) and int(front['handle'],16) in handles)
    if exact:
        for i,(left,right) in enumerate(zip(old,new[1:])):
            expected=deepcopy(left)
            if left.get('priority')!=i:
                exact=False;break
            expected['priority']=i+1
            if expected!=right:
                exact=False;break
    return {**effect,'normal_mode0_prepend_verified':bool(exact),
            'old_relative_order_preserved':bool(exact)}
