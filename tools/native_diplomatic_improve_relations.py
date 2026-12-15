"""Start or stop one ordinary outgoing improve-relations action."""
from copy import deepcopy

from army_actions import many
from native_diplomacy_requests import _integer, _tag
from native_diplomatic_guarantee_revoke import _saved_pp
from native_military_access_granted_revoke import _membership_identity, _object_identity
from native_military_access_revoke_actions import _identity, _snapshot, check_process
from show_context import native_date_hours


MODULE = "diplomatic_improve_relations"
FLAG = "native_diplomatic_improve_relations"
BLOCK = "diplomatic_improve_relations_native"
OPERATION = "native_diplomatic_improve_relations_v1"
START = "diplomacy.improve_relations.start"
STOP = "diplomacy.improve_relations.stop"
KINDS = {START: "start", STOP: "stop"}
SAVE_PURPOSE = "diplomatic_improve_relations_effect"
VTABLE = "0x29dcf08"
READ_KIND = "native_diplomatic_improve_relations_read"
ATTEMPT_KIND = "native_diplomatic_improve_relations_attempt"
PROPOSALS = {kind: {"recipient"} for kind in KINDS}
ACTION_FIELDS = {
    "action", "actor", "recipient", "process_identity", "own_native_index", "actor_index", "recipient_index",
    "expected_date", "relation_handle", "start_date_raw", "before", "expected_actor_pp_raw",
    "immediate_cost_raw", "daily_cost_raw",
}
FIELDS = {kind: ACTION_FIELDS for kind in KINDS}
COST_FIELDS = ("immediate_cost_raw", "daily_cost_raw")


def ready(status, kind=None):
    if kind is not None and kind not in KINDS:
        return False
    return (
        isinstance(status, dict) and status.get("operation") == OPERATION
        and status.get("experimental") is False
        and all(status.get(name) is True for name in (
            "ok", "ready", "abi_ready", "normal_command_queue", "start_improve_relations", "stop_improve_relations",
        ))
    )


def domain(kind):
    if kind not in KINDS:
        raise ValueError("Unknown improve-relations action")
    return {"flag": FLAG, "block": BLOCK, "operation": OPERATION}


def read_wire(date, actor, recipient):
    if _tag(actor) == _tag(recipient):
        raise ValueError("Improve relations requires two distinct countries")
    return f"read_relations {_integer(date, 'date_raw', positive=True)} {actor} {recipient}"


def _pair(raw, actor_index, date, recipient_index=None):
    pair = _snapshot(raw, actor_index, date, recipient_index)
    if type(pair.get("actor_pp_raw")) is not int:
        raise ValueError("Exact native political power is required")
    return pair


def _outgoing(pair):
    actor, peer = pair["actor_index"], pair["recipient_index"]
    rows = [row for row in pair["relations"] if row["vtable_rva"] == VTABLE
            and (row["first_index"], row["second_index"]) == (actor, peer)]
    if not rows:
        return None
    # The stock relation is one object registered by both countries (one save instance).
    memberships = {row["owner_index"]: row for row in rows}
    if len(rows) != 2 or set(memberships) != {actor, peer} or len(set(map(_object_identity, rows))) != 1:
        raise ValueError("Exact outgoing improve-relations instance missing from one or both countries")
    return memberships[actor]


def _key(relation):
    return (relation["handle"], relation["start_date_raw"]) if relation else ("0x0", 0)


def _quote(raw):
    flags = ("normal_ui_available", "can_execute")
    if (
        not isinstance(raw, dict) or set(raw) != {*COST_FIELDS, *flags}
        or any(type(raw[name]) is not int or raw[name] < 0 for name in COST_FIELDS)
        or any(type(raw[name]) is not bool for name in flags)
    ):
        raise ValueError("Exact stock immediate and daily improve-relations quote required")
    return raw


def state(block, country, date_raw=None, own_index=None):
    if (
        not isinstance(block, dict) or _tag(country) != block.get("country")
        or block.get("enabled", {}).get(FLAG) is not True or not ready(block.get("capabilities"))
        or not isinstance(block.get("pairs"), dict)
    ):
        raise ValueError("Improve relations requires a frozen opted-in own country")
    date = _integer(block["date_raw"], "date_raw", positive=True)
    index = _integer(block["country_index"], "country_index", positive=True)
    if (date_raw is not None and date_raw != date) or (own_index is not None and own_index != index):
        raise ValueError("Improve-relations inventory date or country index changed")
    _identity(block.get("process_identity"))
    for recipient, raw in block["pairs"].items():
        read_wire(date, country, recipient)
        if raw.get("ok") is not True or raw.get("kind") != READ_KIND:
            raise ValueError("Typed improve-relations pair read required")
        pair = _pair(raw.get("snapshot"), index, date)
        mode = "stop" if _outgoing(pair) else "start"
        quote = _quote(raw.get("quote"))
        if raw.get("action") != mode or (mode == "stop" and quote["immediate_cost_raw"] != 0):
            raise ValueError("Stock action and current own relation disagree")
    return deepcopy(block)


def collect(call, country, date_raw, own_index, tags, capabilities, flags, *, process_identity):
    if flags.get(FLAG) is not True or not ready(capabilities):
        raise ValueError("Improve relations requires opt-in and its exact backend")
    pairs = {
        peer: call("call", OPERATION, read_wire(date_raw, country, peer)) for peer in sorted(set(tags) - {country})
    }
    return state({
        "country": country, "country_index": own_index, "date_raw": date_raw, "pairs": pairs,
        "enabled": flags, "capabilities": capabilities, "process_identity": process_identity,
    }, country, date_raw, own_index)


def read_state(block, kind, args):
    domain(kind)
    return {
        "actor": block["country"], "recipient": args["recipient"],
        "process_identity": _identity(block["process_identity"]),
        "snapshot": deepcopy(block["pairs"][args["recipient"]]["snapshot"]),
    }


def frozen_args(args):
    return {key: args[key] for key in ACTION_FIELDS}


def bind(kind, target, block, *, country, date_raw, own_index):
    if kind not in KINDS or set(target) != PROPOSALS[kind]:
        raise ValueError("Choose only one captured recipient")
    frozen = state(block, country, date_raw, own_index)
    recipient = _tag(target["recipient"])
    if recipient not in frozen["pairs"]:
        raise ValueError("Recipient was not captured for this actor")
    raw = frozen["pairs"][recipient]
    quote = _quote(raw["quote"])
    if raw["action"] != KINDS[kind] or not quote["normal_ui_available"] or not quote["can_execute"]:
        raise ValueError("The requested start or stop is not offered by the normal stock menu")
    before = read_state(frozen, kind, target)
    pair = before["snapshot"]
    handle, start = _key(_outgoing(pair))
    args = {
        "action": KINDS[kind], "actor": country, "recipient": recipient, "process_identity": before["process_identity"],
        "own_native_index": own_index, "actor_index": own_index, "recipient_index": pair["recipient_index"],
        "expected_date": date_raw, "relation_handle": handle, "start_date_raw": start, "before": before,
        "expected_actor_pp_raw": pair["actor_pp_raw"], **{key: quote[key] for key in COST_FIELDS},
    }
    payload(country, kind, args, build=True)
    return args


def payload(country, kind, args, *, build=False):
    if (
        kind not in KINDS or set(args) != FIELDS[kind] or args["action"] != KINDS[kind]
        or _tag(country) != args["actor"] or args["own_native_index"] != args["actor_index"]
    ):
        raise ValueError("Exact actor-owned improve-relations fields required")
    before = args["before"]
    if (before["process_identity"], before["actor"], before["recipient"]) != (
        _identity(args["process_identity"]), country, args["recipient"],
    ):
        raise ValueError("Frozen process or bilateral pair changed")
    read_wire(args["expected_date"], country, args["recipient"])
    pair = _pair(before["snapshot"], args["actor_index"], args["expected_date"], args["recipient_index"])
    outgoing = _outgoing(pair)
    if bool(outgoing) != (kind == STOP) or _key(outgoing) != (args["relation_handle"], args["start_date_raw"]):
        raise ValueError("Frozen outgoing improve-relations identity changed")
    if pair["actor_pp_raw"] != args["expected_actor_pp_raw"] or type(args["expected_actor_pp_raw"]) is not int:
        raise ValueError("Frozen own political power changed")
    if (
        any(type(args[key]) is not int or args[key] < 0 for key in COST_FIELDS)
        or (kind == START and args["immediate_cost_raw"] >= args["expected_actor_pp_raw"])
        or (kind == STOP and args["immediate_cost_raw"] != 0)
    ):
        raise ValueError("The frozen stock political-power quote is invalid or unaffordable")
    verb = ("probe_" if build else "post_") + args["action"]
    return OPERATION, (
        f"{verb} {args['expected_date']} {country} {args['recipient']} "
        f"{args['relation_handle']} {args['start_date_raw']} {args['expected_actor_pp_raw']} "
        f"{args['immediate_cost_raw']} {args['daily_cost_raw']}"
    )


def receipt_ready(receipt, args, *, posted):
    if not isinstance(receipt, dict):
        return False
    quote = {**{key: args[key] for key in COST_FIELDS}, "normal_ui_available": True, "can_execute": True}
    flags = {
        "ok": True, "command_created": True, "effect_verified": False,
        "post_attempted": posted, "queue_accepted": posted,
    }
    return (
        receipt.get("kind") == ATTEMPT_KIND and receipt.get("action") == args["action"]
        and receipt.get("before") == args["before"]["snapshot"] and receipt.get("quote") == quote
        and all(receipt.get(key) is value for key, value in flags.items())
    )


def build_ready(receipt, args, *, country):
    kind = START if args["action"] == "start" else STOP
    payload(country, kind, frozen_args(args), build=True)
    return receipt_ready(receipt, args, posted=False)


def baseline(kind, args, current):
    payload(args["actor"], kind, frozen_args(args), build=True)
    if current != args["before"]:
        raise ValueError("Frozen improvement, bilateral inventory, or own political power changed")


def effect(kind, args, current, *, before=None, after_clock=False, attempt=None):
    try:
        payload(args["actor"], kind, frozen_args(args), build=True)
        frozen = args["before"]
        if (
            (before is not None and before != frozen) or not receipt_ready(attempt, args, posted=True)
            or any(current[key] != frozen[key] for key in ("actor", "recipient", "process_identity"))
        ):
            return False
        date = current["snapshot"]["date_raw"] if after_clock else args["expected_date"]
        if type(date) is not int or (after_clock and date <= args["expected_date"]):
            return False
        prior = frozen["snapshot"]
        later = _pair(current["snapshot"], args["actor_index"], date, args["recipient_index"])
        earlier_relation, later_relation = _outgoing(prior), _outgoing(later)
        if kind == START:
            if not later_relation or later_relation["start_date_raw"] != args["expected_date"]:
                return False
            new_id = _object_identity(later_relation)
            earlier_rows = prior["relations"]
            later_rows = [row for row in later["relations"] if _object_identity(row) != new_id]
        else:
            if later_relation is not None:
                return False
            removed_id = _object_identity(earlier_relation)
            earlier_rows = [row for row in prior["relations"] if _object_identity(row) != removed_id]
            later_rows = later["relations"]
        if sorted(map(_membership_identity, earlier_rows)) != sorted(map(_membership_identity, later_rows)):
            return False
        return after_clock or later["actor_pp_raw"] == args["expected_actor_pp_raw"] - args["immediate_cost_raw"]
    except (KeyError, TypeError, ValueError):
        return False


def resources(kind, args):
    domain(kind)
    return [("diplomacy.pair", "/".join(sorted((args["actor"], args["recipient"])))), ("political_power", None)]


def read_wires(country, kind, args, date):
    domain(kind)
    if country != args["actor"]:
        raise ValueError("Improve-relations read actor mismatch")
    return [("relation", read_wire(date, country, args["recipient"]))]


def collections(block, country, date_raw):
    frozen = state(block, country, date_raw)
    offered = []
    for recipient, raw in sorted(frozen["pairs"].items()):
        quote = raw["quote"]
        if not (quote["normal_ui_available"] and quote["can_execute"]):
            continue
        row = _outgoing(raw["snapshot"])
        offered.append({
            "id": recipient, "actor": country, "recipient": recipient, "action": raw["action"],
            "outgoing_active": row is not None, "start_date_raw": row["start_date_raw"] if row else None,
            "immediate_cost_raw": quote["immediate_cost_raw"], "daily_cost_if_active_raw": quote["daily_cost_raw"],
            "scope": "own_outgoing_improve_relations",
        })
    return {FLAG: offered}


def _saved_pair(parsed, actor, recipient):
    records = []
    for owner, peer in ((actor, recipient), (recipient, actor)):
        pair = parsed["countries"][owner]["diplomacy"].get("active_relations", {}).get(peer, {})
        for row in many(pair.get("improve_relation")):
            if (_tag(row["first"]), _tag(row["second"])) != (owner, peer):
                raise ValueError("Unexpected saved improve-relations direction")
            records.append((owner, peer, native_date_hours(row["start_date"])))
    return sorted(records)


def saved_effect(args, before, after, *, after_clock=False):
    """Verify the paid balance and exact two directed stock instances, never opinion drift."""
    actor, recipient = args["actor"], args["recipient"]
    start, finish = native_date_hours(before["date"]), native_date_hours(after["date"])
    if start != args["expected_date"] or (finish <= start if after_clock else finish != start):
        return False
    if not after_clock and after.get("player") != actor:
        return False
    expected = _saved_pair(before, actor, recipient)
    prior = [row for row in expected if row[:2] == (actor, recipient)]
    if args["action"] == "start" and not prior:
        expected.append((actor, recipient, start))
    elif args["action"] == "stop" and prior == [(actor, recipient, args["start_date_raw"])]:
        expected.remove(prior[0])
    else:
        return False
    if _saved_pair(after, actor, recipient) != sorted(expected):
        return False
    return after_clock or (
        _saved_pp(before, actor) == args["expected_actor_pp_raw"]
        and _saved_pp(after, actor) == args["expected_actor_pp_raw"] - args["immediate_cost_raw"]
        and _saved_pp(before, recipient) == _saved_pp(after, recipient)
    )
