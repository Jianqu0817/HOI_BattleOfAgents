"""Own ground-base transfer targets; order acceptance and arrival are separate."""
import copy
from native_air_operations import prepare, _handle, _int
from naval_air_actions import air_wings

OPERATION = 'native_air_operations_v6'
KIND = 'air.base.transfer'
PROPOSAL = {'wing_handle', 'target_state_id'}
FIELDS = PROPOSAL | {'expected_date', 'native_state', 'target_base'}
LOAD_BASIS = 'stock_airbase_capacity_panel'
LOAD_FIELDS = {'state_id', 'base_handle', 'operational', 'capacity_aircraft', 'assigned_aircraft', 'own_inbound_aircraft'}


def own_ground_bases(parsed, catalog, country, date_raw, *, include_damaged=False):
    """Filter own known facilities before publishing any native base rows."""
    if catalog.get('ok') is not True or not isinstance(catalog.get('bases'), list):
        raise ValueError('complete normal ground-base catalog required')
    known = {}
    for key, state in parsed['states'].items():
        if state.get('owner') != country:
            continue
        air = state.get('buildings', {}).get('air_base', {})
        healthy = air.get('healthy_levels')
        level = air.get('level')
        if (type(healthy) is int and healthy >= 0
                and (healthy > 0 or (include_damaged and type(level) is int and level > 0))):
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
                          country=country, date_raw=date_raw, healthy_levels=known[sid]))
    if len({r['state_id'] for r in bases}) != len(bases):
        raise ValueError('ambiguous own state/base mapping')
    return bases


def load_row(row):
    if (not isinstance(row, dict) or set(row) != LOAD_FIELDS
            or type(row["operational"]) is not bool
            or any(type(row[k]) is not int or row[k] < 0 for k in LOAD_FIELDS - {"base_handle", "operational"})
            or row["state_id"] <= 0 or int(_handle(row["base_handle"], "base handle"), 16) & 0xffffffff != 65):
        raise ValueError("invalid original airport load row")
    return row


def load_catalogue(load, raw, country):
    if (not isinstance(load, dict) or load.get("ok") is not True or load.get("operation") != OPERATION
            or load.get("country") != country or load.get("date_raw") != raw["date_raw"]
            or load.get("basis") != LOAD_BASIS or not isinstance(load.get("bases"), list)):
        raise ValueError("airport load does not match the frozen player and date")
    rows, handles = {}, set()
    for entry in load["bases"]:
        row = load_row(entry)
        sid, handle = row["state_id"], row["base_handle"]
        if sid in rows or handle in handles:
            raise ValueError("airport load has ambiguous base identifiers")
        handles.add(handle)
        resident = sum(w["aircraft_count"] for w in raw["wings"] if w["base_handle"] == handle)
        inbound = sum(w["aircraft_count"] for w in raw["wings"]
                      if w["base_handle"] != handle and w["destination_handle"] == handle)
        if row["assigned_aircraft"] < resident or row["own_inbound_aircraft"] != inbound:
            raise ValueError("original airport counts disagree with the own wing roster")
        rows[sid] = row
    return rows


def project(parsed, raw, catalog, country, load=None):
    if raw.get('operation') != OPERATION or raw.get('country') != country:
        raise ValueError('explicit air6 own inventory required')
    bases = own_ground_bases(parsed, catalog, country, raw['date_raw'], include_damaged=load is not None)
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
    if load is not None:
        entries = load_catalogue(load, raw, country)
        for base in bases:
            row = entries.get(base["state_id"])
            base["capacity_source"] = LOAD_BASIS
            if row is None:
                base.update(operational=False, availability="not_controlled", capacity_aircraft=None,
                            assigned_aircraft=None, own_inbound_aircraft=None, free_aircraft=None,
                            over_capacity_aircraft=None)
            else:
                if row["base_handle"] != base["base_handle"]:
                    raise ValueError("normal and native airport identities differ")
                base.update({k: row[k] for k in LOAD_FIELDS - {"state_id", "base_handle"}})
                margin = row["capacity_aircraft"] - row["assigned_aircraft"]
                base.update(free_aircraft=max(0, margin), over_capacity_aircraft=max(0, -margin),
                            availability="available" if row["operational"] else "stock_unavailable")
    return bases, labels


def _wing(raw, handle):
    rows = [w for w in raw['wings'] if w['handle'] == handle]
    if len(rows) != 1:
        raise ValueError('selected wing is not uniquely owned')
    return rows[0]


def _stationary_wing(raw, country, date_raw, wing_id):
    if type(wing_id) is not int or not 0 < wing_id <= 0xffffffff:
        raise ValueError('an exact own wing ID is required')
    if (type(date_raw) is not int or date_raw <= 0 or not isinstance(raw, dict)
            or raw.get('ok') is not True or raw.get('operation') != OPERATION
            or raw.get('country') != country or raw.get('paused') is not True
            or raw.get('played') is not True or type(raw.get('date_raw')) is not int
            or raw['date_raw'] != date_raw
            or not isinstance(raw.get('wings'), list)):
        raise ValueError('a current paused own air6 wing snapshot is required')
    wing_handle = hex((wing_id << 32) | 69)
    wing = _wing(raw, wing_handle)
    destination = _handle(wing.get('destination_handle'), 'transfer destination', zero=True)
    if destination != '0x0':
        raise ValueError('wait for this wing to arrive and capture a new observation')
    base_handle = _handle(wing.get('base_handle'), 'ground base')
    if int(base_handle, 16) & 0xffffffff != 65 or not int(base_handle, 16) >> 32:
        raise ValueError('wing is not based at a typed ground airport')
    if type(wing.get('aircraft_count')) is not int or wing['aircraft_count'] <= 0:
        raise ValueError('a nonempty wing is required for this air order')
    return wing, {'wing_handle': wing_handle, 'base_handle': base_handle}


def _operational(base):
    healthy = base.get('healthy_levels')
    if type(healthy) is not int or healthy < 0:
        return False
    if base.get('capacity_source') == LOAD_BASIS:
        return base.get('operational') is True
    return healthy > 0


def stationary_ground_wing(block, country, date_raw, wing_id):
    """Bind an air order to an arrived wing at a known healthy own ground airport."""
    wing, bound = _stationary_wing(block.get('state'), country, date_raw, wing_id)
    bases = block.get('bases', [])
    matches = [base for base in bases if base.get('base_handle') == bound['base_handle']]
    if len(matches) != 1:
        raise ValueError('wing must be at one known healthy own ground airport')
    base = matches[0]
    state_id = base.get('state_id')
    if (base.get('owner') != country or base.get('country') != country or base.get('date_raw') != date_raw
            or type(state_id) is not int or state_id <= 0 or not _operational(base)
            or sum(row.get('state_id') == state_id for row in bases) != 1):
        raise ValueError('wing must be at one known healthy own ground airport')
    label = block.get('wing_labels', {}).get(bound['wing_handle'])
    if (not isinstance(label, dict) or label.get('wing_id') != wing_id or label.get('base_state') != state_id
            or label.get('aircraft_count') != wing['aircraft_count'] or 'destination_state' not in label
            or label['destination_state'] not in (None, 0)):
        raise ValueError('the matching save does not confirm this landed wing and airport')
    return bound


def verify_stationary_ground_wing(raw, country, date_raw, wing_id, bound):
    """Recheck the sealed wing and airport on a fresh paused native list."""
    _, observed = _stationary_wing(raw, country, date_raw, wing_id)
    if observed != bound:
        raise ValueError('wing or landed airport changed after observation')
    return True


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
            or not _operational(base)):
        raise ValueError('frozen own base/wing country or date differs')
    wing = _wing(raw, args['wing_handle'])
    return OPERATION, prepare(country, args['expected_date'], wing, 'transfer', base['base_handle'], post=not build)['payload']


def forecast(args, *, receipt=None):
    base = args["target_base"]
    if base.get("capacity_source") != LOAD_BASIS:
        return None
    wing = _wing(args["native_state"], args["wing_handle"])
    if receipt is not None:
        base = load_row(receipt["target_airport_load"])
    planned = base["assigned_aircraft"] + base["own_inbound_aircraft"] + wing["aircraft_count"]
    return {"state_id": base["state_id"], "capacity_aircraft": base["capacity_aircraft"],
            "assigned_aircraft": base["assigned_aircraft"], "own_inbound_aircraft": base["own_inbound_aircraft"],
            "selected_wing_aircraft": wing["aircraft_count"], "projected_assigned_aircraft": planned,
            "projected_over_capacity_aircraft": max(0, planned - base["capacity_aircraft"]),
            "capacity_is_advisory": True, "includes_other_countries_future_arrivals": False}


def matches_receipt(args, receipt, *, posted):
    base = args["target_base"]
    if base.get("capacity_source") != LOAD_BASIS:
        return True  # Legacy transfer receipts keep their original generic queue checks.
    try:
        load = load_row(receipt["target_airport_load"])
        return (all(receipt.get(key) is True for key in ("ok", "constructed_verified", "can_execute"))
                and receipt.get("posted") is posted and receipt.get("queue_accepted") is posted
                and receipt.get("scope") == "wing"
                and receipt.get("before") == _wing(args["native_state"], args["wing_handle"])
                and receipt.get("target_base_handle") == base["base_handle"]
                and (load["state_id"], load["base_handle"], load["operational"])
                    == (base["state_id"], base["base_handle"], True))
    except (KeyError, ValueError, TypeError):
        return False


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
