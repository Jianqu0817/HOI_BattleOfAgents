"""Explicit bilateral garrison support, with recipient-only pending requests."""
from __future__ import annotations

import re

from country_systems import garrison_support_contracts

MODULE = "garrison_support"
OPERATION = "native_garrison_support_v1"
SCOPE = "native_garrison_support"
SAVE_PURPOSE = "garrison_support_effect_save"
SAVE_PREFIX = "iron_garrison_support_"
SEND, AMEND, REPLY, CANCEL = (f"{MODULE}.{verb}" for verb in ("request", "amend", "reply", "cancel"))
VERBS = {SEND: "send", AMEND: "amend", REPLY: "reply", CANCEL: "cancel"}
PROPOSALS = {SEND: {"peer"}, AMEND: {"peer", "request_key", "manpower"},
             REPLY: {"peer", "request_key", "decision"}, CANCEL: {"peer"}}
_COMMON = {"expected_date", "actor_index", "peer_index", "process_identity", "receiving", "providing"}
_PENDING = {"action_date_raw", "original_manpower"}
FIELDS = {kind: _COMMON | fields | ({"requested_manpower"} if kind == SEND else
          _PENDING if kind in (AMEND, REPLY) else set()) for kind, fields in PROPOSALS.items()}
_TAG = re.compile(r"[A-Z]{3}")
_KEY = re.compile(r"[1-9a-f][0-9a-f]{0,15}")


def _tag(tag, actor):
    return isinstance(tag, str) and _TAG.fullmatch(tag) is not None and tag != actor


def validate_scope(scope, countries):
    if scope is None:
        return {}
    if not isinstance(scope, dict) or set(scope) - set(countries):
        raise ValueError(f"{SCOPE} must map selected actors to other country tags")
    for actor, peers in scope.items():
        if (not isinstance(peers, list) or not 1 <= len(peers) <= 24
                or any(not _tag(peer, actor) for peer in peers) or len(set(peers)) != len(peers)):
            raise ValueError(f"{SCOPE} requires 1–24 distinct peers other than the actor")
    return scope


def validate_proposal_scope(kind, args, scope):
    if kind in FIELDS and args["peer"] not in (scope or []):
        raise ValueError("Garrison support peer outside actor's configured scope")


def _int(value, *, zero=False):
    if type(value) is not int or not int(not zero) <= value <= 0x7FFFFFFF:
        raise ValueError("Invalid garrison amount, date or country index")
    return value


def _key(value):
    if not isinstance(value, str) or not _KEY.fullmatch(value):
        raise ValueError("Expected native request key from the actor's frozen inbox")
    return value


def check_process(game, args):
    if args["process_identity"] != {"pid": game.pid, "creation_time": game.creation_time}:
        raise RuntimeError("Garrison origin process changed; freeze a new observation, never replay requests")


def payload(tag, kind, args, *, build=False):
    if set(args) != FIELDS[kind] or not _tag(args["peer"], tag):
        raise ValueError("Wrong frozen garrison support action fields")
    _int(args["expected_date"])
    if _int(args["actor_index"]) == _int(args["peer_index"]):
        raise ValueError("Garrison support needs separate actors")
    _int(args["receiving"], zero=True)
    _int(args["providing"], zero=True)
    identity = args["process_identity"]
    if (not isinstance(identity, dict) or set(identity) != {"pid", "creation_time"}
            or any(type(v) is not int or v <= 0 for v in identity.values())):
        raise ValueError("Expected frozen game process identity")
    root = f"{args['expected_date']} {tag}"
    verb = VERBS[kind]
    if kind == SEND:
        amount = _int(args["requested_manpower"])
        wire = f"quote {root} {args['peer']}" if build else f"send {root} {args['peer']} {amount}"
    elif kind == CANCEL:
        amount = _int(args["providing"])
        wire = f"{'preview_' if build else ''}{verb} {root} {args['peer']} {amount}"
    else:
        key = _key(args["request_key"])
        original_date, amount = _int(args["action_date_raw"]), _int(args["original_manpower"])
        if original_date > args["expected_date"]:
            raise ValueError("Pending garrison request cannot originate in the future")
        choice = args["manpower"] if kind == AMEND else args["decision"]
        if ((_int(choice) == amount or choice % 1000 != 0) if kind == AMEND else choice not in ("accept", "reject")):
            raise ValueError("Amendment must change the positive amount in steps of 1,000; reply must accept or reject")
        wire = f"{'preview_' if build else ''}{verb} {root} {key} {args['peer']} {original_date} {amount} {choice}"
    return OPERATION, wire


def _header(raw, expected):
    return raw.get("ok") is True and all(type(raw.get(key)) is type(val) and raw[key] == val
                                         for key, val in expected.items())


def _validate_pair(raw, date, own, peer):
    if not _header(raw, dict(kind="garrison_support_contract", date_raw=date,
                             own_index=own, peer_index=peer)):
        raise ValueError("Garrison contract observation mismatches the paused actor and peer")
    return _int(raw["receiving_manpower"], zero=True), _int(raw["providing_manpower"], zero=True)


def _inbox(raw, date, own):
    if not _header(raw, dict(kind="garrison_support_inbox", date_raw=date, recipient_index=own)):
        raise ValueError("Garrison inbox observation mismatches the paused recipient")
    rows = raw["requests"]
    if not isinstance(rows, list) or len({_key(row["request_key"]) for row in rows}) != len(rows):
        raise ValueError("Invalid or ambiguous normal garrison inbox")
    return rows


def read_wires(tag, kind, args, date, *, before=False):
    pair = ("contract", f"contract {date} {tag} {args['peer']}")
    if kind == SEND:
        return [pair, ("quote", f"quote {date} {tag} {args['peer']}")] if before else [
            pair, ("submission", f"read_submission {date} {tag} {args['peer']}")]
    if kind == CANCEL:
        return [pair]
    return [pair, ("inbox", f"inbox {date} {tag}")]


def project_read(key, raw, args, date):
    if key == "inbox":
        return {**raw, "requests": _pending(args, raw, date)}
    return raw


def collect(tag, own, peers, peer_status, query, identity):
    date, actor = own["date_raw"], own["country_index"]
    if not own["paused"] or own["played_index"] != actor:
        raise ValueError("Garrison support requires the actor's paused controller")
    inbox_raw = query(f"inbox {date} {tag}")
    inbox = _inbox(inbox_raw, date, actor)
    limits = {key: _int(inbox_raw[key], zero=True) for key in ("amendment_max", "amendment_step") if key in inbox_raw}
    pairs = {}
    for peer in peers:
        state = peer_status(peer)
        idx = _int(state["country_index"])
        if (state["date_raw"], state["played_index"], state["paused"]) != (date, actor, True) or idx == actor:
            raise ValueError("Garrison peer identity is not from the same paused session")
        contract = query(f"contract {date} {tag} {peer}")
        receiving, providing = _validate_pair(contract, date, actor, idx)
        quote = query(f"quote {date} {tag} {peer}")
        if not _header(quote, dict(kind="garrison_support_quote", date_raw=date, actor_index=actor, donor_index=idx)):
            raise ValueError("Garrison quote is outside the actor and peer")
        pending = [row for row in inbox if row["sender"] == peer]
        if any(row["sender_index"] != idx or _int(row["action_date_raw"]) > date
               or _int(row["manpower"]) <= 0 for row in pending):
            raise ValueError("Garrison request has a different origin")
        available = quote.get("support_pair_gate") is True and quote.get("normal_support_selectable") is True and quote.get("can_execute") is True
        pairs[peer] = dict(peer_index=idx, receiving=receiving, providing=providing, pending=pending,
                           requested_manpower=_int(quote["suggested_manpower"]) if available else None)
    return {"snapshot": dict(country=tag, date_raw=date, actor_index=actor, paused=True,
                             process_identity=identity, pairs=pairs, **limits)}


def bind(kind, proposal, state):
    if set(proposal) != PROPOSALS[kind]:
        raise ValueError("Wrong garrison proposal fields")
    peer = proposal["peer"]
    if not _tag(peer, state["country"]) or peer not in state["pairs"]:
        raise ValueError("Garrison support peer outside actor's captured scope")
    pair = state["pairs"][peer]
    sealed = dict(proposal, expected_date=state["date_raw"], actor_index=state["actor_index"],
                  process_identity=state["process_identity"],
                  **{k: pair[k] for k in ("peer_index", "receiving", "providing")})
    if kind == SEND:
        sealed["requested_manpower"] = pair["requested_manpower"]
    elif kind in (AMEND, REPLY):
        matches = [row for row in pair["pending"] if row["request_key"] == _key(proposal["request_key"])]
        if len(matches) != 1:
            raise ValueError("Exact pending request was not visible to this recipient")
        sealed.update(action_date_raw=matches[0]["action_date_raw"], original_manpower=matches[0]["manpower"])
    payload(state["country"], kind, sealed, build=True)
    if kind == AMEND and "amendment_max" in state and proposal["manpower"] > state["amendment_max"]:
        raise ValueError("Amendment exceeds the recipient's own native manpower limit")
    return sealed


def frozen_baseline(kind, args, state):
    proposal = {key: args[key] for key in PROPOSALS[kind]}
    sealed = {key: args[key] for key in FIELDS[kind]}
    return bind(kind, proposal, state) == sealed


def matches_receipt(kind, args, raw, *, posted):
    if not _header(raw, dict(date_raw=args["expected_date"], posted=posted, queue_accepted=posted, can_execute=True)):
        return False
    actor, peer = args["actor_index"], args["peer_index"]
    if kind == SEND:
        return _header(raw, dict(kind="garrison_support_send" if posted else "garrison_support_quote",
                                 actor_index=actor, donor_index=peer, suggested_manpower=args["requested_manpower"],
                                 support_pair_gate=True, normal_support_selectable=True))
    if kind == CANCEL:
        return _header(raw, dict(kind="garrison_support_cancel", own_index=actor, peer_index=peer,
                                 original_manpower=args["providing"], constructed=True))
    terms = dict(approved_manpower=args["manpower"]) if kind == AMEND else dict(decision=args["decision"])
    return _header(raw, dict(kind="garrison_support_" + VERBS[kind], actor_index=peer, donor_index=actor,
                             request_key=args["request_key"], original_manpower=args["original_manpower"],
                             constructed=True, **terms))


def _pending(args, raw, date):
    rows = _inbox(raw, date, args["actor_index"])
    return [row for row in rows if row["request_key"] == args["request_key"]]


def _exact_pending(args, rows, amount):
    return rows == [dict(sender=args["peer"], sender_index=args["peer_index"], request_key=args["request_key"],
                         action_date_raw=args["action_date_raw"], manpower=amount)]


def baseline(kind, args, raw):
    date, own, peer = (args[k] for k in ("expected_date", "actor_index", "peer_index"))
    if _validate_pair(raw["contract"], date, own, peer) != (args["receiving"], args["providing"]):
        return False
    if kind == SEND:
        return matches_receipt(kind, args, raw["quote"], posted=False)
    if kind in (AMEND, REPLY):
        return _exact_pending(args, _pending(args, raw["inbox"], date), args["original_manpower"])
    return args["providing"] > 0


def submission(args, raw, *, after_clock=False):
    row = raw.get("submission", {})
    date = row.get("date_raw", 0)
    return (date >= args["expected_date"] if after_clock else date == args["expected_date"]) and _header(
        row, dict(kind="garrison_support_submission", actor_index=args["actor_index"], donor_index=args["peer_index"],
                  local_post_date_raw=args["expected_date"], delivery_status="unknown", recipient_decision="unknown"))


def _provided(kind, args):
    if kind == CANCEL:
        return 0
    return args["original_manpower"] if kind == REPLY and args["decision"] == "accept" else args["providing"]


def native_effect(kind, args, raw, *, after_clock=False):
    if kind == SEND:
        return False  # The requester can establish local submission, not the recipient's state.
    try:
        date = raw["contract"]["date_raw"]
        if not (date >= args["expected_date"] if after_clock else date == args["expected_date"]):
            return False
        actual = _validate_pair(raw["contract"], date, args["actor_index"], args["peer_index"])
        if actual != (args["receiving"], _provided(kind, args)):
            return False
        if kind == CANCEL:
            return True
        matches = _pending(args, raw["inbox"], date)
        return _exact_pending(args, matches, args["manpower"]) if kind == AMEND else not matches
    except (KeyError, ValueError, TypeError):
        return False


def requires_save(kind):
    return kind in (REPLY, CANCEL)


def saved_effect(kind, args, parsed, tag, date):
    peer = args["peer"]
    countries = parsed["countries"]
    if parsed["date"] != date or not {tag, peer} <= countries.keys() or not requires_save(kind):
        raise ValueError("Wrong same-date garrison participant save")
    own = garrison_support_contracts(countries[tag].get("occupation_status"), tag) or []
    other = garrison_support_contracts(countries[peer].get("occupation_status"), peer) or []
    providing = [row for row in own if row["peer"] == peer and row["role"] == "providing"]
    receiving = [row for row in other if row["peer"] == tag and row["role"] == "receiving"]
    expected = _provided(kind, args)
    verified = (len(providing) == len(receiving) == 1 and receiving[0]["manpower"] == expected
                and (kind == CANCEL or args["decision"] != "accept" or providing[0]["since"] == date)
                if expected else not providing and not receiving)
    return dict(date=date, provider_records=providing, receiving_records=receiving, verified=verified)


def effect(kind, args, raw, *, after_clock=False):
    return native_effect(kind, args, raw, after_clock=after_clock) and (
        after_clock or not requires_save(kind) or raw.get("saved", {}).get("verified") is True)


def resources(kind, args):
    return [(MODULE + ".pair", args["peer"])]
