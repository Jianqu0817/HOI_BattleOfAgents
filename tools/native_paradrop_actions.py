"""Own stock paradrop plans: choose an airfield, set a target, or remove one plan."""
from native_special_plan_identity import _army, _number, _ordered_handles, _plans, created_order, member_identities, own_plan_state

OPERATION = "native_army_paradrop_v1"
CREATE = "army.plan.paradrop.create"
TARGET = "army.plan.paradrop.target.set"
DELETE = "army.plan.paradrop.delete"
EXECUTION = "army.plan.paradrop.execution.set"
PROPOSALS = {
    CREATE: {"group_handle", "source_province_id", "unit_handles"},
    TARGET: {"group_handle", "order_id", "target_province_id"},
    DELETE: {"group_handle", "order_id"},
    EXECUTION: {"group_handle", "order_id", "enabled"},
}
FIELDS = {kind: target | {"expected_date", "before"} for kind, target in PROPOSALS.items()}


def ready(status, kind=None):
    return (isinstance(status, dict) and status.get("operation") == OPERATION
            and all(status.get(key) is True for key in ("ok", "ready", "normal_command_queue",
                                                         "plan_source", "plan_target", "plan_delete"))
            and (kind != EXECUTION or status.get("plan_execution") is True))


def _route(plan):
    _number(plan["source_province_id"], 0)
    _number(plan["target_province_id"], 0)


def state(block, tag, date=None):
    return own_plan_state(block, tag, date, OPERATION, _route)


def _selection(kind, args, original):
    group = _army(original, args["group_handle"])
    if kind == CREATE:
        selected = _ordered_handles(args["unit_handles"])
        if not selected or set(selected) - set(group["selectable_unit_handles"]):
            raise ValueError("choose this army's original paradrop-eligible divisions")
        return "create", 0, _number(args["source_province_id"], 1), 0, 0, selected
    order = _number(args["order_id"], 1)
    plan = next((row for row in group["plans"] if row["order_id"] == order), None)
    if not plan or not plan["source_province_id"]:
        raise ValueError("choose an exact paradrop plan")
    old = plan["target_province_id"]
    if kind == EXECUTION:
        enabled = args["enabled"]
        if type(enabled) is not bool or plan["executing"] == enabled or (enabled and (not old or not plan["assigned_unit_handles"])):
            raise ValueError("set a different execution state; enabling needs a target and assigned divisions")
        return "execution", order, plan["source_province_id"], old, old, []
    if plan["executing"]:
        raise ValueError("stop the plan before editing or deleting it")
    if kind == TARGET:
        target = _number(args["target_province_id"], 0)
        if target == old:
            raise ValueError("choose a different target, or clear an existing target with 0")
        return "target", order, plan["source_province_id"], old, target, []
    if kind == DELETE:
        return "delete", order, plan["source_province_id"], old, 0, []
    raise ValueError("invalid paradrop action")


def bind(kind, target, block, tag, date):
    if kind not in FIELDS or target.keys() != PROPOSALS[kind] or not ready(block.get("capabilities"), kind):
        raise ValueError("choose one original paradrop action with its offered parameters")
    prior = state(block, tag, date)
    args = {**target, "expected_date": date, "before": prior}
    verb, _, source, _, _, selected = _selection(kind, args, prior)
    if verb == "create":
        if source not in block.get("sources", {}).get(args["group_handle"], ()):
            raise ValueError("choose an airfield from the army's native source directory")
        args["unit_handles"] = selected
    return args


def payload(tag, kind, args, *, build=False):
    if kind not in FIELDS or args.keys() != FIELDS[kind]:
        raise ValueError("wrong frozen paradrop fields")
    prior = state({"state": args["before"]}, tag, args["expected_date"])
    verb, order, source, old_target, target, selected = _selection(kind, args, prior)
    action = "build" if build else "normalPost"
    selection = str(int(args["enabled"])) if kind == EXECUTION else ",".join(selected) or "-"
    return (OPERATION, f"{action} {tag} {prior['date_raw']} {args['group_handle']} {verb} "
                       f"{order} {source} {old_target} {target} {selection}")


def baseline(kind, args, current):
    prior = args["before"]
    if (current["country"] != prior["country"] or current["date_raw"] != args["expected_date"]
            or current["memberships"] != prior["memberships"]
            or _army(prior, args["group_handle"]) != _army(current, args["group_handle"])):
        raise ValueError("current army membership or selected paradrop plans changed before Post")
    _selection(kind, args, current)


def resources(kind, args):
    group = _army(args["before"], args["group_handle"])
    affected = [("army.organization", None), ("army.plan", None)]
    if kind == CREATE:
        divisions = args["unit_handles"]
    else:
        plan = next(row for row in group["plans"] if row["order_id"] == args["order_id"])
        divisions = plan["assigned_unit_handles"]
    return affected + [("division.order", int(handle, 16) >> 32) for handle in divisions]


def receipt_ready(receipt, kind, args, *, posted):
    if not isinstance(receipt, dict):
        return False
    prior = args["before"]
    verb, order, source, old_target, target, selected = _selection(kind, args, prior)
    expected = dict(ok=True, operation=OPERATION, country=prior["country"], date_raw=args["expected_date"],
                    paused=True, played=True, group_handle=args["group_handle"], verb=verb, order_id=order,
                    source_province_id=source, before_target_province_id=old_target, target_province_id=target,
                    unit_handles=selected, constructed_verified=True, can_execute=True, posted=posted,
                    queue_accepted=posted, plan_effect=None)
    if kind == EXECUTION:
        expected["execution_enabled"] = args["enabled"]
    return all(key in receipt and type(receipt[key]) is type(value) and receipt[key] == value
               for key, value in expected.items())


def build_ready(receipt, kind, args):
    return receipt_ready(receipt, kind, args, posted=False)


def effect(kind, args, current, *, before=None, after_clock=False, created_order_id=None):
    try:
        prior = args["before"]
        if current["country"] != prior["country"]:
            return False
        group = args["group_handle"]
        _, order, source, _, target, selected = _selection(kind, args, prior)
        original = _plans(_army(prior, group))
        actual = _plans(_army(current, group))
        if after_clock:
            if current["date_raw"] <= args["expected_date"]:
                return False
            if kind == CREATE and created_order_id is None:
                return False
        else:
            if before is not None:
                baseline(kind, args, before)
            if current["date_raw"] != args["expected_date"] or current["memberships"] != prior["memberships"]:
                return False
        if kind == CREATE:
            order = created_order_id if after_clock else created_order(args, current)
            if order is None:
                return False
            desired = dict(order_id=order, source_province_id=source, target_province_id=0,
                           executing=False, assigned_unit_handles=selected)
            original[order] = desired
        elif kind == TARGET:
            original[order] = {**original[order], "target_province_id": target}
        elif kind == EXECUTION:
            original[order] = {**original[order], "executing": args["enabled"]}
        else:
            del original[order]
        if after_clock:
            return actual.get(order) == original.get(order)
        return actual == original
    except (KeyError, TypeError, ValueError):
        return False


def collect(call, tag, raw, capabilities):
    block = {"capabilities": capabilities, "state": raw}
    if capabilities is not None:
        sources = {}
        value = state(block, tag)
        for army in value["armies"]:
            group = army["group_handle"]
            if not army["selectable_unit_handles"]:
                continue
            reply = call(OPERATION, f"sources {tag} {value['date_raw']} {group}")
            if (reply.get("ok") is not True or reply.get("operation") != OPERATION or reply.get("country") != tag
                    or reply.get("date_raw") != value["date_raw"] or reply.get("paused") is not True):
                raise ValueError("paradrop airfield response is not the frozen actor and date")
            ids = reply["source_province_ids"]
            if (not isinstance(ids, list) or any(type(province) is not int or province <= 0 for province in ids)
                    or sorted(set(ids)) != ids):
                raise ValueError("invalid original paradrop airfield identities")
            sources[group] = ids
        block["sources"] = sources
    return block


def collections(block, tag, date):
    value = state(block, tag, date)
    candidates, plans, readiness = [], [], []
    for army in value["armies"]:
        group = army["group_handle"]
        sources = block.get("sources", {}).get(group, [])
        if army["selectable_unit_handles"]:
            readiness.append({"id": group, "group_handle": group, "country": tag, "date_raw": date,
                              "selectable_division_count": len(army["selectable_unit_handles"]),
                              "offered_source_count": len(sources),
                              "source_status": "available" if sources else "no_stock_eligible_source"})
        if army["selectable_unit_handles"] and sources:
            candidates.append({"id": group, "group_handle": group, "country": tag, "date_raw": date,
                               "unit_handles": army["selectable_unit_handles"], "source_province_ids": sources})
        plans.extend({"id": f"{group}:{row['order_id']}", "group_handle": group,
                      "country": tag, "date_raw": date, **row} for row in army["plans"])
    return {"native_paradrop_candidates": candidates, "native_paradrop_plans": plans,
            "native_paradrop_readiness": readiness}
