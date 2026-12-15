"""Assign a stopped independent front, or execute an ordinary army’s own front/offensive graph."""
import copy,json
import native_plan_actions as plans
from native_army_organization import _tag,_handle
OPERATION='native_army_plan_management_v40'
ASSIGN='army.plan.assignment.set'
EXECUTE='army.plan.graph.execution.set'
PROPOSALS={ASSIGN:{'group_handle','root_order_id','unit_handles','assigned'},EXECUTE:{'group_handle','root_order_id','enabled'}}
FIELDS={k:v|{'before','expected_date'}for k,v in PROPOSALS.items()}

def ready(status):return isinstance(status,dict)and status.get('operation')==OPERATION and status.get('experimental')is False and all(status.get(k)is True for k in ('ready','abi_ready','live_validated','execution_activation_date_readback','first_activation_date_retained','normal_command_queue','leaf_front_subset_assignment','whole_ordinary_offensive_graph_execution','explicit_selection_not_ui_state'))
def state(block,tag,date=None):
    current=plans.state(block,tag,date,operation=OPERATION)
    if any(type(n.get('execution_activation_date_raw'))is not int for g in current['orders']['groups']for n in g['orders']):raise ValueError('complete plan activation dates required')
    return current
def _one(rows,key,value):
    matches=[r for r in rows if r[key]==value]
    if len(matches)!=1:raise ValueError('source identity absent or ambiguous')
    return matches[0]
def _graph(current,group_id,root_id,*,leaf_only):
    if type(root_id)is not int or root_id<=0:raise ValueError('positive source root logical ID required')
    groups = current['army']['hierarchy']['groups']
    group = _one(groups, 'army_handle', group_id)
    own_graphs = current['orders']['groups']
    graph = _one(own_graphs, 'army_handle', group_id)
    p = _one(graph['orders'], 'order_id', root_id)
    if (group['kind'] != 'army' or group['child_handles'] or not group['member_handles']
        or graph['root_ids_98'] != [root_id] or graph['root_ids_b0'] or graph['root_ids_c8']
        or p['order_type_raw'] != 2 or p['is_auxiliary'] or p['parent_order_ids'] or p['auxiliary_parent_ids']):
        raise ValueError('Requires one primary front belonging to an ordinary army')
    parent_handle = group['parent_army_group_handle']
    if parent_handle is not None:
        if leaf_only:
            raise ValueError('Front assignment still requires an independent army')
        parent = _one(groups, 'army_handle', parent_handle)
        if (parent['kind'] != 'army_group' or parent['parent_army_group_handle'] is not None
            or parent['theatre_handle'] != group['theatre_handle'] or parent['child_handles'].count(group_id) != 1):
            raise ValueError('Execution requires the recorded direct own army-group parent in the same theatre')
        members = set(group['member_handles'])
        for other_graph in own_graphs:
            for order in other_graph['orders']:
                assigned = set(order['assigned_unit_handles'])
                if other_graph is graph:
                    shared = not assigned <= members
                else:
                    shared = bool(assigned & members)
                if shared:
                    raise ValueError('Selected army shares plan assignments with another group')
    for n in graph['orders']:
        if n['special']or n['mode_flags']!=[0,0]:raise ValueError('special mode unsupported')
    if len(graph['orders']) == 1 and not p['child_order_ids'] and not p['secondary_child_order_ids']:
        return group, graph, [p]
    if leaf_only or len(graph['orders'])!=4 or len(p['child_order_ids'])!=1 or len(p['secondary_child_order_ids'])!=1:raise ValueError('assignment slice requires sole stopped leaf; execution supports real bounded offensive graph')
    arrow=_one(graph['orders'],'order_id',p['child_order_ids'][0]);aux=_one(graph['orders'],'order_id',p['secondary_child_order_ids'][0])
    if len(arrow['child_order_ids'])!=1:raise ValueError('one ordinary offensive endpoint required')
    endpoint=_one(graph['orders'],'order_id',arrow['child_order_ids'][0])
    if (arrow['order_type_raw']!=1 or arrow['is_auxiliary']or endpoint['order_type_raw']!=2 or endpoint['is_auxiliary']or aux['order_type_raw']!=2 or aux['is_auxiliary']is not True or arrow['parent_order_ids']!=[root_id]or endpoint['parent_order_ids']!=[arrow['order_id']]or endpoint['child_order_ids']or aux['auxiliary_parent_ids']!=[root_id]or aux['auxiliary_target_ids']!=[endpoint['order_id']]or endpoint['auxiliary_source_id']!=aux['order_id']or aux['child_order_ids']or aux['parent_order_ids']):raise ValueError('exact existing offensive topology required')
    for n in (arrow,endpoint,aux):
        if n['secondary_child_order_ids']:raise ValueError('extra secondary branch')
    if arrow['auxiliary_parent_ids']or endpoint['auxiliary_parent_ids']:raise ValueError('extra source links')
    return group, graph, [p, arrow, endpoint]

TOP=('ok','operation','country','date_raw','paused','source','front_reference_and_range_known','groups')
GROUP=('army_handle','root_ids_98','root_ids_b0','root_ids_c8','orders')
UNSET_ACTIVATION_DATE_RAW=43808760
NODE=('order_id','executing','execution_activation_date_raw','child_order_ids','secondary_child_order_ids','order_type_raw','special','is_auxiliary','mode_flags','auxiliary_source_id','source_province_ids','parent_order_ids','auxiliary_parent_ids','auxiliary_target_ids','front_handle','section_id','range_from','range_to','assigned_unit_handles')
def source_wire(raw):
    """Match the fixed native reader schema, independent of JSON dict key order."""
    out={k:raw[k]for k in TOP};out['groups']=[]
    for group in raw['groups']:
        g={k:group[k]for k in GROUP};g['orders']=[{k:n[k]for k in NODE}for n in group['orders']];out['groups'].append(g)
    return json.dumps(out,separators=(',',':'),ensure_ascii=True)

def bind(kind,target,block,tag,date):
    if kind not in FIELDS or set(target)!=PROPOSALS[kind]or not ready(block.get('capabilities')):raise ValueError('formal40 backend/target required')
    current = state(block, tag, date)
    selected = _one(current['army']['hierarchy']['groups'], 'army_handle', target['group_handle'])
    if (selected['parent_army_group_handle'] is not None
        and kind == EXECUTE and block['capabilities'].get('direct_subordinate_execution') is not True):
        raise ValueError('Loaded plan backend does not support subordinate execution')
    args = {'expected_date': date, **copy.deepcopy(target), 'before': current}
    payload(tag, kind, args, build=True)
    return args

def payload(tag,kind,args,*,build=False):
    if kind not in FIELDS or set(args)!=FIELDS[kind]:raise ValueError('wrong plan management fields')
    current=args['before'];raw=current['orders']
    if raw['operation']!=OPERATION or raw['country']!=tag or raw['date_raw']!=args['expected_date']:raise ValueError('source date/country/backend changed')
    g,graph,nodes=_graph(current,args['group_handle'],args['root_order_id'],leaf_only=kind==ASSIGN)
    if kind==ASSIGN:
        units=args['unit_handles']
        if type(args['assigned'])is not bool or not isinstance(units,list)or not units or len(set(units))!=len(units)or not set(units)<=set(g['member_handles'])or nodes[0]['executing']:raise ValueError('explicit current own subset and stopped source required')
        for h in units:_handle(h,'unit handle')
        present=set(nodes[0]['assigned_unit_handles'])
        if any((h in present)==args['assigned']for h in units):raise ValueError('selected assignment already matches')
        mode='assign'if args['assigned']else'unassign';wanted=0
    else:
        if type(args['enabled'])is not bool or all(n['executing']==args['enabled']for n in nodes):raise ValueError('execution already matches or not boolean')
        mode = 'execute'
        units = []
        wanted = int(args['enabled'])
    parent_guard = []
    if kind == EXECUTE and g['parent_army_group_handle'] is not None:
        mode = 'execute_child'
        parent_guard = [hex(_handle(g['parent_army_group_handle'], 'direct army-group parent'))]
    hierarchy = current['army']['hierarchy']
    wire = ' '.join(map(str, [
        'build_manage' if build else 'post_manage', args['expected_date'], _tag(tag),
        hierarchy['unit_count'], len(hierarchy['groups']), g['army_handle'], mode,
        args['root_order_id'], wanted, len(units), *units, *parent_guard, source_wire(raw),
    ]))
    if len(wire.encode('ascii'))+len(OPERATION)+68>65536:raise ValueError('complete source guard exceeds bridge packet; no truncated guard allowed')
    return OPERATION,wire

def baseline(kind,args,current):
    payload(current['orders']['country'],kind,{k:args[k]for k in FIELDS[kind]},build=True)
    if current!=args['before']:raise ValueError('complete source/organization/units/path changed')
def effect(kind,args,current,*,before=None,after_clock=False):
    if kind not in FIELDS:return False
    expected=copy.deepcopy(before or args['before']);g,graph,nodes=_graph(expected,args['group_handle'],args['root_order_id'],leaf_only=kind==ASSIGN)
    if kind==ASSIGN:
        selected=set(args['unit_handles']);assigned=set(nodes[0]['assigned_unit_handles']);assigned=assigned|selected if args['assigned']else assigned-selected;nodes[0]['assigned_unit_handles']=sorted(assigned,key=lambda h:int(h,16))
    elif kind==EXECUTE:
        for n in nodes:
            n['executing']=args['enabled']
            if args['enabled'] and n['execution_activation_date_raw']==UNSET_ACTIVATION_DATE_RAW:n['execution_activation_date_raw']=args['expected_date']
    else:return False
    if after_clock:
        expected['orders']['date_raw']=current['orders']['date_raw']
        for key in ('membership','hierarchy'):expected['army'][key]['date_raw']=current['army'][key]['date_raw']
        # Same plan instances/assignments/activation dates persist; units/path can evolve normally.
        expected['units']=current['units']
    return current==expected

def collect(game,tag,*,request_prefix):return dict(capabilities=game.call(OPERATION,'status',request_id=request_prefix+'.status'),state=game.call(OPERATION,'list '+tag,request_id=request_prefix+'.orders'),army_state=game.registered_army_state(tag,request_id=request_prefix+'.army'),units=game.units(tag,request_id=request_prefix+'.units'))


def resources(kind,args):
    if kind not in FIELDS:raise ValueError('unknown plan management action')
    return [('army.organization',None),('army.plan',None)]

def receipt_ready(receipt,kind,*,posted):
    return (kind in FIELDS and receipt.get('ok')is True and receipt.get('operation')==OPERATION
        and receipt.get('experimental')is False and receipt.get('constructed_verified')is True
        and receipt.get('normal_gui_selection_verified')is True and receipt.get('can_execute')is True
        and receipt.get('posted')is posted and (not posted or receipt.get('queue_accepted')is True))

def build_ready(receipt,kind):return receipt_ready(receipt,kind,posted=False)

def targets(current, *, direct_subordinate_execution=False):
    """Frozen structural intents, not pre-Can native qualification or an affordability quote."""
    rows=[]
    for graph in current['orders']['groups']:
        if len(graph['root_ids_98'])!=1:continue
        root=graph['root_ids_98'][0];group=graph['army_handle']
        try:g,own,nodes=_graph(current,group,root,leaf_only=False)
        except (ValueError,KeyError,TypeError):continue
        parent_handle = g['parent_army_group_handle']
        if parent_handle is not None and not direct_subordinate_execution:
            continue
        row = dict(id=group+':'+str(root), group_handle=group, root_order_id=root,
            executable_order_ids=[n['order_id'] for n in nodes],
            execution_enabled_choices=[value for value in (False, True) if not all(n['executing'] == value for n in nodes)],
            normal_qualification='native_constructor_and_can_required', assignment_scope='stopped_sole_leaf_only')
        if parent_handle is not None:
            row.update(parent_army_group_handle=parent_handle, assignment_scope='unavailable_for_subordinate_army')
        if parent_handle is None and len(own['orders']) == 1 and nodes[0]['executing'] is False:
            present=set(nodes[0]['assigned_unit_handles']);row['assignment_candidates']=[dict(unit_handle=h,currently_assigned=h in present)for h in g['member_handles']]
        else:row['assignment_candidates']=[]
        rows.append(row)
    return rows

def collections(block,tag,date):
    current=state(block,tag,date)
    # Enforce the complete fixed source schema, including activation dates, before publishing.
    source_wire(current['orders'])
    return {'native_army_plan_management':[dict(copy.deepcopy(g),id=g['army_handle'])for g in current['orders']['groups']],
        'native_army_plan_management_targets': targets(
            current, direct_subordinate_execution=block.get('capabilities', {}).get('direct_subordinate_execution') is True,
        )}

def retention_target(kind,args):
    """Deterministic same-instance target used by clock/audit; creates no IDs."""
    expected=copy.deepcopy(args['before']);g,graph,nodes=_graph(expected,args['group_handle'],args['root_order_id'],leaf_only=kind==ASSIGN)
    if kind==ASSIGN:
        selected=set(args['unit_handles']);present=set(nodes[0]['assigned_unit_handles']);nodes[0]['assigned_unit_handles']=sorted(present|selected if args['assigned']else present-selected,key=lambda h:int(h,16))
    elif kind==EXECUTE:
        for n in nodes:
            n['executing']=args['enabled']
            if args['enabled']and n['execution_activation_date_raw']==UNSET_ACTIVATION_DATE_RAW:n['execution_activation_date_raw']=args['expected_date']
    else:raise ValueError('unknown plan management action')
    return dict(group_handle=g['army_handle'],root_order_id=args['root_order_id'],orders=copy.deepcopy(graph['orders']))
