"""Formal v2 player adapter for renouncing own entry permission; no implicit replay."""
from __future__ import annotations
import copy
import native_military_access_revoke as sdk

OPERATION = sdk.OPERATION_V2
KIND = "diplomacy.access.renounce"
FLAG = "native_military_access_revoke"
BLOCK = "military_access_revoke_native"
PROPOSALS = {KIND: {"recipient"}}
FIELDS = {KIND: {"process_identity", "own_native_index", "expected_date", "actor", "recipient",
                 "actor_index", "recipient_index", "relation_handle", "start_date_raw", "before"}}


def ready(capabilities):
    return (isinstance(capabilities, dict) and capabilities.get("ok") is True and
            capabilities.get("operation") == OPERATION and capabilities.get("experimental") is False and
            capabilities.get("action") == "renounce_own_military_access" and
            capabilities.get("supported_actions") == ["renounce_own_military_access"] and
            all(capabilities.get(k) is True for k in ("ready", "abi_ready", "live_validated", "live_effect_verified", "normal_command_queue")))


def _identity(value):
    if (not isinstance(value, dict) or set(value) != {"pid", "creation_time"} or
            any(type(v) is not int or v <= 0 for v in value.values())):
        raise ValueError("exact originating process identity required")
    return copy.deepcopy(value)


def _snapshot(raw, own_index, date_raw, recipient_index=None):
    if (not isinstance(raw, dict) or raw.get("paused") is not True or raw.get("date_raw") != date_raw or
            raw.get("played_index") != own_index or raw.get("actor_index") != own_index or
            type(raw.get("recipient_index")) is not int or raw["recipient_index"] <= 0 or
            raw["recipient_index"] == own_index or raw.get("bilateral_inventory_complete") is not True or
            not isinstance(raw.get("relations"), list) or
            (recipient_index is not None and raw["recipient_index"] != recipient_index)):
        raise ValueError("paused current actor complete pair inventory required")
    return copy.deepcopy(raw)


def state(block, country, date_raw=None, own_index=None):
    sdk._tag(country)
    if (not isinstance(block, dict) or not ready(block.get("capabilities")) or
            block.get("country") != country or block.get("enabled", {}).get(FLAG) is not True or
            type(block.get("date_raw")) is not int or block["date_raw"] <= 0 or
            (date_raw is not None and block["date_raw"] != date_raw) or
            type(block.get("country_index")) is not int or block["country_index"] <= 0 or
            (own_index is not None and block["country_index"] != own_index) or not isinstance(block.get("pairs"), dict)):
        raise ValueError("formal renounce country/date/capability/opt-in mismatch")
    _identity(block.get("process_identity"))
    if "own_target_index" in block:
        _target_index(block["own_target_index"],country)
        if not set(block["own_target_index"]["targets"])<=set(block["pairs"]):raise ValueError("historical pair absent from fresh capture")
    for recipient, result in block["pairs"].items():
        sdk._tag(recipient)
        if recipient == country or result.get("ok") is not True or result.get("kind") != "native_military_access_revoke_read":
            raise ValueError("typed pair read wrapper required")
        _snapshot(result.get("snapshot"), block["country_index"], block["date_raw"])
    return copy.deepcopy(block)


def read_state(block, kind, args):
    if kind != KIND:
        raise ValueError("unsupported access lifecycle action")
    return {"process_identity": _identity(block["process_identity"]),
            "actor": block["country"], "recipient": args["recipient"],
            "snapshot": copy.deepcopy(block["pairs"][args["recipient"]]["snapshot"])}


def bind(kind, target, block, *, country, date_raw, own_index):
    b = state(block, country, date_raw, own_index)
    if kind != KIND or set(target) != PROPOSALS[KIND]:
        raise ValueError("renounce target requires exactly recipient")
    recipient = sdk._tag(target["recipient"])
    if recipient not in b["pairs"]:
        raise ValueError("recipient pair not frozen in observation")
    current = read_state(b, kind, {"recipient": recipient})
    row = sdk.exact_relation(current["snapshot"])
    sources=b.get("own_target_index",{}).get("targets",{}).get(recipient,[])
    if any(r.get("relation_handle")==row["handle"] and r.get("start_date_raw")==row["start_date_raw"] for r in sources):
        raise ValueError("historical Post for this exact permission requires reconciliation; no resend")
    args = dict(process_identity=_identity(b["process_identity"]), own_native_index=own_index,
                expected_date=date_raw, actor=country, recipient=recipient, actor_index=own_index,
                recipient_index=current["snapshot"]["recipient_index"], relation_handle=row["handle"],
                start_date_raw=row["start_date_raw"], before=current)
    payload(country, kind, args, build=True)
    return args


def payload(country, kind, args, *, build=False):
    if kind != KIND or set(args) != FIELDS[KIND]:
        raise ValueError("wrong frozen renounce fields")
    country = sdk._tag(country)
    for key in ("own_native_index", "actor_index", "recipient_index", "expected_date", "start_date_raw"):
        sdk._integer(args[key], key, positive=True)
    if country != args["actor"] or args["own_native_index"] != args["actor_index"]:
        raise ValueError("renounce requires current entry-right owner")
    identity = _identity(args["process_identity"])
    if (args["before"].get("process_identity") != identity or
            args["before"].get("actor") != country or args["before"].get("recipient") != args["recipient"]):
        raise ValueError("frozen process identity changed")
    snapshot = _snapshot(args["before"]["snapshot"], args["own_native_index"], args["expected_date"], args["recipient_index"])
    row = sdk.exact_relation(snapshot)
    if row["handle"] != args["relation_handle"] or row["start_date_raw"] != args["start_date_raw"]:
        raise ValueError("exact relation guard differs from frozen observation")
    return OPERATION, sdk._payload("probe_revoke" if build else "post_revoke", args["expected_date"], country,
                                  args["recipient"], args["relation_handle"], args["start_date_raw"])


def baseline(kind, args, current):
    payload(args["actor"], kind, frozen_args(args), build=True)
    if current != args["before"]:
        raise ValueError("complete renounce process/pair baseline changed")


def receipt_ready(raw, args, *, posted):
    return (isinstance(raw, dict) and raw.get("ok") is True and
            raw.get("kind") == "native_military_access_revoke_attempt" and
            raw.get("action") == "renounce_own_military_access" and
            raw.get("normal_ui_available") is True and raw.get("can_execute") is True and
            raw.get("post_attempted") is posted and raw.get("queue_accepted") is posted and
            raw.get("before") == args["before"]["snapshot"] and raw.get("effect_verified") is False and
            "cost_raw" in raw and raw["cost_raw"] is None and "cooldown_raw" in raw and raw["cooldown_raw"] is None)


def build_ready(raw, args, *, country):
    payload(country, KIND, frozen_args(args), build=True)
    return receipt_ready(raw, args, posted=False)


def effect(kind, args, current, *, before=None, after_clock=False, attempt=None):
    payload(args["actor"], kind, frozen_args(args), build=True)
    frozen = args["before"]
    if ((before is not None and before != frozen) or current.get("process_identity") != frozen["process_identity"] or
            current.get("actor") != args["actor"] or current.get("recipient") != args["recipient"]):
        return False
    if not receipt_ready(attempt, args, posted=True):
        return False
    after = copy.deepcopy(current.get("snapshot", {}))
    date = after.get("date_raw")
    if type(date) is not int or (date < args["expected_date"] if after_clock else date != args["expected_date"]):
        return False
    # Only time may advance for the post-clock comparison; protocol inventory stays exact.
    after["date_raw"] = args["expected_date"]
    return sdk.verify_effect(frozen["snapshot"], after, attempt)["effect_verified"]


def resources(kind, args):
    if kind != KIND:
        raise ValueError("unsupported access lifecycle action")
    return [("diplomacy.access.pair", "/".join(sorted((args["actor"], args["recipient"]))))]


def read_wires(country, kind, args, date):
    if kind != KIND or country != args["actor"]:
        raise ValueError("renounce actor mismatch")
    return [("relation", f"read_access {date} {country} {args['recipient']}")]


def collect(call, country, date_raw, own_index, tags, capabilities, flags, *, process_identity, target_index=None):
    """Root supplies the approved callback and process identity; this module never opens RPC."""
    if flags.get(FLAG) is not True or not ready(capabilities):
        raise ValueError("formal renounce explicit opt-in required")
    if target_index is not None:
        _target_index(target_index,country)
    tracked=(target_index or {}).get("targets",{})
    pairs = {}
    for tag in sorted((set(tags) | set(tracked)) - {country}):
        pairs[sdk._tag(tag)] = call("call", OPERATION, f"read_access {date_raw} {sdk._tag(country)} {tag}")
    block = dict(country=country, country_index=own_index, date_raw=date_raw,
                 capabilities=copy.deepcopy(capabilities), enabled=copy.deepcopy(flags),
                 process_identity=_identity(process_identity), pairs=pairs)
    if target_index is not None:block["own_target_index"]=copy.deepcopy(target_index)
    return state(block, country, date_raw, own_index)


def collections(block, country, date_raw):
    b = state(block, country, date_raw)
    rows = []
    for recipient, result in sorted(b["pairs"].items()):
        try:
            row = sdk.exact_relation(result["snapshot"])
        except ValueError:
            sources=b.get("own_target_index",{}).get("targets",{}).get(recipient)
            if sources:
                snapshot=result['snapshot'];matches=[r for r in snapshot['relations'] if r['owner_index']==snapshot['actor_index'] and r['first_index']==snapshot['actor_index'] and r['second_index']==snapshot['recipient_index'] and r['vtable_rva']==sdk.ACCESS_VTABLE]
                rows.append(dict(id=recipient,actor=country,recipient=recipient,current_direction_active=False if not matches else None,
                                 current_access_status="known_empty" if not matches else "ambiguous",current_direction_matches=len(matches),
                                 relation_handle=None,historical_target_sources=copy.deepcopy(sources),
                                 direction="actor_enters_recipient",cost_raw=None,cooldown_raw=None))
            continue
        value=dict(copy.deepcopy(row),id=recipient,actor=country,recipient=recipient,
                   direction="actor_enters_recipient",cost_raw=None,cooldown_raw=None)
        if "own_target_index" in b:
            value.update(current_direction_active=True,current_access_status="active",current_direction_matches=1,historical_target_sources=copy.deepcopy(b["own_target_index"]["targets"].get(recipient,[])))
        rows.append(value)
    return {"native_military_access_revoke": rows}


def check_process(game, identity):
    if _identity(identity) != {"pid": game.pid, "creation_time": game.creation_time}:
        raise RuntimeError("access lifecycle process changed; refreeze, never replay old handles")


def domain(kind):
    if kind != KIND: raise ValueError("unsupported access lifecycle action")
    return {"flag": FLAG, "block": BLOCK, "operation": OPERATION}


def frozen_args(args):
    return {key: args[key] for key in FIELDS[KIND]}


IDENTITY_OPERATION = "native_diplomacy_requests_v5"
TARGET_INDEX_SCHEMA = "iron.access-renounce-own-targets.v1"
TARGET_INDEX_SEMANTICS = "own_historical_pair_discovery_not_current_permission_or_replay_authority"


def supplement_wires(country, recipient, date_raw):
    """Only public TAG identity and actor-authorized pair read; never private inbox."""
    country,recipient=sdk._tag(country),sdk._tag(recipient)
    date_raw=sdk._integer(date_raw,"date_raw",positive=True)
    if country==recipient:raise ValueError("distinct supplement target required")
    return [("identity",IDENTITY_OPERATION,f"country_identity {date_raw} {recipient}"),
            ("relation",OPERATION,f"read_access {date_raw} {country} {recipient}")]


def extend_target(block, recipient, reads):
    """Return a new proposal revision input; never mutate the original capture."""
    b=state(block,block["country"],block["date_raw"],block["country_index"])
    recipient=sdk._tag(recipient)
    if recipient==b["country"] or recipient in b["pairs"]:raise ValueError("one uncaptured external target required")
    if not isinstance(reads,dict) or set(reads)!={"identity","relation"}:raise ValueError("exact public identity/pair supplement required")
    identity,relation=reads["identity"],reads["relation"]
    if (identity.get("ok") is not True or identity.get("kind")!="public_country_identity" or
        identity.get("requested_tag")!=recipient or identity.get("tag")!=recipient or identity.get("tag_known") is not True or
        identity.get("private_inbox_read") is not False or identity.get("date_raw")!=b["date_raw"] or
        type(identity.get("index"))is not int):raise ValueError("same-date public target TAG identity required")
    if relation.get("ok") is not True or relation.get("kind")!="native_military_access_revoke_read":raise ValueError("typed supplement pair wrapper required")
    _snapshot(relation.get("snapshot"),b["country_index"],b["date_raw"],identity["index"])
    b["pairs"][recipient]=copy.deepcopy(relation)
    # Supplement itself never grants authority: retain exact active direction/owner gates.
    bind(KIND,{"recipient":recipient},b,country=b["country"],date_raw=b["date_raw"],own_index=b["country_index"])
    return b


def target_index_from_records(records, country):
    """Discover own historical Post targets without treating them as fresh permissions."""
    country=sdk._tag(country);targets={}
    for record in records:
        intent=record.get("intent",{});words=intent.get("payload","").split()
        if intent.get("operation")!=OPERATION or len(words)!=6 or words[0]!="post_revoke" or words[2]!=country:continue
        try:
            recipient=sdk._tag(words[3]);date=int(words[1]);start=int(words[5])
            wire=sdk._payload("post_revoke",date,country,recipient,words[4],start)
            if wire!=intent["payload"]:continue
            process=_identity({k:intent.get(k)for k in("pid","creation_time")})
            rid=intent["request_id"]
            if not isinstance(rid,str)or not rid:continue
        except (KeyError,TypeError,ValueError):continue
        receipt=record.get("receipt",{});raw=receipt.get("result",{})
        raw=raw if isinstance(raw,dict)else{}
        matched=(record.get("status")=="received" and receipt.get("id")==rid and
                 receipt.get("thread_id")==receipt.get("main_thread_id"))
        if matched and raw.get("post_attempted") is False and raw.get("queue_accepted") is False:continue
        confirmed=(matched and receipt.get("ok")is True and raw.get("ok")is True and
                   raw.get("kind")=="native_military_access_revoke_attempt" and
                   raw.get("action")=="renounce_own_military_access" and raw.get("post_attempted")is True and raw.get("queue_accepted")is True)
        source=dict(request_id=rid,source_process_identity=process,post_date_raw=date,
                    relation_handle=words[4],start_date_raw=start,outcome="queue_accepted"if confirmed else"unknown",
                    source="own_native_request_journal")
        targets.setdefault(recipient,[]).append(source)
    return dict(schema=TARGET_INDEX_SCHEMA,country=country,semantics=TARGET_INDEX_SEMANTICS,
                targets={tag:sorted(rows,key=lambda r:r["request_id"])for tag,rows in sorted(targets.items())})


def _target_index(index,country):
    if (not isinstance(index,dict)or set(index)!={"schema","country","semantics","targets"}or
        index["schema"]!=TARGET_INDEX_SCHEMA or index["country"]!=country or index["semantics"]!=TARGET_INDEX_SEMANTICS or
        not isinstance(index["targets"],dict)):raise ValueError("own renounce historical target index required")
    for tag,rows in index["targets"].items():
        if sdk._tag(tag)==country or not isinstance(rows,list)or not rows:raise ValueError("invalid historical target scope")
    return index


def validate_target_index(block,journals):
    index=_target_index(block["own_target_index"],block["country"])
    ids=[r["request_id"]for rows in index["targets"].values()for r in rows]
    if len(ids)!=len(set(ids)):raise ValueError("duplicate historical source")
    if target_index_from_records([journals[rid]for rid in ids],block["country"])!=index:raise ValueError("historical targets differ from original journals")
    if not set(index["targets"])<=set(block["pairs"]):raise ValueError("historical pair missing fresh readback")
    return True


def read_target_journals(folder):
    import json
    from pathlib import Path
    return [json.loads(p.read_text(encoding="utf-8"))for p in sorted(Path(folder).glob("*.json"))]
