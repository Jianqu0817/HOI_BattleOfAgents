"""Formal advisor proposal binding; native quote owns fees and eligibility.

Pure adapter: no process access, RPC, clock, save, or implicit submission.
"""
from __future__ import annotations

import copy
import json

from native_advisors import NativeAdvisors, OPERATION_V9, _id, _integer, _tag
from native_advisor_acceptance import plan, result, snapshot

MODULE = "advisors"
OPERATION = OPERATION_V9
KIND = "advisor.change"
PROPOSALS = {KIND: {"role", "old", "new"}}
FEATURES = {KIND: "advisor_change"}
FIELDS = {KIND: {"role", "old", "new", "own_native_index", "expected_date", "expected_active_set",
                 "political_power_raw", "command_power_raw", "total_pp_cost_raw", "command_power_cost_raw",
                 "cp_context", "expected_command_power_after_raw", "expected_command_power_allocated_after_raw"}}


def quote_rejection(error):
    """Recognize an explicit non-posted native domain rejection, not RPC failure."""
    try:
        receipt = json.loads(str(error))
        raw = receipt["result"]
        if (receipt.get("ok") is True and raw.get("ok") is False
                and raw.get("posted") is False and raw.get("effect_verified") is False
                and isinstance(raw.get("error"), str)):
            return raw["error"]
    except (ValueError, KeyError, TypeError, AttributeError):
        pass
    return None


def ready(status):
    return (isinstance(status, dict) and status.get("operation") == OPERATION
            and all(status.get(key) is True for key in ("ready", "abi_ready", "live_validated",
                    "normal_command_queue", "advisor_change", "signed_cp_lifecycle",
                    "empty_effect_resource_neutral_traits_only")))


def quote_payload(country, target):
    if not isinstance(target, dict) or set(target) != PROPOSALS[KIND]:
        raise ValueError("advisor.change accepts exactly role, old, new")
    role = _id(target["role"])
    old, new = _id(target["old"], empty=True), _id(target["new"], empty=True)
    if old == new:
        raise ValueError("advisor change must add, remove or replace a different instance")
    return OPERATION, f"quote {_tag(country)} {role} {old} {new}"


def state(block, country, date_raw=None, own_index=None):
    if not ready(block.get("capabilities")):
        raise ValueError("formal advisor capability unavailable")
    value = copy.deepcopy(snapshot(block["state"]))
    if ((date_raw is not None and value["date_raw"] != date_raw)
            or (own_index is not None and value["country_index"] != own_index)):
        raise ValueError("advisor snapshot differs from current country/date")
    value["country"] = _tag(country)
    return value


def bind(kind, target, quote, *, country, date_raw, own_index):
    if kind != KIND:
        raise ValueError("unsupported advisor action")
    quote_payload(country, target)
    q = result(quote)
    if q.get("operation") != OPERATION:
        raise ValueError("binding requires the formal advisor operation")
    s = snapshot(q)
    if (s["role"] != target["role"] or q["old"] != target["old"] or q["new"] != target["new"]
            or s["date_raw"] != _integer(date_raw, "date_raw", date=True)
            or s["country_index"] != _integer(own_index, "own_index", date=True)):
        raise ValueError("native quote does not match the proposed country/date/role/instances")
    plan(q, country)  # Reuse exact wire validation and quote readiness, without RPC.
    args = {"role": target["role"], "old": target["old"], "new": target["new"],
            "own_native_index": own_index, "expected_date": date_raw, "expected_active_set": s["active_set"],
            "political_power_raw": s["political_power_raw"], "command_power_raw": s["command_power_raw"],
            **{key: q[key] for key in ("total_pp_cost_raw", "command_power_cost_raw", "cp_context",
               "expected_command_power_after_raw", "expected_command_power_allocated_after_raw")}}
    payload(country, kind, args, build=True)
    context = [int(value) for value in args["cp_context"].split(",")]
    if (context[:4] != [s["command_power_cap_raw"], s["command_power_allocated_raw"],
                       int(s["allocation_no_pay"]), int(s["allocation_no_refund"])]
            or context[7:] != [args["expected_command_power_after_raw"], args["expected_command_power_allocated_after_raw"]]):
        raise ValueError("native CP context differs from quote snapshot or prediction")
    return args


class _Wire:
    def call(self, operation, payload, *, request_id):
        return operation, payload


def payload(country, kind, args, *, build=False):
    if kind not in FIELDS or not isinstance(args, dict) or set(args) != FIELDS[kind]:
        raise ValueError("wrong frozen advisor action fields")
    _integer(args["own_native_index"], "own_native_index", date=True)
    _integer(args["expected_command_power_after_raw"], "expected_command_power_after_raw")
    reserved = args["expected_command_power_allocated_after_raw"]
    if type(reserved) is not int or not -0x7fffffffffffffff <= reserved <= 0x7fffffffffffffff:
        raise ValueError("expected CP allocation must preserve its native signed value")
    wire = NativeAdvisors(_Wire(), operation=OPERATION).change(
        country, args["role"], args["expected_date"], args["expected_active_set"], args["old"], args["new"],
        args["political_power_raw"], args["command_power_raw"], args["total_pp_cost_raw"], args["command_power_cost_raw"],
        cp_context=args["cp_context"], request_id="offline-advisor-wire", post=not build)
    if [int(v) for v in args["cp_context"].split(",")][7:] != [args["expected_command_power_after_raw"], reserved]:
        raise ValueError("CP prediction differs from frozen native context")
    return wire


def baseline_state(kind, args, raw):
    """Match a fresh list against frozen quote guards; native build checks semantics."""
    s = snapshot(raw if "ok" in raw else {"ok": True, "snapshot": raw})
    context = [int(v) for v in args["cp_context"].split(",")]
    if (s["country_index"] != args["own_native_index"] or s["role"] != args["role"]
            or s["date_raw"] != args["expected_date"] or s["active_set"] != args["expected_active_set"]
            or s["political_power_raw"] != args["political_power_raw"] or s["command_power_raw"] != args["command_power_raw"]
            or context[:4] != [s["command_power_cap_raw"], s["command_power_allocated_raw"],
                               int(s["allocation_no_pay"]), int(s["allocation_no_refund"])]):
        raise ValueError("advisor native resource/date/role baseline changed")
    rows = {row["id"]: row for row in s["candidates"]}
    old = None if args["old"] == "-" else rows.get(args["old"])
    new = None if args["new"] == "-" else rows.get(args["new"])
    if ((args["old"] != "-" and (old is None or old["selected"] is not True))
            or (args["new"] != "-" and (new is None or new["selected"] is not False or new["available_in_own_pool"] is not True))):
        raise ValueError("advisor old/new instance eligibility changed")
    if (args["total_pp_cost_raw"] != (old["removal_pp_cost_raw"] if old else 0) + (new["pp_cost_raw"] if new else 0)
            or args["command_power_cost_raw"] != (new["command_power_cost_raw"] if new else 0)
            or context[4:7] != [old["allocation_raw"] if old else 0, int(old["allocation_bound"]) if old else 0,
                                new["allocation_raw"] if new else 0]):
        raise ValueError("advisor native fee/allocation baseline changed")


def baseline(kind, args, fresh_quote, *, country):
    target = {key: args[key] for key in PROPOSALS[kind]}
    if bind(kind, target, fresh_quote, country=country, date_raw=args["expected_date"],
            own_index=args["own_native_index"]) != args:
        raise ValueError("advisor quote baseline changed")


def receipt_ready(raw, args, *, country, posted):
    try:
        q = result(raw)
        canonical = {k: args[k] for k in FIELDS[KIND]}
        payload(country, KIND, canonical, build=not posted)
        baseline_state(KIND, canonical, {"ok": True, "snapshot": q["before"]})
        return (q.get("operation") == OPERATION and q.get("posted") is posted and q.get("queue_accepted") is posted
                and all(q.get(k) is True for k in ("constructed_verified", "native_can_execute", "affordable"))
                and all(q[k] == canonical[k] for k in ("old", "new", "total_pp_cost_raw", "command_power_cost_raw",
                    "cp_context", "expected_command_power_after_raw", "expected_command_power_allocated_after_raw"))
                and q["total_pp_cost_raw"] == q["old_removal_pp_cost_raw"] + q["new_pp_cost_raw"])
    except (KeyError, TypeError, ValueError):
        return False


def build_ready(raw, args, *, country):
    return receipt_ready(raw, args, country=country, posted=False)


def resources(kind, args):
    if kind != KIND:
        raise ValueError("unsupported advisor action")
    return [("advisor.role", args["role"]), ("political_power", None), ("command_power", None)]


def effect_details(kind, args, raw):
    if kind != KIND:
        raise ValueError("unsupported advisor action")
    s = snapshot(raw if "ok" in raw or "receipt" in raw else {"ok": True, "snapshot": raw})
    expected = set() if args["expected_active_set"] == "-" else set(args["expected_active_set"].split(","))
    if args["old"] != "-": expected.remove(args["old"])
    if args["new"] != "-": expected.add(args["new"])
    identity = s["country_index"] == args["own_native_index"] and s["role"] == args["role"]
    same_date = s["date_raw"] == args["expected_date"]
    cap = int(args["cp_context"].split(",")[0])
    checks = {"selected_effect_verified": identity and s["active_set"] == (",".join(sorted(expected)) or "-"),
              "pp_cost_verified": identity and same_date and s["political_power_raw"] == args["political_power_raw"] - args["total_pp_cost_raw"],
              "cp_cost_verified": identity and same_date and s["command_power_raw"] == args["expected_command_power_after_raw"],
              "command_power_allocation_verified": identity and s["command_power_allocated_raw"] == args["expected_command_power_allocated_after_raw"],
              "command_power_cap_verified": identity and s["command_power_cap_raw"] == cap
                  and s["command_power_available_cap_raw"] == cap - args["expected_command_power_allocated_after_raw"]}
    return {**checks, "same_date": same_date, "effect_observed": all(checks.values())}


def effect(kind, args, raw, *, before=None, after_clock=False):
    checks = effect_details(kind, args, raw)
    # The immediate check owns cost attribution; later ticks only check persistence.
    return all(checks[k] for k in ("selected_effect_verified", "command_power_allocation_verified", "command_power_cap_verified")) if after_clock else checks["effect_observed"]


def collections(block, country, date_raw, own_index=None):
    s = state(block, country, date_raw, own_index)
    return {"native_advisor_candidates": [dict(copy.deepcopy(row), role=s["role"]) for row in s["candidates"]],
            "native_advisor_roles": [{key: copy.deepcopy(value) for key, value in s.items() if key != "candidates"}]}
