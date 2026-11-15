"""Formal bounded ArmyGroup delete and cross-parent reassignment contracts."""
from __future__ import annotations
import copy
import native_army_actions as membership
from native_army_tree import delete_group_payload,reparent_group_payload
OPERATION='native_army_tree_extension_v24'
DELETE='army_group.delete'
REPARENT='army_group.reparent'
PROPOSALS={DELETE:{'group_handle'},REPARENT:{'target_group_handle','army_handles'}}
FIELDS={kind:target|{'expected_date','membership','hierarchy'} for kind,target in PROPOSALS.items()}

def ready(status):return (isinstance(status,dict) and status.get('operation')==OPERATION and status.get('experimental') is False
    and all(status.get(k) is True for k in ('ready','abi_ready','live_validated','normal_command_queue','delete_army_group','reparent_child_armies','requires_no_parent_commanders_or_plans')))

def bind(kind,target,block,tag,date_raw):
    if kind not in FIELDS or not ready(block.get('capabilities')):raise ValueError('formal tree-extension backend unavailable')
    args={'expected_date':date_raw,**copy.deepcopy(membership.state(block['state'],tag,date_raw)),**copy.deepcopy(target)}
    payload(tag,kind,args,build=True);return args

def payload(tag,kind,args,*,build=False):
    if kind not in FIELDS or set(args)!=FIELDS[kind]:raise ValueError('wrong tree-extension fields')
    current=membership.state(membership.raw_state(args),tag,args['expected_date'])
    text=delete_group_payload(current['hierarchy'],tag,args['group_handle'],post=not build) if kind==DELETE else reparent_group_payload(current['hierarchy'],tag,args['target_group_handle'],args['army_handles'],post=not build)
    if len(text.encode('ascii'))+len(OPERATION)+68>65536:raise ValueError('tree-extension packet too large')
    return OPERATION,text

def baseline(kind,args,current):
    payload(current['membership']['country'],kind,{k:args[k] for k in FIELDS[kind]},build=True)
    if current!={k:args[k] for k in ('membership','hierarchy')}:raise ValueError('tree-extension baseline changed')

def resources(kind,args):return [('army.organization',None)]

def effect(kind,args,current,*,before=None,after_clock=False):
    desired=copy.deepcopy(before or {k:args[k] for k in ('membership','hierarchy')});groups={g['army_handle']:g for g in desired['hierarchy']['groups']};dropped=set()
    if kind==DELETE:
        source=groups[args['group_handle']]
        for h in source['child_handles']:groups[h]['parent_army_group_handle']=None
        dropped.add(source['army_handle'])
    else:
        changed=set();target=groups[args['target_group_handle']]
        for h in args['army_handles']:
            g=groups[h];old=g['parent_army_group_handle'];changed.add(old);groups[old]['child_handles'].remove(h)
            g['parent_army_group_handle']=target['army_handle'];target['child_handles'].append(h)
        target['child_handles'].sort(key=lambda h:int(h,16))
        dropped={h for h in changed if not groups[h]['child_handles']}
    desired['hierarchy']['groups']=[g for g in desired['hierarchy']['groups'] if g['army_handle'] not in dropped]
    for t in desired['hierarchy']['theatres']:t['registered_group_handles']=[h for h in t['registered_group_handles'] if h not in dropped]
    if after_clock:
        desired['membership']['date_raw']=current['membership']['date_raw'];desired['hierarchy']['date_raw']=current['hierarchy']['date_raw']
    return desired==current
