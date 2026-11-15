"""Offline v3 advisor command planning and separate state/cost acceptance.

Consumes saved native results or journal receipts; never opens a game process.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from native_advisors import NativeAdvisors, OPERATION_V3, OPERATION_V4


def result(value):
    if "receipt" in value:
        value = value["receipt"]
    if "result" in value:
        if value.get("ok") is not True:
            raise ValueError("outer native receipt failed")
        value = value["result"]
    if value.get("ok") is not True:
        raise ValueError("native operation failed")
    return value


def snapshot(value):
    value = result(value)
    value = value.get("snapshot", value.get("before", value))
    selected = sorted(row["id"] for row in value["candidates"] if row["selected"])
    if len(selected) != len(set(selected)) or value["active_set"] != (",".join(selected) or "-"):
        raise ValueError("snapshot active_set differs from selected candidates")
    if value["fixed_point_scale"] != 100000 or value["played"] is not True or value["paused"] is not True:
        raise ValueError("requires own-country paused v3 snapshot")
    return value


def plan(quote, country):
    q = result(quote)
    s = snapshot(q)
    if q["constructed_verified"] is not True or q["native_can_execute"] is not True or q["affordable"] is not True:
        raise ValueError("quote must pass construction, native Can and total affordability")
    if q["posted"] is not False or q["queue_accepted"] is not False:
        raise ValueError("expected a build-only quote")
    if q["total_pp_cost_raw"] != q["old_removal_pp_cost_raw"] + q["new_pp_cost_raw"]:
        raise ValueError("total PP must include old removal and new appointment")

    class Payload:
        def call(self, operation, payload, *, request_id):
            return {"operation": operation, "payload": payload}

    v4 = "cp_context" in q
    api = NativeAdvisors(Payload(), operation=q.get("operation", OPERATION_V4) if v4 else OPERATION_V3)
    args = (country, s["role"], s["date_raw"], s["active_set"], q["old"], q["new"],
            s["political_power_raw"], s["command_power_raw"], q["total_pp_cost_raw"], q["command_power_cost_raw"])
    kwargs = {"cp_context": q["cp_context"]} if v4 else {}
    return {"build": api.change(*args, request_id="offline-plan", **kwargs),
            "post": api.change(*args, request_id="offline-plan", post=True, **kwargs)}


def verify(quote, post, after):
    q, p = result(quote), result(post)
    b, a = snapshot(q), snapshot(after)
    # Every post guard must still refer to exactly the quote being accepted.
    for key in ("old", "new", "old_removal_pp_cost_raw", "new_pp_cost_raw", "total_pp_cost_raw", "command_power_cost_raw"):
        if q[key] != p[key]:
            raise ValueError("post differs from quote: " + key)
    v4 = "cp_context" in q
    if q.get("operation") != p.get("operation"):
        raise ValueError("post operation differs from quote")
    if v4:
        for key in ("cp_context", "old_allocation_refund_raw", "new_allocation_debit_raw",
                    "expected_command_power_after_raw", "expected_command_power_allocated_after_raw"):
            if q[key] != p[key]:
                raise ValueError("post differs from v4 lifecycle quote: " + key)
    if b != snapshot(p):
        raise ValueError("post before snapshot differs from quote")
    if b["role"] != a["role"] or b["country_index"] != a["country_index"]:
        raise ValueError("readback belongs to a different country or role")
    if q["total_pp_cost_raw"] != q["old_removal_pp_cost_raw"] + q["new_pp_cost_raw"]:
        raise ValueError("incomplete total PP quote")
    expected = set() if b["active_set"] == "-" else set(b["active_set"].split(","))
    if q["old"] != "-":
        expected.remove(q["old"])
    if q["new"] != "-":
        expected.add(q["new"])
    selected = a["active_set"] == (",".join(sorted(expected)) or "-")
    queued = all(p.get(k) is True for k in ("constructed_verified", "native_can_execute", "affordable", "posted", "queue_accepted"))
    same_date = b["date_raw"] == a["date_raw"]
    pp_delta = b["political_power_raw"] - a["political_power_raw"]
    cp_delta = b["command_power_raw"] - a["command_power_raw"]
    pp = same_date and pp_delta == q["total_pp_cost_raw"]
    expected_cp = b["command_power_raw"] - q["expected_command_power_after_raw"] if v4 else q["command_power_cost_raw"]
    cp = same_date and cp_delta == expected_cp
    allocated = a["command_power_allocated_raw"] == q["expected_command_power_allocated_after_raw"] if v4 else None
    return {"queue_accepted": queued, "selected_effect_verified": selected,
            "same_date": same_date, "pp_decrease_raw": pp_delta, "cp_decrease_raw": cp_delta,
            "expected_pp_decrease_raw": q["total_pp_cost_raw"], "expected_cp_decrease_raw": expected_cp,
            "one_off_command_power_cost_raw": q["command_power_cost_raw"],
            "command_power_allocation_verified": allocated,
            "pp_cost_verified": pp, "cp_cost_verified": cp,
            "effect_verified": queued and selected and pp and cp and (allocated is not False),
            "cost_attribution": "same_date_exact_delta" if same_date else "date_advanced_requires_independent_resource_accrual_evidence"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("plan"); p.add_argument("quote", type=Path); p.add_argument("country")
    v = sub.add_parser("verify"); v.add_argument("quote", type=Path); v.add_argument("post", type=Path); v.add_argument("after", type=Path)
    args = parser.parse_args()
    read = lambda p: json.loads(p.read_text(encoding="utf-8-sig"))
    output = plan(read(args.quote), args.country) if args.command == "plan" else verify(read(args.quote), read(args.post), read(args.after))
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
