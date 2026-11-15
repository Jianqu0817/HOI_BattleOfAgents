"""Formal, opt-in sea/air policy and same-pool lifecycle action contract.

Private save material is an immutable evidence artifact, never a model query row.
Native queue, independent native effect and same-date save inventory are separate.
"""
from __future__ import annotations
import copy
import hashlib
import json
from pathlib import Path
from collections import Counter
from native_air_operations import prepare as air_prepare, _handle, _int
from native_air_lifecycle import prepare as lifecycle_prepare
from native_navy_operations import prepare as navy_prepare, OPERATION_V6B
from naval_air_actions import air_wings, many, ident
import native_air_transfer as transfer
import native_navy_home as home
import native_supply_motorization_actions as supply

PERIOD='air.period.set'
REINFORCE='navy.reinforcement.set'
REPAIR='navy.repair.mode'
SPLIT_REPAIR='navy.repair.split'
SPLIT='air.wing.split'
MERGE='air.wings.consolidate'
TRANSFER=transfer.KIND
HOME=home.KIND
SUPPLY=supply.KIND
PROPOSALS={PERIOD:{'wing_handle','period'},REINFORCE:{'task_force_handle','enabled'},
           REPAIR:{'task_force_handle','mode'},SPLIT_REPAIR:{'task_force_handle','enabled'},
           SPLIT:{'wing_handle'},MERGE:{'wing_handles'},TRANSFER:transfer.PROPOSAL,HOME:home.PROPOSAL,SUPPLY:supply.PROPOSAL}
LIFECYCLE={SPLIT,MERGE}
FIELDS={k:v|{'expected_date','native_state'}|({'private_evidence'}if k in LIFECYCLE else set())for k,v in PROPOSALS.items()}
FIELDS[TRANSFER]=transfer.FIELDS
FIELDS[HOME]=home.FIELDS
FIELDS[SUPPLY]=supply.FIELDS
DOMAINS={
 'supply_motorization':{'operation':supply.OPERATION,'flag':supply.FLAG,'block':supply.BLOCK,'features':{SUPPLY:'supply_motorization_set'}},
 'navy_home':{'operation':home.OPERATION,'flag':'native_navy_home','block':'navy_home_native','features':{HOME:'navy_home_port'}},
 'air_transfer':{'operation':transfer.OPERATION,'flag':'native_air_transfer','block':'air_transfer_native','features':{TRANSFER:'air_base_transfer'}},
 'air_operations':{'operation':'native_air_operations_v5','flag':'native_air_operations','block':'air_operations_native','features':{PERIOD:'air_period_set'}},
 'air_lifecycle':{'operation':'native_air_lifecycle_v2','flag':'native_air_lifecycle','block':'air_lifecycle_native','features':{SPLIT:'air_split_half',MERGE:'air_same_pool_consolidate'}},
 'navy_operations':{'operation':'native_navy_operations_v6b','flag':'native_navy_operations','block':'navy_operations_native','features':{REINFORCE:'navy_auto_reinforcement',REPAIR:'navy_repair_mode',SPLIT_REPAIR:'navy_split_repair_policy'}}}
FLAGS=tuple(v['flag']for v in DOMAINS.values())
BLOCKS=tuple(v['block']for v in DOMAINS.values())


def domain(kind):
    return next(v for v in DOMAINS.values()if kind in v['features'])


def ready(status,kind=None):
    choices=[domain(kind)]if kind is not None else list(DOMAINS.values())
    return any(isinstance(status,dict)and status.get('operation')==d['operation']and status.get('experimental')is False
        and all(status.get(k)is True for k in ('ready','abi_ready','live_validated','normal_command_queue'))
        and all(status.get(f)is True for f in ([d['features'][kind]]if kind else d['features'].values()))for d in choices)


def state(raw,tag,date_raw=None):
    if isinstance(raw,dict) and raw.get("operation")==supply.OPERATION:return supply.state(raw,tag,date_raw)
    if (not isinstance(raw,dict)or raw.get('ok')is not True or raw.get('country')!=tag or raw.get('played')is not True
        or raw.get('paused')is not True or type(raw.get('date_raw'))is not int
        or(date_raw is not None and raw['date_raw']!=date_raw)):
        raise ValueError('sea/air state lacks frozen own country/date/pause')
    key='wings'if'wings'in raw else'fleets'
    if not isinstance(raw.get(key),list):raise ValueError('sea/air native inventory is absent')
    rows=raw[key];handles=[_handle(r.get('handle'),'native handle')for r in rows]
    if len(set(handles))!=len(handles):raise ValueError('duplicate sea/air inventory')
    if key=='wings':
        for row in rows:
            if int(row['handle'],16)&0xffffffff!=69:raise ValueError('wrong wing native type')
            _handle(row.get('base_handle'),'base handle');_handle(row.get('destination_handle'),'destination',zero=True)
            _int(row.get('daynight'),'period',2);_int(row.get('intensity'),'intensity',2)
            if'split_basis'in row:_int(row['split_basis'],'aircraft count',0x7fffffff)
        if any('split_basis'in row for row in rows):
            missions=raw.get('mission_inventory')
            if not isinstance(missions,list)or {m.get('handle')for m in missions}!=set(handles)or len(missions)!=len(rows):raise ValueError('complete matching native air mission inventory required')
            for m in missions:
                if m.get('id')!=int(m['handle'],16)>>32:raise ValueError('native wing mission identity differs')
                for field in ('current','capability_mask','region'):_int(m.get(field),field,0xffffffff)
    else:
        tasks=[]
        for fleet in rows:
            _int(fleet.get('home_province'),'home province',0xffffffff)
            if not isinstance(fleet.get('task_forces'),list)or not isinstance(fleet.get('regions'),list):raise ValueError('full navy membership and regions required')
            for task in fleet['task_forces']:
                tasks.append(_handle(task.get('handle'),'task handle'))
                for field,max_value in [('auto_reinforce',1),('repair_mode',0xffffffff),('split_repair',1),('location_province',0xffffffff),('mission_type',0xffffffff)]:_int(task.get(field),field,max_value)
                if not isinstance(task.get('path'),list)or any(type(v)is not int or v<1 for v in task['path']):raise ValueError('full naval path required')
        if len(set(tasks))!=len(tasks):raise ValueError('ambiguous task membership')
    return copy.deepcopy(raw)


def _one(rows,handle):
    values=[r for r in rows if r['handle']==handle]
    if len(values)!=1:raise ValueError('selected native handle absent or ambiguous')
    return values[0]


def _task(s,handle):
    rows=[(f,t)for f in s['fleets']for t in f['task_forces']if t['handle']==handle]
    if len(rows)!=1:raise ValueError('task is not uniquely owned')
    return rows[0]


def _content(value):return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode('utf-8')


def write_private_evidence(parsed,tag,date_raw,path,*,source_save=None):
    """Reuse the capture's one parsed matching save; seal its private evidence."""
    own=parsed['countries'][tag]
    stock=own.get('production',{}).get('equipments')
    if stock is None or tag not in parsed.get('strategic_air',{}):raise ValueError('matching save lacks complete air/stock material')
    base_ids={ident(pool.get('air_base'))for pool in many(parsed['strategic_air'][tag].get('air_wing_pool'))}
    own_bases=[copy.deepcopy(base)for base in many(parsed['strategic_air'].get('air_base'))if ident(base.get('id'))in base_ids]
    value={'schema':'iron.air-lifecycle-private.v1','country':tag,'date':parsed['date'],'date_raw':date_raw,
           'air':copy.deepcopy(parsed['strategic_air'][tag]),'air_bases':own_bases,'stock':copy.deepcopy(stock)}
    if source_save is not None:value['source_save_path']=str(Path(source_save).resolve())
    path=Path(path).resolve();path.parent.mkdir(parents=True,exist_ok=True)
    content=_content(value)
    # Integrity is part of the sealed private-baseline contract, not a file-read check.
    digest=hashlib.sha256(content).hexdigest()
    if path.exists()and path.read_bytes()!=content:raise ValueError('private lifecycle evidence already has different content')
    if not path.exists():path.write_bytes(content)
    return {'schema':value['schema'],'country':tag,'date_raw':date_raw,'path':str(path),'sha256':digest}


def read_private_evidence(ref,tag,date_raw):
    if not isinstance(ref,dict)or set(ref)!={'schema','country','date_raw','path','sha256'}or ref['schema']!='iron.air-lifecycle-private.v1'or ref['country']!=tag or ref['date_raw']!=date_raw:
        raise ValueError('invalid private lifecycle reference')
    content=Path(ref['path']).read_bytes()
    if hashlib.sha256(content).hexdigest()!=ref['sha256']:raise ValueError('sealed lifecycle evidence changed')
    value=json.loads(content)
    if value.get('country')!=tag or value.get('date_raw')!=date_raw or value.get('schema')!=ref['schema']:raise ValueError('private lifecycle identity differs')
    return value


def private_parsed(value):
    return {'date':value['date'],'countries':{value['country']:{'production':{'equipments':value['stock']}}},
            'strategic_air':{value['country']:value['air'],'air_base':value.get('air_bases')}}


def bind(kind,target,block,tag,date_raw):
    if kind not in FIELDS or set(target)!=PROPOSALS[kind]or not ready(block.get('capabilities'),kind):raise ValueError('formal sea/air action unavailable')
    if kind==TRANSFER:return transfer.bind(target,block,tag,date_raw)
    if kind==HOME:return home.bind(target,block,tag,date_raw)
    if kind==SUPPLY:return supply.bind(target,block,tag,date_raw)
    s=state(block.get('state'),tag,date_raw)
    args={'expected_date':date_raw,'native_state':s,**copy.deepcopy(target)}
    if kind in LIFECYCLE:
        ref=copy.deepcopy(block.get('private_evidence'));material=read_private_evidence(ref,tag,date_raw)
        saved=air_wings(private_parsed(material),tag)
        if set(saved)!={int(w['handle'],16)>>32 for w in s['wings']}:raise ValueError('save/native wing inventory differs')
        if any(saved[int(w['handle'],16)>>32]['wing']['count']!=w['split_basis']for w in s['wings']):raise ValueError('save/native aircraft counts differ')
        if any(saved[int(w['handle'],16)>>32]['base_id']!=int(w['base_handle'],16)>>32 for w in s['wings']):raise ValueError('save/native air bases differ')
        native_missions={m['handle']:m for m in s['mission_inventory']}
        for wing in s['wings']:
            mission=saved[int(wing['handle'],16)>>32]['wing'].get('mission',{})
            native=native_missions[wing['handle']]
            if mission.get('type',0)!=native['current']or mission.get('strategic_region',0)!=native['region']:
                raise ValueError('matching save/native air mission assignment differs')
            if 'period'in mission and mission['period']!=wing['daynight']:raise ValueError('matching save/native air period differs')
        args['private_evidence']=ref
        if kind==MERGE:
            chosen=[saved[int(_handle(h,'wing handle'),16)>>32]for h in target['wing_handles']]
            if len({r['pool_id']for r in chosen})!=1 or len({r['wing'].get('experience')for r in chosen})!=1:
                raise ValueError('formal consolidation requires same pool and equal experience')
    payload(tag,kind,args,build=True)
    if kind==PERIOD and _one(s['wings'],args['wing_handle'])['daynight']==args['period']:raise ValueError('period already set')
    if kind in (REINFORCE,REPAIR,SPLIT_REPAIR):
        _,task=_task(s,args['task_force_handle']);field={REINFORCE:'auto_reinforce',REPAIR:'repair_mode',SPLIT_REPAIR:'split_repair'}[kind]
        value=args['mode']if kind==REPAIR else args['enabled']
        if task[field]==value:raise ValueError('navy policy already set')
    return args


def payload(tag,kind,args,*,build=False):
    if kind not in FIELDS or set(args)!=FIELDS[kind]:raise ValueError('wrong sea/air action fields')
    if kind==TRANSFER:return transfer.payload(tag,args,build=build)
    if kind==HOME:return home.payload(tag,args,build=build)
    if kind==SUPPLY:return supply.payload(tag,args,build=build)
    s=state(args['native_state'],tag,args['expected_date'])
    if kind==PERIOD:
        value=air_prepare(tag,args['expected_date'],_one(s['wings'],args['wing_handle']),'daynight',args['period'],post=not build)
    elif kind in LIFECYCLE:
        selection=[args['wing_handle']]if kind==SPLIT else args['wing_handles']
        value=lifecycle_prepare(tag,args['expected_date'],s['wings'],'split'if kind==SPLIT else'merge',selection,post=not build)
        read_private_evidence(args['private_evidence'],tag,args['expected_date'])
    else:
        fleet,task=_task(s,args['task_force_handle']);action={REINFORCE:'reinforce',REPAIR:'repair_mode',SPLIT_REPAIR:'split_repair'}[kind]
        target=args['mode']if kind==REPAIR else args['enabled']
        if kind!=REPAIR:
            if type(target)is not bool:raise ValueError('enabled must be boolean')
            target=int(target)
        value=navy_prepare(tag,args['expected_date'],fleet,action,target,task_handle=task['handle'],post=not build,operation=OPERATION_V6B)
    return domain(kind)['operation'],value['payload']


def baseline(kind,args,current):
    if kind==TRANSFER:return transfer.baseline(args,current)
    if kind==HOME:return home.baseline(args,current)
    if kind==SUPPLY:return supply.baseline(args,current)
    before=state(args['native_state'],current['country'],args['expected_date']);current=state(current,current['country'],args['expected_date'])
    if kind in LIFECYCLE:
        if before!=current:raise ValueError('complete air lifecycle inventory changed')
    elif kind==PERIOD:
        if {w['handle']for w in before['wings']}!={w['handle']for w in current['wings']}or _one(before['wings'],args['wing_handle'])!=_one(current['wings'],args['wing_handle']):raise ValueError('period wing baseline changed')
    else:
        f,t=_task(before,args['task_force_handle']);g,u=_task(current,args['task_force_handle'])
        if f['handle']!=g['handle']or [x['handle']for x in f['task_forces']]!=[x['handle']for x in g['task_forces']]or t!=u:raise ValueError('navy policy baseline changed')


def resources(kind,args):
    if kind==SUPPLY:return [("supply.node.setting",":".join(map(str,args["node_key"])))]
    if kind==HOME:
        f=home.fleet(args['native_state'],args['fleet_handle'])
        return [('navy.command',int(t['handle'],16)>>32)for t in f['task_forces']]+[('navy.parent_fleet.regions',int(f['handle'],16)>>32)]
    if kind in LIFECYCLE:return [('air.command',int(w['handle'],16)>>32)for w in args['native_state']['wings']]
    if kind in (PERIOD,TRANSFER):return [('air.command',int(args['wing_handle'],16)>>32)]
    return [('navy.command',int(args['task_force_handle'],16)>>32)]


def created_wing(args,current):
    new={w['handle']for w in current['wings']}-{w['handle']for w in args['native_state']['wings']}
    return next(iter(new))if len(new)==1 else None


def effect(kind,args,current,*,before=None,after_clock=False,created_handle=None,verified_target=None):
    try:current=state(current,args['native_state']['country'])
    except (KeyError,ValueError,TypeError):return False
    if kind==TRANSFER:return transfer.effect(args,current,before=before,after_clock=after_clock,verified_target=verified_target)
    if kind==HOME:return home.effect(args,current,before=before,after_clock=after_clock,verified_target=verified_target)
    if kind==SUPPLY:return supply.effect(args,current,before=before,after_clock=after_clock,verified_target=verified_target)
    if not after_clock and current['date_raw']!=args['expected_date']:return False
    original=copy.deepcopy(before or args['native_state'])
    if after_clock:
        if kind==PERIOD:return any(w['handle']==args['wing_handle']and w['daynight']==args['period']for w in current['wings'])
        if kind in (REINFORCE,REPAIR,SPLIT_REPAIR):
            try:_,t=_task(current,args['task_force_handle'])
            except ValueError:return False
            return t[{REINFORCE:'auto_reinforce',REPAIR:'repair_mode',SPLIT_REPAIR:'split_repair'}[kind]]==(args['mode']if kind==REPAIR else args['enabled'])
        if not isinstance(verified_target,dict)or not verified_target:return False
        if kind==SPLIT and(created_handle is None or set(verified_target)!={args['wing_handle'],created_handle}):return False
        return retention_target(kind,args,current,handles=list(verified_target))==verified_target
    if kind==PERIOD:_one(original['wings'],args['wing_handle'])['daynight']=args['period'];return current==original
    if kind in (REINFORCE,REPAIR,SPLIT_REPAIR):
        _,t=_task(original,args['task_force_handle']);t[{REINFORCE:'auto_reinforce',REPAIR:'repair_mode',SPLIT_REPAIR:'split_repair'}[kind]]=args['mode']if kind==REPAIR else args['enabled'];return current==original
    old={w['handle']:w for w in original['wings']};new={w['handle']:w for w in current['wings']}
    if kind==SPLIT:
        h=created_wing(args,current)
        if h is None or not set(old)<=set(new):return False
        source=args['wing_handle'];n=old[source]['split_basis']//2
        expected=copy.deepcopy(old[source]);expected['split_basis']-=n
        old_missions={m['handle']:m for m in original['mission_inventory']};new_missions={m['handle']:m for m in current['mission_inventory']}
        if any(new_missions.get(k)!=v for k,v in old_missions.items()):return False
        return new[source]==expected and new[h]['split_basis']==n and new[h]['base_handle']==old[source]['base_handle']and all(new[k]==v for k,v in old.items()if k!=source)
    selected=set(args['wing_handles']);remaining=set(new)&selected
    old_missions={m['handle']:m for m in original['mission_inventory']};new_missions={m['handle']:m for m in current['mission_inventory']}
    if any(m!=old_missions.get(h)for h,m in new_missions.items()):return False
    return (not(set(new)-set(old))and args['wing_handles'][0]in remaining and len(remaining)<len(selected)
            and all(new.get(k)==v for k,v in old.items()if k not in selected)
            and sum(old[h]['split_basis']for h in selected)==sum(new[h]['split_basis']for h in remaining))


def retention_target(kind,args,current,*,handles=None):
    if kind==TRANSFER:return transfer.retention_target(args)
    if kind==HOME:return home.retention_target(args)
    if kind==SUPPLY:return supply.retention_target(args)
    if kind not in LIFECYCLE:return None
    if handles is None:
        handles=([args['wing_handle'],created_wing(args,current)]if kind==SPLIT else [h for h in args['wing_handles']if h in{w['handle']for w in current['wings']}])
    wings={w['handle']:w for w in current['wings']};missions={m['handle']:m for m in current['mission_inventory']}
    if any(h not in wings or h not in missions for h in handles):return None
    return {h:{'policy':{k:wings[h][k]for k in('base_handle','destination_handle','daynight','intensity')},'mission':copy.deepcopy(missions[h])}for h in handles}


def saved_checks(kind,args,parsed):
    tag=args['native_state']['country'];before=read_private_evidence(args['private_evidence'],tag,args['expected_date'])
    if kind==SPLIT:
        from native_air_lifecycle_evidence import split_checks
        return json.loads(json.dumps(split_checks(private_parsed(before),parsed,tag,int(args['wing_handle'],16)>>32)))
    x=air_wings(private_parsed(before),tag);y=air_wings(parsed,tag);selected={int(h,16)>>32 for h in args['wing_handles']};remaining=selected&set(y)
    def equipment(rows):
        result=Counter()
        for row in rows:
            for e in many(row['wing'].get('equipment',{}).get('equipment')):result[ident(e.get('id'))]+=e['amount']
        return result
    def unchanged_survivor(k):
        strip=lambda row:{field:({f:v for f,v in value.items()if f not in{'count','equipment','manpower'}}if field=='wing'else value)for field,value in row.items()}
        return strip(x[k])==strip(y[k])
    checks={'same_date':parsed['date']==before['date'],'stock_unchanged':parsed['countries'][tag]['production']['equipments']==before['stock'],
            'selected_source_retained':int(args['wing_handles'][0],16)>>32 in remaining,'selected_wing_removed':len(remaining)<len(selected),
            'no_new_wing':not(set(y)-set(x)),'unselected_wings_unchanged':all(y.get(k)==v for k,v in x.items()if k not in selected),
            'count_conserved':sum(x[k]['wing']['count']for k in selected)==sum(y[k]['wing']['count']for k in remaining),
            'equipment_conserved':equipment(x[k]for k in selected)==equipment(y[k]for k in remaining),
            'manpower_conserved':sum(x[k]['wing'].get('manpower',0)for k in selected)==sum(y[k]['wing'].get('manpower',0)for k in remaining),
            'survivor_other_fields_unchanged':all(unchanged_survivor(k)for k in remaining)}
    return {'verified':all(checks.values()),'checks':checks,'selected_ids':sorted(selected),'remaining_ids':sorted(remaining)}


def collections(block,tag,date_raw):
    if block["state"].get("operation")==supply.OPERATION:return supply.collections(block,tag,date_raw)
    s=state(block['state'],tag,date_raw)
    if s.get('operation')==home.OPERATION:
        return [{'id':f['handle'],**copy.deepcopy(f)}for f in s['fleets']]
    if'wings'in s:
        missions={m['handle']:m for m in s.get('mission_inventory',[])}
        return [{'id':w['handle'],**copy.deepcopy(w),**copy.deepcopy(block.get('wing_labels',{}).get(w['handle'],{})),**({'native_mission':copy.deepcopy(missions[w['handle']])}if w['handle']in missions else{})}for w in s['wings']]
    # Native repair_mode is a raw DWORD: observed GER value 5 has no verified label.
    # prepare() binds raw source exactly; only target uses the known write enum.
    labels={0:'never',1:'low',2:'medium',3:'high'}
    return [{'id':t['handle'],'fleet_handle':f['handle'],**copy.deepcopy(t),
             'repair_mode_known':t['repair_mode']in labels,'repair_mode_label':labels.get(t['repair_mode'])}
            for f in s['fleets']for t in f['task_forces']]

