"""Formal v4 endpoint for the validated v3 normal action and full-before contract."""
import native_justification_v3 as v3
OPERATION="native_justification_v4"
old=v3.old
TASK_VTABLE=v3.TASK_VTABLE
TASK_TYPE=v3.TASK_TYPE
PP_SCALE=v3.PP_SCALE
DATE_UNSET=v3.DATE_UNSET
snapshot=v3.snapshot
token=v3.token
exact_instance=v3.exact_instance
creation_payload=v3.creation_payload
cancellation_payload=v3.cancellation_payload
verify_create_effect=v3.verify_create_effect
verify_cancel_effect=v3.verify_cancel_effect
verify_clock=v3.verify_clock
task_scope=v3.task_scope

class _Endpoint:
    def __init__(self,game):self.game=game
    def call(self,operation,payload="",*,request_id):
        if operation!=v3.OPERATION:raise ValueError("wrong delegated operation")
        return self.game.call(OPERATION,payload,request_id=request_id)

def status(game,**kw):return v3.status(_Endpoint(game),**kw)
def list_tasks(game,*args,**kw):return v3.list_tasks(_Endpoint(game),*args,**kw)
def types(game,*args,**kw):return v3.types(_Endpoint(game),*args,**kw)
def states(game,*args,**kw):return v3.states(_Endpoint(game),*args,**kw)
def quote_create(game,*args,**kw):return v3.quote_create(_Endpoint(game),*args,**kw)
def probe_create(game,*args,**kw):return v3.probe_create(_Endpoint(game),*args,**kw)
def post_create(game,*args,**kw):return v3.post_create(_Endpoint(game),*args,**kw)
def probe_cancel(game,*args,**kw):return v3.probe_cancel(_Endpoint(game),*args,**kw)
def post_cancel(game,*args,**kw):return v3.post_cancel(_Endpoint(game),*args,**kw)
