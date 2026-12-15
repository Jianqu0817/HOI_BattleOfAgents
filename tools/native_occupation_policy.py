"""Quote and change one currently occupied country's law in a paused private game."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import uuid

from country_systems import occupation_state_rows
from native_capture import _save_date
from native_checkpoint import save_checkpoint
from native_game import NativeGame, acknowledged_submission
from parse_save import load_save

OPERATION = "native_occupation_policy_exp_v1"
STATE_OPERATION = "native_occupation_policy_exp_v3"
SCHEMA = "iron.occupation-policy-quote.v1"
PRIORITY_OPERATION = "native_occupation_policy_exp_v2"
PRIORITY_SCHEMA = "iron.garrison-priority-quote.v1"
TAG = re.compile(r"[A-Z][A-Z0-9]{2}")
LAW = re.compile(r"[A-Za-z_0-9]{1,64}")


def _state_identities(game, country, target, prefix):
    if not TAG.fullmatch(country) or not TAG.fullmatch(target) or country == target:
        raise ValueError("A different occupied country tag is required")
    owner = game.country_status(country, request_id=prefix + ".owner")["state"]
    controlled = game.country_status(target, request_id=prefix + ".target")["state"]
    if (owner["paused"] is not True or owner["country_index"] != owner["played_index"]
            or controlled["paused"] is not True or controlled["played_index"] != owner["played_index"]
            or controlled["date_raw"] != owner["date_raw"]):
        raise RuntimeError("Only the paused, currently controlled government can set an occupation policy")
    return owner, controlled["country_index"]


def occupation_save(game, country, target, directory, save_dir):
    """Freeze the current government and only parse its occupation records."""
    prefix = "occupation-" + uuid.uuid4().hex[:20]
    if not isinstance(country, str) or not TAG.fullmatch(country):
        raise ValueError("Expected a currently controlled country")
    def identities(stage):
        if target is not None:
            return _state_identities(game, country, target, f"{prefix}.{stage}")
        observer = game.country_status(country, request_id=f"{prefix}.{stage}")["state"]
        if observer["paused"] is not True or observer["country_index"] != observer["played_index"]:
            raise RuntimeError("Occupation requires the paused current government")
        return observer, 0
    state, target_index = identities("before")
    checkpoint = save_checkpoint(game, Path(directory) / prefix, save_dir, _save_date(state))
    if identities("after") != (state, target_index):
        raise RuntimeError("Occupation save does not match the same paused governments")
    data = load_save(checkpoint["path"], (country,))
    if data.get("date") != _save_date(state) or country not in data.get("countries", {}):
        raise RuntimeError("Occupation save date or acting government differs")
    occupation = data["countries"][country].get("occupation_status", {})
    return state, target_index, checkpoint["path"], occupation


def _witness(game, country, target, directory, save_dir, *, state_id=None):
    state, target_index, path, occupation = occupation_save(game, country, target, directory, save_dir)
    record = occupation.get("occupation", {}).get(target)
    rows = occupation_state_rows(record) if isinstance(record, dict) else None
    if not rows:
        raise ValueError("Current save does not show this country's active occupation")
    current = record.get("occupation_law")
    scope = {}
    if state_id is not None:
        selected = next((row for row in rows if row["state_id"] == state_id), None)
        if selected is None:
            raise ValueError("State is absent from this country's active occupation")
        scope = {"state_id": state_id, "country_explicit_law": current}
        current = selected["recorded_law"]
    if current is not None and (not isinstance(current, str) or not LAW.fullmatch(current)):
        raise ValueError("Saved occupation law is ambiguous")
    return {"date_raw": state["date_raw"], "played_index": state["played_index"],
            "occupied_index": target_index, "current_explicit_law": current,
            "state_ids": [row["state_id"] for row in rows], "source": path, **scope}


def _wire(identity):
    values = tuple(identity[k] for k in ("date_raw", "played_index", "occupied_index"))
    if any(type(value) is not int or value <= 0 for value in values) or values[1] == values[2]:
        raise ValueError("Malformed occupation identity")
    if "state_id" in identity:
        state = identity["state_id"]
        if type(state) is not int or state <= 0 or state not in identity["state_ids"]:
            raise ValueError("Malformed occupation state identity")
        values += (state,)
    return " ".join(map(str, values))


def _matches(native, observed):
    scope = "occupied_state_override" if "state_id" in observed else "occupied_country_law"
    return (native.get("kind") == scope and native.get("state_id") == observed.get("state_id") and
            all(k in native and native[k] == observed[k] for k in
                ("date_raw", "played_index", "occupied_index", "current_explicit_law")) and
            native.get("active_states") == len(observed["state_ids"]))


def _law_token(law, *, can_clear):
    if law is None and can_clear:
        return "-"
    if not isinstance(law, str) or not LAW.fullmatch(law):
        raise ValueError("Expected a single game occupation-law key")
    return law


def quote_policy(game, country, target, law, directory, save_dir, *, state_id=None):
    if state_id is not None and (type(state_id) is not int or state_id <= 0):
        raise ValueError("Expected a positive occupied state ID")
    token = _law_token(law, can_clear=state_id is not None)
    first = _witness(game, country, target, directory, save_dir, state_id=state_id)
    if first["current_explicit_law"] == law:
        raise ValueError("This occupation policy is already assigned")
    op, verb = (STATE_OPERATION, "quote_state") if state_id is not None else (OPERATION, "quote")
    receipt = game.call(op, f"{verb} {_wire(first)} {token}",
                        request_id="occupation-quote-" + uuid.uuid4().hex[:20])
    if not _matches(receipt, first) or receipt.get("law") != law or receipt.get("posted") is not False:
        raise RuntimeError("The normal command quote does not match this saved occupation")
    return {"schema": SCHEMA, "pid": game.pid, "creation_time": game.creation_time,
            "actor": country, "target": target, "before": first, "receipt": receipt}


def submit_policy(game, quote, directory, save_dir, *, request_id):
    """Submit once, then prove the country-level law by native query and normal save."""
    if (quote.get("schema") != SCHEMA or (quote.get("pid"), quote.get("creation_time")) !=
            (game.pid, game.creation_time)):
        raise ValueError("Occupation quote belongs to another session")
    before, q = quote["before"], quote["receipt"]
    actor, target, law = quote["actor"], quote["target"], q["law"]
    current, state_id = before["current_explicit_law"], before.get("state_id")
    token = _law_token(law, can_clear=state_id is not None)
    expected = _law_token(current, can_clear=True)
    if law == current or not _matches(q, before) or q.get("posted") is not False or q.get("can_execute") is not True:
        raise ValueError("An executable matching occupation quote is required")
    wire = _wire(before)
    op, write, read = ((STATE_OPERATION, "set_state", "read_state") if state_id is not None
                       else (OPERATION, "set", "read"))
    payload = f"{write} {wire} {token} {expected}"
    if not acknowledged_submission(game, op, payload, request_id, "occupation"):
        fresh = _witness(game, actor, target, directory, save_dir, state_id=state_id)
        if any(fresh[k] != before[k] for k in before if k != "source"):
            raise ValueError("Saved occupation changed since the quote")
    receipt = game.call(op, payload, request_id=request_id, allow_pending_replay=False)
    if not _matches(receipt, before) or receipt.get("law") != law:
        raise RuntimeError("Occupation receipt differs from the confirmed law or governments")
    if receipt.get("posted") is not True or receipt.get("queue_accepted") is not True:
        return {"request_id": request_id, "receipt": receipt, "effect_verified": False}
    after = _witness(game, actor, target, directory, save_dir, state_id=state_id)
    native_after = game.call(op, read + " " + wire,
                             request_id="occupation-effect-" + uuid.uuid4().hex[:20])
    verified = (after["current_explicit_law"] == law and _matches(native_after, after)
                and all(after[k] == before[k] for k in ("date_raw", "played_index", "occupied_index", "state_ids"))
                and after.get("country_explicit_law") == before.get("country_explicit_law"))
    return {"request_id": request_id, "receipt": receipt, "after": after,
            "native_after": native_after, "effect_verified": verified}


def _priority(n):
    return type(n) is int and 0 <= n <= 2


def _priority_witness(game, actor, directory, save_dir):
    before, _, path, occupation = occupation_save(game, actor, None, directory, save_dir)
    value = occupation.get("priority")
    if value is not None and not _priority(value):
        raise ValueError("Recorded garrison priority is ambiguous")
    return {"date_raw": before["date_raw"], "played_index": before["played_index"],
            "saved_priority": value, "source": path}


def _priority_wire(info):
    values = tuple(info[k] for k in ("date_raw", "played_index"))
    if any(type(value) is not int or value <= 0 for value in values):
        raise ValueError("Invalid garrison identity")
    return " ".join(map(str, values))


def _priority_match(receipt, before):
    return (receipt.get("kind") == "garrison_priority" and
            all(receipt.get(k) == before[k] for k in ("date_raw", "played_index")) and
            _priority(receipt.get("current_priority")) and
            (before["saved_priority"] is None or receipt["current_priority"] == before["saved_priority"]))


def quote_priority(game, actor, priority, directory, save_dir):
    if not _priority(priority):
        raise ValueError("Garrison priority must be 0, 1, or 2")
    before = _priority_witness(game, actor, directory, save_dir)
    receipt = game.call(PRIORITY_OPERATION, f"quote_priority {_priority_wire(before)} {priority}",
                        request_id="priority-quote-" + uuid.uuid4().hex[:20])
    if (not _priority_match(receipt, before) or receipt.get("priority") != priority
            or receipt.get("posted") is not False):
        raise RuntimeError("Priority quote differs from the native and saved garrison")
    return {"schema": PRIORITY_SCHEMA, "pid": game.pid, "creation_time": game.creation_time,
            "actor": actor, "before": before, "receipt": receipt}


def submit_priority(game, quote, directory, save_dir, *, request_id):
    if (quote.get("schema") != PRIORITY_SCHEMA or (quote.get("pid"), quote.get("creation_time")) !=
            (game.pid, game.creation_time)):
        raise ValueError("Garrison quote belongs to another session")
    before, q = quote["before"], quote["receipt"]
    wire = _priority_wire(before)
    proposed, old = q["priority"], q["current_priority"]
    if (not _priority(proposed) or proposed == old or not _priority_match(q, before)
            or q.get("can_execute") is not True or q.get("posted") is not False):
        raise ValueError("An executable matching garrison quote is required")
    payload = f"set_priority {wire} {proposed} {old}"
    actor = quote["actor"]
    if not acknowledged_submission(game, PRIORITY_OPERATION, payload, request_id, "garrison priority"):
        fresh = _priority_witness(game, actor, directory, save_dir)
        if any(fresh[k] != before[k] for k in ("date_raw", "played_index", "saved_priority")):
            raise ValueError("Recorded garrison priority or controller changed since the quote")
    receipt = game.call(PRIORITY_OPERATION, payload, request_id=request_id, allow_pending_replay=False)
    if (not _priority_match(receipt, before) or receipt.get("current_priority") != old
            or receipt.get("priority") != proposed):
        raise RuntimeError("Priority receipt differs from the confirmed action")
    if receipt.get("posted") is not True or receipt.get("queue_accepted") is not True:
        return {"request_id": request_id, "receipt": receipt, "effect_verified": False}
    after = _priority_witness(game, actor, directory, save_dir)
    live = game.call(PRIORITY_OPERATION, "read_priority " + wire,
                     request_id="priority-effect-" + uuid.uuid4().hex[:20])
    verified = (live["current_priority"] == proposed and _priority_match(live, after)
                and _priority_wire(after) == wire)
    return {"request_id": request_id, "receipt": receipt, "after": after, "native_after": live,
            "effect_verified": verified,
            "save_verification": (None if after["saved_priority"] is None
                                  else after["saved_priority"] == proposed)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--journal", type=Path, required=True)
    parser.add_argument("--save-dir", type=Path, required=True)
    parser.add_argument("--actor", required=True)
    parser.add_argument("--target", help="occupied country for the policy quote")
    parser.add_argument("--state-id", type=int, help="apply to one currently occupied state only")
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument("--quote", metavar="LAW", help="use 'clear' with --state-id to remove its override")
    actions.add_argument("--submit", type=Path, metavar="QUOTE_FILE")
    actions.add_argument("--quote-priority", type=int, choices=(0, 1, 2))
    actions.add_argument("--submit-priority", type=Path, metavar="QUOTE_FILE")
    parser.add_argument("--request-id", help="stable ID for the confirmed submission")
    args = parser.parse_args()
    game = NativeGame(args.pid, args.journal / "requests")
    directory = args.journal / "snapshot_save"
    if args.quote is not None:
        if args.target is None:
            parser.error("an occupation-law quote requires --target")
        law = None if args.quote == "clear" and args.state_id is not None else args.quote
        result = quote_policy(game, args.actor, args.target, law, directory, args.save_dir, state_id=args.state_id)
    elif args.quote_priority is not None:
        result = quote_priority(game, args.actor, args.quote_priority, directory, args.save_dir)
    else:
        if not args.request_id:
            parser.error("a submission requires --request-id")
        operation, path = ((submit_priority, args.submit_priority) if args.submit_priority is not None
                           else (submit_policy, args.submit))
        quote = json.loads(path.read_text(encoding="utf-8-sig"))
        if (quote["actor"] != args.actor or (operation is submit_policy and
                (quote["target"] != args.target or
                 (args.state_id is not None and quote["before"].get("state_id") != args.state_id)))):
            parser.error("--actor, --target and any --state-id must match the sealed quote")
        result = operation(game, quote, directory, args.save_dir, request_id=args.request_id)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
