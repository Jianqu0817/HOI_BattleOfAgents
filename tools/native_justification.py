"""Opt-in normal one-state justification creation and same-hour local-instance cancel."""
from __future__ import annotations
import copy
import uuid
from native_diplomacy_requests import _tag, _integer, _handle

OPERATION="native_justification_exp_v1"
TASK_VTABLE="0x29c1d40"
TASK_TYPE=0x3407
PP_SCALE=100000


def _call(game,payload,request_id=None):
    return game.call(OPERATION,payload,request_id=request_id or "justification-"+uuid.uuid4().hex)


def status(game,*,request_id=None):return _call(game,"status",request_id)


def _date(date):return _integer(date,"date_raw",positive=True)


def list_tasks(game,date_raw,actor,*,request_id=None):return _call(game,f"list {_date(date_raw)} {_tag(actor)}",request_id)


def types(game,date_raw,actor,*,request_id=None):return _call(game,f"types {_date(date_raw)} {_tag(actor)}",request_id)


def states(game,date_raw,actor,recipient,*,request_id=None):
    return _call(game,f"states {_date(date_raw)} {_tag(actor)} {_tag(recipient)}",request_id)


def quote_create(game,date_raw,actor,recipient,cb_type_index,state_id,*,request_id=None):
    return _call(game,f"quote_create {_date(date_raw)} {_tag(actor)} {_tag(recipient)} {_integer(cb_type_index,'cb_type_index',positive=True)} {_integer(state_id,'state_id',positive=True)}",request_id)


def _raw(value,name):
    if type(value)is not int or not -(1<<63)<=value<(1<<63):raise ValueError(name+" must be native int64")
    return value


def creation_payload(quote,*,post=False):
    if (not isinstance(quote,dict)or quote.get("ok")is not True or quote.get("kind")!="native_justification_attempt" or
        quote.get("operation")not in {"quote_create","probe_create"}or quote.get("constructed_verified")is not True or
        quote.get("cost_semantics")!="normal_engine_dynamic_create_quote"):
        raise ValueError("normal engine creation quote required")
    s=quote["before"];cost=_raw(quote["cost_raw"],"cost_raw");pp=_raw(s["political_power_raw"],"political_power_raw")
    if cost<0 or s.get("paused")is not True or s.get("actor_index")!=s.get("played_index"):raise ValueError("paused own nonnegative quote required")
    if post and (quote.get("normal_ui_available")is not True or quote.get("can_execute")is not True or cost>pp):raise ValueError("normal UI/Can and actual PP budget required")
    return f"{'post'if post else'probe'}_create {_date(s['date_raw'])} {_tag(quote['actor'])} {_tag(quote['recipient'])} {_integer(quote['cb_type_index'],'cb_type_index',positive=True)} {_integer(quote['state_id'],'state_id',positive=True)} {pp} {cost}"


def probe_create(game,quote,*,request_id=None):return _call(game,creation_payload(quote),request_id)


def _request_id(value):
    if not isinstance(value,str)or not value.strip():raise ValueError("Post needs explicit durable request_id")
    return value


def post_create(game,quote,*,request_id):return _call(game,creation_payload(quote,post=True),_request_id(request_id))


def local_instance(read):
    if read.get("ok")is not True or read.get("kind")!="native_justification_read":raise ValueError("native own list wrapper required")
    handle=read.get("local_created_handle")
    if not handle:raise ValueError("no independently bound locally created instance")
    s=read["snapshot"]
    rows=[r for r in s["tasks"]if r["handle"]==handle and r["vtable_rva"]==TASK_VTABLE and r["type"]==TASK_TYPE and r["actor_index"]==s["actor_index"]]
    if len(rows)!=1 or len(rows[0]["states"])!=1:raise ValueError("exact one-state local task required")
    return copy.deepcopy(rows[0])


def cancellation_payload(read,actor,recipient,*,post=False):
    s=read["snapshot"];r=local_instance(read)
    if s.get("paused")is not True or s.get("actor_index")!=s.get("played_index"):raise ValueError("paused own instance required")
    return f"{'post'if post else'probe'}_cancel {_date(s['date_raw'])} {_tag(actor)} {_tag(recipient)} {_handle(r['handle'],'handle')} {_integer(r['start_date_raw'],'start_date_raw',positive=True)} {_integer(r['cb_type_index'],'cb_type_index',positive=True)} {_integer(r['states'][0],'state_id',positive=True)} {_raw(s['political_power_raw'],'political_power_raw')}"


def probe_cancel(game,read,actor,recipient,*,request_id=None):return _call(game,cancellation_payload(read,actor,recipient),request_id)


def post_cancel(game,read,actor,recipient,*,request_id):return _call(game,cancellation_payload(read,actor,recipient,post=True),_request_id(request_id))


def _same_context(before,after):
    return (before.get("paused")is True and after.get("paused")is True and
            all(before.get(k)==after.get(k)for k in("date_raw","actor_index","played_index"))and
            before.get("actor_index")==before.get("played_index")and
            all(s.get("task_inventory_complete")is True and s.get("goal_inventory_complete")is True for s in(before,after))and
            before.get("goals")==after.get("goals"))


def _posted(attempt,verb,before):
    return (attempt.get("ok")is True and attempt.get("kind")=="native_justification_attempt"and attempt.get("operation")==verb and
            all(attempt.get(k)is True for k in("constructed_verified","normal_ui_available","can_execute","posted","queue_accepted"))and attempt.get("before")==before)


def verify_create_effect(before_read,after_read,attempt,*,recipient_index):
    """Compare same-process receipts; Root must bind PID/creation separately."""
    b,a=before_read["snapshot"],after_read["snapshot"]
    result=dict(effect_verified=False,long_term_completion="unknown",cooldown_raw=None,political_power_scale=PP_SCALE)
    if not _same_context(b,a)or not _posted(attempt,"post_create",b):return result
    prior={r["handle"]:r for r in b["tasks"]};after={r["handle"]:r for r in a["tasks"]}
    if len(prior)!=len(b["tasks"])or len(after)!=len(a["tasks"])or any(after.get(k)!=r for k,r in prior.items()):return result
    new=[r for k,r in after.items()if k not in prior]
    if len(new)!=1:return result
    r=new[0];cost=attempt.get("cost_raw")
    match=(r.get("vtable_rva")==TASK_VTABLE and r.get("type")==TASK_TYPE and r.get("actor_index")==b["actor_index"] and
           r.get("recipient_index")==recipient_index and r.get("cb_type_index")==attempt["cb_type_index"]and r.get("states")==[attempt["state_id"]]and
           after_read.get("local_created_handle")==r["handle"] and type(cost)is int and cost>=0 and a["political_power_raw"]==b["political_power_raw"]-cost)
    result.update(effect_verified=match,created_handle=r["handle"]if match else None,quoted_cost_raw=cost,
                  observed_pp_delta_raw=b["political_power_raw"]-a["political_power_raw"],other_task_identities_and_goals_unchanged=True)
    return result


def verify_cancel_effect(before_read,after_read,attempt):
    b,a=before_read["snapshot"],after_read["snapshot"]
    result=dict(effect_verified=False,cancel_cost_quote_raw=None,cooldown_raw=None,long_term_completion="unknown")
    if not _same_context(b,a)or not _posted(attempt,"post_cancel",b):return result
    try:r=local_instance(before_read)
    except (KeyError,ValueError):return result
    expected=[t for t in b["tasks"]if t["handle"]!=r["handle"]]
    verified=a["tasks"]==expected
    result.update(effect_verified=verified,removed_handle=r["handle"]if verified else None,
                  observed_pp_delta_raw=b["political_power_raw"]-a["political_power_raw"],cancel_fee_semantics="observed_same_paused_hour_delta_not_assumed_refund_rate")
    return result
