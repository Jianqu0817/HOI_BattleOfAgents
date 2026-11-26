"""Select an owned division template for garrisons in a paused private game."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import uuid

from country_systems import occupation_state_rows
from native_game import NativeGame, acknowledged_submission
from native_occupation_policy import occupation_save

OPERATION = "native_occupation_policy_exp_v4"
SCHEMA = "iron.garrison-template-quote.v1"


def _handle(value, *, allow_clear=True):
    if value is None and allow_clear:
        return 0, 0
    if (not isinstance(value, dict) or set(value) != {"type", "id"} or type(value["type"]) is not int
            or value["type"] != 52 or type(value["id"]) is not int or not 0 < value["id"] <= 0xFFFFFFFF):
        raise ValueError("Expected a full type-52 division template handle")
    return value["type"], value["id"]


def _scope(snapshot):
    values = tuple(snapshot[key] for key in ("date_raw", "played_index", "occupied_index", "state_id"))
    date, actor, target, state = values
    if (any(type(value) is not int for value in values) or date <= 0 or actor <= 0 or target < 0
            or actor == target or state < 0 or (state and not target)):
        raise ValueError("Expected a valid paused garrison scope")
    return " ".join(map(str, values))


def _match(receipt, snapshot):
    keys = ("date_raw", "played_index", "occupied_index", "state_id", "current_template")
    return receipt.get("kind") == "garrison_template" and all(k in receipt and receipt[k] == snapshot[k] for k in keys)


def _witness(game, actor, target, state_id, directory, save_dir):
    current, occupied_index, path, occupation = occupation_save(game, actor, target, directory, save_dir)
    primary = occupation.get("division_template_id")
    template = primary
    parents, state_ids = [], []
    if target is not None:
        record = occupation.get("occupation", {}).get(target)
        rows = occupation_state_rows(record) if isinstance(record, dict) else None
        if not rows:
            raise ValueError("Target has no current occupied states")
        state_ids = [row["state_id"] for row in rows]
        parents.append(primary)
        template = record.get("division_template_id")
        if state_id:
            if state_id not in state_ids:
                raise ValueError("State is not an active member of this occupation")
            parents.append(template)
            template = record.get("garrison_template_by_state", {}).get(str(state_id))
    for handle in [template, *parents]:
        _handle(handle)
    return {"date_raw": current["date_raw"], "played_index": current["played_index"],
            "occupied_index": occupied_index, "state_id": state_id, "state_ids": state_ids,
            "current_template": template, "parent_templates": parents, "source": path}


def quote_template(game, actor, template, directory, save_dir, *, target=None, state_id=0):
    if type(state_id) is not int or state_id < 0 or (state_id and not target):
        raise ValueError("A state requires its occupied country")
    kind, ident = _handle(template, allow_clear=target is not None)
    before = _witness(game, actor, target, state_id, directory, save_dir)
    if template == before["current_template"]:
        raise ValueError("This template is already selected for that scope")
    receipt = game.call(OPERATION, f"quote_template {_scope(before)} {kind} {ident}",
                        request_id="garrison-template-quote-" + uuid.uuid4().hex[:20])
    if (not _match(receipt, before) or receipt.get("template") != template
            or receipt.get("posted") is not False):
        raise RuntimeError("Normal template quote differs from the saved garrison scope")
    return {"schema": SCHEMA, "pid": game.pid, "creation_time": game.creation_time,
            "actor": actor, "target": target, "before": before, "receipt": receipt}


def submit_template(game, quote, directory, save_dir, *, request_id):
    if (quote.get("schema") != SCHEMA or (quote.get("pid"), quote.get("creation_time")) !=
            (game.pid, game.creation_time)):
        raise ValueError("Garrison template quote belongs to another game")
    before, q = quote["before"], quote["receipt"]
    actor, target = quote["actor"], quote["target"]
    state_id = before["state_id"]
    kind, ident = _handle(q["template"], allow_clear=target is not None)
    old_kind, old_ident = _handle(before["current_template"])
    if (not _match(q, before) or q["template"] == before["current_template"]
            or q.get("can_execute") is not True or q.get("posted") is not False):
        raise ValueError("An executable matching template quote is required")
    wire = _scope(before)
    payload = f"set_template {wire} {kind} {ident} {old_kind} {old_ident}"
    if not acknowledged_submission(game, OPERATION, payload, request_id, "garrison template"):
        fresh = _witness(game, actor, target, state_id, directory, save_dir)
        if any(fresh[k] != before[k] for k in before if k != "source"):
            raise ValueError("Saved garrison scope or template changed after quote")
    receipt = game.call(OPERATION, payload, request_id=request_id, allow_pending_replay=False)
    if not _match(receipt, before) or receipt.get("template") != q["template"]:
        raise RuntimeError("Template receipt differs from the confirmed scope")
    if receipt.get("posted") is not True or receipt.get("queue_accepted") is not True:
        return {"request_id": request_id, "receipt": receipt, "effect_verified": False}
    after = _witness(game, actor, target, state_id, directory, save_dir)
    native_after = game.call(OPERATION, "read_template " + wire,
                             request_id="garrison-template-effect-" + uuid.uuid4().hex[:20])
    verified = (after["current_template"] == q["template"] and _match(native_after, after)
                and all(after[k] == before[k] for k in before if k not in ("source", "current_template")))
    return {"request_id": request_id, "receipt": receipt, "after": after,
            "native_after": native_after, "effect_verified": verified}


def _parse_handle_text(text):
    kind, sep, ident = text.partition(":")
    if text == "clear":
        return None
    if not sep or not kind.isascii() or not kind.isdigit() or not ident.isascii() or not ident.isdigit():
        raise argparse.ArgumentTypeError("Use the full TYPE:ID handle or 'clear'")
    return {"type": int(kind), "id": int(ident)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--journal", type=Path, required=True)
    parser.add_argument("--save-dir", type=Path, required=True)
    parser.add_argument("--actor", required=True)
    parser.add_argument("--target", help="occupied country for an override")
    parser.add_argument("--state-id", type=int, default=0, help="optional state from the occupied country")
    cmd = parser.add_mutually_exclusive_group(required=True)
    cmd.add_argument("--quote", metavar="TYPE:ID")
    cmd.add_argument("--submit", type=Path, metavar="QUOTE_FILE")
    parser.add_argument("--request-id")
    args = parser.parse_args()
    game = NativeGame(args.pid, args.journal / "requests")
    directory = args.journal / "snapshot_save"
    if args.quote is not None:
        result = quote_template(game, args.actor, _parse_handle_text(args.quote), directory, args.save_dir,
                                target=args.target, state_id=args.state_id)
    else:
        if not args.request_id:
            parser.error("--submit requires --request-id")
        quote = json.loads(args.submit.read_text(encoding="utf-8-sig"))
        if (quote["actor"], quote["target"], quote["before"]["state_id"]) != (args.actor, args.target, args.state_id):
            parser.error("--actor, --target and --state-id must match the sealed quote")
        result = submit_template(game, quote, directory, args.save_dir, request_id=args.request_id)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
