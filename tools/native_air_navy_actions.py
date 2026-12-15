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
from decimal import Decimal
from native_air_operations import prepare as air_prepare, _handle, _int
from native_air_lifecycle import prepare as lifecycle_prepare
import native_air_wing_deployment as deployment
import native_air_army_attachment as attachment
import native_air_transfer_cancel as transfer_cancel
from native_navy_operations import prepare as navy_prepare, OPERATION_V6B
from naval_air_actions import air_wings, many, ident
import native_air_transfer as transfer
import native_navy_home as home
import native_supply_motorization_actions as supply
import native_supply_allies_actions as allies
import native_supply_transport_priority as priority
import native_equipment_priorities as equipment
import native_army_motorization as army_motor
import native_army_exercise as exercise
import native_army_area_defense as area_defense
import native_army_area_defense_two as area_defense_two
import native_land_equipment_priorities as land_equipment
import native_navy_engagement as engagement
import native_navy_exercise as navy_exercise
import native_navy_fleet_actions as fleet_org
import native_navy_ship_organization as ship_org
import native_air_training as air_training
import native_air_bombing_priorities as bombing
import native_air_reinforcement as air_reinforcement
import native_navy_repair_order as repair_order
import native_navy_repair_port as repair_port
import native_navy_movement as movement
import native_navy_ship_repair as ship_repair
import native_navy_dock_queue as dock_queue
import native_navy_dock_last as dock_last
import native_navy_dock_return as dock_return
import native_province_construction_actions as province
import native_doctrine_actions as doctrine
import native_scientist_assignment as scientist
import native_scientific_project_start as scientific_project
import native_scientific_project_stop_restart as project_lifecycle
import native_factory_conversion as factory
import native_repair_priority as repair_priority
import native_production_equipment_conversion as stockpile_conversion
import native_production_naval_amount as naval_amount
import native_production_naval_deployment as naval_deployment

PERIOD='air.period.set'
INTENSITY='air.intensity.set'
AIR_POLICY_FIELDS={PERIOD:'daynight',INTENSITY:'intensity'}
REINFORCE='navy.reinforcement.set'
REPAIR='navy.repair.mode'
SPLIT_REPAIR='navy.repair.split'
SPLIT='air.wing.split'
MERGE='air.wings.consolidate'
MERGE_EXPERIENCE_OPERATION = 'native_air_merge_experience_v1'
MERGE_EXPERIENCE_FLAG = 'native_air_merge_experience'
DISBAND='air.wing.disband'
DEPLOY=deployment.KIND
CREATES_WING={SPLIT,DEPLOY}
TRANSFER=transfer.KIND
AIR_TRANSFER_BLOCK = 'air_transfer_native'
GROUND_COMMANDS = {'air.mission', 'air.region'}
BASIC_NAVY_COMMANDS = {'navy.mission', 'navy.regions'}
GROUND_VERSION = 'ground_operations_version'
GROUND_BASELINE = 'expected_ground_wing'
COMMON_AIR_MISSIONS = {1: 'air_superiority', 2: 'close_air_support', 4: 'interception', 8: 'strategic_bombing'}

HOME=home.KIND
SUPPLY=supply.KIND
SUPPLY_ALLIES=allies.KIND
SUPPLY_PRIORITY=priority.KIND
EQUIPMENT_PRIORITIES=equipment.KIND
ARMY_MOTORIZATION=army_motor.KIND
ARMY_EXERCISE=exercise.KIND
LAND_EQUIPMENT_PRIORITY=land_equipment.KIND
NAVAL_ENGAGEMENT=engagement.KIND
NAVAL_REPAIR_ORDER=repair_order.KIND
NAVAL_REPAIR_PORT=repair_port.KIND
NAVAL_MOVEMENT=movement.KIND
NAVAL_SHIP_REPAIR=ship_repair.KIND
NAVAL_DOCK_QUEUE=dock_queue.KIND
NAVAL_DOCK_LAST=dock_last.KIND
NAVAL_DOCK_RETURN=dock_return.KIND


SUPPLY_MODULES={SUPPLY:supply, SUPPLY_ALLIES:allies, SUPPLY_PRIORITY:priority,
                EQUIPMENT_PRIORITIES:equipment, ARMY_MOTORIZATION:army_motor, ARMY_EXERCISE:exercise, LAND_EQUIPMENT_PRIORITY:land_equipment,
                NAVAL_ENGAGEMENT:engagement, NAVAL_REPAIR_ORDER:repair_order, NAVAL_REPAIR_PORT:repair_port, NAVAL_MOVEMENT:movement, NAVAL_SHIP_REPAIR:ship_repair, NAVAL_DOCK_QUEUE:dock_queue, NAVAL_DOCK_LAST:dock_last, NAVAL_DOCK_RETURN:dock_return}
MULTI_KIND_MODULES = (province, doctrine, factory, repair_priority, area_defense, area_defense_two,
                      stockpile_conversion, naval_amount, naval_deployment, scientist, scientific_project,
                      project_lifecycle, navy_exercise, air_training, air_reinforcement, bombing, fleet_org, ship_org)
PROJECT_SETTINGS = {kind: module for module in (scientific_project, project_lifecycle) for kind in module.FIELDS}
TERMINAL_SAVED_SETTINGS = {**PROJECT_SETTINGS, **dict.fromkeys(navy_exercise.FIELDS, navy_exercise)}
PROJECT_COST_STATUS = {scientific_project.START: 'verified_breakthrough_points',
                       **{kind: 'verified_no_breakthrough_or_political_power_charge' for kind in project_lifecycle.FIELDS}}
WORLD_SCOPED_MODULES = (province, naval_deployment)
SAVED_MODULES = (*SUPPLY_MODULES.values(), *MULTI_KIND_MODULES)
SAVED_BY_OPERATION = {module.OPERATION: module for module in SAVED_MODULES}
SAVED_BY_OPERATION[province.SUPPLY_OPERATION] = province
SAVED_BY_BLOCK = {module.BLOCK: module for module in SAVED_MODULES}
SAVED_BY_BLOCK[province.SUPPLY_BLOCK] = province
MULTI_KIND_SETTINGS = {kind: module for module in MULTI_KIND_MODULES for kind in module.FIELDS}
SUPPLY_SETTINGS = SUPPLY_MODULES.keys() | MULTI_KIND_SETTINGS.keys()
SEA_AIR_RECEIPT_BOUND=(SUPPLY_SETTINGS-{SUPPLY}) | attachment.FIELDS.keys() | {TRANSFER, transfer_cancel.KIND}


def supply_module(kind):
    return SUPPLY_MODULES[kind]
PROPOSALS={PERIOD:{'wing_handle','period'},INTENSITY:{'wing_handle','intensity'},REINFORCE:{'task_force_handle','enabled'},
           REPAIR:{'task_force_handle','mode'},SPLIT_REPAIR:{'task_force_handle','enabled'},
           SPLIT:{'wing_handle'},MERGE:{'wing_handles'},DISBAND:{'wing_handle'},DEPLOY:deployment.PROPOSAL,
           TRANSFER:transfer.PROPOSAL,transfer_cancel.KIND:transfer_cancel.PROPOSAL,
           HOME:home.PROPOSAL,**attachment.PROPOSALS,
           **{k:m.PROPOSAL for k,m in SUPPLY_MODULES.items()}, **{kind: fields for module in MULTI_KIND_MODULES for kind, fields in module.PROPOSALS.items()}}
LIFECYCLE={SPLIT,MERGE,DISBAND,DEPLOY}
FIELDS={k:v|{'expected_date','native_state'}|({'private_evidence'}if k in LIFECYCLE else set())for k,v in PROPOSALS.items()}
FIELDS[DEPLOY].update({'base_handle','expected_stock_raw','wing_definition'})
FIELDS.update(attachment.FIELDS)
FIELDS[TRANSFER]=transfer.FIELDS
FIELDS[transfer_cancel.KIND]=transfer_cancel.FIELDS
FIELDS[HOME]=home.FIELDS
FIELDS.update({k:m.FIELDS for k,m in SUPPLY_MODULES.items()})
FIELDS.update({kind: module.FIELDS[kind] for kind, module in MULTI_KIND_SETTINGS.items()})
DOMAINS={
 'supply_motorization':{'operation':supply.OPERATION,'flag':supply.FLAG,'block':supply.BLOCK,'features':{SUPPLY:'supply_motorization_set'}},
 'supply_allies':{'operation':allies.OPERATION,'flag':allies.FLAG,'block':allies.BLOCK,'features':{SUPPLY_ALLIES:'supply_allies_set'}},
 'supply_transport_priority':{'operation':priority.OPERATION,'flag':priority.FLAG,'block':priority.BLOCK,'features':{SUPPLY_PRIORITY:'supply_transport_priority_set'}},
 'country_equipment_priorities':{'operation':equipment.OPERATION,'flag':equipment.FLAG,'block':equipment.BLOCK,'features':{EQUIPMENT_PRIORITIES:'equipment_priority_set'}},
 'land_equipment_priorities':{'operation':land_equipment.OPERATION,'flag':land_equipment.FLAG,'block':land_equipment.BLOCK,'features':{LAND_EQUIPMENT_PRIORITY:'land_equipment_priority_set'}},
 'army_area_defense':{'operation':area_defense.OPERATION,'flag':area_defense.FLAG,'block':area_defense.BLOCK,'features':area_defense.FEATURES},
 'army_area_defense_two':{'operation':area_defense_two.OPERATION,'flag':area_defense_two.FLAG,'block':area_defense_two.BLOCK,'features':area_defense_two.FEATURES},
 'army_exercise':{'operation':exercise.OPERATION,'flag':exercise.FLAG,'block':exercise.BLOCK,'features':{ARMY_EXERCISE:'army_exercise_set'}},
 'army_motorization':{'operation':army_motor.OPERATION,'flag':army_motor.FLAG,'block':army_motor.BLOCK,'features':{ARMY_MOTORIZATION:'army_motorization_set'}},
 'navy_engagement':{'operation':engagement.OPERATION,'flag':engagement.FLAG,'block':engagement.BLOCK,'features':{NAVAL_ENGAGEMENT:'navy_engagement_set'}},
 'navy_ship_organization':{'operation':ship_org.OPERATION,'flag':ship_org.FLAG,'block':ship_org.BLOCK,'features':ship_org.FEATURES},
 'navy_organization':{'operation':fleet_org.OPERATION,'flag':fleet_org.FLAG,'block':fleet_org.BLOCK,'features':fleet_org.FEATURES},
 'navy_exercise':{'operation':navy_exercise.OPERATION,'flag':navy_exercise.FLAG,'block':navy_exercise.BLOCK,'features':navy_exercise.FEATURES},
 'air_bombing_priorities':{'operation':bombing.OPERATION,'flag':bombing.FLAG,'block':bombing.BLOCK,'features':bombing.FEATURES},
 'air_training':{'operation':air_training.OPERATION,'flag':air_training.FLAG,'block':air_training.BLOCK,'features':air_training.FEATURES},
 'air_reinforcement':{'operation':air_reinforcement.OPERATION,'flag':air_reinforcement.FLAG,
                      'block':air_reinforcement.BLOCK,'features':air_reinforcement.FEATURES},
 'navy_repair_order':{'operation':repair_order.OPERATION,'flag':repair_order.FLAG,'block':repair_order.BLOCK,'features':{NAVAL_REPAIR_ORDER:'navy_repair_order_set'}},
 'navy_repair_port':{'operation':repair_port.OPERATION,'flag':repair_port.FLAG,'block':repair_port.BLOCK,'features':{NAVAL_REPAIR_PORT:'navy_repair_explicit_port'}},
 'navy_movement':{'operation':movement.OPERATION,'flag':movement.FLAG,'block':movement.BLOCK,'features':{NAVAL_MOVEMENT:'navy_task_force_movement'}},
 'navy_ship_repair':{'operation':ship_repair.OPERATION,'flag':ship_repair.FLAG,'block':ship_repair.BLOCK,'features':{NAVAL_SHIP_REPAIR:'navy_ship_repair_detach'}},
 'navy_dock_queue':{'operation':dock_queue.OPERATION,'flag':dock_queue.FLAG,'block':dock_queue.BLOCK,'features':{NAVAL_DOCK_QUEUE:'navy_dock_queue_set'}},
 'navy_dock_last':{'operation':dock_last.OPERATION,'flag':dock_last.FLAG,'block':dock_last.BLOCK,'features':{NAVAL_DOCK_LAST:'navy_dock_queue_last'}},
 'navy_dock_return':{'operation':dock_return.OPERATION,'flag':dock_return.FLAG,'block':dock_return.BLOCK,'features':{NAVAL_DOCK_RETURN:'navy_dock_return'}},
 'province_construction':{'operation':province.OPERATION,'flag':province.FLAG,'block':province.BLOCK,'features':province.FEATURES},
 'supply_node_construction':{'operation':province.SUPPLY_OPERATION,'flag':province.SUPPLY_FLAG,'block':province.SUPPLY_BLOCK,'features':province.SUPPLY_FEATURES},
 'production_naval_amount':{'operation':naval_amount.OPERATION,'flag':naval_amount.FLAG,'block':naval_amount.BLOCK,'features':naval_amount.FEATURES},
 'production_naval_deployment':{'operation':naval_deployment.OPERATION,'flag':naval_deployment.FLAG,'block':naval_deployment.BLOCK,'features':naval_deployment.FEATURES},
 'production_equipment_conversion':{'operation':stockpile_conversion.OPERATION,'flag':stockpile_conversion.FLAG,'block':stockpile_conversion.BLOCK,'features':stockpile_conversion.FEATURES},
 'repair_priority':{'operation':repair_priority.OPERATION,'flag':repair_priority.FLAG,'block':repair_priority.BLOCK,'features':repair_priority.FEATURES},
 'factory_conversion':{'operation':factory.OPERATION,'flag':factory.FLAG,'block':factory.BLOCK,'features':factory.FEATURES},
 'scientist_assignment':{'operation':scientist.OPERATION,'flag':scientist.FLAG,'block':scientist.BLOCK,'features':scientist.FEATURES},
 'scientific_project_start':{'operation':scientific_project.OPERATION,'flag':scientific_project.FLAG,'block':scientific_project.BLOCK,
                             'features':{scientific_project.START:'stock_project_chooser'}},
 'scientific_project_stop_restart':{'operation':project_lifecycle.OPERATION,'flag':project_lifecycle.FLAG,
                                    'block':project_lifecycle.BLOCK,'features':project_lifecycle.FEATURES},
 'doctrine_actions':{'operation':doctrine.OPERATION,'flag':doctrine.FLAG,'block':doctrine.BLOCK,'features':doctrine.FEATURES},
 'navy_home':{'operation':home.OPERATION,'flag':'native_navy_home','block':'navy_home_native','features':{HOME:'navy_home_port'}},
 'air_transfer':{'operation':transfer.OPERATION,'flag':'native_air_transfer','block':AIR_TRANSFER_BLOCK,'features':{TRANSFER:'air_base_transfer'}},
 'air_army_attachment':{'operation':attachment.OPERATION,'flag':attachment.FLAG,'block':attachment.BLOCK,'features':attachment.FEATURES},
 'air_transfer_cancel':{'operation':transfer_cancel.OPERATION,'flag':transfer_cancel.FLAG,'block':transfer_cancel.BLOCK,
                        'features':{transfer_cancel.KIND:'in_transit_cancel'}},
 'air_operations':{'operation':'native_air_operations_v5','flag':'native_air_operations','block':'air_operations_native',
                   'features':{PERIOD:'air_period_set',INTENSITY:'air_intensity_set'},
                   'required_features':('air_period_set',)},
 'air_lifecycle':{'operation':'native_air_lifecycle_v2','flag':'native_air_lifecycle','block':'air_lifecycle_native',
                  'features':{SPLIT:'air_split_half',MERGE:'air_same_pool_consolidate',DISBAND:'air_full_wing_disband',DEPLOY:deployment.FEATURE},
                  'required_features':('air_split_half','air_same_pool_consolidate')},
 'navy_operations':{'operation':'native_navy_operations_v6b','flag':'native_navy_operations','block':'navy_operations_native','features':{REINFORCE:'navy_auto_reinforcement',REPAIR:'navy_repair_mode',SPLIT_REPAIR:'navy_split_repair_policy'}}}
FLAGS=tuple(v['flag']for v in DOMAINS.values())
BLOCKS=tuple(v['block']for v in DOMAINS.values())


def ground_command_baseline(block, tag, date_raw, wing_id):
    if block.get(GROUND_VERSION) != 1:
        return {}
    bound = transfer.stationary_ground_wing(block, tag, date_raw, wing_id)
    return {GROUND_BASELINE: {'date_raw': date_raw, **bound}}


def verify_ground_command(raw, tag, action):
    source = action[GROUND_BASELINE]
    bound = {key: source[key] for key in ('wing_handle', 'base_handle')}
    return transfer.verify_stationary_ground_wing(raw, tag, source['date_raw'], action['wing_id'], bound)


def verify_saved_setting(kind, args, parsed, observed):
    if module := MULTI_KIND_SETTINGS.get(kind):
        return module.saved_checks(kind, args, parsed, observed=observed)
    if kind in {NAVAL_MOVEMENT, NAVAL_SHIP_REPAIR, NAVAL_DOCK_QUEUE, NAVAL_DOCK_LAST, NAVAL_DOCK_RETURN, NAVAL_REPAIR_PORT, ARMY_EXERCISE}:
        return supply_module(kind).saved_checks(args, parsed, observed=observed)
    return supply_module(kind).saved_checks(args, parsed)


def matches_setting_receipt(kind, args, receipt, *, posted):
    if kind == TRANSFER:
        return transfer.matches_receipt(args, receipt, posted=posted)
    if kind==transfer_cancel.KIND:
        return transfer_cancel.matches_receipt({key:args[key] for key in transfer_cancel.FIELDS},receipt,posted=posted)
    if kind in attachment.FIELDS:
        return attachment.matches_receipt(kind,{key:args[key] for key in attachment.FIELDS[kind]},receipt,posted=posted)
    if module := MULTI_KIND_SETTINGS.get(kind):
        return module.matches_receipt(kind, args, receipt, posted=posted)
    return supply_module(kind).matches_receipt(args, receipt, posted=posted)


def domain(kind):
    return next(v for v in DOMAINS.values()if kind in v['features'])


def ready(status,kind=None):
    if kind==transfer_cancel.KIND or (kind is None and isinstance(status,dict) and status.get('operation')==transfer_cancel.OPERATION):
        return transfer_cancel.ready(status)
    if kind in attachment.FIELDS or (kind is None and isinstance(status,dict) and status.get('operation')==attachment.OPERATION):
        return attachment.ready(status,kind)
    choices=[domain(kind)]if kind is not None else list(DOMAINS.values())
    if kind in MULTI_KIND_SETTINGS:
        return MULTI_KIND_SETTINGS[kind].ready(status, kind)
    if kind is None and any(module.ready(status) for module in MULTI_KIND_MODULES):
        return True
    return any(isinstance(status,dict)and status.get('operation')==d['operation']and status.get('experimental')is False
        and all(status.get(k)is True for k in ('ready','abi_ready','live_validated','normal_command_queue'))
        and all(status.get(f)is True for f in ([d['features'][kind]]if kind else d.get('required_features',d['features'].values())))for d in choices)


def list_wire(domain_spec, tag, date_raw=None):
    if domain_spec['operation'] in {province.OPERATION, province.SUPPLY_OPERATION, doctrine.OPERATION, factory.OPERATION, repair_priority.OPERATION,
                                    stockpile_conversion.OPERATION, naval_amount.OPERATION, naval_deployment.OPERATION,
                                    area_defense_two.OPERATION}:
        return f'list {tag} {date_raw}'
    return f'list {tag}'


def state(raw,tag,date_raw=None):
    if isinstance(raw,dict) and raw.get('operation')==transfer_cancel.OPERATION:
        return transfer_cancel.state(raw,tag,date_raw)
    if isinstance(raw,dict) and raw.get('operation')==attachment.OPERATION:
        return attachment.state(raw,tag,date_raw)
    if isinstance(raw, dict) and (module := SAVED_BY_OPERATION.get(raw.get("operation"))):
        return module.state(raw, tag, date_raw)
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



def merge_wing_facts(raw, country, date_raw):
    if (raw.get("operation") != MERGE_EXPERIENCE_OPERATION or raw.get("country") != country
            or raw.get("date_raw") != date_raw or any(raw.get(key) is not True for key in ("ok", "paused", "played"))
            or not isinstance(raw.get("wings"), list)):
        raise ValueError("wrong current player and date for stock merge capacity")
    facts = {}
    for row in raw["wings"]:
        handle = _handle(row.get("handle"), "merge wing handle")
        base = _handle(row.get("base_handle"), "merge wing base")
        count = _int(row.get("count"), "aircraft count", 0x7fffffff)
        capacity = _int(row.get("capacity"), "wing capacity", 0x7fffffff)
        experience = _int(row.get("experience_raw"), "merge flight experience", 0x7fffffffffffffff)
        if handle in facts or not count or not capacity:
            raise ValueError("wrong or duplicate stock wing merge facts")
        facts[handle] = {"base_handle": base, "count": count, "capacity": capacity, "experience_raw": experience}
    return facts


def _xp_raw(value):
    points = Decimal(str(0 if value is None else value)) * 100000
    if not points.is_finite() or points < 0 or points != points.to_integral_value():
        raise ValueError("saved wing experience is not an exact native fixed-point value")
    return int(points)


def mixed_merge_quote(handles, private, saved):
    ids = [int(_handle(handle, "merge wing handle"), 16) >> 32 for handle in handles]
    wings = [saved[wing_id] for wing_id in ids]
    if len({row["pool_id"] for row in wings}) != 1:
        raise ValueError("consolidation requires the same native equipment pool")
    if len({row["wing"].get("experience") for row in wings}) == 1:
        return None  # Same-experience callers keep their original contract.
    if len(wings) != 2 or len(set(ids)) != 2 or "merge_wing_facts" not in private:
        raise ValueError("different experience requires stock capacity quotes for two grounded wings")
    facts = private["merge_wing_facts"]
    selected = [facts.get(handle) for handle in handles]
    if any(not fact or fact["count"] != row["wing"]["count"]
           or int(fact["base_handle"], 16) >> 32 != row["base_id"]
           or fact["experience_raw"] != _xp_raw(row["wing"].get("experience"))
           for row, fact in zip(wings, selected)) or selected[0]["base_handle"] != selected[1]["base_handle"]:
        raise ValueError("stock merge quote does not match the saved grounded wings")
    total = sum(fact["count"] for fact in selected)
    if total > selected[0]["capacity"]:
        raise ValueError("all aircraft must fit in the selected surviving wing")
    experience = sum(fact["count"] * fact["experience_raw"] for fact in selected) // total
    return {"survivor_id": ids[0], "total": total, "expected_experience_raw": experience,
            "facts": dict(zip(handles, selected))}


def check_mixed_merge_baseline(args, call):
    tag = args["native_state"]["country"]
    date_raw = args["expected_date"]
    private = read_private_evidence(args["private_evidence"], tag, date_raw)
    quote = mixed_merge_quote(args["wing_handles"], private, air_wings(private_parsed(private), tag))
    if quote is not None:
        latest = merge_wing_facts(call(MERGE_EXPERIENCE_OPERATION, f"list {tag} {date_raw}"), tag, date_raw)
        if any(latest.get(handle) != fact for handle, fact in quote["facts"].items()):
            raise ValueError("stock merge capacity, experience or aircraft count changed before Post")


def write_private_evidence(parsed,tag,date_raw,path,*,source_save=None,merge_quotes=None):
    """Reuse the capture's one parsed matching save; seal its private evidence."""
    own=parsed['countries'][tag]
    stock=own.get('production',{}).get('equipments')
    if stock is None or tag not in parsed.get('strategic_air',{}):raise ValueError('matching save lacks complete air/stock material')
    base_ids={ident(pool.get('air_base'))for pool in many(parsed['strategic_air'][tag].get('air_wing_pool'))}
    own_bases=[copy.deepcopy(base)for base in many(parsed['strategic_air'].get('air_base'))if ident(base.get('id'))in base_ids]
    value={'schema':'iron.air-lifecycle-private.v1','country':tag,'date':parsed['date'],'date_raw':date_raw,
           'air':copy.deepcopy(parsed['strategic_air'][tag]),'air_bases':own_bases,'stock':copy.deepcopy(stock)}
    if source_save is not None:value['source_save_path']=str(Path(source_save).resolve())
    if merge_quotes is not None:
        value['merge_wing_facts'] = merge_wing_facts(merge_quotes, tag, date_raw)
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
    if kind==transfer_cancel.KIND:return transfer_cancel.bind(target,block,tag,date_raw)
    if kind in attachment.FIELDS:return attachment.bind(kind,target,block,tag,date_raw)
    if kind==TRANSFER:return transfer.bind(target,block,tag,date_raw)
    if kind==HOME:return home.bind(target,block,tag,date_raw)
    if module := MULTI_KIND_SETTINGS.get(kind):
        return module.bind(kind, target, block, tag, date_raw)
    if kind in SUPPLY_SETTINGS:return supply_module(kind).bind(target,block,tag,date_raw)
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
        if kind==DEPLOY:
            args.update(deployment.bind(target,block))
        if kind==MERGE:
            mixed_merge_quote(target['wing_handles'], material, saved)
    payload(tag,kind,args,build=True)
    if kind in AIR_POLICY_FIELDS:
        key='period' if kind==PERIOD else 'intensity'
        if _one(s['wings'],args['wing_handle'])[AIR_POLICY_FIELDS[kind]]==args[key]:
            raise ValueError('wing policy already set')
    if kind in (REINFORCE,REPAIR,SPLIT_REPAIR):
        _,task=_task(s,args['task_force_handle']);field={REINFORCE:'auto_reinforce',REPAIR:'repair_mode',SPLIT_REPAIR:'split_repair'}[kind]
        value=args['mode']if kind==REPAIR else args['enabled']
        if task[field]==value:raise ValueError('navy policy already set')
    return args


def payload(tag,kind,args,*,build=False):
    if kind not in FIELDS or set(args)!=FIELDS[kind]:raise ValueError('wrong sea/air action fields')
    if kind==transfer_cancel.KIND:return transfer_cancel.payload(tag,args,build=build)
    if kind in attachment.FIELDS:return attachment.payload(kind,tag,args,build=build)
    if kind==TRANSFER:return transfer.payload(tag,args,build=build)
    if kind==HOME:return home.payload(tag,args,build=build)
    if module := MULTI_KIND_SETTINGS.get(kind):
        return module.payload(tag, kind, args, build=build)
    if kind in SUPPLY_SETTINGS:return supply_module(kind).payload(tag,args,build=build)
    s=state(args['native_state'],tag,args['expected_date'])
    if kind in AIR_POLICY_FIELDS:
        key='period' if kind==PERIOD else 'intensity'
        value=air_prepare(tag,args['expected_date'],_one(s['wings'],args['wing_handle']),AIR_POLICY_FIELDS[kind],args[key],post=not build)
    elif kind==DEPLOY:
        read_private_evidence(args['private_evidence'],tag,args['expected_date'])
        return domain(kind)['operation'],deployment.payload(tag,{**args,'native_state':s},build=build)
    elif kind in LIFECYCLE:
        selection=args['wing_handles'] if kind==MERGE else [args['wing_handle']]
        command={SPLIT:'split',MERGE:'merge',DISBAND:'disband'}[kind]
        value=lifecycle_prepare(tag,args['expected_date'],s['wings'],command,selection,post=not build)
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
    if kind==transfer_cancel.KIND:
        if transfer_cancel.state(current,args['native_state']['country'],args['expected_date'])!=args['native_state']:
            raise ValueError('own transfer cancellation inventory changed')
        return
    if kind in attachment.FIELDS:
        if attachment.state(current,args['native_state']['country'],args['expected_date'])!=args['native_state']:
            raise ValueError('own wing and army attachment inventory changed')
        return
    if kind==TRANSFER:return transfer.baseline(args,current)
    if kind==HOME:return home.baseline(args,current)
    if module := MULTI_KIND_SETTINGS.get(kind):
        return module.baseline(kind, args, current)
    if kind in SUPPLY_SETTINGS:return supply_module(kind).baseline(args,current)
    before=state(args['native_state'],current['country'],args['expected_date']);current=state(current,current['country'],args['expected_date'])
    if kind in LIFECYCLE:
        if before!=current:raise ValueError('complete air lifecycle inventory changed')
    elif kind in AIR_POLICY_FIELDS:
        if {w['handle']for w in before['wings']}!={w['handle']for w in current['wings']}or _one(before['wings'],args['wing_handle'])!=_one(current['wings'],args['wing_handle']):raise ValueError('wing policy baseline changed')
    else:
        f,t=_task(before,args['task_force_handle']);g,u=_task(current,args['task_force_handle'])
        if f['handle']!=g['handle']or [x['handle']for x in f['task_forces']]!=[x['handle']for x in g['task_forces']]or t!=u:raise ValueError('navy policy baseline changed')


def validate_navy_mutation_batch(kinds):
    navy = [kind for kind in kinds if kind.startswith('navy.')]
    guarded = {NAVAL_ENGAGEMENT, NAVAL_REPAIR_ORDER, NAVAL_REPAIR_PORT, NAVAL_MOVEMENT, NAVAL_SHIP_REPAIR,
               NAVAL_DOCK_QUEUE, NAVAL_DOCK_LAST, NAVAL_DOCK_RETURN, *navy_exercise.FIELDS, *fleet_org.FIELDS, *ship_org.FIELDS}
    if len(navy) > 1 and guarded.intersection(navy):
        raise ValueError('A navy action with full task-force inventory proof requires a separate frozen navy batch')


def validate_air_training_batch(kinds):
    air = [kind for kind in kinds if kind.startswith('air.')]
    if air_training.KIND in air and len(air) > 1:
        raise ValueError('Air training with an exact wing inventory requires a separate frozen air batch')
    if len(air) > 1 and air_reinforcement.FIELDS.keys() & set(air):
        raise ValueError('Wing reinforcement with exact settings requires a separate frozen air batch')
    if bombing.KIND in air and len(air) > 1:
        raise ValueError('Bombing priorities with exact settings require a separate frozen air batch')


def validate_construction_queue_batch(kinds):
    kinds = list(kinds)
    if set(kinds) & (province.FIELDS.keys() | factory.FIELDS.keys() | repair_priority.FIELDS.keys()):
        from native_logistics_construction_actions import FIELDS as logistics
        if sum(kind.startswith('construction.') or kind in province.FIELDS or kind in logistics for kind in kinds) > 1:
            raise ValueError('A construction action with a full queue baseline needs a separate frozen construction batch')


def validate_scientist_focus_batch(kinds):
    kinds = list(kinds)
    science = scientist.FIELDS.keys() | PROJECT_SETTINGS.keys()
    if 'focus.select' in kinds and science.intersection(kinds):
        raise ValueError('Research facility actions bind political power; focus selection needs a separate frozen batch')
    if PROJECT_SETTINGS.keys() & set(kinds) and sum(kind in science for kind in kinds) > 1:
        raise ValueError('Special project actions need a separate frozen facility and scientist batch')


def validate_production_inventory_batch(kinds):
    kinds = list(kinds)
    if set(kinds) & {stockpile_conversion.SET, naval_amount.SET, naval_deployment.PORT} and (
            sum(kind.startswith('production.') for kind in kinds) > 1
            or any(kind.startswith(('recruitment.', 'division_template.in_use.')) for kind in kinds)):
        raise ValueError('This action needs a separate frozen production and equipment batch')


def validate_army_inventory_batch(kinds):
    kinds = list(kinds)
    if set(kinds) & ({ARMY_EXERCISE} | area_defense.FIELDS.keys() | area_defense_two.FIELDS.keys()) and sum(
            kind.startswith(("army.", "army_group.", "division.", "commander.")) for kind in kinds) > 1:
        raise ValueError("Army exercise or area defense requires a separate frozen army batch")


def resources(kind,args):
    if kind==transfer_cancel.KIND:return transfer_cancel.resources(args)+[('air.transfer_cancel_inventory',None)]
    if kind in attachment.FIELDS:
        return attachment.resources(kind,args)+[('army.organization',None),('air.army_attachment_inventory',None)]
    if module := MULTI_KIND_SETTINGS.get(kind):
        return module.resources(kind, args)
    if kind==SUPPLY_PRIORITY:return [("supply.transport.priority","national")]
    if kind==EQUIPMENT_PRIORITIES:return [("equipment.priority.inventory","national")]
    if kind in (NAVAL_DOCK_QUEUE,NAVAL_DOCK_LAST,NAVAL_DOCK_RETURN):
        return [('navy.command',int(args['task_force_handle'],16)>>32), ('navy.dock.queue', None)]
    if kind==NAVAL_SHIP_REPAIR:
        return [('navy.command',int(args['task_force_handle'],16)>>32), ('navy.ship.repair.inventory', None)]
    if kind==NAVAL_MOVEMENT:
        return [('navy.command',int(args['task_force_handle'],16)>>32), ('navy.movement.inventory', None)]
    if kind in (NAVAL_REPAIR_ORDER,NAVAL_REPAIR_PORT):
        return [('navy.command',int(args['task_force_handle'],16)>>32), ('navy.repair.inventory', None)]
    if kind==NAVAL_ENGAGEMENT:
        return [('navy.command',int(args['task_force_handle'],16)>>32), ('navy.engagement.inventory', None)]
    if kind==LAND_EQUIPMENT_PRIORITY:
        scoped = [('recruitment', None), ('equipment_inventory', None)] if args['setting']=='recruitment' else [('army.organization', None)]
        return [('land.equipment.priority', None), *scoped]
    if kind in {ARMY_MOTORIZATION, ARMY_EXERCISE}:return [("army.organization",None)]
    if kind in SUPPLY_SETTINGS:return [("supply.node.setting",":".join(map(str,args["node_key"])))]
    if kind==HOME:
        f=home.fleet(args['native_state'],args['fleet_handle'])
        return [('navy.command',int(t['handle'],16)>>32)for t in f['task_forces']]+[('navy.parent_fleet.regions',int(f['handle'],16)>>32)]
    if kind in LIFECYCLE:
        resources=[('air.command',int(w['handle'],16)>>32) for w in args['native_state']['wings']]
        if kind in (DISBAND,DEPLOY):resources.append(('equipment_inventory',None))
        return resources
    if kind in AIR_POLICY_FIELDS or kind==TRANSFER:return [('air.command',int(args['wing_handle'],16)>>32)]
    return [('navy.command',int(args['task_force_handle'],16)>>32)]


def created_wing(args,current):
    new={w['handle']for w in current['wings']}-{w['handle']for w in args['native_state']['wings']}
    return next(iter(new))if len(new)==1 else None


def effect(kind,args,current,*,before=None,after_clock=False,created_handle=None,verified_target=None):
    try:current=state(current,args['native_state']['country'])
    except (KeyError,ValueError,TypeError):return False
    if kind==transfer_cancel.KIND:
        try:return transfer_cancel.effect({key:args[key] for key in transfer_cancel.FIELDS},current,after_clock=after_clock)
        except ValueError:return False
    if kind in attachment.FIELDS:
        try:return attachment.effect(kind,{key:args[key] for key in attachment.FIELDS[kind]},current,after_clock=after_clock)
        except ValueError:return False
    if kind==TRANSFER:return transfer.effect(args,current,before=before,after_clock=after_clock,verified_target=verified_target)
    if kind==HOME:return home.effect(args,current,before=before,after_clock=after_clock,verified_target=verified_target)
    if module := MULTI_KIND_SETTINGS.get(kind):
        return module.effect(kind, args, current, before=before, after_clock=after_clock,
                               verified_target=verified_target)
    if kind in SUPPLY_SETTINGS:return supply_module(kind).effect(args,current,before=before,after_clock=after_clock,verified_target=verified_target)
    if not after_clock and current['date_raw']!=args['expected_date']:return False
    original=copy.deepcopy(before or args['native_state'])
    if kind==DISBAND:
        removed=args['wing_handle']
        absent=all(w['handle']!=removed for w in current['wings'])
        if after_clock:
            return absent and verified_target=={'removed_wing_handle':removed}
        original['wings']=[w for w in original['wings'] if w['handle']!=removed]
        original['mission_inventory']=[m for m in original['mission_inventory'] if m['handle']!=removed]
        return absent and all(current[key]==original[key] for key in ('wings','mission_inventory'))
    if after_clock:
        if kind in AIR_POLICY_FIELDS:
            key='period' if kind==PERIOD else 'intensity'
            return any(w['handle']==args['wing_handle'] and w[AIR_POLICY_FIELDS[kind]]==args[key] for w in current['wings'])
        if kind in (REINFORCE,REPAIR,SPLIT_REPAIR):
            try:_,t=_task(current,args['task_force_handle'])
            except ValueError:return False
            return t[{REINFORCE:'auto_reinforce',REPAIR:'repair_mode',SPLIT_REPAIR:'split_repair'}[kind]]==(args['mode']if kind==REPAIR else args['enabled'])
        if not isinstance(verified_target,dict)or not verified_target:return False
        if kind in CREATES_WING:
            handles={created_handle} if kind==DEPLOY else {args['wing_handle'],created_handle}
            if created_handle is None or set(verified_target)!=handles:return False
        return retention_target(kind,args,current,handles=list(verified_target))==verified_target
    if kind in AIR_POLICY_FIELDS:
        key='period' if kind==PERIOD else 'intensity'
        _one(original['wings'],args['wing_handle'])[AIR_POLICY_FIELDS[kind]]=args[key]
        return current==original
    if kind in (REINFORCE,REPAIR,SPLIT_REPAIR):
        _,t=_task(original,args['task_force_handle']);t[{REINFORCE:'auto_reinforce',REPAIR:'repair_mode',SPLIT_REPAIR:'split_repair'}[kind]]=args['mode']if kind==REPAIR else args['enabled'];return current==original
    old={w['handle']:w for w in original['wings']};new={w['handle']:w for w in current['wings']}
    if kind==DEPLOY:
        created=created_wing(args,current)
        if created is None or not set(old)<=set(new):return False
        old_missions={m['handle']:m for m in original['mission_inventory']}
        new_missions={m['handle']:m for m in current['mission_inventory']}
        return (new[created]['base_handle']==args['base_handle'] and new[created]['destination_handle']=='0x0'
                and new[created]['split_basis']>0 and all(new[k]==v for k,v in old.items())
                and all(new_missions.get(k)==v for k,v in old_missions.items()))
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
    if kind==NAVAL_SHIP_REPAIR:return ship_repair.retention_target(args,current)
    if kind==NAVAL_MOVEMENT:return movement.retention_target(args,current)
    if module := MULTI_KIND_SETTINGS.get(kind):
        return module.retention_target(kind, args, current)
    if kind in SUPPLY_SETTINGS:return supply_module(kind).retention_target(args)
    if kind not in LIFECYCLE:return None
    if kind==DISBAND:return {'removed_wing_handle':args['wing_handle']}
    if handles is None:
        if kind==DEPLOY:handles=[created_wing(args,current)]
        elif kind==SPLIT:handles=[args['wing_handle'],created_wing(args,current)]
        else:handles=[h for h in args['wing_handles'] if h in {w['handle'] for w in current['wings']}]
    wings={w['handle']:w for w in current['wings']};missions={m['handle']:m for m in current['mission_inventory']}
    if any(h not in wings or h not in missions for h in handles):return None
    return {h:{'policy':{k:wings[h][k]for k in('base_handle','destination_handle','daynight','intensity')},'mission':copy.deepcopy(missions[h])}for h in handles}


def saved_checks(kind,args,parsed):
    tag=args['native_state']['country'];before=read_private_evidence(args['private_evidence'],tag,args['expected_date'])
    if kind==SPLIT:
        from native_air_lifecycle_evidence import split_checks
        return json.loads(json.dumps(split_checks(private_parsed(before),parsed,tag,int(args['wing_handle'],16)>>32)))
    if kind==DISBAND:
        from native_air_lifecycle_evidence import disband_checks
        return json.loads(json.dumps(disband_checks(private_parsed(before),parsed,tag,int(args['wing_handle'],16)>>32)))
    if kind==DEPLOY:
        from native_air_lifecycle_evidence import deploy_checks
        return json.loads(json.dumps(deploy_checks(private_parsed(before),parsed,tag,args['target_state_id'],args['wing_definition'])))
    x=air_wings(private_parsed(before),tag);y=air_wings(parsed,tag);selected={int(h,16)>>32 for h in args['wing_handles']};remaining=selected&set(y)
    quote = mixed_merge_quote(args['wing_handles'], before, x)
    mutable_fields = {'count','equipment','manpower'}
    if quote is not None:
        mutable_fields.add('experience')
    def equipment(rows):
        result=Counter()
        for row in rows:
            for e in many(row['wing'].get('equipment',{}).get('equipment')):result[ident(e.get('id'))]+=e['amount']
        return result
    def unchanged_survivor(k):
        strip=lambda row:{field:({f:v for f,v in value.items()if f not in mutable_fields}if field=='wing'else value)for field,value in row.items()}
        return strip(x[k])==strip(y[k])
    checks={'same_date':parsed['date']==before['date'],'stock_unchanged':parsed['countries'][tag]['production']['equipments']==before['stock'],
            'selected_source_retained':int(args['wing_handles'][0],16)>>32 in remaining,'selected_wing_removed':len(remaining)<len(selected),
            'no_new_wing':not(set(y)-set(x)),'unselected_wings_unchanged':all(y.get(k)==v for k,v in x.items()if k not in selected),
            'count_conserved':sum(x[k]['wing']['count']for k in selected)==sum(y[k]['wing']['count']for k in remaining),
            'equipment_conserved':equipment(x[k]for k in selected)==equipment(y[k]for k in remaining),
            'manpower_conserved':sum(x[k]['wing'].get('manpower',0)for k in selected)==sum(y[k]['wing'].get('manpower',0)for k in remaining),
            'survivor_other_fields_unchanged':all(unchanged_survivor(k)for k in remaining)}
    evidence = {}
    if quote is not None:
        survivor = quote['survivor_id']
        actual = y.get(survivor, {}).get('wing', {})
        experience_after = _xp_raw(actual.get('experience')) if actual else None
        checks['exact_mixed_merge'] = remaining == {survivor} and actual.get('count') == quote['total']
        checks['experience_weighted_by_aircraft'] = experience_after == quote['expected_experience_raw']
        evidence.update(expected_experience_raw=quote['expected_experience_raw'], experience_after_raw=experience_after)
    return {'verified':all(checks.values()),'checks':checks,'selected_ids':sorted(selected),'remaining_ids':sorted(remaining),**evidence}


def collections(block,tag,date_raw):
    if block["state"].get("operation")==transfer_cancel.OPERATION:
        return transfer_cancel.collections(block,tag,date_raw)
    if block["state"].get("operation")==attachment.OPERATION:
        return attachment.collections(block,tag,date_raw)
    if module := SAVED_BY_OPERATION.get(block["state"].get("operation")):
        return module.collections(block, tag, date_raw)
    s=state(block['state'],tag,date_raw)
    if s.get('operation')==home.OPERATION:
        return [{'id':f['handle'],**copy.deepcopy(f)}for f in s['fleets']]
    if'wings'in s:
        missions={m['handle']:m for m in s.get('mission_inventory',[])}
        quotes = merge_wing_facts(block['merge_quotes'], tag, date_raw) if 'merge_quotes' in block else {}
        rows = []
        for wing in s['wings']:
            handle = wing['handle']
            row = {'id': handle, **copy.deepcopy(wing), **copy.deepcopy(block.get('wing_labels', {}).get(handle, {}))}
            if handle in missions:
                row['native_mission'] = copy.deepcopy(missions[handle])
            if handle in quotes and handle in block.get('merge_pool_ids', {}):
                fact = quotes[handle]
                if wing['base_handle'] == fact['base_handle'] and wing['split_basis'] == fact['count']:
                    row['stock_merge'] = {'equipment_pool_id': block['merge_pool_ids'][handle],
                                          'capacity': fact['capacity'], 'experience_raw': fact['experience_raw']}
            rows.append(row)
        return rows
    # Native repair_mode is a raw DWORD: observed GER value 5 has no verified label.
    # prepare() binds raw source exactly; only target uses the known write enum.
    labels={0:'never',1:'low',2:'medium',3:'high'}
    return [{'id':t['handle'],'fleet_handle':f['handle'],**copy.deepcopy(t),
             'repair_mode_known':t['repair_mode']in labels,'repair_mode_label':labels.get(t['repair_mode'])}
            for f in s['fleets']for t in f['task_forces']]

