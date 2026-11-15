"""Formal opt-in own-hub setting; sealed own countrymap inventory, not supply gain."""
import copy
import hashlib
import json
from pathlib import Path
from army_actions import items, many
from native_supply_motorization import prepare, _bound

OPERATION = 'native_supply_motorization_v2'
KIND = 'supply.motorization.set'
FLAG = 'native_supply_motorization'
BLOCK = 'supply_motorization_native'
PROPOSAL = {'node_key', 'target'}
FIELDS = PROPOSAL | {'expected_date', 'native_state', 'private_evidence'}
SCHEMA = 'iron.supply-motorization-private.v1'
SCOPE = 'played_own_controlled_active_hubs_only'


def state(raw, country, date_raw=None):
    _bound(raw)
    if (raw.get('operation') != OPERATION or raw['country'] != country or raw.get('played') is not True
            or (date_raw is not None and raw['date_raw'] != date_raw) or not isinstance(raw.get('nodes'), list)):
        raise ValueError('own hub frozen identity differs')
    seen = set()
    for node in raw['nodes']:
        prepare(raw, node, 0)
        key = tuple(node['node_key'])
        if key in seen: raise ValueError('duplicate hub key')
        seen.add(key)
    return copy.deepcopy(raw)


def node(raw, key):
    rows = [row for row in raw['nodes'] if row['node_key'] == key]
    if len(rows) != 1: raise ValueError('node is not a unique own active hub')
    return rows[0]


def _saved(parsed, country):
    # logistics_requested establishes that omission means a saved default rather
    # than a parser that never requested the subtree.
    if parsed.get('logistics_requested') is not True:
        raise ValueError('matching save lacks requested complete logistics inventory')
    supply = parsed.get('supply_system_2', {}).get('countries', {}).get(country)
    if not isinstance(supply, dict): raise ValueError('own supply inventory unknown')
    settings = supply.get('settings', {})
    if not isinstance(settings, dict): raise ValueError('invalid supply settings')
    nodes = {}
    for row in many(settings.get('node')):
        if not isinstance(row, dict): raise ValueError('invalid saved node')
        key = items(row.get('id'))
        if len(key) != 2 or any(type(i) is not int for i in key): raise ValueError('incomplete saved node key')
        name = ':'.join(map(str, key))
        if name in nodes: raise ValueError('duplicate saved node')
        nodes[name] = copy.deepcopy(row)
    return dict(settings_present='settings' in supply,
        other_settings={k:copy.deepcopy(v) for k,v in settings.items() if k != 'node'}, nodes=nodes,
        transport={k:copy.deepcopy(supply[k]) for k in ('truck', 'wanted_supply_trucks', 'buffer', 'priority') if k in supply})


def _map(row):
    data = row.get('data', {}) if row else {}
    if not isinstance(data, dict): raise ValueError('invalid saved settings data')
    value = data.get('motorization_level', {})
    if not isinstance(value, dict) or any(not isinstance(k,str) or type(v) is not int or not 0 <= v <= 2 for k,v in value.items()):
        raise ValueError('saved motorization is not a countrymap')
    return value


def project(parsed, raw, country):
    s = state(raw, country)
    saved = _saved(parsed, country)
    for n in s['nodes']:
        levels = _map(saved['nodes'].get(':'.join(map(str,n['node_key']))))
        if n['override_present'] != int(country in levels) or n['motorization'] != levels.get(country,0):
            raise ValueError('matching save/native own node override differs')
    return saved


def write_evidence(parsed, country, date_raw, path, source_save=None):
    value = dict(schema=SCHEMA, country=country, date=parsed['date'], date_raw=date_raw,
                 inventory=_saved(parsed,country))
    if source_save is not None: value['source_save_path'] = str(Path(source_save).resolve())
    content = json.dumps(value, ensure_ascii=False, sort_keys=True).encode('utf-8')
    path = Path(path).resolve(); path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists() and path.read_bytes() != content: raise ValueError('sealed node inventory differs')
    if not path.exists(): path.write_bytes(content)
    return dict(schema=SCHEMA,country=country,date_raw=date_raw,path=str(path),sha256=hashlib.sha256(content).hexdigest())


def read_evidence(ref, country, date_raw):
    if not isinstance(ref,dict) or set(ref) != {'schema','country','date_raw','path','sha256'} or ref['schema'] != SCHEMA or ref['country'] != country or ref['date_raw'] != date_raw:
        raise ValueError('invalid sealed node inventory reference')
    content = Path(ref['path']).read_bytes()
    if hashlib.sha256(content).hexdigest() != ref['sha256']: raise ValueError('sealed node inventory changed')
    value = json.loads(content)
    if value['schema'] != SCHEMA or value['country'] != country or value['date_raw'] != date_raw: raise ValueError('node inventory identity differs')
    return value


def bind(target, block, country, date_raw):
    if set(target) != PROPOSAL: raise ValueError('choose complete node_key and target only')
    s = state(block['state'],country,date_raw)
    n = node(s,target['node_key'])
    intent = prepare(s,n,target['target'])
    if n['motorization'] == intent['target']: raise ValueError('node setting already selected')
    args = dict(copy.deepcopy(target),expected_date=date_raw,native_state=s,private_evidence=copy.deepcopy(block['private_evidence']))
    payload(country,args,build=True)
    return args


def payload(country,args,*,build=False):
    if set(args) != FIELDS: raise ValueError('wrong motorization fields')
    raw = state(args['native_state'],country,args['expected_date'])
    material=read_evidence(args['private_evidence'],country,args['expected_date'])
    project(private_parsed(material),raw,country)
    return OPERATION, prepare(raw,node(raw,args['node_key']),args['target'],post=not build)['payload']


def baseline(args,current):
    if state(current,args['native_state']['country'],args['expected_date']) != args['native_state']:
        raise ValueError('complete own hub native baseline changed')


def retention_target(args):
    return dict(node_key=copy.deepcopy(args['node_key']),override_present=int(args['target'] != 0),
                motorization=args['target'],effective_present=1,effective_motorization=args['target'])


def effect(args,current,*,before=None,after_clock=False,verified_target=None):
    try:
        state(current,args['native_state']['country'])
        selected = node(current,args['node_key'])
        target = retention_target(args)
        if after_clock:
            return verified_target == target and all(selected[k] == v for k,v in target.items())
        if current['date_raw'] != args['expected_date']: return False
        expected = copy.deepcopy(before or args['native_state'])
        node(expected,args['node_key']).update(target)
        return current == expected
    except (KeyError,ValueError,TypeError): return False


def private_parsed(value):
    inv = value['inventory']
    supply = copy.deepcopy(inv['transport'])
    if inv['settings_present']:
        supply['settings'] = dict(copy.deepcopy(inv['other_settings']))
        if inv['nodes']: supply['settings']['node'] = list(copy.deepcopy(inv['nodes']).values())
    return dict(date=value['date'],logistics_requested=True,supply_system_2={'countries':{value['country']:supply}})


def saved_checks(args,parsed):
    country = args['native_state']['country']
    before = read_evidence(args['private_evidence'],country,args['expected_date'])
    current = _saved(parsed,country); old = before['inventory']; name = ':'.join(map(str,args['node_key']))
    original = old['nodes'].get(name); selected = current['nodes'].get(name)
    current_map = _map(selected)
    expected_map = copy.deepcopy(_map(original))
    if args['target'] == 0: expected_map.pop(country,None)
    else: expected_map[country] = args['target']
    def rest(row):
        if row is None: return {}
        value = copy.deepcopy(row); value.pop('id',None); data = value.get('data',{})
        data.pop('motorization_level',None)
        # The engine can retain a default disabled=false node after erasing its
        # last country override. Default wrapper presence has no extra setting.
        if data.get('disabled') is False: data.pop('disabled')
        if not data: value.pop('data',None)
        return value
    other = lambda inv:{k:v for k,v in inv['nodes'].items() if k != name}
    checks = dict(same_date=parsed['date'] == before['date'],own_override_countrymap=current_map == expected_map,
        selected_other_fields=rest(selected) == rest(original),other_nodes=other(current) == other(old),
        other_settings=current['other_settings'] == old['other_settings'])
    return dict(verified=all(checks.values()),checks=checks,actual_supply_effect=None,cost=None,
                national_transport_before=copy.deepcopy(old['transport']),national_transport_after=copy.deepcopy(current['transport']),
                transport_semantics='saved_national_assignment_and_need_not_node_fee')


def collections(block,country,date_raw):
    return [dict(id='node:'+':'.join(map(str,n['node_key'])),**copy.deepcopy(n),country=country,date_raw=date_raw,
                 scope=SCOPE,actual_supply_effect=None,cost=None,vehicles_in_use=None)
            for n in state(block['state'],country,date_raw)['nodes']]
