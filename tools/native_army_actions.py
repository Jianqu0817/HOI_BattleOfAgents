"""Existing-army membership and registered lifecycle contracts, separate from create4."""
from __future__ import annotations
import copy
import native_organization_actions as create
import native_army_organization as wire

REASSIGN = 'army.reassign'
DETACH = 'army.detach'
DELETE = 'army.delete'
FLAGS = ('native_army_reassignment', 'native_army_hierarchy', 'native_army_lifecycle')
COMMON = {'expected_date', 'membership', 'hierarchy'}
FIELDS = {REASSIGN: COMMON | {'target_army_handle', 'unit_ids'},
          DETACH: COMMON | {'source_army_handle', 'unit_ids'},
          DELETE: COMMON | {'source_army_handle'}}
PROPOSALS = {REASSIGN: {'target_army_handle', 'unit_ids'}, DETACH: {'source_army_handle', 'unit_ids'}, DELETE: {'source_army_handle'}}

def enabled(block, kind):
    flag = FLAGS[0] if kind == REASSIGN else FLAGS[2]
    if not isinstance(block, dict) or block.get('enabled', {}).get(flag) is not True:
        return False
    caps = block.get('capabilities', {})
    status = caps.get(wire.OPERATION_V7, {})
    hierarchy = caps.get(wire.HIERARCHY_OPERATION, {})
    valid = (status.get('operation') == wire.OPERATION_V7 and all(status.get(k) is True for k in
             ('ready', 'abi_ready', 'live_validated', 'normal_command_queue', 'reassign_existing_army_members'))
             and hierarchy.get('operation') == wire.HIERARCHY_OPERATION
             and hierarchy.get('registered_theatres_and_groups') is True and hierarchy.get('read_only') is True)
    if kind != REASSIGN:
        status = caps.get(wire.LIFECYCLE_OPERATION, {})
        valid = valid and status.get('operation') == wire.LIFECYCLE_OPERATION and all(status.get(k) is True for k in
            ('ready', 'abi_ready', 'live_validated', 'normal_command_queue', 'registered_inventory_guards', 'detach_members', 'delete_normal_top_level_army'))
        valid = valid and status.get('experimental') is False
    return valid

def state(raw, tag, date_raw=None):
    if not isinstance(raw, dict): raise ValueError('missing registered army state')
    if raw.get('membership',{}).get('ok') is not True: raise ValueError('membership read did not succeed')
    membership = create.state(raw.get('membership'), tag, date_raw)
    hierarchy = raw.get('hierarchy', {})
    if (hierarchy.get('ok') is not True or hierarchy.get('kind') != 'own_registered_army_hierarchy'
        or hierarchy.get('country') != tag or hierarchy.get('date_raw') != membership['date_raw']
        or hierarchy.get('paused') is not True or hierarchy.get('complete_for_country_registered_groups') is not True
        or hierarchy.get('unit_count') != len(membership['units'])
        or not isinstance(hierarchy.get('groups'), list) or not isinstance(hierarchy.get('theatres'), list)):
        raise ValueError('registered hierarchy does not match paused own membership')
    groups = {g['army_handle']: g for g in hierarchy['groups']}
    units = {u['unit_handle']: u for u in membership['units']}
    if len(groups) != len(hierarchy['groups']) or len(units) != len(membership['units']):
        raise ValueError('duplicate registered army or unit')
    theatres = {t['theatre_handle']: t for t in hierarchy['theatres']}
    if len(theatres) != len(hierarchy['theatres']): raise ValueError('duplicate registered theatre')
    for handle, group in groups.items():
        if create._handle(handle) & 0xffffffff != 53 or group['theatre_handle'] not in theatres:
            raise ValueError('invalid registered group identity/theatre')
        if any(h not in units or units[h].get('army_handle') != handle or units[h]['theatre_handle'] != group['theatre_handle'] for h in group['member_handles']):
            raise ValueError('registered group and division backlinks disagree')
        if len(set(group['member_handles'])) != len(group['member_handles']): raise ValueError('duplicate group members')
    for unit in units.values():
        parent = unit.get('army_handle')
        if unit['theatre_handle'] not in theatres or (parent is not None and (parent not in groups or unit['unit_handle'] not in groups[parent]['member_handles'])):
            raise ValueError('division absent from registered hierarchy')
    for handle, theatre in theatres.items():
        listed = theatre['registered_group_handles']
        if len(listed) != len(set(listed)) or set(listed) != {h for h,g in groups.items() if g['theatre_handle'] == handle}:
            raise ValueError('registered group union disagrees')
    for group in membership['armies']:
        registered = groups.get(group['army_handle'])
        if registered is None or registered['theatre_handle'] != group['theatre_handle'] or set(registered['member_handles']) != set(group['member_handles']):
            raise ValueError('division-derived and registered groups disagree')
    return {'membership': membership, 'hierarchy': hierarchy}

def raw_state(value):
    return {'membership': {'operation': 'native_army_organization_snapshot', 'ok': True, 'snapshot': value['membership']}, 'hierarchy': value['hierarchy']}

def bind(kind, target, block, tag, date_raw):
    if kind not in FIELDS or not enabled(block, kind): raise ValueError('army action is not enabled by its native capability')
    s = state(block.get('state'), tag, date_raw)
    args = {'expected_date': date_raw, **copy.deepcopy(s), **copy.deepcopy(target)}
    payload(tag, kind, args, build=True)
    return args

def payload(tag, kind, args, *, build=False):
    if kind not in FIELDS or not isinstance(args, dict) or set(args) != FIELDS[kind]: raise ValueError('wrong registered army action fields')
    s = state(raw_state(args), tag, args['expected_date'])
    if kind == REASSIGN:
        target = args['target_army_handle']
        group = next((g for g in s['hierarchy']['groups'] if g['army_handle'] == target), None)
        if group is None or group['kind'] != 'army' or group['parent_army_group_handle'] is not None or group['child_handles']:
            raise ValueError('reassignment target must be a normal top-level army')
        selected = set(args['unit_ids'])
        for source in s['hierarchy']['groups']:
            chosen = [h for h in source['member_handles'] if int(h,16) >> 32 in selected]
            if chosen and (source['kind'] != 'army' or source['parent_army_group_handle'] is not None or source['child_handles']):
                raise ValueError('reassignment sources must be normal top-level armies')
            if chosen and len(chosen) == len(source['member_handles']):
                raise ValueError('reassignment currently requires retaining a source member; use explicit detach lifecycle for source removal')
        text = wire.reassign_members_payload(raw_state(s)['membership'], tag, target, args['unit_ids'], post=not build)
        operation = wire.OPERATION_V7
    else:
        text = wire.lifecycle_payload(s['hierarchy'], tag, args['source_army_handle'], args.get('unit_ids') if kind == DETACH else None, post=not build)
        operation = wire.LIFECYCLE_OPERATION
    if len(text.encode('ascii')) + len(operation) + 68 > 65536: raise ValueError('army request exceeds bridge packet size')
    return operation, text

def resources(kind, args):
    ids = args.get('unit_ids')
    if ids is None:
        group = next(g for g in args['hierarchy']['groups'] if g['army_handle'] == args['source_army_handle'])
        ids = [int(h,16) >> 32 for h in group['member_handles']]
    return [('army.organization', None), *(('division.order', uid) for uid in ids)]

def baseline(kind, args, current):
    payload(current['membership']['country'], kind, {k: args[k] for k in FIELDS[kind]}, build=True)
    if current != {k: args[k] for k in ('membership', 'hierarchy')}: raise ValueError('registered army baseline changed')

def effect(kind, args, current, *, before=None, after_clock=False):
    prior = before or {k: args[k] for k in ('membership', 'hierarchy')}
    expected = copy.deepcopy(prior)
    units = {u['unit_id']: u for u in expected['membership']['units']}
    groups = {g['army_handle']: g for g in expected['hierarchy']['groups']}
    if kind == REASSIGN:
        selected = args['unit_ids']; target = args['target_army_handle']
    else:
        source = groups.get(args['source_army_handle'])
        if source is None: return False
        selected = args.get('unit_ids', [int(h,16) >> 32 for h in source['member_handles']]); target = None
    removed = set()
    affected_groups = {target} if target is not None else set()
    for uid in selected:
        if uid not in units: return False
        unit = units[uid]; old = unit.get('army_handle'); handle = unit['unit_handle']
        if old is not None:
            affected_groups.add(old)
            groups[old]['member_handles'].remove(handle)
            if not groups[old]['member_handles']: removed.add(old)
        unit['army_handle'] = target
        if target is not None: groups[target]['member_handles'].append(handle)
    if kind == DELETE: removed.add(args['source_army_handle'])
    affected_groups.update(removed)
    for h in removed:
        groups.pop(h, None)
    for g in groups.values(): g['member_handles'].sort(key=lambda h: int(h,16))
    expected['hierarchy']['groups'] = sorted(groups.values(), key=lambda g: int(g['army_handle'],16))
    for theatre in expected['hierarchy']['theatres']:
        theatre['registered_group_handles'] = [h for h in theatre['registered_group_handles'] if h not in removed]
    expected['membership']['armies'] = [dict(g, member_count=len(groups[g['army_handle']]['member_handles']), member_handles=groups[g['army_handle']]['member_handles'])
        for g in expected['membership']['armies'] if g['army_handle'] in groups and groups[g['army_handle']]['member_handles']]
    if after_clock:
        # The same-hour check above the clock already covers the whole registered inventory.
        # Simulation can remove an unrelated division; retain the selected units and touched groups.
        current_units = {unit['unit_id']: unit for unit in current['membership']['units']}
        current_groups = {group['army_handle']: group for group in current['hierarchy']['groups']}
        unit_fields = ('unit_handle', 'army_handle', 'theatre_handle')
        return (all(uid in current_units and all(current_units[uid][key] == units[uid][key] for key in unit_fields)
                    for uid in selected)
                and all(current_groups.get(handle) == groups.get(handle) for handle in affected_groups))
    return current == expected

def collections(block, tag, date_raw):
    s = state(block.get('state'), tag, date_raw)
    return {'native_registered_army_groups': [dict(copy.deepcopy(g), id=g['army_handle']) for g in s['hierarchy']['groups']],
            'native_registered_army_theatres': [dict(copy.deepcopy(t), id=t['theatre_handle']) for t in s['hierarchy']['theatres']],
            'native_registered_army_units': [dict(copy.deepcopy(u), id=u['unit_id']) for u in s['membership']['units']]}
