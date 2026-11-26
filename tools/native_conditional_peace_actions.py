"""Scoped conditional surrender: local submission, recipient decision, and separate conference."""
from __future__ import annotations

import re

MODULE = "conditional_peace"
SCOPE = "native_conditional_peace"
OPERATION = "native_conditional_peace_v1"
SAVE_PURPOSE = "conditional_peace_effect_save"
SAVE_PREFIX = "iron_conditional_peace_"
SEND, REPLY = "conditional_peace.send", "conditional_peace.reply"
VERBS = {SEND: "send", REPLY: "reply"}
PROPOSALS = {SEND: {"peer"}, REPLY: {"peer", "request_key", "decision"}}
_COMMON = {"peer", "actor_index", "peer_index", "expected_date", "recipient_fraction_raw",
           "process_identity", "previous_head"}
FIELDS = {SEND: _COMMON, REPLY: _COMMON | PROPOSALS[REPLY] | {"issue_date_raw"}}
_TAG = re.compile("[A-Z]{3}")
_KEY = re.compile("[1-9a-f][0-9a-f]{0,15}")


def validate_scope(scope, countries):
    if scope is None:
        return {}
    if not isinstance(scope, dict) or set(scope) - set(countries):
        raise ValueError(f"{SCOPE} maps each selected actor to its authorized counterparts")
    for actor, peers in scope.items():
        if (not isinstance(peers, list) or not 1 <= len(peers) <= 24
                or any(not _tag(peer, actor) for peer in peers) or len(set(peers)) != len(peers)):
            raise ValueError("Conditional surrender scope needs 1–24 distinct counterpart tags")
    return scope


def _tag(peer, actor):
    return isinstance(peer, str) and _TAG.fullmatch(peer) is not None and peer != actor


def validate_proposal_scope(kind, args, scope):
    if kind in FIELDS and args["peer"] not in (scope or []):
        raise ValueError("Conditional surrender counterpart is outside this actor's scope")


def _int(value, maximum=0x7FFFFFFF):
    if type(value) is not int or not 0 < value <= maximum:
        raise ValueError("Invalid conditional surrender identity, date or terms")
    return value


def _key(value):
    if not isinstance(value, str) or not _KEY.fullmatch(value):
        raise ValueError("Conditional surrender requires the exact native request key")
    return value


def _header(row, **expected):
    return row.get("ok") is True and all(type(row.get(k)) is type(v) and row[k] == v for k, v in expected.items())


def _head(row, date, actor):
    if not _header(row, kind="conditional_peace_queue_head", date_raw=date, actor_index=actor):
        raise ValueError("Conditional surrender queue is from a different controller or date")
    head = row["queue_head"]
    return _validated_head(head)


def _validated_head(head):
    if head is not None:
        if (not isinstance(head, dict) or set(head) != {"id", "type", "completed"}
                or type(head["completed"]) is not bool):
            raise ValueError("Invalid conditional surrender conference identity")
        _int(head["id"], 0xFFFFFFFF)
        _int(head["type"], 0xFFFFFFFF)
    return head


def _inbox(row, date, actor):
    if not _header(row, kind="conditional_peace_inbox", date_raw=date, recipient_index=actor):
        raise ValueError("Conditional surrender inbox is from another controller or date")
    rows = row["requests"]
    if not isinstance(rows, list) or len({_key(request["request_key"]) for request in rows}) != len(rows):
        raise ValueError("Ambiguous conditional surrender inbox")
    return rows


def _closed(head):
    return head is None or head.get("completed") is True


def payload(tag, kind, args, *, build=False):
    if set(args) != FIELDS[kind] or not _tag(args["peer"], tag):
        raise ValueError("Invalid sealed conditional surrender fields")
    date = _int(args["expected_date"])
    if _int(args["actor_index"]) == _int(args["peer_index"]):
        raise ValueError("Conditional surrender needs distinct participants")
    ident = args["process_identity"]
    if (not isinstance(ident, dict) or set(ident) != {"pid", "creation_time"}
            or any(type(v) is not int or v <= 0 for v in ident.values())):
        raise ValueError("Conditional surrender requires an exact game process")
    terms = _int(args["recipient_fraction_raw"], 100000)
    if not _closed(_validated_head(args["previous_head"])):
        raise ValueError("Conditional surrender cannot compete with an existing open peace conference")
    if kind == SEND:
        return OPERATION, f"quote {date} {tag} {args['peer']}" if build else f"send {date} {tag} {args['peer']} {terms}"
    key, issue = _key(args["request_key"]), _int(args["issue_date_raw"])
    if issue > date or args["decision"] not in ("accept", "reject"):
        raise ValueError("Invalid conditional surrender reply")
    verb = "preview_reply" if build else "reply"
    return OPERATION, f"{verb} {date} {tag} {key} {args['peer']} {issue} {terms} {args['decision']}"


def read_wires(tag, kind, args, date, *, before=False):
    head = ("head", f"read_head {date} {tag}")
    if kind == SEND:
        if before:
            return [head, ("quote", f"quote {date} {tag} {args['peer']}")]
        return [("submission", f"read_submission {date} {tag} {args['peer']}")]
    return [head, ("inbox", f"inbox {date} {tag}"), ("war", f"read_war {date} {tag} {args['peer']}")]


def project_read(key, raw, args, date):
    if key != "inbox":
        return raw
    rows = _inbox(raw, date, args["actor_index"])
    return {**raw, "requests": [row for row in rows if row["request_key"] == args["request_key"]]}


def collect(tag, own, peers, peer_status, query, identity):
    date, actor = own["date_raw"], own["country_index"]
    if own["paused"] is not True or own["played_index"] != actor:
        raise ValueError("Conditional surrender requires the paused current actor")
    inbox = _inbox(query(f"inbox {date} {tag}"), date, actor)
    head = _head(query(f"read_head {date} {tag}"), date, actor)
    pairs = {}
    for peer in peers:
        row = peer_status(peer)
        if (row["date_raw"], row["played_index"], row["paused"]) != (date, actor, True):
            raise ValueError("Conditional surrender counterpart identity changed")
        idx = _int(row["country_index"])
        quote = query(f"quote {date} {tag} {peer}")
        if not _header(quote, kind="conditional_peace_quote", date_raw=date, actor_index=actor, peer_index=idx):
            raise ValueError("Conditional surrender quote is from a different actor or date")
        pending = [row for row in inbox if row["sender"] == peer]
        if any(row["sender_index"] != idx or _int(row["action_date_raw"]) > date for row in pending):
            raise ValueError("Conditional surrender request origin changed")
        can_send = (_closed(head) and all(quote.get(k) is True for k in
                    ("at_war", "typed_action", "normal_war_relation", "generic_diplomacy_gate", "constructed", "can_execute"))
                    and quote["war_matches"] == 1 and quote.get("recipient_fraction_raw") is not None)
        pairs[peer] = {"peer_index": idx, "war_matches": quote["war_matches"],
                       "recipient_fraction_raw": quote["recipient_fraction_raw"] if can_send else None,
                       "pending": pending}
    return {"snapshot": dict(country=tag, date_raw=date, actor_index=actor, paused=True,
                             process_identity=identity, pairs=pairs, previous_head=head)}


def bind(kind, proposal, state):
    if set(proposal) != PROPOSALS[kind]:
        raise ValueError("Invalid conditional surrender proposal fields")
    peer = proposal["peer"]
    if not _tag(peer, state["country"]) or peer not in state["pairs"]:
        raise ValueError("Conditional surrender counterpart was not offered to this actor")
    pair = state["pairs"][peer]
    if pair["war_matches"] != 1:
        raise ValueError("Conditional surrender needs one unambiguous active war with that counterpart")
    args = dict(proposal, expected_date=state["date_raw"], actor_index=state["actor_index"],
                peer_index=pair["peer_index"], **{k: state[k] for k in ("process_identity", "previous_head")})
    if kind == SEND:
        args["recipient_fraction_raw"] = pair["recipient_fraction_raw"]
    else:
        rows = [row for row in pair["pending"] if row["request_key"] == _key(proposal["request_key"])]
        if len(rows) != 1:
            raise ValueError("Conditional surrender request is absent from this recipient's inbox")
        args.update(issue_date_raw=rows[0]["action_date_raw"], recipient_fraction_raw=rows[0]["recipient_fraction_raw"])
    payload(state["country"], kind, args, build=True)
    return args


def frozen_baseline(kind, args, state):
    return bind(kind, {k: args[k] for k in PROPOSALS[kind]}, state) == {k: args[k] for k in FIELDS[kind]}


def check_process(game, args):
    if args["process_identity"] != {"pid": game.pid, "creation_time": game.creation_time}:
        raise RuntimeError("Conditional surrender requires a fresh observation after a process change")


def matches_receipt(kind, args, raw, *, posted):
    if not _header(raw, date_raw=args["expected_date"], can_execute=True, posted=posted, queue_accepted=posted,
                   constructed=True, recipient_fraction_raw=args["recipient_fraction_raw"]):
        return False
    if kind == SEND:
        return _header(raw, kind="conditional_peace_send" if posted else "conditional_peace_quote",
                       actor_index=args["actor_index"], peer_index=args["peer_index"], war_matches=1,
                       typed_action=True, normal_war_relation=True, generic_diplomacy_gate=True, at_war=True)
    return _header(raw, kind="conditional_peace_reply", sender_index=args["peer_index"], recipient_index=args["actor_index"],
                   issue_date_raw=args["issue_date_raw"], request_key=args["request_key"], decision=args["decision"])


def _match_war(args, raw, date, *, at_war):
    return _header(raw, kind="conditional_peace_war", date_raw=date, actor_index=args["actor_index"],
                   peer_index=args["peer_index"], war_matches=int(at_war))


def _relevant_inbox(args, raw, date):
    return [row for row in _inbox(raw, date, args["actor_index"]) if row["request_key"] == args["request_key"]]


def baseline(kind, args, raw):
    date = args["expected_date"]
    if _head(raw["head"], date, args["actor_index"]) != args["previous_head"]:
        return False
    if kind == SEND:
        return matches_receipt(kind, args, raw["quote"], posted=False)
    expected = dict(request_key=args["request_key"], sender=args["peer"], sender_index=args["peer_index"],
                    action_date_raw=args["issue_date_raw"], recipient_fraction_raw=args["recipient_fraction_raw"])
    return _match_war(args, raw["war"], date, at_war=True) and _relevant_inbox(args, raw["inbox"], date) == [expected]


def submission(args, raw, *, after_clock=False):
    row = raw.get("submission", {})
    date = row.get("date_raw", 0)
    return (date >= args["expected_date"] if after_clock else date == args["expected_date"]) and _header(
        row, kind="conditional_peace_submission", actor_index=args["actor_index"], peer_index=args["peer_index"],
        local_post_date_raw=args["expected_date"], delivery_status="unknown", recipient_decision="unknown")


def accepts(action):
    return action["kind"] == REPLY and action["decision"] == "accept"


def native_effect(kind, args, raw, *, after_clock=False):
    if kind != REPLY:
        return False
    try:
        date = raw["head"]["date_raw"]
        if not (date >= args["expected_date"] if after_clock else date == args["expected_date"]):
            return False
        head = _head(raw["head"], date, args["actor_index"])
        if _relevant_inbox(args, raw["inbox"], date):
            return False
        if args["decision"] == "reject":
            return _match_war(args, raw["war"], date, at_war=True) and (after_clock or head == args["previous_head"])
        if after_clock:
            # The initial effect is opening the saved conference. Settlement is
            # separately proved by resume_reconciled and the peace agenda audit.
            return _match_war(args, raw["war"], date, at_war=False) and _closed(head)
        return head is not None and not head["completed"] and head != args["previous_head"]
    except (TypeError, ValueError, KeyError):
        return False


def requires_save(kind):
    return kind == REPLY


def saved_effect(kind, args, parsed, tag, date, raw):
    from native_peace_conference import project_conferences
    if parsed["date"] != date:
        raise ValueError("Conditional surrender save differs from the observed date")
    conference = _head(raw["head"], args["expected_date"], args["actor_index"])
    rows = project_conferences(parsed, tag)["conferences"]
    war = [row for row in parsed["public_wars"] if {row["first"], row["second"]} == {tag, args["peer"]}]
    if args["decision"] == "reject":
        return {"date": date, "war": war, "conference": None,
                "verified": len(war) == 1 and not any(row["phase"] == "active" for row in rows)}
    matched = [row for row in rows if row["id"] == {k: conference[k] for k in ("id", "type")}]
    if len(matched) != 1:
        return {"date": date, "war": war, "conference": None, "verified": False}
    row = matched[0]
    return {"date": date, "war": war, "conference": {k: row[k] for k in ("id", "phase", "winners", "losers", "role")},
            "verified": row["phase"] == "active" and row["role"] == "winner" and args["peer"] in row["losers"]
                        and len(war) == int(raw["war"]["war_matches"])}


def effect(kind, args, raw, *, after_clock=False):
    return native_effect(kind, args, raw, after_clock=after_clock) and (
        after_clock or raw.get("saved", {}).get("verified") is True)


def resources(kind, args):
    return [(MODULE + ".pair", args["peer"])]
