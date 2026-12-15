"""Quote and apply the currently controlled subject's normal autonomy promotion."""
from __future__ import annotations

import argparse
from decimal import Decimal
import json
from pathlib import Path
import re
import uuid

from native_capture import _save_date
from native_checkpoint import save_checkpoint
from native_game import NativeGame, acknowledged_submission
from parse_save import load_save

OPERATION = "native_occupation_policy_exp_v6"
SCHEMA = "iron.autonomy-promotion-quote.v1"
TAG = re.compile(r"[A-Z][A-Z0-9]{2}")
LEVEL = re.compile(r"[a-z0-9_]{1,64}")
SCALE = 100_000
STATE_FIELDS = ("date_raw", "played_index", "overlord_index", "current_level", "next_level",
                "progress_raw", "political_power_raw")


def _fixed(value):
    if type(value) not in (int, float):
        raise ValueError("Expected a recorded autonomy or political balance")
    raw = Decimal(str(value)) * SCALE
    if not raw.is_finite() or raw != raw.to_integral_value():
        raise ValueError("Saved autonomy or political balance is not exact")
    return int(raw)


def _witness(game, subject, overlord, directory, save_dir):
    if not TAG.fullmatch(subject) or not TAG.fullmatch(overlord) or subject == overlord:
        raise ValueError("A different overlord tag is required")
    request = "autonomy-" + uuid.uuid4().hex[:20]
    def controls(stage):
        rows = {country: game.country_status(country, request_id=f"{request}.{stage}.{country}")["state"]
                for country in (subject, overlord)}
        actor, parent = rows[subject], rows[overlord]
        if (actor["paused"] is not True or parent["paused"] is not True
                or actor["country_index"] != actor["played_index"]
                or actor["played_index"] != parent["played_index"]
                or actor["date_raw"] != parent["date_raw"] or actor["country_index"] == parent["country_index"]):
            raise ValueError("Autonomy requires the currently controlled, paused subject")
        return rows
    before = controls("before")
    state = before[subject]
    ck = save_checkpoint(game, Path(directory) / request, save_dir, _save_date(state))
    if controls("after") != before:
        raise RuntimeError("Autonomy save no longer matches the paused governments")
    saved = load_save(ck["path"], (subject,), country_systems=True)
    links = saved.get("public_subjects")
    if saved.get("date") != _save_date(state) or links is None:
        raise RuntimeError("Autonomy needs a same-date saved relationship")
    row = saved.get("countries", {}).get(subject, {})
    record = row.get("diplomacy", {}).get("autonomy_state")
    link = [r for r in links if r["subject"] == subject and r["overlord"] == overlord]
    if len(link) != 1 or not isinstance(record, dict) or record.get("current_state") != link[0]["level"]:
        raise ValueError("The saved subject and overlord do not have the quoted autonomy relationship")
    return {"date_raw": state["date_raw"], "played_index": state["played_index"],
            "overlord_index": before[overlord]["country_index"], "current_level": record["current_state"],
            "next_level": record.get("next_state"), "progress_raw": _fixed(record.get("progress")),
            "political_power_raw": _fixed(row.get("politics", {}).get("political_power")),
            "source": ck["path"]}


def _wire(fields):
    values = tuple(fields[k] for k in STATE_FIELDS[:3])
    if any(type(v) is not int or v <= 0 for v in values) or values[1] == values[2]:
        raise ValueError("Invalid native subject identity")
    return " ".join(map(str, values))


def _same_state(receipt, snapshot):
    return (receipt.get("kind") == "autonomy_promote" and
            all(k in receipt and receipt[k] == snapshot[k] for k in STATE_FIELDS))


def quote_promotion(game, subject, overlord, directory, save_dir):
    before = _witness(game, subject, overlord, directory, save_dir)
    quote = game.call(OPERATION, "quote_promote " + _wire(before),
                      request_id="promote-quote-" + uuid.uuid4().hex[:20])
    if not _same_state(quote, before) or quote.get("posted") is not False:
        raise RuntimeError("Native promotion quote does not match the saved subject")
    return {"schema": SCHEMA, "pid": game.pid, "creation_time": game.creation_time,
            "subject": subject, "overlord": overlord, "before": before, "receipt": quote}


def submit_promotion(game, quote, directory, save_dir, *, request_id):
    if (quote.get("schema") != SCHEMA or (quote.get("pid"), quote.get("creation_time")) !=
            (game.pid, game.creation_time)):
        raise ValueError("Autonomy quote belongs to another session")
    q, before = quote["receipt"], quote["before"]
    subject, overlord = quote["subject"], quote["overlord"]
    level, next_level = q["current_level"], q["next_level"]
    pp, progress, cost = q["political_power_raw"], q["progress_raw"], q["cost_raw"]
    if (not all(isinstance(key, str) and LEVEL.fullmatch(key) for key in (level, next_level))
            or level == next_level or any(type(value) is not int for value in (pp, progress, cost))
            or not 0 <= cost <= pp or not _same_state(q, before)
            or q.get("can_execute") is not True or q.get("posted") is not False):
        raise ValueError("An affordable executable autonomy promotion quote is required")
    wire = _wire(before)
    payload = f"promote {wire} {level} {next_level} {progress} {pp} {cost}"
    if not acknowledged_submission(game, OPERATION, payload, request_id, "autonomy promotion"):
        current = _witness(game, subject, overlord, directory, save_dir)
        if not _same_state(q, current):
            raise ValueError("The subject level, progress or balance changed after quote")
    receipt = game.call(OPERATION, payload, request_id=request_id, allow_pending_replay=False)
    if not _same_state(receipt, before) or receipt.get("cost_raw") != cost:
        raise RuntimeError("Promotion receipt disagrees with the confirmed baseline and price")
    if receipt.get("posted") is not True or receipt.get("queue_accepted") is not True:
        return {"request_id": request_id, "receipt": receipt, "level_verified": False}
    after = _witness(game, subject, overlord, directory, save_dir)
    live = game.call(OPERATION, "read_autonomy " + wire,
                     request_id="promote-effect-" + uuid.uuid4().hex[:20])
    matched = _wire(after) == wire and _same_state(live, after)
    return {"request_id": request_id, "receipt": receipt, "after": after, "native_after": live,
            "level_verified": matched and after["current_level"] == next_level,
            "pp_cost_verified": matched and after["political_power_raw"] == pp - cost}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--journal", type=Path, required=True)
    parser.add_argument("--save-dir", type=Path, required=True)
    parser.add_argument("--subject", required=True)
    parser.add_argument("--overlord", required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--quote", action="store_true")
    mode.add_argument("--submit", type=Path, metavar="QUOTE_FILE")
    parser.add_argument("--request-id")
    args = parser.parse_args()
    game = NativeGame(args.pid, args.journal / "requests")
    directory = args.journal / "snapshot_save"
    if args.quote:
        result = quote_promotion(game, args.subject, args.overlord, directory, args.save_dir)
    else:
        if not args.request_id:
            parser.error("--submit requires --request-id")
        quote = json.loads(args.submit.read_text(encoding="utf-8-sig"))
        if (quote["subject"], quote["overlord"]) != (args.subject, args.overlord):
            parser.error("--subject and --overlord must match the sealed quote")
        result = submit_promotion(game, quote, directory, args.save_dir, request_id=args.request_id)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
