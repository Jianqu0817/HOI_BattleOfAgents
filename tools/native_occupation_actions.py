"""Frozen player actions for occupation policy and garrisons."""
from __future__ import annotations

import re

import native_subject_actions as subjects

MODULE = "occupation"
OPERATION = "native_occupation_v1"
SCOPE = "native_occupation_targets"
SAVE_PURPOSE = "occupation_effect_save"
POST_VERBS = ("set", "set_priority", "set_state", "set_template", "release_options", "promote", "demote")
LAW, PRIORITY = "occupation.country_law", "occupation.garrison_priority"
STATE_LAW, TEMPLATE = "occupation.state_law", "occupation.garrison_template"
_TAG = re.compile(r"[A-Z]{3}")
_KEY = re.compile(r"[A-Za-z0-9_]{1,64}")
_COMMON = {"expected_date", "actor_index"}
FIELDS = {
    **subjects.FIELDS,
    LAW: _COMMON | {"target", "occupied_index", "expected_active_states", "expected_law", "law"},
    STATE_LAW: _COMMON | {"target", "occupied_index", "expected_active_states", "state_id", "expected_law", "law"},
    PRIORITY: _COMMON | {"expected_priority", "priority"},
    TEMPLATE: _COMMON | {"target", "occupied_index", "state_id", "expected_template", "template"},
}
PROPOSALS = {**subjects.PROPOSALS, LAW: {"target", "law"}, STATE_LAW: {"target", "state_id", "law"},
             PRIORITY: {"priority"}, TEMPLATE: {"target", "state_id", "template"}}
FEATURES = {**subjects.FEATURES, LAW: "occupied_country_law", STATE_LAW: "occupied_state_override",
            PRIORITY: "garrison_priority", TEMPLATE: "garrison_template"}
LAW_KINDS = {LAW, STATE_LAW}


def validate_scope(scope, countries):
    if scope is None:
        return {}
    if not isinstance(scope, dict) or set(scope) - set(countries):
        raise ValueError(f"{SCOPE} must map selected countries to explicit occupied targets")
    for actor, targets in scope.items():
        if (not isinstance(targets, list) or len(targets) > 24
                or any(not isinstance(tag, str) or not _TAG.fullmatch(tag) or tag == actor for tag in targets)
                or len(set(targets)) != len(targets)):
            raise ValueError("Occupation scope requires distinct other country tags (at most 24)")
    return scope


def validate_proposal_scope(kind, args, targets, subject_scope):
    if kind in subjects.FIELDS:
        if subject_scope is None or not subjects.allows(kind, args, subject_scope):
            raise ValueError("Subject proposal requires its configured target or own overlord")
    elif kind in FIELDS and targets is None:
        raise ValueError("Occupation proposals require an explicit occupation target scope for this country")


def _positive(value, label):
    if type(value) is not int or not 1 <= value <= 0x7FFFFFFF:
        raise ValueError(f"Invalid occupation {label}")
    return value


def _law(value, *, blank=False):
    if blank and value is None:
        return "-"
    if not isinstance(value, str) or not _KEY.fullmatch(value):
        raise ValueError("Occupation law must be a native policy key")
    return value


def _priority(value):
    if type(value) is not int or not 0 <= value <= 2:
        raise ValueError("Garrison priority must be 0, 1 or 2")
    return value


def _template(value, *, blank=True):
    if value is None and blank:
        return "0 0"
    if (not isinstance(value, dict) or set(value) != {"type", "id"}
            or type(value["type"]) is not int or value["type"] != 52 or type(value["id"]) is not int
            or not 1 <= value["id"] <= 0xFFFFFFFF):
        raise ValueError("Use a full type-52 garrison template handle")
    return f"52 {value['id']}"


def _peer(tag, target, idx, actor):
    _positive(idx, "target index")
    if not isinstance(target, str) or not _TAG.fullmatch(target) or target == tag or idx == actor:
        raise ValueError("Occupied target must be a different country")


def payload(tag, kind, args, *, build=False):
    if kind in subjects.FIELDS:
        return OPERATION, subjects.command(tag, kind, args, build=build)
    if not _TAG.fullmatch(tag) or set(args) != FIELDS[kind]:
        raise ValueError("Wrong occupant or occupation action fields")
    date = _positive(args["expected_date"], "date")
    actor = _positive(args["actor_index"], "actor index")
    base = f"{date} {actor}"
    if kind in LAW_KINDS:
        idx = args["occupied_index"]
        _peer(tag, args["target"], idx, actor)
        count = _positive(args["expected_active_states"], "active state count")
        if count > 4096:
            raise ValueError("Invalid active occupation state count")
        old = _law(args["expected_law"], blank=True)
        new = _law(args["law"], blank=kind == STATE_LAW)
        if old == new:
            raise ValueError("This occupation law would not change")
        base += f" {idx}"
        if kind == STATE_LAW:
            sid = _positive(args["state_id"], "state ID")
            command = f"quote_state {base} {sid} {new}" if build else f"set_state {base} {sid} {new} {old} {count}"
        else:
            command = f"quote {base} {new}" if build else f"set {base} {new} {old} {count}"
    elif kind == TEMPLATE:
        target, idx, sid = (args[k] for k in ("target", "occupied_index", "state_id"))
        if type(sid) is not int or not 0 <= sid <= 0x7FFFFFFF:
            raise ValueError("Invalid garrison state ID")
        if target is None:
            if type(idx) is not int or idx != 0 or sid != 0:
                raise ValueError("Main garrison template has no occupied owner or state")
        else:
            _peer(tag, target, idx, actor)
        new = _template(args["template"], blank=target is not None)
        old = _template(args["expected_template"])
        if old == new:
            raise ValueError("This garrison template would not change")
        wire = f"{base} {idx} {sid} {new}"
        command = "quote_template " + wire if build else f"set_template {wire} {old}"
    else:
        old, new = _priority(args["expected_priority"]), _priority(args["priority"])
        if old == new:
            raise ValueError("This garrison priority would not change")
        command = f"quote_priority {base} {new}" if build else f"set_priority {base} {new} {old}"
    return OPERATION, command


def read_payload(kind, date, actor, target=None):
    base = f"{_positive(date, 'date')} {_positive(actor, 'actor index')}"
    if kind == PRIORITY:
        return "read_priority " + base
    return f"read {base} {_positive(target, 'target index')}"


def read_scope(raw, kind, date, actor, target=None):
    if (raw.get("kind"), raw.get("date_raw"), raw.get("played_index")) != (FEATURES[kind], date, actor):
        raise RuntimeError("Native occupation readback has different date or actor")
    if kind == PRIORITY:
        return _priority(raw["current_priority"])
    if raw.get("occupied_index") != target or type(raw.get("active_states")) is not int:
        raise RuntimeError("Native country policy does not match the occupied target")
    count = raw["active_states"]
    if count == 0 and raw.get("available") is False:
        return {"occupied_index": target, "active_states": 0}
    if not 1 <= count <= 4096 or "current_explicit_law" not in raw:
        raise RuntimeError("Native occupation record is unavailable")
    old = raw["current_explicit_law"]
    _law(old, blank=True)
    return {"occupied_index": target, "active_states": count, "law": old}


def scoped_states(raw, date, actor, target, *, templates=False):
    if tuple(raw.get(k) for k in ("kind", "date_raw", "played_index", "occupied_index")) != (
            "occupation_state_catalog", date, actor, target):
        raise RuntimeError("Native occupied-state directory has a different scope")
    count, rows = raw["active_states"], raw["states"]
    if type(count) is not int or not isinstance(rows, list) or not 0 <= count == len(rows) <= 4096:
        raise RuntimeError("Native occupation state count differs from its directory")
    states = {}
    for row in rows:
        sid = str(_positive(row["state_id"], "state ID"))
        if sid in states:
            raise RuntimeError("Duplicate active occupied state")
        _law(row["law"], blank=True)
        states[sid] = {"law": row["law"]}
        if templates:
            _template(row["template"])
            states[sid]["template"] = row["template"]
    result = {"states": dict(sorted(states.items())), "active_states": count}
    if templates:
        _template(raw["current_template"])
        result["template"] = raw["current_template"]
    return result


def collect(tag, control, targets, peer_status, query, *, include_catalog=False, features=None,
            kind=None, subject_scope=None):
    date, actor = control["date_raw"], control["played_index"]
    if control["paused"] is not True or control["country_index"] != actor:
        raise RuntimeError("Occupation capture requires the paused controlled country")
    extended = kind in {STATE_LAW, TEMPLATE} or (features or {}).get(FEATURES[STATE_LAW]) is True
    templates = kind == TEMPLATE or (features or {}).get(FEATURES[TEMPLATE]) is True
    state = {"country": tag, "date_raw": date, "paused": True, "actor_index": actor, "targets": {}}
    if targets is None:
        state["subject_only"] = True
    else:
        state["garrison_priority"] = read_scope(query(read_payload(PRIORITY,date,actor)), PRIORITY,date,actor)
    if subject_scope is not None:
        state["subjects"] = subjects.collect(subject_scope, features or {}, date, actor, peer_status, query)
    for target in targets or ():
        peer = peer_status(target)
        idx = peer["country_index"]
        if (peer["date_raw"], peer["played_index"], peer["paused"]) != (date, actor, True) or idx == actor:
            raise RuntimeError("Occupied target does not belong to the frozen country scope")
        row = read_scope(query(read_payload(LAW, date, actor, idx)), LAW, date, actor, idx)
        if extended:
            details = scoped_states(query(f"scoped_states {date} {actor} {idx}"), date, actor, idx, templates=templates)
            if details["active_states"] != row["active_states"]:
                raise RuntimeError("Native occupied state directory disagrees with its country")
            row.update(details)
        state["targets"][target] = row
    if templates and targets is not None:
        if include_catalog:
            raw = query(f"own_templates {date} {actor}")
            if tuple(raw.get(k) for k in ("kind", "date_raw", "played_index")) != ("garrison_template_catalog", date, actor):
                raise RuntimeError("Own garrison template catalogue has a different actor/date")
            ids = raw["template_ids"]
            if not isinstance(ids, list):
                raise RuntimeError("Own template catalogue is not a list")
            for value in ids:
                _template({"type": 52, "id": value}, blank=False)
            if ids != sorted(set(ids)):
                raise RuntimeError("Own template catalogue identity is ambiguous")
            state["template_ids"] = ids
        else:
            raw = query(f"read_template {date} {actor} 0 0")
            if tuple(raw.get(k) for k in ("kind", "date_raw", "played_index", "occupied_index", "state_id")) != (
                    "garrison_template", date, actor, 0, 0):
                raise RuntimeError("Main garrison template has a different actor/date")
        _template(raw["current_template"])
        state["main_template"] = raw["current_template"]
    if include_catalog and targets:
        raw = query(f"policies {date} {actor}")
        if (raw.get("kind"), raw.get("date_raw"), raw.get("played_index")) != ("occupation_law_catalog",date,actor):
            raise RuntimeError("Native occupation catalogue has different date or actor")
        keys = raw["policy_keys"]
        if (not isinstance(keys, list) or any(_law(key) != key for key in keys)
                or keys != sorted(set(keys))):
            raise RuntimeError("Native occupation catalogue contains invalid policy keys")
        state["policy_keys"] = keys
    return {"snapshot": state}


def _target_row(target, state):
    row = state["targets"].get(target) if isinstance(target, str) else None
    if not row or row["active_states"] == 0:
        raise ValueError("Country is outside the active occupied scope")
    return row


def _state_row(sid, row):
    item = row.get("states", {}).get(str(_positive(sid, "state ID")))
    if item is None:
        raise ValueError("State is outside the active occupied scope")
    return item


def bind(kind, target, state):
    if kind in subjects.FIELDS:
        return subjects.bind(state["country"], kind, target, state)
    if state.get("subject_only") is True:
        raise ValueError("This actor has no configured occupation policy or garrison scope")
    if set(target) != PROPOSALS[kind]:
        raise ValueError("Wrong occupation proposal fields")
    args = {**target, "actor_index": state["actor_index"], "expected_date": state["date_raw"]}
    if kind in LAW_KINDS:
        row = _target_row(target["target"], state)
        if "policy_keys" in state and target["law"] is not None and target["law"] not in state["policy_keys"]:
            raise ValueError("Occupation law is outside the native catalogue")
        item = _state_row(target["state_id"], row) if kind == STATE_LAW else row
        args.update(occupied_index=row["occupied_index"], expected_active_states=row["active_states"], expected_law=item["law"])
    elif kind == TEMPLATE:
        sid, peer, handle = (target[k] for k in ("state_id", "target", "template"))
        _template(handle, blank=peer is not None)
        if handle is not None and "template_ids" in state and handle["id"] not in state["template_ids"]:
            raise ValueError("Garrison template is outside the native own template catalogue")
        if peer is None:
            args.update(occupied_index=0, expected_template=state["main_template"])
        else:
            row = _target_row(peer, state)
            item = _state_row(sid, row) if sid else row
            args.update(occupied_index=row["occupied_index"], expected_template=item["template"])
    else:
        args["expected_priority"] = state["garrison_priority"]
    payload(state["country"], kind, args)
    return args


def baseline(kind, action, state):
    proposed = {k: action[k] for k in PROPOSALS[kind]}
    return (state.get("date_raw") == action["expected_date"] and state.get("paused") is True and
            bind(kind, proposed, state) == {k: action[k] for k in FIELDS[kind]})


def matches_receipt(kind, action, raw, *, posted):
    if kind in subjects.FIELDS:
        return subjects.receipt(kind, action, raw, posted=posted)
    keys = ("date_raw", "played_index")
    if tuple(raw.get(k) for k in keys) != (action["expected_date"], action["actor_index"]):
        return False
    if (raw.get("kind") != FEATURES[kind] or raw.get("constructed_verified") is not True
            or raw.get("can_execute") is not True or raw.get("posted") is not posted
            or raw.get("queue_accepted") is not posted):
        return False
    if kind in LAW_KINDS:
        return ("current_explicit_law" in raw and raw["current_explicit_law"] == action["expected_law"]
                and raw.get("occupied_index") == action["occupied_index"]
                and raw.get("active_states") == action["expected_active_states"] and "law" in raw and raw["law"] == action["law"]
                and (kind == LAW or raw.get("state_id") == action["state_id"]))
    if kind == TEMPLATE:
        return (raw.get("occupied_index") == action["occupied_index"] and raw.get("state_id") == action["state_id"]
                and "current_template" in raw and raw["current_template"] == action["expected_template"]
                and "template" in raw and raw["template"] == action["template"])
    return raw.get("current_priority") == action["expected_priority"] and raw.get("priority") == action["priority"]


def native_effect(kind, action, state, *, after_clock=False):
    if (state.get("paused") is not True or state.get("actor_index") != action["actor_index"]
            or not after_clock and state.get("date_raw") != action["expected_date"]):
        return False
    if kind in subjects.FIELDS:
        return subjects.effect(kind, action, state, after_clock=after_clock)
    if kind == PRIORITY:
        return state.get("garrison_priority") == action["priority"]
    if kind == TEMPLATE and action["target"] is None:
        return "main_template" in state and state["main_template"] == action["template"]
    row = state.get("targets", {}).get(action["target"], {})
    if row.get("occupied_index") != action["occupied_index"] or not row.get("active_states", 0):
        return False
    if kind in LAW_KINDS and not after_clock and row["active_states"] != action["expected_active_states"]:
        return False
    if action.get("state_id"):
        row = row.get("states", {}).get(str(action["state_id"]), {})
    key = "template" if kind == TEMPLATE else "law"
    return key in row and row[key] == action[key]


def saved_effect(kind, action, parsed, tag, expected_date):
    if kind in subjects.FIELDS:
        return subjects.saved_effect(kind, action, parsed, tag, expected_date)
    if parsed.get("date") != expected_date or tag not in parsed.get("countries", {}):
        raise RuntimeError("Occupation normal save has a different date or controller")
    own = parsed["countries"][tag].get("occupation_status", {})
    if kind == PRIORITY:
        priority = own.get("priority")
        return {"date": expected_date, "value": priority,
                "verified": priority == action["priority"] if priority is not None else None}
    if kind == TEMPLATE and action["target"] is None:
        value = own.get("division_template_id")
        return {"date": expected_date, "value": value, "verified": value == action["template"]}
    from country_systems import occupation_state_rows
    row = own.get("occupation", {}).get(action["target"], {})
    states = occupation_state_rows(row) or []
    sid = action.get("state_id", 0)
    records = [item for item in states if not sid or item["state_id"] == sid]
    if kind == TEMPLATE:
        value = records[0].get("recorded_garrison_template") if sid and records else row.get("division_template_id")
        return {"date": expected_date, "value": value, "scope_present": bool(records),
                "verified": bool(records) and value == action["template"]}
    value = records[0]["recorded_law"] if sid and records else row.get("occupation_law")
    return {"date": expected_date, "value": value, "active_states": len(states),
            "verified": bool(records) and value == action["law"] and len(states) == action["expected_active_states"]}


def effect_with_save(kind, action, state, *, after_clock=False):
    if not native_effect(kind, action, state, after_clock=after_clock):
        return False
    proof = state.get("saved")
    if after_clock:
        return True
    return isinstance(proof, dict) and (proof["verified"] is True or
        kind == PRIORITY and action["priority"] == 1 and proof["verified"] is None)


def effect_read_wire(kind, action, date):
    if kind in subjects.FIELDS:
        return subjects.effect_wire(kind, action, date)
    actor, idx = action["actor_index"], action.get("occupied_index")
    if kind in {LAW, PRIORITY}:
        return read_payload(kind, date, actor, idx)
    if action["target"] is None:
        return f"read_template {date} {actor} 0 0"
    return f"scoped_states {date} {actor} {idx}"


def matches_effect_read(raw, kind, action, date, state):
    if kind in subjects.FIELDS:
        return subjects.observe_effect(kind, action, date, raw)["subject_effect"] == state["subject_effect"]
    actor, idx = action["actor_index"], action.get("occupied_index")
    if kind == PRIORITY:
        return read_scope(raw, kind, date, actor) == state["garrison_priority"]
    if kind == LAW:
        return read_scope(raw, kind, date, actor, idx) == {
            k: v for k, v in state["targets"][action["target"]].items() if k in ("occupied_index", "active_states", "law")}
    if action["target"] is None:
        return (tuple(raw.get(k) for k in ("kind", "date_raw", "played_index", "occupied_index", "state_id")) ==
                ("garrison_template", date, actor, 0, 0) and raw["current_template"] == state["main_template"])
    expected = state["targets"][action["target"]]
    native = scoped_states(raw, date, actor, idx, templates=kind == TEMPLATE)
    return all(expected[k] == native[k] for k in native)


def resources(kind, args):
    if kind == subjects.RELEASE:
        return [(kind, args["target"]), *((kind + ".state", sid) for sid in args["state_ids"])]
    if kind == subjects.PROMOTE:
        return [(kind, None), ("political_power", None)]
    if kind == subjects.REDUCE:
        return [(kind, args["subject"]), ("political_power", None)]
    if kind == STATE_LAW:
        return [(kind, args["state_id"])]
    if kind == TEMPLATE:
        return [(kind, f"{args['target'] or '-'}:{args['state_id']}")]
    return [(kind, args["target"] if kind == LAW else None)]
