"""Normal fleet home setting: structure discovery, sealed save and native effects."""
import copy
import hashlib
import json
from pathlib import Path
from native_air_operations import _handle, _int
from native_navy_operations import prepare
from naval_air_actions import fleets, task_forces

OPERATION = 'native_navy_home_v1'
KIND = 'navy.home.set'
PROPOSAL = {'fleet_handle', 'target_province_id'}
FIELDS = PROPOSAL | {'expected_date', 'native_state', 'target_port', 'private_evidence'}


def fleet(raw, handle):
    rows = [f for f in raw['fleets'] if f['handle'] == handle]
    if len(rows) != 1:
        raise ValueError('fleet is not uniquely owned')
    return rows[0]


def project(parsed, raw, world, country):
    """Own controlled structural ports, not a cached fleet-by-port Can matrix."""
    if (not isinstance(parsed.get('provinces'),dict) or not isinstance(world,dict) or not isinstance(world.get('provinces'),dict) or world.get('date_raw') != raw['date_raw']):
        raise ValueError('port discovery requires matching frozen ownership')
    ports = []
    for pid, province in parsed.get('provinces', {}).items():
        if world.get('provinces', {}).get(str(pid), {}).get('controller') != country:
            continue
        healthy = province.get('buildings', {}).get('naval_base', {}).get('healthy_levels')
        if type(healthy) is int and healthy > 0:
            ports.append(dict(id=str(pid), province_id=int(pid), country=country,
                controller=country, date_raw=raw['date_raw'], healthy_levels=healthy,
                qualification='known_controlled_structure_not_fleet_Can'))
    saved = fleets(parsed, country)
    if set(saved) != {int(f['handle'], 16) >> 32 for f in raw['fleets']}:
        raise ValueError('matching save/native fleet identities differ')
    for f in raw['fleets']:
        sf = saved[int(f['handle'], 16) >> 32]
        if sf.get('home_base', 0) != f['home_province'] or set(task_forces(sf)) != {int(t['handle'], 16) >> 32 for t in f['task_forces']}:
            raise ValueError('matching save/native home or membership differs')
    return ports


def write_evidence(parsed, country, date_raw, path, source_save=None):
    own = parsed['countries'][country]
    value = dict(schema='iron.navy-home-private.v1', country=country, date=parsed['date'],
        date_raw=date_raw, fleets=copy.deepcopy(fleets(parsed, country)))
    # Resources are reported only when present, never inferred from two nulls.
    value['resources'] = {k: copy.deepcopy(own[k]) for k in ('production', 'experience_status', 'command_power', 'manpower', 'political_power', 'fuel') if k in own and own[k] is not None}
    if source_save is not None:
        value['source_save_path'] = str(Path(source_save).resolve())
    content = json.dumps(value, sort_keys=True, ensure_ascii=False).encode('utf-8')
    path = Path(path).resolve(); path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_bytes() != content:
        raise ValueError('sealed home evidence already differs')
    if not path.exists(): path.write_bytes(content)
    return dict(schema=value['schema'], country=country, date_raw=date_raw,
        path=str(path), sha256=hashlib.sha256(content).hexdigest())


def read_evidence(ref, country, date_raw):
    if set(ref) != {'schema', 'country', 'date_raw', 'path', 'sha256'} or ref['schema'] != 'iron.navy-home-private.v1' or ref['country'] != country or ref['date_raw'] != date_raw:
        raise ValueError('invalid home evidence reference')
    content = Path(ref['path']).read_bytes()
    if hashlib.sha256(content).hexdigest() != ref['sha256']:
        raise ValueError('sealed home evidence changed')
    value = json.loads(content)
    if value['country'] != country or value['date_raw'] != date_raw or value['schema'] != ref['schema']:
        raise ValueError('home evidence identity differs')
    return value


def bind(target, block, country, date_raw):
    if set(target) != PROPOSAL:
        raise ValueError('choose fleet_handle and target_province_id only')
    _handle(target['fleet_handle'], 'fleet handle')
    pid = _int(target['target_province_id'], 'target province', 0xffffffff)
    ports = [p for p in block.get('ports', []) if p['province_id'] == pid]
    if len(ports) != 1:
        raise ValueError('target must be a frozen known controlled port structure')
    args = dict(copy.deepcopy(target), expected_date=date_raw, native_state=copy.deepcopy(block['state']),
        target_port=copy.deepcopy(ports[0]), private_evidence=copy.deepcopy(block['private_evidence']))
    if fleet(args['native_state'], target['fleet_handle'])['home_province'] == pid:
        raise ValueError('home port already set')
    payload(country, args, build=True)
    return args


def payload(country, args, *, build=False):
    if set(args) != FIELDS:
        raise ValueError('wrong home setting fields')
    raw, port = args['native_state'], args['target_port']
    if (raw.get('operation') != OPERATION or raw.get('country') != country or raw.get('paused') is not True
            or raw.get('played') is not True or raw.get('date_raw') != args['expected_date']
            or port.get('controller') != country or port.get('country') != country
            or port.get('date_raw') != args['expected_date'] or port.get('province_id') != args['target_province_id']
            or type(port.get('healthy_levels')) is not int or port['healthy_levels'] < 1):
        raise ValueError('frozen own port/fleet country or date differs')
    read_evidence(args['private_evidence'], country, args['expected_date'])
    value = prepare(country, args['expected_date'], fleet(raw, args['fleet_handle']), 'home', args['target_province_id'], post=not build, operation=OPERATION)
    return OPERATION, value['payload']


def baseline(args, current):
    before = args['native_state']
    if current.get('operation') != OPERATION or current.get('country') != before['country'] or current.get('date_raw') != args['expected_date'] or current != before:
        raise ValueError('home setting native baseline changed')


def retention_target(args):
    f = fleet(args['native_state'], args['fleet_handle'])
    return dict(fleet_handle=f['handle'], home_province=args['target_province_id'],
        task_force_handles=[t['handle'] for t in f['task_forces']])


def effect(args, current, *, before=None, after_clock=False, verified_target=None):
    if current.get('operation') != OPERATION or current.get('country') != args['native_state']['country']:
        return False
    try: selected = fleet(current, args['fleet_handle'])
    except (ValueError, KeyError): return False
    if after_clock:
        return (verified_target == retention_target(args) and selected['home_province'] == args['target_province_id']
            and [t['handle'] for t in selected['task_forces']] == verified_target['task_force_handles'])
    if current.get('date_raw') != args['expected_date']:
        return False
    expected = copy.deepcopy(before or args['native_state'])
    target = fleet(expected, args['fleet_handle']); target['home_province'] = args['target_province_id']
    for task in target['task_forces']:
        task['accessible_regions_range_raw'] = -100000
    return current == expected


def saved_checks(args, parsed):
    before = read_evidence(args['private_evidence'], args['native_state']['country'], args['expected_date'])
    expected = copy.deepcopy(before['fleets'])
    selected = expected[str(int(args['fleet_handle'], 16) >> 32)]
    selected['home_base'] = args['target_province_id']
    for task in task_forces(selected).values():
        task.setdefault('mission', {})['accessible_regions_range'] = -1
    current = {str(k): v for k, v in fleets(parsed, before['country']).items()}
    own = parsed['countries'][before['country']]
    checks = dict(same_date=parsed['date'] == before['date'],
        complete_fleets_ships_policies_paths_except_normal_cache=current == expected)
    resources = {k: ('unchanged' if own[k] == v else 'changed') if k in own and own[k] is not None else 'unknown'
        for k, v in before['resources'].items()}
    for k in ('political_power', 'fuel'): resources.setdefault(k, 'unknown')
    return dict(verified=all(checks.values()), checks=checks, resource_status=resources,
        cache_semantics='normal_invalidated_minus_one_not_actual_range', arrival_status='unknown')
