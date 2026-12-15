"""Normal owned army invasion routes through the game's original naval plan commands."""
from native_special_plan_identity import (
    _army, _number, _ordered_handles, _plans, created_order, member_identities, own_plan_state,
)

OPERATION = "native_army_amphibious_v1"
FLAG = "native_army_amphibious"
BLOCK = "army_amphibious_native"
CREATE = "army.plan.amphibious.create"
SOURCE = "army.plan.amphibious.source.set"
ADD = "army.plan.amphibious.target.add"
REMOVE = "army.plan.amphibious.target.remove"
EXECUTION = "army.plan.amphibious.execution.set"
DELETE = "army.plan.amphibious.delete"
PROPOSALS = {
    CREATE: {"group_handle", "source_port_id", "unit_handles"},
    SOURCE: {"group_handle", "order_id", "source_port_id"},
    ADD: {"group_handle", "order_id", "target_province_id"},
    REMOVE: {"group_handle", "order_id", "target_province_id"},
    EXECUTION: {"group_handle", "order_id", "enabled"},
    DELETE: {"group_handle", "order_id"},
}
FIELDS = {kind: target | {"expected_date", "before"} for kind, target in PROPOSALS.items()}


def ready(caps):
    return (isinstance(caps, dict) and caps.get("operation") == OPERATION
            and all(caps.get(key) is True for key in ("ok", "ready", "normal_command_queue",
                                                       "plan_source", "plan_targets", "plan_delete", "plan_execution")))


def _provinces(provinces):
    if (not isinstance(provinces, list) or any(type(item) is not int or item <= 0 for item in provinces)
            or len(provinces) != len(set(provinces))):
        raise ValueError("invalid or duplicate province identity")
    return provinces


def _route(plan):
    _number(plan["source_port_id"], 0)
    _provinces(plan["target_province_ids"])


def state(block, tag, date=None):
    return own_plan_state(block, tag, date, OPERATION, _route)


def _selection(kind, args, before):
    army = _army(before, args["group_handle"])
    if kind == CREATE:
        selected = _ordered_handles(args["unit_handles"])
        if not selected or set(selected) - set(army["selectable_unit_handles"]):
            raise ValueError("choose this army's original invasion-eligible divisions")
        return "create", 0, 0, _number(args["source_port_id"], 1), [], False, selected
    order = _number(args["order_id"], 1)
    plan = _plans(army).get(order)
    if not plan:
        raise ValueError("choose an exact existing invasion plan")
    old_source, old_targets, active = plan["source_port_id"], plan["target_province_ids"], plan["executing"]
    if kind == EXECUTION:
        enabled = args["enabled"]
        if (type(enabled) is not bool or enabled == active
                or (enabled and (not old_source or not old_targets or not plan["assigned_unit_handles"]))):
            raise ValueError("enable a complete plan with assigned divisions, or stop an active one")
        return "execution", order, old_source, 0, old_targets, active, []
    if active:
        raise ValueError("stop the invasion plan before editing or deleting it")
    if kind == SOURCE:
        source = _number(args["source_port_id"], 1)
        if source == old_source:
            raise ValueError("choose another departure port")
        return "source", order, old_source, source, old_targets, active, []
    if kind in (ADD, REMOVE):
        province = _number(args["target_province_id"], 1)
        if (province in old_targets) != (kind == REMOVE):
            raise ValueError("add a new target or remove an existing one")
        return ("add" if kind == ADD else "remove"), order, old_source, province, old_targets, active, []
    if kind == DELETE:
        return "delete", order, old_source, 0, old_targets, active, []
    raise ValueError("unknown invasion action")


def bind(kind, target, block, tag, date):
    if kind not in FIELDS or target.keys() != PROPOSALS[kind] or not ready(block.get("capabilities")):
        raise ValueError("requires the explicit original invasion domain and fields")
    previous = state(block, tag, date)
    args = {**target, "before": previous, "expected_date": date}
    _, order, _, province, _, _, selected = _selection(kind, args, previous)
    group = args["group_handle"]
    if kind in (CREATE, SOURCE) and province not in block.get("ports", {}).get(group, ()):
        raise ValueError("select a departure port from the original port directory")
    if kind == ADD and province not in block.get("targets", {}).get(f"{group}:{order}", ()):
        raise ValueError("select a landing province from the plan's original target directory")
    if kind == CREATE:
        args["unit_handles"] = selected
    return args


def payload(tag, kind, args, *, build=False):
    if kind not in FIELDS or args.keys() != FIELDS[kind]:
        raise ValueError("wrong frozen invasion plan fields")
    prior = state({"state": args["before"]}, tag, args["expected_date"])
    verb, order, origin, value, targets, _, selected = _selection(kind, args, prior)
    action = "build" if build else "normalPost"
    route = ",".join(str(province) for province in targets) or "-"
    selection = str(int(args["enabled"])) if kind == EXECUTION else ",".join(selected) or "-"
    return OPERATION, f"{action} {tag} {prior['date_raw']} {args['group_handle']} {verb} {order} {origin} {value} {route} {selection}"


def baseline(kind, args, observed):
    before = args["before"]
    group = args["group_handle"]
    if (observed["country"] != before["country"] or observed["date_raw"] != args["expected_date"]
            or before["memberships"] != observed["memberships"] or _army(before, group) != _army(observed, group)):
        raise ValueError("current army membership or exact invasion plan changed before Post")
    _selection(kind, args, observed)


def resources(kind, args):
    group = _army(args["before"], args["group_handle"])
    divisions = args["unit_handles"] if kind == CREATE else _plans(group)[args["order_id"]]["assigned_unit_handles"]
    return [("army.organization", None), ("army.plan", None)] + [("division.order", int(unit, 16) >> 32) for unit in divisions]


def receipt_ready(receipt, kind, args, *, posted):
    if not isinstance(receipt, dict):
        return False
    before = args["before"]
    verb, order, origin, value, targets, active, selected = _selection(kind, args, before)
    expected = dict(ok=True, operation=OPERATION, country=before["country"], date_raw=args["expected_date"],
                    paused=True, played=True, group_handle=args["group_handle"], verb=verb,
                    order_id=order, before_source_port_id=origin, value=value, before_targets=targets,
                    before_executing=active, selected_unit_handles=selected, constructed_verified=True,
                    can_execute=True, posted=posted, queue_accepted=posted, plan_effect=None)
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
        _, order, _, value, destinations, _, selected = _selection(kind, args, prior)
        expected = _plans(_army(prior, group))
        actual = _plans(_army(current, group))
        if after_clock:
            if current["date_raw"] <= args["expected_date"]:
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
            expected[order] = dict(order_id=order, source_port_id=value, target_province_ids=[],
                                   executing=False, assigned_unit_handles=selected)
        elif kind == DELETE:
            del expected[order]
        else:
            change = expected[order].copy()
            if kind == SOURCE:
                change["source_port_id"] = value
            if kind == ADD:
                change["target_province_ids"] = [*destinations, value]
            if kind == REMOVE:
                change["target_province_ids"] = [province for province in destinations if province != value]
            if kind == EXECUTION:
                change["executing"] = args["enabled"]
            expected[order] = change
        return actual.get(order) == expected.get(order) if after_clock else actual == expected
    except (KeyError, TypeError, ValueError):
        return False


def collect(call, tag, raw, capabilities):
    block = {"capabilities": capabilities, "state": raw}
    if capabilities is None:
        return block
    value = state(block, tag)
    date = value["date_raw"]

    def choices(wire, group, field, order=None):
        reply = call(OPERATION, wire)
        if (reply.get("operation") != OPERATION or reply.get("country") != tag or reply.get("date_raw") != date
                or reply.get("group_handle") != group or any(reply.get(k) is not True for k in ("ok", "played", "paused"))
                or (order is not None and reply.get("order_id") != order)):
            raise ValueError("original invasion directory has the wrong frozen identity")
        return _provinces(reply[field])

    ports, targets = {}, {}
    for army in value["armies"]:
        group = army["group_handle"]
        if army["selectable_unit_handles"] or any(not plan["executing"] for plan in army["plans"]):
            ports[group] = choices(f"ports {tag} {date} {group}", group, "source_port_ids")
        for plan in army["plans"]:
            if not plan["executing"] and plan["source_port_id"]:
                order = plan["order_id"]
                targets[f"{group}:{order}"] = choices(f"targets {tag} {date} {group} {order}",
                                                       group, "target_province_ids", order)
    block.update(ports=ports, targets=targets)
    return block


READINESS_OPERATION = "native_army_amphibious_readiness_v1"


def readiness_ready(status):
    return (isinstance(status, dict) and status.get("operation") == READINESS_OPERATION
            and all(status.get(key) is True for key in ("ok", "ready", "read_only")))


def collect_readiness(call, block, tag, date):
    raw = call(READINESS_OPERATION, f"list {tag} {date}")
    if (raw.get("operation") != READINESS_OPERATION or raw.get("country") != tag or raw.get("date_raw") != date
            or any(raw.get(key) is not True for key in ("ok", "paused", "played"))
            or not isinstance(raw.get("plans"), list)):
        raise ValueError("readiness must match the current paused player's plan inventory")
    captured = state(block, tag, date)
    plans = {(army["group_handle"], plan["order_id"]): plan
             for army in captured["armies"] for plan in army["plans"]}
    found = {}
    for row in raw["plans"]:
        key = (row["group_handle"], row["order_id"])
        plan = plans.get(key)
        units = row["assigned_units"]
        if (not plan or key in found
                or any(row[name] != plan[name] for name in ("source_port_id", "target_province_ids", "executing"))
                or [unit["unit_handle"] for unit in units] != plan["assigned_unit_handles"]):
            raise ValueError("readiness does not identify the same frozen plan and selected divisions")
        if (row["preparation_scale_per_hour"] != 100000
                or any(type(row[name]) is not int or row[name] < 0 for name in (
                    "preparation_progress_raw", "preparation_required_hours", "convoys_required", "convoys_reserved"))
                or any(type(row[name]) is not bool for name in (
                    "preparation_ready", "convoys_ready", "all_assigned_at_start", "stock_ready"))
                or (row["stock_sea_zone_gate"] is not None and type(row["stock_sea_zone_gate"]) is not bool)
                or any(type(unit["province_id"]) is not int or unit["province_id"] < 0 or type(unit["at_start"]) is not bool
                       for unit in units)):
            raise ValueError("invalid original readiness fields")
        found[key] = {
            "id": f"{key[0]}:{key[1]}", **row, "country": tag, "date_raw": date,
            "preparation_hours": row["preparation_progress_raw"] / row["preparation_scale_per_hour"],
        }
    if found.keys() != plans.keys():
        raise ValueError("incomplete original readiness inventory")
    return [found[key] for key in plans]


def own_transport_records(parsed, tag, unit_handles):
    """Normal saved transports for named own divisions, independent of plan activation."""
    from army_actions import items, many
    own = parsed["countries"][tag]
    recorded = {}
    for row in many(own.get("strategic_navy", {}).get("naval_transport")):
        if row.get("country") != tag:
            continue
        identity = row.get("id", {})
        if type(identity.get("id")) is not int or type(identity.get("type")) is not int:
            continue
        for unit in many(row.get("unit")):
            if type(unit.get("id")) is not int or type(unit.get("type")) is not int:
                continue
            handle = hex(unit["id"] << 32 | unit["type"])
            if handle not in unit_handles:
                continue
            if handle in recorded:
                raise ValueError("two live saved transport records name the same division")
            recorded[handle] = {
                "unit_handle": handle, "transport_handle": hex(identity["id"] << 32 | identity["type"]),
                "destination_province_ids": items(row.get("target_provinces")), "path": items(row.get("path")),
            }
    return recorded


def project_saved_routes(parsed, block, tag, date):
    """Only present saved logistics facts for the same owned native plan."""
    from army_actions import armies, items, many
    from show_context import native_date_hours

    if native_date_hours(parsed["date"]) != date:
        raise ValueError("invasion route save is from a different hour")
    native = state(block, tag, date)
    registered = armies(parsed["countries"][tag])
    result = {}
    selected = {handle for army in native["armies"] for plan in army["plans"] for handle in plan["assigned_unit_handles"]}
    transports = own_transport_records(parsed, tag, selected)
    for army in native["armies"]:
        handle = army["group_handle"]
        group = registered.get(int(handle, 16) >> 32, {})
        if group.get("id", {}).get("type") != 53:
            continue
        for plan in army["plans"]:
            identity = plan["order_id"]
            matches = [row for row in many(group.get("order_instance"))
                       if isinstance(row, dict) and row.get("type") == 3 and row.get("instance_id") == identity]
            if len(matches) != 1:
                continue
            saved = matches[0]
            members = [hex(row["id"] << 32 | row["type"]) for row in many(saved.get("scheduled_member"))]
            if (saved.get("invasion_source", 0) != plan["source_port_id"]
                    or items(saved.get("path")) != plan["target_province_ids"]
                    or sorted(members, key=lambda value: int(value, 16)) != plan["assigned_unit_handles"]
                    or saved.get("can_execute", 0) != int(plan["executing"])):
                continue
            count = saved.get("convoys", {}).get("total")
            route_flag = saved.get("route_is_ok")
            result[f"{handle}:{identity}"] = {
                "convoys_required": count if type(count) is int and count >= 0 else None,
                "recorded_route_ok": route_flag if type(route_flag) is bool else None,
                "associated_transports": [transports[unit] for unit in plan["assigned_unit_handles"] if unit in transports
                                          and set(transports[unit]["destination_province_ids"]) & set(plan["target_province_ids"])],
                "evidence": "matching_native_plan_in_normal_save",
            }
    return result


def collections(block, tag, date):
    value = state(block, tag, date)
    choices, plans, destinations = [], [], []
    for army in value["armies"]:
        group = army["group_handle"]
        ports = block.get("ports", {}).get(group, [])
        if army["selectable_unit_handles"] or ports:
            choices.append({"id": group, "group_handle": group, "unit_handles": army["selectable_unit_handles"],
                            "source_port_ids": ports})
        for plan in army["plans"]:
            key = f"{group}:{plan['order_id']}"
            plans.append({"id": key, "group_handle": group, **plan,
                          "saved_route_status": block.get("saved_routes", {}).get(key)})
            for province in block.get("targets", {}).get(key, []):
                destinations.append({"id": f"{key}:{province}", "group_handle": group, "order_id": plan["order_id"],
                                     "target_province_id": province})
    result = {"native_amphibious_candidates": choices, "native_amphibious_plans": plans,
              "native_amphibious_targets": destinations}
    if "readiness" in block:
        result["native_amphibious_readiness"] = block["readiness"]
    return result
