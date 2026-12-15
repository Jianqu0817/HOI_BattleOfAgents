"""Player-private, one-turn review conditions on verified own facts."""
from copy import deepcopy
from math import isfinite
from pathlib import Path
import re

FLAG = "player_change_review"
FIELD = "wait_condition"
POLICY = "review_on"
POLICIES = "review_policy_options"

OFFER = "change_review_options"
OUTCOME = "own_change_review"
REPORT = "private_change_reviews"
PLAN = "wait_conditions"
BOUNDARY = "player_change_review"
ORGANISATION = "division_organisation"
BATTLES = "battle_roster_changed"
CONTROL = "province_control_changed"
KIND_FIELDS = {
    ORGANISATION: {"kind", "unit_id", "op", "threshold"},
    BATTLES: {"kind", "province_id"},
    CONTROL: {"kind", "province_id"},
}
SAVE_PREFIX = "iron_review_sample_"
SAVE_PURPOSE = "review_sample_save"
SAMPLE_EVENT = "player_change_sample"
CONTROLLER = re.compile(r"(?:[A-Z]{3}|IDX_\d+)")


def private_policies(show, observed):
    """A player may retire their timer on a v2 private review, never for another seat."""
    if not (show.get("command_review_version") == "v2" and show.get("private_player_reviews")):
        return []
    can_watch = OFFER in observed and bool(offer_brief(observed[OFFER])["kinds"])
    return ["timed", "change_only", "next_table"] if can_watch else ["timed", "next_table"]


def review_policy(request, observed):
    if POLICY not in request:
        return "timed"
    mode = request[POLICY]
    if mode not in observed.get(POLICIES, ()) or mode not in ("timed", "change_only", "next_table"):
        raise ValueError("review_on must be a published private review policy")
    if mode != "timed" and "review_after_hours" in request:
        raise ValueError("a review without a timer cannot set review_after_hours")
    if mode == "change_only" and FIELD not in request:
        raise ValueError("change_only needs a current wait_condition")
    if mode == "next_table" and FIELD in request:
        raise ValueError("next_table ends the current private watch")
    return mode


def policy_prompt(options):
    choices = ["定时再看：review_on=timed，可填 review_after_hours，也可附变化提醒"]
    if "change_only" in options:
        choices.append("只等变化：review_on=change_only，必须填一条 wait_condition，不填小时数")
    choices.append("收束当前私人复核，交回下一次全桌复议：review_on=next_table，不填小时数或提醒")
    return " 由你决定接下来怎么盯这件事：" + "；".join(choices) + "。战斗结束也可继续盯，不会自动收束。收束不撤销军令。"


def enabled_for(show, country):
    return show.get(FLAG) is True and country in show.get(FLAG + "_countries", [country])


MANEUVER_ORDERS = {"division.move", "division.replace", "division.stop", "army.redeploy"}


def maneuver_only(show):
    return bool(show and show.get("private_player_reviews") and show.get("private_review_scope") == "maneuver")


def limit_scope(observed, show):
    """Freeze a field-only menu from the same-date native candidates, without new builds."""
    if maneuver_only(show):
        from native_observation import _digest
        observed["action_options"] = {k: v for k, v in observed["action_options"].items() if k in MANEUVER_ORDERS}
        if show.get("battle_stop_selection"):
            import battle_stop_selection as stop
            if offers := stop.roster(observed):
                observed[stop.KEY] = offers
        observed["state_fingerprint"] = _digest({k: observed[k] for k in ("date_raw", "divisions", "naval_air", "action_options")})
        observed["observation_id"] = _digest({k: v for k, v in observed.items() if k != "observation_id"})
    return observed


def review_options(show, selection):
    from native_pacing import war_review_options
    legacy = war_review_options(selection, show.get("default_war_review_hours"))
    if show.get("private_player_reviews"):
        return list(range(1, selection["step_hours"] + 1))
    return legacy or (list(range(1, selection["step_hours"] + 1)) if show.get(FLAG) else [])


def review_default(show, selection):
    """In a new private window the war default is a fallback, not a time grid."""
    maximum = selection["step_hours"]
    if show.get("private_player_reviews") and selection["reason"] == "war":
        return min(maximum, show.get("default_war_review_hours") or maximum)
    return maximum


def positive_id(value):
    return type(value) is int and 0 < value <= 0x7fffffff


def organisation(value):
    return type(value) is int and value >= 0 or type(value) is float and isfinite(value) and value >= 0


def controller(value):
    return isinstance(value, str) and CONTROLLER.fullmatch(value) is not None


def battle_rosters(rows):
    """Unknown when identities are missing; an observed empty list is known."""
    if not isinstance(rows, list):
        return None
    by_province = {}
    for row in rows:
        bid, pid, role, units = (row.get(k) for k in ("battle_id", "province_id", "role", "own_division_ids"))
        if (not positive_id(bid) or not positive_id(pid) or role not in ("attacker", "defender")
                or not isinstance(units, list) or not units or not all(positive_id(uid) for uid in units)):
            return None
        by_province.setdefault(str(pid), []).append([bid, role, sorted(set(units))])
    return {pid: sorted(battles) for pid, battles in by_province.items()}


def make_offer(observed, military, world, history, army_kinds):
    own_org = {str(row["id"]): row["organisation"] for row in observed["divisions"]
               if organisation(row.get("organisation"))}
    army = observed["army"]
    battles = battle_rosters(army.get("active_battles")) if (
        army.get("combat_observation_available") is True and not military.get("unmatched_native_unit_ids")) else None
    # Publish exact visible provinces, with candidate targets ahead of origins.
    targets = (action["args"].get("target") for kind, actions in observed["action_options"].items()
               if kind in army_kinds for action in actions)
    origins = (row["location"] for row in observed["divisions"])
    fought = map(int, battles or {})
    prior = (order.get("target") for record in reversed(history)
             for order in (record.get("maneuver_anchor") or {}).get("orders", []))
    provinces = {}
    for seq in (targets, prior, fought, origins):
        for pid in seq:
            if not positive_id(pid):
                continue
            label = world.get("provinces", {}).get(str(pid), {}).get("controller")
            if controller(label) and str(pid) not in provinces:
                provinces[str(pid)] = label
                if len(provinces) == 12:
                    break
        if len(provinces) == 12:
            break
    return {"organisation_by_unit": own_org, "battle_rosters": battles, "province_controllers": provinces}


def offer_brief(offer):
    return {
        "kinds": ([ORGANISATION] if offer["organisation_by_unit"] else [])
                 + ([BATTLES] if offer["battle_rosters"] else [])
                 + ([CONTROL] if offer["province_controllers"] else []),
        "organisation_unit_count": len(offer["organisation_by_unit"]),
        "battle_province_ids": sorted(map(int, offer["battle_rosters"] or {})),
        "province_controllers": offer["province_controllers"],
    }


PROMPT = (" 可选一条只给本国的变化提醒，写在密令顶层 wait_condition；不盯变化就省略。"
          "change_review_options 列出本轮可用类型；组织度先看 units 查询中的本国师实测 organisation（原值，不是百分比）。"
          '格式：{"kind":"division_organisation","unit_id":师ID,"op":"lte"或"gte","threshold":数值}；'
          '{"kind":"battle_roster_changed","province_id":本国参战省份ID}；{"kind":"province_control_changed","province_id":已列省份ID}。'
          "组织度只在越过阈值时提醒（本来已满足不会立刻停）；未知值不算变化。每个游戏小时检查，"
          "任一本国的条件触发可提前复议，原时间预算及公开中断照常；提醒不发新命令，也不公布他国的条件。")


def validate_condition(condition):
    kind = condition.get("kind") if isinstance(condition, dict) else None
    if not isinstance(kind, str) or kind not in KIND_FIELDS or set(condition) != KIND_FIELDS[kind]:
        raise ValueError("wait_condition must match one published change condition")
    if kind == ORGANISATION and (not positive_id(condition["unit_id"]) or condition["op"] not in ("lte", "gte")
                                 or not organisation(condition["threshold"])):
        raise ValueError("division_organisation needs an own unit, lte/gte and a nonnegative organisation value")
    if kind in (CONTROL, BATTLES) and not positive_id(condition["province_id"]):
        raise ValueError(f"{kind} needs one offered province ID")
    return kind


def seal(request, observed):
    offer = observed.get(OFFER)
    if offer is None:
        raise ValueError("this observation does not offer wait_condition")
    condition = request[FIELD]
    kind = validate_condition(condition)
    baseline = (offer["organisation_by_unit"].get(str(condition["unit_id"])) if kind == ORGANISATION
                else offer["province_controllers"].get(str(condition["province_id"])) if kind == CONTROL
                else (offer["battle_rosters"] or {}).get(str(condition["province_id"])))
    if baseline is None:
        raise ValueError("wait_condition has no verified own/current baseline in this observation")
    return {"date_raw": observed["date_raw"], "condition": deepcopy(condition), "baseline": deepcopy(baseline)}


def valid_value(kind, value):
    if kind == ORGANISATION:
        return organisation(value)
    if kind == CONTROL:
        return controller(value)
    if not isinstance(value, list) or any(
        not isinstance(row, list) or len(row) != 3 or not positive_id(row[0])
        or row[1] not in ("attacker", "defender") or not isinstance(row[2], list) or not row[2]
        or not all(positive_id(uid) for uid in row[2]) or row[2] != sorted(set(row[2])) for row in value
    ):
        return False
    return value == sorted(value) and len(value) == len({(row[0], row[1]) for row in value})


def validate_plan_conditions(conditions, tags):
    if not isinstance(conditions, dict) or not conditions or not set(conditions) <= tags:
        raise ValueError("wait_conditions must belong to the countries in the sealed plan")
    dates = set()
    for row in conditions.values():
        if (not isinstance(row, dict) or set(row) != {"date_raw", "condition", "baseline"}
                or not positive_id(row["date_raw"])):
            raise ValueError("sealed change condition needs its frozen native date and baseline")
        dates.add(row["date_raw"])
        if not valid_value(validate_condition(row["condition"]), row["baseline"]):
            raise ValueError("invalid wait_condition baseline")
    if len(dates) != 1:
        raise ValueError("sealed change conditions need one frozen date")


def needs_save(conditions):
    return any(row["condition"]["kind"] in (ORGANISATION, BATTLES) for row in conditions.values())


def settled_samples(conditions, samples):
    """Evaluate known, adjacent readings; an evidence gap never creates an edge."""
    prior, missed = {}, {tag: 0 for tag in conditions}
    for tag, row in conditions.items():
        prior[tag] = row["date_raw"], row["baseline"]
    reports = {}
    for sample in samples:
        date = sample["date_raw"]
        for tag, row in conditions.items():
            condition, baseline = row["condition"], row["baseline"]
            kind = condition["kind"]
            earlier_date, earlier = prior[tag]
            if date <= earlier_date:
                raise ValueError("change review samples must be in increasing game-hour order")
            missed[tag] += date - earlier_date - 1
            current = sample["values"][tag]
            if current is not None and not valid_value(kind, current):
                raise ValueError("invalid change review sample")
            if current is None:
                missed[tag] += 1
            if kind == ORGANISATION:
                compare = (lambda value: value <= condition["threshold"]) if condition["op"] == "lte" else (
                    lambda value: value >= condition["threshold"])
                crossed = (current is not None and earlier is not None and not compare(earlier) and compare(current))
                initially_met = compare(baseline)
            else:
                crossed = current is not None and earlier is not None and current != earlier
                initially_met = False
            triggered = crossed and date == earlier_date + 1
            reports[tag] = {"country": tag, "condition": condition, "baseline": baseline,
                            "date_raw": date, "previous": earlier, "previous_date_raw": earlier_date,
                            "current": current, "initially_satisfied": initially_met,
                            "missing_samples": missed[tag], "status": "triggered" if triggered else
                            "unavailable" if current is None else "not_triggered"}
            prior[tag] = date, current
    return reports


def load_save_samples(path, conditions, native_date):
    from army_actions import divisions, own_active_battles
    from parse_save import load_save

    relevant = {tag: row["condition"] for tag, row in conditions.items() if row["condition"]["kind"] != CONTROL}
    parsed = load_save(Path(path), list(relevant))
    if parsed.get("date") != native_date:
        raise ValueError("change review save date differs from paused native date")
    values = {}
    for tag, condition in relevant.items():
        own = parsed.get("countries", {}).get(tag)
        current = None
        if own is not None and condition["kind"] == ORGANISATION:
            row = divisions(own).get(condition["unit_id"], {})
            value = row.get("organisation")
            if row.get("logical_country", tag) == tag and organisation(value):
                current = value
        elif own is not None and "combat" in parsed:
            rosters = battle_rosters(own_active_battles(parsed, tag))
            if rosters is not None:
                current = rosters.get(str(condition["province_id"]), [])
        values[tag] = current
    return values


def sample_native(runner, controls, conditions):
    """Use existing native controller readback and one normal save per sampled hour."""
    from native_capture import _save_date, read_world

    date = runner.date_raw
    values = dict.fromkeys(conditions)
    evidence = {}
    if needs_save(conditions):
        basename = f"{SAVE_PREFIX}{runner.run_id}_{date}"
        path = Path(runner.save_dir) / (basename + ".hoi4")
        if path.exists():
            raise RuntimeError("change review sample save name already exists")
        saved = runner.save_named(basename, purpose=SAVE_PURPOSE)
        try:
            state = runner.country(runner.initial, ai_off=True)
            if state["played_index"] != state["country_index"]:
                raise RuntimeError("controller changed during change review sample")
            evidence["save"] = {"basename": basename, "bytes": saved["bytes"], "date": _save_date(state),
                                "retained": False}
            try:
                values.update(load_save_samples(path, conditions, evidence["save"]["date"]))
            except (OSError, ValueError) as error:
                evidence["save_read_error"] = str(error)
        finally:
            path.unlink()

    watched = {tag: row for tag, row in conditions.items() if row["condition"]["kind"] == CONTROL}
    if watched:
        witnesses = dict(controls)
        labels = {row["baseline"] for row in watched.values()}
        for label in sorted(labels - set(witnesses)):
            if re.fullmatch("[A-Z]{3}", label):
                witnesses[label] = runner.country(label)
        world = read_world(runner.game, runner.main_status, witnesses)
        for tag, row in watched.items():
            pid = row["condition"]["province_id"]
            label = world.get("provinces", {}).get(str(pid), {}).get("controller")
            values[tag] = label if controller(label) else None
        evidence["world"] = {"source": world["source"], "date_raw": world["date_raw"],
                             "province_controllers": {str(row["condition"]["province_id"]): values[tag]
                                                      for tag, row in watched.items()}}
    return values, evidence


def own_result(native, country):
    report = (native.get(REPORT) or {}).get(country)
    if report is not None and report.get("country") != country:
        raise ValueError("change review outcome belongs to another country")
    return deepcopy(report)


def audit_execution(audit, facts, plan, native, prefix, *, check_final_save,
                    conditions_override=None, prior_samples=()):
    """Rebuild private decisions from settled hourly facts and terminal save."""
    conditions = plan.get(PLAN, {}) if conditions_override is None else conditions_override
    samples = [row for row in facts if row["event"] == SAMPLE_EVENT]
    early = native.get("early_end") or {}
    if not conditions and not samples and REPORT not in native and early.get("reason") != BOUNDARY:
        return
    try:
        from native_capture import _save_date

        dates = {row["state"]["date_raw"]: row["state"] for row in facts if row["event"] == "clock_chunk"
                 and row["requested_hours"] == 1 and row["state"]["paused"] is True}
        session = next(row for row in facts if row["event"] == "session")
        saves = {row["basename"]: row for row in facts if row["event"] == SAVE_PURPOSE}
        controls = {tag: row["condition"]["province_id"] for tag, row in conditions.items()
                    if row["condition"]["kind"] == CONTROL}
        save_conditions = needs_save(conditions)
        checked_saves = set()
        for sample in samples:
            date, values, evidence = (sample[key] for key in ("date_raw", "values", "evidence"))
            if sample.get("visibility") != "clock_private" or set(values) != set(conditions) or date not in dates:
                raise ValueError("change sample lacks its private settled hour")
            if save_conditions:
                save = evidence["save"]
                basename = f"{SAVE_PREFIX}{session['run_id']}_{date}"
                receipt = saves[basename]
                if (save["basename"] != basename or save["retained"] is not False or save["bytes"] != receipt["bytes"]
                        or receipt["file_verified"] is not True or save["date"] != _save_date(dates[date])
                        or receipt["handler_ack"].get("basename") != basename
                        or receipt["handler_ack"].get("kind") != "native_save_ack"):
                    raise ValueError("change sample is not bound to its normal same-hour save")
                if "save_read_error" in evidence and any(values[tag] is not None for tag in conditions if tag not in controls):
                    raise ValueError("unavailable saved metrics must remain unknown")
                checked_saves.add(basename)
            if controls:
                world = evidence["world"]
                if (world["date_raw"] != date or world["source"].get("kind") != "native_read_only_memory"
                        or any(world["source"].get(key) != session[key] for key in ("pid", "creation_time"))
                        or world["province_controllers"] != {str(pid): values[tag] for tag, pid in controls.items()}):
                    raise ValueError("change sample is not bound to its paused province readback")
        if set(saves) != checked_saves:
            raise ValueError("change review save lacks its sample")
        if conditions_override is None:
            reports = settled_samples(conditions, samples)
        else:
            from private_review_clock import reports as private_reports
            reports = private_reports(conditions, list(prior_samples) + samples)
        triggered = {tag for tag, row in reports.items() if row["status"] == "triggered"}
        if triggered and reports[next(iter(triggered))]["date_raw"] != native["date_raw"]:
            raise ValueError("game ran past a private review trigger")
        if (not conditions or reports != native.get(REPORT)
                or early.get("reason") == BOUNDARY and (not triggered or early.get("details") is not None)):
            raise ValueError("private review outcome differs from the observed samples")
        if check_final_save and save_conditions and samples and samples[-1]["date_raw"] == native["date_raw"]:
            observed = load_save_samples(native["save"]["path"], conditions, samples[-1]["evidence"]["save"]["date"])
            if any(samples[-1]["values"][tag] is not None and value != samples[-1]["values"][tag]
                   for tag, value in observed.items()):
                raise ValueError("terminal normal save disagrees with the change sample")
    except (KeyError, TypeError, ValueError, OSError, StopIteration) as error:
        audit.add(prefix + ":private_change_review", False, detail=str(error))
    else:
        audit.add(prefix + ":private_change_review", True)
