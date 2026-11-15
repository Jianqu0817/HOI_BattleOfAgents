"""Formal ordinary-army commander contracts; role eligibility is the normal GUI row gate."""
from __future__ import annotations
import copy
import native_army_actions as army
from native_army_commanders import commander_payload
OPERATION='native_army_commanders_v21'
KIND='army.commander.set'
PROPOSALS={KIND:{'group_handle','leader_handle'}}
FIELDS={KIND:{'expected_date','group_handle','expected_leader_handle','leader_handle','expected_cp_raw','expected_cost_raw','before'}}

def ready(status):
    return (isinstance(status,dict) and status.get('operation')==OPERATION and status.get('experimental') is False
        and all(status.get(k) is True for k in ('ready','abi_ready','live_validated','normal_command_queue','set_normal_army_commander','normal_gui_row_gate')))

def state(block,tag,date_raw=None):
    raw=block.get('state',{})
    if (raw.get('ok') is not True or raw.get('operation')!=OPERATION or raw.get('country')!=tag or raw.get('paused') is not True
        or type(raw.get('date_raw')) is not int or (date_raw is not None and raw['date_raw']!=date_raw)
        or raw.get('availability_known') is not True or type(raw.get('command_power_raw')) is not int
        or not isinstance(raw.get('leaders'),list) or not isinstance(raw.get('groups'),list)):
        raise ValueError('requires formal paused own commander state')
    hierarchy=army.state(block.get('army_state'),tag,raw['date_raw'])
    if {g['army_handle'] for g in raw['groups']}!={g['army_handle'] for g in hierarchy['hierarchy']['groups']}:raise ValueError('commander and registered group inventories disagree')
    if len({g['army_handle'] for g in raw['groups']})!=len(raw['groups']) or len({l['leader_handle'] for l in raw['leaders']})!=len(raw['leaders']):raise ValueError('duplicate commander/group inventory')
    return {'commanders':copy.deepcopy(raw),'army':hierarchy}

def bind(kind,target,block,tag,date_raw):
    if kind!=KIND or not ready(block.get('capabilities')) or set(target)!=PROPOSALS[KIND]:raise ValueError('formal commander backend/target invalid')
    current=state(block,tag,date_raw);raw=current['commanders']
    commander_payload(raw,tag,target['group_handle'],target['leader_handle'])
    rows=[g for g in current['army']['hierarchy']['groups'] if g['army_handle']==target['group_handle']]
    if len(rows)!=1 or rows[0]['kind']!='army':raise ValueError('commander slice supports ordinary armies only')
    old=next(g['leader_handle'] for g in raw['groups'] if g['army_handle']==target['group_handle'])
    selected=[r for r in raw['leaders'] if r['leader_handle']==target['leader_handle']]
    quote=selected[0]['assignment_cost_raw'] if target['leader_handle'] is not None else 0
    args={'expected_date':date_raw,**copy.deepcopy(target),'expected_leader_handle':old,'expected_cp_raw':raw['command_power_raw'],'expected_cost_raw':quote,'before':current}
    payload(tag,kind,args,build=True);return args

def payload(tag,kind,args,*,build=False):
    if kind!=KIND or set(args)!=FIELDS[KIND]:raise ValueError('wrong commander fields')
    raw=args['before']['commanders']
    if raw['date_raw']!=args['expected_date'] or raw['command_power_raw']!=args['expected_cp_raw']:raise ValueError('commander guard differs from frozen snapshot')
    selected=[g for g in raw['groups'] if g['army_handle']==args['group_handle']]
    if len(selected)!=1 or selected[0]['leader_handle']!=args['expected_leader_handle']:raise ValueError('old commander guard differs')
    wire=commander_payload(raw,tag,args['group_handle'],args['leader_handle'],post=not build)
    if int(wire.rsplit(' ',1)[1])!=args['expected_cost_raw']:raise ValueError('commander cost guard differs')
    return OPERATION,wire

def baseline(kind,args,current):
    payload(current['commanders']['country'],kind,{k:args[k] for k in FIELDS[KIND]},build=True)
    if current!=args['before']:raise ValueError('commander complete baseline changed')

def resources(kind,args):return [('army.organization',None),('command_power',None)]

def effect(kind,args,current,*,before=None,after_clock=False):
    before=before or args['before'];old=args['expected_leader_handle'];new=args['leader_handle'];target=args['group_handle']
    def members(value):return {r['leader_handle']:r for r in value['commanders']['leaders']}
    prior,after=members(before),members(current)
    if set(prior)!=set(after):return False
    for handle,row in prior.items():
        wanted=target if handle==new else None if handle==old else row['assigned_group_handle']
        if after[handle]['assigned_group_handle']!=wanted or after[handle]['character_handle']!=row['character_handle']:return False
    prior_groups={r['army_handle']:r['leader_handle'] for r in before['commanders']['groups']}
    prior_groups[target]=new
    if {r['army_handle']:r['leader_handle'] for r in current['commanders']['groups']}!=prior_groups:return False
    desired_army=copy.deepcopy(before['army'])
    if after_clock:
        desired_army['membership']['date_raw']=current['army']['membership']['date_raw']
        desired_army['hierarchy']['date_raw']=current['army']['hierarchy']['date_raw']
    return (current['army']==desired_army and (after_clock or current['commanders']['command_power_raw']==args['expected_cp_raw']-args['expected_cost_raw']))

def collections(block,tag,date_raw):
    current=state(block,tag,date_raw)
    return {'native_army_commanders':[dict(copy.deepcopy(r),id=r['leader_handle']) for r in current['commanders']['leaders']],
            'native_group_commanders':[dict(copy.deepcopy(r),id=r['army_handle']) for r in current['commanders']['groups']]}
