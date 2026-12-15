"""Quote and verify the normal release of an annexed country without switching player."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import uuid

from native_capture import _save_date, read_world
from native_checkpoint import save_checkpoint
from native_game import NativeGame, acknowledged_submission
from parse_save import load_save

OPERATION = "native_occupation_policy_exp_v5"
SCHEMA = "iron.independent-release-quote.v1"
OPTIONS_OPERATION = "native_occupation_policy_exp_v7"
OPTIONS_SCHEMA = "iron.country-release-options-quote.v1"
TAG = re.compile(r"[A-Z][A-Z0-9]{2}")


def _identities(game, actor, target, request):
    if not TAG.fullmatch(actor) or not TAG.fullmatch(target) or actor == target:
        raise ValueError("A different country tag is required")
    controls = {tag: game.country_status(tag, request_id=f"{request}.{tag}")["state"]
                for tag in (actor, target)}
    active, other = controls[actor], controls[target]
    if (active["paused"] is not True or active["played_index"] != active["country_index"]
            or other["paused"] is not True or other["played_index"] != active["played_index"]
            or active["date_raw"] != other["date_raw"] or active["country_index"] == other["country_index"]):
        raise RuntimeError("Independent release requires the same paused acting government and target")
    return controls


def _wire(receipt, *, options=False):
    values = tuple(receipt[k] for k in ("date_raw", "played_index", "released_index"))
    if any(type(value) is not int or value <= 0 for value in values) or values[1] == values[2]:
        raise ValueError("Invalid release identities")
    if options:
        if any(type(receipt.get(key)) is not bool for key in ("puppet", "retain_cores")):
            raise ValueError("The release mode and retain cores choice must be boolean")
        return " ".join(map(str, (*values, int(receipt["puppet"]), int(receipt["retain_cores"]))))
    return " ".join(map(str, (*values, 0)))


def _states(value, *, allow_empty=False):
    if (not isinstance(value, list) or not (0 if allow_empty else 1) <= len(value) <= 64
            or any(type(s) is not int or s <= 0 for s in value)
            or sorted(set(value)) != value):
        raise ValueError("Release needs an exact, sorted state list")
    return value


def _release_states(receipt, *, options):
    transferred = _states(receipt["state_ids"])
    kept = _states(receipt.get("retained_state_ids"), allow_empty=True) if options else []
    if (len(transferred) + len(kept) > 64 or set(transferred).intersection(kept)
            or (kept and receipt.get("retain_cores") is not True)):
        raise ValueError("Released and retained state lists must be disjoint and agree with the core option")
    return transferred, kept


def _snapshot(game, actor, target, ids, directory, save_dir):
    request = "release-" + uuid.uuid4().hex[:20]
    controls = _identities(game, actor, target, request + ".before")
    native = read_world(game, game.status(request_id=request + ".world"), controls)
    state = controls[actor]
    checkpoint = save_checkpoint(game, Path(directory) / request, save_dir, _save_date(state))
    if _identities(game, actor, target, request + ".after") != controls:
        raise RuntimeError("Release checkpoint does not match the original governments")
    data = load_save(checkpoint["path"], (target,), country_systems=True)
    if data.get("date") != _save_date(state):
        raise RuntimeError("Release checkpoint has a different date")
    if data.get("public_subjects") is None:
        raise RuntimeError("Release checkpoint does not resolve the target's subject relationships")
    return {"date_raw": state["date_raw"], "played_index": state["played_index"],
            "released_index": controls[target]["country_index"], "source": checkpoint["path"],
            "target_owned_states": sorted(int(k) for k, v in native["states"].items() if v["owner"] == target),
            "target_overlords": sorted(r["overlord"] for r in data["public_subjects"] if r["subject"] == target),
            "state_ownership": {str(s): native["states"].get(str(s)) for s in ids},
            "saved_ownership": {str(s): data.get("states", {}).get(str(s), {}).get("owner") for s in ids}}


def _snapshot_options(game, actor, target, ids, directory, save_dir):
    data = _snapshot(game, actor, target, ids, directory, save_dir)
    keys = ("date_raw", "played_index", "released_index")
    wire = " ".join(str(data[key]) for key in keys)
    relation = game.call(OPTIONS_OPERATION, "read_release_overlord " + wire,
                         request_id="release-relation-" + uuid.uuid4().hex[:20])
    if (any(relation.get(key) != data[key] for key in keys)
            or type(relation.get("overlord_index")) is not int):
        raise RuntimeError("Release relationship observation does not match the governments and date")
    return {**data, "native_overlord_index": relation["overlord_index"]}


def _require_before(snapshot, receipt, actor, *, kept=(), options=False):
    if any(snapshot[k] != receipt[k] for k in ("date_raw", "played_index", "released_index")):
        raise ValueError("The release no longer matches these governments or date")
    keys = [str(s) for s in (*receipt["state_ids"], *kept)]
    if (snapshot["target_owned_states"] or snapshot["target_overlords"]
            or (options and snapshot.get("native_overlord_index") != 0)
            or any(snapshot["state_ownership"][key] != {"owner": actor, "controller": actor}
                   or snapshot["saved_ownership"][key] != actor for key in keys)):
        raise ValueError("Release no longer matches the witnessed territory and control")


def quote_release(game, actor, target, directory, save_dir, *, puppet=False, retain_cores=False,
                  release_options=False):
    if type(puppet) is not bool or type(retain_cores) is not bool:
        raise ValueError("The release mode and retain cores choice must be boolean")
    options = release_options or puppet or retain_cores
    request = "release-price-" + uuid.uuid4().hex[:20]
    controls = _identities(game, actor, target, request)
    expected = {"date_raw": controls[actor]["date_raw"], "played_index": controls[actor]["country_index"],
                "released_index": controls[target]["country_index"]}
    if options:
        expected.update(puppet=puppet, retain_cores=retain_cores)
    operation, verb = ((OPTIONS_OPERATION, "quote_release_options") if options else (OPERATION, "quote_release"))
    receipt = game.call(operation, verb + " " + _wire(expected, options=options), request_id=request + ".quote")
    if (receipt.get("kind") != ("country_release" if options else "independent_release")
            or receipt.get("retain_cores") is not retain_cores
            or (options and receipt.get("puppet") is not puppet)
            or any(receipt.get(k) != v for k, v in expected.items()) or receipt.get("posted") is not False):
        raise RuntimeError("Native release proposal does not match the selected governments or options")
    ids, kept = _release_states(receipt, options=options)
    snapshot = (_snapshot_options if options else _snapshot)(game, actor, target, ids + kept, directory, save_dir)
    _require_before(snapshot, receipt, actor, kept=kept, options=options)
    return {"schema": OPTIONS_SCHEMA if options else SCHEMA, "pid": game.pid, "creation_time": game.creation_time,
            "actor": actor, "target": target, "before": snapshot, "receipt": receipt}


def submit_release(game, quote, directory, save_dir, *, request_id):
    options = quote.get("schema") == OPTIONS_SCHEMA
    if (quote.get("schema") not in (SCHEMA, OPTIONS_SCHEMA) or (quote.get("pid"), quote.get("creation_time")) !=
            (game.pid, game.creation_time)):
        raise ValueError("Release quote belongs to another game session")
    actor, target, q = quote["actor"], quote["target"], quote["receipt"]
    ids, kept = _release_states(q, options=options)
    if (q.get("kind") != ("country_release" if options else "independent_release")
            or (not options and q.get("retain_cores") is not False)
            or q.get("posted") is not False or q.get("can_execute") is not True):
        raise ValueError("A non-posted executable release quote is required")
    operation, verb = (OPTIONS_OPERATION, "release_options") if options else (OPERATION, "release")
    payload = " ".join((verb, _wire(q, options=options), *map(str, (len(ids), *ids))))
    if options:
        payload += " " + " ".join(map(str, (len(kept), *kept)))
    snapshot = _snapshot_options if options else _snapshot
    if not acknowledged_submission(game, operation, payload, request_id, "country release"):
        current = snapshot(game, actor, target, ids + kept, directory, save_dir)
        _require_before(current, q, actor, kept=kept, options=options)
    receipt = game.call(operation, payload, request_id=request_id, allow_pending_replay=False)
    bound = ("kind", "date_raw", "played_index", "released_index", "retain_cores", "state_ids")
    if options:
        bound += ("puppet", "retained_state_ids")
    if any(receipt.get(k) != q[k] for k in bound):
        raise RuntimeError("Release receipt differs from the confirmed territory or options")
    if receipt.get("posted") is not True or receipt.get("queue_accepted") is not True:
        return {"request_id": request_id, "receipt": receipt, "territory_verified": False}
    after = snapshot(game, actor, target, ids + kept, directory, save_dir)
    landed = {**dict.fromkeys(ids, target), **dict.fromkeys(kept, actor)}
    verified = (all(after[k] == q[k] for k in ("date_raw", "played_index", "released_index"))
                and after["target_owned_states"] == ids and all(
                    after["state_ownership"][str(s)] == {"owner": tag, "controller": tag}
                    and after["saved_ownership"][str(s)] == tag for s, tag in landed.items()))
    result = {"request_id": request_id, "receipt": receipt, "after": after, "territory_verified": verified}
    if not options:
        return {**result, "independent_status_verified": verified and not after["target_overlords"]}
    master_index = q["played_index"] if q["puppet"] else 0
    master_tags = [actor] if q["puppet"] else []
    return {**result, "relationship_verified": verified and after.get("native_overlord_index") == master_index
            and after["target_overlords"] == master_tags}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--journal", type=Path, required=True)
    parser.add_argument("--save-dir", type=Path, required=True)
    parser.add_argument("--actor", required=True)
    parser.add_argument("--target", required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--quote", action="store_true")
    mode.add_argument("--submit", type=Path, metavar="QUOTE_FILE")
    parser.add_argument("--request-id")
    parser.add_argument("--puppet", action="store_true", help="Release as a subject of the actor (v7)")
    parser.add_argument("--retain-cores", action="store_true", help="Keep the actor's cores (v7)")
    args = parser.parse_args()
    game = NativeGame(args.pid, args.journal / "requests")
    directory = args.journal / "snapshot_save"
    if args.quote:
        result = quote_release(game, args.actor, args.target, directory, args.save_dir,
                               puppet=args.puppet, retain_cores=args.retain_cores)
    else:
        if args.puppet or args.retain_cores:
            parser.error("Release options belong in the quote, not the submit command")
        if not args.request_id:
            parser.error("--submit requires --request-id")
        quote = json.loads(args.submit.read_text(encoding="utf-8-sig"))
        if (quote["actor"], quote["target"]) != (args.actor, args.target):
            parser.error("--actor and --target must agree with the confirmed quote")
        result = submit_release(game, quote, directory, args.save_dir, request_id=args.request_id)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
