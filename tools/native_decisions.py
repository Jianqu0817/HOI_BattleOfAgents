"""Typed client for the experimental native normal-decision interface."""
from __future__ import annotations

import uuid

OPERATION = "native_decisions_v2"


def _tag(value: str) -> str:
    if not isinstance(value, str) or len(value) != 3 or not value.isascii() or not value.isupper() or not value.isalpha():
        raise ValueError("TAG must be an uppercase three-letter country tag")
    return value


def _decision_id(value: str) -> str:
    if not isinstance(value, str) or not value or len(value) > 127:
        raise ValueError("decision ID must be a non-empty native decision identifier")
    if not value.isascii() or any(not (c.isalnum() or c in "_.") for c in value):
        raise ValueError("decision ID contains unsupported characters")
    return value


def _integer(value: int, name: str, *, positive: bool = False) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or (positive and value <= 0):
        relation = "positive " if positive else ""
        raise ValueError(f"{name} must be a {relation}integer")
    return value


def _call(game, payload: str, request_id: str | None = None):
    return game.call(OPERATION, payload,
                     request_id=request_id or "native-decision-" + uuid.uuid4().hex)


def status(game, *, request_id: str | None = None):
    """Read status from the loaded sidecar; local constants are not ABI evidence."""
    return _call(game, "status", request_id)


def list_decisions(game, tag: str, *, request_id: str | None = None):
    """List the current country's visible, executable candidates in the approved slice."""
    return _call(game, f"list {_tag(tag)}", request_id)


def inspect_decision(game, tag: str, decision_id: str, *, request_id: str | None = None):
    """Inspect one native decision ID, including unresolved target classification."""
    return _call(game, f"inspect {_tag(tag)} {_decision_id(decision_id)}", request_id)


def build_decision(game, tag: str, date_raw: int, expected_pp_raw: int, decision_id: str,
                   *, request_id: str | None = None):
    """Construct and run CanExecute without posting the decision command."""
    date_raw = _integer(date_raw, "date_raw", positive=True)
    expected_pp_raw = _integer(expected_pp_raw, "expected_pp_raw")
    decision_id = _decision_id(decision_id)
    payload = f"build {_tag(tag)} {date_raw} {expected_pp_raw} {decision_id}"
    return _call(game, payload, request_id)


def post_decision(game, tag: str, date_raw: int, expected_pp_raw: int, decision_id: str,
                  *, request_id: str):
    """Post through the normal native queue; an explicit durable request ID is required."""
    if not isinstance(request_id, str) or not request_id:
        raise ValueError("posting a decision requires an explicit durable request ID")
    date_raw = _integer(date_raw, "date_raw", positive=True)
    expected_pp_raw = _integer(expected_pp_raw, "expected_pp_raw")
    decision_id = _decision_id(decision_id)
    payload = f"post {_tag(tag)} {date_raw} {expected_pp_raw} {decision_id}"
    return _call(game, payload, request_id)

# v3 is a separate wire contract. Existing functions intentionally stay on v2.
OPERATION_V3 = "native_decisions_v3"


def _call_v3(game, payload: str, request_id: str | None = None):
    return game.call(OPERATION_V3, payload,
                     request_id=request_id or "native-decision-v3-" + uuid.uuid4().hex)


def status_v3(game, *, request_id: str | None = None):
    return _call_v3(game, "status", request_id)


def list_decisions_v3(game, tag: str, *, request_id: str | None = None):
    """List visible, executable, untaken normal nonmission decisions using native target flags."""
    return _call_v3(game, f"list {_tag(tag)}", request_id)


def inspect_decision_v3(game, tag: str, decision_id: str, *, request_id: str | None = None):
    return _call_v3(game, f"inspect {_tag(tag)} {_decision_id(decision_id)}", request_id)


def _v3_selection(verb, tag, date_raw, expected_pp_raw, expected_cost_raw, decision_id):
    date_raw = _integer(date_raw, "date_raw", positive=True)
    expected_pp_raw = _integer(expected_pp_raw, "expected_pp_raw")
    expected_cost_raw = _integer(expected_cost_raw, "expected_cost_raw")
    return (f"{verb} {_tag(tag)} {date_raw} {expected_pp_raw} "
            f"{expected_cost_raw} {_decision_id(decision_id)}")


def build_decision_v3(game, tag: str, date_raw: int, expected_pp_raw: int,
                      expected_cost_raw: int, decision_id: str, *, request_id: str | None = None):
    """Validate the quoted native cost and construct without posting."""
    return _call_v3(game, _v3_selection("build", tag, date_raw, expected_pp_raw,
                                      expected_cost_raw, decision_id), request_id)


def post_decision_v3(game, tag: str, date_raw: int, expected_pp_raw: int,
                     expected_cost_raw: int, decision_id: str, *, request_id: str):
    """Post one normal decision with date, PP and native cost bound to the prior quote."""
    if not isinstance(request_id, str) or not request_id:
        raise ValueError("posting a decision requires an explicit durable request ID")
    return _call_v3(game, _v3_selection("post", tag, date_raw, expected_pp_raw,
                                      expected_cost_raw, decision_id), request_id)


# v4 also requires membership in the native current-country normal candidate pool.
OPERATION_V4 = "native_decisions_v4"


def _call_v4(game, payload: str, request_id: str | None = None):
    return game.call(OPERATION_V4, payload,
                     request_id=request_id or "native-decision-v4-" + uuid.uuid4().hex)


def status_v4(game, *, request_id: str | None = None):
    return _call_v4(game, "status", request_id)


def list_decisions_v4(game, tag: str, *, request_id: str | None = None):
    """List visible, executable, untaken normal nonmission decisions using native target flags."""
    return _call_v4(game, f"list {_tag(tag)}", request_id)


def inspect_decision_v4(game, tag: str, decision_id: str, *, request_id: str | None = None):
    return _call_v4(game, f"inspect {_tag(tag)} {_decision_id(decision_id)}", request_id)


def _v4_selection(verb, tag, date_raw, expected_pp_raw, expected_cost_raw, decision_id):
    date_raw = _integer(date_raw, "date_raw", positive=True)
    expected_pp_raw = _integer(expected_pp_raw, "expected_pp_raw")
    expected_cost_raw = _integer(expected_cost_raw, "expected_cost_raw")
    return (f"{verb} {_tag(tag)} {date_raw} {expected_pp_raw} "
            f"{expected_cost_raw} {_decision_id(decision_id)}")


def build_decision_v4(game, tag: str, date_raw: int, expected_pp_raw: int,
                      expected_cost_raw: int, decision_id: str, *, request_id: str | None = None):
    """Validate the quoted native cost and construct without posting."""
    return _call_v4(game, _v4_selection("build", tag, date_raw, expected_pp_raw,
                                      expected_cost_raw, decision_id), request_id)


def post_decision_v4(game, tag: str, date_raw: int, expected_pp_raw: int,
                     expected_cost_raw: int, decision_id: str, *, request_id: str):
    """Post one normal decision with date, PP and native cost bound to the prior quote."""
    if not isinstance(request_id, str) or not request_id:
        raise ValueError("posting a decision requires an explicit durable request ID")
    return _call_v4(game, _v4_selection("post", tag, date_raw, expected_pp_raw,
                                      expected_cost_raw, decision_id), request_id)
