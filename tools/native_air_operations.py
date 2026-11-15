"""Typed air-operation intents for frozen Windows build 6ae9f874_35ea878.

NativeGame.call owns durable request journaling. These helpers keep intent and
unaltered receipt together; accepted queue work is never reported as arrival.
"""
from __future__ import annotations
from copy import deepcopy
import re

OPERATION = "native_air_operations_v4"
_ID = re.compile(r"[A-Za-z0-9_.-]{1,64}\Z")
_HANDLE = re.compile(r"0x[0-9a-fA-F]{1,16}\Z")
_TAG = re.compile(r"[A-Z]{3}\Z")


def _handle(value, name, *, zero=False):
    if not isinstance(value, str) or not _HANDLE.fullmatch(value) or (not zero and int(value, 16) == 0):
        raise ValueError(name + " must be a full native handle")
    return hex(int(value, 16))


def _int(value, name, maximum):
    if type(value) is not int or not 0 <= value <= maximum:
        raise ValueError(name + " is outside its native range")
    return value


def prepare(country, date_raw, wing, action, target, *, post=False):
    """Freeze one complete target-wing intent; no transport or side effects."""
    if not isinstance(country, str) or not _TAG.fullmatch(country):
        raise ValueError("country must be three uppercase ASCII letters")
    date = _int(date_raw, "date_raw", 0x7fffffff)
    if not date:
        raise ValueError("date_raw must be positive")
    if type(post) is not bool:
        raise ValueError("post must be boolean")
    wh = _handle(wing.get("handle"), "wing handle")
    base = _handle(wing.get("base_handle"), "base handle")
    parts = ["post_" if post else "build_", country, str(date), wh, base]
    if action == "transfer":
        destination = _handle(wing.get("destination_handle"), "destination handle", zero=True)
        selected = _handle(target, "target base handle")
        parts.extend([destination, selected, "normal"])
    elif action in ("daynight", "intensity"):
        previous = _int(wing.get(action), "expected " + action, 2)
        selected = _int(target, "target " + action, 2)
        parts.extend([str(previous), str(selected)])
    else:
        raise ValueError("unsupported air action")
    parts[0] += action
    return {"schema": "iron.air-operation-intent.v1", "operation": OPERATION,
            "payload": " ".join(parts), "country": country, "date_raw": date,
            "action": action, "post": post, "before": deepcopy(wing), "target": selected,
            "affected": {"scope": "wing", "wing_handles": [wh],
                         "source_base": base, "target_base": selected if action == "transfer" else None},
            "cost": {"status": "unknown"}}


def adapt_result(intent, receipt):
    """Classify transport/queue evidence without discarding the raw receipt."""
    native = receipt.get("result", receipt) if isinstance(receipt, dict) else {}
    if not isinstance(native, dict):
        native = {}
    if native.get("queue_accepted") is True and native.get("constructed_verified") is True and native.get("can_execute") is True and native.get("posted") is True and intent["post"]:
        status = "submitted"
    elif native.get("ok") is False:
        status = "rejected"
    elif native.get("constructed_verified") is True and native.get("can_execute") is True and not intent["post"]:
        status = "validated"
    else:
        status = "unknown"
    return {"intent": deepcopy(intent), "native_receipt": deepcopy(receipt), "status": status,
            "effect_status": "unknown", "arrival_status": "unknown", "support_status": "unknown",
            "cost": {"status": "unknown"}, "affected": deepcopy(intent["affected"])}


class NativeAirOperations:
    def __init__(self, game):
        self.game = game

    def _call(self, payload, request_id):
        if not isinstance(request_id, str) or not _ID.fullmatch(request_id):
            raise ValueError("request_id must contain 1..64 safe characters")
        return self.game.call(OPERATION, payload, request_id=request_id)

    def inspect(self, country, *, request_id):
        if not isinstance(country, str) or not _TAG.fullmatch(country):
            raise ValueError("country must be three uppercase ASCII letters")
        return self._call("list " + country, request_id)

    def bases(self, country, *, request_id):
        if not isinstance(country, str) or not _TAG.fullmatch(country):
            raise ValueError("country must be three uppercase ASCII letters")
        return self._call("bases " + country, request_id)

    def apply(self, country, date_raw, wing, action, target, *, request_id, post=False):
        intent = prepare(country, date_raw, wing, action, target, post=post)
        return adapt_result(intent, self._call(intent["payload"], request_id))
