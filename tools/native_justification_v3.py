"""Explicit experiment v3: full-before guards and fresh own-instance cancellation."""
from __future__ import annotations
import copy
import json
import native_justification as old
import native_justification_v2 as v2

OPERATION="native_justification_exp_v3"
TASK_VTABLE=old.TASK_VTABLE
TASK_TYPE=old.TASK_TYPE
PP_SCALE=old.PP_SCALE
DATE_UNSET=v2.DATE_UNSET

class _Endpoint:
    def __init__(self,game):self.game=game
    def call(self,operation,payload="",*,request_id):
        if operation!=old.OPERATION:raise ValueError("wrong delegated operation")
        return self.game.call(OPERATION,payload,request_id=request_id)

def _call(game,payload,request_id=None):return old._call(_Endpoint(game),payload,request_id)
def status(game,**kw):return _call(game,"status",**kw)
def list_tasks(game,date_raw,actor,**kw):return old.list_tasks(_Endpoint(game),date_raw,actor,**kw)
def types(game,date_raw,actor,**kw):return old.types(_Endpoint(game),date_raw,actor,**kw)
def states(game,date_raw,actor,recipient,**kw):return old.states(_Endpoint(game),date_raw,actor,recipient,**kw)
def quote_create(game,*args,**kw):return old.quote_create(_Endpoint(game),*args,**kw)

def snapshot(read):
    if read.get("ok")is not True or read.get("kind")!="native_justification_read":raise ValueError("own native read wrapper required")
    s=read["snapshot"]
    if (s.get("paused")is not True or s.get("actor_index")!=s.get("played_index")or
        any(s.get(k)is not True for k in ("task_inventory_complete","goal_inventory_complete"))):raise ValueError("complete paused own snapshot required")
    token(s,read["baseline_token"])
    return copy.deepcopy(s)

def token(s,value):
    try:
        if not isinstance(value,str)or bytes.fromhex(value).decode("utf-8").encode().hex()!=value or json.loads(bytes.fromhex(value))!=s:raise ValueError()
    except (ValueError,UnicodeError,TypeError):raise ValueError("exact reversible full-before token required")from None
    return value

def exact_instance(read,handle):
    s=snapshot(read);old._handle(handle,"handle")
    rows=[r for r in s["tasks"]if r["handle"]==handle]
    if len(rows)!=1:raise ValueError("exact own handle missing or duplicate")
    r=rows[0]
    if (r.get("vtable_rva")!=TASK_VTABLE or r.get("type")!=TASK_TYPE or r.get("actor_index")!=s["actor_index"]or
        len(r.get("states",[]))!=1 or sum(t.get("vtable_rva")==TASK_VTABLE and t.get("recipient_index")==r.get("recipient_index")for t in s["tasks"])!=1):raise ValueError("unique own one-state justification required")
    return copy.deepcopy(r)

def creation_payload(quote,*,post=False):
    recipient_index=old._integer(quote["recipient_index"],"recipient_index",positive=True)
    if recipient_index==quote["before"]["actor_index"]:raise ValueError("distinct native recipient required")
    return old.creation_payload(quote,post=post)+" "+token(quote["before"],quote["before_token"])
def probe_create(game,quote,*,request_id=None):return _call(game,creation_payload(quote),request_id)
def post_create(game,quote,*,request_id):return _call(game,creation_payload(quote,post=True),old._request_id(request_id))

def cancellation_payload(read,actor,recipient,handle,*,post=False):
    s=snapshot(read);r=exact_instance(read,handle)
    return f"{'post'if post else'probe'}_cancel {old._date(s['date_raw'])} {old._tag(actor)} {old._tag(recipient)} {old._handle(handle,'handle')} {old._integer(r['start_storage_guard_raw'],'start_storage_guard_raw')} {old._integer(r['cb_type_index'],'cb_type_index',positive=True)} {old._integer(r['states'][0],'state_id',positive=True)} {old._raw(s['political_power_raw'],'political_power_raw')} {read['baseline_token']}"
def probe_cancel(game,read,actor,recipient,handle,*,request_id=None):return _call(game,cancellation_payload(read,actor,recipient,handle),request_id)
def post_cancel(game,read,actor,recipient,handle,*,request_id):return _call(game,cancellation_payload(read,actor,recipient,handle,post=True),old._request_id(request_id))

def verify_create_effect(before_read,after_read,attempt,*,recipient_index):
    b,a=snapshot(before_read),snapshot(after_read)
    result=dict(effect_verified=False,long_term_completion="unknown",cooldown_raw=None,political_power_scale=PP_SCALE)
    if not old._same_context(b,a)or not old._posted(attempt,"post_create",b):return result
    prior={r["handle"]:r for r in b["tasks"]};after={r["handle"]:r for r in a["tasks"]}
    if len(prior)!=len(b["tasks"])or len(after)!=len(a["tasks"])or any(after.get(k)!=r for k,r in prior.items()):return result
    new=[r for k,r in after.items()if k not in prior]
    if len(new)!=1:return result
    r=new[0];cost=attempt.get("cost_raw")
    passed=(r.get("vtable_rva")==TASK_VTABLE and r.get("type")==TASK_TYPE and r.get("actor_index")==b["actor_index"]and
            r.get("recipient_index")==recipient_index and r.get("cb_type_index")==attempt["cb_type_index"]and r.get("states")==[attempt["state_id"]]and
            type(cost)is int and cost>=0 and a["political_power_raw"]==b["political_power_raw"]-cost)
    result.update(effect_verified=passed,created_handle=r["handle"]if passed else None,quoted_cost_raw=cost,
                  observed_pp_delta_raw=b["political_power_raw"]-a["political_power_raw"])
    return result

def verify_cancel_effect(before_read,after_read,attempt,*,handle):
    b,a=snapshot(before_read),snapshot(after_read)
    result=dict(effect_verified=False,cancel_cost_quote_raw=None,cooldown_raw=None,long_term_completion="unknown")
    try:r=exact_instance(before_read,handle)
    except ValueError:return result
    if not old._same_context(b,a)or not old._posted(attempt,"post_cancel",b):return result
    passed=a["tasks"]==[t for t in b["tasks"]if t["handle"]!=handle]
    result.update(effect_verified=passed,removed_handle=handle if passed else None,observed_pp_delta_raw=b["political_power_raw"]-a["political_power_raw"],cancel_fee_semantics="observed_immediate_delta_not_assumed_refund_rate")
    return result

# Points and ordinary UI estimates are observations, not frozen identity across time.
_DYNAMIC={"points_raw","progress_fraction_raw","ui_remaining_days","ui_estimated_end_date_raw"}
def task_scope(row):return {k:copy.deepcopy(v)for k,v in row.items()if k not in _DYNAMIC}
def verify_clock(before_read,after_read,*,handle,cancelled=False):
    b,a=snapshot(before_read),snapshot(after_read)
    if (a["date_raw"]<=b["date_raw"]or a["actor_index"]!=b["actor_index"]or a["goals"]!=b["goals"]):return False
    try:exact_instance(before_read,handle)
    except ValueError:return False
    prior={r["handle"]:task_scope(r)for r in b["tasks"]if not(cancelled and r["handle"]==handle)}
    after={r["handle"]:task_scope(r)for r in a["tasks"]}
    return len(prior)==len(b["tasks"])-int(cancelled)and len(after)==len(a["tasks"])and prior==after
