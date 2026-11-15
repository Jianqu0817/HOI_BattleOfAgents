"""Formal whole ordinary-army leaf-plan execution flags; no movement claim."""
import copy
import native_army_actions as army
from native_army_plans import execution_payload
OPERATION='native_army_plan_execution_v33'
KIND='army.plan.execution.set'
PROPOSALS={KIND:{'group_handle','enabled'}}
FIELDS={KIND:{'expected_date','group_handle','enabled','before'}}
def ready(status):return (isinstance(status,dict) and status.get('operation')==OPERATION and status.get('experimental') is False and all(status.get(k) is True for k in ('ready','abi_ready','live_validated','normal_command_queue','set_all_leaf_plan_execution','requires_unparented_ordinary_army')))
def state(block,tag,date_raw=None,*,operation=OPERATION):
    raw=block['state'];a=army.state(block['army_state'],tag,date_raw)
    if raw.get('ok') is not True or raw.get('operation')!=operation or raw.get('country')!=tag or raw.get('paused') is not True or raw.get('date_raw')!=a['membership']['date_raw']:raise ValueError('formal own plan graph required')
    if len(raw.get('groups',[]))!=len(a['hierarchy']['groups']) or {g['army_handle']for g in raw['groups']}!={g['army_handle']for g in a['hierarchy']['groups']}:raise ValueError('complete plan graph required')
    movement=block['units']
    if movement.get('ok') is not True or len(movement.get('units',[]))!=len(a['membership']['units']) or {int(u['handle'],16)for u in movement['units']}!={int(u['unit_handle'],16)for u in a['membership']['units']}:raise ValueError('complete movement inventory required')
    return {'orders':copy.deepcopy(raw),'army':a,'units':copy.deepcopy(movement)}
def bind(kind,target,block,tag,date_raw):
    if kind!=KIND or set(target)!=PROPOSALS[KIND] or not ready(block.get('capabilities')):raise ValueError('formal plan backend/target invalid')
    current=state(block,tag,date_raw);args={'expected_date':date_raw,**copy.deepcopy(target),'before':current};payload(tag,kind,args,build=True);return args
def payload(tag,kind,args,*,build=False):
    if kind!=KIND or set(args)!=FIELDS[KIND] or args['before']['orders']['date_raw']!=args['expected_date']:raise ValueError('wrong plan fields/date')
    return OPERATION,execution_payload(args['before']['army']['hierarchy'],args['before']['orders'],tag,args['group_handle'],args['enabled'],post=not build)
def baseline(kind,args,current):
    payload(current['orders']['country'],kind,{k:args[k]for k in FIELDS[kind]},build=True)
    if current!=args['before']:raise ValueError('complete plan baseline changed')
def resources(kind,args):return [('army.organization',None),('army.plan',None)]
def effect(kind,args,current,*,before=None,after_clock=False):
    desired=copy.deepcopy(before or args['before'])
    for group in desired['orders']['groups']:
        if group['army_handle']==args['group_handle']:
            for order in group['orders']:order['executing']=args['enabled']
    if after_clock:
        desired['orders']['date_raw']=current['orders']['date_raw']
        for key in ('membership','hierarchy'):desired['army'][key]['date_raw']=current['army'][key]['date_raw']
        # Paths may evolve normally after time; ownership and complete organization remain checked.
        desired['units']=current['units']
    return desired==current
def collections(block,tag,date_raw):return {'native_army_plans':[dict(copy.deepcopy(g),id=g['army_handle'])for g in state(block,tag,date_raw)['orders']['groups']]}
