"""Scoped native player contracts for release and normal autonomy changes."""
from __future__ import annotations

from decimal import Decimal
import re

SCOPE = "native_subject_actions"
RELEASE = "occupation.release_country"
PROMOTE = "occupation.promote_autonomy"
REDUCE = "occupation.reduce_autonomy"
FEATURES = {RELEASE: "country_release", PROMOTE: "autonomy_promote", REDUCE: "autonomy_reduce"}
PROPOSALS = {RELEASE: {"target", "puppet", "retain_cores"}, PROMOTE: {"overlord"}, REDUCE: {"subject", "annex"}}
FIELDS = {
    RELEASE: PROPOSALS[RELEASE] | {"expected_date", "actor_index", "released_index", "state_ids", "retained_state_ids"},
    PROMOTE: PROPOSALS[PROMOTE] | {"expected_date", "actor_index", "overlord_index", "current_level",
                                  "next_level", "progress_raw", "political_power_raw", "cost_raw"},
    REDUCE: PROPOSALS[REDUCE] | {"expected_date", "actor_index", "subject_index", "current_level",
                               "next_level", "progress_raw", "political_power_raw", "cost_raw", "owned_states"},
}
AUTONOMY_VALUES = ("current_level", "next_level", "progress_raw", "political_power_raw", "cost_raw")
_TAG = re.compile(r"[A-Z]{3}")
_LEVEL = re.compile(r"[A-Za-z0-9_]{1,64}")


def _tag(tag, actor):
    return isinstance(tag, str) and _TAG.fullmatch(tag) and tag != actor


def validate_scope(scope, countries):
    if scope is None:
        return {}
    if not isinstance(scope, dict) or set(scope) - set(countries):
        raise ValueError(f"{SCOPE} must map selected actors to their own subject-action scope")
    for actor, row in scope.items():
        if not isinstance(row, dict) or not row or set(row) - {"release", "overlord", "subjects"}:
            raise ValueError("Subject scope supports release targets, the actor's overlord and own subjects")
        for key in ("release", "subjects"):
            candidates = row.get(key, [])
            if (not isinstance(candidates, list) or len(candidates) > 24
                    or any(not _tag(tag, actor) for tag in candidates) or len(candidates) != len(set(candidates))):
                raise ValueError(f"{key} scope needs up to 24 distinct other country tags")
        if "overlord" in row and not _tag(row["overlord"], actor):
            raise ValueError("Own promotion scope needs a different overlord tag")
    return scope


def allows(kind, proposal, scope):
    if kind == RELEASE:
        return proposal.get("target") in scope.get("release", [])
    if kind == REDUCE:
        return proposal.get("subject") in scope.get("subjects", [])
    return "overlord" in scope and proposal.get("overlord") == scope["overlord"]


def _id(value):
    if type(value) is not int or not 0 < value <= 0x7FFFFFFF:
        raise ValueError("Invalid native subject identity")
    return value


def _ids(values, *, empty=False, limit=64):
    if (not isinstance(values, list) or (not empty and not values) or len(values) > limit
            or any(_id(v) != v for v in values) or values != sorted(set(values))):
        raise ValueError("Invalid exact release territory")
    return values


def _wire_identity(date, actor, peer):
    date, actor, peer = map(_id, (date, actor, peer))
    if actor == peer:
        raise ValueError("Actor and peer must differ")
    return f"{date} {actor} {peer}"


def _release_args(args):
    ids, retained = _ids(args["state_ids"]), _ids(args["retained_state_ids"], empty=True)
    if (type(args["puppet"]) is not bool or type(args["retain_cores"]) is not bool
            or (retained and args["retain_cores"] is not True) or len(ids) + len(retained) > 64
            or set(ids).intersection(retained)):
        raise ValueError("Invalid release choices or overlapping transfer and retention")
    return ids, retained


def command(tag, kind, args, *, build):
    peer, slot = {RELEASE: ("target", "released_index"), PROMOTE: ("overlord", "overlord_index"),
                  REDUCE: ("subject", "subject_index")}[kind]
    if set(args) != FIELDS[kind] or not _tag(args[peer], tag):
        raise ValueError("Wrong subject action or peer")
    wire = _wire_identity(args["expected_date"], args["actor_index"], args[slot])
    if kind == RELEASE:
        ids, retained = _release_args(args)
        prefix = ("quote_release_options" if build else "release_options") + " " + wire
        prefix += f" {int(args['puppet'])} {int(args['retain_cores'])}"
        return prefix if build else prefix + " " + " ".join(map(str, [len(ids), *ids, len(retained), *retained]))
    level, next_level, progress, balance, cost = (args[key] for key in AUTONOMY_VALUES)
    if (any(not isinstance(value, str) or not _LEVEL.fullmatch(value) for value in (level, next_level))
            or level == next_level or any(type(x) is not int for x in (progress, balance, cost))
            or not 0 <= cost <= balance):
        raise ValueError("No affordable autonomy transition")
    if kind == REDUCE:
        if type(args["annex"]) is not bool or args["annex"] is not (next_level == "annexed"):
            raise ValueError("Annexation must be chosen explicitly and match the next native outcome")
        states = _ids(args["owned_states"], limit=4096)
        if build:
            return "quote_demote " + wire
        return f"demote {wire} {level} {next_level} {progress} {balance} {cost} " + " ".join(map(str, [len(states), *states]))
    return "quote_promote " + wire if build else f"promote {wire} {level} {next_level} {progress} {balance} {cost}"


def _witness(raw, kind, date, actor, slot, peer):
    if tuple(raw.get(key) for key in ("kind", "date_raw", "played_index", slot)) != (kind, date, actor, peer):
        raise RuntimeError("Subject observation has a different date or government")
    return raw


def _peer_index(peer_status, tag, date, actor):
    peer = peer_status(tag)
    if (peer["date_raw"], peer["played_index"], peer["paused"]) != (date, actor, True):
        raise RuntimeError("Subject peer does not match the paused acting country")
    return _id(peer["country_index"])


def collect(scope, features, date, actor, peer_status, query):
    release = {}
    for tag in scope.get("release", []):
        if features.get(FEATURES[RELEASE]) is not True:
            raise RuntimeError("Release requires the player occupation module with ReleaseOptions")
        idx = _peer_index(peer_status, tag, date, actor)
        raw = _witness(query("release_scope " + _wire_identity(date, actor, idx)),
                       "release_scope", date, actor, "released_index", idx)
        offered = _ids(raw["state_ids"], empty=True)
        keep_transfer = _ids(raw["state_ids_retaining_cores"], empty=True)
        kept = _ids(raw["retained_state_ids"], empty=True)
        if sorted(keep_transfer + kept) != offered:
            raise RuntimeError("Release scope does not partition the exact eligible territory")
        release[tag] = {"released_index": idx, "state_ids": offered,
                        "state_ids_retaining_cores": keep_transfer, "retained_state_ids": kept}
    result = {"release": release}
    if "overlord" in scope:
        if features.get(FEATURES[PROMOTE]) is not True:
            raise RuntimeError("Own promotion requires the player occupation module with ReleaseOptions")
        tag = scope["overlord"]
        idx = _peer_index(peer_status, tag, date, actor)
        base = _wire_identity(date, actor, idx)
        raw = _witness(query("own_subject " + base), "own_subject", date, actor, "overlord_index", idx)
        if type(raw.get("is_subject_of_peer")) is not bool:
            raise RuntimeError("Own subject relationship is unavailable")
        state = {"overlord": tag, "overlord_index": idx}
        if raw["is_subject_of_peer"]:
            info = _witness(query("read_autonomy " + base), FEATURES[PROMOTE], date, actor, "overlord_index", idx)
            state.update({key: info[key] for key in AUTONOMY_VALUES})
        result["promotion"] = state
    if scope.get("subjects"):
        if features.get(FEATURES[REDUCE]) is not True:
            raise RuntimeError("Overlord reduction requires the player occupation module with AutonomyTransitions")
        reduction = {}
        for tag in scope["subjects"]:
            idx = _peer_index(peer_status, tag, date, actor)
            info = _witness(query("read_demote " + _wire_identity(date, actor, idx)),
                            FEATURES[REDUCE], date, actor, "subject_index", idx)
            if info.get("actual_overlord_index") == actor and info["owned_states"]:
                reduction[tag] = {"subject_index": idx, **{key: info[key] for key in AUTONOMY_VALUES},
                                  "owned_states": _ids(info["owned_states"], limit=4096)}
        result["reduction"] = reduction
    return result


def bind(tag, kind, proposal, state):
    if set(proposal) != PROPOSALS[kind]:
        raise ValueError("Wrong subject proposal fields")
    scope = state.get("subjects", {})
    args = {**proposal, "expected_date": state["date_raw"], "actor_index": state["actor_index"]}
    if kind == RELEASE:
        target = proposal["target"]
        row = scope.get("release", {}).get(target) if isinstance(target, str) else None
        if not row:
            raise ValueError("Release target is outside configured scope")
        retain = proposal["retain_cores"]
        args.update(released_index=row["released_index"],
                    state_ids=row["state_ids_retaining_cores" if retain is True else "state_ids"],
                    retained_state_ids=row["retained_state_ids"] if retain is True else [])
    elif kind == REDUCE:
        subject = proposal["subject"]
        row = scope.get("reduction", {}).get(subject) if isinstance(subject, str) else None
        if not row:
            raise ValueError("Reduction target is outside the actor's configured active subjects")
        args.update({key: row[key] for key in (*AUTONOMY_VALUES, "subject_index", "owned_states")})
    else:
        row = scope.get("promotion", {})
        if row.get("overlord") != proposal["overlord"] or not row.get("next_level"):
            raise ValueError("Own promotion is outside scope or has no next level")
        args.update({key: row[key] for key in (*AUTONOMY_VALUES, "overlord_index")})
    command(tag, kind, args, build=True)
    return args


def receipt(kind, args, raw, *, posted):
    if (tuple(raw.get(k) for k in ("kind", "date_raw", "played_index")) !=
            (FEATURES[kind], args["expected_date"], args["actor_index"]) or
            any(raw.get(k) is not True for k in ("constructed_verified", "can_execute"))
            or raw.get("posted") is not posted or raw.get("queue_accepted") is not posted):
        return False
    fields = {
        RELEASE: ("released_index", "puppet", "retain_cores", "state_ids", "retained_state_ids"),
        PROMOTE: ("overlord_index", *AUTONOMY_VALUES),
        REDUCE: ("subject_index", *AUTONOMY_VALUES, "owned_states"),
    }[kind]
    return (all(raw.get(key) == args[key] for key in fields)
            and (kind != REDUCE or raw.get("actual_overlord_index") == args["actor_index"]))


def action_scope(kind, args):
    if kind == RELEASE:
        return {"release": [args["target"]]}
    if kind == REDUCE:
        return {"subjects": [args["subject"]]}
    return {"overlord": args["overlord"]}


def effect_wire(kind, args, date):
    actor = args["actor_index"]
    if kind == RELEASE:
        ids = sorted(args["state_ids"] + args["retained_state_ids"])
        return "release_effect " + _wire_identity(date, actor, args["released_index"]) + " " + " ".join(
            map(str, (len(ids), *ids)))
    if kind == REDUCE:
        ids = args["owned_states"]
        return "demote_effect " + _wire_identity(date, actor, args["subject_index"]) + " " + " ".join(
            map(str, (len(ids), *ids)))
    return "read_autonomy " + _wire_identity(date, actor, args["overlord_index"])


def observe_effect(kind, args, date, raw):
    if kind == RELEASE:
        _witness(raw, "release_effect", date, args["actor_index"], "released_index", args["released_index"])
    elif kind == REDUCE:
        _witness(raw, FEATURES[REDUCE], date, args["actor_index"], "subject_index", args["subject_index"])
    else:
        _witness(raw, FEATURES[PROMOTE], date, args["actor_index"], "overlord_index", args["overlord_index"])
    return {"subject_effect": raw}


def effect(kind, args, state, *, after_clock=False):
    raw = state["subject_effect"]
    if kind == RELEASE:
        recipient, actor = args["released_index"], args["actor_index"]
        transfer = args["state_ids"]
        owners = dict.fromkeys(transfer, recipient) | dict.fromkeys(args["retained_state_ids"], actor)
        expected_rows = [{"id": key, "owner_index": owner, "controller_index": owner}
                         for key, owner in sorted(owners.items())]
        return (raw.get("states") == expected_rows and raw.get("owned_states") == transfer
                and raw.get("overlord_index") == (actor if args["puppet"] else 0))
    transition = (raw.get("current_level") == args["next_level"] and
                  (after_clock or raw.get("political_power_raw") == args["political_power_raw"] - args["cost_raw"]))
    if kind == REDUCE:
        annex, actor, peer = args["annex"], args["actor_index"], args["subject_index"]
        return (transition and raw.get("actual_overlord_index") == (0 if annex else actor)
                and raw.get("owned_states") == ([] if annex else args["owned_states"])
                and raw.get("affected_states") == [{"id": sid, "owner_index": actor if annex else peer}
                                                   for sid in args["owned_states"]])
    return transition and (args["next_level"] != "independent" or raw.get("actual_overlord_index") == 0)


def _fixed(value):
    if type(value) not in (int, float):
        return None
    result = Decimal(str(value)) * 100000
    return int(result) if result.is_finite() and result == result.to_integral_value() else None


def saved_effect(kind, action, parsed, tag, date):
    if parsed.get("date") != date or tag not in parsed.get("countries", {}) or parsed.get("public_subjects") is None:
        raise RuntimeError("Subject normal save has a different date/country or missing relationships")
    links = parsed["public_subjects"]
    if kind == RELEASE:
        target = action["target"]
        states = parsed["states"]
        expected = dict.fromkeys(action["state_ids"], target) | dict.fromkeys(action["retained_state_ids"], tag)
        owners = {str(i): states.get(str(i), {}).get("owner") for i in sorted(expected)}
        all_owned = sorted(int(i) for i, row in states.items() if row.get("owner") == target)
        parents = sorted(row["overlord"] for row in links if row["subject"] == target)
        return {"date": date, "owners": owners, "owned_states": all_owned, "overlords": parents,
                "verified": (owners == {str(k): v for k, v in expected.items()}
                             and all_owned == action["state_ids"] and parents == ([tag] if action["puppet"] else []))}
    country = parsed["countries"][tag]
    pp = _fixed(country.get("politics", {}).get("political_power"))
    paid = pp == action["political_power_raw"] - action["cost_raw"]
    if kind == REDUCE:
        subject, annex = action["subject"], action["annex"]
        states = parsed["states"]
        owners = {str(i): states.get(str(i), {}).get("owner") for i in action["owned_states"]}
        owned = sorted(int(i) for i, row in states.items() if row.get("owner") == subject)
        parents = [[row["overlord"], row["level"]] for row in links if row["subject"] == subject]
        return {"date": date, "owners": owners, "owned_states": owned, "parents": parents, "political_power_raw": pp,
                "verified": (paid and set(owners.values()) == {tag if annex else subject}
                             and owned == ([] if annex else action["owned_states"])
                             and parents == ([] if annex else [[tag, action["next_level"]]]))}
    level = country.get("diplomacy", {}).get("autonomy_state", {}).get("current_state")
    parents = [[row["overlord"], row["level"]] for row in links if row["subject"] == tag]
    if action["next_level"] == "independent":
        territory = any(row.get("owner") == tag for row in parsed["states"].values())
        return {"date": date, "level": "independent" if not parents else level,
                "political_power_raw": pp, "verified": paid and not parents and territory}
    return {"date": date, "level": level, "political_power_raw": pp,
            "verified": paid and parents == [[action["overlord"], level]] and level == action["next_level"]}
