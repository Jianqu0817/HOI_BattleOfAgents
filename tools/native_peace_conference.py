"""Read a participant's active HOI4 peace conference from a matching text save."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import uuid

from native_capture import BUILD, GAME_SHA256, ReadProcess, _array, _number, _save_date
from native_checkpoint import checkpoint_date, save_checkpoint
from native_game import acknowledged_submission
from native_rpc import process_creation_time
from parse_save import load_save

SCHEMA = "iron.peace-conference.v1"
STATE_QUOTE = "iron.peace-state-quote.v1"
STATE_OPERATION = "native_peace_conference_exp_v2"
FORFEIT_QUOTE = "iron.peace-state-forfeit.v1"
FORFEIT_OPERATION = "native_peace_conference_exp_v3"
TAG = re.compile(r"[A-Z][A-Z0-9]{2}")


class ConferenceStateChanged(RuntimeError):
    """The live date or manager changed during a read-only observation."""


def _pending_node(reader, conference, actor):
    head = _number(reader, conference + 0x1E8)
    count = _number(reader, conference + 0x1F0)
    if not head or _number(reader, head + 0x19, "B") != 1 or count > 4096:
        raise RuntimeError("Native pending bidding directory identity mismatch")
    node = _number(reader, head + 8)
    low, high = 0, 2**31
    for _ in range(count):
        if node == head:
            break
        if not node or _number(reader, node + 0x19, "B") != 0:
            raise RuntimeError("Invalid native pending bidding directory node")
        owner = _number(reader, node + 0x20, "i")
        if not low < owner < high:
            raise RuntimeError("Native pending bidding directory is not ordered")
        if owner == actor:
            return node
        if owner < actor:
            low, node = owner, _number(reader, node + 0x10)
        else:
            high, node = owner, _number(reader, node)
    if node != head:
        raise RuntimeError("Native pending bidding directory length mismatch")
    return None


def _pending_bidding_turn(reader, base, conference, actor):
    """Read only the actor's submitted turn, which the game does not put in a save."""
    node = _pending_node(reader, conference, actor)
    if node is None:
        return None
    turn = _number(reader, node + 0x28)
    if (not turn or _number(reader, turn) != base + 0x29EAEC0
            or _number(reader, turn + 8, "i") != actor):
        raise RuntimeError("Native pending turn has the wrong negotiator")
    actions = _array(reader, turn + 0x10, maximum=4096)
    demands, puppets, liberations, governments = [], [], [], []
    for action in actions:
        kind = _number(reader, action) - base
        if kind not in (0x2A4C7B0, 0x2A4C8D0, 0x2A4C9F0, 0x2A4CB10):
            continue
        bidder, giver, beneficiary, cost, state_id = (
            _number(reader, action + offset, "i") for offset in (0x30, 0x34, 0x38, 0x40, 0x48))
        if bidder != actor or min(giver, beneficiary, state_id) <= 0 or cost < 0:
            raise RuntimeError("Native pending state demand has the wrong actor or target")
        row = {"state_id": state_id, "giver_index": giver,
               "beneficiary_index": beneficiary, "cost": cost}
        if kind == 0x2A4C7B0:
            demands.append(row)
        else:
            recipient = _number(reader, action + 0x50, "i")
            if recipient <= 0:
                raise RuntimeError("Native country demand lacks its recipient")
            if kind == 0x2A4C9F0:
                puppets.append({**row, "subject_index": recipient})
            elif kind == 0x2A4CB10:
                if recipient != giver:
                    raise RuntimeError("Native government demand has a different recipient and losing country")
                governments.append({**row, "recipient_index": recipient})
            else:
                liberations.append({**row, "recipient_index": recipient})
    return {"action_count": len(actions), "state_demands": demands,
            **({"puppet_demands": puppets} if puppets else {}),
            **({"liberation_demands": liberations} if liberations else {}),
            **({"government_demands": governments} if governments else {})}

def read_active_ids(game, main_status, date_raw, *, actor_index=None, include_head=False, schedule_indices=(), reader_factory=ReadProcess):
    """Observe active identities and optionally only the controlled player's pending bid."""
    if (schedule_indices and (not include_head or len(schedule_indices) > 5
            or any(type(i) is not int or i <= 0 for i in schedule_indices)
            or len(set(schedule_indices)) != len(schedule_indices))):
        raise ValueError("Invalid peace scheduling roster")
    if actor_index is not None and (type(actor_index) is not int or actor_index <= 0):
        raise ValueError("Invalid pending-bid observer")
    if (main_status.get("synthetic") is not False or main_status.get("build") != BUILD
            or main_status.get("sha256") != GAME_SHA256):
        raise RuntimeError("Conference manager requires the pinned native game build")
    if process_creation_time(game.pid) != game.creation_time:
        raise RuntimeError("Game process changed before conference observation")
    base = int(main_status["image_base"], 16)
    state_slot = base + 0x33DD6B0
    with reader_factory(game.pid) as reader:
        state = _number(reader, state_slot)
        manager = state + 0x4E0

        def witness():
            if not state or _number(reader, state_slot) != state or _number(reader, state + 0x468, "i") != date_raw:
                raise ConferenceStateChanged("Game date or state changed during conference observation")
            if _number(reader, manager) != base + 0x279EE58:
                raise RuntimeError("Native peace conference manager identity mismatch")
            if actor_index is not None and _number(reader, state + 0x520, "i") != actor_index:
                raise RuntimeError("Only the currently controlled country's pending turn can be observed")
            rows, own_pending, waiting = {}, [], []
            for item in _array(reader, manager + 8, maximum=1024):
                if _number(reader, item) != base + 0x29CDA28:
                    raise RuntimeError("Native peace conference identity mismatch")
                handle = _number(reader, item + 8)
                identity, kind = handle >> 32, handle & 0xFFFFFFFF
                completed = _number(reader, item + 0xDD, "B")
                if not identity or not kind or (identity, kind) in rows or completed not in (0, 1):
                    raise RuntimeError("Native peace conference handle or phase is ambiguous")
                if not rows and not completed:
                    # Scheduling observes only whether a configured actor has an
                    # outstanding submission. It never reads their demand or score.
                    waiting = [i for i in schedule_indices if _pending_node(reader, item, i) is not None]
                rows[identity, kind] = completed
                if actor_index is not None and not completed:
                    own = _pending_bidding_turn(reader, base, item, actor_index)
                    if own is not None:
                        own_pending.append({"id": {"id": identity, "type": kind}, **own})
            return rows, own_pending, waiting

        instances, own_pending, waiting = witness()
        if witness() != (instances, own_pending, waiting):
            raise ConferenceStateChanged("Active conferences changed during observation")
    if process_creation_time(game.pid) != game.creation_time:
        raise RuntimeError("Game process changed during conference observation")
    projected = {"date_raw": date_raw, "active": [{"id": identity, "type": kind}
                 for (identity, kind), completed in instances.items() if not completed],
                 "completed": [{"id": identity, "type": kind}
                 for (identity, kind), completed in instances.items() if completed]}
    if include_head:
        first = next(iter(instances.items()), None)
        projected["queue_head"] = ({"id": first[0][0], "type": first[0][1], "completed": bool(first[1])}
                                   if first is not None else None)
    if schedule_indices:
        projected["waiting_indices"] = waiting
    if actor_index is not None:
        projected["own_pending_biddings"] = own_pending
    return projected


def _roster(row, key):
    roster = row.get(key)
    if not isinstance(roster, dict) or not roster:
        raise ValueError(f"Active conference has no qualified {key} roster")
    if any(not TAG.fullmatch(tag) or not isinstance(member, dict) or
           ("country" in member and member["country"] != tag) for tag, member in roster.items()):
        raise ValueError(f"Active conference has an ambiguous {key} roster")
    return roster


def _score(member, key):
    value = member.get(key)
    return value if type(value) in (int, float) else None


def _own_bidding_records(row, country):
    history = row.get("history", {})
    own = history.get(country, {}) if isinstance(history, dict) else None
    if not isinstance(own, dict):
        return None
    records = own.get("bidding", [])
    records = records if isinstance(records, list) else [records]
    if not all(isinstance(item, dict) and item.get("country") == country for item in records):
        return None
    return records


def _saved_state_demands(records, country, kind="take_states"):
    """Only this negotiator's recorded demands of a qualified type."""
    if records is None:
        return None
    recipient_field = {"puppet": "subject", "liberate": "recipient", "force_government": "recipient"}.get(kind)
    # The normal save uses the inherited puppet field for Force Government's target.
    saved_recipient = "puppet" if kind == "force_government" else kind
    result = []
    for ordinal, bid in enumerate(records, 1):
        actions = bid.get("actions", {})
        if not isinstance(actions, dict):
            return None
        demands = actions.get(kind, [])
        demands = demands if isinstance(demands, list) else [demands]
        for row in demands:
            if (not isinstance(row, dict) or row.get("name") != kind
                    or row.get("negotiator") != country or not all(
                        isinstance(row.get(k), str) and TAG.fullmatch(row[k]) for k in ("taker", "giver"))
                    or type(row.get("state")) is not int or row["state"] <= 0
                    or type(row.get("cost")) is not int or type(row.get("status")) is not int
                    or (recipient_field and (not isinstance(row.get(saved_recipient), str)
                                             or not TAG.fullmatch(row[saved_recipient])))
                    or (kind == "force_government" and row[saved_recipient] != row["giver"])):
                return None
            result.append({"bidding_record": ordinal, "state_id": row["state"], "giver": row["giver"],
                           "beneficiary": row["taker"], "cost": row["cost"], "native_status": row["status"],
                           **({recipient_field: row[saved_recipient]} if recipient_field else {})})
    return result


def project_conferences(parsed, country, *, round_evidence=False):
    """Expose participant tags and the viewer's own score; never foreign bids or budgets."""
    if not isinstance(country, str) or not TAG.fullmatch(country):
        raise ValueError("A three-character country tag is required")
    result = {"schema": SCHEMA, "country": country, "date": parsed["date"],
              "source": "normal_text_save", "conferences": []}
    if "peace_conference" not in parsed:
        return {**result, "status": "unavailable"}
    block = parsed["peace_conference"]
    if not isinstance(block, dict):
        raise ValueError("Peace conference block is ambiguous")
    if "active_peace" not in block:
        return {**result, "status": "no_active_conference"}
    rows = block["active_peace"]
    rows = rows if isinstance(rows, list) else [rows]
    seen = set()
    for row in rows:
        identity = row.get("id") if isinstance(row, dict) else None
        if not isinstance(identity, dict) or any(type(identity.get(k)) is not int or identity[k] <= 0
                                                  for k in ("id", "type")):
            raise ValueError("Active conference identity is ambiguous")
        key = identity["id"], identity["type"]
        if key in seen:
            raise ValueError("Active conference identity appears more than once")
        seen.add(key)
        winners, losers = _roster(row, "winners"), _roster(row, "losers")
        if set(winners) & set(losers):
            raise ValueError("Active conference has overlapping sides")
        if country not in winners and country not in losers:
            continue
        winner = winners.get(country)
        completed = row.get("completed", False)
        done = row.get("done", {})
        participants_done = done.get("__items__", []) if isinstance(done, dict) else None
        if (type(completed) is not bool or not isinstance(participants_done, list)
                or any(not isinstance(tag, str) or tag not in winners for tag in participants_done)):
            raise ValueError("Conference completion or Done roster is ambiguous")
        state_id = row.get("peace_conference_name_state_id")
        # The engine purges bidding history on some completed conferences. That
        # absence is not evidence that the winner never submitted a demand.
        records = (_own_bidding_records(row, country)
                   if winner is not None and (not completed or "history" in row) else None)
        result["conferences"].append({
            "id": {"id": key[0], "type": key[1]},
            "phase": "completed" if completed else "active",
            "role": "winner" if winner is not None else "loser",
            "own_done": country in participants_done if winner is not None else None,
            "own_bidding_records": len(records) if records is not None else None,
            "own_recorded_state_demands": _saved_state_demands(records, country),
            "name_state_id": state_id if type(state_id) is int and state_id > 0 else None,
            "winners": sorted(winners), "losers": sorted(losers),
            "own_score": None if winner is None else {
                "recorded_score": _score(winner, "score"),
                "recorded_original_score": _score(winner, "original_score"),
            },
        })
        if round_evidence:
            projected = result["conferences"][-1]
            for kind, field in (("puppet", "own_recorded_puppet_demands"),
                                ("liberate", "own_recorded_liberation_demands"),
                                ("force_government", "own_recorded_government_demands")):
                demands = _saved_state_demands(records, country, kind)
                if demands:
                    projected[field] = demands
            projected["own_empty_bidding_records"] = (
                [ordinal for ordinal, bid in enumerate(records, 1) if bid.get("actions", {}) == {}]
                if records is not None else None)
            if winner is not None and not completed:
                owned = {giver: [] for giver in sorted(losers)}
                for sid, state in parsed.get("states", {}).items():
                    if state.get("owner") in owned and str(sid).isdigit():
                        owned[state["owner"]].append(int(sid))
                projected["loser_owned_state_ids"] = {tag: sorted(ids) for tag, ids in owned.items()}
    phases = {row["phase"] for row in result["conferences"]}
    result["status"] = "active" if "active" in phases else "completed" if phases else "not_participating"
    return result


def read_conferences(save, country, *, expected_date=None, round_evidence=False):
    date = checkpoint_date(save)
    if expected_date is not None and date != expected_date:
        raise ValueError("Peace conference save does not match the expected date")
    parsed = load_save(Path(save), (), peace_conferences=True)
    if parsed.get("date") != date:
        raise ValueError("Peace conference header and parsed date differ")
    return project_conferences(parsed, country, round_evidence=round_evidence)


def capture_conferences(game, country, directory, save_dir, *, include_witness=False):
    """Read from a fresh normal save belonging to the paused current player."""
    request = "peace-view-" + uuid.uuid4().hex[:20]
    before = game.country_status(country, request_id=request + ".before")["state"]
    if before["paused"] is not True or before["country_index"] != before["played_index"]:
        raise ValueError("Peace conference capture requires the paused, currently controlled country")
    main = game.status(request_id=request + ".main")
    options = {"include_head": True} if include_witness else {}
    active = read_active_ids(game, main, before["date_raw"], actor_index=before["played_index"], **options)
    saved = save_checkpoint(game, Path(directory) / request, save_dir, _save_date(before))
    after = game.country_status(country, request_id=request + ".after")["state"]
    if (after["paused"] is not True or any(before[k] != after[k] for k in ("date_raw", "played_index", "country_index"))
            or read_active_ids(game, main, after["date_raw"], actor_index=after["played_index"], **options) != active):
        raise RuntimeError("Peace conference save no longer matches the live game")
    evidence = {"round_evidence": True} if include_witness else {}
    snapshot = read_conferences(saved["path"], country, expected_date=_save_date(after), **evidence)
    if (any(row["id"] not in active[row["phase"]] for row in snapshot["conferences"])
            or (snapshot["status"] == "no_active_conference" and (active["active"] or active["completed"]))):
        raise RuntimeError("Saved conference roster disagrees with the live manager")
    pending = {(entry["id"]["id"], entry["id"]["type"]): entry
               for entry in active["own_pending_biddings"]}
    for row in snapshot["conferences"]:
        turn = pending.pop((row["id"]["id"], row["id"]["type"]), None)
        if turn is not None and (row["role"] != "winner" or row["phase"] != "active"):
            raise RuntimeError("Pending bidding turn does not belong to a current winner")
        row["own_pending_bidding"] = turn
    if pending:
        raise RuntimeError("Pending bidding turn lacks a saved conference roster")
    return {**snapshot, "date_raw": after["date_raw"],
            **({"witness": {"control": after, "live_manager": active, "checkpoint": saved}} if include_witness else {})}


def _active_winner(snapshot, giver):
    rows = [row for row in snapshot["conferences"] if row["phase"] == "active"
            and row["role"] == "winner" and row["own_done"] is False and giver in row["losers"]]
    if len(rows) != 1 or type(rows[0]["own_bidding_records"]) is not int:
        raise ValueError("A unique current winning slot with observable bidding history is required")
    row = rows[0]
    if row.get("own_pending_bidding") is not None:
        raise ValueError("Own submitted bidding turn is already waiting for the conference")
    return row


def _wire_state(date_raw, actor_index, conference, loser_index, state_id):
    values = (date_raw, actor_index, conference["id"], conference["type"], loser_index, state_id)
    if any(type(value) is not int or value <= 0 for value in values):
        raise ValueError("Invalid conference, country or state identity")
    return " ".join(map(str, values))


def _state_for_quote(game, tag, date_raw, suffix):
    result = game.country_status(tag, request_id="peace-quote-" + uuid.uuid4().hex[:18] + "." + suffix)["state"]
    if result["paused"] is not True or result["date_raw"] != date_raw:
        raise ValueError("Native identities differ from the conference quote date")
    return result


def quote_state(game, country, giver, state_id, directory, save_dir):
    """Construct and price one real take-state demand without posting."""
    if not isinstance(giver, str) or not TAG.fullmatch(giver) or country == giver:
        raise ValueError("An opponent's country tag is required")
    snapshot = capture_conferences(game, country, directory, save_dir)
    row = _active_winner(snapshot, giver)
    date = snapshot["date_raw"]
    actor = _state_for_quote(game, country, date, "actor")
    if actor["country_index"] != actor["played_index"]:
        raise ValueError("Only the currently controlled winner can quote")
    loser = _state_for_quote(game, giver, date, "giver")
    wire = _wire_state(date, actor["country_index"], row["id"], loser["country_index"], state_id)
    receipt = game.call(STATE_OPERATION, "quote_state " + wire,
                        request_id="peace-price-" + uuid.uuid4().hex[:20])
    witness = {"date_raw": date, "played_index": actor["country_index"],
               "conference_id": row["id"]["id"], "conference_type": row["id"]["type"],
               "loser_index": loser["country_index"], "state_id": state_id}
    if (any(receipt.get(k) != value for k, value in witness.items())
            or receipt.get("posted") is not False or receipt.get("queue_accepted") is not False
            or receipt.get("score") != row["own_score"]["recorded_score"]):
        raise RuntimeError("Native quote does not match the saved conference")
    return {"schema": STATE_QUOTE, "pid": game.pid, "creation_time": game.creation_time,
            "country": country, "giver": giver, "conference": row["id"],
            "bidding_records": row["own_bidding_records"], "receipt": receipt}


def submit_state_quote(game, quote, directory, save_dir, *, request_id):
    """Submit a fixed quote at most once; an existing acknowledged request only reads back."""
    if (quote.get("schema") != STATE_QUOTE or (quote.get("pid"), quote.get("creation_time")) !=
            (game.pid, game.creation_time)):
        raise ValueError("Quote belongs to another game session")
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", request_id):
        raise ValueError("Invalid request ID")
    q = quote["receipt"]
    if (q.get("kind") != "peace_state_demand" or q.get("can_execute") is not True or q.get("posted") is not False
            or type(q.get("score")) is not int or type(q.get("cost")) is not int
            or not 0 < q["cost"] <= q["score"]):
        raise ValueError("Quote must be executable and affordable without a previous Post")
    country, giver, ident = quote["country"], quote["giver"], quote["conference"]
    if (q.get("conference_id"), q.get("conference_type")) != (ident["id"], ident["type"]):
        raise ValueError("Quote and receipt conference identities differ")
    wire = _wire_state(q["date_raw"], q["played_index"], ident, q["loser_index"], q["state_id"])
    payload = f'bid_state {wire} {q["score"]} {q["cost"]}'
    if not acknowledged_submission(game, STATE_OPERATION, payload, request_id, "bid"):
        before = capture_conferences(game, country, directory, save_dir)
        row = _active_winner(before, giver)
        if (row["id"] != ident or before["date_raw"] != q["date_raw"] or
                row["own_bidding_records"] != quote["bidding_records"] or
                row["own_score"]["recorded_score"] != q["score"]):
            raise ValueError("Conference phase, score, or bidding history changed; quote again")
    # A matching received transport record returns its original receipt without
    # redispatch. Pending requests were explicitly rejected above.
    receipt = game.call(STATE_OPERATION, payload, request_id=request_id, allow_pending_replay=False)
    if receipt.get("posted") is not True or receipt.get("queue_accepted") is not True:
        return {"request_id": request_id, "receipt": receipt, "submission_verified": False}
    for k in ("date_raw", "played_index", "conference_id", "conference_type", "loser_index",
              "state_id", "score", "cost"):
        if receipt.get(k) != q[k]:
            raise RuntimeError("Bid receipt identity or price changed")
    after = capture_conferences(game, country, directory, save_dir)
    row = next((r for r in after["conferences"] if r["id"] == ident), {})
    ordinal = quote["bidding_records"] + 1
    expected = {"bidding_record": ordinal, "state_id": q["state_id"], "giver": giver,
                "beneficiary": country, "cost": q["cost"]}
    verified = (after["date_raw"] == q["date_raw"] and any(
        all(claim.get(k) == v for k, v in expected.items())
        for claim in (row.get("own_recorded_state_demands") or [])))
    own_pending = row.get("own_pending_bidding") or {}
    waiting = (not verified and after["date_raw"] == q["date_raw"] and
               row.get("own_bidding_records") == quote["bidding_records"] and
               own_pending.get("action_count") == 1 and own_pending.get("state_demands") == [{
                   "state_id": q["state_id"], "giver_index": q["loser_index"],
                   "beneficiary_index": q["played_index"], "cost": q["cost"]}])
    score = (row.get("own_score") or {}).get("recorded_score")
    stage = "committed" if verified else "pending_round" if waiting else "unknown"
    return {"request_id": request_id, "receipt": receipt, "stage": stage,
            "submission_verified": verified, "score_debit_verified": verified and score == q["score"] - q["cost"],
            "territory_allocated": None, "after": after}


def _contested_record(row, actor, giver, state_id):
    options = [bid for bid in (row.get("own_recorded_state_demands") or []) if
               (bid["state_id"], bid["giver"], bid["beneficiary"], bid["native_status"]) ==
               (state_id, giver, actor, 3)]
    if len(options) != 1:
        raise ValueError("No unique owned contested state demand recorded")
    return options[0]


def _forfeit_identity(date, actor, conference, loser, state_id):
    return {"date_raw": date, "played_index": actor, "conference_id": conference["id"],
            "conference_type": conference["type"], "loser_index": loser, "state_id": state_id}


def quote_forfeit(game, country, giver, state_id, directory, save_dir):
    """Identify one currently contested demand using the game's own Forfeit list."""
    if not isinstance(giver, str) or not TAG.fullmatch(giver) or country == giver:
        raise ValueError("An opponent's country tag is required")
    snapshot = capture_conferences(game, country, directory, save_dir)
    row = _active_winner(snapshot, giver)
    date = snapshot["date_raw"]
    saved = _contested_record(row, country, giver, state_id)
    actor = _state_for_quote(game, country, date, "actor")
    if actor["country_index"] != actor["played_index"]:
        raise ValueError("Only the currently controlled winner can review this demand")
    loser = _state_for_quote(game, giver, date, "giver")["country_index"]
    witness = _forfeit_identity(date, actor["played_index"], row["id"], loser, state_id)
    wire = _wire_state(date, actor["played_index"], row["id"], loser, state_id)
    native = game.call(FORFEIT_OPERATION, "probe_forfeit_state " + wire,
                       request_id="peace-contested-" + uuid.uuid4().hex[:20])
    if (any(native.get(k) != v for k, v in witness.items()) or native.get("native_before_status") != 3
            or native.get("native_after_status") != 3 or native.get("called") is not False):
        raise RuntimeError("Native Forfeit candidate differs from the saved contested demand")
    return {"schema": FORFEIT_QUOTE, "pid": game.pid, "creation_time": game.creation_time,
            "country": country, "giver": giver, "conference": row["id"],
            "bidding_records": row["own_bidding_records"], "bidding_record": saved["bidding_record"],
            "receipt": native}


def submit_forfeit_quote(game, quote, directory, save_dir, *, request_id):
    """Forfeit the exact owned contested entry; verify with a new normal save."""
    if (quote.get("schema") != FORFEIT_QUOTE or (quote.get("pid"), quote.get("creation_time")) !=
            (game.pid, game.creation_time)):
        raise ValueError("Forfeit quote belongs to another game session")
    q = quote["receipt"]
    country, giver, ident = quote["country"], quote["giver"], quote["conference"]
    witness = _forfeit_identity(q["date_raw"], q["played_index"], ident, q["loser_index"], q["state_id"])
    if (any(q.get(k) != v for k, v in witness.items()) or q.get("kind") != "peace_forfeit_state"
            or q.get("native_before_status") != 3 or q.get("native_after_status") != 3
            or q.get("called") is not False):
        raise ValueError("Expected a saved, not-yet-acted-on contested demand")
    wire = _wire_state(q["date_raw"], q["played_index"], ident, q["loser_index"], q["state_id"])
    payload = "forfeit_state " + wire
    if not acknowledged_submission(game, FORFEIT_OPERATION, payload, request_id, "Forfeit"):
        current = capture_conferences(game, country, directory, save_dir)
        row = _active_winner(current, giver)
        recorded = _contested_record(row, country, giver, q["state_id"])
        if (current["date_raw"] != q["date_raw"] or row["id"] != ident
                or row["own_bidding_records"] != quote["bidding_records"]
                or recorded["bidding_record"] != quote["bidding_record"]):
            raise ValueError("Contested bidding record changed; review it again")
    receipt = game.call(FORFEIT_OPERATION, payload, request_id=request_id, allow_pending_replay=False)
    if (any(receipt.get(k) != v for k, v in witness.items()) or receipt.get("called") is not True
            or receipt.get("posted") is not False or receipt.get("native_after_status") != 4):
        raise RuntimeError("Forfeit call has no verified engine-side transition")
    after = capture_conferences(game, country, directory, save_dir)
    row = next((entry for entry in after["conferences"] if entry["id"] == ident), {})
    expected = {"bidding_record": quote["bidding_record"], "state_id": q["state_id"],
                "giver": giver, "beneficiary": country, "native_status": 4}
    verified = (after["date_raw"] == q["date_raw"] and any(
        all(bid.get(k) == v for k, v in expected.items())
        for bid in (row.get("own_recorded_state_demands") or [])))
    return {"request_id": request_id, "receipt": receipt, "forfeit_verified": verified, "after": after}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--country", required=True)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--save", type=Path, help="read an explicit normal text save")
    source.add_argument("--pid", type=int, help="capture a normal save in a paused game")
    parser.add_argument("--expected-date", help="expected text save date (for --save)")
    parser.add_argument("--save-dir", type=Path)
    parser.add_argument("--journal", type=Path)
    bid = parser.add_mutually_exclusive_group()
    bid.add_argument("--quote-state", type=int, help="experimentally price one state without posting")
    bid.add_argument("--submit-quote", type=Path, help="submit an explicit experimental quote")
    bid.add_argument("--quote-forfeit", type=int, help="identify one owned contested state demand")
    bid.add_argument("--submit-forfeit", type=Path, help="forfeit an explicit contested-demand quote")
    parser.add_argument("--giver", help="losing country for --quote-state or --quote-forfeit")
    parser.add_argument("--request-id", help="stable ID for a submission")
    args = parser.parse_args()
    if args.save is not None:
        if any(value is not None for value in (args.quote_state, args.submit_quote,
                                                args.quote_forfeit, args.submit_forfeit)):
            parser.error("pricing, submitting and forfeiting need --pid")
        result = read_conferences(args.save, args.country, expected_date=args.expected_date)
    else:
        if args.journal is None or args.save_dir is None:
            parser.error("--pid requires --journal and --save-dir")
        from native_game import NativeGame
        game = NativeGame(args.pid, args.journal / "requests")
        directory = args.journal / "snapshot_save"
        if args.quote_state is not None or args.quote_forfeit is not None:
            if not args.giver:
                parser.error("a quote requires --giver")
            quote_fn, state_id = ((quote_forfeit, args.quote_forfeit) if args.quote_forfeit is not None
                                  else (quote_state, args.quote_state))
            result = quote_fn(game, args.country, args.giver, state_id, directory, args.save_dir)
        elif args.submit_quote is not None or args.submit_forfeit is not None:
            if not args.request_id:
                parser.error("a submission requires --request-id")
            submit_fn, path = ((submit_forfeit_quote, args.submit_forfeit) if args.submit_forfeit is not None
                               else (submit_state_quote, args.submit_quote))
            quote = json.loads(path.read_text(encoding="utf-8-sig"))
            if quote["country"] != args.country:
                parser.error("--country differs from the sealed quote")
            result = submit_fn(game, quote, directory, args.save_dir, request_id=args.request_id)
        else:
            result = capture_conferences(game, args.country, directory, args.save_dir)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
