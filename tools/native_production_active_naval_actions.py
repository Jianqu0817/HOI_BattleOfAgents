"""Frozen active19 player binding and truthful industrial-work effects."""
import copy
import native_production_active_naval_v19 as sdk
from native_production_actions import model_labels
MODULE='production_active_naval'
FLAG='native_production_active_naval'
OPERATION=sdk.OPERATION
MODEL,REMOVE=sdk.MODEL,sdk.REMOVE
PROPOSALS={MODEL:{'line_handle','target_variant_handle'},REMOVE:{'line_handle'}}
_SOURCE={'expected_date','line_handle','expected_priority','expected_requested','expected_active','expected_variant','expected_produced_raw','expected_unit_cost_raw','expected_reserved_manpower'}
FIELDS={MODEL:_SOURCE|{'target_variant'},REMOVE:_SOURCE}
FEATURES={MODEL:'active_naval_model_set',REMOVE:'active_naval_remove'}
def collect(call,tag):
    raw=call(OPERATION,'list '+tag);raw['catalog']=call(OPERATION,'models '+tag);return raw
def snapshot(raw):
    state=sdk.snapshot(raw);catalog=raw.get('catalog',{})
    if (catalog.get('ok')is not True or catalog.get('country')!=state['country'] or catalog.get('date_raw')!=state['date_raw']
            or catalog.get('paused')is not True or catalog.get('complete_for_native_pool')is not True):raise ValueError('active naval model pool differs from frozen native snapshot')
    state['models']=copy.deepcopy(catalog['models']);return state

def bind(kind,target,state):
    if kind not in PROPOSALS or set(target)!=PROPOSALS[kind]:raise ValueError('wrong active naval proposal fields')
    if kind==MODEL:
        models=[r for r in state['models']if r['handle']==target['target_variant_handle']]
        if len(models)!=1 or models[0].get('factory_category_known')is not True or models[0].get('factory_category')!='naval':raise ValueError('target is not an exact own normal naval model')
    return sdk.bind(kind,target['line_handle'],state,target.get('target_variant_handle'))
def payload(country,kind,args,*,build=False):return sdk.payload(country,kind,args,build=build)
def baseline(kind,args,state):
    target={'line_handle':args['line_handle']}
    if kind==MODEL:target['target_variant_handle']=args['target_variant']
    if bind(kind,target,state)!=args:raise ValueError('active naval exact work/crew/assignment baseline changed')
def impact(kind,args,before,after):return sdk.compare_effect(kind,{k:args[k]for k in FIELDS[kind]},before,after)
def effect(kind,args,state,*,before=None,after_clock=False):
    if after_clock:
        rows=[r for r in state.get('lines',[])if r['handle']==args['line_handle']]
        return not rows if kind==REMOVE else len(rows)==1 and rows[0]['native_type']==57 and rows[0]['equipment_variant']['handle']==args['target_variant']
    return before is not None and impact(kind,args,before,state).get('verified')is True
