"""Native own-commander quote, build-only eligibility and explicit experimental assignment."""
from __future__ import annotations
from native_army_organization import _tag,_handle,_request_id
READ_OPERATION='native_army_commanders_read_exp_v16'
PROBE_OPERATION='native_army_commanders_probe_exp_v17'
OPERATION='native_army_commanders_exp_v19'
OPERATION_V21='native_army_commanders_v21'
WITHDRAWN_WRITE_OPERATION='native_army_commanders_exp_v18'

def commander_payload(reply,country,group_handle,new_leader_handle,*,post=False,probe=False):
    country=_tag(country)
    if type(post) is not bool or type(probe) is not bool or (post and probe):raise ValueError('invalid build/post/probe flags')
    if (not isinstance(reply,dict) or reply.get('ok') is not True or reply.get('country')!=country or reply.get('paused') is not True
        or type(reply.get('date_raw')) is not int or reply['date_raw']<=0 or type(reply.get('command_power_raw')) is not int
        or not isinstance(reply.get('leaders'),list) or not isinstance(reply.get('groups'),list)):
        raise ValueError('requires paused current-country own commander list')
    target=_handle(group_handle,'group_handle')
    groups=[g for g in reply['groups'] if _handle(g.get('army_handle'),'army_handle')==target]
    if len(groups)!=1:raise ValueError('target group is absent or ambiguous')
    old=groups[0].get('leader_handle');old_raw=0 if old is None else _handle(old,'current_leader')
    new_raw=0 if new_leader_handle is None else _handle(new_leader_handle,'new_leader')
    if old_raw==new_raw:raise ValueError('commander selection is unchanged')
    quote=0
    if new_raw:
        candidates=[r for r in reply['leaders'] if _handle(r.get('leader_handle'),'leader_handle')==new_raw]
        if len(candidates)!=1:raise ValueError('new commander is absent or ambiguous in own army role pool')
        row=candidates[0]
        if not probe and (reply.get('availability_known') is not True or row.get('gui_enabled') is not True):raise ValueError('normal commander row gate is not enabled')
        if not probe and row.get('assigned_group_handle') is not None:raise ValueError('experimental assignment requires currently unassigned commander')
        quote=row.get('assignment_cost_raw')
        if type(quote) is not int or quote<0:raise ValueError('requires a known nonnegative normal quote')
        # Raw character status visibility is not the commander's assignment gate.
    values=[str(reply['date_raw']),country,hex(target),hex(old_raw),hex(new_raw),str(reply['command_power_raw'])]
    if probe:return ' '.join(['probe_assignment',*values])
    if quote>reply['command_power_raw']:raise ValueError('insufficient quoted CP budget')
    return ' '.join(['post_set_commander' if post else 'build_set_commander',*values,str(quote)])

def set_army_commander(game,country,group_handle,new_leader_handle,*,request_id,construct_only=True,operation=OPERATION):
    country=_tag(country);request_id=_request_id(request_id,max_length=52)
    if type(construct_only) is not bool:raise ValueError('construct_only must be boolean')
    if operation not in {OPERATION,OPERATION_V21}:raise ValueError('unsupported commander assignment operation')
    reply=game.call(operation,'list '+country,request_id=request_id+'.list')
    payload=commander_payload(reply,country,group_handle,new_leader_handle,post=not construct_only)
    return game.call(operation,payload,request_id=request_id+('.build' if construct_only else '.post'))

def probe_army_commander(game,country,group_handle,new_leader_handle,*,request_id):
    country=_tag(country);request_id=_request_id(request_id,max_length=52)
    reply=game.call(PROBE_OPERATION,'list '+country,request_id=request_id+'.list')
    payload=commander_payload(reply,country,group_handle,new_leader_handle,probe=True)
    return game.call(PROBE_OPERATION,payload,request_id=request_id+'.build')
