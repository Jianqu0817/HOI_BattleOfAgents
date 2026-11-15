"""Pure formal ArmyGroup tree binding, wire and full registered-tree effects."""
from __future__ import annotations
import copy
import native_army_actions as membership
from native_army_tree import create_group_payload,membership_payload
OPERATION='native_army_tree_v14'
CREATE='army_group.create'
ASSIGN='army_group.assign'
REMOVE='army_group.remove'
PROPOSALS={CREATE:{'army_handles'},ASSIGN:{'target_group_handle','army_handles'},REMOVE:{'target_group_handle','army_handles'}}
FIELDS={kind:fields|{'expected_date','membership','hierarchy'} for kind,fields in PROPOSALS.items()}

def ready(status):
    return (isinstance(status,dict) and status.get('operation')==OPERATION and status.get('experimental') is False
        and all(status.get(k) is True for k in ('ready','abi_ready','live_validated','normal_command_queue','create_army_group','assign_top_level_armies','remove_child_armies','last_child_auto_deletes_parent')))

def bind(kind,target,block,tag,date_raw):
    if kind not in FIELDS or not ready(block.get('capabilities')):raise ValueError('formal ArmyGroup backend unavailable')
    current=membership.state(block['state'],tag,date_raw)
    args={**copy.deepcopy(current),'expected_date':date_raw,**copy.deepcopy(target)}
    payload(tag,kind,args,build=True)
    return args

def payload(tag,kind,args,*,build=False):
    if kind not in FIELDS or set(args)!=FIELDS[kind]:raise ValueError('wrong ArmyGroup action fields')
    current=membership.state(membership.raw_state(args),tag,args['expected_date'])
    if kind==CREATE:text=create_group_payload(current['hierarchy'],tag,args['army_handles'],post=not build)
    else:text=membership_payload(current['hierarchy'],tag,args['target_group_handle'],args['army_handles'],remove=kind==REMOVE,post=not build)
    return OPERATION,text

def baseline(kind,args,current):
    payload(current['membership']['country'],kind,{k:args[k] for k in FIELDS[kind]},build=True)
    if current!={k:args[k] for k in ('membership','hierarchy')}:raise ValueError('ArmyGroup complete inventory changed')

def resources(kind,args):
    return [('army.organization',None)]

def created_group(args,current):
    before={g['army_handle'] for g in args['hierarchy']['groups']}
    groups=[g for g in current['hierarchy']['groups'] if g['army_handle'] not in before]
    if len(groups)!=1:return None
    group=groups[0]
    if (group.get('kind')!='army_group' or group.get('parent_army_group_handle') is not None or group.get('member_handles')!=[]
            or set(group.get('child_handles',[]))!=set(args['army_handles'])):return None
    return group['army_handle']

def effect(kind,args,current,*,before=None,created_handle=None,after_clock=False):
    expected=copy.deepcopy(before or {k:args[k] for k in ('membership','hierarchy')})
    groups={g['army_handle']:g for g in expected['hierarchy']['groups']}
    if kind==CREATE:
        handle=created_group(args,current)
        if handle is None or (created_handle is not None and handle!=created_handle) or (after_clock and created_handle is None):return False
        actual=next(g for g in current['hierarchy']['groups'] if g['army_handle']==handle)
        theatre=groups[args['army_handles'][0]]['theatre_handle']
        if actual['theatre_handle']!=theatre:return False
        groups[handle]=copy.deepcopy(actual)
        for h in args['army_handles']:groups[h]['parent_army_group_handle']=handle
        for t in expected['hierarchy']['theatres']:
            if t['theatre_handle']==theatre:t['registered_group_handles']=sorted(t['registered_group_handles']+[handle],key=lambda h:int(h,16))
    else:
        handle=args['target_group_handle'];target=groups[handle]
        for h in args['army_handles']:
            groups[h]['parent_army_group_handle']=None if kind==REMOVE else handle
            if kind==REMOVE:target['child_handles'].remove(h)
            else:target['child_handles'].append(h)
        target['child_handles'].sort(key=lambda h:int(h,16))
        if kind==REMOVE and not target['child_handles']:
            groups.pop(handle)
            for t in expected['hierarchy']['theatres']:t['registered_group_handles']=[h for h in t['registered_group_handles'] if h!=handle]
    expected['hierarchy']['groups']=sorted(groups.values(),key=lambda g:int(g['army_handle'],16))
    if after_clock:
        expected['hierarchy']['date_raw']=current['hierarchy']['date_raw']
        expected['membership']['date_raw']=current['membership']['date_raw']
    return current==expected
