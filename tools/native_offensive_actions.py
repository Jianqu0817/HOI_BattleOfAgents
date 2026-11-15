"""Formal bounded ordinary offensive Create/Delete with exact three-instance effects."""
import copy
import native_plan_actions as plans
from native_army_organization import _handle,_tag
OPERATION='native_army_offensive_v38'
CREATE='army.plan.offensive.create'
DELETE='army.plan.offensive.delete'
PROPOSALS={CREATE:{'group_handle','parent_order_id','province_ids'},DELETE:{'group_handle','parent_order_id','auxiliary_order_id'}}
FIELDS={k:v|{'expected_date','before'}for k,v in PROPOSALS.items()}
def ready(status):return (isinstance(status,dict)and status.get('operation')==OPERATION and status.get('experimental')is False and all(status.get(k)is True for k in ('ready','abi_ready','live_validated','normal_command_queue','ordinary_offensive_create_delete','one_adjacent_land_target','normal_geometry_segment_gate','own_gameplay_source_graph','display_geometry_cache_excluded')))
def state(block,tag,date=None):return plans.state(block,tag,date,operation=OPERATION)
def _row(rows,key,value):
    found=[r for r in rows if r.get(key)==value]
    if len(found)!=1:raise ValueError('source object absent or ambiguous')
    return found[0]
def _parent(current,group_id,parent_id):
    if type(parent_id)is not int or parent_id<=0:raise ValueError('positive parent order ID required')
    h=current['army']['hierarchy'];g=_row(h['groups'],'army_handle',group_id);orders=_row(current['orders']['groups'],'army_handle',group_id);p=_row(orders['orders'],'order_id',parent_id)
    if (g['kind']!='army'or g['parent_army_group_handle']is not None or not g['member_handles']or orders['root_ids_98']!=[parent_id]or orders['root_ids_b0']or orders['root_ids_c8']or p['order_type_raw']!=2 or p['executing']is not False or p['special']is not False or p['is_auxiliary']is not False or p['mode_flags']!=[0,0]or p['parent_order_ids']!=[]or sorted(p['assigned_unit_handles'],key=lambda x:int(x,16))!=sorted(g['member_handles'],key=lambda x:int(x,16))):raise ValueError('requires own stopped ordinary source front and all army members')
    _handle(p['front_handle'],'front_handle');return g,orders,p

def targets_payload(current,tag,group_id,parent_id):
    _parent(current,group_id,parent_id);return f"targets {current['orders']['date_raw']} {_tag(tag)} {group_id} {parent_id}"

def _shape(current,group_id,parent_id,aux_id):
    g,graph,p=_parent(current,group_id,parent_id);aux=_row(graph['orders'],'order_id',aux_id)
    if type(aux_id)is not int or aux_id<=0 or aux['order_type_raw']!=2 or aux['is_auxiliary']is not True or aux['auxiliary_parent_ids']!=[parent_id]or len(aux['auxiliary_target_ids'])!=1:raise ValueError('exact new ordinary auxiliary instance required')
    endpoint=_row(graph['orders'],'order_id',aux['auxiliary_target_ids'][0])
    if len(endpoint['parent_order_ids'])!=1:raise ValueError('ambiguous new endpoint parent')
    arrow=_row(graph['orders'],'order_id',endpoint['parent_order_ids'][0])
    if (len(graph['orders'])!=4 or p['child_order_ids']!=[arrow['order_id']]or p['secondary_child_order_ids']!=[aux_id]or arrow['order_type_raw']!=1 or arrow['parent_order_ids']!=[parent_id]or arrow['child_order_ids']!=[endpoint['order_id']]or endpoint['order_type_raw']!=2 or endpoint['child_order_ids']!=[]or endpoint['auxiliary_source_id']!=aux_id or len(aux['source_province_ids'])!=1 or endpoint['source_province_ids']!=aux['source_province_ids']or aux['assigned_unit_handles']!=[]):raise ValueError('complete new offensive graph changed')
    members=sorted(g['member_handles'],key=lambda x:int(x,16))
    for row in (aux,arrow,endpoint):
        if row['executing']is not False or row['special']is not False or row['mode_flags']!=[0,0]or row['front_handle']!='0x0'or row['secondary_child_order_ids']!=[]:raise ValueError('requires stopped ordinary children, no extra branches')
    if aux['parent_order_ids']or aux['child_order_ids']or arrow['is_auxiliary']or endpoint['is_auxiliary']or arrow['auxiliary_parent_ids']or endpoint['auxiliary_parent_ids']or arrow['auxiliary_target_ids']or endpoint['auxiliary_target_ids']:raise ValueError('extra child relationships')
    for row in (arrow,endpoint):
        if sorted(row['assigned_unit_handles'],key=lambda x:int(x,16))!=members:raise ValueError('complete child assignments changed')
    if not arrow['source_province_ids']or any(type(v)is not int or v<=0 for v in arrow['source_province_ids']):raise ValueError('ordinary arrow source geometry invalid')
    return g,graph,p,aux,arrow,endpoint

def bind(kind,target,block,tag,date,*,targets=None):
    if kind not in FIELDS or set(target)!=PROPOSALS[kind]or not ready(block.get('capabilities')):raise ValueError('formal offensive backend/target invalid')
    current=state(block,tag,date);g,graph,p=_parent(current,target['group_handle'],target['parent_order_id'])
    if kind==CREATE:
        if targets is None:
            matches=[r for r in block.get('targets',[]) if r.get('army_handle')==target['group_handle'] and r.get('parent_order_id')==target['parent_order_id']]
            if len(matches)==1:targets=matches[0]
        ids=target['province_ids']
        if not isinstance(ids,list)or len(ids)!=1 or type(ids[0])is not int or ids[0]<=0 or len(graph['orders'])!=1 or p['child_order_ids']or p['secondary_child_order_ids']:raise ValueError('bounded create requires leaf source and one target')
        if not isinstance(targets,dict)or targets.get('ok')is not True or targets.get('operation')!=OPERATION or targets.get('country')!=tag or targets.get('date_raw')!=date or targets.get('army_handle')!=g['army_handle']or targets.get('parent_order_id')!=p['order_id']or not any(r.get('province_ids')==ids and r.get('normal_segment_count')==1 for r in targets.get('targets',[])):raise ValueError('target lacks same-date normal geometry qualification')
    else:_shape(current,g['army_handle'],p['order_id'],target['auxiliary_order_id'])
    args={'expected_date':date,**copy.deepcopy(target),'before':current};payload(tag,kind,args,build=True);return args

def payload(tag,kind,args,*,build=False):
    if kind not in FIELDS or set(args)!=FIELDS[kind]or args['before']['orders']['operation']!=OPERATION or args['before']['orders']['date_raw']!=args['expected_date']:raise ValueError('offensive frozen fields/date changed')
    current=args['before'];g,graph,p=_parent(current,args['group_handle'],args['parent_order_id']);tail=[]
    if kind==CREATE:
        if len(graph['orders'])!=1 or p['child_order_ids']or p['secondary_child_order_ids']:raise ValueError('existing child graph must not be overwritten')
        ids=args['province_ids']
    else:
        g,graph,p,aux,arrow,endpoint=_shape(current,g['army_handle'],p['order_id'],args['auxiliary_order_id']);ids=aux['source_province_ids'];tail=[aux['order_id'],arrow['order_id'],endpoint['order_id']]
    if not isinstance(ids,list)or len(ids)!=1 or type(ids[0])is not int or ids[0]<=0:raise ValueError('bounded one province target required')
    h=current['army']['hierarchy'];members=sorted(g['member_handles'],key=lambda x:int(x,16))
    wire=' '.join(map(str,[('build_'if build else'post_')+('offensive'if kind==CREATE else'delete_offensive'),args['expected_date'],_tag(tag),h['unit_count'],len(h['groups']),g['army_handle'],p['order_id'],p['front_handle'],p['section_id'],p['range_from'],p['range_to'],len(members),*members,1,*ids,*tail]))
    if len(wire.encode('ascii'))+len(OPERATION)+68>65536:raise ValueError('bridge packet too large')
    return OPERATION,wire

def baseline(kind,args,current):
    payload(current['orders']['country'],kind,{k:args[k]for k in FIELDS[kind]},build=True)
    if current!=args['before']:raise ValueError('offensive gameplay-source baseline changed')

def created_graph(args,current):
    try:
        p=_row(_row(current['orders']['groups'],'army_handle',args['group_handle'])['orders'],'order_id',args['parent_order_id'])
        if len(p['secondary_child_order_ids'])!=1:return None
        g,graph,parent,aux,arrow,endpoint=_shape(current,args['group_handle'],args['parent_order_id'],p['secondary_child_order_ids'][0])
    except (KeyError,ValueError,TypeError):return None
    before_ids={r['order_id']for row in args['before']['orders']['groups']for r in row['orders']}
    values={'auxiliary_order_id':aux['order_id'],'arrow_order_id':arrow['order_id'],'endpoint_order_id':endpoint['order_id']}
    if any(v in before_ids for v in values.values())or aux['source_province_ids']!=args['province_ids']:return None
    return values

def instance_ids(kind,args,current):
    if kind==CREATE:return created_graph(args,current)
    if kind!=DELETE:return None
    try:
        _,_,_,aux,arrow,endpoint=_shape(args['before'],args['group_handle'],args['parent_order_id'],args['auxiliary_order_id'])
        return dict(auxiliary_order_id=aux['order_id'],arrow_order_id=arrow['order_id'],endpoint_order_id=endpoint['order_id'])
    except (ValueError,KeyError,TypeError):return None

def effect(kind,args,current,*,before=None,after_clock=False,created_order_ids=None):
    if kind not in FIELDS:return False
    expected=copy.deepcopy(before or args['before']);target=_row(expected['orders']['groups'],'army_handle',args['group_handle']);parent=_row(target['orders'],'order_id',args['parent_order_id'])
    if kind==CREATE:
        created=created_graph(args,current)
        if created is None or created_order_ids is not None and created!=created_order_ids or after_clock and created_order_ids is None:return False
        found=_row(current['orders']['groups'],'army_handle',args['group_handle']);new_ids=set(created.values());parent['child_order_ids']=[created['arrow_order_id']];parent['secondary_child_order_ids']=[created['auxiliary_order_id']]
        target['orders'].extend(copy.deepcopy(r)for r in found['orders']if r['order_id']in new_ids);target['orders'].sort(key=lambda r:r['order_id'])
    else:
        if created_order_ids is not None and created_order_ids!=instance_ids(kind,args,current):return False
        _,_,_,aux,arrow,endpoint=_shape(expected,args['group_handle'],args['parent_order_id'],args['auxiliary_order_id']);removed={aux['order_id'],arrow['order_id'],endpoint['order_id']};parent['child_order_ids']=[];parent['secondary_child_order_ids']=[];target['orders']=[r for r in target['orders']if r['order_id']not in removed]
    if after_clock:
        expected['orders']['date_raw']=current['orders']['date_raw']
        for key in ('membership','hierarchy'):expected['army'][key]['date_raw']=current['army'][key]['date_raw']
        # Paths evolve with time; exact graph identity/geometry/assignments and organization persist.
        expected['units']=current['units']
    return expected==current


def resources(kind,args):
    if kind not in FIELDS:raise ValueError('unknown offensive action')
    return [('army.organization',None),('army.plan',None)]

def receipt_ready(receipt,kind,*,posted):
    return (kind in FIELDS and receipt.get('ok')is True and receipt.get('operation')==OPERATION
        and receipt.get('constructed_verified')is True and receipt.get('can_execute')is True
        and receipt.get('posted')is posted and (not posted or receipt.get('queue_accepted')is True))

def build_ready(receipt,kind):return receipt_ready(receipt,kind,posted=False)

def collections(block,tag,date):
    current=state(block,tag,date)
    targets=block.get('targets',[])
    seen=set()
    for reply in targets:
        if (reply.get('ok')is not True or reply.get('operation')!=OPERATION or reply.get('country')!=tag
            or reply.get('date_raw')!=date):raise ValueError('offensive targets source/date invalid')
        g,graph,parent=_parent(current,reply['army_handle'],reply['parent_order_id'])
        key=(g['army_handle'],parent['order_id'])
        if key in seen or len(graph['orders'])!=1 or parent['child_order_ids']or parent['secondary_child_order_ids']:raise ValueError('offensive target source not unique leaf')
        seen.add(key)
        choices=reply.get('targets')
        if not isinstance(choices,list)or any(not isinstance(r,dict)or r.get('normal_segment_count')!=1 or not isinstance(r.get('province_ids'),list)or len(r['province_ids'])!=1 or type(r['province_ids'][0])is not int or r['province_ids'][0]<=0 for r in choices):raise ValueError('offensive target geometry invalid')
    return {'native_army_offensive':[dict(copy.deepcopy(g),id=g['army_handle'])for g in current['orders']['groups']],
        'native_army_offensive_targets':[dict(copy.deepcopy(r),id=r['army_handle']+':'+str(r['parent_order_id']))for r in targets]}

def collect(game,tag,*,request_prefix):
    block={'capabilities':game.call(OPERATION,'status',request_id=request_prefix+'.status'),'state':game.call(OPERATION,'list '+tag,request_id=request_prefix+'.orders'),'army_state':game.registered_army_state(tag,request_id=request_prefix+'.army'),'units':game.units(tag,request_id=request_prefix+'.units'),'targets':[]}
    return qualify_targets(block,tag,lambda wire:game.call(OPERATION,wire,request_id=request_prefix+'.targets.'+wire.split()[3]))

def qualify_targets(block,tag,call):
    """Attach fresh qualification replies; call receives only an op38 payload."""
    block=copy.deepcopy(block);block['targets']=[];current=state(block,tag)
    for graph in current['orders']['groups']:
        if len(graph['orders'])!=1 or len(graph['root_ids_98'])!=1:continue
        ident=graph['root_ids_98'][0]
        try:
            _,_,parent=_parent(current,graph['army_handle'],ident)
            if parent['child_order_ids']or parent['secondary_child_order_ids']:continue
        except ValueError:continue
        reply=call(targets_payload(current,tag,graph['army_handle'],ident))
        if reply.get('ok')is not True:raise ValueError('normal offensive target qualification failed: '+str(reply))
        block['targets'].append(reply)
    collections(block,tag,current['orders']['date_raw'])
    return block
