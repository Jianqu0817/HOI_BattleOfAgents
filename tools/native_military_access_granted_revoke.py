"""Player ABI for revoking a peer's entry permission, independent of our own access."""
from copy import deepcopy

from naval_air_actions import many
from native_diplomacy_requests import _integer, _tag
from native_military_access_revoke import ACCESS_VTABLE, _payload
from native_military_access_revoke_actions import _identity, _snapshot, check_process
from show_context import native_date_hours


OPERATION = "native_military_access_granted_revoke_v2"
FLAG = "native_military_access_granted_revoke"
BLOCK = "military_access_granted_revoke_native"
KIND = "diplomacy.access.revoke_granted"
ACTION = "revoke_granted_military_access"
DIRECTION = "recipient_enters_actor"
SUPPORT = "peer_request_backed_grant"
READ_KIND = "native_military_access_granted_revoke_read"
ATTEMPT_KIND = "native_military_access_granted_revoke_attempt"
OFFER_VTABLE = "0x29dce48"
PROPOSALS = {KIND: {"recipient"}}
FIELDS = {KIND: {
    "actor", "recipient", "process_identity", "own_native_index", "actor_index", "recipient_index",
    "expected_date", "relation_handle", "start_date_raw", "before",
}}


def ready(capabilities):
    return (
        isinstance(capabilities, dict)
        and capabilities.get("operation") == OPERATION
        and capabilities.get("action") == ACTION
        and capabilities.get("relation_direction") == DIRECTION
        and capabilities.get("relation_support") == SUPPORT
        and capabilities.get("supported_actions") == [ACTION]
        and capabilities.get("experimental") is False
        and all(capabilities.get(key) is True for key in (
            "ok", "ready", "abi_ready", "normal_command_queue", "live_validated", "live_effect_verified",
        ))
    )


def read_wire(date_raw, actor, recipient):
    if actor == recipient:
        raise ValueError("Distinct grantor and peer required")
    return f"read_access {_integer(date_raw, 'date_raw', positive=True)} {_tag(actor)} {_tag(recipient)}"


def snapshot(raw, actor_index, date_raw, recipient_index=None):
    if not isinstance(raw, dict) or raw.get("ok") is not True or raw.get("kind") != READ_KIND:
        raise ValueError("Typed grant-revocation pair read required")
    return _snapshot(raw.get("snapshot"), actor_index, date_raw, recipient_index)


def exact_grant(pair):
    actor, peer = pair["actor_index"], pair["recipient_index"]
    explicit = []
    for row in pair["relations"]:
        participants = row["owner_index"], row["first_index"], row["second_index"]
        peer_asked = row["vtable_rva"] == ACCESS_VTABLE and participants == (peer, peer, actor)
        actor_offered = row["vtable_rva"] == OFFER_VTABLE and participants == (actor, actor, peer)
        if peer_asked or actor_offered:
            explicit.append(row)
    if len(explicit) != 1 or explicit[0]["vtable_rva"] != ACCESS_VTABLE:
        raise ValueError("Exactly one explicit peer-request-backed entry grant is required")
    return explicit[0]


def domain(kind):
    if kind != KIND:
        raise ValueError("Unsupported grant-revocation action")
    return {"flag": FLAG, "block": BLOCK, "operation": OPERATION}


def state(block, country, date_raw=None, own_index=None):
    _tag(country)
    if (
        not isinstance(block, dict)
        or block.get("country") != country
        or not ready(block.get("capabilities"))
        or block.get("enabled", {}).get(FLAG) is not True
        or not isinstance(block.get("pairs"), dict)
    ):
        raise ValueError("Grant revocation requires the current actor's opted-in pair inventory")
    date = _integer(block["date_raw"], "date_raw", positive=True)
    index = _integer(block["country_index"], "country_index", positive=True)
    if (date_raw is not None and date_raw != date) or (own_index is not None and own_index != index):
        raise ValueError("Grant inventory date or country index changed")
    _identity(block.get("process_identity"))
    for recipient, raw in block["pairs"].items():
        read_wire(date, country, recipient)
        snapshot(raw, index, date)
    return deepcopy(block)


def collect(call, country, date_raw, own_index, tags, capabilities, flags, *, process_identity):
    if flags.get(FLAG) is not True or not ready(capabilities):
        raise ValueError("Grant revocation requires distinct opt-in and a live-validated backend")
    pairs = {
        recipient: call("call", OPERATION, read_wire(date_raw, country, recipient))
        for recipient in sorted(set(tags) - {country})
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


def bind(kind, target, block, *, country, date_raw, own_index):
    frozen = state(block, country, date_raw, own_index)
    if kind != KIND or set(target) != PROPOSALS[KIND]:
        raise ValueError("Choose the recipient whose entry permission should end")
    recipient = _tag(target["recipient"])
    if recipient not in frozen["pairs"]:
        raise ValueError("The peer is not in this actor's captured pair inventory")
    before = read_state(frozen, kind, target)
    pair = before["snapshot"]
    relation = exact_grant(pair)
    args = {
        "actor": country, "recipient": recipient, "process_identity": before["process_identity"],
        "own_native_index": own_index, "actor_index": own_index, "recipient_index": pair["recipient_index"],
        "expected_date": date_raw, "relation_handle": relation["handle"],
        "start_date_raw": relation["start_date_raw"], "before": before,
    }
    payload(country, kind, args, build=True)
    return args


def frozen_args(args):
    return {key: args[key] for key in FIELDS[KIND]}


def payload(actor, kind, args, *, build=False):
    if (kind != KIND or set(args) != FIELDS[KIND] or _tag(actor) != args["actor"]
            or args["actor_index"] != args["own_native_index"]):
        raise ValueError("Exact frozen grant-revocation fields required")
    before = args["before"]
    if (
        _identity(args["process_identity"]) != before.get("process_identity")
        or before.get("actor") != actor
        or before.get("recipient") != args["recipient"]
    ):
        raise ValueError("Frozen process and pair identity changed")
    pair = _snapshot(before["snapshot"], args["actor_index"], args["expected_date"], args["recipient_index"])
    grant = exact_grant(pair)
    if (grant["handle"], grant["start_date_raw"]) != (args["relation_handle"], args["start_date_raw"]):
        raise ValueError("Frozen handle and start hour refer to a different grant")
    verb = "probe_revoke" if build else "post_revoke"
    wire = _payload(verb, args["expected_date"], actor, args["recipient"], args["relation_handle"], args["start_date_raw"])
    return OPERATION, wire


def receipt_ready(receipt, args, *, posted):
    if not isinstance(receipt, dict):
        return False
    flags = {
        "ok": True, "normal_ui_available": True, "can_execute": True,
        "post_attempted": posted, "queue_accepted": posted, "effect_verified": False,
        "cost_raw": None, "cooldown_raw": None,
    }
    return (
        receipt.get("kind") == ATTEMPT_KIND
        and receipt.get("action") == ACTION
        and receipt.get("before") == args["before"]["snapshot"]
        and all(key in receipt and receipt[key] is value for key, value in flags.items())
    )


def build_ready(receipt, args, *, country):
    payload(country, KIND, frozen_args(args), build=True)
    return receipt_ready(receipt, args, posted=False)


def baseline(kind, args, current):
    payload(args["actor"], kind, frozen_args(args), build=True)
    if current != args["before"]:
        raise ValueError("The exact grant or originating process changed before Post")


def _object_identity(row):
    return tuple(row[key] for key in ("handle", "vtable_rva", "first_index", "second_index", "start_date_raw"))


def _membership_identity(row):
    return _object_identity(row) + (row["owner_index"],)


def effect(kind, args, current, *, before=None, after_clock=False, attempt=None):
    if not isinstance(current, dict):
        return False
    try:
        payload(args["actor"], kind, frozen_args(args), build=True)
        frozen = args["before"]
        if (
            (before is not None and before != frozen)
            or current.get("process_identity") != frozen["process_identity"]
            or current.get("actor") != args["actor"]
            or current.get("recipient") != args["recipient"]
            or not receipt_ready(attempt, args, posted=True)
        ):
            return False
        raw = current["snapshot"]
        date = raw["date_raw"] if after_clock else args["expected_date"]
        if type(date) is not int or (after_clock and date <= args["expected_date"]):
            return False
        after = _snapshot(raw, args["actor_index"], date, args["recipient_index"])
        removed = _object_identity(exact_grant(frozen["snapshot"]))
        expected = sorted(
            _membership_identity(row)
            for row in frozen["snapshot"]["relations"] if _object_identity(row) != removed
        )
        return sorted(_membership_identity(row) for row in after["relations"]) == expected
    except (KeyError, TypeError, ValueError):
        return False


def resources(kind, args):
    domain(kind)
    return [("diplomacy.access.pair", "/".join(sorted((args["actor"], args["recipient"]))))]


def read_wires(country, kind, args, date):
    domain(kind)
    if country != args["actor"]:
        raise ValueError("Grant read actor mismatch")
    return [("relation", read_wire(date, country, args["recipient"]))]


def collections(block, country, date_raw):
    frozen = state(block, country, date_raw)
    offers = []
    for recipient, raw in sorted(frozen["pairs"].items()):
        try:
            row = exact_grant(raw["snapshot"])
        except ValueError:
            continue
        offers.append({
            **deepcopy(row), "id": recipient, "actor": country, "recipient": recipient,
            "direction": DIRECTION, "permission_form": SUPPORT, "cost_raw": None, "cooldown_raw": None,
        })
    return {FLAG: offers}


def saved_access_pair(parsed, actor, recipient):
    """Extract precisely the two players' explicitly recorded pair permissions."""
    read_wire(native_date_hours(parsed["date"]), actor, recipient)
    result = []
    for owner, peer in ((actor, recipient), (recipient, actor)):
        relations = parsed["countries"][owner].get("diplomacy", {}).get("active_relations", {}).get(peer, {})
        for kind in ("military_access", "offer_military_access"):
            for row in many(relations.get(kind)):
                first, second = _tag(row["first"]), _tag(row["second"])
                if first != owner or second != peer:
                    raise ValueError("Unexpected saved access relation direction")
                start = native_date_hours(row["start_date"])
                result.append((owner, kind, first, second, start))
    return sorted(result)


def saved_effect(args, before, after, *, after_clock=False):
    """Reconcile both recorded directions and independent date; no cost inference."""
    actor, recipient = args["actor"], args["recipient"]
    beginning = native_date_hours(before["date"])
    ending = native_date_hours(after["date"])
    if beginning != args["expected_date"] or (ending <= beginning if after_clock else ending != beginning):
        return False
    grant = exact_grant(args["before"]["snapshot"])
    removed = (recipient, "military_access", recipient, actor, grant["start_date_raw"])
    expected = saved_access_pair(before, actor, recipient)
    if expected.count(removed) != 1:
        return False
    expected.remove(removed)
    return saved_access_pair(after, actor, recipient) == expected
