"""Explicit experimental ArmyGroup creation from a complete native registered tree."""
from __future__ import annotations
from native_army_organization import _tag, _handle, _positive_int, _request_id

OPERATION = 'native_army_tree_exp_v12'
OPERATION_V14 = 'native_army_tree_v14'

def tree(reply, country):
    if (not isinstance(reply,dict) or reply.get('ok') is not True or reply.get('country') != _tag(country)
            or reply.get('kind') != 'own_registered_army_hierarchy' or reply.get('paused') is not True
            or reply.get('complete_for_country_registered_groups') is not True
            or type(reply.get('date_raw')) is not int or reply['date_raw'] <= 0
            or type(reply.get('unit_count')) is not int or reply['unit_count'] < 0
            or not isinstance(reply.get('groups'),list) or not isinstance(reply.get('theatres'),list)):
        raise ValueError('requires complete paused own registered hierarchy')
    groups={g['army_handle']:g for g in reply['groups']}
    if len(groups)!=len(reply['groups']):raise ValueError('duplicate registered group handles')
    return reply

def create_group_payload(reply,country,army_handles,*,post=False):
    country=_tag(country);s=tree(reply,country)
    if type(post) is not bool:raise ValueError('post must be boolean')
    if not isinstance(army_handles,list) or not army_handles or len(set(army_handles))!=len(army_handles):
        raise ValueError('select distinct normal army handles')
    groups={g['army_handle']:g for g in s['groups']};selected=[];theatres=set()
    for handle in army_handles:
        parsed=_handle(handle,'army_handle')
        if parsed&0xffffffff!=53:raise ValueError('army handle has wrong native type')
        g=groups.get(handle)
        if not g or g.get('kind')!='army' or g.get('parent_army_group_handle') is not None or g.get('child_handles')!=[]:
            raise ValueError('select current normal top-level armies only')
        members=g.get('member_handles')
        if not isinstance(members,list) or len(members)!=len(set(members)):raise ValueError('invalid full member inventory')
        members=sorted((_handle(h,'member_handle') for h in members))
        theatre=_handle(g.get('theatre_handle'),'theatre_handle')
        if theatre&0xffffffff!=67:raise ValueError('wrong native theatre type')
        theatres.add(theatre);selected.extend((f'0x{parsed:x}',str(len(members)),*[f'0x{h:x}' for h in members]))
    if len(theatres)!=1:raise ValueError('selected armies must share one theatre')
    theatre=next(iter(theatres))
    if theatre not in {_handle(t['theatre_handle'],'theatre_handle') for t in s['theatres']}:raise ValueError('theatre absent from registry')
    text=' '.join(['post_create_army_group' if post else 'build_create_army_group',str(s['date_raw']),country,
         str(s['unit_count']),str(len(s['groups'])),hex(theatre),str(len(army_handles)),*selected])
    if len(text.encode('ascii'))+len(OPERATION)+68>65536:raise ValueError('request exceeds bridge packet size')
    return text

def create_army_group(game,country,army_handles,*,request_id,construct_only=True,operation=OPERATION):
    country=_tag(country);request_id=_request_id(request_id,max_length=52)
    if type(construct_only) is not bool:raise ValueError('construct_only must be boolean')
    if operation not in {OPERATION,OPERATION_V14}:raise ValueError('unsupported tree creation operation')
    reply=game.call(operation,'list '+country,request_id=request_id+'.list')
    payload=create_group_payload(reply,country,army_handles,post=not construct_only)
    return game.call(operation,payload,request_id=request_id+('.build' if construct_only else '.post'))

MEMBERS_OPERATION = 'native_army_tree_members_exp_v13'

def membership_payload(reply,country,target_group_handle,army_handles,*,remove=False,post=False):
    country=_tag(country);s=tree(reply,country)
    if type(remove) is not bool or type(post) is not bool:raise ValueError('remove/post must be boolean')
    groups={g['army_handle']:g for g in s['groups']};target=groups.get(target_group_handle)
    if not target or target.get('kind')!='army_group' or target.get('parent_army_group_handle') is not None or target.get('member_handles')!=[]:
        raise ValueError('target must be a current top-level ArmyGroup')
    if not isinstance(army_handles,list) or not army_handles or len(set(army_handles))!=len(army_handles):raise ValueError('select distinct army handles')
    children=sorted(_handle(h,'child_handle') for h in target['child_handles'])
    selected=[]
    for h in army_handles:
        parsed=_handle(h,'army_handle');g=groups.get(h)
        if (not g or g.get('kind')!='army' or g.get('child_handles')!=[] or g.get('theatre_handle')!=target['theatre_handle']
                or g.get('parent_army_group_handle')!=(target_group_handle if remove else None)):
            raise ValueError('assign requires top-level armies; remove requires current target children in the same theatre')
        members=sorted(_handle(v,'member_handle') for v in g['member_handles'])
        selected.extend((hex(parsed),hex(_handle(target_group_handle,'target') if remove else 0),str(len(members)),*[hex(v) for v in members]))
    text=' '.join([('post_' if post else 'build_')+('remove_armies' if remove else 'assign_armies'),str(s['date_raw']),country,
                   str(s['unit_count']),str(len(s['groups'])),hex(_handle(target_group_handle,'target')),str(len(children)),
                   *[hex(v) for v in children],str(len(army_handles)),*selected])
    if len(text.encode('ascii'))+len(MEMBERS_OPERATION)+68>65536:raise ValueError('request exceeds bridge packet size')
    return text

def change_army_group_members(game,country,target_group_handle,army_handles,*,request_id,remove=False,construct_only=True,operation=MEMBERS_OPERATION):
    country=_tag(country);request_id=_request_id(request_id,max_length=52)
    if type(construct_only) is not bool:raise ValueError('construct_only must be boolean')
    if operation not in {MEMBERS_OPERATION,OPERATION_V14}:raise ValueError('unsupported tree membership operation')
    reply=game.call(operation,'list '+country,request_id=request_id+'.list')
    payload=membership_payload(reply,country,target_group_handle,army_handles,remove=remove,post=not construct_only)
    return game.call(operation,payload,request_id=request_id+('.build' if construct_only else '.post'))

DELETE_OPERATION='native_army_tree_delete_exp_v20'

def delete_group_payload(reply,country,source_handle,*,post=False):
    country=_tag(country);s=tree(reply,country)
    if type(post) is not bool:raise ValueError('post must be boolean')
    groups={g['army_handle']:g for g in s['groups']};source=groups.get(source_handle)
    if not source or source.get('kind')!='army_group' or source.get('parent_army_group_handle') is not None or source.get('member_handles')!=[]:
        raise ValueError('delete source must be a current top-level ArmyGroup')
    children=source.get('child_handles')
    if not isinstance(children,list) or len(children)!=len(set(children)):raise ValueError('invalid full child list')
    selected=[]
    for handle in sorted(children,key=lambda h:_handle(h,'child_handle')):
        g=groups.get(handle)
        if (not g or g.get('kind')!='army' or g.get('child_handles')!=[] or g.get('parent_army_group_handle')!=source_handle
            or g.get('theatre_handle')!=source['theatre_handle']):raise ValueError('source must contain exact ordinary child armies in one theatre')
        members=sorted(_handle(h,'member_handle') for h in g['member_handles'])
        selected.extend((hex(_handle(handle,'child_handle')),str(len(members)),*[hex(h) for h in members]))
    return ' '.join(['post_delete_army_group' if post else 'build_delete_army_group',str(s['date_raw']),country,
        str(s['unit_count']),str(len(s['groups'])),hex(_handle(source_handle,'source_handle')),str(len(children)),*selected])

def delete_army_group(game,country,source_handle,*,request_id,construct_only=True,operation=DELETE_OPERATION):
    country=_tag(country);request_id=_request_id(request_id,max_length=52)
    if type(construct_only) is not bool:raise ValueError('construct_only must be boolean')
    if operation not in {DELETE_OPERATION,'native_army_tree_extension_v24'}:raise ValueError('unsupported ArmyGroup delete operation')
    reply=game.call(operation,'list '+country,request_id=request_id+'.list')
    payload=delete_group_payload(reply,country,source_handle,post=not construct_only)
    return game.call(operation,payload,request_id=request_id+('.build' if construct_only else '.post'))

REPARENT_OPERATION='native_army_tree_reparent_exp_v22'
EXTENSION_OPERATION='native_army_tree_extension_v24'

def reparent_group_payload(reply,country,target_handle,army_handles,*,post=False):
    country=_tag(country);s=tree(reply,country)
    if type(post) is not bool:raise ValueError('post must be boolean')
    groups={g['army_handle']:g for g in s['groups']};target=groups.get(target_handle)
    if not target or target['kind']!='army_group' or target.get('parent_army_group_handle') is not None or target['member_handles']:
        raise ValueError('target must be a top-level ArmyGroup')
    if not isinstance(army_handles,list) or not army_handles or len(set(army_handles))!=len(army_handles):raise ValueError('select distinct child armies')
    children=sorted(_handle(h,'child') for h in target['child_handles']);parts=[]
    for handle in army_handles:
        g=groups.get(handle);parent=groups.get(g.get('parent_army_group_handle')) if g else None
        if (not g or g['kind']!='army' or g['child_handles'] or not parent or parent['kind']!='army_group'
            or parent.get('parent_army_group_handle') is not None or parent['army_handle']==target_handle or g['theatre_handle']!=target['theatre_handle']):
            raise ValueError('selected ordinary armies must have a different same-theatre top-level ArmyGroup parent')
        members=sorted(_handle(h,'member') for h in g['member_handles']);siblings=sorted(_handle(h,'sibling') for h in parent['child_handles'])
        parts.extend((hex(_handle(handle,'army')),hex(_handle(parent['army_handle'],'old_parent')),str(len(members)),*[hex(h) for h in members],str(len(siblings)),*[hex(h) for h in siblings]))
    return ' '.join(['post_reparent_armies' if post else 'build_reparent_armies',str(s['date_raw']),country,str(s['unit_count']),str(len(s['groups'])),
                     hex(_handle(target_handle,'target')),str(len(children)),*[hex(h) for h in children],str(len(army_handles)),*parts])

def reparent_armies(game,country,target_handle,army_handles,*,request_id,construct_only=True,operation=REPARENT_OPERATION):
    country=_tag(country);request_id=_request_id(request_id,max_length=52)
    if type(construct_only) is not bool:raise ValueError('construct_only must be boolean')
    if operation not in {REPARENT_OPERATION,EXTENSION_OPERATION}:raise ValueError('unsupported reparent operation')
    reply=game.call(operation,'list '+country,request_id=request_id+'.list')
    payload=reparent_group_payload(reply,country,target_handle,army_handles,post=not construct_only)
    return game.call(operation,payload,request_id=request_id+('.build' if construct_only else '.post'))
