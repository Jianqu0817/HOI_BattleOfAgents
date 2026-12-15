"""Create one ordinary actor-owned independence guarantee for a captured peer."""
from copy import deepcopy

from native_diplomacy_requests import _integer, _tag
from native_diplomatic_guarantee_revoke import VTABLE, _quote, _saved_guarantees, _saved_pp
from native_military_access_granted_revoke import _membership_identity, _object_identity
from native_military_access_revoke_actions import _identity, _snapshot, check_process
from show_context import native_date_hours


MODULE = "diplomatic_guarantee_create"
KIND = "diplomacy.guarantee.create"
FLAG = "native_diplomatic_guarantee_create"
BLOCK = "diplomatic_guarantee_create_native"
OPERATION = "native_diplomatic_guarantee_create_v1"
ACTION = "create_outgoing_guarantee"
SAVE_PURPOSE = "diplomatic_guarantee_create_effect"
READ_KIND = "native_diplomatic_guarantee_create_read"
ATTEMPT_KIND = "native_diplomatic_guarantee_create_attempt"
PROPOSALS = {KIND: {"recipient"}}
FIELDS = {KIND: {
    "actor", "recipient", "process_identity", "own_native_index", "actor_index", "recipient_index", "expected_date",
    "own_outgoing_count", "before", "expected_actor_pp_raw", "expected_world_tension_raw", "cost_raw", "tension_quote_raw",
}}


def ready(status):
    return (
        isinstance(status, dict) and status.get("operation") == OPERATION and status.get("experimental") is False
        and all(status.get(key) is True for key in ("ok", "ready", "abi_ready", "normal_command_queue", ACTION))
    )


def domain(kind):
    if kind != KIND:
        raise ValueError("Unknown guarantee creation action")
    return {"flag": FLAG, "block": BLOCK, "operation": OPERATION}


def read_wire(date, actor, recipient):
    if _tag(actor) == _tag(recipient):
        raise ValueError("An independence guarantee requires a distinct recipient")
    return f"read_guarantee {_integer(date, 'date_raw', positive=True)} {actor} {recipient}"


def _target(pair):
    actor, peer = pair["actor_index"], pair["recipient_index"]
    own = [row for row in pair["own_outgoing_guarantees"] if row["second_index"] == peer]
    memberships = [row for row in pair["relations"] if row["vtable_rva"] == VTABLE
                   and (row["first_index"], row["second_index"]) == (actor, peer)]
    if not own and not memberships:
        return None
    # One directed relation object is registered in the actor and the recipient.
    if (len(own) != 1 or len(memberships) != 2
        or {row["owner_index"] for row in memberships} != {actor, peer}
        or any(_object_identity(row) != _object_identity(own[0]) for row in memberships)):
        raise ValueError("Existing guarantee is not an exact bilateral stock instance")
    return own[0]


def _pair(raw, index, date, recipient_index=None):
    pair = _snapshot(raw, index, date, recipient_index)
    if (
        any(type(pair.get(key)) is not int for key in ("actor_pp_raw", "world_tension_raw"))
        or not isinstance(pair.get("own_outgoing_guarantees"), list)
    ):
        raise ValueError("Complete outgoing guarantee inventory and exact political power/tension required")
    outgoing = pair["own_outgoing_guarantees"]
    if (
        any(row["vtable_rva"] != VTABLE or row["owner_index"] != index or row["first_index"] != index
            or type(row["second_index"]) is not int or row["second_index"] <= 0 or row["second_index"] == index
            or type(row["start_date_raw"]) is not int or row["start_date_raw"] <= 0 for row in outgoing)
        or len({row["second_index"] for row in outgoing}) != len(outgoing)
    ):
        raise ValueError("Outgoing guarantees must be distinct and owned by the actor")
    _target(pair)
    return pair


def state(block, country, date_raw=None, own_index=None):
    if (
        not isinstance(block, dict) or _tag(country) != block.get("country")
        or block.get("enabled", {}).get(FLAG) is not True or not ready(block.get("capabilities"))
        or not isinstance(block.get("pairs"), dict)
    ):
        raise ValueError("Guarantee creation requires the current opted-in actor")
    date = _integer(block["date_raw"], "date_raw", positive=True)
    index = _integer(block["country_index"], "country_index", positive=True)
    if (date_raw is not None and date_raw != date) or (own_index is not None and own_index != index):
        raise ValueError("Frozen guarantee date or actor changed")
    _identity(block.get("process_identity"))
    for recipient, raw in block["pairs"].items():
        read_wire(date, country, recipient)
        if raw.get("ok") is not True or raw.get("kind") != READ_KIND:
            raise ValueError("Typed guarantee creation pair required")
        pair = _pair(raw["snapshot"], index, date)
        if _target(pair):
            if raw.get("quote") is not None:
                raise ValueError("An existing guarantee has no ordinary creation quote")
        else:
            _quote(raw.get("quote"))
    return deepcopy(block)


def collect(call, country, date_raw, own_index, tags, capabilities, flags, *, process_identity):
    if flags.get(FLAG) is not True or not ready(capabilities):
        raise ValueError("Guarantee creation requires its exact opted-in native backend")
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
    return {key: args[key] for key in FIELDS[KIND]}


def bind(kind, target, block, *, country, date_raw, own_index):
    if kind != KIND or set(target) != PROPOSALS[KIND]:
        raise ValueError("Choose only the recipient of the new guarantee")
    frozen = state(block, country, date_raw, own_index)
    recipient = _tag(target["recipient"])
    if recipient not in frozen["pairs"]:
        raise ValueError("Recipient is not in the actor's captured pair inventory")
    before = read_state(frozen, kind, target)
    raw = before["snapshot"]
    if _target(raw):
        raise ValueError("The actor already guarantees this recipient")
    quote = _quote(frozen["pairs"][recipient]["quote"])
    if not quote["normal_ui_available"] or not quote["can_execute"]:
        raise ValueError("Ordinary guarantee creation is not offered by the stock menu or command")
    args = {
        "actor": country, "recipient": recipient, "process_identity": before["process_identity"],
        "own_native_index": own_index, "actor_index": own_index, "recipient_index": raw["recipient_index"],
        "expected_date": date_raw, "own_outgoing_count": len(raw["own_outgoing_guarantees"]), "before": before,
        "expected_actor_pp_raw": raw["actor_pp_raw"], "expected_world_tension_raw": raw["world_tension_raw"],
        "cost_raw": quote["cost_raw"], "tension_quote_raw": quote["tension_quote_raw"],
    }
    payload(country, kind, args, build=True)
    return args


def payload(country, kind, args, *, build=False):
    if (
        kind != KIND or set(args) != FIELDS[KIND] or _tag(country) != args["actor"]
        or args["own_native_index"] != args["actor_index"]
    ):
        raise ValueError("Exact actor-owned guarantee creation fields required")
    before = args["before"]
    if (before["process_identity"], before["actor"], before["recipient"]) != (
        _identity(args["process_identity"]), country, args["recipient"],
    ):
        raise ValueError("Frozen process or bilateral pair changed")
    read_wire(args["expected_date"], country, args["recipient"])
    pair = _pair(before["snapshot"], args["actor_index"], args["expected_date"], args["recipient_index"])
    count = _integer(args["own_outgoing_count"], "own_outgoing_count")
    balances = ("expected_actor_pp_raw", "expected_world_tension_raw", "cost_raw", "tension_quote_raw")
    if (
        _target(pair) or count != len(pair["own_outgoing_guarantees"])
        or pair["actor_pp_raw"] != args["expected_actor_pp_raw"]
        or pair["world_tension_raw"] != args["expected_world_tension_raw"]
        or any(type(args[key]) is not int for key in balances)
        or not 0 <= args["cost_raw"] <= args["expected_actor_pp_raw"]
    ):
        raise ValueError("Existing guarantees, balances, or exact stock price changed")
    verb = "probe_create" if build else "post_create"
    return OPERATION, (
        f"{verb} {args['expected_date']} {country} {args['recipient']} {count} "
        f"{args['expected_actor_pp_raw']} {args['expected_world_tension_raw']} {args['cost_raw']} {args['tension_quote_raw']}"
    )


def receipt_ready(receipt, args, *, posted):
    if not isinstance(receipt, dict):
        return False
    quote = {
        "cost_raw": args["cost_raw"], "tension_quote_raw": args["tension_quote_raw"],
        "normal_ui_available": True, "can_execute": True,
    }
    flags = {
        "ok": True, "command_created": True, "effect_verified": False,
        "post_attempted": posted, "queue_accepted": posted,
    }
    return (
        receipt.get("kind") == ATTEMPT_KIND and receipt.get("action") == ACTION
        and receipt.get("before") == args["before"]["snapshot"] and receipt.get("quote") == quote
        and all(receipt.get(key) is value for key, value in flags.items())
    )


def build_ready(receipt, args, *, country):
    payload(country, KIND, frozen_args(args), build=True)
    return receipt_ready(receipt, args, posted=False)


def baseline(kind, args, current):
    payload(args["actor"], kind, frozen_args(args), build=True)
    if current != args["before"]:
        raise ValueError("The frozen target, other guarantees, or stock balances changed")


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
        earlier = frozen["snapshot"]
        later = _pair(current["snapshot"], args["actor_index"], date, args["recipient_index"])
        new = _target(later)
        if not new or new["start_date_raw"] != args["expected_date"]:
            return False
        new_id = _object_identity(new)
        for key in ("relations", "own_outgoing_guarantees"):
            retained = [row for row in later[key] if _object_identity(row) != new_id]
            if sorted(map(_membership_identity, retained)) != sorted(map(_membership_identity, earlier[key])):
                return False
        if after_clock:
            return True
        tension_delta = later["world_tension_raw"] - args["expected_world_tension_raw"]
        # The signed stock contribution and the global aggregate use different scales.
        quoted = args["tension_quote_raw"]
        consistent_tension = tension_delta == 0 or (quoted != 0 and (tension_delta > 0) == (quoted > 0))
        return (
            later["actor_pp_raw"] == args["expected_actor_pp_raw"] - args["cost_raw"]
            and consistent_tension
        )
    except (KeyError, TypeError, ValueError):
        return False


def resources(kind, args):
    domain(kind)
    return [("diplomacy.pair", "/".join(sorted((args["actor"], args["recipient"])))), ("political_power", None)]


def read_wires(country, kind, args, date):
    domain(kind)
    if country != args["actor"]:
        raise ValueError("Guarantee creation read actor mismatch")
    return [("relation", read_wire(date, country, args["recipient"]))]


def collections(block, country, date_raw):
    frozen = state(block, country, date_raw)
    offered = []
    for recipient, raw in sorted(frozen["pairs"].items()):
        quote = raw.get("quote")
        if not quote or not (quote["normal_ui_available"] and quote["can_execute"]):
            continue
        offered.append({
            "id": recipient, "actor": country, "recipient": recipient,
            "own_outgoing_count": len(raw["snapshot"]["own_outgoing_guarantees"]),
            "cost_raw": quote["cost_raw"], "world_tension_quote_raw": quote["tension_quote_raw"],
            "scope": "new_own_outgoing_independence_guarantee",
        })
    return {FLAG: offered}


def saved_effect(args, before, after, *, after_clock=False):
    actor, recipient = args["actor"], args["recipient"]
    start, finish = native_date_hours(before["date"]), native_date_hours(after["date"])
    if start != args["expected_date"] or (finish <= start if after_clock else finish != start):
        return False
    if not after_clock and after.get("player") != actor:
        return False
    expected = _saved_guarantees(before, (actor, recipient))
    own = [row for row in expected if row[0] == actor]
    if len(own) != args["own_outgoing_count"] or any(row[1] == recipient for row in own):
        return False
    expected.append((actor, recipient, start))
    return _saved_guarantees(after, (actor, recipient)) == sorted(expected) and (
        after_clock or (
            _saved_pp(before, actor) == args["expected_actor_pp_raw"]
            and _saved_pp(after, actor) == args["expected_actor_pp_raw"] - args["cost_raw"]
            and _saved_pp(before, recipient) == _saved_pp(after, recipient)
        )
    )
