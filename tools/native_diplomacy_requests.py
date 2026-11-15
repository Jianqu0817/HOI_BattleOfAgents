"""Opt-in client for the experimental async military-access request slice.

Only the currently controlled recipient can read pending request identities.
Queue acceptance, an incoming response, and the directed relation are separate
states and must be read independently. Calls default to frozen v1; select v2 by
passing operation=OPERATION_V2 explicitly. V3 corrects the response status mapping
and directed relation readback; select OPERATION_V3 explicitly.
"""
from __future__ import annotations

import uuid

OPERATION = "native_diplomacy_requests_exp_v1"
OPERATION_V2 = "native_diplomacy_requests_exp_v2"
OPERATION_V3 = "native_diplomacy_requests_exp_v3"
OPERATION_V4 = "native_diplomacy_requests_v4"
OPERATION_V5 = "native_diplomacy_requests_v5"
ACTION = "ask_military_access"
_MAX_NATIVE_INT = (1 << 31) - 1
_MAX_NATIVE_HANDLE = (1 << 64) - 1


def _tag(value: str) -> str:
    if not isinstance(value, str) or len(value) != 3 or not value.isascii() or not value.isupper() or not value.isalpha():
        raise ValueError("TAG must be an uppercase three-letter country tag")
    return value


def _integer(value: int, name: str, *, positive: bool = False) -> int:
    if (isinstance(value, bool) or not isinstance(value, int) or
            (positive and value <= 0) or value > _MAX_NATIVE_INT):
        qualifier = "positive " if positive else ""
        raise ValueError(f"{name} must be a {qualifier}integer")
    return value


def _handle(value: int | str, name: str) -> str:
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a nonzero process-local native handle")
    if isinstance(value, int):
        if value <= 0 or value > _MAX_NATIVE_HANDLE:
            raise ValueError(f"{name} must be a nonzero process-local native handle")
        return f"0x{value:x}"
    if (not isinstance(value, str) or not value.startswith("0x") or
            not value[2:] or any(char not in "0123456789abcdefABCDEF" for char in value[2:]) or
            int(value[2:], 16) == 0 or int(value[2:], 16) > _MAX_NATIVE_HANDLE):
        raise ValueError(f"{name} must be a nonzero 0x-prefixed process-local native handle")
    return value.lower()


def _operation(value: str) -> str:
    if not isinstance(value, str) or value not in {OPERATION, OPERATION_V2, OPERATION_V3, OPERATION_V4, OPERATION_V5}:
        raise ValueError("operation must be an explicit supported native diplomacy request operation")
    return value


def _call(game, payload: str, request_id: str | None = None, *, operation: str = OPERATION):
    return game.call(_operation(operation), payload,
                     request_id=request_id or "native-diplomacy-requests-" + uuid.uuid4().hex)


def status(game, *, request_id: str | None = None, operation: str = OPERATION):
    """Query the native module; the local experiment contract is not ABI evidence."""
    return _call(game, "status", request_id, operation=operation)


def probe_access(game, date_raw: int, actor: str, recipient: str, *,
                 request_id: str | None = None, operation: str = OPERATION):
    """Construct the native ask-access action, run ordinary gates, and destroy it."""
    date_raw = _integer(date_raw, "date_raw", positive=True)
    return _call(game, f"probe_access {date_raw} {_tag(actor)} {_tag(recipient)}", request_id,
                 operation=operation)


def post_access(game, date_raw: int, actor: str, recipient: str, *, request_id: str,
                operation: str = OPERATION):
    """Post one ask-access command; this does not prove recipient delivery or acceptance."""
    if not isinstance(request_id, str) or not request_id:
        raise ValueError("posting an access request requires an explicit durable request ID")
    date_raw = _integer(date_raw, "date_raw", positive=True)
    return _call(game, f"post_access {date_raw} {_tag(actor)} {_tag(recipient)}", request_id,
                 operation=operation)


def read_access(game, date_raw: int, actor: str, recipient: str, *,
                request_id: str | None = None, operation: str = OPERATION):
    """Read relation membership; v3 reports requested and reverse directions separately."""
    date_raw = _integer(date_raw, "date_raw", positive=True)
    return _call(game, f"read_access {date_raw} {_tag(actor)} {_tag(recipient)}", request_id,
                 operation=operation)


def inbox(game, date_raw: int, recipient: str, *, request_id: str | None = None,
          operation: str = OPERATION):
    """Read only the current paused recipient's supported incoming request rows."""
    date_raw = _integer(date_raw, "date_raw", positive=True)
    return _call(game, f"inbox {date_raw} {_tag(recipient)}", request_id, operation=operation)


def _reply_payload(verb: str, date_raw: int, recipient: str, incoming_handle: int | str,
                   expected_actor: int, action_handle: int | str, decision: str) -> str:
    date_raw = _integer(date_raw, "date_raw", positive=True)
    expected_actor = _integer(expected_actor, "expected_actor", positive=True)
    if not isinstance(decision, str) or decision not in {"accept", "reject"}:
        raise ValueError("decision must be accept or reject")
    return (f"{verb} {date_raw} {_tag(recipient)} {_handle(incoming_handle, 'incoming_handle')} "
            f"{expected_actor} {_handle(action_handle, 'action_handle')} {ACTION} {decision}")


def probe_reply(game, date_raw: int, recipient: str, incoming_handle: int | str,
                expected_actor: int, action_handle: int | str, decision: str, *,
                request_id: str | None = None, operation: str = OPERATION):
    """Construct and validate a recipient response command without posting it."""
    payload = _reply_payload("probe_reply", date_raw, recipient, incoming_handle,
                             expected_actor, action_handle, decision)
    return _call(game, payload, request_id, operation=operation)


def post_reply(game, date_raw: int, recipient: str, incoming_handle: int | str,
               expected_actor: int, action_handle: int | str, decision: str, *,
               request_id: str, operation: str = OPERATION):
    """Post one recipient response for the exact inbox wrapper and action instance."""
    if not isinstance(request_id, str) or not request_id:
        raise ValueError("posting a response requires an explicit durable request ID")
    payload = _reply_payload("post_reply", date_raw, recipient, incoming_handle,
                             expected_actor, action_handle, decision)
    return _call(game, payload, request_id, operation=operation)


def read_outgoing(game, date_raw: int, actor: str, recipient: str, *,
                  request_id: str | None = None, operation: str = OPERATION_V5):
    """Read current sender's own relation plus module-local Post evidence; delivery stays unknown."""
    if operation not in {OPERATION_V4, OPERATION_V5}:
        raise ValueError("sender result readback requires OPERATION_V4 or OPERATION_V5")
    date_raw = _integer(date_raw, "date_raw", positive=True)
    return _call(game, f"read_outgoing {date_raw} {_tag(actor)} {_tag(recipient)}", request_id,
                 operation=operation)


def country_identity(game, date_raw: int, country: str, *,
                     request_id: str | None = None, operation: str = OPERATION_V5):
    """Public native country index and verified literal TAG, without any private inbox read."""
    if operation != OPERATION_V5:
        raise ValueError("country identity requires OPERATION_V5")
    date_raw = _integer(date_raw, "date_raw", positive=True)
    return _call(game, f"country_identity {date_raw} {_tag(country)}", request_id, operation=operation)
