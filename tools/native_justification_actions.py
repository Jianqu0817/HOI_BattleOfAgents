"""Formal pure adapter for justification v4. No shared registration or implicit live calls."""
from __future__ import annotations
import copy
import native_justification_v4 as sdk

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
    return (isinstance(c,dict)and c.get("operation")==OPERATION and c.get("experimental")is False and
        all(c.get(k)is True for k in("ok","ready","abi_ready","normal_ctor_queue","live_validated","live_effect_verified","cross_hour_cancel_live_validated","frozen_existing_own_instance_cancel_live_validated")))

def state(block,country,date_raw=None,own_index=None):
    sdk.old._tag(country)
    if not isinstance(block,dict)or block.get("country")!=country or not ready(block.get("capabilities"))or block.get("enabled",{}).get(FLAG)is not True:raise ValueError("explicit formal justification opt-in required")
    _identity(block["process_identity"]);s=sdk.snapshot(block["read"])
    if (block["date_raw"]!=s["date_raw"]or block["country_index"]!=s["actor_index"]or
        (date_raw is not None and date_raw!=s["date_raw"])or(own_index is not None and own_index!=s["actor_index"])):raise ValueError("own date/index mismatch")
    t=block["types"]
    if t.get("ok")is not True or t.get("date_raw")!=s["date_raw"]or not isinstance(t.get("types"),list):raise ValueError("fresh public CB inventory required")
    for recipient,r in block["recipients"].items():
        sdk.old._tag(recipient)
        if recipient==country or r.get("ok")is not True or r.get("date_raw")!=s["date_raw"]or type(r.get("recipient_index"))is not int or r["recipient_index"]==s["actor_index"]or not isinstance(r.get("states"),list):raise ValueError("fresh public recipient state inventory required")
    if set(block.get("recipient_identities",{}))!=set(block["recipients"]):raise ValueError("every requested target requires a public identity baseline")
    for recipient,identity in block.get("recipient_identities",{}).items():
        if recipient not in block["recipients"]:raise ValueError("public identity has no corresponding state inventory")
        _public_identity(identity,recipient,s["date_raw"],block["recipients"][recipient]["recipient_index"])
    if "own_target_index"in block:
        _target_index(block["own_target_index"],country)
        if not set(block["own_target_index"]["targets"])<=set(block["recipients"]):raise ValueError("own historical target missing fresh public read")
    return copy.deepcopy(block)

def collect(call,country,date_raw,own_index,tags,capabilities,flags,*,process_identity,requested_targets=(),target_index=None):
    # Default opt-out performs no native call. Participant membership never expands authority.
    if flags.get(FLAG)is not True or not ready(capabilities):raise ValueError("formal explicit opt-in required before collection")
    sdk.old._tag(country);sdk.old._date(date_raw);_identity(process_identity)
    for tag in tags:sdk.old._tag(tag)
    if target_index is not None:_target_index(target_index,country)
    targets=set(requested_targets)|set((target_index or {}).get("targets",{}))
    read=call("call",OPERATION,f"list {date_raw} {country}")
    types=call("call",OPERATION,f"types {date_raw} {country}")
    block=dict(country=country,country_index=own_index,date_raw=date_raw,process_identity=_identity(process_identity),capabilities=copy.deepcopy(capabilities),enabled=copy.deepcopy(flags),read=read,types=types,recipients={},recipient_identities={},quotes={})
    for recipient in sorted(targets):
        reads={key:call("call",op,wire)for key,op,wire in supplement_wires(country,recipient,date_raw)}
        block=extend_target(block,recipient,reads)
    if target_index is not None:block["own_target_index"]=copy.deepcopy(target_index)
    return state(block,country,date_raw,own_index)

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
    return {"native_justifications":[dict(copy.deepcopy(t),country=country,date_raw=date_raw)for t in b["read"]["snapshot"]["tasks"]if t.get("vtable_rva")==sdk.TASK_VTABLE and t.get("type")==sdk.TASK_TYPE],
            "native_justification_activity_inventory":copy.deepcopy(b["read"]["snapshot"]["tasks"]),
            "native_justification_cb_types":copy.deepcopy(b["types"]["types"]),
            "native_justification_recipients":[dict(recipient=tag,**copy.deepcopy(r))for tag,r in sorted(b["recipients"].items())],
            "native_justification_quotes":[dict(key=key,**copy.deepcopy(q))for key,q in sorted(b["quotes"].items())],
            "native_justification_target_history":[dict(recipient=tag,**copy.deepcopy(row))for tag,rows in b.get("own_target_index",{}).get("targets",{}).items()for row in rows],
            "native_justification_target_status":[target_state(b,country,tag)for tag in sorted(b["recipients"])]}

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
    for source in b.get("own_target_index",{}).get("targets",{}).get(recipient,[]):
        same_create=(kind==CREATE and source["action"]==CREATE and source["cb_type_index"]==cb and source["state_id"]==sid)
        same_cancel=(kind==CANCEL and source["action"]==CANCEL and source["handle"]==handle and source["source_process_identity"]==b["process_identity"])
        if source["outcome"]=="unknown"and(same_create or same_cancel):raise ValueError("unknown own historical Post requires original-journal reconciliation; never automatically repost")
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
    payload(args["actor"],kind,frozen_args(args,kind),build=True)
    if current!=dict(process_identity=args["process_identity"],actor=args["actor"],recipient=args["recipient"],read=args["before"]):raise ValueError("full before/process baseline changed")
def receipt_ready(raw,args,*,posted,kind):
    verb=("post_"if posted else"probe_")+("create"if kind==CREATE else"cancel")
    return (isinstance(raw,dict)and raw.get("ok")is True and raw.get("kind")=="native_justification_attempt"and raw.get("operation")==verb and
        all(raw.get(k)is True for k in("constructed_verified","normal_ui_available","can_execute"))and raw.get("posted")is posted and raw.get("queue_accepted")is posted and raw.get("before")==args["before"]["snapshot"]and
        raw.get("actor")==args["actor"]and raw.get("recipient")==args["recipient"]and raw.get("recipient_index")==args["recipient_index"]and raw.get("cb_type_index")==args["cb_type_index"]and raw.get("state_id")==args["state_id"]and
        raw.get("effect_verified")is False and ((kind==CREATE and raw.get("cost_raw")==args["quote"]["cost_raw"]and raw.get("cost_semantics")=="normal_engine_dynamic_create_quote")or(kind==CANCEL and raw.get("cost_raw")is None and raw.get("cost_semantics")=="unknown_cancel_refund")))
def build_ready(raw,args,*,country,kind):
    payload(country,kind,frozen_args(args,kind),build=True)
    return receipt_ready(raw,args,posted=False,kind=kind)
def effect(kind,args,current,*,before=None,after_clock=False,attempt=None,immediate=None):
    payload(args["actor"],kind,frozen_args(args,kind),build=True)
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
    return [("diplomacy.justification.pair","/".join(sorted((args["actor"],args["recipient"])))),("political_power",None)]
def read_wires(country,kind,args,date):
    if kind not in PROPOSALS or country!=args["actor"]:raise ValueError("justification owner mismatch")
    return [("own_justifications",f"list {date} {country}")]
def frozen_args(args,kind=None):
    actual=kind if kind is not None else args.get("kind")
    if actual is not None and actual not in FIELDS:raise ValueError("unsupported justification action kind")
    if kind is not None and "kind"in args and args["kind"]!=kind:raise ValueError("action kind mismatch")
    fields=FIELDS[actual]if actual is not None else _COMMON
    if set(args)-fields-{"id","kind"}:raise ValueError("unknown justification action fields")
    return {key:copy.deepcopy(args[key])for key in fields}

IDENTITY_OPERATION="native_diplomacy_requests_v5"
TARGET_INDEX_SCHEMA="iron.justification-own-targets.v1"
TARGET_INDEX_SEMANTICS="own_historical_target_discovery_not_fresh_task_or_replay_authority"

def _public_identity(raw,recipient,date,index=None):
    if (not isinstance(raw,dict)or raw.get("ok")is not True or raw.get("kind")!="public_country_identity"or raw.get("requested_tag")!=recipient or raw.get("tag")!=recipient or raw.get("tag_known")is not True or raw.get("private_inbox_read")is not False or raw.get("date_raw")!=date or type(raw.get("index"))is not int or raw["index"]<=0 or(index is not None and raw["index"]!=index)):raise ValueError("same-date public native TAG identity required")
    return copy.deepcopy(raw)

def supplement_wires(country,recipient,date_raw):
    country,recipient=sdk.old._tag(country),sdk.old._tag(recipient);date_raw=sdk.old._date(date_raw)
    if country==recipient:raise ValueError("distinct public target required")
    return [("identity",IDENTITY_OPERATION,f"country_identity {date_raw} {recipient}"),("states",OPERATION,f"states {date_raw} {country} {recipient}")]

def extend_target(block,recipient,reads):
    """New explicit observation revision, including known-empty targets; never grant Post authority."""
    b=state(block,block["country"]);recipient=sdk.old._tag(recipient)
    if recipient==b["country"]or recipient in b["recipients"]or not isinstance(reads,dict)or set(reads)!={"identity","states"}:raise ValueError("exact uncaptured public target supplement required")
    identity=_public_identity(reads["identity"],recipient,b["date_raw"]);r=reads["states"]
    if r.get("ok")is not True or r.get("date_raw")!=b["date_raw"]or r.get("recipient_index")!=identity["index"]or identity["index"]==b["country_index"]or not isinstance(r.get("states"),list):raise ValueError("same-date native recipient state inventory required")
    if any(type(v)is not int or v<=0 for v in r["states"])or len(r["states"])!=len(set(r["states"])):raise ValueError("unique native positive state IDs required")
    b["recipients"][recipient]=copy.deepcopy(r);b.setdefault("recipient_identities",{})[recipient]=identity
    return state(b,b["country"])

def target_state(block,country,recipient):
    b=state(block,country);recipient=sdk.old._tag(recipient)
    if recipient==country:raise ValueError("own country is not a target")
    if recipient not in b["recipients"]:return dict(recipient=recipient,requested=False,status="unrequested",justifications=None,quotes=None)
    index=b["recipients"][recipient]["recipient_index"]
    rows=[copy.deepcopy(t)for t in b["read"]["snapshot"]["tasks"]if t.get("vtable_rva")==sdk.TASK_VTABLE and t.get("recipient_index")==index]
    return dict(recipient=recipient,requested=True,status="active"if rows else"known_empty",justifications=rows,quotes={k:copy.deepcopy(q)for k,q in b["quotes"].items()if q["recipient"]==recipient})

def quote_wires(country,target,date_raw):
    if set(target)!=PROPOSALS[CREATE]:raise ValueError("typed create target required")
    country,recipient=sdk.old._tag(country),sdk.old._tag(target["recipient"])
    if country==recipient:raise ValueError("distinct quote target required")
    cb=sdk.old._integer(target["cb_type_index"],"cb_type_index",positive=True);sid=sdk.old._integer(target["state_id"],"state_id",positive=True)
    return [("quote",OPERATION,f"quote_create {sdk.old._date(date_raw)} {country} {recipient} {cb} {sid}")]

def target_index_from_records(records,country):
    import json
    country=sdk.old._tag(country);targets={}
    for record in records:
        intent=record.get("intent",{});words=intent.get("payload","").split()
        if intent.get("operation")!=OPERATION or len(words)not in(9,10)or words[0]not in("post_create","post_cancel")or words[2]!=country:continue
        try:
            cancel=words[0]=="post_cancel"
            if len(words)!=(10 if cancel else 9):continue
            date=sdk.old._date(int(words[1]));recipient=sdk.old._tag(words[3])
            if recipient==country:continue
            handle=sdk.old._handle(words[4],"handle")if cancel else None
            cb=sdk.old._integer(int(words[6]if cancel else words[4]),"cb",positive=True)
            sid=sdk.old._integer(int(words[7]if cancel else words[5]),"state",positive=True)
            pp=sdk.old._raw(int(words[8]if cancel else words[6]),"pp")
            if cancel:sdk.old._integer(int(words[5]),"storage")
            else:sdk.old._raw(int(words[7]),"quote")
            before=json.loads(bytes.fromhex(words[-1]));sdk.token(before,words[-1])
            sdk.snapshot(dict(ok=True,kind="native_justification_read",snapshot=before,baseline_token=words[-1]))
            if before["date_raw"]!=date or before["political_power_raw"]!=pp:continue
            if cancel:
                r=sdk.exact_instance(dict(ok=True,kind="native_justification_read",snapshot=before,baseline_token=words[-1]),handle)
                if r["start_storage_guard_raw"]!=int(words[5])or r["cb_type_index"]!=cb or r["states"]!=[sid]:continue
            process=_identity({k:intent.get(k)for k in("pid","creation_time")});rid=intent["request_id"]
            if not isinstance(rid,str)or not rid:continue
        except (ValueError,KeyError,TypeError,UnicodeError):continue
        receipt=record.get("receipt",{});raw=receipt.get("result",{});raw=raw if isinstance(raw,dict)else{}
        matched=(record.get("status")=="received"and receipt.get("id")==rid and receipt.get("thread_id")==receipt.get("main_thread_id")and receipt.get("thread_id")is not None)
        if matched and raw.get("posted")is False and raw.get("queue_accepted")is False:continue
        confirmed=(matched and receipt.get("ok")is True and raw.get("ok")is True and raw.get("kind")=="native_justification_attempt"and raw.get("operation")==words[0]and raw.get("posted")is True and raw.get("queue_accepted")is True and raw.get("before")==before and raw.get("actor")==country and raw.get("recipient")==recipient and raw.get("cb_type_index")==cb and raw.get("state_id")==sid)
        source=dict(request_id=rid,source_process_identity=process,post_date_raw=date,actor_index=before["actor_index"],action=CANCEL if cancel else CREATE,cb_type_index=cb,state_id=sid,handle=handle,outcome="queue_accepted"if confirmed else"unknown",source="own_native_request_journal")
        targets.setdefault(recipient,[]).append(source)
    return dict(schema=TARGET_INDEX_SCHEMA,country=country,semantics=TARGET_INDEX_SEMANTICS,targets={tag:sorted(rows,key=lambda r:r["request_id"])for tag,rows in sorted(targets.items())})

def _target_index(index,country):
    if not isinstance(index,dict)or set(index)!={"schema","country","semantics","targets"}or index["schema"]!=TARGET_INDEX_SCHEMA or index["country"]!=country or index["semantics"]!=TARGET_INDEX_SEMANTICS or not isinstance(index["targets"],dict):raise ValueError("own historical target index required")
    for recipient,rows in index["targets"].items():
        if sdk.old._tag(recipient)==country or not isinstance(rows,list)or not rows:raise ValueError("invalid own historical target scope")
        for row in rows:
            if (not isinstance(row,dict)or set(row)!={"request_id","source_process_identity","post_date_raw","actor_index","action","cb_type_index","state_id","handle","outcome","source"}or
                not isinstance(row["request_id"],str)or not row["request_id"]or row["action"]not in PROPOSALS or row["outcome"]not in("queue_accepted","unknown")or row["source"]!="own_native_request_journal"):raise ValueError("invalid historical journal source")
            _identity(row["source_process_identity"])
            for key in("post_date_raw","actor_index","cb_type_index","state_id"):sdk.old._integer(row[key],key,positive=True)
            if row["action"]==CANCEL:sdk.old._handle(row["handle"],"handle")
            elif row["handle"]is not None:raise ValueError("create history has no preexisting instance handle")
    return index

def validate_target_index(block,journals):
    index=_target_index(block["own_target_index"],block["country"]);ids=[r["request_id"]for rows in index["targets"].values()for r in rows]
    if len(ids)!=len(set(ids)):raise ValueError("duplicate historical source")
    if target_index_from_records([journals[rid]for rid in ids],block["country"])!=index:raise ValueError("historical target index must reconstruct from original journals")
    if not set(index["targets"])<=set(block["recipients"]):raise ValueError("historical target lacks fresh public baseline")
    return True


def revision_from_journals(block,recipient,request_ids,journals,*,quote_target=None):
    """Rebuild one explicit public-target/quote revision from original received read records."""
    b=state(block,block["country"]);recipient=sdk.old._tag(recipient)
    wires=[]if recipient in b["recipients"]else supplement_wires(b["country"],recipient,b["date_raw"])
    if quote_target is not None:
        if quote_target.get("recipient")!=recipient:raise ValueError("quote target direction mismatch")
        wires+=quote_wires(b["country"],quote_target,b["date_raw"])
    if set(request_ids)!={key for key,_,_ in wires}or len(set(request_ids.values()))!=len(request_ids):raise ValueError("exact original revision read IDs required")
    reads={}
    for key,op,wire in wires:
        rid=request_ids[key];record=journals[rid];intent=record.get("intent",{});receipt=record.get("receipt",{})
        if (record.get("status")!="received"or intent.get("request_id")!=rid or intent.get("operation")!=op or intent.get("payload")!=wire or
            {k:intent.get(k)for k in("pid","creation_time")}!=b["process_identity"]or receipt.get("id")!=rid or receipt.get("ok")is not True or receipt.get("thread_id")!=receipt.get("main_thread_id")or receipt.get("thread_id")is None):raise ValueError("original same-process native read journal mismatch")
        reads[key]=copy.deepcopy(receipt["result"])
    if recipient not in b["recipients"]:b=extend_target(b,recipient,{k:reads[k]for k in("identity","states")})
    if quote_target is not None:b=with_quote(b,b["country"],reads["quote"])
    return b


DEFAULT_FLAGS={FLAG:False}

def domain(kind):
    if kind not in FIELDS:raise ValueError("unsupported justification action")
    return dict(flag=FLAG,block=BLOCK,operation=OPERATION)

def check_process(game,identity):
    if _identity(identity)!={"pid":game.pid,"creation_time":game.creation_time}:raise RuntimeError("justification process changed; refreeze, never replay handles")


def read_target_journals(folder):
    import json
    from pathlib import Path
    return [json.loads(p.read_text(encoding="utf-8"))for p in sorted(Path(folder).glob("*.json"))]

def revise_result(block,row,recipient):
    b=state(block,block["country"]);reads=row.get("justification_revision_reads",{})
    if recipient not in b["recipients"]:b=extend_target(b,recipient,{key:reads[key]for key in("identity","states")})
    if "quote"in reads:b=with_quote(b,b["country"],reads["quote"])
    return b


def normalize_resource(resource):
    key,value=resource
    return ("diplomacy.pair",value)if key in("diplomacy.access.pair","diplomacy.justification.pair","diplomacy.pair")else(key,value)

def scoped_resources(country,resources):
    # Only pair locks are global. PP remains the established same-country key.
    normalized=[normalize_resource(r)for r in resources]
    return [r if r[0]=="diplomacy.pair"else(country,*r)for r in normalized]
