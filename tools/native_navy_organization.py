"""Guarded task-force reassignment between owned native fleets."""
from __future__ import annotations
from copy import deepcopy
from native_air_operations import _TAG, _handle, _int, _ID, adapt_result

OPERATION='native_navy_organization_v1'


def prepare_reassign(country,date_raw,inventory,source_handle,destination_handle,selection,*,post=False):
    if not isinstance(country,str)or not _TAG.fullmatch(country):raise ValueError('invalid country')
    date=_int(date_raw,'date_raw',0x7fffffff)
    if not date or type(post)is not bool:raise ValueError('positive date and boolean post required')
    if not isinstance(inventory,list):raise ValueError('full fleet inventory required')
    fleets={_handle(f.get('handle'),'fleet handle'):f for f in inventory}
    if len(fleets)!=len(inventory):raise ValueError('duplicate fleet inventory')
    source=_handle(source_handle,'source fleet');destination=_handle(destination_handle,'destination fleet')
    if source==destination or source not in fleets or destination not in fleets:raise ValueError('distinct owned source and destination required')
    members=lambda f:[_handle(t.get('handle'),'task handle')for t in f['task_forces']]
    old,new=members(fleets[source]),members(fleets[destination])
    if len(set(old))!=len(old)or len(set(new))!=len(new)or set(old)&set(new):raise ValueError('ambiguous task membership')
    if not isinstance(selection,list)or not selection:raise ValueError('selected tasks required')
    selected=[_handle(h,'selected task')for h in selection]
    if len(set(selected))!=len(selected)or not set(selected)<=set(old):raise ValueError('selected tasks must be unique source members')
    csv=lambda xs:','.join(xs)or'-'
    payload=' '.join([('post_'if post else'build_')+'reassign',country,str(date),csv(fleets),source,csv(old),destination,csv(new),csv(selected),'normal'])
    return {'schema':'iron.navy-organization-intent.v1','operation':OPERATION,'payload':payload,'country':country,'date_raw':date,
            'post':post,'action':'reassign','before_inventory':deepcopy(inventory),'selection':selected,
            'affected':{'scope':'source_and_destination_fleets','fleet_handles':[source,destination],
                'task_force_handles':selected,'source_may_become_empty':set(selected)==set(old)},'cost':{'status':'unknown'}}


class NativeNavyOrganization:
    def __init__(self,game):self.game=game
    def _call(self,payload,request_id):
        if not isinstance(request_id,str)or not _ID.fullmatch(request_id):raise ValueError('invalid request ID')
        return self.game.call(OPERATION,payload,request_id=request_id)
    def inspect(self,country,*,request_id):
        if not isinstance(country,str)or not _TAG.fullmatch(country):raise ValueError('invalid country')
        return self._call('list '+country,request_id)
    def reassign(self,country,date_raw,inventory,source_handle,destination_handle,selection,*,request_id,post=False):
        intent=prepare_reassign(country,date_raw,inventory,source_handle,destination_handle,selection,post=post)
        return adapt_result(intent,self._call(intent['payload'],request_id))
