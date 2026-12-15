"""One actor's sealed round at the game's peace-conference queue head."""
from __future__ import annotations

import uuid

from native_game import acknowledged_submission
from native_peace_conference import TAG, ConferenceStateChanged, capture_conferences, read_active_ids

OPERATION = "native_peace_conference_v1"
SCHEMA = "iron.native-peace-player-action.v1"
ACTIONS = {"pass": frozenset(), "done": frozenset(), "bid_state": {"giver", "state_id"},
           "forfeit_state": {"giver", "state_id"}, "bid_states": {"demands"},
           "bid_puppet_state": {"giver", "state_id"}, "bid_liberate_state": {"giver", "state_id", "recipient"},
           "bid_demands": {"demands"}, "bid_government": {"giver", "state_id"}}
SINGLE_BIDS = {"bid_state", "bid_puppet_state", "bid_liberate_state", "bid_government"}
COUNTRY_DEMANDS = {
    "puppet": ("puppet_demands", "subject_index", "subject"),
    "liberate": ("liberation_demands", "recipient_index", "recipient"),
    "government": ("government_demands", "recipient_index", "recipient"),
}
COUNTRY_BIDS = {"bid_puppet_state": "puppet", "bid_liberate_state": "liberate", "bid_government": "government"}
BUNDLED_BIDS = {"bid_states", "bid_demands"}
BIDS = SINGLE_BIDS | BUNDLED_BIDS
READ_ALL = ("date_raw", "played_index", "conference_id", "conference_type")


def _key(prefix):
    return prefix + "-" + uuid.uuid4().hex[:18]


def _ids(snapshot):
    control = snapshot["witness"]["control"]
    head = snapshot["witness"]["live_manager"]["queue_head"]
    if not head:
        return None
    return dict(zip(READ_ALL, (snapshot["date_raw"], control["played_index"], head["id"], head["type"])))


def _wire(bound):
    values = tuple(bound[k] for k in READ_ALL)
    if any(type(v) is not int or v <= 0 for v in values):
        raise ValueError("Invalid native peace-round identity")
    return " ".join(map(str, values))


def _for(identity):
    return {"id": identity["conference_id"], "type": identity["conference_type"]}


def _matches(row, identity):
    return all(key in row and type(row[key]) is int and row[key] == val for key, val in identity.items())


def head_status(game, main_status, control, *, while_running=False):
    """Read only the queue head; during a stalled tick tolerate a moving date."""
    if control.get("paused") is not True and not while_running:
        raise ValueError("Peace boundary requires the paused game")
    try:
        marked = read_active_ids(game, main_status, control["date_raw"], include_head=True)
    except ConferenceStateChanged:
        if while_running:
            return None
        raise
    return marked["queue_head"]


def observe(game, country, directory, save_dir):
    snap = capture_conferences(game, country, directory, save_dir, include_witness=True)
    identity = _ids(snap)
    if identity is None:
        return {"snapshot": snap, "state": "no_conference", "round": None, "own": None}
    manager = snap["witness"]["live_manager"]
    head = next((r for r in snap["conferences"] if r["id"] == _for(identity)), None)
    native = game.call(OPERATION, "round_view " + _wire(identity), request_id=_key("peace-round"))
    if (native.get("kind") != "peace_round" or not _matches(native, identity)
            or native.get("completed") is not manager["queue_head"]["completed"]
            or native.get("winner") is not bool(head and head["role"] == "winner")):
        raise RuntimeError("Native queue head disagrees with the saved conference role or phase")
    if native["completed"]:
        state = "completed"
    elif not native["winner"]:
        state = "not_negotiating"
    else:
        if (native.get("archived_turns") != head["own_bidding_records"]
                or native.get("score") != head["own_score"]["recorded_score"]
                or native.get("done") is not head["own_done"]
                or native.get("pending") is not (head["own_pending_bidding"] is not None)):
            raise RuntimeError("Native round ordinal, score or decision phase differs from stored evidence")
        state = "done" if native["done"] else "waiting" if native["pending"] else "available"
    return {"snapshot": snap, "state": state, "round": native, "own": head}


def private_player_view(view):
    """Drop ownership/readback evidence that is only for the executor and auditor."""
    return {"conference": view["own"], "phase": view["state"], "date": view["snapshot"]["date"]}


def _giver_index(game, identity, giver):
    g = game.country_status(giver, request_id=_key("peace-loser"))["state"]
    if (g["date_raw"], g["played_index"], g["paused"]) != (identity["date_raw"], identity["played_index"], True):
        raise RuntimeError("Loser observation is not from the frozen own round")
    return g["country_index"]


def liberation_wire(view):
    return f"liberation_targets {_wire(_ids(view['snapshot']))} {view['round']['archived_turns']}"


def valid_liberation_targets(view, raw):
    identity, own = _ids(view["snapshot"]), view["own"]
    rows = raw.get("targets")
    if (raw.get("ok") is not True or raw.get("kind") != "peace_liberation_targets"
            or not _matches(raw, identity) or raw.get("archived_before") != view["round"]["archived_turns"]
            or not isinstance(rows, list)):
        return False
    unique = set()
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"giver", "state_id", "recipient"}:
            return False
        giver, sid, recipient = row["giver"], row["state_id"], row["recipient"]
        if (not isinstance(giver, str) or giver not in own["losers"] or type(sid) is not int
                or sid not in own["loser_owned_state_ids"][giver] or not isinstance(recipient, str)
                or not TAG.fullmatch(recipient) or recipient in own["winners"] or recipient in own["losers"]
                or (giver, sid, recipient) in unique):
            return False
        unique.add((giver, sid, recipient))
    return True


def discover_liberation(game, view):
    raw = game.call(OPERATION, liberation_wire(view), request_id=_key("peace-liberation-targets"))
    if not valid_liberation_targets(view, raw):
        raise RuntimeError("The original game did not return a scoped set of liberation targets")
    return raw


def _bundle_targets(game, identity, own, demands):
    if not isinstance(demands, list) or not 2 <= len(demands) <= 24:
        raise ValueError("Select 2..24 states for a single bidding turn")
    roster, seen, result = {}, set(), []
    for row in demands:
        if not isinstance(row, dict) or set(row) != {"giver", "state_id"}:
            raise ValueError("Every bundled state requires its giver and integer ID")
        giver, state = row["giver"], row["state_id"]
        if (giver not in own["losers"] or type(state) is not int or state <= 0 or state in seen
                or state not in own["loser_owned_state_ids"][giver]):
            raise ValueError("Bundled states must be distinct and owned by their losing participant")
        if giver not in roster:
            roster[giver] = _giver_index(game, identity, giver)
        result.append({"giver": giver, "loser_index": roster[giver], "state_id": state})
        seen.add(state)
    return result


def _mixed_targets(game, identity, view, demands):
    if view.get("mixed_supported") is not True or not isinstance(demands, list) or not 2 <= len(demands) <= 24:
        raise ValueError("Select 2..24 different states with typed mixed bidding enabled")
    core_rows = []
    kinds = {"take", "puppet", "liberate"}
    if view.get("government_supported") is True:
        kinds.add("government")
    for row in demands:
        if not isinstance(row, dict) or row.get("kind") not in kinds:
            raise ValueError("A mixed demand type was not enabled for this round")
        kind = row["kind"]
        if set(row) != ({"kind", "giver", "state_id", "recipient"} if kind == "liberate" else {"kind", "giver", "state_id"}):
            raise ValueError("A mixed demand has invalid fields for its type")
        core_rows.append({key: row[key] for key in ("giver", "state_id")})
    result, indices = _bundle_targets(game, identity, view["own"], core_rows), {}
    candidates = view.get("liberation_evidence", {})
    for index, (row, target) in enumerate(zip(demands, result)):
        kind = row["kind"]
        target["kind"] = kind
        if kind in {"puppet", "government"}:
            target.update(recipient=row["giver"], recipient_index=target["loser_index"])
        elif kind == "liberate":
            choice = {**core_rows[index], "recipient": row["recipient"]}
            if not valid_liberation_targets(view, candidates) or choice not in candidates["targets"]:
                raise ValueError("A liberation demand must select a current native candidate")
            tag = choice["recipient"]
            if tag not in indices:
                indices[tag] = _giver_index(game, identity, tag)
            target.update(recipient=tag, recipient_index=indices[tag])
    return result


def quote(game, view, action, args):
    if action not in ACTIONS or not isinstance(args, dict) or set(args) != ACTIONS[action] or view["state"] != "available":
        raise ValueError("Select a supported action in an open own bidding turn")
    native, own, snap = view["round"], view["own"], view["snapshot"]
    identity = _ids(snap)
    if not _matches(native, identity):
        raise ValueError("Round does not match the current conference identity")
    ordinal, score = native["archived_turns"], native["score"]
    if type(ordinal) is not int or ordinal < 0 or type(score) is not int or score < 0:
        raise ValueError("Invalid round ordinal or score")
    country = snap["country"]
    choice = {"action": action, "args": dict(args), "identity": identity, "archived_before": ordinal, "score": score,
              "country": country, "conference": _for(identity), "schema": SCHEMA,
              "pid": game.pid, "creation_time": game.creation_time}
    if action in SINGLE_BIDS | {"forfeit_state"}:
        giver, state = args["giver"], args["state_id"]
        if giver not in own["losers"] or type(state) is not int or state <= 0:
            raise ValueError("Select a state and a losing participant in this conference")
        if action in {"bid_puppet_state", "bid_government"}:
            kind = COUNTRY_BIDS[action]
            if view.get(kind + "_supported") is not True or state not in own["loser_owned_state_ids"].get(giver, ()):
                raise ValueError(f"Select a losing country's own state with {kind} demands enabled")
        if action == "bid_liberate_state":
            candidates = view.get("liberation_evidence", {})
            if not valid_liberation_targets(view, candidates) or args not in candidates["targets"]:
                raise ValueError("Select a recipient and its state from the current liberation candidates")
            choice["recipient_index"] = _giver_index(game, identity, args["recipient"])
        idx = _giver_index(game, identity, giver)
        choice.update(loser_index=idx)
        if action == "bid_government":
            choice["recipient_index"] = idx
    elif action == "bid_states":
        choice["demands"] = _bundle_targets(game, identity, own, args["demands"])
    elif action == "bid_demands":
        choice["demands"] = _mixed_targets(game, identity, view, args["demands"])
    if action == "forfeit_state":
        matching = [d for d in own["own_recorded_state_demands"] or ()
                    if (d["state_id"], d["giver"], d["beneficiary"], d["native_status"]) ==
                    (args["state_id"], args["giver"], country, 3)]
        if len(matching) != 1:
            raise ValueError("Select a single contested demand owned by this player")
        choice["record"] = dict(matching[0])
    receipt = game.call(OPERATION, quote_wire(choice), request_id=_key("peace-round-quote"))
    if not _receipt(choice, receipt, dispatched=False):
        raise RuntimeError("Normal command refused the quoted round or action")
    if action in BIDS:
        value = receipt.get("cost")
        if type(value) is not int or not 0 < value <= score:
            raise ValueError("The quoted demand is unaffordable")
        choice["cost"] = value
        if action in BUNDLED_BIDS:
            choice["demands"] = [{**target, "cost": raw["cost"]}
                                  for target, raw in zip(choice["demands"], receipt["demands"])]
    choice["build_receipt"] = receipt
    return choice


def _receipt(q, raw, *, dispatched):
    action = q["action"]
    kinds = {"bid_state": "peace_state_demand", "bid_states": "peace_state_bundle",
             "forfeit_state": "peace_forfeit_state", "bid_puppet_state": "peace_puppet_state",
             "bid_liberate_state": "peace_liberate_state", "bid_demands": "peace_mixed_bundle",
             "bid_government": "peace_government",
             "pass": "peace_pass_command", "done": "peace_done_command"}
    if (not _matches(raw, q["identity"]) or raw.get("kind") != kinds[action]
            or raw.get("archived_before") != q["archived_before"]):
        return False
    if action in SINGLE_BIDS | {"forfeit_state"}:
        if (raw.get("state_id"), raw.get("loser_index")) != (q["args"]["state_id"], q["loser_index"]):
            return False
        if action == "bid_puppet_state" and raw.get("subject_index") != q["loser_index"]:
            return False
        if action in {"bid_liberate_state", "bid_government"} and raw.get("recipient_index") != q["recipient_index"]:
            return False
    if action in BUNDLED_BIDS:
        demands = raw.get("demands")
        if not isinstance(demands, list) or len(demands) != len(q["demands"]):
            return False
        for row, expected in zip(demands, q["demands"]):
            bound = {key: expected[key] for key in ("loser_index", "state_id", "kind", "recipient_index")
                     if key in expected}
            if (not isinstance(row, dict) or set(row) != set(bound) | {"cost"}
                    or any(row[key] != value for key, value in bound.items())
                    or type(row["cost"]) is not int or row["cost"] < 0
                    or ("cost" in expected and row["cost"] != expected["cost"])):
                return False
    if action == "forfeit_state":
        return (raw.get("posted") is False and raw.get("called") is dispatched
                and raw.get("native_before_status") == 3 and raw.get("native_after_status") == (4 if dispatched else 3))
    return (raw.get("can_execute") is True and raw.get("posted") is dispatched
            and (action not in {"pass", "done"} or raw.get("constructed") is True)
            and raw.get("queue_accepted") is dispatched and raw.get("score") == q["score"]
            and (action not in BIDS or "cost" not in q or raw.get("cost") == q["cost"]))


def _bundle_wire(q, *, posting):
    mixed = q["action"] == "bid_demands"
    parts = []
    for row in q["demands"]:
        part = [row["loser_index"], row["state_id"]]
        if mixed:
            part.insert(0, row["kind"])
            if row["kind"] == "liberate":
                part.append(row["recipient_index"])
        if posting:
            part.append(row["cost"])
        parts.extend(part)
    verb = ("bid_" if posting else "quote_") + ("demands" if mixed else "states")
    fields = [verb, _wire(q["identity"]), q["archived_before"], len(q["demands"]), *parts]
    if posting:
        fields.extend((q["score"], q["cost"]))
    return " ".join(map(str, fields))


def quote_wire(q):
    wire = _wire(q["identity"])
    action, ordinal = q["action"], q["archived_before"]
    if action in BUNDLED_BIDS:
        return _bundle_wire(q, posting=False)
    if action in SINGLE_BIDS | {"forfeit_state"}:
        wire += f" {q['loser_index']} {q['args']['state_id']}"
    if action == "bid_liberate_state":
        wire += f" {q['recipient_index']}"
    verb = {"bid_state": "quote_state", "bid_puppet_state": "quote_puppet_state",
            "bid_liberate_state": "quote_liberate_state", "bid_government": "quote_government",
            "forfeit_state": "probe_forfeit_state"}.get(action, "build_"+action)
    return f"{verb} {wire} {ordinal}"


def mutation_wire(q):
    wire = _wire(q["identity"])
    action = q["action"]
    if action in BUNDLED_BIDS:
        return _bundle_wire(q, posting=True)
    if action in SINGLE_BIDS | {"forfeit_state"}:
        wire += " " + " ".join(map(str, (q["loser_index"], q["args"]["state_id"])))
    if action == "bid_liberate_state":
        wire += f" {q['recipient_index']}"
    if action in SINGLE_BIDS:
        wire += " " + " ".join(map(str, (q["score"], q["cost"])))
    return f"{action} {wire} {q['archived_before']}"


def classify(q, after):
    """Return what was actually observed. A bid does not imply a settlement."""
    if after["snapshot"]["date_raw"] != q["identity"]["date_raw"]:
        return "unknown"
    row = next((r for r in after["snapshot"]["conferences"] if r["id"] == q["conference"]), None)
    if not row:
        return "unknown"
    action, ordinal = q["action"], q["archived_before"]
    if action == "done":
        return "conference_completed" if row["phase"] == "completed" else "player_done" if row["own_done"] else "unknown"
    records = row["own_recorded_state_demands"] or ()
    if action == "forfeit_state":
        return "forfeited" if {**q["record"], "native_status": 4} in records else "unknown"
    pending = row["own_pending_bidding"]
    if action == "pass":
        if pending == {"id": q["conference"], "action_count": 0, "state_demands": []} and row["own_bidding_records"] == ordinal:
            return "waiting"
        if row["own_bidding_records"] == ordinal + 1 and not pending:
            return "archived" if ordinal + 1 in (row.get("own_empty_bidding_records") or ()) else "unknown"
        return "unknown"
    if action == "bid_demands":
        return _classify_mixed(q, row)
    if action == "bid_states":
        wants = [{"state_id": d["state_id"], "giver_index": d["loser_index"],
                  "beneficiary_index": q["identity"]["played_index"], "cost": d["cost"]} for d in q["demands"]]
        if (row["own_bidding_records"] == ordinal and pending == {
                "id": q["conference"], "action_count": len(wants), "state_demands": wants}):
            return "waiting"
        owned = [(d["giver"], d["state_id"], d["beneficiary"], d["cost"])
                 for d in records if d["bidding_record"] == ordinal+1]
        expected = [(d["giver"], d["state_id"], q["country"], d["cost"]) for d in q["demands"]]
        return "archived" if sorted(owned) == sorted(expected) else "unknown"
    want = {"state_id": q["args"]["state_id"], "giver_index": q["loser_index"],
            "beneficiary_index": q["identity"]["played_index"], "cost": q["cost"]}
    if action in COUNTRY_BIDS:
        kind = COUNTRY_BIDS[action]
        demand_key, index_key, tag_key = COUNTRY_DEMANDS[kind]
        index = q["loser_index"] if kind == "puppet" else q["recipient_index"]
        if (row["own_bidding_records"] == ordinal and pending == {
                "id": q["conference"], "action_count": 1, "state_demands": [],
                demand_key: [{**want, index_key: index}]}):
            return "waiting"
        own = row.get("own_recorded_" + demand_key) or ()
        matched = [d for d in own if d["bidding_record"] == ordinal + 1]
        recipient = q["args"]["recipient" if kind == "liberate" else "giver"]
        return "archived" if row["own_bidding_records"] == ordinal+1 and not pending and len(matched) == 1 and all(
            matched[0][key] == value for key, value in {
                "state_id": want["state_id"], "giver": q["args"]["giver"],
                tag_key: recipient, "beneficiary": q["country"], "cost": q["cost"],
            }.items()) else "unknown"
    if (row["own_bidding_records"] == ordinal
            and pending == {"id": q["conference"], "action_count": 1, "state_demands": [want]}):
        return "waiting"
    archived = [d for d in records if
        (d["bidding_record"], d["state_id"], d["giver"], d["beneficiary"], d["cost"]) ==
        (ordinal + 1, q["args"]["state_id"], q["args"]["giver"], q["country"], q["cost"])]
    return "archived" if len(archived) == 1 else "unknown"


def _classify_mixed(q, row):
    demands, ordinal = q["demands"], q["archived_before"]
    pending = row["own_pending_bidding"]
    fields = {"take": ("state_demands", None, None), **COUNTRY_DEMANDS}
    waiting, expected = {"state_demands": []}, []
    for d in demands:
        field, index_key, _ = fields[d["kind"]]
        view = {"state_id": d["state_id"], "giver_index": d["loser_index"],
                "beneficiary_index": q["identity"]["played_index"], "cost": d["cost"]}
        if index_key:
            view[index_key] = d["recipient_index"]
        waiting.setdefault(field, []).append(view)
        expected.append((d["kind"], d["state_id"], d["giver"], q["country"], d.get("recipient", ""), d["cost"]))
    if (row["own_bidding_records"] == ordinal
            and pending == {"id": q["conference"], "action_count": len(demands), **waiting}):
        return "waiting"
    if row["own_bidding_records"] != ordinal + 1 or pending:
        return "unknown"
    recorded = []
    for kind, (field, _, recipient) in fields.items():
        for d in row.get("own_recorded_" + field) or ():
            if d["bidding_record"] == ordinal+1:
                recorded.append((kind, d["state_id"], d["giver"], d["beneficiary"], d.get(recipient, ""), d["cost"]))
    return "archived" if sorted(recorded) == sorted(expected) else "unknown"


def submit(game, q, directory, save_dir, *, request_id):
    if (q.get("schema") != SCHEMA or (q.get("pid"), q.get("creation_time")) != (game.pid, game.creation_time)
            or not _receipt(q, q["build_receipt"], dispatched=False)):
        raise ValueError("A matching, executable sealed peace quote is required")
    wire = mutation_wire(q)
    if not acknowledged_submission(game, OPERATION, wire, request_id, "peace round"):
        raw = game.call(OPERATION, "round_view " + _wire(q["identity"]), request_id=_key("peace-round-pre"))
        if (not _matches(raw, q["identity"]) or raw.get("winner") is not True
                or any(raw.get(flag) is not False for flag in ("completed", "pending", "done"))
                or raw.get("archived_turns") != q["archived_before"] or raw.get("score") != q["score"]):
            raise ValueError("The sealed player round is no longer open")
    receipt = game.call(OPERATION, wire, request_id=request_id, allow_pending_replay=False)
    if not _receipt(q, receipt, dispatched=True):
        raise RuntimeError("Native peace submission does not match the sealed action")
    after = observe(game, q["country"], directory, save_dir)
    return {"request_id": request_id, "receipt": receipt, "after": after, "stage": classify(q, after)}
