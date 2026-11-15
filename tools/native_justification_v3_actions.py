"""Prepared pure adapter for justification v3. No shared registration or implicit live calls."""
from __future__ import annotations
import copy
import native_justification_v3 as sdk

OPERATION=sdk.OPERATION
FLAG="native_justification"
BLOCK="justification_native"
CREATE="diplomacy.justification.create"
CANCEL="diplomacy.justification.cancel"
PROPOSALS={CREATE:{"recipient","cb_type_index","state_id"},CANCEL:{"recipient","handle"}}
_COMMON={"process_identity","own_native_index","expected_date","actor","recipient","recipient_index","cb_type_index","state_id","handle","before","quote"}
FIELDS={kind:set(_COMMON)for kind in PROPOSALS}

def _identity(value):
    if not isinstance(value,dict)or set(value)!={"pid","creation_time"}or any(type(v)is not int or v<=0 for v in value.values()):raise ValueError("exact process identity required")
    return copy.deepcopy(value)

def ready(c):
    # v3 is deliberately experimental. Shared formal promotion must require a new validated op.
    return isinstance(c,dict)and c.get("operation")==OPERATION and c.get("ok")is True and c.get("abi_ready")is True and c.get("normal_ctor_queue")is True and c.get("experimental")is True

def state(block,country,date_raw=None,own_index=None):
    sdk.old._tag(country)
    if not isinstance(block,dict)or block.get("country")!=country or not ready(block.get("capabilities"))or block.get("enabled",{}).get(FLAG)is not True:raise ValueError("explicit experimental justification opt-in required")
    _identity(block["process_identity"]);s=sdk.snapshot(block["read"])
    if (block["date_raw"]!=s["date_raw"]or block["country_index"]!=s["actor_index"]or
        (date_raw is not None and date_raw!=s["date_raw"])or(own_index is not None and own_index!=s["actor_index"])):raise ValueError("own date/index mismatch")
    t=block["types"]
    if t.get("ok")is not True or t.get("date_raw")!=s["date_raw"]or not isinstance(t.get("types"),list):raise ValueError("fresh public CB inventory required")
    for recipient,r in block["recipients"].items():
        sdk.old._tag(recipient)
        if recipient==country or r.get("ok")is not True or r.get("date_raw")!=s["date_raw"]or type(r.get("recipient_index"))is not int or r["recipient_index"]==s["actor_index"]or not isinstance(r.get("states"),list):raise ValueError("fresh public recipient state inventory required")
    return copy.deepcopy(block)

def collect(call,country,date_raw,own_index,tags,capabilities,flags,*,process_identity):
    # Only own politics and public CB/state inventories; no inbox, no Post, no clock.
    read=call("call",OPERATION,f"list {date_raw} {country}")
    types=call("call",OPERATION,f"types {date_raw} {country}")
    recipients={tag:call("call",OPERATION,f"states {date_raw} {country} {sdk.old._tag(tag)}")for tag in sorted(set(tags)-{country})}
    return state(dict(country=country,country_index=own_index,date_raw=date_raw,process_identity=_identity(process_identity),capabilities=copy.deepcopy(capabilities),enabled=copy.deepcopy(flags),read=read,types=types,recipients=recipients,quotes={}),country,date_raw,own_index)

def quote_key(recipient,cb,state_id):return f"{recipient}/{cb}/{state_id}"
def with_quote(block,country,quote):
    """Explicit observation revision, never mutate a frozen capture after a native call."""
    b=state(block,country);r=quote["recipient"]
    if r not in b["recipients"]or quote.get("recipient_index")!=b["recipients"][r]["recipient_index"]or quote["before"]!=b["read"]["snapshot"]or quote["actor"]!=country:raise ValueError("quote snapshot differs; recapture/revise observation")
    sdk.creation_payload(quote)
    b["quotes"][quote_key(r,quote["cb_type_index"],quote["state_id"])]=copy.deepcopy(quote)
    return b

def collections(block,country,date_raw):
    b=state(block,country,date_raw)
    return {"justifications":[copy.deepcopy(t)for t in b["read"]["snapshot"]["tasks"]if t.get("vtable_rva")==sdk.TASK_VTABLE and t.get("type")==sdk.TASK_TYPE],"political_activity_inventory":copy.deepcopy(b["read"]["snapshot"]["tasks"]),"justification_cb_types":copy.deepcopy(b["types"]["types"]),"justification_recipients":copy.deepcopy(b["recipients"]),"justification_quotes":copy.deepcopy(b["quotes"])}

def bind(kind,target,block,*,country,date_raw,own_index):
    b=state(block,country,date_raw,own_index)
    if kind not in PROPOSALS or set(target)!=PROPOSALS[kind]:raise ValueError("exact justification target fields required")
    recipient=sdk.old._tag(target["recipient"])
    if recipient not in b["recipients"]:raise ValueError("public recipient baseline not frozen; explicit observation revision required")
    recipient_index=b["recipients"][recipient]["recipient_index"]
    quote=None;handle=None
    if kind==CREATE:
        cb=target["cb_type_index"];sid=target["state_id"]
        if not any(t["index"]==cb for t in b["types"]["types"])or sid not in b["recipients"][recipient]["states"]:raise ValueError("CB/state not in frozen normal inventory")
        if any(t.get("vtable_rva")==sdk.TASK_VTABLE and t.get("recipient_index")==recipient_index for t in b["read"]["snapshot"]["tasks"]):raise ValueError("existing recipient justification protected")
        quote=b["quotes"].get(quote_key(recipient,cb,sid))
        if quote is None:raise ValueError("fresh dynamic quote must enter explicit observation revision")
    else:
        handle=target["handle"];row=sdk.exact_instance(b["read"],handle)
        if row["recipient_index"]!=recipient_index:raise ValueError("cancel recipient direction mismatch")
        cb=row["cb_type_index"];sid=row["states"][0]
    args=dict(process_identity=b["process_identity"],own_native_index=own_index,expected_date=date_raw,actor=country,recipient=recipient,recipient_index=recipient_index,cb_type_index=cb,state_id=sid,handle=handle,before=b["read"],quote=quote)
    payload(country,kind,args,build=True)
    return args

def payload(country,kind,args,*,build=False):
    if kind not in PROPOSALS or set(args)!=FIELDS[kind]or sdk.old._tag(country)!=args["actor"]:raise ValueError("frozen justification fields/actor mismatch")
    _identity(args["process_identity"]);s=sdk.snapshot(args["before"])
    if args["own_native_index"]!=s["actor_index"]or args["expected_date"]!=s["date_raw"]or args["recipient"]==country:raise ValueError("fresh own context mismatch")
    if kind==CREATE:
        q=args["quote"]
        if q is None or q.get("recipient_index")!=args["recipient_index"]or q["before"]!=s or q["actor"]!=country or q["recipient"]!=args["recipient"]or q["cb_type_index"]!=args["cb_type_index"]or q["state_id"]!=args["state_id"]or args["handle"]is not None:raise ValueError("dynamic quote binding mismatch")
        wire=sdk.creation_payload(q,post=not build)
    else:
        row=sdk.exact_instance(args["before"],args["handle"])
        if args["quote"]is not None or row["recipient_index"]!=args["recipient_index"]or row["cb_type_index"]!=args["cb_type_index"]or row["states"]!=[args["state_id"]]:raise ValueError("exact cancellation scope mismatch")
        wire=sdk.cancellation_payload(args["before"],country,args["recipient"],args["handle"],post=not build)
    return OPERATION,wire

def read_state(block,kind,args):
    return dict(process_identity=_identity(block["process_identity"]),actor=block["country"],recipient=args["recipient"],read=copy.deepcopy(block["read"]))
def baseline(kind,args,current):
    payload(args["actor"],kind,args,build=True)
    if current!=dict(process_identity=args["process_identity"],actor=args["actor"],recipient=args["recipient"],read=args["before"]):raise ValueError("full before/process baseline changed")
def receipt_ready(raw,args,*,posted,kind):
    verb=("post_"if posted else"probe_")+("create"if kind==CREATE else"cancel")
    return (isinstance(raw,dict)and raw.get("ok")is True and raw.get("kind")=="native_justification_attempt"and raw.get("operation")==verb and
        all(raw.get(k)is True for k in("constructed_verified","normal_ui_available","can_execute"))and raw.get("posted")is posted and raw.get("queue_accepted")is posted and raw.get("before")==args["before"]["snapshot"]and
        raw.get("actor")==args["actor"]and raw.get("recipient")==args["recipient"]and raw.get("recipient_index")==args["recipient_index"]and raw.get("cb_type_index")==args["cb_type_index"]and raw.get("state_id")==args["state_id"]and
        raw.get("effect_verified")is False and ((kind==CREATE and raw.get("cost_raw")==args["quote"]["cost_raw"]and raw.get("cost_semantics")=="normal_engine_dynamic_create_quote")or(kind==CANCEL and raw.get("cost_raw")is None and raw.get("cost_semantics")=="unknown_cancel_refund")))
def build_ready(raw,args,*,country,kind):
    payload(country,kind,args,build=True)
    return receipt_ready(raw,args,posted=False,kind=kind)
def effect(kind,args,current,*,before=None,after_clock=False,attempt=None,immediate=None):
    payload(args["actor"],kind,args,build=True)
    expected=dict(process_identity=args["process_identity"],actor=args["actor"],recipient=args["recipient"],read=args["before"])
    if (before is not None and before!=expected)or any(current.get(k)!=expected[k]for k in("process_identity","actor","recipient"))or not receipt_ready(attempt,args,posted=True,kind=kind):return False
    if after_clock:
        # A real immediate receipt/result is mandatory; time cannot manufacture an effect.
        if immediate is None or not effect(kind,args,immediate,attempt=attempt):return False
        if kind==CREATE:
            e=sdk.verify_create_effect(args["before"],immediate["read"],attempt,recipient_index=args["recipient_index"])
            return sdk.verify_clock(immediate["read"],current["read"],handle=e["created_handle"])
        return sdk.verify_clock(args["before"],current["read"],handle=args["handle"],cancelled=True)
    if kind==CREATE:return sdk.verify_create_effect(args["before"],current["read"],attempt,recipient_index=args["recipient_index"])["effect_verified"]
    return sdk.verify_cancel_effect(args["before"],current["read"],attempt,handle=args["handle"])["effect_verified"]
def resources(kind,args):
    if kind not in PROPOSALS:raise ValueError("unsupported justification action")
    return [("diplomacy.justification.pair","/".join(sorted((args["actor"],args["recipient"])))),("politics.pp",args["actor"])]
def read_wires(country,kind,args,date):
    if kind not in PROPOSALS or country!=args["actor"]:raise ValueError("justification owner mismatch")
    return [("own_justifications",f"list {date} {country}")]
def frozen_args(args):return copy.deepcopy(args)
