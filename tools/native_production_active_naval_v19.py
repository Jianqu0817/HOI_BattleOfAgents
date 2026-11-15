"""Formal active no-MIO naval lifecycle, normal commands only.

Same-definition retention, MIO and refit writes remain outside this operation.
"""
import copy
from decimal import Decimal
from native_production_lifecycle import _tag,_date,_handle,_nonnegative,_request_id
OPERATION='native_production_active_naval_v19'
MODEL,REMOVE='production.naval.active.model','production.naval.active.remove'

def snapshot(raw):
    if raw.get('ok')is not True:raise ValueError('complete native production snapshot unavailable')
    return copy.deepcopy(raw['snapshot'])

def bind(kind,line_handle,state,target_variant=None):
    if kind not in (MODEL,REMOVE):raise ValueError('unsupported active naval action')
    if state.get('paused')is not True or state.get('played')is not True:raise ValueError('current paused played country required')
    handle=_handle(line_handle,57,'naval line')
    rows=[row for row in state.get('lines',[])if row['handle']==handle]
    if len(rows)!=1:raise ValueError('source naval line absent or ambiguous')
    line=rows[0];work=line.get('naval_work')or{};assignment=line.get('manufacturer_assignment')or{}
    if work.get('known')is not True or assignment.get('known')is not True or assignment.get('handle')is not None:
        raise ValueError('verified work and explicit no-MIO assignment required')
    if line.get('active_factories',0)<=0 or work['produced_raw']<0 or work['unit_cost_raw']<=0:
        raise ValueError('requires actual active dockyards and nonnegative invested work')
    args=dict(expected_date=state['date_raw'],line_handle=handle,expected_priority=line['priority'],expected_requested=line['requested_factories'],
        expected_active=line['active_factories'],expected_variant=_handle(line['equipment_variant']['handle'],70,'source variant'),
        expected_produced_raw=work['produced_raw'],expected_unit_cost_raw=work['unit_cost_raw'],expected_reserved_manpower=work['reserved_manpower'])
    if kind==MODEL:
        args['target_variant']=_handle(target_variant,70,'target variant')
        if args['target_variant']==args['expected_variant']:raise ValueError('target model is already selected')
    payload(state['country'],kind,args,build=True)
    return args

def _int64(value):
    if type(value)is not int or not 0<=value<=0x7fffffffffffffff:raise ValueError('nonnegative signed64 work guard required')
    return value

def payload(country,kind,args,*,build=False):
    if kind not in (MODEL,REMOVE):raise ValueError('unsupported active naval action')
    expected={'expected_date','line_handle','expected_priority','expected_requested','expected_active','expected_variant','expected_produced_raw','expected_unit_cost_raw','expected_reserved_manpower'}|({'target_variant'}if kind==MODEL else set())
    if set(args)!=expected:raise ValueError('wrong active naval fields')
    stage='build'if build else'post';verb='naval_model'if kind==MODEL else'naval_remove'
    wire=f"{verb}_{stage} {_tag(country)} {_date(args['expected_date'])} {_handle(args['line_handle'],57,'line')} {_nonnegative(args['expected_priority'],'priority')} {_nonnegative(args['expected_requested'],'requested')} {_nonnegative(args['expected_active'],'active')} {_handle(args['expected_variant'],70,'source variant')}"
    if args['expected_active']<=0:raise ValueError('active dockyards required')
    if args['expected_unit_cost_raw']<=0:raise ValueError('positive unit cost required')
    if kind==MODEL:wire+=' '+_handle(args['target_variant'],70,'target variant')
    wire+=f" {_int64(args['expected_produced_raw'])} {_int64(args['expected_unit_cost_raw'])} {_nonnegative(args['expected_reserved_manpower'],'reserved manpower')}"
    return OPERATION,wire

class NativeProductionActiveNavalV19:
    def __init__(self,game):self.game=game
    def _call(self,wire,request_id):return self.game.call(OPERATION,wire,request_id=_request_id(request_id))
    def status(self,*,request_id):return self._call('status',request_id)
    def inspect(self,country,*,request_id):return self._call('list '+_tag(country),request_id)
    def models(self,country,*,request_id):return self._call('models '+_tag(country),request_id)
    def action(self,country,kind,args,*,request_id,post=False):
        if type(post)is not bool:raise ValueError('post must be boolean')
        _,wire=payload(country,kind,args,build=not post)
        return self._call(wire,request_id)

def compare_effect(kind,args,before,after):
    """Full inventory effect and explicit sunk-work accounting; not an XP/stock audit."""
    if bind(kind,args['line_handle'],before,args.get('target_variant'))!=args:return {'verified':False,'error':'source work baseline differs from guarded request'}
    old={r['handle']:r for r in before['lines']};new={r['handle']:r for r in after['lines']};source=args['line_handle']
    if len(old)!=before['queue_count'] or len(new)!=after['queue_count'] or source not in old:return {'verified':False}
    for handle,row in old.items():
        if handle==source:continue
        expected=copy.deepcopy(row)
        if kind==REMOVE:expected['priority']-=expected['priority']>args['expected_priority']
        if new.get(handle)!=expected:return {'verified':False,'error':'unrelated production line changed'}
    if before.get('political_power_raw')!=after.get('political_power_raw'):return {'verified':False,'error':'political power changed'}
    if kind==REMOVE:
        good=source not in new and len(new)==len(old)-1
        return dict(verified=good,discarded_work_raw=args['expected_produced_raw']if good else None,work_scale=100000,
            released_reserved_manpower_expected=args['expected_reserved_manpower'],actual_manpower_pool_change=None,industrial_refund_status='not_inferred')
    line=new.get(source);work=(line or{}).get('naval_work')or{};assignment=(line or{}).get('manufacturer_assignment')or{}
    good=(set(new)==set(old) and line is not None and line['equipment_variant']['handle']==args['target_variant']
          and line['priority']==args['expected_priority'] and line['requested_factories']==args['expected_requested'] and line['active_factories']==args['expected_active']
          and work.get('known')is True and work.get('produced_raw')==0 and work.get('unit_cost_raw',0)>0 and work.get('amount')==old[source]['naval_work']['amount'] and assignment.get('known')is True and assignment.get('handle')is None)
    return dict(verified=good,discarded_work_raw=args['expected_produced_raw']if good else None,work_scale=100000,
        unit_cost_before_raw=args['expected_unit_cost_raw'],unit_cost_after_raw=work.get('unit_cost_raw'),
        reserved_manpower_before=args['expected_reserved_manpower'],reserved_manpower_after=work.get('reserved_manpower'),
        command_fee_raw=None,industrial_refund_status='not_inferred')

def save_work_checks(parsed,state,control):
    """Compare exact guarded work to a matching save; report cached-rate deltas."""
    from country_management import many,handle_key
    from native_capture import _save_date
    if control.get('date_raw')!=state['date_raw'] or control.get('paused')is not True or type(control.get('country_index'))is not int or control.get('country_index')!=control.get('played_index') or _save_date(control)!=parsed['date']:raise ValueError('save/native frozen date or played country mismatch')
    entries=many(parsed['countries'][state['country']]['production'].get('naval_lines'))
    rows={((i<<32)|t):r for r in entries for t,i in [handle_key(r.get('id'))] if type(t)is int and type(i)is int}
    inventory_verified=len(rows)==len(entries) and set(rows)=={int(r['handle'],16)for r in state['lines']if r.get('native_type')==57}
    checks=[]
    for line in state['lines']:
        if line.get('native_type')!=57:continue
        saved=rows.get(int(line['handle'],16));work=line.get('naval_work')or{}
        if saved is None or work.get('known')is not True:checks.append({'handle':line['handle'],'verified':False});continue
        fixed=lambda key:int(Decimal(str(saved.get(key,0)))*100000)
        # +30 is a cached rate, not invested work or a command guard. Normal
        # capture can observe it refreshed while paused; retain its exact delta.
        differences={}
        for key,native in [('produced',work['produced_raw']),('cost',work['unit_cost_raw']),
                           ('reserved_manpower',work['reserved_manpower']),('requested_factories',line['requested_factories']),('active_factories',line['active_factories'])]:
            value=fixed(key)if key in ('produced','cost')else saved.get(key,0)
            if value!=native:differences[key]={'save_raw':value,'native_raw':native}
        speed_saved=fixed('speed');speed_native=work['cached_speed_raw']
        checks.append({'handle':line['handle'],'verified':not differences,'guarded_state_differences':differences,
            'cached_speed':{'save_raw':speed_saved,'native_raw':speed_native,'difference_raw':speed_native-speed_saved,
                            'matches':speed_saved==speed_native,'acceptance_role':'informational_cache_not_command_guard'}})
    return dict(verified=inventory_verified and all(r['verified']for r in checks),inventory_verified=inventory_verified,checks=checks)
