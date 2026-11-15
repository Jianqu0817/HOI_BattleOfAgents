"""Experimental normal single-offensive-chain assignment / whole-group-plan unassignment41."""
import copy
import native_plan_actions as plans
from native_plan_management_actions import _graph,source_wire
from native_army_organization import _tag
OPERATION='native_army_plan_chain_assignment_exp_v41'
ASSIGN='army.plan.chain.assign'
UNASSIGN='army.plan.group.unassign'
PROPOSALS={ASSIGN:{'group_handle','root_order_id','target_order_id','unit_handles'},UNASSIGN:{'group_handle','root_order_id','unit_handles'}}
FIELDS={kind:fields|{'expected_date','before'}for kind,fields in PROPOSALS.items()}

def available(status):return isinstance(status,dict)and status.get('operation')==OPERATION and status.get('experimental')is True and all(status.get(k)is True for k in ('normal_command_queue','whole_chain_assignment','group_related_plans_unassignment','keeps_army_membership','requires_stopped_unparented_ordinary_single_chain','last_unassign_requires_independent_registration_check'))
def state(block,tag,date=None):
    current=plans.state(block,tag,date,operation=OPERATION)
    if any(type(n.get('execution_activation_date_raw'))is not int for g in current['orders']['groups']for n in g['orders']):raise ValueError('complete own activation dates required')
    return current

def chain(current,group,root):
    g,graph,nodes=_graph(current,group,root,leaf_only=False)
    if len(nodes)!=3 or len(graph['orders'])!=4 or any(n['executing']for n in nodes):raise ValueError('requires stopped ordinary source/arrow/endpoint with auxiliary')
    aux=[n for n in graph['orders']if n['is_auxiliary']]
    if len(aux)!=1 or aux[0]['assigned_unit_handles']:raise ValueError('auxiliary geometry must not have unit assignments')
    return g,graph,nodes

def bind(kind,target,block,tag,date):
    if kind not in FIELDS or set(target)!=PROPOSALS[kind]or not available(block.get('capabilities')):raise ValueError('experimental41 backend/target required')
    args={'expected_date':date,**copy.deepcopy(target),'before':state(block,tag,date)};payload(tag,kind,args,build=True);return args

def payload(tag,kind,args,*,build=False):
    if kind not in FIELDS or set(args)!=FIELDS[kind]:raise ValueError('invalid chain assignment fields')
    current=args['before'];raw=current['orders']
    if raw['operation']!=OPERATION or raw['country']!=tag or raw['date_raw']!=args['expected_date']:raise ValueError('frozen source country/date/backend differs')
    g,graph,nodes=chain(current,args['group_handle'],args['root_order_id']);units=args['unit_handles']
    if not isinstance(units,list)or not units or len(set(units))!=len(units)or not set(units)<=set(g['member_handles']):raise ValueError('explicit distinct own current army subset required')
    assigning=kind==ASSIGN;target=args['target_order_id']if assigning else 0
    if assigning and (type(target)is not int or target not in [n['order_id']for n in nodes]):raise ValueError('target must be actual own source/arrow/endpoint, not auxiliary')
    for n in nodes:
        if any((h in n['assigned_unit_handles'])==assigning for h in units):raise ValueError('selected units must be uniformly absent/present across chain')
    h=current['army']['hierarchy'];wire=' '.join(map(str,['build_chain'if build else'post_chain',args['expected_date'],_tag(tag),h['unit_count'],len(h['groups']),args['group_handle'],args['root_order_id'],target,'assign'if assigning else'unassign',len(units),*units,source_wire(raw)]))
    if len(wire.encode('ascii'))+len(OPERATION)+68>65536:raise ValueError('complete source guard exceeds bridge packet; no truncated guard')
    return OPERATION,wire

def baseline(kind,args,current):
    payload(current['orders']['country'],kind,{k:args[k]for k in FIELDS[kind]},build=True)
    if current!=args['before']:raise ValueError('complete source/organization/unit-path baseline changed')

def effect(kind,args,current):
    if kind not in FIELDS:return False
    expected=copy.deepcopy(args['before']);_,_,nodes=chain(expected,args['group_handle'],args['root_order_id']);selected=set(args['unit_handles'])
    for n in nodes:
        present=set(n['assigned_unit_handles']);n['assigned_unit_handles']=sorted(present|selected if kind==ASSIGN else present-selected,key=lambda h:int(h,16))
    return expected==current

def collect(game,tag,*,request_prefix):return dict(capabilities=game.call(OPERATION,'status',request_id=request_prefix+'.status'),state=game.call(OPERATION,'list '+tag,request_id=request_prefix+'.orders'),army_state=game.registered_army_state(tag,request_id=request_prefix+'.army'),units=game.units(tag,request_id=request_prefix+'.units'))
