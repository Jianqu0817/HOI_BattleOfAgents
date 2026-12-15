"""Route paused events to their verified owner; never advance campaign time."""
from __future__ import annotations

import json
from pathlib import Path
import uuid

import native_events as events
from native_event_review import EventReview, SCHEMA, _write, _identity, _is_record, _record_guards


def _read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _same_pending_instance(before, current):
    first, second = _identity(before), _identity(current)
    if first == second:
        return True
    # A foreign record may acquire its normal window when switched to its owner.
    # This only preserves routing identity; the new window still needs its own
    # normal inspect, option list, and posting guards.
    common = ("pending_instance_id", "event_handle", "native_key", "country",
              "country_index", "origin_country_index")
    return (_is_record(before) and bool(current.get("window_handle"))
            and current.get("pending_record_present") is True
            and all(first.get(key) is not None and first[key] == second[key] for key in common))



def confirmed_event_choices(directory, country, *, limit=16):
    """Bounded private digest of confirmed selections, never model drafts or guards.

    directory is this trial's native_event_reviews or one phase underneath it.
    The normal selection receipt and independent resolved result must both exist.
    """
    if type(limit) is not int or not 1 <= limit <= 64:
        raise ValueError("event choice memory limit must be 1..64")
    records = {}
    for path in sorted(Path(directory).rglob("choice.json")):
        tx = _read(path)
        if tx.get("schema") != SCHEMA:
            continue
        if any(mutation.get("receipt", {}).get("ok") is not True
               for mutation in tx.get("mutations", {}).values()):
            continue
        snap, row, option = tx.get("snapshot", {}), tx.get("event", {}), tx.get("option", {})
        if snap.get("country") != country or row.get("country") != country:
            continue
        result = tx.get("result", {})
        receipt = tx.get("mutations", {}).get("select", {}).get("receipt", {})
        if (result.get("queue_accepted") is not True or result.get("resolved") is not True
                or result.get("window_removed") is not True
                or any(receipt.get(key) is not True for key in ("ok", "eligible", "can_execute", "posted", "accepted"))):
            continue
        guards = {"date_raw": snap.get("date_raw"), "played_index": snap.get("played_index"),
                  "pending_instance_id": row.get("pending_instance_id"),
                  "scope_country_index": row.get("country_index"), "native_event_key": row.get("native_key"),
                  "option_index": option.get("index"), "option_native_key": option.get("native_key")}
        if _is_record(row):
            guards.update(_record_guards(row), operation="select_record")
        if any(value is None or receipt.get(key) != value for key, value in guards.items()):
            continue
        request_id = tx.get("request_id")
        if (not isinstance(request_id, str) or not isinstance(row.get("native_key"), str)
                or not isinstance(option.get("native_key"), str) or type(snap.get("date_raw")) is not int):
            continue
        records[request_id] = {"country": country, "visibility": "player_private",
            "date_raw": snap["date_raw"], "event_key": row["native_key"], "option_key": option["native_key"],
            "confirmation": "selection_confirmed_resolved", "event_effects": "unknown",
            "source": {"kind": "native_event_review", "request_id": request_id}}
    return sorted(records.values(), key=lambda row: (row["date_raw"], row["source"]["request_id"]))[-limit:]


def _visible_fields(text):
    # Dynamic script branches may contain trigger dictionaries in the reader's
    # unresolved key. A player receives only strings, never those source branches.
    result = {}
    for name, field in text.get("fields", {}).items():
        if isinstance(field, dict):
            result[name] = {key: value if isinstance(value, str) else None
                            for key, value in field.items() if key in ("key", "text", "status")}
    return result


def process_pending(game, countries, directory, config, model_complete, *,
                    text_provider=None, own_context=None, pending_reader=None,
                    review_factory=EventReview):
    """Return handled receipts after a fresh empty limited queue observation.

    Explicit config.native_event_review=true is required. countries are player tags;
    own_context(tag) supplies only that player's high-level intent/decision. Injected
    pending_reader(game, main_status, controls) must independently read the queue.
    model_complete follows model_client.complete, including attempts=1.
    Reuse directory across recovery. An unanswered saved model request stops rather
    than resampling. Existing EventReview journals always use continue_choice.
    """
    if config.get("native_event_review", False) is not True:
        raise ValueError("native_event_review=true is required")
    record_scope = config.get("native_event_record_scope", False)
    if type(record_scope) is not bool:
        raise ValueError("native_event_record_scope must be boolean")
    tags = list(countries)
    if not tags or len(tags) != len(set(tags)):
        raise ValueError("distinct player countries required")
    control_tags = list(dict.fromkeys(tags + list(config.get("observer_countries", ()))))
    root = Path(directory)
    root.mkdir(parents=True, exist_ok=True)

    def controls():
        result = {tag: game.country_status(tag, request_id="event-state-" + uuid.uuid4().hex)["state"] for tag in control_tags}
        if any(s.get("paused") is not True for s in result.values()):
            raise RuntimeError("event coordination requires paused clock")
        if len({s.get("date_raw") for s in result.values()}) != 1 or len({s.get("played_index") for s in result.values()}) != 1:
            raise RuntimeError("event date/controller witnesses disagree")
        return result

    def owner(states):
        played = next(iter(states.values()))["played_index"]
        matches = [tag for tag, s in states.items() if s["country_index"] == played]
        if len(matches) != 1:
            raise RuntimeError("current controller is outside known countries")
        return matches[0]

    initial = controls()
    session_path = root / "session.json"
    identity = {"pid": game.pid, "creation_time": game.creation_time,
                "date_raw": next(iter(initial.values()))["date_raw"]}
    if session_path.exists():
        session = _read(session_path)
        if (any(session.get(k) != v for k, v in identity.items()) or session.get("countries") != tags
                or session.get("control_countries") != control_tags or session.get("record_scope", False) != record_scope):
            raise RuntimeError("event recovery process/date/roster changed")
    else:
        session = {**identity, "countries": tags, "control_countries": control_tags, "original_controller": owner(initial)}
        if record_scope:
            session["record_scope"] = True
        _write(session_path, session, exclusive=True)
    original = session["original_controller"]
    if original not in control_tags:
        raise RuntimeError("original controller unavailable")

    def checked():
        states = controls()
        if next(iter(states.values()))["date_raw"] != session["date_raw"]:
            raise RuntimeError("clock changed during event coordination")
        return states

    def switch(tag):
        states = checked()
        current = owner(states)
        if current != tag:
            receipt = game.control(current, tag, request_id="event-tag-" + uuid.uuid4().hex)
            if receipt.get("ok") is not True:
                raise RuntimeError("normal controller switch not acknowledged")
            if owner(checked()) != tag:
                raise RuntimeError("controller switch not observed")

    def fresh(*, display_text=False):
        states = checked()
        main = game.call("main_status", request_id="event-main-" + uuid.uuid4().hex)
        if pending_reader is None:
            value = events.read_pending(game, main, states, include_record_scope=record_scope,
                                        include_display_text=display_text)
        else:
            value = pending_reader(game, main, states)
        if value.get("date_raw") != session["date_raw"] or not isinstance(value.get("pending"), list) or not isinstance(value.get("resolved_windows"), list):
            raise RuntimeError("independent limited event queue unavailable")
        return value

    def observe(tag):
        value = fresh(display_text=True)
        states = checked()
        if owner(states) != tag:
            raise RuntimeError("review does not own current controller")
        return {**value, "played_index": states[tag]["played_index"]}

    def private_context(tag):
        context = own_context(tag) if own_context else {}
        choices = confirmed_event_choices(root, tag)
        if choices:
            combined = {row["source"]["request_id"]: row for row in context.get("own_event_choices", [])}
            combined.update({row["source"]["request_id"]: row for row in choices})
            context = {**context, "own_event_choices": list(combined.values())[-16:]}
        return context

    review = review_factory(game, observe=observe, text_provider=text_provider,
                            **({"record_scope": True} if record_scope else {}))
    handled = []

    def finish(path):
        tx = _read(path)
        tag = tx["snapshot"]["country"]
        if tag not in tags:
            raise RuntimeError("saved event owner outside player roster")
        switch(tag)
        result = review.continue_choice(path)
        if not result.get("resolved") or not result.get("window_removed"):
            raise RuntimeError("event accepted but still unresolved; retain original transaction")
        handled.append({"owner": tag, "choice": tx.get("option"), "receipt_path": str(path), "result": result})

    pending = None
    try:
        # A missing current row never proves an earlier unknown mutation succeeded.
        for path in sorted(root.glob("*/choice.json")):
            finish(path)
        for _ in range(256):
            queue = fresh()
            rows = queue["pending"] + queue["resolved_windows"]
            if not rows:
                return {"handled": handled, "date_raw": session["date_raw"],
                        "pending": [], "resolved_windows": [],
                        "coverage": ("partial_registered_and_qualified_player_records" if record_scope
                                     else "partial_registered_player_countries"),
                        "all_country_queues": False, "event_effects": "unknown"}
            row = rows[0]
            tag = _identity(row)["country"]
            qualified_record = (record_scope and _is_record(row) and row.get("scope_type") == "country"
                                and bool(row.get("scope_handle")))
            if tag not in tags or not (row.get("window_handle") or qualified_record):
                raise RuntimeError("unsupported event owner/scope or no registered window: " + str(_identity(row)))
            switch(tag)
            snapshot = review.query(tag)
            matches = [r for r in snapshot["events"] + snapshot["resolved_windows"] if _same_pending_instance(row, r)]
            if len(matches) != 1:
                raise RuntimeError("pending instance changed before owner review")
            row = matches[0]
            qualified_record = _is_record(row)
            identity_segment = ("record-" + row["scope_handle"].removeprefix("0x")
                                if qualified_record else row["window_handle"].removeprefix("0x"))
            folder = root / (str(row["pending_instance_id"]) + "-" + identity_segment)
            folder.mkdir(exist_ok=True)
            journal = folder / "choice.json"
            if journal.exists():
                finish(journal)
                # A successful continuation must remove this same window.
                continue
            rid = "event-" + uuid.uuid4().hex
            if row in snapshot["resolved_windows"]:
                result = review.close_resolved(snapshot, row["pending_instance_id"], request_id=rid, journal=journal)
            else:
                events.require_before_window_cutoff(row, session["date_raw"])
                options = [o for o in row["options"] if o.get("eligible") is True and o.get("can_execute") is True]
                if not options:
                    raise RuntimeError("no eligible AND executable event option")
                choice_path = folder / "model.json"
                text = row.get("text", {})
                proof = text.get("passive_proof", {})
                passive = (not qualified_record and len(options) == 1 and options[0]["native_key"] in text.get("passive_options", [])
                           and proof.get("unique_installed_script") is True and proof.get("kind") == "news_event"
                           and proof.get("major") == "yes" and proof.get("no_after_effects") is True
                           and proof.get("rule") == "notifications.passive_option")
                if choice_path.exists():
                    saved = _read(choice_path)
                    if saved.get("identity") != _identity(row) or saved.get("date_raw") != session["date_raw"]:
                        raise RuntimeError("saved model choice identity changed")
                    if "response" not in saved:
                        raise RuntimeError("saved model request has unknown outcome; do not resample")
                    answer = saved["response"]
                    rid = saved["request_id"]
                else:
                    expected = {"country": tag, "date_raw": session["date_raw"],
                                "pending_instance_id": row["pending_instance_id"], "window_handle": row["window_handle"]}
                    visible = _visible_fields(text)
                    payload = {**expected, "event_key": row["native_key"], "deadline": row.get("deadline", "unknown"), "effects": "unknown",
                               "text": visible,
                               "options": [{"option_index": o["index"], "option_key": o["native_key"],
                                            "label": visible.get(o["native_key"], {})} for o in options],
                               "own_context": private_context(tag)}
                    model = {**config.get("model", {}), **config.get("show", {}).get("models", {}).get(tag, {})}
                    messages = [{"role": "system", "content": "你只为本国玩家处理当前事件。仅输出JSON，原样返回country/date_raw/pending_instance_id/window_handle，并选择option_index及option_key。未知效果与期限不可编造，不代其他玩家决定。"},
                                {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}]
                    saved = {"identity": _identity(row), "date_raw": session["date_raw"], "request_id": rid,
                             "request": {"model": model, "messages": messages}, "mode": "passive_notification" if passive else "owner_model"}
                    _write(choice_path, saved, exclusive=True)
                    if passive:
                        answer, metadata = {**expected, "option_index": options[0]["index"], "option_key": options[0]["native_key"]}, {"source": "installed_passive_proof", "proof": proof}
                    else:
                        try:
                            answer, metadata = model_complete(model, messages, attempts=1)
                        except Exception as error:
                            saved["error"] = {"type": type(error).__name__, "message": str(error)}
                            for attr in ("raw_content", "metadata", "failed_samples"):
                                if hasattr(error, attr):
                                    saved["error"][attr] = getattr(error, attr)
                            _write(choice_path, saved)
                            raise
                    saved.update(response=answer, metadata=metadata)
                    _write(choice_path, saved)
                expected = {"country": tag, "date_raw": session["date_raw"], "pending_instance_id": row["pending_instance_id"], "window_handle": row["window_handle"]}
                if not isinstance(answer, dict) or any(k not in answer or answer[k] != v for k, v in expected.items()):
                    raise ValueError("model event choice owner/date/instance/window mismatch")
                selected = [o for o in options if type(answer.get("option_index")) is int and o["index"] == answer["option_index"] and o["native_key"] == answer.get("option_key")]
                if len(selected) != 1:
                    raise ValueError("model choice is not eligible AND executable")
                result = review.choose(snapshot, row["pending_instance_id"], selected[0]["index"], selected[0]["native_key"], request_id=rid, journal=journal)
            if not result.get("resolved") or not result.get("window_removed"):
                raise RuntimeError("event accepted but still unresolved; retain original transaction")
            tx = _read(journal)
            handled.append({"owner": tag, "choice": tx.get("option"), "receipt_path": str(journal), "result": result})
        raise RuntimeError("event queue did not settle within 256 instances")
    except BaseException as error:
        pending = error
        raise
    finally:
        try:
            switch(original)
        except Exception as restore_error:
            if pending is not None:
                # The coordination failure stays primary; the restore failure rides with it.
                raise pending from restore_error
            raise
