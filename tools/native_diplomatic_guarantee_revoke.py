"""Normal withdrawal of one currently played country's outgoing independence guarantee."""
from copy import deepcopy
from decimal import Decimal

from army_actions import many
from native_diplomacy_requests import _integer, _tag
from native_military_access_revoke import _payload
from native_military_access_revoke_actions import _identity, _snapshot, check_process
from native_military_access_granted_revoke import _membership_identity, _object_identity
from show_context import native_date_hours


MODULE = "diplomatic_guarantee_revoke"
KIND = "diplomacy.guarantee.revoke"
FLAG = "native_diplomatic_guarantee_revoke"
BLOCK = "diplomatic_guarantee_revoke_native"
OPERATION = "native_diplomatic_guarantee_revoke_v1"
ACTION = "revoke_outgoing_guarantee"
SAVE_PURPOSE = "diplomatic_guarantee_revoke_effect"
VTABLE = "0x29dd148"
READ_KIND = "native_diplomatic_guarantee_revoke_read"
ATTEMPT_KIND = "native_diplomatic_guarantee_revoke_attempt"
PROPOSALS = {KIND: {"recipient"}}
FIELDS = {KIND: {
    "actor", "recipient", "process_identity", "own_native_index", "actor_index", "recipient_index",
    "expected_date", "relation_handle", "start_date_raw", "before",
    "expected_actor_pp_raw", "expected_world_tension_raw", "cost_raw", "tension_quote_raw",
}}
AMOUNTS = ("actor_pp_raw", "world_tension_raw")
QUOTE_FIELDS = {"cost_raw", "tension_quote_raw", "normal_ui_available", "can_execute"}


def ready(status):
    return isinstance(status, dict) and status.get("operation") == OPERATION and status.get("experimental") is False and all(
        status.get(key) is True for key in ("ok", "ready", "abi_ready", "normal_command_queue", ACTION)
    )


def domain(kind):
    if kind != KIND:
        raise ValueError("unknown guarantee action")
    return {"flag": FLAG, "block": BLOCK, "operation": OPERATION}


def read_wire(date, actor, peer):
    if actor == peer:
        raise ValueError("guarantee requires two different countries")
    return f"read_guarantee {_integer(date, 'date_raw', positive=True)} {_tag(actor)} {_tag(peer)}"


def project_snapshot(raw):
    # Peer PP is permitted as private save evidence, never as a player-visible input.
    if not isinstance(raw, dict):
        raise ValueError("typed native guarantee snapshot required")
    return deepcopy({key: value for key, value in raw.items() if key != "recipient_pp_raw"})


def _pair(raw, actor, date, peer=None):
    found = _snapshot(project_snapshot(raw), actor, date, peer)
    if any(type(found.get(key)) is not int for key in AMOUNTS):
        raise ValueError("exact political power and world tension snapshot required")
    return found


def _quote(raw):
    if (
        not isinstance(raw, dict) or set(raw) != QUOTE_FIELDS
        or type(raw["cost_raw"]) is not int or raw["cost_raw"] < 0
        or type(raw["tension_quote_raw"]) is not int
        or any(type(raw[key]) is not bool for key in ("normal_ui_available", "can_execute"))
    ):
        raise ValueError("typed stock guarantee quote required")
    return raw


def exact_guarantee(raw):
    owner, peer = raw["actor_index"], raw["recipient_index"]
    found = [row for row in raw["relations"] if row["vtable_rva"] == VTABLE
             and (row["owner_index"], row["first_index"], row["second_index"]) == (owner, owner, peer)]
    if len(found) != 1:
        raise ValueError("exact unique outgoing independence guarantee required")
    return found[0]


def state(block, country, date_raw=None, own_index=None):
    if (
        not isinstance(block, dict) or _tag(country) != block.get("country")
        or block.get("enabled", {}).get(FLAG) is not True or not ready(block.get("capabilities"))
        or not isinstance(block.get("pairs"), dict)
    ):
        raise ValueError("guarantee revocation requires a frozen opted-in own country")
    date = _integer(block["date_raw"], "date_raw", positive=True)
    index = _integer(block["country_index"], "country_index", positive=True)
    if (date_raw is not None and date_raw != date) or (own_index is not None and own_index != index):
        raise ValueError("guarantee inventory date or country index changed")
    _identity(block.get("process_identity"))
    projected = deepcopy(block)
    for peer, result in projected["pairs"].items():
        read_wire(date, country, peer)
        if result.get("ok") is not True or result.get("kind") != READ_KIND:
            raise ValueError("typed guarantee pair read required")
        result["snapshot"] = _pair(result["snapshot"], index, date)
        if result.get("quote") is not None:
            _quote(result["quote"])
            exact_guarantee(result["snapshot"])
    return projected


def collect(call, country, date_raw, own_index, tags, capabilities, flags, *, process_identity):
    if flags.get(FLAG) is not True or not ready(capabilities):
        raise ValueError("guarantee revocation requires the exact opt-in backend")
    pairs = {peer: call("call", OPERATION, read_wire(date_raw,country,peer)) for peer in sorted(set(tags) - {country})}
    return state({
        "country":country, "country_index":own_index, "date_raw":date_raw, "pairs":pairs,
        "enabled":flags, "capabilities":capabilities, "process_identity":process_identity,
    },country,date_raw,own_index)


def read_state(block, kind, args):
    domain(kind)
    return {
        "actor":block["country"], "recipient":args["recipient"],
        "process_identity":_identity(block["process_identity"]),
        "snapshot":project_snapshot(block["pairs"][args["recipient"]]["snapshot"]),
    }


def frozen_args(args):
    return {key:args[key] for key in FIELDS[KIND]}


def bind(kind, target, block, *, country, date_raw, own_index):
    if kind != KIND or set(target) != PROPOSALS[KIND]:
        raise ValueError("choose only the recipient of your existing guarantee")
    frozen = state(block,country,date_raw,own_index)
    recipient = _tag(target["recipient"])
    if recipient not in frozen["pairs"]:
        raise ValueError("recipient is absent from the actor's captured bilateral inventory")
    before = read_state(frozen,kind,target)
    raw = before["snapshot"]
    relation = exact_guarantee(raw)
    quote = _quote(frozen["pairs"][recipient]["quote"])
    if not quote["normal_ui_available"] or not quote["can_execute"]:
        raise ValueError("normal guarantee rule or affordability rejects this withdrawal")
    args = {
        "actor":country, "recipient":recipient, "process_identity":before["process_identity"],
        "own_native_index":own_index, "actor_index":own_index, "recipient_index":raw["recipient_index"],
        "expected_date":date_raw, "relation_handle":relation["handle"], "start_date_raw":relation["start_date_raw"],
        "expected_actor_pp_raw":raw["actor_pp_raw"], "expected_world_tension_raw":raw["world_tension_raw"],
        "cost_raw":quote["cost_raw"], "tension_quote_raw":quote["tension_quote_raw"], "before":before,
    }
    payload(country,kind,args,build=True)
    return args


def payload(country, kind, args, *, build=False):
    if kind != KIND or set(args) != FIELDS[KIND] or _tag(country) != args["actor"] or args["own_native_index"] != args["actor_index"]:
        raise ValueError("exact actor-owned outgoing guarantee required")
    before = args["before"]
    if (before["process_identity"], before["actor"], before["recipient"]) != (
        _identity(args["process_identity"]), country, args["recipient"]
    ):
        raise ValueError("frozen process or pair changed")
    raw = _pair(before["snapshot"],args["actor_index"],args["expected_date"],args["recipient_index"])
    if raw != before["snapshot"]:
        raise ValueError("private peer balances cannot be sealed into a player action")
    row = exact_guarantee(raw)
    if (row["handle"],row["start_date_raw"]) != (args["relation_handle"],args["start_date_raw"]):
        raise ValueError("frozen guarantee handle or starting hour changed")
    if (raw["actor_pp_raw"],raw["world_tension_raw"]) != (args["expected_actor_pp_raw"],args["expected_world_tension_raw"]):
        raise ValueError("frozen political power or world tension changed")
    if any(type(args[key]) is not int for key in ("expected_actor_pp_raw","expected_world_tension_raw","cost_raw","tension_quote_raw")) or not 0 <= args["cost_raw"] <= args["expected_actor_pp_raw"]:
        raise ValueError("typed affordable stock revoke quote required")
    wire = _payload("probe_revoke" if build else "post_revoke",args["expected_date"],country,args["recipient"],
                    args["relation_handle"],args["start_date_raw"])
    return OPERATION, f"{wire} {args['expected_actor_pp_raw']} {args['expected_world_tension_raw']} {args['cost_raw']} {args['tension_quote_raw']}"


def receipt_ready(receipt,args,*,posted):
    if not isinstance(receipt,dict) or not isinstance(receipt.get("before"),dict):
        return False
    expected_quote = {"cost_raw":args["cost_raw"],"tension_quote_raw":args["tension_quote_raw"],
                      "normal_ui_available":True,"can_execute":True}
    flags = {"ok":True,"command_created":True,"post_attempted":posted,"queue_accepted":posted,"effect_verified":False}
    return (
        receipt.get("kind")==ATTEMPT_KIND and receipt.get("action")==ACTION
        and project_snapshot(receipt["before"])==args["before"]["snapshot"] and receipt.get("quote")==expected_quote
        and all(receipt.get(key) is value for key,value in flags.items())
    )


def build_ready(receipt,args,*,country):
    payload(country,KIND,frozen_args(args),build=True)
    return receipt_ready(receipt,args,posted=False)


def baseline(kind,args,current):
    payload(args["actor"],kind,frozen_args(args),build=True)
    if current!=args["before"]:
        raise ValueError("frozen outgoing guarantee or balances changed before Post")


def effect(kind,args,current,*,before=None,after_clock=False,attempt=None):
    try:
        payload(args["actor"],kind,frozen_args(args),build=True)
        old=args["before"]
        if ((before is not None and before!=old) or not receipt_ready(attempt,args,posted=True)
                or any(current[key]!=old[key] for key in ("actor","recipient","process_identity"))):
            return False
        date=current["snapshot"]["date_raw"] if after_clock else args["expected_date"]
        if after_clock and date <= args["expected_date"]:
            return False
        later=_pair(current["snapshot"],args["actor_index"],date,args["recipient_index"])
        removed=_object_identity(exact_guarantee(old["snapshot"]))
        retained=sorted(_membership_identity(row) for row in old["snapshot"]["relations"] if _object_identity(row)!=removed)
        if sorted(_membership_identity(row) for row in later["relations"])!=retained:
            return False
        return after_clock or later["actor_pp_raw"]==args["expected_actor_pp_raw"]-args["cost_raw"]
    except (KeyError,TypeError,ValueError):
        return False


def resources(kind,args):
    domain(kind)
    return [("diplomacy.pair","/".join(sorted((args["actor"],args["recipient"])))),("political_power",None)]


def read_wires(country,kind,args,date):
    domain(kind)
    if country!=args["actor"]:
        raise ValueError("guarantee read actor mismatch")
    return [("relation",read_wire(date,country,args["recipient"]))]


def collections(block,country,date_raw):
    frozen=state(block,country,date_raw)
    result=[]
    for peer,raw in sorted(frozen["pairs"].items()):
        quote=raw.get("quote")
        if quote is None or not quote["normal_ui_available"] or not quote["can_execute"]:
            continue
        relation=exact_guarantee(raw["snapshot"])
        result.append({"id":peer,"actor":country,"recipient":peer,"start_date_raw":relation["start_date_raw"],
                       "cost_raw":quote["cost_raw"],"world_tension_quote_raw":quote["tension_quote_raw"],
                       "scope":"our_existing_outgoing_independence_guarantees"})
    return {FLAG:result}


def _saved_guarantees(parsed,tags):
    result=[]
    for owner in tags:
        state=parsed["countries"][owner]["diplomacy"]["active_relations"]
        for peer,relations in state.items():
            for row in many(relations.get("guarantee")):
                first,second=_tag(row["first"]),_tag(row["second"])
                if (first,second)!=(owner,peer):
                    raise ValueError("unexpected saved outgoing guarantee direction")
                result.append((owner,peer,native_date_hours(row["start_date"])))
    return sorted(result)


def _saved_pp(parsed,tag):
    amount=Decimal(str(parsed["countries"][tag]["politics"]["political_power"]))*100000
    if amount!=amount.to_integral_value():
        raise ValueError("stock political power is not represented by native fixed point")
    return int(amount)


def saved_effect(args,before,after,*,after_clock=False):
    actor,peer=args["actor"],args["recipient"]
    start,end=native_date_hours(before["date"]),native_date_hours(after["date"])
    if start!=args["expected_date"] or (end<=start if after_clock else end!=start):
        return False
    if not after_clock and after.get("player")!=actor:
        return False
    expected=_saved_guarantees(before,(actor,peer))
    removed=(actor,peer,args["start_date_raw"])
    if expected.count(removed)!=1:
        return False
    expected.remove(removed)
    return _saved_guarantees(after,(actor,peer))==expected and (
        after_clock or (
            _saved_pp(before,actor)==args["expected_actor_pp_raw"]
            and _saved_pp(after,actor)==args["expected_actor_pp_raw"]-args["cost_raw"]
            and _saved_pp(before,peer)==_saved_pp(after,peer)
        )
    )
