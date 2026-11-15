"""Explicit experimental plan commands from complete own native snapshots."""
from __future__ import annotations
from native_army_organization import _tag, _handle
from native_army_tree import tree

ORDERS_OPERATION='native_army_orders_read_exp_v23'
GEOMETRY_OPERATION='native_army_plan_geometry_exp_v27'
FRONTS_OPERATION='native_army_fronts_read_exp_v26'
EXECUTION_OPERATION='native_army_plan_execution_exp_v25'
ROOT_PROBE_OPERATION='native_army_root_probe_exp_v28'
ROOT_OPERATION='native_army_root_exp_v29'
DELETE_OPERATION='native_army_root_delete_exp_v30'
LIFECYCLE_OPERATION_V35='native_army_plan_lifecycle_v35'
LEAF_DELETE_OPERATION='native_army_leaf_delete_exp_v31'

def _own(reply,country,date=None):
    if (not isinstance(reply,dict) or reply.get('ok') is not True or reply.get('country')!=_tag(country)
        or reply.get('paused') is not True or type(reply.get('date_raw')) is not int or reply['date_raw']<=0
        or date is not None and reply['date_raw']!=date):raise ValueError('requires same-date paused own native snapshot')
    return reply

def _row(rows,key,value):
    found=[r for r in rows if r.get(key)==value]
    if len(found)!=1:raise ValueError('native object missing or ambiguous')
    return found[0]

def _group(hierarchy,orders,country,army_handle):
    h=tree(hierarchy,country);o=_own(orders,country,h['date_raw'])
    group=_row(h['groups'],'army_handle',army_handle);plan=_row(o['groups'],'army_handle',army_handle)
    if group.get('kind')!='army' or group.get('parent_army_group_handle') is not None:raise ValueError('requires unparented ordinary army')
    if len(o['groups'])!=len(h['groups']) or {r['army_handle'] for r in o['groups']}!={r['army_handle'] for r in h['groups']}:raise ValueError('complete registered order graph differs')
    return h,group,plan

def _members(group):
    values=group.get('member_handles')
    if not isinstance(values,list) or not values or len(set(values))!=len(values):raise ValueError('requires all distinct army members')
    return [hex(n) for n in sorted(_handle(v,'member_handle') for v in values)]

def _packet(words):
    text=' '.join(map(str,words))
    if len(text.encode('ascii'))+len(ROOT_PROBE_OPERATION)+68>65536:raise ValueError('bridge packet too large')
    return text

def execution_payload(hierarchy,orders,country,army_handle,enabled,*,post=False):
    if type(enabled) is not bool or type(post) is not bool:raise ValueError('enabled/post must be boolean')
    h,group,plan=_group(hierarchy,orders,country,army_handle)
    ids=set(plan['root_ids_98']+plan['root_ids_b0']+plan['root_ids_c8']);rows=plan['orders']
    if not rows or ids!={r['order_id'] for r in rows} or len(rows)!=len(ids):raise ValueError('requires complete direct leaf plans')
    for row in rows:
        if row.get('child_order_ids')!=[] or row.get('secondary_child_order_ids')!=[] or type(row.get('executing')) is not bool:raise ValueError('requires known leaf execution flags')
    if all(r['executing']==enabled for r in rows):raise ValueError('execution already matches')
    flags=[v for r in sorted(rows,key=lambda r:r['order_id']) for v in (r['order_id'],int(r['executing']))]
    return _packet([('post_' if post else 'build_')+'set_plan_execution',h['date_raw'],_tag(country),h['unit_count'],len(h['groups']),hex(_handle(army_handle,'army_handle')),len(rows),*flags,int(enabled)])

def new_root_payload(hierarchy,orders,fronts,country,army_handle,front_handle,section_id,*,range_from=0,range_to=100000,post=False,probe=False):
    if type(post) is not bool or type(probe) is not bool or post and probe:raise ValueError('probe has no Post')
    if type(section_id) is not int or type(range_from) is not int or type(range_to) is not int or not 0<=range_from<range_to<=100000:raise ValueError('invalid section or normalized range')
    h,group,plan=_group(hierarchy,orders,country,army_handle)
    if any(plan[k] for k in ('root_ids_98','root_ids_b0','root_ids_c8','orders')):raise ValueError('new root must not replace existing plans')
    f=_own(fronts,country,h['date_raw']);front=_row(f['fronts'],'front_handle',front_handle)
    if front.get('theatre_handle')!=group['theatre_handle']:raise ValueError('front must be in army own theatre')
    section=_row(front['sections'],'section_id',section_id);provinces=section.get('province_ids')
    if not isinstance(provinces,list) or not provinces or any(type(v) is not int or v<=0 for v in provinces):raise ValueError('requires complete ordered section province ids')
    members=_members(group)
    return _packet(['probe_new_root' if probe else ('post_' if post else 'build_')+'new_root',h['date_raw'],_tag(country),h['unit_count'],len(h['groups']),hex(_handle(army_handle,'army_handle')),hex(_handle(front_handle,'front_handle')),section_id,range_from,range_to,len(members),*members,len(provinces),*provinces])

def _delete_payload(hierarchy,orders,country,army_handle,order_id,*,post=False,allow_type5=False):
    if type(post) is not bool or type(order_id) is not int or order_id<=0:raise ValueError('invalid delete selector')
    h,group,plan=_group(hierarchy,orders,country,army_handle)
    if plan['root_ids_98']!=[order_id] or plan['root_ids_b0'] or plan['root_ids_c8'] or len(plan['orders'])!=1:raise ValueError('requires one direct root only')
    row=_row(plan['orders'],'order_id',order_id)
    if row.get('order_type_raw') not in ({2,5} if allow_type5 else {2}) or row.get('executing') is not False or row.get('child_order_ids')!=[] or row.get('secondary_child_order_ids')!=[]:raise ValueError('requires stopped leaf front root')
    members=_members(group)
    if sorted(row.get('assigned_unit_handles',[]),key=lambda v:_handle(v,'assigned'))!=members:raise ValueError('requires all army members assigned to this root')
    front=0 if row['front_handle']=='0x0' and allow_type5 and row['order_type_raw']==5 else _handle(row['front_handle'],'front_handle')
    return _packet([('post_' if post else 'build_')+('delete_leaf_root' if allow_type5 else 'delete_root'),h['date_raw'],_tag(country),h['unit_count'],len(h['groups']),hex(_handle(army_handle,'army_handle')),order_id,*([row['order_type_raw']] if allow_type5 else []),hex(front),row['section_id'],row['range_from'],row['range_to'],len(members),*members])

def delete_root_payload(hierarchy,orders,country,army_handle,order_id,*,post=False):
    return _delete_payload(hierarchy,orders,country,army_handle,order_id,post=post)

def delete_leaf_root_payload(hierarchy,orders,country,army_handle,order_id,*,post=False):
    return _delete_payload(hierarchy,orders,country,army_handle,order_id,post=post,allow_type5=True)
