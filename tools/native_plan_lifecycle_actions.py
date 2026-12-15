"""Formal bounded full-section NewRoot/type2 Delete, with independent instance evidence."""
import copy
import native_plan_actions as plans
from native_army_plans import new_root_payload,delete_root_payload,_own
OPERATION='native_army_plan_lifecycle_v35'
CREATE='army.plan.front.create'
DELETE='army.plan.front.delete'
PROPOSALS={CREATE:{'group_handle','front_handle','section_id'},DELETE:{'group_handle','order_id'}}
FIELDS={k:v|{'expected_date','before'}for k,v in PROPOSALS.items()}
def ready(status):
    return (
        isinstance(status, dict) and status.get('operation') == OPERATION and status.get('experimental') is False
        and all(status.get(key) is True for key in (
            'ready', 'abi_ready', 'live_validated', 'normal_command_queue', 'create_full_section_front_root',
            'delete_single_stopped_leaf_front_root', 'requires_all_members', 'new_root_requires_no_existing_plans',
            'type2_only', 'full_section_only',
        ))
        and (status.get('requires_unparented_ordinary_army') is True
             or status.get('direct_subordinate_front_lifecycle') is True)
    )
def state(block,tag,date_raw=None):
    value=plans.state(block,tag,date_raw,operation=OPERATION);fronts=_own(block['fronts'],tag,value['orders']['date_raw'])
    if fronts.get('operation')!='native_army_fronts_read_exp_v26' or not isinstance(fronts.get('fronts'),list)or len({f['front_handle']for f in fronts['fronts']})!=len(fronts['fronts']):raise ValueError('complete own front geometry required')
    value['fronts']=copy.deepcopy(fronts);return value

def bind(kind,target,block,tag,date_raw):
    if kind not in FIELDS or set(target)!=PROPOSALS[kind]or not ready(block.get('capabilities')):raise ValueError('formal plan lifecycle backend/target invalid')
    args={'expected_date':date_raw,**copy.deepcopy(target),'before':state(block,tag,date_raw)};payload(tag,kind,args,build=True);return args

def payload(tag,kind,args,*,build=False):
    if kind not in FIELDS or set(args)!=FIELDS[kind]:raise ValueError('wrong plan lifecycle fields')
    before=args['before']
    if before['orders']['operation']!=OPERATION or before['orders']['date_raw']!=args['expected_date']:raise ValueError('frozen plan lifecycle date/operation changed')
    orders = before['orders']
    hierarchy = before['army']['hierarchy']
    direct_subordinate = orders.get('direct_subordinate_front_lifecycle') is True
    if kind == CREATE:
        wire = new_root_payload(hierarchy, orders, before['fronts'], tag, args['group_handle'],
                                args['front_handle'], args['section_id'], post=not build,
                                direct_subordinate=direct_subordinate)
    else:
        wire = delete_root_payload(hierarchy, orders, tag, args['group_handle'], args['order_id'],
                                   post=not build, direct_subordinate=direct_subordinate)
    return OPERATION,wire

def baseline(kind,args,current):
    payload(current['orders']['country'],kind,{k:args[k]for k in FIELDS[kind]},build=True)
    if current!=args['before']:raise ValueError('complete plan lifecycle baseline changed')
def resources(kind,args):return [('army.organization',None),('army.plan',None)]
def created_order(args,current):
    groups=[g for g in current['orders']['groups']if g['army_handle']==args['group_handle']]
    if len(groups)!=1:return None
    g=groups[0]
    if len(g['root_ids_98'])!=1 or g['root_ids_b0']or g['root_ids_c8']or len(g['orders'])!=1:return None
    row=g['orders'][0];ident=row.get('order_id')
    if type(ident)is not int or ident<=0 or g['root_ids_98']!=[ident]:return None
    old_ids={r['order_id']for group in args['before']['orders']['groups']for r in group['orders']}
    if ident in old_ids:return None
    return ident

def effect(kind,args,current,*,before=None,after_clock=False,created_order_id=None):
    expected=copy.deepcopy(before or args['before']);groups={g['army_handle']:g for g in expected['orders']['groups']};target=groups.get(args['group_handle'])
    if target is None:return False
    if kind==CREATE:
        ident=created_order(args,current)
        if ident is None or created_order_id is not None and ident!=created_order_id or after_clock and created_order_id is None:return False
        found=next(g for g in current['orders']['groups']if g['army_handle']==args['group_handle']);row=found['orders'][0]
        army=next(g for g in expected['army']['hierarchy']['groups']if g['army_handle']==args['group_handle'])
        if (row.get('order_type_raw')!=2 or row.get('executing')is not False or row.get('child_order_ids')!=[] or row.get('secondary_child_order_ids')!=[] or row.get('front_handle')!=args['front_handle']or row.get('section_id')!=args['section_id']or row.get('range_from')!=0 or row.get('range_to')!=100000 or sorted(row.get('assigned_unit_handles',[]),key=lambda h:int(h,16))!=sorted(army['member_handles'],key=lambda h:int(h,16))):return False
        target.update(copy.deepcopy(found))
    elif kind==DELETE:
        target.update(root_ids_98=[],root_ids_b0=[],root_ids_c8=[],orders=[])
    else:return False
    if after_clock:
        expected['orders']['date_raw']=current['orders']['date_raw']
        for key in ('membership','hierarchy'):expected['army'][key]['date_raw']=current['army'][key]['date_raw']
        # World geometry and ordinary paths may evolve; exact own order instance/assignment persists.
        expected['fronts']=current['fronts'];expected['units']=current['units']
    return expected==current

def collections(block,tag,date_raw):
    value=state(block,tag,date_raw)
    registered = {group['army_handle']: group for group in value['army']['hierarchy']['groups']}
    own_groups = []
    for group in value['orders']['groups']:
        handle = group['army_handle']
        row = dict(copy.deepcopy(group), id=handle)
        if value['orders'].get('direct_subordinate_front_lifecycle') is True:
            hierarchy = registered[handle]
            row.update(kind=hierarchy['kind'], theatre_handle=hierarchy['theatre_handle'],
                       parent_army_group_handle=hierarchy.get('parent_army_group_handle'))
        own_groups.append(row)
    return {'native_army_plan_lifecycle': own_groups,
            'native_army_fronts': [dict(copy.deepcopy(front), id=front['front_handle'])
                                  for front in value['fronts']['fronts']]}


def receipt_ready(receipt,kind,*,posted):
    return (kind in FIELDS and receipt.get('ok')is True and receipt.get('operation')==OPERATION
        and receipt.get('normal_constructor_verified')is True and receipt.get('probe_snapshot_unchanged')is True
        and receipt.get('can_execute')is True and receipt.get('posted')is posted
        and (kind!=CREATE or receipt.get('gui_eligibility_verified')is True))
def build_ready(receipt,kind):return receipt_ready(receipt,kind,posted=False)
