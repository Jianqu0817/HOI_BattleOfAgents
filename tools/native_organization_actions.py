"""Frozen, typed army-creation contracts; no economic or game-thread ownership."""
from __future__ import annotations
import copy
import re

OPERATION = 'native_army_organization_v4'
KIND = 'army.create'
FIELDS = {'expected_date','theatre_handle','expected_unit_count','expected_army_count','units'}


def ready(status):
    return (isinstance(status,dict) and status.get('operation')==OPERATION
            and all(status.get(k) is True for k in ('ready','abi_ready','live_validated','normal_command_queue','create_army_from_unassigned_divisions')))


def state(raw,tag,date_raw=None):
    value=raw.get('snapshot') if isinstance(raw,dict) else None
    if (not isinstance(value,dict) or raw.get('operation')!='native_army_organization_snapshot'
            or value.get('country')!=tag or value.get('played') is not True or value.get('paused') is not True
            or type(value.get('date_raw')) is not int or (date_raw is not None and value['date_raw']!=date_raw)
            or any(not isinstance(value.get(k),list) for k in ('units','armies','theatres'))):
        raise ValueError('army organization snapshot country/date/scope is invalid')
    return value


def _integer(value,minimum=0,maximum=0x7fffffff):
    if type(value) is not int or not minimum<=value<=maximum:raise ValueError('invalid native organization integer')
    return value


def _handle(value):
    if not isinstance(value,str) or not re.fullmatch(r'0x[0-9a-fA-F]{1,16}',value) or not int(value,16):raise ValueError('invalid complete native organization handle')
    return int(value,16)


def payload(tag,args,*,build=False):
    if not isinstance(tag,str) or not re.fullmatch(r'[A-Z]{3}',tag):raise ValueError('invalid country tag')
    if not isinstance(args,dict) or set(args)!=FIELDS:raise ValueError('wrong army.create fields')
    date=_integer(args['expected_date'],1);total=_integer(args['expected_unit_count'],1);armies=_integer(args['expected_army_count'])
    theatre=_handle(args['theatre_handle'])
    if theatre&0xffffffff!=67:raise ValueError('army creation requires a native theatre handle')
    units=args['units']
    if not isinstance(units,list) or not 1<=len(units)<=total:raise ValueError('army creation requires selected owned divisions')
    seen=set();parts=[]
    for row in units:
        if not isinstance(row,dict) or set(row)!={'unit_id','unit_handle'}:raise ValueError('army member requires id and native handle')
        uid=_integer(row['unit_id'],1,0xffffffff);handle=_handle(row['unit_handle'])
        if handle>>32!=uid or uid in seen:raise ValueError('army member identity is duplicate or inconsistent')
        seen.add(uid);parts.extend((str(uid),hex(handle)))
    wire=f"{'build' if build else 'post'}_create_army {date} {tag} {hex(theatre)} {total} {armies} {len(units)} "+' '.join(parts)
    # Leave room for the bridge's bounded ID, operation name and separators.
    if len(wire.encode('ascii'))+len(OPERATION)+68>65536:raise ValueError('selected army exceeds native request size')
    return OPERATION,wire


def resources(args):
    return [('army.organization',None),*(('division.order',row['unit_id']) for row in args['units'])]


def bind(raw,tag,date_raw,unit_ids):
    s=state(raw,tag,date_raw)
    if not isinstance(unit_ids,list) or not unit_ids:raise ValueError('army.create needs unit_ids')
    rows={row['unit_id']:row for row in s['units']}
    if len(rows)!=len(s['units']):raise ValueError('ambiguous native unit inventory')
    chosen=[];theatres=set()
    for uid in unit_ids:
        _integer(uid,1,0xffffffff);unit=rows.get(uid)
        if unit is None or unit.get('army_handle') is not None:raise ValueError('army.create requires currently unassigned owned divisions')
        chosen.append({'unit_id':uid,'unit_handle':unit['unit_handle']});theatres.add(unit['theatre_handle'])
    if len(theatres)!=1:raise ValueError('army members must share one theatre')
    args={'expected_date':date_raw,'expected_unit_count':len(s['units']),'expected_army_count':len(s['armies']),
          'theatre_handle':next(iter(theatres)),'units':chosen}
    payload(tag,args,build=True)
    if args['theatre_handle'] not in {x['theatre_handle'] for x in s['theatres']}:raise ValueError('native theatre is absent')
    return args


def baseline(args,s):
    fresh=bind({'operation':'native_army_organization_snapshot','snapshot':s},s['country'],args['expected_date'],[r['unit_id'] for r in args['units']])
    canonical=copy.deepcopy(args);canonical['theatre_handle']=hex(_handle(canonical['theatre_handle']))
    for row in canonical['units']:row['unit_handle']=hex(_handle(row['unit_handle']))
    if fresh!=canonical:raise ValueError('army organization baseline changed')


def created_army(args,s):
    ids={x['unit_id'] for x in args['units']};selected=[x for x in s.get('units',[]) if x['unit_id'] in ids]
    expected={v['unit_id']:_handle(v['unit_handle']) for v in args['units']}
    if len(selected)!=len(ids) or any(_handle(x['unit_handle'])!=expected[x['unit_id']] for x in selected):return None
    parents={x.get('army_handle') for x in selected}
    if len(parents)!=1 or None in parents:return None
    parent=next(iter(parents));groups=[x for x in s.get('armies',[]) if x.get('army_handle')==parent]
    if (len(groups)!=1 or groups[0].get('theatre_handle')!=args['theatre_handle']
            or set(groups[0].get('member_handles',[]))!={x['unit_handle'] for x in args['units']}
            or groups[0].get('member_count')!=len(ids)):return None
    return parent


def effect(args,s,*,before=None,created_handle=None,after_clock=False):
    new=created_army(args,s)
    if new is None or (created_handle is not None and new!=created_handle):return False
    if after_clock:return created_handle is not None
    if len(s.get('units',[]))!=args['expected_unit_count'] or len(s.get('armies',[]))!=args['expected_army_count']+1:return False
    if before is not None:
        groups={x['army_handle']:x for x in s['armies']};units={x['unit_id']:x for x in s['units']};selected={x['unit_id'] for x in args['units']}
        if new in {x['army_handle'] for x in before['armies']}:return False
        if any(groups.get(x['army_handle'])!=x for x in before['armies']):return False
        if any(units.get(x['unit_id'])!=x for x in before['units'] if x['unit_id'] not in selected):return False
    return True


def collections(raw,tag,date_raw):
    s=state(raw,tag,date_raw)
    return {'native_organization_armies':[dict(copy.deepcopy(x),id=x['army_handle']) for x in s['armies']],
            'native_organization_units':[dict(copy.deepcopy(x),id=x['unit_id']) for x in s['units']],
            'native_organization_theatres':[dict(copy.deepcopy(x),id=x['theatre_handle']) for x in s['theatres']]}
