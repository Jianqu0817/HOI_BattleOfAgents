"""Read native event records with explicit coverage limits.

Registered windows are reconciled with the shared pending-record list. An
explicit opt-in can inspect the copied scope of no-window records, but only
current-country CEventScope choices have an experimental native command path.
This does not establish coverage of all country event queues.
"""
from __future__ import annotations

import struct

from native_capture import BUILD, GAME_SHA256, ReadProcess, _array, _frozen, _number
from native_rpc import process_creation_time

SCHEMA = "iron.native-events.v1"
BLOCK = "general event choice API is unavailable; native choice support is restricted to news.66"
GENERIC_CHOICE_BLOCK = (
    "generic choices are experimental for registered country-scope CEventWindow objects; "
    "all-country queue coverage and non-country no-window scopes are unavailable"
)
GENERIC_CHOICE_OPERATION = "native_events_v4"
NO_WINDOW_CHOICE_OPERATION = "native_events_v5"


def _registered_backend(operation):
    if operation not in (GENERIC_CHOICE_OPERATION, NO_WINDOW_CHOICE_OPERATION):
        raise ValueError("registered choices require an explicitly supported v4 or v5 backend")
    return operation
NO_WINDOW_CHOICE_BLOCK = (
    "no-window choices are experimental and limited to a captured pending record whose copied "
    "CEventScope country equals the currently controlled country; record-date semantics remain unknown"
)


def registered_choice_contract():
    """Return local scope limits; this is not evidence that the native module is loaded."""
    return {"status": "registered_window_choices", "availability": "experimental",
            "ready": False, "abi_ready": False, "operation": GENERIC_CHOICE_OPERATION,
            "registered_choices": {"availability": "experimental", "ready": False},
            "queueCompleteness": {"all_country_queues": False, "no_window": False,
                                  "no_window_choices": False,
                                  "registered_windows_only": True},
            "reason": GENERIC_CHOICE_BLOCK}


def registered_choice_status(game, *, request_id=None, operation=GENERIC_CHOICE_OPERATION):
    """Query the loaded native module; ABI readiness is true only after its pins pass."""
    import uuid
    return game.call(_registered_backend(operation), "status",
                     request_id=request_id or "event-status-" + uuid.uuid4().hex)


def no_window_choice_contract():
    """Return the local v5 contract; it is not evidence that the module is loaded."""
    return {"status": "no_window_country_scope_choices", "availability": "experimental",
            "ready": False, "abi_ready": False, "operation": NO_WINDOW_CHOICE_OPERATION,
            "record_date_semantics": "unknown",
            "no_window_country_scope_choices": {"availability": "experimental", "ready": False},
            "queueCompleteness": {"all_country_queues": False, "no_window": False,
                                  "non_country_no_window": False},
            "reason": NO_WINDOW_CHOICE_BLOCK}


def no_window_choice_status(game, *, request_id=None):
    """Query the loaded v5 module rather than treating a local contract as runtime evidence."""
    import uuid
    return game.call(NO_WINDOW_CHOICE_OPERATION, "status",
                     request_id=request_id or "event-status-v5-" + uuid.uuid4().hex)


def unavailable(reason=BLOCK):
    # pending=null deliberately cannot be mistaken for a verified empty queue.
    return {"schema": SCHEMA, "availability": "unavailable", "capture_complete": False,
            "scope": "all_pending_country_and_news_events", "pending": None,
            "choice_api": {"availability": "unavailable", "reason": BLOCK}, "reason": reason}


def _string(reader, address):
    block = reader.read(address, 32)
    size, capacity = struct.unpack_from("<QQ", block, 16)
    if not 0 <= size <= capacity <= 65536:
        raise RuntimeError("event string is outside the qualified bound")
    value = reader.read(struct.unpack_from("<Q", block)[0], size) if capacity > 15 and size else block[:size]
    return value.decode("utf-8", errors="strict")


def _records(reader, state, base):
    data = _number(reader, state + 0x560)
    capacity = _number(reader, state + 0x568, "i")
    count = _number(reader, state + 0x56C, "i")
    if not 0 <= count <= capacity <= 65536 or count > 4096 or (count and not data):
        raise RuntimeError("native pending-record collection outside qualified bound")
    result = {}
    for offset in range(count):
        address = data + offset * 0x38
        identifier = _number(reader, address, "i")
        event = _number(reader, address + 8)
        origin = _number(reader, address + 0x18, "i")
        if identifier <= 0 or identifier in result or origin <= 0 or _number(reader, event) != base + 0x2A16008:
            raise RuntimeError("native pending-record identity mismatch")
        result[identifier] = (event, origin)
    return result


def _no_window_scope_details(reader, state, base, records, labels, played_index):
    data = _number(reader, state + 0x560)
    capacity = _number(reader, state + 0x568, "i")
    count = _number(reader, state + 0x56C, "i")
    if not 0 <= count <= capacity <= 65536 or count > 4096 or (count and not data):
        raise RuntimeError("native pending scope collection outside qualified bound")
    details = {}
    for offset in range(count):
        address = data + offset * 0x38
        identifier = _number(reader, address, "i")
        event = _number(reader, address + 8)
        scope = _number(reader, address + 0x10)
        origin = _number(reader, address + 0x18, "i")
        record_date = _number(reader, address + 0x28, "i")
        if records.get(identifier) != (event, origin):
            raise RuntimeError("pending scope row disagrees with the shared record capture")
        if identifier in details:
            raise RuntimeError("duplicate pending record while reading scope")
        detail = {"record_date_raw": record_date, "scope_type": "unavailable",
                  "scope_choice_available": False, "scope_reason": "scope type is not qualified",
                  "scope_country_index": None, "scope_country": None,
                  "scope_handle": None, "options": None}
        if scope:
            try:
                scope_vtable = _number(reader, scope)
            except (OSError, RuntimeError):
                detail["scope_reason"] = "scope pointer is unreadable"
            else:
                if scope_vtable == base + 0x2852168:
                    try:
                        scope_country = _number(reader, scope + 8, "i")
                    except (OSError, RuntimeError):
                        detail["scope_reason"] = "country scope index is unreadable"
                    else:
                        if scope_country <= 0 or scope_country not in labels:
                            detail["scope_reason"] = "country scope is outside the current control projection"
                        else:
                            detail.update({"scope_type": "country", "scope_country_index": scope_country,
                                           "scope_country": labels[scope_country], "scope_handle": hex(scope),
                                           "scope_choice_available": scope_country == played_index,
                                           "scope_reason": None})
                        if detail["scope_choice_available"]:
                            options = []
                            for option in _array(reader, event + 0x368, maximum=256):
                                if _number(reader, option) != base + 0x2A15F68:
                                    raise RuntimeError("no-window event option identity mismatch")
                                mode_gate = _number(reader, option + 0x1F5, "B")
                                options.append({"index": _number(reader, option + 0x1F0, "i"),
                                                "native_key": _string(reader, option + 0x178),
                                                "eligibility": "not_probed",
                                                "mode_gate_present": mode_gate != 0,
                                                "actionable": False})
                            detail["options"] = options
                else:
                    detail["scope_reason"] = "scope is not a CEventScope country object"
        details[identifier] = detail
    return details


def read_pending(game, main_status, controls, *, reader_factory=ReadProcess,
                 include_record_scope=False):
    """Enumerate registered CEventWindow objects without UI or process writes.

    Event fields below are raw native keys. Localized title/description and
    eligibility are explicitly unavailable, so these rows are not executable
    decisions. A positive row still interrupts pacing for review.
    """
    if (main_status.get("synthetic") is not False or main_status.get("build") != BUILD
            or main_status.get("sha256") != GAME_SHA256):
        return unavailable("event-window reader requires the pinned native executable")
    date_raw = next(iter(controls.values()))["date_raw"]
    for control in controls.values():
        _frozen(control, date_raw=date_raw)
    if process_creation_time(game.pid) != game.creation_time:
        raise RuntimeError("game process restarted before event capture")
    base = int(main_status["image_base"], 16)
    labels = {value["country_index"]: tag for tag, value in controls.items()}
    with reader_factory(game.pid) as reader:
        state = _number(reader, base + 0x33DD6B0)
        idler = _number(reader, base + 0x33DDB10)
        manager = _number(reader, idler + 0x4F8)

        played_index = _number(reader, state + 0x520, "i") if include_record_scope else None

        def witness():
            if (_number(reader, base + 0x33DD6B0) != state
                    or _number(reader, state + 0x468, "i") != date_raw
                    or reader.read(idler + 0x6C1, 1) != b"\x01"
                    or _number(reader, idler + 0x4F8) != manager
                    or (include_record_scope and _number(reader, state + 0x520, "i") != played_index)):
                raise RuntimeError("native world changed during event capture")

        witness()
        if _number(reader, manager) != base + 0x29C7580:
            return unavailable("registered-popup manager identity mismatch")
        records = _records(reader, state, base)
        scope_details = (_no_window_scope_details(reader, state, base, records, labels, played_index)
                         if include_record_scope else {})
        rows, resolved, other, represented = [], [], [], set()
        for popup in _array(reader, manager + 0xD48, maximum=4096):
            vtable = _number(reader, popup)
            if vtable != base + 0x2A20858:
                other.append({"vtable_rva": hex(vtable - base)})
                continue
            window = popup - 0x28
            if _number(reader, window) != base + 0x2A20830:
                raise RuntimeError("event window primary identity mismatch")
            event = _number(reader, window + 0x68)
            if _number(reader, event) != base + 0x2A16008:
                raise RuntimeError("event object identity mismatch")
            # +0x60 is the pending record ID, not a country. Major news may
            # originate in BEL while its copied display scope targets AUS.
            pending_id = _number(reader, window + 0x60, "i")
            origin_index = _number(reader, window + 0x70, "i")
            if _number(reader, window + 0x78) != base + 0x2852168:
                raise RuntimeError("event scope identity mismatch")
            index = _number(reader, window + 0x80, "i")
            options = []
            for option in _array(reader, event + 0x368, maximum=256):
                if _number(reader, option) != base + 0x2A15F68:
                    raise RuntimeError("event option identity mismatch")
                options.append({"index": _number(reader, option + 0x1F0, "i"),
                                "native_key": _string(reader, option + 0x178),
                                "eligibility": "unavailable", "actionable": False})
            record = records.get(pending_id)
            if record is not None and record != (event, origin_index):
                raise RuntimeError("event window and native pending record disagree")
            unresolved = record is not None
            represented.add(pending_id)
            row = {"event_handle": hex(_number(reader, event + 8)),
                         "window_handle": hex(window), "country_index": index,
                         "pending_instance_id": pending_id,
                         "origin_country_index": origin_index,
                         "origin_country": labels.get(origin_index, f"IDX_{origin_index}"),
                         "country": labels.get(index, f"IDX_{index}"),
                         "native_key": _string(reader, event + 0x20),
                         "native_auxiliary_key": _string(reader, event + 0x40),
                         "title": None, "description": None,
                         "localized_text_available": False, "options": options,
                         "decision_required": unresolved,
                         "pending_record_present": unresolved,
                         "window_active": reader.read(window + 0x338, 1) == b"\x01",
                         "status": "pending" if unresolved else "resolved_window"}
            (rows if unresolved else resolved).append(row)
        # A hidden or missing window cannot conceal an unresolved native record.
        for identifier, (event, origin) in records.items():
            if identifier in represented:
                continue
            row = {"event_handle": hex(_number(reader, event + 8)),
                         "window_handle": None, "country_index": None, "country": None,
                         "pending_instance_id": identifier, "origin_country_index": origin,
                         "origin_country": labels.get(origin, f"IDX_{origin}"),
                         "native_key": _string(reader, event + 0x20), "options": None,
                         "decision_required": True, "pending_record_present": True,
                         "status": "pending_record_without_registered_window"}
            if include_record_scope:
                scope = scope_details[identifier]
                row.update({"record_date_raw": scope["record_date_raw"],
                            "scope_type": scope["scope_type"],
                            "scope_handle": scope["scope_handle"],
                            "scope_country_index": scope["scope_country_index"],
                            "scope_country": scope["scope_country"],
                            "scope_choice_available": scope["scope_choice_available"],
                            "scope_reason": scope["scope_reason"],
                            "options": scope["options"]})
            rows.append(row)
        witness()
        if _records(reader, state, base) != records:
            raise RuntimeError("native pending records changed during event capture")
        if include_record_scope and _no_window_scope_details(
                reader, state, base, records, labels, played_index) != scope_details:
            raise RuntimeError("pending record scope changed during event capture")
    if process_creation_time(game.pid) != game.creation_time:
        raise RuntimeError("game process restarted during event capture")
    result = {"schema": SCHEMA, "availability": "partial", "capture_complete": False,
            "scope": "registered_event_windows", "all_pending_availability": "unavailable",
            "date_raw": date_raw, "pending": rows, "resolved_windows": resolved,
            "native_pending_record_count": len(records), "other_registered_popups": other,
            "choice_api": {"availability": "unavailable", "reason": BLOCK},
            "source": {"kind": "native_read_only_memory", "build": BUILD, "sha256": GAME_SHA256},
            "limitations": ["all-country script event queues are not qualified",
                            "localized event text and eligible option enumeration are not qualified"]}
    if include_record_scope:
        result["no_window_scope_capture"] = {"availability": "experimental",
            "audience": "admin_native_debug",
            "scope": "pending_record+0x10 country CEventScope only",
            "record_date_semantics": "unknown",
            "current_played_index": played_index,
            "country_scope_rows": sum(1 for row in rows if row.get("scope_type") == "country"),
            "current_country_scope_candidates": sum(1 for row in rows
                if row.get("scope_choice_available")),
            "unknown_scope_rows": sum(1 for row in rows if row.get("status") ==
                "pending_record_without_registered_window" and row.get("scope_type") != "country"),
            "all_country_queues": False, "ready": False}
    return result


def read_pending_with_record_scope(game, main_status, controls, *, reader_factory=ReadProcess):
    """Opt-in scope capture for no-window records; the legacy reader stays unchanged by default."""
    return read_pending(game, main_status, controls, reader_factory=reader_factory,
                        include_record_scope=True)


def _no_window_event(event, date_raw, played_index):
    if not isinstance(event, dict):
        raise TypeError("event must be a captured no-window pending-record row")
    if event.get("status") != "pending_record_without_registered_window" or event.get("window_handle") is not None:
        raise ValueError("event must still be a pending record without a registered window")
    if event.get("scope_type") != "country":
        raise NotImplementedError("only CEventScope country records are qualified")
    if event.get("scope_choice_available") is not True or event.get("scope_country_index") != played_index:
        raise ValueError("no-window scope must match the currently controlled country")
    _integer(date_raw, "date_raw", 1)
    _integer(played_index, "played_index", 1)
    pending_id = _integer(event.get("pending_instance_id"), "pending_instance_id", 1)
    origin = _integer(event.get("origin_country_index"), "origin_country_index", 1)
    record_date = _integer(event.get("record_date_raw"), "record_date_raw", 1)
    scope = _handle(event.get("scope_handle"), "scope_handle")
    handle = _handle(event.get("event_handle"), "event_handle")
    event_key = event.get("native_key")
    event_key_hex = _key_hex(event_key, "native_event_key")
    return pending_id, origin, record_date, scope, handle, event_key_hex


def _no_window_option(event, option):
    index, _option_key, option_key_hex = _registered_option(event, option)
    captured = [row for row in event["options"] if isinstance(row, dict)
                and row.get("index") == index and row.get("native_key") == option.get("native_key")]
    if len(captured) != 1 or "mode_gate_present" not in captured[0] or not isinstance(
            captured[0]["mode_gate_present"], bool):
        raise ValueError("option lacks the captured no-window mode-gate field")
    if captured[0]["mode_gate_present"]:
        raise NotImplementedError("this option requires a normal-window mode byte absent from the pending record")
    return index, option_key_hex


def _no_window_payload(action, event, *, date_raw, played_index, option=None):
    pending_id, origin, record_date, scope, handle, event_key_hex = _no_window_event(
        event, date_raw, played_index)
    if option is not None:
        index, option_key_hex = _no_window_option(event, option)
        return (f"{action} {date_raw} {played_index} {handle:x} {pending_id} {scope:x} "
                f"{origin} {record_date} {index} {event_key_hex} {option_key_hex}")
    return (f"{action} {date_raw} {played_index} {handle:x} {pending_id} {scope:x} "
            f"{origin} {record_date} {event_key_hex}")


def inspect_no_window_choices(game, event, *, date_raw, played_index, request_id=None):
    """Inspect a captured current-country record without a registered CEventWindow."""
    import uuid
    payload = _no_window_payload("inspect_record", event, date_raw=date_raw,
                                 played_index=played_index)
    return game.call(NO_WINDOW_CHOICE_OPERATION, payload,
                     request_id=request_id or "event-record-inspect-" + uuid.uuid4().hex)


def probe_no_window_choice(game, event, option, *, date_raw, played_index, request_id=None):
    """Construct one no-window option command, run native guards, and never Post it."""
    import uuid
    payload = _no_window_payload("probe_record", event, date_raw=date_raw,
                                 played_index=played_index, option=option)
    return game.call(NO_WINDOW_CHOICE_OPERATION, payload,
                     request_id=request_id or "event-record-probe-" + uuid.uuid4().hex)


def select_no_window_choice(game, event, option, *, date_raw, played_index,
                            post=False, request_id=None):
    """Post a normal native choice command only after full v5 identity/eligibility checks."""
    import uuid
    if type(post) is not bool:
        raise TypeError("post must be a boolean")
    if post and not request_id:
        raise ValueError("posting a no-window event choice requires an explicit durable request ID")
    payload = _no_window_payload("select_record" if post else "probe_record", event,
                                 date_raw=date_raw, played_index=played_index, option=option)
    return game.call(NO_WINDOW_CHOICE_OPERATION, payload,
                     request_id=request_id or "event-record-probe-" + uuid.uuid4().hex)


def select_choice(game=None, event=None, option_index=None, *, date_raw=None,
                  played_index=None, post=False, request_id=None):
    """Probe, or explicitly post, the qualified informational news.66 command.

    A probe constructs and destroys a native command and checks native option
    eligibility and CanExecute. A posted receipt is not proof of dismissal;
    callers must recapture pending records/windows before resuming time.
    """
    if not isinstance(event, dict) or event.get("native_key") != "news.66":
        raise NotImplementedError(BLOCK)
    if (option_index not in (0, 1) or isinstance(option_index, bool)
            or not isinstance(date_raw, int) or not isinstance(played_index, int)
            or event.get("country_index") != played_index):
        raise ValueError("exact date, display scope country and news option are required")
    if post and not request_id:
        raise ValueError("posting a news choice requires an explicit durable request ID")
    import uuid
    payload = (f"{'select' if post else 'probe'} {date_raw} {played_index} "
               f"{int(event['window_handle'], 16):x} {int(event['event_handle'], 16):x} {option_index}")
    return game.call("native_events_v1", payload, request_id=request_id or "event-probe-" + uuid.uuid4().hex)


def _integer(value, name, minimum=0):
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError(f"{name} must be an integer >= {minimum}")
    return value


def _handle(value, name):
    if not isinstance(value, str) or not value.startswith("0x"):
        raise ValueError(f"{name} must be a captured hexadecimal handle")
    try:
        parsed = int(value, 16)
    except ValueError as exc:
        raise ValueError(f"{name} must be a captured hexadecimal handle") from exc
    if parsed <= 0:
        raise ValueError(f"{name} must be nonzero")
    return parsed


def _key_hex(value, name):
    if not isinstance(value, str) or not value:
        raise ValueError(f"{name} must be the current non-empty native key")
    encoded = value.encode("utf-8", errors="strict")
    if len(encoded) > 4096:
        raise ValueError(f"{name} exceeds the qualified native-key bound")
    return encoded.hex()


def _registered_event(event, date_raw, played_index):
    if not isinstance(event, dict):
        raise TypeError("event must be one captured pending or resolved-window row")
    if event.get("window_handle") is None:
        raise NotImplementedError("no-window events require the explicit v5 record-scope choice helper")
    if event.get("country_index") != played_index:
        raise ValueError("event scope must match the currently controlled country")
    _integer(date_raw, "date_raw", 1)
    _integer(played_index, "played_index", 1)
    pending_id = _integer(event.get("pending_instance_id"), "pending_instance_id", 1)
    window = _handle(event.get("window_handle"), "window_handle")
    handle = _handle(event.get("event_handle"), "event_handle")
    event_key = event.get("native_key")
    event_key_hex = _key_hex(event_key, "native_event_key")
    return pending_id, window, handle, event_key, event_key_hex


def _registered_option(event, option):
    if not isinstance(option, dict):
        raise TypeError("option must contain the captured native index and native key")
    index = _integer(option.get("index"), "option index")
    option_key = option.get("native_key")
    option_key_hex = _key_hex(option_key, "option native_key")
    rows = event.get("options")
    if not isinstance(rows, list):
        raise ValueError("event row has no captured option list")
    matches = [row for row in rows if isinstance(row, dict)
               and row.get("index") == index and row.get("native_key") == option_key]
    if len(matches) != 1:
        raise ValueError("option index and native key must identify exactly one option in the captured event")
    return index, option_key, option_key_hex


def inspect_registered_choices(game, event, *, date_raw, played_index, request_id=None,
                               operation=GENERIC_CHOICE_OPERATION):
    """Read native eligibility and CanExecute for each option of a registered event window."""
    import uuid
    pending_id, window, handle, _event_key, event_key_hex = _registered_event(event, date_raw, played_index)
    payload = f"inspect {date_raw} {played_index} {window:x} {handle:x} {pending_id} {event_key_hex}"
    return game.call(_registered_backend(operation), payload,
                     request_id=request_id or "event-inspect-" + uuid.uuid4().hex)


def probe_registered_choice(game, event, option, *, date_raw, played_index, request_id=None,
                            operation=GENERIC_CHOICE_OPERATION):
    """Probe one option by its current native index and key, without posting it."""
    import uuid
    pending_id, window, handle, _event_key, event_key_hex = _registered_event(event, date_raw, played_index)
    index, _option_key, option_key_hex = _registered_option(event, option)
    payload = (f"probe {date_raw} {played_index} {window:x} {handle:x} {pending_id} "
               f"{index} {event_key_hex} {option_key_hex}")
    return game.call(_registered_backend(operation), payload,
                     request_id=request_id or "event-choice-probe-" + uuid.uuid4().hex)


def select_registered_choice(game, event, option, *, date_raw, played_index,
                             post=False, request_id=None, operation=GENERIC_CHOICE_OPERATION):
    """Construct and post one eligible registered-window choice through the normal command queue."""
    import uuid
    if post and not request_id:
        raise ValueError("posting a generic event choice requires an explicit durable request ID")
    pending_id, window, handle, _event_key, event_key_hex = _registered_event(event, date_raw, played_index)
    index, _option_key, option_key_hex = _registered_option(event, option)
    action = "select" if post else "probe"
    payload = (f"{action} {date_raw} {played_index} {window:x} {handle:x} {pending_id} "
               f"{index} {event_key_hex} {option_key_hex}")
    return game.call(_registered_backend(operation), payload,
                     request_id=request_id or "event-choice-probe-" + uuid.uuid4().hex)


def close_resolved_choice(game, event, *, date_raw, played_index,
                          post=False, request_id=None, operation=GENERIC_CHOICE_OPERATION):
    """Use the null-option normal window handler after the independent pending-record readback."""
    import uuid
    if not isinstance(event, dict):
        raise TypeError("event must be a captured resolved-window row")
    if post and not request_id:
        raise ValueError("closing a resolved event window requires an explicit durable request ID")
    if event.get("pending_record_present") is not False or event.get("decision_required") is not False:
        raise ValueError("close requires a fresh resolved-window row with no pending decision")
    pending_id, window, handle, _event_key, event_key_hex = _registered_event(event, date_raw, played_index)
    action = "close_resolved" if post else "probe_close"
    payload = f"{action} {date_raw} {played_index} {window:x} {handle:x} {pending_id} {event_key_hex}"
    return game.call(_registered_backend(operation), payload,
                     request_id=request_id or "event-close-probe-" + uuid.uuid4().hex)


def close_resolved_window(game, event, *, date_raw, played_index, post=False, request_id=None):
    """Close a resolved news.66 window through the normal native lifecycle only."""
    if event.get("native_key") != "news.66" or event.get("country_index") != played_index:
        raise NotImplementedError(BLOCK)
    if post and not request_id:
        raise ValueError("closing a resolved window requires an explicit durable request ID")
    import uuid
    payload = (f"{'close_resolved' if post else 'probe_close'} {date_raw} {played_index} "
               f"{int(event['window_handle'], 16):x} {int(event['event_handle'], 16):x} {event['pending_instance_id']}")
    return game.call("native_events_v2", payload, request_id=request_id or "event-close-probe-" + uuid.uuid4().hex)
