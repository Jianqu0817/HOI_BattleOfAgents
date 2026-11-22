"""Independent player deadlines on one settled native campaign clock."""

from collections import Counter
from copy import deepcopy
import json

from m0_probe import write_json
import player_change_review as change

FLAG = "private_player_reviews"
PLAN = "private_review_clock"
PUBLIC = {"war_changed", "public_state_changed"}


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def next_boundary(players, end):
    return min([end] + [row["deadline_raw"] for row in players.values() if row["deadline_raw"] is not None])


def validate_window(window, tags, hours):
    if not isinstance(window, dict) or set(window) != {"start_raw", "end_raw", "players"}:
        raise ValueError("Invalid private review clock window")
    start, end, players = window["start_raw"], window["end_raw"], window["players"]
    if (not change.positive_id(start) or not change.positive_id(end) or end <= start
            or not isinstance(players, dict) or set(players) != tags):
        raise ValueError("Private review clock must bind all participants and one positive window")
    for tag, player in players.items():
        if not isinstance(player, dict) or set(player) != {"deadline_raw", "wait"}:
            raise ValueError("Private review clock needs one deadline and optional wait per player")
        deadline, wait = player["deadline_raw"], player["wait"]
        if deadline is not None and (type(deadline) is not int or not start < deadline <= end):
            raise ValueError("Private deadline is outside its remaining shared game-time window")
        if wait is not None:
            change.validate_plan_conditions({tag: wait}, tags)
            if wait["date_raw"] > start:
                raise ValueError("Private condition starts after this segment")
    if hours != next_boundary(players, end) - start:
        raise ValueError("Private review clock may step only to its next deadline")


def accept(players, requests, observations, start, end):
    for tag, request in requests.items():
        obs = observations[tag]
        if obs["country"] != tag or obs["date_raw"] != start:
            raise ValueError("Private review decision must use its own settled observation")
        mode = change.review_policy(request, obs)
        if mode != "timed":
            players[tag] = {"deadline_raw": None,
                            "wait": change.seal(request, obs) if mode == "change_only" else None}
            continue
        choices = obs.get("review_options_hours") or [end - start]
        hours = request.get("review_after_hours", obs.get("review_default_hours", choices[0]))
        if type(hours) is not int or not 0 < hours <= end - start or hours not in choices:
            raise ValueError("Private review deadline was not offered to the player")
        players[tag] = {"deadline_raw": start + hours,
                        "wait": change.seal(request, obs) if change.FIELD in request else None}


def active_conditions(window):
    return {tag: row["wait"] for tag, row in window["players"].items() if row["wait"] is not None}


def reports(conditions, samples):
    result = {}
    for tag, condition in conditions.items():
        own = [row for row in samples if row["date_raw"] > condition["date_raw"] and tag in row["values"]]
        result.update(change.settled_samples({tag: condition}, own))
    return result


def wake(window, native):
    """A major public boundary and the scheduled end take precedence at the same hour."""
    date = native["date_raw"]
    if native.get("boundary_reason") in PUBLIC or date == window["end_raw"]:
        return {}
    outcome = native.get(change.REPORT, {})
    return {tag: {"deadline_raw": row["deadline_raw"],
                  "reasons": (["condition"] if outcome.get(tag, {}).get("status") == "triggered" else [])
                         + (["deadline"] if date == row["deadline_raw"] else []),
                  "condition_outcome": outcome.get(tag)}
            for tag, row in window["players"].items()
            if date == row["deadline_raw"] or outcome.get(tag, {}).get("status") == "triggered"}


def segment_plan(requests, observed, players, *, tags, start, end, opening_plan, number):
    from native_observation import to_native_plan
    from native_turn import validate_plan
    if number == 0:
        plan = {key: deepcopy(value) for key, value in opening_plan.items() if key != change.PLAN}
    else:
        plan = to_native_plan(requests, observed, step_hours=end - start,
                              label=opening_plan["label"] + f" private {number}",
                              save_basename=opening_plan.get("save_basename"),
                              shared_players=tags)
        plan.pop(change.PLAN, None)
        for field in ("clock_policy", "clock_selection"):
            if field in opening_plan:
                plan[field] = deepcopy(opening_plan[field])
        # A previous segment already disabled AI for all participants.
        plan["disable_ai"] = False
    plan["step_hours"] = next_boundary(players, end) - start
    plan[PLAN] = {"start_raw": start, "end_raw": end, "players": deepcopy(players)}
    return validate_plan(plan)


def completed_summary(first, last, start, end):
    """Keep opening batch effects distinct from later private batches."""
    elapsed = last["date_raw"] - start
    early = None
    if last["date_raw"] != end:
        early = {**last["boundary"],
                 "remaining_budget_hours": end - last["date_raw"]}
    return {**first, "date_raw": last["date_raw"], "save": last["save"],
            "step_hours": elapsed, "requested_step_hours": end - start, "early_end": early,
            "remaining_budget_hours": end - last["date_raw"],
            "boundary_reason": last.get("boundary_reason"), "boundary": last.get("boundary"),
            **({change.REPORT: last[change.REPORT]} if change.REPORT in last else {change.REPORT: {}})}


def facts(path):
    return [json.loads(line) for line in (path / "audience_facts.jsonl").read_text(encoding="utf-8").splitlines()]


def attach_stop_evidence(entry, effect, final, date_raw):
    if entry["action"]["type"] == "army.stop_selected":
        entry.update(effect_status=effect["stop_outcome"], queue_acknowledged=effect["queue_acknowledged"],
                     dispatch_date_raw=entry["action"]["args"]["expected_date"],
                     last_segment_effect=final, segment_date_raw=date_raw)


def dispatches(rows, native, tag, request):
    """Bind each private sealed action to its own dispatched effect and live readback."""
    from native_turn import MOVEMENT_KINDS, action_arrival
    all_effects = {(row["country"], row["action"]["id"]): row for row in rows if row["event"] == "action_effect"}
    final = {(row["country"], row["action_id"]): row for row in native["effects"]}
    result = []
    for action in request["actions"]:
        key = tag, action["id"]
        effect = all_effects[key]
        pending = action["type"] in MOVEMENT_KINDS and not action_arrival(
            {"kind": action["type"], **action["args"]}, effect["observed"])
        verified = effect["effect_verified"]
        result.append({"country": tag, "action": action, "status": "applied" if verified else "unknown",
                       "effect_status": "ordered" if verified and pending else "full" if verified else "unknown",
                       "verification": {"verified": verified, "observations": effect["observed"]},
                       "last_segment_effect": final[key]})
        if action["type"] == "army.stop_selected":
            attach_stop_evidence(result[-1], effect, final[key], native["date_raw"])
    return result


def owner_context(tag, start, end, due, orders):
    return {"country": tag, "date_raw": start, "show_deadline_raw": end, **due[tag],
            "last_own_decision": {key: orders[tag][-1][key] for key in ("reason", "start_raw")},
            "previous_own_orders": [item for batch in orders[tag] for item in batch["actions"]][-12:]}


def segment_paths(execution, trial, number):
    label = f"review_{number:03d}"
    return (execution if not number else execution / "private_reviews" / label,
            trial if not number else trial / "private_reviews" / label)


def run_review_loop(execution, trial, requests, observed, opening_plan, budget,
                    *, execute, decide, persist=True):
    """Replay completed segment receipts from disk, then advance the same public turn."""
    tags = tuple(observed)
    original = start = next(iter(observed.values()))["date_raw"]
    end = start + budget
    players, samples, timeline, orders, first, last, due = {}, [], [], {tag: [] for tag in tags}, None, None, {}
    for number in range(budget):
        native_dir, model_dir = segment_paths(execution, trial, number)
        if number:
            requests, observed = decide(model_dir, start, end, due, orders, last)
            if set(requests) != set(due) or set(observed) != set(due):
                raise ValueError("Only players due for private review may submit new decisions")
        accept(players, requests, observed, start, end)
        plan = segment_plan(requests, observed, players, tags=tags, start=start, end=end,
                            opening_plan=opening_plan, number=number)
        window = plan[PLAN]
        native = execute(native_dir, plan, samples)
        if native["status"] != "completed":
            return native
        date = native["date_raw"]
        if native["requested_step_hours"] != plan["step_hours"] or (
                not start < date <= start + plan["step_hours"] or native["step_hours"] != date - start):
            raise ValueError("Private review segment did not honor its settled clock budget")
        rows = facts(native_dir)
        samples.extend(row for row in rows if row["event"] == change.SAMPLE_EVENT)
        if first is None:
            first = native
        for tag, request in requests.items():
            orders[tag].append({"start_raw": start, "reason": request["reason"], "decision": request,
                                "actions": dispatches(rows, native, tag, request),
                                "segment": number, "end_raw": date, "wake": due.get(tag)})
        timeline.append({"number": number, "start_raw": start, "end_raw": date,
                         "players_called": list(requests), "wake": due,
                         "boundary_reason": native.get("boundary_reason"), "native_run_id": native["run_id"]})
        due = wake(window, native)
        last = native
        if not due:
            if date != end and native.get("boundary_reason") not in PUBLIC:
                raise ValueError("Private review clock stopped without a due owner or a public boundary")
            summary = completed_summary(first, last, original, end)
            summary["opening_effects_date_raw"] = first["date_raw"]
            summary["private_review_batches"] = {tag: rows[1:] for tag, rows in orders.items() if len(rows) > 1}
            if persist:
                write_json(execution / "private_review_timeline.json", timeline)
                write_json(execution / "campaign_result.json", summary)
            elif timeline != read(execution / "private_review_timeline.json"):
                raise ValueError("Private review timeline differs from its sealed decisions and receipts")
            return summary
        start = date
    raise ValueError("Private review clock exhausted its number of possible settled hours")


def model_usage(trial, measure):
    totals = Counter(measure(trial))
    for folder in (trial / "private_reviews").glob("review_*"):
        totals.update(measure(folder))
    return dict(totals)
