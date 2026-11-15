"""Pure formal production binding, frozen reads, and independent inventory effects.

Shared player pipeline registration belongs to its integrating owner.
"""
import copy
import native_production_actions as military
import native_production_naval_actions_v14 as naval
from native_production_efficiency import project as efficiency_projection
OPERATION='native_production_v17'
MODULE='production_lifecycle'
ADD,MODEL,REMOVE=military.ADD,military.MODEL,military.REMOVE
PROPOSALS,FIELDS,FEATURES=military.PROPOSALS,military.FIELDS,military.FEATURES

def _adapter(kind,args):
    if kind==ADD:return military
    line=args.get('line_handle','')
    try:native_type=int(line,16)&0xffffffff
    except (TypeError,ValueError):raise ValueError('complete typed production line required')
    if native_type==57:return naval
    if native_type==56:return military
    raise ValueError('refit writes and unknown line kinds are pending')

def snapshot(raw):
    state=naval.snapshot(raw)
    state['production_backend']=OPERATION
    state['mio_runtime_inventory']=copy.deepcopy(raw.get('mios',{}))
    eff=raw.get('efficiency')
    if eff is not None:
        if (eff.get('ok')is not True or eff.get('country')!=state.get('country')
                or eff.get('date_raw')!=state.get('date_raw') or eff.get('paused')is not True):
            raise ValueError('efficiency read does not match frozen production snapshot')
        state['efficiency']=efficiency_projection(eff)
    return state

def bind(kind,target,state):
    if kind not in PROPOSALS:raise ValueError('unknown production action')
    adapter=_adapter(kind,target)
    if kind==ADD:
        variant=military.handle(target.get('target_variant_handle'),70)
        model=military._one(state.get('models',[]),'handle',variant)
        adapter=naval if model.get('factory_category')=='naval' else military
    else:
        assignment=military._one(state.get('line_assignments',[]),'line_handle',target.get('line_handle'))
        if assignment.get('manufacturer_known')is not True or assignment.get('manufacturer_handle')is not None:
            raise ValueError('formal lifecycle requires a verified no-MIO source line')
        if kind in (MODEL,REMOVE) and adapter is naval:
            line=military._one(state.get('lines',[]),'handle',target.get('line_handle'))
            if line.get('active_factories')!=0:
                raise ValueError('active naval lifecycle is pending; use naval lines with no active dockyards')
    args=adapter.bind(kind,target,state)
    return args

def payload(country,kind,args,*,build=False):
    _,wire=_adapter(kind,args).payload(country,kind,args,build=build)
    return OPERATION,wire

def baseline(kind,args,state):
    supplied={key:args[key] for key in PROPOSALS[kind]}
    if bind(kind,supplied,state)!=args:raise ValueError('formal production baseline changed')

def created_line(args,before,after):
    model=military._one(before.get('models',[]),'handle',args['target_variant_handle'])
    adapter=naval if model.get('factory_category')=='naval' else military
    return adapter.created_line(args,before,after)

def effect(kind,args,state,*,before=None,after_clock=False,created_handle=None):
    if kind==ADD:
        if before is None:
            if not after_clock or not created_handle:return False
            try:native_type=int(created_handle,16)&0xffffffff
            except (TypeError,ValueError):return False
            if native_type not in (56,57):return False
            adapter=naval if native_type==57 else military
        else:
            model=military._one(before.get('models',[]),'handle',args['target_variant_handle'])
            adapter=naval if model.get('factory_category')=='naval' else military
    else:adapter=_adapter(kind,args)
    if not adapter.effect(kind,args,state,before=before,after_clock=after_clock,created_handle=created_handle):return False
    if after_clock:return True
    if before is None:return False
    old={r['handle']:r for r in before.get('lines',[])};new={r['handle']:r for r in state.get('lines',[])}
    for handle,row in old.items():
        if kind==REMOVE and handle==args['line_handle']:continue
        expected=copy.deepcopy(row);actual=copy.deepcopy(new.get(handle))
        if actual is None:return False
        if kind==REMOVE:expected['priority']-=expected['priority']>args['expected_priority']
        if kind==MODEL and handle==args['line_handle']:
            for key in ('equipment_variant','factory_efficiency'):expected.pop(key,None);actual.pop(key,None)
        if expected!=actual:return False
    if before.get('political_power_raw')is not None and state.get('political_power_raw')!=before['political_power_raw']:return False
    return True

model_labels=military.model_labels
