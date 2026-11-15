"""Experimental normal leaf-front assignment and bounded offensive graph execution39."""
import copy,json
import native_plan_actions as plans
from native_army_organization import _tag,_handle
OPERATION='native_army_plan_management_exp_v39'
ASSIGN='army.plan.assignment.set'
EXECUTE='army.plan.graph.execution.set'
PROPOSALS={ASSIGN:{'group_handle','root_order_id','unit_handles','assigned'},EXECUTE:{'group_handle','root_order_id','enabled'}}
FIELDS={k:v|{'before','expected_date'}for k,v in PROPOSALS.items()}

def available(status):return isinstance(status,dict)and status.get('operation')==OPERATION and status.get('experimental')is True and all(status.get(k)is True for k in ('normal_command_queue','leaf_front_subset_assignment','whole_ordinary_offensive_graph_execution','explicit_selection_not_ui_state'))
def state(block,tag,date=None):return plans.state(block,tag,date,operation=OPERATION)
def _one(rows,key,value):
    matches=[r for r in rows if r[key]==value]
    if len(matches)!=1:raise ValueError('source identity absent or ambiguous')
    return matches[0]
def _graph(current,group_id,root_id,*,leaf_only):
    if type(root_id)is not int or root_id<=0:raise ValueError('positive source root logical ID required')
    g=_one(current['army']['hierarchy']['groups'],'army_handle',group_id);graph=_one(current['orders']['groups'],'army_handle',group_id);p=_one(graph['orders'],'order_id',root_id)
    if g['kind']!='army'or g['parent_army_group_handle']is not None or not g['member_handles']or graph['root_ids_98']!=[root_id]or graph['root_ids_b0']or graph['root_ids_c8']or p['order_type_raw']!=2 or p['is_auxiliary']or p['parent_order_ids']or p['auxiliary_parent_ids']:raise ValueError('requires own unparented ordinary sole source front')
    for n in graph['orders']:
        if n['special']or n['mode_flags']!=[0,0]:raise ValueError('special mode unsupported')
    if len(graph['orders'])==1 and not p['child_order_ids']and not p['secondary_child_order_ids']:return g,graph,[p]
    if leaf_only or len(graph['orders'])!=4 or len(p['child_order_ids'])!=1 or len(p['secondary_child_order_ids'])!=1:raise ValueError('assignment slice requires sole stopped leaf; execution supports real bounded offensive graph')
    arrow=_one(graph['orders'],'order_id',p['child_order_ids'][0]);aux=_one(graph['orders'],'order_id',p['secondary_child_order_ids'][0])
    if len(arrow['child_order_ids'])!=1:raise ValueError('one ordinary offensive endpoint required')
    endpoint=_one(graph['orders'],'order_id',arrow['child_order_ids'][0])
    if (arrow['order_type_raw']!=1 or arrow['is_auxiliary']or endpoint['order_type_raw']!=2 or endpoint['is_auxiliary']or aux['order_type_raw']!=2 or aux['is_auxiliary']is not True or arrow['parent_order_ids']!=[root_id]or endpoint['parent_order_ids']!=[arrow['order_id']]or endpoint['child_order_ids']or aux['auxiliary_parent_ids']!=[root_id]or aux['auxiliary_target_ids']!=[endpoint['order_id']]or endpoint['auxiliary_source_id']!=aux['order_id']or aux['child_order_ids']or aux['parent_order_ids']):raise ValueError('exact existing offensive topology required')
    for n in (arrow,endpoint,aux):
        if n['secondary_child_order_ids']:raise ValueError('extra secondary branch')
    if arrow['auxiliary_parent_ids']or endpoint['auxiliary_parent_ids']:raise ValueError('extra source links')
    return g,graph,[p,arrow,endpoint]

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
    if kind not in FIELDS or set(target)!=PROPOSALS[kind]or not available(block.get('capabilities')):raise ValueError('experimental39 backend/target required')
    args={'expected_date':date,**copy.deepcopy(target),'before':state(block,tag,date)};payload(tag,kind,args,build=True);return args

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
        mode='execute';units=[];wanted=int(args['enabled'])
    h=current['army']['hierarchy'];wire=' '.join(map(str,['post_manage'if not build else'build_manage',args['expected_date'],_tag(tag),h['unit_count'],len(h['groups']),g['army_handle'],mode,args['root_order_id'],wanted,len(units),*units,source_wire(raw)]))
    if len(wire.encode('ascii'))+len(OPERATION)+68>65536:raise ValueError('complete source guard exceeds bridge packet; no truncated guard allowed')
    return OPERATION,wire

def baseline(kind,args,current):
    payload(current['orders']['country'],kind,{k:args[k]for k in FIELDS[kind]},build=True)
    if current!=args['before']:raise ValueError('complete source/organization/units/path changed')
def effect(kind,args,current):
    expected=copy.deepcopy(args['before']);g,graph,nodes=_graph(expected,args['group_handle'],args['root_order_id'],leaf_only=kind==ASSIGN)
    if kind==ASSIGN:
        selected=set(args['unit_handles']);assigned=set(nodes[0]['assigned_unit_handles']);assigned=assigned|selected if args['assigned']else assigned-selected;nodes[0]['assigned_unit_handles']=sorted(assigned,key=lambda h:int(h,16))
    elif kind==EXECUTE:
        for n in nodes:
            n['executing']=args['enabled']
            if args['enabled'] and n['execution_activation_date_raw']==UNSET_ACTIVATION_DATE_RAW:n['execution_activation_date_raw']=args['expected_date']
    else:return False
    return current==expected

def collect(game,tag,*,request_prefix):return dict(capabilities=game.call(OPERATION,'status',request_id=request_prefix+'.status'),state=game.call(OPERATION,'list '+tag,request_id=request_prefix+'.orders'),army_state=game.registered_army_state(tag,request_id=request_prefix+'.army'),units=game.units(tag,request_id=request_prefix+'.units'))
