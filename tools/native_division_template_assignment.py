"""Change deployed divisions to an existing own template through the original command."""
from copy import deepcopy

from native_army_motorization import _handle

OPERATION = "native_division_template_assignment_v1"
KIND = "division.template.assign"
FLAG = "native_division_template_assignment"
BLOCK = "division_template_assignment_native"
PROPOSALS = {KIND: {"unit_handles", "template_handle"}}
FIELDS = {KIND: PROPOSALS[KIND] | {"expected_date", "before"}}
UNIT_TYPES = {51, 0x1269}
ROW_FIELDS = {"unit_handle", "primary_template_handle", "secondary_template_handle"}


def ready(caps):
    return (isinstance(caps, dict) and caps.get("operation") == OPERATION
            and all(caps.get(key) is True for key in
                    ("ok", "ready", "normal_command_queue", "stock_deployed_template_assignment")))


def state(block, tag, date=None):
    raw = block.get("state")
    if (not isinstance(raw, dict) or raw.get("operation") != OPERATION or raw.get("country") != tag
            or any(raw.get(key) is not True for key in ("ok", "paused", "played"))
            or type(raw.get("date_raw")) is not int or raw["date_raw"] <= 0
            or (date is not None and raw["date_raw"] != date)
            or not isinstance(raw.get("templates"), list) or not isinstance(raw.get("units"), list)):
        raise ValueError("assignment requires this country's paused template and division inventory")
    value = deepcopy(raw)
    templates, units = set(), set()
    for entry in value["templates"]:
        ident = _handle(entry["template_handle"], {52})
        if ident in templates or not isinstance(entry.get("name"), str):
            raise ValueError("invalid or duplicate template identity")
        templates.add(ident)
    for entry in value["units"]:
        if entry.keys() != ROW_FIELDS:
            raise ValueError("incomplete deployed template link")
        ident = _handle(entry["unit_handle"], UNIT_TYPES)
        if ident in units:
            raise ValueError("duplicate deployed division")
        units.add(ident)
        for field in ("primary_template_handle", "secondary_template_handle"):
            if entry[field] != "0x0":
                _handle(entry[field], {52})
    value["templates"].sort(key=lambda row: int(row["template_handle"], 16))
    value["units"].sort(key=lambda row: int(row["unit_handle"], 16))
    return value


def member_identities(value):
    return {(h >> 32, h) for h in (int(row["unit_handle"], 16) for row in value["units"])}


def _units(value):
    return {row["unit_handle"]: row for row in value["units"]}


def _selection(args, before):
    target = _handle(args["template_handle"], {52})
    if target not in {row["template_handle"] for row in before["templates"]}:
        raise ValueError("choose an existing owned template")
    listed = args["unit_handles"]
    if not isinstance(listed, list) or not listed:
        raise ValueError("choose at least one existing own division")
    ids = sorted((_handle(ident, UNIT_TYPES) for ident in listed), key=lambda value: int(value, 16))
    units = _units(before)
    if len(ids) != len(set(ids)) or any(ident not in units for ident in ids):
        raise ValueError("duplicate or foreign division")
    rows = [units[ident] for ident in ids]
    if any(row["primary_template_handle"] == target for row in rows):
        raise ValueError("choose divisions that do not already use this template")
    return rows


def bind(kind, target, block, tag, date):
    if kind != KIND or target.keys() != PROPOSALS[KIND] or not ready(block.get("capabilities")):
        raise ValueError("explicit division template assignment capability and fields required")
    previous = state(block, tag, date)
    args = {**target, "before": previous, "expected_date": date}
    args["unit_handles"] = [unit["unit_handle"] for unit in _selection(args, previous)]
    return args


def payload(tag, kind, args, *, build=False):
    if kind != KIND or args.keys() != FIELDS[KIND]:
        raise ValueError("wrong frozen assignment fields")
    date = args["expected_date"]
    before = state({"state": args["before"]}, tag, date)
    selected = _selection(args, before)
    verb = "build" if build else "normalPost"
    wire = ",".join(row["unit_handle"] + ":" + row["primary_template_handle"] for row in selected)
    payload = f"{verb} {tag} {date} {args['template_handle']} {wire}"
    if len(payload) + 128 > 65536:
        raise ValueError("selected divisions exceed one original bridge request")
    return OPERATION, payload


def baseline(kind, args, seen):
    if kind != KIND or seen != args["before"]:
        raise ValueError("complete deployed template baseline changed")
    _selection(args, seen)


def build_ready(receipt, kind, args):
    return receipt_ready(receipt, kind, args, posted=False)


def receipt_ready(receipt, kind, args, *, posted):
    if kind != KIND or not isinstance(receipt, dict):
        return False
    prior = args["before"]
    needed = dict(ok=True, operation=OPERATION, country=prior["country"], date_raw=args["expected_date"],
                  paused=True, played=True, template_handle=args["template_handle"], before=_selection(args, prior),
                  constructed_verified=True, can_execute=True, posted=posted, queue_accepted=posted, effect_verified=None)
    return all(key in receipt and type(receipt[key]) is type(value) and receipt[key] == value
               for key, value in needed.items())


def resources(kind, args):
    return ([("division_templates", None), ("army.organization", None), ("army.plan", None)]
            + [("division.order", int(ident, 16) >> 32) for ident in args["unit_handles"]])


def effect(kind, args, after, *, before=None, after_clock=False):
    try:
        old = args["before"]
        if kind != KIND or after["country"] != old["country"]:
            return False
        selected = _selection(args, old)
        current = _units(after)
        if after_clock:
            return (after["date_raw"] > args["expected_date"]
                    and all(current.get(row["unit_handle"], {}).get("primary_template_handle") == args["template_handle"]
                            for row in selected))
        if before is not None:
            baseline(kind, args, before)
        desired = _units(old)
        for row in selected:
            desired[row["unit_handle"]] = {**row, "primary_template_handle": args["template_handle"]}
        return after["date_raw"] == args["expected_date"] and old["templates"] == after["templates"] and current == desired
    except (KeyError, TypeError, ValueError):
        return False


def collections(block, tag, date):
    current = state(block, tag, date)
    return {
        "native_division_assignment_templates": [{"id": row["template_handle"], **row} for row in current["templates"]],
        "native_division_assignment_units": [{"id": row["unit_handle"], **row} for row in current["units"]],
    }
