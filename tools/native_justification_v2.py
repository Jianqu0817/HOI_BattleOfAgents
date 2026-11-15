"""Corrected CTI schema; frozen v1 wire/reader defaults remain unchanged."""
import native_justification as legacy

OPERATION="native_justification_exp_v2"
DATE_UNSET=919791264
PP_SCALE=legacy.PP_SCALE
verify_create_effect=legacy.verify_create_effect
verify_cancel_effect=legacy.verify_cancel_effect
local_instance=legacy.local_instance

class _Endpoint:
    def __init__(self,game):self.game=game
    def call(self,operation,payload="",*,request_id):
        if operation!=legacy.OPERATION:raise ValueError("unexpected underlying operation")
        return self.game.call(OPERATION,payload,request_id=request_id)


def status(game,**kwargs):return legacy.status(_Endpoint(game),**kwargs)
def list_tasks(game,*args,**kwargs):return legacy.list_tasks(_Endpoint(game),*args,**kwargs)
def types(game,*args,**kwargs):return legacy.types(_Endpoint(game),*args,**kwargs)
def states(game,*args,**kwargs):return legacy.states(_Endpoint(game),*args,**kwargs)
def quote_create(game,*args,**kwargs):return legacy.quote_create(_Endpoint(game),*args,**kwargs)
def probe_create(game,*args,**kwargs):return legacy.probe_create(_Endpoint(game),*args,**kwargs)
def post_create(game,*args,**kwargs):return legacy.post_create(_Endpoint(game),*args,**kwargs)


def cancellation_payload(read,actor,recipient,*,post=False):
    s=read["snapshot"];r=local_instance(read)
    if s.get("paused")is not True or s.get("actor_index")!=s.get("played_index"):raise ValueError("paused own instance required")
    guard=legacy._integer(r["start_storage_guard_raw"],"start_storage_guard_raw",positive=True)
    return f"{'post'if post else'probe'}_cancel {legacy._date(s['date_raw'])} {legacy._tag(actor)} {legacy._tag(recipient)} {legacy._handle(r['handle'],'handle')} {guard} {legacy._integer(r['cb_type_index'],'cb_type_index',positive=True)} {legacy._integer(r['states'][0],'state_id',positive=True)} {legacy._raw(s['political_power_raw'],'political_power_raw')}"


def probe_cancel(game,read,actor,recipient,*,request_id=None):
    return legacy._call(_Endpoint(game),cancellation_payload(read,actor,recipient),request_id)


def post_cancel(game,read,actor,recipient,*,request_id):
    return legacy._call(_Endpoint(game),cancellation_payload(read,actor,recipient,post=True),legacy._request_id(request_id))
