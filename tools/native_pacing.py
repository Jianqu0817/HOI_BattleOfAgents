"""Explicit, deterministic policy for the single shared native game clock."""
from __future__ import annotations

DEFAULT_POLICY = {"peace_hours": 720, "war_hours": 24, "critical_hours": 6,
                  "maximum_hours": 720, "chunk_hours": 6}


def war_review_options(selection, default_hours):
    if default_hours is None or selection["reason"] != "war":
        return []
    maximum = selection["step_hours"]
    if type(default_hours) is not int or not 1 <= default_hours <= selection["policy"]["war_hours"]:
        raise ValueError("default_war_review_hours must be within the war budget")
    return sorted(set(range(default_hours, maximum + 1, default_hours)) | {maximum})


def validate_policy(policy):
    if not isinstance(policy, dict) or set(policy) - (set(DEFAULT_POLICY) | {"province_change_interrupt", "combat_start_interrupt"}):
        raise ValueError("unknown clock policy fields")
    for key in ("province_change_interrupt", "combat_start_interrupt"):
        if key in policy and type(policy[key]) is not bool:
            raise ValueError(f"{key} must be boolean")
    value = {**DEFAULT_POLICY, **policy}
    for key in DEFAULT_POLICY:
        hours = value[key]
        maximum = 6 if key == "chunk_hours" else 720
        if type(hours) is not int or not 1 <= hours <= maximum:
            raise ValueError(f"{key} must be an integer 1..{maximum}")
    if not value["critical_hours"] <= value["war_hours"] <= value["peace_hours"] <= value["maximum_hours"]:
        raise ValueError("clock hours must satisfy critical <= war <= peace <= maximum")
    return value


def event_requires_review(event, policy):
    """Keep explicit critical/decision/war boundaries ahead of routine flag changes.

    The optional policy key is deliberately not normalized into older policies:
    their sealed selections and replay audits retain their original JSON shape.
    """
    return (event.get("critical") is True or event.get("decision_required") is True
            or event.get("war_changed") is True or event.get("controller_changed") is True
            or event.get("kind") in {"war_changed", "controller_changed", "war_started", "war_ended"}
            or (policy.get("combat_start_interrupt", False)
                and (event.get("combat_started") is True or event.get("kind") == "combat_started"))
            or (policy.get("province_change_interrupt", True)
                and (event.get("kind") == "province_control_changed"
                     or event.get("province_control_changed") is True)))


def select_step_hours(*, at_war, public_events=(), policy=None, remaining_hours=None):
    """Choose before planning/sealing; no country gets an independent clock.

    Public events are observed facts, not forecasts. A pending decision, critical
    event, or newly changed war/controller calls for the shortest planning span.
    Routine province changes do so only when province_change_interrupt is true
    (the legacy default); they remain available to the next review either way.
    Combat-start edges are opt-in; an existing battle is not an edge. This pure
    function never advances time or calls a model.
    """
    if type(at_war) is not bool:
        raise ValueError("at_war must be boolean")
    policy = validate_policy({} if policy is None else policy)
    critical = any(event_requires_review(event, policy) for event in public_events)
    reason = "critical_event" if critical else "war" if at_war else "peace"
    hours = policy["critical_hours" if critical else "war_hours" if at_war else "peace_hours"]
    if remaining_hours is not None:
        if type(remaining_hours) is not int or remaining_hours <= 0:
            raise ValueError("Scenario clock has no remaining hours")
        hours = min(hours, remaining_hours)
    return {"step_hours": hours, "reason": reason, "shared_clock": True,
            "policy": policy}
