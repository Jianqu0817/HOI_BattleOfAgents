"""Own ground-base transfer targets; order acceptance and arrival are separate."""
import copy
from native_air_operations import prepare, _handle, _int
from naval_air_actions import air_wings

OPERATION = 'native_air_operations_v6'
KIND = 'air.base.transfer'
PROPOSAL = {'wing_handle', 'target_state_id'}
FIELDS = PROPOSAL | {'expected_date', 'native_state', 'target_base'}


def project(parsed, raw, catalog, country):
    """Filter own known facilities before publishing any native base rows."""
    if catalog.get('ok') is not True or not isinstance(catalog.get('bases'), list):
        raise ValueError('complete normal ground-base catalog required')
    if raw.get('operation') != OPERATION or raw.get('country') != country:
        raise ValueError('explicit air6 own inventory required')
    known = {}
    for key, state in parsed['states'].items():
        if state.get('owner') != country:
            continue
        air = state.get('buildings', {}).get('air_base', {})
        healthy = air.get('healthy_levels')
        if type(healthy) is int and healthy > 0:
            known[int(key)] = healthy
    bases = []
    for row in catalog['bases']:
        sid = row.get('state_id')
        if sid not in known:
            continue
        handle = _handle(row.get('handle'), 'base handle')
        if int(handle, 16) & 0xffffffff != 65 or row.get('kind') != 'ground':
            raise ValueError('known own ground base identity differs')
        bases.append(dict(id=str(sid), state_id=sid, base_handle=handle, owner=country,
                          country=country, date_raw=raw['date_raw'], healthy_levels=known[sid]))
    if len({r['state_id'] for r in bases}) != len(bases):
        raise ValueError('ambiguous own state/base mapping')
    saved = air_wings(parsed, country)
    native = {int(w['handle'], 16) >> 32: w for w in raw['wings']}
    if set(saved) != set(native):
        raise ValueError('matching save/native wing identities differ')
    labels = {}
    for wid, value in saved.items():
        w = native[wid]
        if w.get('aircraft_count') != value['wing']['count'] or int(w['base_handle'], 16) >> 32 != value['base_id']:
            raise ValueError('matching save/native count or current base differs')
        labels[w['handle']] = dict(wing_id=wid, name=value['wing'].get('name'),
            definition=value['definition'], aircraft_count=w['aircraft_count'], base_state=value['base_state'],
            destination_state=value['wing'].get('transferring_to'))
    return bases, labels


def _wing(raw, handle):
    rows = [w for w in raw['wings'] if w['handle'] == handle]
    if len(rows) != 1:
        raise ValueError('selected wing is not uniquely owned')
    return rows[0]


def bind(target, block, country, date_raw):
    if set(target) != PROPOSAL:
        raise ValueError('choose wing_handle and target_state_id only')
    sid = _int(target['target_state_id'], 'target state', 0x7fffffff)
    matches = [b for b in block.get('bases', []) if b['state_id'] == sid]
    if len(matches) != 1:
        raise ValueError('target must be a frozen known own operational ground base')
    args = dict(copy.deepcopy(target), expected_date=date_raw,
                native_state=copy.deepcopy(block['state']), target_base=copy.deepcopy(matches[0]))
    payload(country, args, build=True)
    wing = _wing(args['native_state'], target['wing_handle'])
    if wing['base_handle'] == matches[0]['base_handle'] or wing['destination_handle'] == matches[0]['base_handle']:
        raise ValueError('wing is already at or transferring to this base')
    return args


def payload(country, args, *, build=False):
    if set(args) != FIELDS:
        raise ValueError('wrong transfer fields')
    raw, base = args['native_state'], args['target_base']
    if (raw.get('operation') != OPERATION or raw.get('country') != country or raw.get('paused') is not True
            or raw.get('played') is not True or raw.get('date_raw') != args['expected_date']
            or base.get('owner') != country or base.get('country') != country
            or base.get('date_raw') != args['expected_date'] or base.get('state_id') != args['target_state_id']
            or type(base.get('healthy_levels')) is not int or base['healthy_levels'] < 1):
        raise ValueError('frozen own base/wing country or date differs')
    wing = _wing(raw, args['wing_handle'])
    return OPERATION, prepare(country, args['expected_date'], wing, 'transfer', base['base_handle'], post=not build)['payload']


def baseline(args, current):
    original = args['native_state']
    if (current.get('operation') != OPERATION or current.get('country') != original['country']
            or current.get('date_raw') != args['expected_date']
            or {w['handle'] for w in current['wings']} != {w['handle'] for w in original['wings']}
            or _wing(current, args['wing_handle']) != _wing(original, args['wing_handle'])):
        raise ValueError('transfer source inventory or selected wing changed')


def retention_target(args):
    return dict(wing_handle=args['wing_handle'], target_state_id=args['target_state_id'],
                target_base_handle=args['target_base']['base_handle'])


def status(args, current):
    try:
        wing = _wing(current, args['wing_handle'])
    except (ValueError, KeyError, TypeError):
        return 'not_observed'
    target = args['target_base']['base_handle']
    if wing['base_handle'] == target and wing['destination_handle'] == '0x0':
        return 'arrived'
    if wing['destination_handle'] == target:
        return 'in_transit'
    return 'not_observed'


def effect(args, current, *, before=None, after_clock=False, verified_target=None):
    if current.get('operation') != OPERATION or current.get('country') != args['native_state']['country']:
        return False
    stage = status(args, current)
    if after_clock:
        return verified_target == retention_target(args) and stage in ('in_transit', 'arrived')
    if current.get('date_raw') != args['expected_date'] or stage == 'not_observed':
        return False
    expected = copy.deepcopy(before or args['native_state'])
    wing = _wing(expected, args['wing_handle'])
    if stage == 'arrived':
        wing['base_handle'] = args['target_base']['base_handle']
        wing['destination_handle'] = '0x0'
    else:
        wing['destination_handle'] = args['target_base']['base_handle']
    return current == expected
