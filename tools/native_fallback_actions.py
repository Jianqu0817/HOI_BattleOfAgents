"""Draw ordinary fallback lines in the current player's controlled land."""
from native_special_plan_identity import (
    _army, _number, _ordered_handles, _plans, created_order, member_identities, own_plan_state,
)

OPERATION = "native_army_fallback_v1"
FLAG = "native_army_fallback"
BLOCK = "army_fallback_native"
CREATE = "army.plan.fallback.create"
REPLACE = "army.plan.fallback.replace_group"
DELETE = "army.plan.fallback.delete"
PROPOSALS = {
    CREATE: {"group_handle", "province_ids", "unit_handles"},
    REPLACE: {"group_handle", "old_root_ids", "province_ids", "unit_handles"},
    DELETE: {"group_handle", "order_id"},
}
FIELDS = {kind: keys | {"expected_date", "before"} for kind, keys in PROPOSALS.items()}
CREATING = {CREATE, REPLACE}


def ready(caps):
    return (isinstance(caps, dict) and caps.get("operation") == OPERATION
            and all(caps.get(key) is True for key in ("ok", "ready", "normal_command_queue",
                                                      "create", "replace_group_lines", "delete")))


def _ids(values):
    if (not isinstance(values, list) or not values
            or any(type(value) is not int or value < 1 for value in values)
            or len(values) != len(set(values))):
        raise ValueError("choose distinct positive province or order IDs")
    return values


def _route(plan):
    _ids(plan["province_ids"])
    if not isinstance(plan["segments"], list):
        raise ValueError("missing stock segments")
    _ids([segment["order_id"] for segment in plan["segments"]])
    covered = set()
    assigned = set()
    for segment in plan["segments"]:
        covered.update(_ids(segment["province_ids"]))
        assigned.update(_ordered_handles(segment["assigned_unit_handles"]))
    if covered != set(plan["province_ids"]) or assigned != set(plan["assigned_unit_handles"]):
        raise ValueError("fallback geometry or assignments disagree with the stock segments")


def state(block, tag, date=None):
    value = own_plan_state(block, tag, date, OPERATION, _route)
    for army in value["armies"]:
        if type(army.get("replace_only_fallback")) is not bool:
            raise ValueError("missing stock whole-army replacement scope")
        _members = {unit["unit_handle"] for unit in value["memberships"] if unit["group_handle"] == army["group_handle"]}
        order_ids = []
        for plan in army["plans"]:
            order_ids += [plan["order_id"], *(segment["order_id"] for segment in plan["segments"])]
            if set(plan["assigned_unit_handles"]) - _members:
                raise ValueError("only this army's divisions can be on its fallback lines")
        if order_ids:
            _ids(order_ids)
    return value


def _selection(kind, args, before):
    army = _army(before, args["group_handle"])
    plans = _plans(army)
    if kind == DELETE:
        order = _number(args["order_id"], 1)
        if order not in plans:
            raise ValueError("choose the exact root of an existing fallback line")
        return "delete", [order], [], []
    provinces = _ids(args["province_ids"])
    selected = _ordered_handles(args["unit_handles"])
    offered = set(army["selectable_unit_handles"])
    if kind == REPLACE:
        old_ids = sorted(_ids(args["old_root_ids"]))
        if not army["replace_only_fallback"] or set(old_ids) != plans.keys():
            raise ValueError("replacement must name every old root and cannot remove unrelated orders")
        for plan in plans.values():
            offered.update(plan["assigned_unit_handles"])
        if len(plans) == 1:
            plan = plans[old_ids[0]]
            if plan["province_ids"] == provinces and plan["assigned_unit_handles"] == selected:
                raise ValueError("choose a different fallback line or assignment")
    else:
        old_ids = []
        if any(plan["province_ids"] == provinces for plan in plans.values()):
            raise ValueError("a fallback line already has this ordered route")
    if set(selected) - offered:
        raise ValueError("choose selectable divisions of this exact army, or an empty line")
    return "replace" if kind == REPLACE else "create", old_ids, provinces, selected


def bind(kind, target, block, tag, date):
    if kind not in FIELDS or target.keys() != PROPOSALS[kind] or not ready(block.get("capabilities")):
        raise ValueError("requires opt-in fallback line controls and the exact action fields")
    before = state(block, tag, date)
    args = {**target, "before": before, "expected_date": date}
    _, old_ids, _, selected = _selection(kind, args, before)
    if kind in CREATING:
        args["unit_handles"] = selected
    if kind == REPLACE:
        args["old_root_ids"] = old_ids
    return args


def payload(tag, kind, args, *, build=False):
    if kind not in FIELDS or args.keys() != FIELDS[kind]:
        raise ValueError("wrong frozen fallback action fields")
    before = state({"state": args["before"]}, tag, args["expected_date"])
    verb, old_ids, provinces, selected = _selection(kind, args, before)
    encode = lambda values: ",".join(map(str, values)) or "-"
    action = "build" if build else "normalPost"
    return OPERATION, (f"{action} {tag} {args['expected_date']} {args['group_handle']} {verb} "
                       f"{encode(old_ids)} {encode(provinces)} {encode(selected)}")


def baseline(kind, args, observed):
    before = args["before"]
    if (observed["country"] != before["country"] or observed["date_raw"] != args["expected_date"]
            or observed["memberships"] != before["memberships"]
            or _army(observed, args["group_handle"]) != _army(before, args["group_handle"])):
        raise ValueError("current membership or fallback plans changed before Post")
    _selection(kind, args, observed)


def resources(kind, args):
    prior = _plans(_army(args["before"], args["group_handle"]))
    _, old_ids, _, chosen = _selection(kind, args, args["before"])
    units = set(chosen)
    for root in old_ids:
        units.update(prior[root]["assigned_unit_handles"])
    return [("army.organization", None), ("army.plan", None)] + [
        ("division.order", int(unit, 16) >> 32) for unit in sorted(units)]


def receipt_ready(receipt, kind, args, *, posted):
    if not isinstance(receipt, dict):
        return False
    before = args["before"]
    verb, old_ids, provinces, units = _selection(kind, args, before)
    expected = dict(ok=True, operation=OPERATION, country=before["country"], date_raw=args["expected_date"],
                    paused=True, played=True, group_handle=args["group_handle"], verb=verb,
                    old_root_ids=old_ids, province_ids=provinces, selected_unit_handles=units,
                    constructed_verified=True, can_execute=True, posted=posted, queue_accepted=posted, plan_effect=None)
    return all(key in receipt and type(receipt[key]) is type(value) and receipt[key] == value
               for key, value in expected.items())


def build_ready(receipt, kind, args):
    return receipt_ready(receipt, kind, args, posted=False)


def effect(kind, args, current, *, before=None, after_clock=False, created_order_id=None):
    try:
        prior = args["before"]
        group = args["group_handle"]
        if current["country"] != prior["country"]:
            return False
        _, removed, provinces, selected = _selection(kind, args, prior)
        previous = _plans(_army(prior, group))
        actual = _plans(_army(current, group))
        if after_clock:
            if current["date_raw"] <= args["expected_date"]:
                return False
        else:
            if before is not None:
                baseline(kind, args, before)
            if (current["date_raw"] != args["expected_date"] or current["memberships"] != prior["memberships"]
                    or {row["group_handle"]: row["plans"] for row in current["armies"] if row["group_handle"] != group}
                    != {row["group_handle"]: row["plans"] for row in prior["armies"] if row["group_handle"] != group}):
                return False
        if any(root in actual for root in removed):
            return False
        created = None
        if kind in CREATING:
            created = created_order_id if after_clock else created_order(args, current)
            if created is None or created in previous:
                return False
            new = actual.get(created)
            if not new or new["province_ids"] != provinces or new["assigned_unit_handles"] != selected:
                return False
        if after_clock:
            return True
        return ({root: plan for root, plan in actual.items() if root != created}
                == {root: plan for root, plan in previous.items() if root not in removed})
    except (KeyError, TypeError, ValueError):
        return False


def collections(block, tag, date):
    value = state(block, tag, date)
    candidates, plans = [], []
    for army in value["armies"]:
        group = army["group_handle"]
        candidates.append({"id": group, "group_handle": group,
                           "unit_handles": army["selectable_unit_handles"],
                           "may_replace_all_lines": bool(army["plans"]) and army["replace_only_fallback"],
                           "root_ids": [plan["order_id"] for plan in army["plans"]]})
        for plan in army["plans"]:
            plans.append({"id": f"{group}:{plan['order_id']}", "group_handle": group,
                          **{key: field for key, field in plan.items() if key != "executing"}})
    return {"native_fallback_candidates": candidates, "native_fallback_plans": plans}
