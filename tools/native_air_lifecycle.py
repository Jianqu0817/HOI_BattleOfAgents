"""Frozen split/merge intents using complete owned-wing inventory guards."""
from __future__ import annotations
from copy import deepcopy
from native_air_operations import _TAG, _handle, _int, _ID, adapt_result

OPERATION = 'native_air_lifecycle_v1'


def prepare(country, date_raw, inventory, action, selection, *, post=False):
    if not isinstance(country,str) or not _TAG.fullmatch(country):raise ValueError('invalid country')
    date=_int(date_raw,'date_raw',0x7fffffff)
    if not date or type(post)is not bool:raise ValueError('positive date and boolean post required')
    if not isinstance(inventory,list) or not inventory:raise ValueError('complete wing inventory required')
    rows={_handle(w.get('handle'),'wing handle'):w for w in inventory}
    if len(rows)!=len(inventory):raise ValueError('duplicate wing inventory')
    if not isinstance(selection,list) or not selection:raise ValueError('selected wing handles required')
    selected=[_handle(h,'selected handle')for h in selection]
    if len(set(selected))!=len(selected) or any(h not in rows for h in selected):raise ValueError('selected wing not unique and owned')
    bases={_handle(rows[h].get('base_handle'),'base handle')for h in selected}
    if len(bases)!=1:raise ValueError('selected wings must share a base')
    base=next(iter(bases)); all_handles=','.join(rows)
    parts=[('post_'if post else'build_')+action,country,str(date),all_handles,base]
    if action=='split':
        if len(selected)!=1:raise ValueError('split selects one wing')
        basis=_int(rows[selected[0]].get('split_basis'),'split_basis',0x7fffffff)
        parts.extend([selected[0],str(basis),'half'])
    elif action=='disband':
        if len(selected)!=1:raise ValueError('disband selects one wing')
        wing=rows[selected[0]]
        if _handle(wing.get('destination_handle'),'destination',zero=True)!='0x0':
            raise ValueError('cannot disband a wing in transit')
        count=_int(wing.get('split_basis'),'aircraft count',0x7fffffff)
        parts=[parts[0],country,str(date),all_handles,selected[0],base,str(count)]
    elif action=='merge':
        if len(selected)<2:raise ValueError('merge selects at least two wings')
        parts.extend([','.join(selected),'normal'])
    else:raise ValueError('unsupported lifecycle action')
    return {'schema':'iron.air-lifecycle-intent.v1','operation':OPERATION,'payload':' '.join(parts),
            'country':country,'date_raw':date,'action':action,'post':post,'before_inventory':deepcopy(inventory),
            'selection':selected,'affected':{'scope':'same_equipment_pool','wing_handles':selected,
                'base_handle':base,'inventory_membership':list(rows)},'cost':{'status':'unknown'}}


class NativeAirLifecycle:
    def __init__(self,game):self.game=game
    def _call(self,payload,request_id):
        if not isinstance(request_id,str)or not _ID.fullmatch(request_id):raise ValueError('invalid request ID')
        return self.game.call(OPERATION,payload,request_id=request_id)
    def inspect(self,country,*,request_id):
        if not isinstance(country,str)or not _TAG.fullmatch(country):raise ValueError('invalid country')
        return self._call('list '+country,request_id)
    def apply(self,country,date_raw,inventory,action,selection,*,request_id,post=False):
        intent=prepare(country,date_raw,inventory,action,selection,post=post)
        return adapt_result(intent,self._call(intent['payload'],request_id))
