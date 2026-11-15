"""Shared dispatcher for independently opted-in, live-validated army slices."""
import copy
import native_commander_actions as commander
import native_army_tree_extension_actions as tree
import native_plan_actions as plans
import native_plan_lifecycle_actions as lifecycle
import native_army_actions as army
import native_offensive_actions as offensive
import native_plan_management_actions as management
import native_plan_chain_assignment_actions as chain_assignment
DOMAINS={
 'commanders':dict(module=commander,flag='native_army_commanders',block='army_commanders_native',operation=commander.OPERATION),
 'tree_extension':dict(module=tree,flag='native_army_tree_extension',block='army_tree_extension_native',operation=tree.OPERATION),
 'plan_execution':dict(module=plans,flag='native_army_plan_execution',block='army_plan_execution_native',operation=plans.OPERATION),
 'plan_management':dict(module=management,flag='native_army_plan_management',block='army_plan_management_native',operation=management.OPERATION),
 'plan_chain_assignment':dict(module=chain_assignment,flag='native_army_plan_chain_assignment',block='army_plan_chain_assignment_native',operation=chain_assignment.OPERATION),
 'offensive':dict(module=offensive,flag='native_army_offensive',block='army_offensive_native',operation=offensive.OPERATION),
 'plan_lifecycle':dict(module=lifecycle,flag='native_army_plan_lifecycle',block='army_plan_lifecycle_native',operation=lifecycle.OPERATION)}
FLAGS=tuple(d['flag']for d in DOMAINS.values());BLOCKS=tuple(d['block']for d in DOMAINS.values())
FIELDS={k:v for d in DOMAINS.values()for k,v in d['module'].FIELDS.items()};PROPOSALS={k:v for d in DOMAINS.values()for k,v in d['module'].PROPOSALS.items()}
QUALIFIED_FIELDS=set(lifecycle.FIELDS)|set(offensive.FIELDS)|set(management.FIELDS)|set(chain_assignment.FIELDS)
RETENTION_FIELDS=set(management.FIELDS)|set(chain_assignment.FIELDS)
def domain(kind):return next(d for d in DOMAINS.values()if kind in d['module'].FIELDS)
def ready(status,kind):return domain(kind)['module'].ready(status)
def state(kind,block,tag,date=None):
    return army.state(block['state'],tag,date) if domain(kind)['module'] is tree else domain(kind)['module'].state(block,tag,date)
def bind(kind,target,block,tag,date):return domain(kind)['module'].bind(kind,target,block,tag,date)
def payload(tag,kind,args,*,build=False):return domain(kind)['module'].payload(tag,kind,{k:args[k]for k in FIELDS[kind]},build=build)
def baseline(kind,args,current):return domain(kind)['module'].baseline(kind,args,current)
def resources(kind,args):return domain(kind)['module'].resources(kind,args)
def build_ready(receipt,kind,args):
    module=domain(kind)['module']
    return module.build_ready(receipt,kind,args) if module is chain_assignment else module.build_ready(receipt,kind)
def receipt_ready(receipt,kind,args,*,posted):
    module=domain(kind)['module']
    return module.receipt_ready(receipt,kind,args,posted=posted) if module is chain_assignment else module.receipt_ready(receipt,kind,posted=posted)
def retention_target(kind,args):return domain(kind)['module'].retention_target(kind,args)
def effect(kind,args,current,*,before=None,after_clock=False,created_handle=None,verified_target=None):
    if kind in RETENTION_FIELDS:
        if after_clock and verified_target!=retention_target(kind,args):return False
        return domain(kind)['module'].effect(kind,args,current,before=before,after_clock=after_clock)
    if kind in offensive.FIELDS:return offensive.effect(kind,args,current,before=before,after_clock=after_clock,created_order_ids=created_handle)
    if kind in lifecycle.FIELDS:return lifecycle.effect(kind,args,current,before=before,after_clock=after_clock,created_order_id=created_handle)
    return domain(kind)['module'].effect(kind,args,current,before=before,after_clock=after_clock)
def collect(kind,call,tag,capabilities=None,units=None):
    d=domain(kind);raw=call(d['operation'],'list '+tag);block={'capabilities':capabilities,'state':raw}
    if d['module'] is tree:
        block['state']={'membership':call('native_army_reassignment_v7','list '+tag),'hierarchy':raw}
    else:
        block['army_state']={'membership':call('native_army_reassignment_v7','list '+tag),'hierarchy':call('native_army_hierarchy_exp_v8','list '+tag)}
        if d['module'] in (plans,lifecycle,offensive,management,chain_assignment):block['units']=units if units is not None else call('native_move','units '+tag)
        if d['module'] is lifecycle:block['fronts']=call('native_army_fronts_read_exp_v26','list '+tag)
        if d['module'] is offensive:block=offensive.qualify_targets(block,tag,lambda wire:call(offensive.OPERATION,wire))
    return block
def collections(d,block,tag,date):
    if d['module'] is tree:return army.collections({'state':block['state']},tag,date)
    return d['module'].collections(block,tag,date)
