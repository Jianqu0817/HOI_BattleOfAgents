"""Typed opt-in renunciation of actor-owned military access. Queue != effect."""
from __future__ import annotations
import uuid
from native_diplomacy_requests import _tag, _integer, _handle

OPERATION = "native_military_access_revoke_exp_v1"
OPERATION_V2 = "native_military_access_revoke_v2"
ACCESS_VTABLE = "0x29dcd88"


def _call(game, payload, request_id=None, *, operation=OPERATION):
    if operation not in {OPERATION, OPERATION_V2}:
        raise ValueError("unsupported military access revoke operation")
    return game.call(operation, payload, request_id=request_id or "military-access-revoke-" + uuid.uuid4().hex)


def status(game, *, request_id=None, operation=OPERATION):
    return _call(game, "status", request_id, operation=operation)


def read_access(game, date_raw, actor, recipient, *, request_id=None, operation=OPERATION):
    return _call(game, f"read_access {_integer(date_raw, 'date_raw', positive=True)} {_tag(actor)} {_tag(recipient)}", request_id, operation=operation)


def _payload(verb, date_raw, actor, recipient, relation_handle, start_date_raw):
    if actor == recipient:
        raise ValueError("distinct actor and recipient required")
    return (f"{verb} {_integer(date_raw, 'date_raw', positive=True)} {_tag(actor)} {_tag(recipient)} "
            f"{_handle(relation_handle, 'relation_handle')} {_integer(start_date_raw, 'start_date_raw', positive=True)}")


def probe_revoke(game, date_raw, actor, recipient, relation_handle, start_date_raw, *, request_id=None, operation=OPERATION):
    return _call(game, _payload("probe_revoke", date_raw, actor, recipient, relation_handle, start_date_raw), request_id, operation=operation)


def post_revoke(game, date_raw, actor, recipient, relation_handle, start_date_raw, *, request_id, operation=OPERATION):
    if not isinstance(request_id, str) or not request_id.strip():
        raise ValueError("Post requires a durable explicit request_id")
    return _call(game, _payload("post_revoke", date_raw, actor, recipient, relation_handle, start_date_raw), request_id, operation=operation)


def exact_relation(snapshot):
    """Accept read_result["snapshot"]; return its sole actor-owned entry permission."""
    actor, recipient = snapshot["actor_index"], snapshot["recipient_index"]
    rows = [r for r in snapshot["relations"] if r["owner_index"] == actor and
            r["first_index"] == actor and r["second_index"] == recipient and r["vtable_rva"] == ACCESS_VTABLE]
    if len(rows) != 1:
        raise ValueError("exact unique actor-owned access required")
    return rows[0]


def verify_effect(before, after, attempt):
    """Pure comparison of same-process, same-paused-hour inventories after normal Post.

    Caller must bind receipts to the same PID/creation time; addresses alone do not
    survive reload/restart. Pass read_result["snapshot"], not the read wrapper.
    All index mirrors of the target object must disappear; distinct objects stay.
    """
    result = {"effect_verified": False, "other_bilateral_rows_unchanged": False,
              "cost_raw": None, "cooldown_raw": None}
    if not (attempt.get("ok") and attempt.get("action") == "renounce_own_military_access" and
            attempt.get("post_attempted") and attempt.get("queue_accepted") and
            attempt.get("normal_ui_available") and attempt.get("can_execute") and attempt.get("before") == before):
        return result
    keys = ("date_raw", "actor_index", "recipient_index", "played_index")
    if any(before.get(k) != after.get(k) for k in keys) or before.get("played_index") != before.get("actor_index"):
        return result
    if not all(s.get("paused") and s.get("bilateral_inventory_complete") for s in (before, after)):
        return result
    try:
        removed = exact_relation(before)
    except (KeyError, ValueError):
        return result
    def key(r):
        return tuple(r[k] for k in ("handle", "vtable_rva", "owner_index", "first_index", "second_index", "start_date_raw"))
    def identity(r):
        # owner_index identifies an index membership, not a separate agreement.
        return tuple(r[k] for k in ("handle", "vtable_rva", "first_index", "second_index", "start_date_raw"))
    expected = sorted(key(r) for r in before["relations"] if identity(r) != identity(removed))
    actual = sorted(key(r) for r in after["relations"])
    unchanged = actual == expected
    result.update(effect_verified=unchanged, other_bilateral_rows_unchanged=unchanged)
    return result
