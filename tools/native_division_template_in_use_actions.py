"""Default-off formal10 in-use edits; normal eligibility and exact resource ledger."""
import copy
import native_division_template_edit9 as sdk
import native_division_template_actions as lifecycle

MODULE='division_template_in_use'
FLAG='native_division_template_in_use'
BLOCK='division_template_in_use_native'
OPERATION='native_division_template_edit_v10'
SCHEMA='iron.native-template-edit.v10'
PREFIX='division_template.in_use.'
PROPOSALS={PREFIX+grid+'.'+action: {'template_handle','x','y'} | (set() if action=='remove' else {'definition_id','key'})
           for grid,actions in [('regiment',('remove','add')),('support',('add','replace','remove'))] for action in actions}
FIELDS={kind:fields|{'expected_date','before','quote','catalog'} for kind,fields in PROPOSALS.items()}


def domain(kind):
    if kind not in FIELDS:raise ValueError('Unknown in-use template action')
    return dict(flag=FLAG,block=BLOCK,operation=OPERATION)


def ready(status):
    return (isinstance(status,dict) and status.get('operation')==OPERATION and status.get('experimental') is False
            and status.get('scope')=='normally_editable_own_templates_existing_regiment_column_group'
            and all(status.get(k) is True for k in ('ready','abi_ready','live_validated','normal_command_queue','exact_q15_xp','normal_country_slot_catalog')))


def enabled(block):return isinstance(block,dict) and block.get('enabled') is True and ready(block.get('capabilities'))


def _legacy(raw):
    result=copy.deepcopy(raw);result.update(operation=sdk.OPERATION,schema=sdk.SCHEMA)
    for row in result['templates']:row['local_edit9_scope_eligible']=row.pop('local_edit10_scope_eligible')
    return result


def _quote(raw):
    result=copy.deepcopy(raw);result['operation']=sdk.OPERATION;return result


def _native(raw,tag,date):
    if not isinstance(raw,dict) or raw.get('operation')!=OPERATION or raw.get('schema')!=SCHEMA:raise ValueError('Formal10 identity required')
    sdk.state(_legacy(raw),tag,date);return copy.deepcopy(raw)


def collect(call,tag,date,parsed):
    return dict(state=call(OPERATION,f'list {tag} {date}'),saved=lifecycle.saved_ledger(parsed,tag),saved_date_raw=date)


def state(block,tag,date_raw=None):
    raw=block.get('state',{});date=raw.get('date_raw') if date_raw is None else date_raw
    native=_native(raw,tag,date);result=lifecycle.bind_saved(native,block.get('saved'),tag,date,block.get('saved_date_raw'))
    for unit in native['units']:
        h=int(unit['unit_handle'],16);saved=result['saved']['units'].get(f'{h>>32}:{h&0xffffffff}')
        if saved is None:raise ValueError('Missing independent saved unit association')
        primary=lifecycle.sdk._saved_identity(saved.get('division_template_id'))
        if int(unit['primary_template_handle'],16)!=(primary[0]<<32|primary[1]):raise ValueError('Native/saved unit primary template differs')
        secondary=int(unit['secondary_template_handle'],16)
        if secondary and (secondary>>32,secondary&0xffffffff) not in [lifecycle.sdk._saved_identity(v) for k,v in saved.items() if 'template' in k and k!='division_template_id']:
            raise ValueError('Native/saved unit secondary template differs')
    return result


def _parts(kind):
    if kind not in FIELDS:raise ValueError('Unknown in-use edit')
    grid,action=kind[len(PREFIX):].split('.')
    return (0 if grid=='regiment' else 1),action


def _catalog_for(block,target,kind):
    grid,action=_parts(kind)
    if action=='remove':return None
    rows=[r for r in block.get('catalogs',[]) if all(r.get(k)==v for k,v in dict(template_handle=target['template_handle'],kind=grid,x=target['x'],y=target['y']).items())]
    if len(rows)!=1:raise ValueError('Actual normal slot catalog is required')
    return copy.deepcopy(rows[0])


def prepare_quote(kind,target,block,tag,date,call):
    if not enabled(block):raise ValueError('In-use template flag is off')
    result=copy.deepcopy(block);grid,action=_parts(kind)
    if action!='remove':
        _,wire=sdk.catalog_payload(_legacy(state(block,tag,date)['native']),tag,date,target['template_handle'],grid,target['x'],target['y'])
        response=call(OPERATION,wire)
        sdk.catalog(_legacy(block['state']),tag,date,target['template_handle'],grid,target['x'],target['y'],_quote(response))
        result['catalogs']=[response]
    return result


def quote_payload(tag,kind,target,block,date):
    if kind not in FIELDS or set(target)!=PROPOSALS[kind] or not enabled(block):raise ValueError('Explicit in-use template opt-in/fields required')
    current=state(block,tag,date);grid,action=_parts(kind);catalog=_catalog_for(block,target,kind)
    definition=None if action=='remove' else dict(definition_id=target['definition_id'],key=target['key'])
    if catalog is not None:definition=next((r for r in catalog['offered'] if r['definition_id']==target['definition_id'] and r['key']==target['key']),None)
    if action!='remove' and definition is None:raise ValueError('Selected ID/key not actually offered')
    _,wire=sdk.payload(_legacy(current['native']),tag,date,target['template_handle'],grid,target['x'],target['y'],action,definition,offered=_quote(catalog) if catalog is not None else None)
    return OPERATION,wire


def receipt_ready(receipt,kind,*,posted,template_handle=None,quote=None):
    if (kind not in FIELDS or not isinstance(receipt,dict) or receipt.get('operation')!=OPERATION or receipt.get('ok') is not True
            or receipt.get('experimental') is not False or receipt.get('posted') is not posted
            or any(receipt.get(k) is not True for k in ('normal_constructor_verified','normal_save_gate','probe_snapshot_unchanged','can_execute'))
            or receipt.get('fixed_point_scale')!=100000 or type(receipt.get('army_xp_cost_raw')) is not int or receipt['army_xp_cost_raw']<0):return False
    if template_handle is not None and receipt.get('template_handle')!=template_handle:return False
    if quote is not None and any(receipt.get(k)!=quote.get(k) for k in ('template_handle','name','snapshot_guard','army_xp_before_raw','army_xp_cost_raw','army_xp_reverse_cost_raw','edit','draft_regiments','draft_support','draft_regimental_support')):return False
    return True


def bind(kind,target,block,tag,date,quote):
    quote_payload(tag,kind,target,block,date)
    args=dict(copy.deepcopy(target),expected_date=date,before=state(block,tag,date),quote=copy.deepcopy(quote),catalog=_catalog_for(block,target,kind))
    payload(tag,kind,args,build=True);return args


def payload(tag,kind,args,*,build=False):
    if kind not in FIELDS or set(args)!=FIELDS[kind]:raise ValueError('Wrong in-use template fields')
    raw=_native(args['before']['native'],tag,args['expected_date']);grid,action=_parts(kind);catalog=args['catalog']
    if not receipt_ready(args['quote'],kind,posted=False,template_handle=args['template_handle']):raise ValueError('Verified formal10 normal quote required')
    definition=None
    if action!='remove':
        if catalog is None:raise ValueError('Frozen actual catalog missing')
        definition=next((r for r in catalog['offered'] if r['definition_id']==args['definition_id'] and r['key']==args['key']),None)
        if definition is None:raise ValueError('Frozen actual offered ID/key absent')
    parameters=(_legacy(raw),tag,args['expected_date'],args['template_handle'],grid,args['x'],args['y'],action,definition)
    options=dict(offered=_quote(catalog) if catalog else None)
    _,post=sdk.payload(*parameters,**options,post=True,quote=_quote(args['quote']))
    if build:_,post=sdk.payload(*parameters,**options)
    return OPERATION,post


def baseline(kind,args,current):
    payload(current['native']['country'],kind,{k:args[k] for k in FIELDS[kind]},build=True)
    if current!=args['before']:raise ValueError('Complete frozen in-use template/save baseline changed')


def resources(kind,args):return lifecycle.resources(kind,args)


def _parsed(value,tag):
    def records(name):return [dict(copy.deepcopy(row),id=dict(zip(('id','type'),map(int,k.split(':'))))) for k,row in value[name].items()]
    return dict(date=value['date'],division_templates=dict(division_template=records('templates')),countries={tag:dict(units=dict(division=records('units')),production=dict(equipments=value['stockpile']),manpower=value['manpower'],deployment=value['deployment'],experience_status=value['experience'])})


def impact(kind,args,before,current,*,after_clock=False):
    target=args['template_handle'];tag=before['native']['country'];quote=_quote(args['quote'])
    if after_clock:
        old={r['template_handle']:r for r in before['native']['templates']};new={r['template_handle']:r for r in current['native']['templates']}
        expected=copy.deepcopy(old);expected[target].update(sdk._draft(old[target],quote['edit'],quote))
        fields=('name','owner_index','regiments','support','regimental_support')
        checks=dict(same_template_inventory=old.keys()==new.keys(),all_template_configurations_retained=all(i in new and all(new[i].get(k)==row.get(k) for k in fields) for i,row in expected.items()))
        return dict(verified=all(checks.values()),checks=checks,updated_template_handle=target,resource_effects_verified=False,resource_scope='same_template_instance_after_clock_not_resource_ledger')
    native=sdk.native_effect(_legacy(before['native']),_legacy(current['native']),tag,args['expected_date'],target,quote,offered=_quote(args['catalog']) if args['catalog'] else None)
    identity=tuple(map(int,before['saved_identities'][target].split(':')))
    saved=sdk.saved_effect(_parsed(before['saved'],tag),_parsed(current['saved'],tag),tag,identity,quote)
    checks=dict(complete_native_update_and_q15=native,**saved['checks'])
    return dict(verified=all(checks.values()),checks=checks,saved_effect=saved,updated_template_handle=target,
                resource_effects_verified=saved['resource_effects_verified'],actual_allocation_changed=saved['actual_allocation_changed'],
                equipment_ledger=saved['equipment_ledger'],manpower_ledger=saved['manpower_ledger'])


def effect(kind,args,current,*,before=None,after_clock=False,created_handle=None):return impact(kind,args,before or args['before'],current,after_clock=after_clock)['verified']
def build_ready(receipt,kind,args):return receipt_ready(receipt,kind,posted=False,template_handle=args['template_handle'],quote=args['quote'])


def collections(block,tag,date):
    current=state(block,tag,date)
    templates=[dict(copy.deepcopy(r),id=r['template_handle'],country=tag,date_raw=date,scope='normal_editable_own_including_used',xp_cost_raw=None,quote='normal_per_selected_slot',resource_effects_verified=False) for r in current['native']['templates']]
    candidates=[]
    for catalog in block.get('catalogs',[]):
        sdk.catalog(_legacy(current['native']),tag,date,catalog['template_handle'],catalog['kind'],catalog['x'],catalog['y'],_quote(catalog))
        for row in catalog['offered']:
            candidates.append(dict(copy.deepcopy(row),id=f"{catalog['template_handle']}:{catalog['kind']}:{catalog['x']}:{catalog['y']}:{row['definition_id']}",template_handle=catalog['template_handle'],kind=catalog['kind'],x=catalog['x'],y=catalog['y'],source_key=catalog['source_key'],source='normal_slot_catalog'))
    return dict(native_division_template_in_use=templates,native_division_template_in_use_candidates=candidates,native_division_template_in_use_units=[dict(copy.deepcopy(r),id=r['unit_handle'],country=tag,date_raw=date) for r in current['native']['units']])
