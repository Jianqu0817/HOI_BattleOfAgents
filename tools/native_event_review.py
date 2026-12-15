"""Explicit current-country event review; never advances the clock."""
from __future__ import annotations
import argparse
import copy
import json
import os
from pathlib import Path
import re
import sys
import uuid

import native_events as events

SCHEMA = "iron.native-event-review.v1"
OPERATION = "native_events_v5"
IDENTITY = ("pending_instance_id", "window_handle", "event_handle", "native_key", "country_index", "country", "origin_country_index")


def _write(path, value, *, exclusive=False):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    target = path if exclusive else path.with_suffix(path.suffix + ".tmp")
    with target.open("x" if exclusive else "w", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    if not exclusive:
        target.replace(path)


def _is_record(row):
    return (row.get("status") == "pending_record_without_registered_window"
            and row.get("window_handle") is None)


def _identity(row):
    identity = {key: row.get(key) for key in IDENTITY}
    if _is_record(row):
        identity.update(country=row.get("scope_country"), country_index=row.get("scope_country_index"),
                        scope_handle=row.get("scope_handle"), record_date_raw=row.get("record_date_raw"))
    return identity


def _record_guards(row):
    return {key: row[key] for key in ("scope_handle", "record_date_raw", "origin_country_index")}


def _select(game, row, option, **kwargs):
    if _is_record(row):
        return events.select_no_window_choice(game, row, option, **kwargs)
    return events.select_registered_choice(game, row, option, operation=OPERATION, **kwargs)


def _success(receipt):
    if not isinstance(receipt, dict) or receipt.get("ok") is not True:
        raise RuntimeError("native receipt rejected or unavailable")
    return receipt


def _eligible(receipt):
    _success(receipt)
    if receipt.get("eligible") is not True or receipt.get("can_execute") is not True:
        raise ValueError("choice requires both eligible=true and can_execute=true")


class EventReview:
    """One owner per journal. Inject observe for offline tests or campaign integration.

    observe(country) must independently return {date_raw, played_index, pending,
    resolved_windows}; default observation uses read_pending on the settled clock.
    """
    def __init__(self, game, *, observe=None, text_provider=None, record_scope=False):
        self.game = game
        self.observe = observe or self._observe
        self.text_provider = text_provider
        self.record_scope = record_scope

    def _observe(self, country):
        token = "event-read-" + uuid.uuid4().hex
        main = self.game.call("main_status", request_id=token + ".m")
        state = self.game.country_status(country, request_id=token + ".c")["state"]
        if state.get("paused") is not True or state.get("country_index") != state.get("played_index"):
            raise ValueError("review requires the paused, currently controlled country")
        result = events.read_pending(self.game, main, {country: state},
                                     include_record_scope=self.record_scope, include_display_text=True)
        result["played_index"] = state["played_index"]
        return result

    def _fresh(self, country, expected=None):
        result = self.observe(country)
        if not isinstance(result.get("pending"), list) or not isinstance(result.get("resolved_windows"), list):
            raise RuntimeError("independent pending-record observation unavailable")
        if type(result.get("date_raw")) is not int or type(result.get("played_index")) is not int:
            raise RuntimeError("observation lacks paused date/controller witness")
        if expected is not None:
            for key in ("date_raw", "played_index"):
                if result[key] != expected[key]:
                    raise ValueError("stale date or controller")
            if (self.game.pid, self.game.creation_time) != (expected["pid"], expected["creation_time"]):
                raise ValueError("original process lifetime changed")
        return result

    def _inspect(self, row, snapshot):
        witness = dict(date_raw=snapshot["date_raw"], played_index=snapshot["played_index"])
        guards = {**witness, "pending_instance_id": row["pending_instance_id"], "event_handle": row["event_handle"],
                  "native_event_key": row["native_key"], "scope_country_index": _identity(row)["country_index"]}
        record = _is_record(row)
        if record:
            if not self.record_scope:
                raise ValueError("no-window event review requires explicit record scope")
            receipt = _success(events.inspect_no_window_choices(self.game, row, **witness))
            guards.update(_record_guards(row), operation="inspect_record", registered_window=False)
        else:
            receipt = _success(events.inspect_registered_choices(self.game, row, operation=OPERATION, **witness))
            guards["registered"] = True
        if any(receipt.get(key) != value for key, value in guards.items()):
            raise ValueError("inspect identity differs from fresh event instance")
        options = receipt.get("options")
        if not isinstance(options, list) or [(r["index"], r["native_key"]) for r in options] != [(r["index"], r["native_key"]) for r in row["options"]]:
            raise ValueError("inspect option list differs from captured native options")
        if record:
            options = [{**new, "mode_gate_present": captured["mode_gate_present"],
                        "eligible": new.get("eligible") if (captured["mode_gate_present"] is False
                            and new.get("eligibility_available") is True) else None}
                       for new, captured in zip(options, row["options"])]
            return {**receipt, "options": options}
        return receipt

    def query(self, country):
        state = self._fresh(country)
        snapshot = {"schema": SCHEMA, "pid": self.game.pid, "creation_time": self.game.creation_time,
                    "country": country, "date_raw": state["date_raw"], "played_index": state["played_index"],
                    "coverage": "partial_registered_current_country", "all_country_queues": False,
                    "deadline": "unknown", "events": [], "resolved_windows": []}
        if self.record_scope:
            snapshot["coverage"] = "partial_registered_and_qualified_country_records"
        for row in state["pending"]:
            identity = _identity(row)
            if identity["country"] != country or identity["country_index"] != state["played_index"]:
                continue
            if not row.get("window_handle") and not (self.record_scope and _is_record(row)
                    and row.get("scope_choice_available") is True and isinstance(row.get("options"), list)):
                continue
            inspected = self._inspect(row, snapshot)
            item = copy.deepcopy(row)
            item.update(country=identity["country"], country_index=identity["country_index"])
            item["options"] = inspected["options"]
            item["inspect"] = inspected
            item["text"] = self.text_provider(item) if self.text_provider else {"status": "unavailable", "deadline": "unknown"}
            visible_text = {}
            if (item.get("localized_text_available") is True
                    and item.get("localization_source") == "native_visible_event_window"):
                visible_text.update(title=item["title"], description=item["description"])
            for option in row["options"]:
                label = option.get("display_text")
                key = option["native_key"]
                if isinstance(label, str) and sum(o["native_key"] == key for o in row["options"]) == 1:
                    visible_text[key] = label
            if visible_text:
                fields = dict(item["text"].get("fields", {}))
                for name, text in visible_text.items():
                    previous_key = fields.get(name, {}).get("key")
                    fields[name] = {"text": text, "status": "native_visible_event_window"}
                    if isinstance(previous_key, str):
                        fields[name]["key"] = previous_key
                item["text"] = {**item["text"], "status": "native_visible_event_window", "fields": fields}
            if isinstance(item.get("deadline"), dict):
                snapshot["deadline"] = "per_event"
                item["text"] = {**item["text"], "deadline": copy.deepcopy(item["deadline"])}
            snapshot["events"].append(item)
        snapshot["resolved_windows"] = [copy.deepcopy(row) for row in state["resolved_windows"]
            if row.get("country") == country and row.get("country_index") == state["played_index"]
            and row.get("window_handle")]
        snapshot["unhandled_pending_count"] = len(state["pending"]) - len(snapshot["events"])
        snapshot["unhandled_resolved_window_count"] = len(state["resolved_windows"]) - len(snapshot["resolved_windows"])
        snapshot["unhandled_count"] = snapshot["unhandled_pending_count"] + snapshot["unhandled_resolved_window_count"]
        return snapshot

    def choose(self, snapshot, pending_instance_id, option_index, option_key, *, request_id, journal, close=True):
        """Freeze a player choice, then select once. Existing journal must use continue_choice."""
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,48}", request_id):
            raise ValueError("request_id must be 1..48 safe characters")
        if snapshot.get("schema") != SCHEMA:
            raise ValueError("choice requires a review snapshot")
        rows = [r for r in snapshot["events"] if r.get("pending_instance_id") == pending_instance_id]
        if len(rows) != 1:
            raise ValueError("instance is absent or ambiguous")
        row = rows[0]
        if row.get("country") != snapshot["country"] or row.get("country_index") != snapshot["played_index"]:
            raise ValueError("foreign instance")
        options = [o for o in row["options"] if o.get("index") == option_index and o.get("native_key") == option_key]
        if len(options) != 1:
            raise ValueError("option identity is absent or ambiguous")
        option = options[0]
        if option.get("eligible") is not True or option.get("can_execute") is not True:
            raise ValueError("choice is not actually eligible")
        fresh = self._fresh(snapshot["country"], snapshot)
        matches = [r for r in fresh["pending"] if _identity(r) == _identity(row)]
        if len(matches) != 1:
            raise ValueError("stale event instance")
        events.require_before_window_cutoff(matches[0], snapshot["date_raw"])
        inspect = self._inspect(matches[0], snapshot)
        if inspect["options"] != row["options"]:
            raise ValueError("stale option list; query again")
        transaction = {"schema": SCHEMA, "request_id": request_id,
                       "snapshot": {k: snapshot[k] for k in ("pid", "creation_time", "country", "date_raw", "played_index")},
                       "event": row, "option": option, "close": close, "mutations": {}}
        _write(journal, transaction, exclusive=True)
        probe_args = dict(date_raw=snapshot["date_raw"], played_index=snapshot["played_index"],
                          request_id=request_id + ".probe")
        if _is_record(row):
            probe = events.probe_no_window_choice(self.game, row, option, **probe_args)
            expected = {"operation": "probe_record", "choice_allowed": True, "posted": False,
                        "pending_instance_id": row["pending_instance_id"], "scope_handle": row["scope_handle"],
                        "scope_country_index": row["country_index"], "native_event_key": row["native_key"],
                        "option_index": option["index"], "option_native_key": option["native_key"]}
            if any(probe.get(key) != value for key, value in expected.items()):
                raise ValueError("no-window probe identity or normal qualification differs")
        else:
            probe = events.probe_registered_choice(self.game, row, option, operation=OPERATION, **probe_args)
        _eligible(probe)
        transaction["probe"] = probe
        _write(journal, transaction)
        return self._continue(transaction, journal, allow_select=True)

    def close_resolved(self, snapshot, pending_instance_id, *, request_id, journal):
        """Explicit cleanup of an already-resolved window, without claiming a selection."""
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,48}", request_id):
            raise ValueError("request_id must be 1..48 safe characters")
        if snapshot.get("schema") != SCHEMA:
            raise ValueError("close requires a review snapshot")
        rows = [row for row in snapshot.get("resolved_windows", [])
                if row.get("pending_instance_id") == pending_instance_id]
        if len(rows) != 1:
            raise ValueError("resolved instance is absent or ambiguous")
        row = rows[0]
        if row.get("country") != snapshot["country"] or row.get("country_index") != snapshot["played_index"]:
            raise ValueError("foreign resolved instance")
        fresh = self._fresh(snapshot["country"], snapshot)
        self._resolved_window(row, fresh)
        transaction = {"schema": SCHEMA, "mode": "close_resolved", "request_id": request_id,
                       "snapshot": {k: snapshot[k] for k in ("pid", "creation_time", "country", "date_raw", "played_index")},
                       "event": row, "mutations": {}}
        _write(journal, transaction, exclusive=True)
        return self._continue(transaction, journal, allow_select=True)

    def _resolved_window(self, row, fresh):
        if any(r.get("pending_instance_id") == row["pending_instance_id"] for r in fresh["pending"]):
            raise ValueError("instance still has a pending record")
        windows = [r for r in fresh["resolved_windows"] if _identity(r) == _identity(row)]
        if len(windows) != 1:
            raise ValueError("stale or ambiguous resolved window")
        current = windows[0]
        if current.get("pending_record_present") is not False or current.get("decision_required") is not False:
            raise ValueError("fresh window is not resolved")
        return current

    def _close_fresh(self, transaction, journal, fresh):
        snap, row = transaction["snapshot"], transaction["event"]
        current = self._resolved_window(row, fresh)
        probe = _success(events.close_resolved_choice(self.game, current, date_raw=snap["date_raw"],
            played_index=snap["played_index"], operation=OPERATION,
            request_id="event-close-check-" + uuid.uuid4().hex))
        if probe.get("pending_record_absent") is not True:
            raise RuntimeError("close probe did not verify absence")
        receipt = self._mutation(transaction, journal, "close", lambda rid: events.close_resolved_choice(
            self.game, current, date_raw=snap["date_raw"], played_index=snap["played_index"],
            operation=OPERATION, post=True, request_id=rid))
        if receipt.get("pending_record_absent") is not True or receipt.get("native_dismiss_invoked") is not True:
            raise RuntimeError("normal close acknowledgement missing")
        return self._fresh(snap["country"], snap)

    def _mutation(self, transaction, journal, kind, send):
        mutation = transaction["mutations"].get(kind)
        if mutation is not None:
            if "receipt" not in mutation:
                raise RuntimeError("unknown mutation outcome; reconcile original request ID, never replay")
            return _success(mutation["receipt"])
        transaction["mutations"][kind] = {"request_id": transaction["request_id"] + "." + kind}
        _write(journal, transaction)
        receipt = send(transaction["mutations"][kind]["request_id"])
        transaction["mutations"][kind]["receipt"] = receipt
        _write(journal, transaction)
        return _success(receipt)

    def continue_choice(self, journal):
        """Read back/close after a confirmed receipt; never dispatch a missing select."""
        transaction = json.loads(Path(journal).read_text(encoding="utf-8"))
        if transaction.get("schema") != SCHEMA:
            raise ValueError("not an event review journal")
        if _is_record(transaction["event"]) and not self.record_scope:
            raise ValueError("no-window event review requires explicit record scope")
        # A crash may occur after NativeGame saved its receipt but before this journal did.
        # Import only that confirmed receipt; this path never calls the transport again.
        for kind, mutation in transaction["mutations"].items():
            if "receipt" in mutation:
                continue
            transport_dir = getattr(self.game, "journal", None)
            path = Path(transport_dir) / (mutation["request_id"] + ".json") if transport_dir is not None else None
            if path is None or not path.exists():
                continue
            transport = json.loads(path.read_text(encoding="utf-8"))
            snap, row = transaction["snapshot"], transaction["event"]
            class IntentOnly:
                def call(self, operation, payload, *, request_id, allow_pending_replay):
                    return {"operation": operation, "payload": payload, "request_id": request_id,
                            "pid": snap["pid"], "creation_time": snap["creation_time"]}
            kwargs = dict(date_raw=snap["date_raw"], played_index=snap["played_index"],
                          post=True, request_id=mutation["request_id"])
            if kind == "select":
                expected = _select(IntentOnly(), row, transaction["option"], **kwargs)
            elif kind == "close" and not _is_record(row):
                resolved = dict(row, pending_record_present=False, decision_required=False)
                expected = events.close_resolved_choice(IntentOnly(), resolved, operation=OPERATION, **kwargs)
            else:
                raise ValueError("unknown journal mutation")
            receipt = transport.get("receipt", {})
            if (transport.get("status") == "received" and transport.get("intent") == expected
                    and receipt.get("id") == mutation["request_id"] and receipt.get("ok") is True):
                mutation["receipt"] = _success(receipt.get("result"))
                _write(journal, transaction)
        return self._continue(transaction, journal, allow_select=False)

    def _continue(self, transaction, journal, *, allow_select):
        snap, row = transaction["snapshot"], transaction["event"]
        for kind, mutation in transaction["mutations"].items():
            if "receipt" not in mutation:
                raise RuntimeError("unknown mutation outcome; reconcile original request ID, never replay")
            receipt = _success(mutation["receipt"])
            if kind == "close":
                guards = {"date_raw": snap["date_raw"], "played_index": snap["played_index"],
                          "pending_instance_id": row["pending_instance_id"], "native_event_key": row["native_key"],
                          "pending_record_absent": True, "native_dismiss_invoked": True}
                if any(receipt.get(key) != value for key, value in guards.items()):
                    raise RuntimeError("close receipt identity or normal dismissal acknowledgement missing")
        fresh = self._fresh(snap["country"], snap)
        if transaction.get("mode") == "close_resolved":
            if not allow_select and "close" not in transaction["mutations"]:
                raise RuntimeError("no confirmed close; no automatic replay")
            if "close" not in transaction["mutations"] or any(
                    r.get("window_handle") == row["window_handle"]
                    for r in fresh["pending"] + fresh["resolved_windows"]):
                fresh = self._close_fresh(transaction, journal, fresh)
            if any(r.get("pending_instance_id") == row["pending_instance_id"] for r in fresh["pending"]):
                raise ValueError("pending record reappeared after close")
            result = {"request_id": transaction["request_id"], "mode": "close_resolved",
                      "queue_accepted": None, "selection_confirmed": False, "resolved": True,
                      "close_receipt_confirmed": True, "event_effects": "unknown",
                      "window_removed": not any(r.get("window_handle") == row["window_handle"]
                          for r in fresh["pending"] + fresh["resolved_windows"])}
            transaction["result"] = result
            _write(journal, transaction)
            return result
        option = transaction["option"]
        if "select" not in transaction["mutations"]:
            matches = [r for r in fresh["pending"] if _identity(r) == _identity(row)]
            if len(matches) != 1:
                raise ValueError("stale instance after probe")
            events.require_before_window_cutoff(matches[0], snap["date_raw"])
        if not allow_select and "select" not in transaction["mutations"]:
            raise RuntimeError("no confirmed selection; query again, no automatic replay")
        receipt = self._mutation(transaction, journal, "select", lambda rid:
            _select(self.game, row, option, date_raw=snap["date_raw"],
                played_index=snap["played_index"], post=True, request_id=rid))
        _eligible(receipt)
        guards = {"date_raw": snap["date_raw"], "played_index": snap["played_index"],
                  "pending_instance_id": row["pending_instance_id"], "scope_country_index": row["country_index"],
                  "native_event_key": row["native_key"], "option_index": option["index"],
                  "option_native_key": option["native_key"]}
        if _is_record(row):
            guards.update(_record_guards(row), operation="select_record")
        if any(receipt.get(key) != value for key, value in guards.items()):
            raise RuntimeError("selection receipt identity mismatch")
        if receipt.get("posted") is not True or receipt.get("accepted") is not True:
            raise RuntimeError("selection queue acknowledgement missing")
        # Always independently recapture after the queue receipt, even on continuation.
        fresh = self._fresh(snap["country"], snap)
        pending = any(r.get("pending_instance_id") == row["pending_instance_id"] for r in fresh["pending"])
        result = {"request_id": transaction["request_id"], "queue_accepted": True,
                  "resolved": not pending, "window_removed": False, "event_effects": "unknown"}
        if _is_record(row):
            result["mode"] = "no_window_record"
            result["window_removed"] = not pending and not any(
                r.get("pending_instance_id") == row["pending_instance_id"] for r in fresh["resolved_windows"])
        elif not pending:
            windows = [r for r in fresh["resolved_windows"] if _identity(r) == _identity(row)]
            # A different window with the same instance is not safe to close.
            if any(r.get("pending_instance_id") == row["pending_instance_id"] for r in fresh["resolved_windows"]) and len(windows) != 1:
                raise ValueError("resolved window identity changed")
            if windows and transaction["close"]:
                fresh = self._close_fresh(transaction, journal, fresh)
            result["window_removed"] = not any(r.get("window_handle") == row["window_handle"]
                for r in fresh["pending"] + fresh["resolved_windows"])
        transaction["result"] = result
        _write(journal, transaction)
        return result


def installed_text_provider(game_dir, mods=(), language="english"):
    """Static script/localisation only; preserve unresolved tokens, never evaluate triggers."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / ".deps" / "hoi4-live-tools"))
    from hoi4_live.gamedata import scriptdb, loc
    localisation = loc.Localisation(str(game_dir), [m["path"] for m in mods], language)
    files = scriptdb.effective_files("events", str(game_dir), mods)

    def provide(event):
        matches = []
        for path in files:
            # Narrow parsing to files mentioning this actual instance's script ID.
            if event["native_key"] not in Path(path).read_text(encoding="utf-8-sig", errors="replace"):
                continue
            block = scriptdb.parse_file(path)
            for kind in ("country_event", "news_event"):
                matches.extend((path, kind, row) for row in scriptdb.as_list(block.get(kind))
                    if isinstance(row, dict) and row.get("id") == event["native_key"])
        if len(matches) != 1:
            return {"status": "unavailable_or_ambiguous_script", "deadline": "unknown"}
        path, kind, script = matches[0]
        from notifications import passive_option
        passive = []
        if kind == "news_event" and script.get("major") == "yes" and not script.get("after"):
            passive = [o["name"] for o in scriptdb.as_list(script.get("option")) if passive_option(o)]
        fields = {"title": script.get("title"), "description": script.get("desc")}
        fields.update({o["native_key"]: o["native_key"] for o in event["options"]})
        keys = {value for value in fields.values() if isinstance(value, str)}
        raw = {}
        for source in localisation.files():
            for match in loc.LINE.finditer(Path(source).read_bytes()):
                key = match.group(1).decode("utf-8", "replace")
                if key in keys:
                    raw[key] = match.group(2).decode("utf-8", "replace")
        def text(value):
            if not isinstance(value, str) or value not in raw:
                return {"key": value, "text": None, "status": "unresolved_dynamic_or_missing"}
            value_text = raw[value]
            return {"key": value, "text": value_text, "status": "unresolved_dynamic" if "[" in value_text or "$" in value_text else "static"}
        return {"status": "static_source", "source": str(path), "language": language,
                "deadline": "unknown", "trigger_evaluation": "not_performed", "effect_prediction": "unknown",
                "fields": {name: text(value) for name, value in fields.items()},
                "passive_options": passive,
                "passive_proof": {"unique_installed_script": True, "kind": kind,
                    "major": script.get("major"), "no_after_effects": not bool(script.get("after")),
                    "rule": "notifications.passive_option"}}
    return provide


def resume_original_turn(game, output, *, timeout=900, save_dir=None, runner_factory=None):
    """Delegate identity, sealed-plan and remaining-budget checks to the original runner."""
    from native_turn import NativeTurn, validate_plan
    output = Path(output)
    plan = validate_plan(json.loads((output / "plan.json").read_text(encoding="utf-8")))
    return (runner_factory or NativeTurn)(game, plan, output, timeout=timeout, save_dir=save_dir).resume_interrupted()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pid", required=True, type=int)
    parser.add_argument("--transport-journal", required=True, type=Path)
    parser.add_argument("--record-scope", action="store_true",
                        help="opt into v5 experimental country-scope no-window event review")
    sub = parser.add_subparsers(dest="command", required=True)
    query = sub.add_parser("query")
    query.add_argument("--country", required=True)
    query.add_argument("--output", required=True, type=Path)
    query.add_argument("--game-dir", type=Path)
    query.add_argument("--mods-json", type=Path, help="explicit scriptdb mod descriptors, in actual load order")
    query.add_argument("--language", default="english")
    choose = sub.add_parser("choose")
    choose.add_argument("--snapshot", required=True, type=Path)
    choose.add_argument("--instance", required=True, type=int)
    choose.add_argument("--option-index", required=True, type=int)
    choose.add_argument("--option-key", required=True)
    choose.add_argument("--request-id", required=True)
    choose.add_argument("--journal", required=True, type=Path)
    choose.add_argument("--leave-resolved-window", action="store_true")
    cleanup = sub.add_parser("close-resolved")
    cleanup.add_argument("--snapshot", required=True, type=Path)
    cleanup.add_argument("--instance", required=True, type=int)
    cleanup.add_argument("--request-id", required=True)
    cleanup.add_argument("--journal", required=True, type=Path)
    continuation = sub.add_parser("continue")
    continuation.add_argument("--journal", required=True, type=Path)
    resume = sub.add_parser("resume")
    resume.add_argument("--turn-output", required=True, type=Path)
    resume.add_argument("--timeout", type=float, default=900)
    resume.add_argument("--save-dir", type=Path)
    args = parser.parse_args()
    from native_game import NativeGame
    game = NativeGame(args.pid, args.transport_journal)
    if args.command == "resume":
        result = resume_original_turn(game, args.turn_output, timeout=args.timeout, save_dir=args.save_dir)
    else:
        provider = None
        if args.command == "query" and args.game_dir:
            mods = json.loads(args.mods_json.read_text(encoding="utf-8")) if args.mods_json else []
            provider = installed_text_provider(args.game_dir, mods, args.language)
        review = EventReview(game, text_provider=provider, record_scope=args.record_scope)
        if args.command == "query":
            result = review.query(args.country)
            _write(args.output, result)
        elif args.command == "choose":
            result = review.choose(json.loads(args.snapshot.read_text(encoding="utf-8")), args.instance,
                args.option_index, args.option_key, request_id=args.request_id, journal=args.journal,
                close=not args.leave_resolved_window)
        elif args.command == "close-resolved":
            result = review.close_resolved(json.loads(args.snapshot.read_text(encoding="utf-8")),
                args.instance, request_id=args.request_id, journal=args.journal)
        else:
            result = review.continue_choice(args.journal)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
