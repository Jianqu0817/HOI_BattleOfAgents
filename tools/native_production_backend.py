"""Explicit opt-in production backend; old v8 remains the unchanged default."""
import native_production_actions as legacy
import native_production_actions_v17 as extended
FLAG='native_production_extended'
def for_plan(plan):
    value=plan.get(FLAG,False)
    if type(value)is not bool:raise ValueError(FLAG+' must be boolean')
    return extended if value else legacy
def for_raw(raw):return extended if raw.get('production_backend')==extended.OPERATION else legacy
def for_state(state):return extended if state.get('production_backend')==extended.OPERATION else legacy
def collect(call,tag):
    raw=call(extended.OPERATION,'list '+tag)
    raw['production_backend']=extended.OPERATION
    raw['catalog']=call(extended.OPERATION,'models '+tag)
    models=raw['catalog'].get('models',[])
    if not models:raise ValueError('formal production MIO discovery requires an owned model')
    raw['mios']=call(extended.OPERATION,'mios '+tag+' '+models[0]['handle'])
    raw['efficiency']=call(extended.OPERATION,'efficiency '+tag)
    return raw
