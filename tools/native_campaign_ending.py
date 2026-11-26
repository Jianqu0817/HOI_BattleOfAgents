"""Opt-in match endings from same-date public world observations; no game calls."""
import copy
import re


def _positive(value):
    return type(value) is int and value > 0


def ending_rules(ending):
    """Public match conditions, distinct from the configured points competition."""
    if ending is None:
        return ''
    parts = ['本场允许提前结束：在完整回合末核对公开条件。']
    for row in ending.get('objectives', []):
        parts.append(f"目标{row['id']}：{row['controller']}控制全部省份"
                     + ','.join(str(pid) for pid in row['province_ids'])
                     + f"时达成，记达成方{row['winner']}并结束。")
    for row in ending.get('capitulations', []):
        parts.append(f"目标{row['id']}：{','.join(row['country_tags'])}全部处于原版投降状态时，"
                     f"记达成方{row['winner']}并结束。")
    if 'deadline_date_raw' in ending:
        parts.append(f"约定截止原生游戏小时={ending['deadline_date_raw']}，本轮共同时间预算不会越过该时点。")
    parts.append('既有场景时限和回合上限仍有效；计分以实际结束时点结算，与目标达成方分别记录。')
    return '\n' + ''.join(parts)


def validate_ending(value, *, participants, public_countries=()):
    """Return a detached validated specification, or None for an unconfigured match.

    Winners must participate; controllers must be publicly labelled countries
    (participants plus explicitly configured observers), never IDX_n guesses.
    """
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) - {"objectives", "capitulations", "deadline_date_raw"}:
        raise ValueError("native_ending accepts only objectives, capitulations and deadline_date_raw")
    tags = set(participants)
    visible = tags | set(public_countries)
    if any(not isinstance(tag, str) or not re.fullmatch(r"[A-Z]{3}", tag) for tag in visible):
        raise ValueError("native_ending countries require three-letter public tags")
    objectives = value.get("objectives", [])
    if not isinstance(objectives, list):
        raise ValueError("native_ending.objectives must be a list")
    capitulations = value.get("capitulations", [])
    if not isinstance(capitulations, list):
        raise ValueError("native_ending.capitulations must be a list")
    seen = set()

    def validate_identity(row):
        if not isinstance(row, dict):
            raise ValueError("ending conditions must be objects")
        identifier = row.get("id")
        if (not isinstance(identifier, str) or not re.fullmatch(r"[A-Za-z0-9_]{1,60}", identifier)
                or identifier in seen):
            raise ValueError("ending objective IDs must be unique names")
        seen.add(identifier)
        winner = row.get("winner")
        if not isinstance(winner, str) or winner not in tags:
            raise ValueError("ending objective winner must be a participant")

    for row in objectives:
        validate_identity(row)
        if set(row) != {"id", "winner", "controller", "province_ids"}:
            raise ValueError("each ending objective requires id, winner, controller, province_ids")
        if not isinstance(row["controller"], str) or row["controller"] not in visible:
            raise ValueError("ending objective controller must be a publicly labelled country")
        ids = row["province_ids"]
        if (not isinstance(ids, list) or not ids or any(not _positive(pid) for pid in ids)
                or len(set(ids)) != len(ids)):
            raise ValueError("ending objective province_ids require distinct positive integers")
    for row in capitulations:
        validate_identity(row)
        if set(row) != {"id", "winner", "country_tags"}:
            raise ValueError("each capitulation condition requires id, winner, country_tags")
        targets = row["country_tags"]
        if (not isinstance(targets, list) or not targets or any(
                not isinstance(tag, str) or tag not in visible or tag == row["winner"] for tag in targets)
                or len(set(targets)) != len(targets)):
            raise ValueError("capitulation country_tags require distinct public countries other than the winner")
    if "deadline_date_raw" in value and not _positive(value["deadline_date_raw"]):
        raise ValueError("native_ending.deadline_date_raw must be a positive native hour integer")
    if not objectives and not capitulations and "deadline_date_raw" not in value:
        raise ValueError("native_ending requires at least one objective, capitulation condition or deadline")
    return copy.deepcopy(value)


def capitulation_capture_kwargs(ending):
    tags = sorted({tag for row in (ending or {}).get("capitulations", []) for tag in row["country_tags"]})
    return {"capitulation_tags": tags} if tags else {}


def capitulation_snapshot(date_raw, rows):
    return {"source": "same_date_text_save_country_diplomacy", "date_raw": date_raw,
            "countries": rows}


def _capitulation_evidence(world, date_raw, tag):
    from show_context import native_date_hours
    snapshot = world.get("public_capitulations")
    row = None
    if (isinstance(snapshot, dict) and snapshot.get("date_raw") == date_raw
            and snapshot.get("source") == "same_date_text_save_country_diplomacy"
            and isinstance(snapshot.get("countries"), dict)):
        row = snapshot["countries"].get(tag)
    if isinstance(row, dict):
        if row.get("capitulated") is False and row.get("since") is None:
            return {"country": tag, "status": "not_met", "since": None}
        since = row.get("since")
        if row.get("capitulated") is True and isinstance(since, str):
            try:
                if native_date_hours(since) <= date_raw:
                    return {"country": tag, "status": "met", "since": since}
            except ValueError:
                pass
    return {"country": tag, "status": "unknown", "since": None}


def _all_status(evidence):
    statuses = {row["status"] for row in evidence}
    return "not_met" if "not_met" in statuses else "unknown" if "unknown" in statuses else "met"


def evaluate_ending(ending, *, world, date_raw, turn_index, turn_limit, scenario_deadline_raw=None):
    """Evaluate a validated spec at a completed turn boundary; None preserves legacy.

    Province control and observed capitulations are independent public conditions.
    Missing/stale data cannot win. Existing time/turn caps still finish without winners.
    """
    if ending is None:
        return None
    if not _positive(date_raw) or not _positive(turn_limit) or type(turn_index) is not int or turn_index < 0:
        raise ValueError("ending evaluation requires native date and nonnegative completed turn")
    if scenario_deadline_raw is not None and not _positive(scenario_deadline_raw):
        raise ValueError("scenario deadline requires a positive native hour integer")
    same_date = isinstance(world, dict) and type(world.get("date_raw")) is int and world["date_raw"] == date_raw
    provinces = world.get("provinces", {}) if same_date else {}
    if not isinstance(provinces, dict):
        provinces = {}
    conditions, winners = [], []
    for objective in ending.get("objectives", []):
        evidence = []
        for pid in objective["province_ids"]:
            row = provinces.get(str(pid))
            controller = row.get("controller") if isinstance(row, dict) else None
            known = isinstance(controller, str) and re.fullmatch(r"[A-Z]{3}", controller) is not None
            evidence.append({"province_id": pid, "controller": controller,
                             "status": ("met" if controller == objective["controller"] else "not_met") if known else "unknown"})
        statuses = {row["status"] for row in evidence}
        status = _all_status(evidence)
        condition = {"id": objective["id"], "winner": objective["winner"],
                     "required_controller": objective["controller"], "status": status, "evidence": evidence}
        if not same_date:
            condition["unknown_reason"] = "public_world_date_mismatch_or_missing"
        elif "unknown" in statuses:
            condition["unknown_reason"] = "province_controller_missing_or_unlabelled"
        conditions.append(condition)
        if status == "met" and objective["winner"] not in winners:
            winners.append(objective["winner"])
    reason = "objectives" if winners else None
    for objective in ending.get("capitulations", []):
        evidence = [_capitulation_evidence(world if same_date else {}, date_raw, tag)
                    for tag in objective["country_tags"]]
        status = _all_status(evidence)
        conditions.append({"id": objective["id"], "winner": objective["winner"],
                           "kind": "capitulation", "status": status, "evidence": evidence})
        if status == "met":
            reason = reason or "capitulations"
            if objective["winner"] not in winners:
                winners.append(objective["winner"])
    deadlines = [(ending.get("deadline_date_raw"), "deadline"), (scenario_deadline_raw, "scenario_deadline")]
    # The earliest cap governs; objective success at that observed boundary wins.
    due = sorted((deadline, name) for deadline, name in deadlines if deadline is not None and date_raw >= deadline)
    if reason is None and due:
        reason = due[0][1]
    if reason is None and turn_index >= turn_limit:
        reason = "turn_limit"
    return {"schema": "iron.native-ending.v1", "finished": reason is not None, "reason": reason,
            "winners": winners, "date_raw": date_raw, "turn_index": turn_index,
            "world_same_date": same_date, "conditions": conditions,
            "objective_status": "met" if winners else "unknown" if any(row["status"] == "unknown" for row in conditions) else "not_met",
            "deadline_date_raw": ending.get("deadline_date_raw"), "scenario_deadline_raw": scenario_deadline_raw,
            "turn_limit": turn_limit}
