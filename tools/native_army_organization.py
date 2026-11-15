"""Wire helpers for native army-organization operations.

v1 remains the default for compatibility. The experimental v5 operations are
explicit, guarded membership reassignment and army deletion routes.
"""
from __future__ import annotations


DEFAULT_OPERATION = "native_army_organization_exp_v1"
# Keep v1 as the default for existing users. The v2 operation is read-only;
# v3 and formal v4 support the same create wire with the corrected member reader.
OPERATION = DEFAULT_OPERATION
EXPERIMENTAL_OPERATION = "native_army_organization_exp_v5"
REASSIGN_OPERATION = "native_army_organization_exp_v6"
OPERATION_V7 = "native_army_reassignment_v7"
HIERARCHY_OPERATION = "native_army_hierarchy_exp_v8"
LIFECYCLE_OPERATION = "native_army_lifecycle_v11"
EXPERIMENTAL_LIFECYCLE_OPERATION = "native_army_lifecycle_exp_v10"
# v9 is withdrawn: its build ctor dereferenced typed handles as CArmy pointers.
LIST_OPERATIONS = {
    "native_army_organization_exp_v1",
    "native_army_organization_exp_v2",
    "native_army_organization_exp_v3",
    "native_army_organization_v4",
    EXPERIMENTAL_OPERATION,
    REASSIGN_OPERATION,
    OPERATION_V7,
}
CREATE_OPERATIONS = {
    "native_army_organization_exp_v1",
    "native_army_organization_exp_v3",
    "native_army_organization_v4",
}


def _tag(value: str) -> str:
    if not isinstance(value, str) or len(value) != 3 or not value.isascii() or not value.isupper() or not value.isalpha():
        raise ValueError("country tag must be three uppercase ASCII letters")
    return value


def _positive_int(value, field: str) -> int:
    if type(value) is not int or value <= 0:
        raise ValueError(field + " must be a positive integer")
    return value


def _handle(value, field: str) -> int:
    if not isinstance(value, str) or not value.startswith("0x"):
        raise ValueError(field + " must be a native typed handle string")
    try:
        parsed = int(value[2:], 16)
    except ValueError as exc:
        raise ValueError(field + " is not a valid native typed handle") from exc
    if parsed <= 0 or parsed > 0xFFFFFFFFFFFFFFFF:
        raise ValueError(field + " is outside the native handle range")
    return parsed


def _snapshot(reply: dict, country: str) -> dict:
    if not isinstance(reply, dict) or reply.get("ok") is not True:
        raise ValueError("native army snapshot was not successful")
    if reply.get("operation") != "native_army_organization_snapshot":
        raise ValueError("unexpected native army snapshot operation")
    data = reply.get("snapshot")
    if not isinstance(data, dict) or data.get("country") != country or data.get("played") is not True:
        raise ValueError("snapshot must belong to the current played country")
    if data.get("paused") is not True:
        raise ValueError("army organization changes require a paused snapshot")
    if type(data.get("date_raw")) is not int or data["date_raw"] <= 0:
        raise ValueError("snapshot lacks a native paused date")
    units, armies, theatres = data.get("units"), data.get("armies"), data.get("theatres")
    if not isinstance(units, list) or not isinstance(armies, list) or not isinstance(theatres, list):
        raise ValueError("snapshot must contain complete own units, armies and theatres")
    return data


def _request_id(request_id: str, *, max_length: int = 58) -> str:
    if (not isinstance(request_id, str) or not request_id or len(request_id) > max_length or
            any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.-" for c in request_id)):
        raise ValueError("request_id must leave room for the list/build/post suffix")
    return request_id


def _organization_rows(snapshot: dict):
    units = {}
    for unit in snapshot["units"]:
        if not isinstance(unit, dict) or type(unit.get("unit_id")) is not int:
            raise ValueError("snapshot contains an invalid division row")
        unit_id = unit["unit_id"]
        if unit_id in units:
            raise ValueError("snapshot contains duplicate native division ids")
        handle = _handle(unit.get("unit_handle"), "unit_handle")
        if handle >> 32 != unit_id:
            raise ValueError("division id does not match its native unit handle")
        units[unit_id] = unit

    armies = {}
    for army in snapshot["armies"]:
        if not isinstance(army, dict):
            raise ValueError("snapshot contains an invalid army row")
        handle = _handle(army.get("army_handle"), "army_handle")
        if handle & 0xFFFFFFFF != 53:
            raise ValueError("target army handle is not a COrdersGroup handle")
        if handle in armies:
            raise ValueError("snapshot contains duplicate army handles")
        theatre = _handle(army.get("theatre_handle"), "theatre_handle")
        members = army.get("member_handles")
        if not isinstance(members, list) or type(army.get("member_count")) is not int or army["member_count"] != len(members):
            raise ValueError("snapshot lacks a complete native army member list")
        parsed_members = sorted(_handle(member, "member_handle") for member in members)
        if len(set(parsed_members)) != len(parsed_members):
            raise ValueError("snapshot contains duplicate army members")
        armies[handle] = (army, theatre, parsed_members)
    return units, armies


def _target_membership(snapshot: dict, target_army_handle: str):
    target = _handle(target_army_handle, "target_army_handle")
    units, armies = _organization_rows(snapshot)
    if target & 0xFFFFFFFF != 53:
        raise ValueError("target army handle is not a COrdersGroup handle")
    row = armies.get(target)
    if row is None:
        raise ValueError("target army is not in the current own-country native snapshot")
    _, theatre, members = row
    if not members:
        raise ValueError("target army must be nonempty and fully readable")
    return target, theatre, members, units, armies


def list_armies(game, country: str, *, request_id: str, operation: str = DEFAULT_OPERATION) -> dict:
    """Return the current paused own-country army/member snapshot."""
    country = _tag(country)
    if operation not in LIST_OPERATIONS:
        raise ValueError("unsupported army readback operation")
    request_id = _request_id(request_id)
    return game.call(operation, "list " + country, request_id=request_id)


def create_army_payload(snapshot_reply: dict, country: str, division_ids: list[int], *, post: bool = False) -> str:
    """Build a guarded wire payload from one fresh native list response."""
    country = _tag(country)
    if not isinstance(division_ids, list) or not division_ids:
        raise ValueError("select at least one unassigned division")
    if len(set(division_ids)) != len(division_ids):
        raise ValueError("division_ids contains duplicates")

    snapshot = _snapshot(snapshot_reply, country)
    rows = {}
    for unit in snapshot["units"]:
        if not isinstance(unit, dict) or type(unit.get("unit_id")) is not int:
            raise ValueError("snapshot contains an invalid division row")
        if unit["unit_id"] in rows:
            raise ValueError("snapshot contains duplicate native division ids")
        handle = _handle(unit.get("unit_handle"), "unit_handle")
        if handle >> 32 != unit["unit_id"]:
            raise ValueError("division id does not match its native unit handle")
        rows[unit["unit_id"]] = unit

    selected = []
    selected_theatres = set()
    for division_id in division_ids:
        _positive_int(division_id, "division_id")
        unit = rows.get(division_id)
        if unit is None:
            raise ValueError("division is not in the current own-country native inventory")
        if unit.get("army_handle") is not None:
            raise ValueError("this slice creates armies from unassigned divisions only")
        theatre = _handle(unit.get("theatre_handle"), "theatre_handle")
        if theatre & 0xFFFFFFFF != 67:
            raise ValueError("division theatre handle is not a CTheatre handle")
        selected_theatres.add(theatre)
        selected.append((division_id, _handle(unit.get("unit_handle"), "unit_handle")))

    if len(selected_theatres) != 1:
        raise ValueError("selected divisions must belong to one theatre")
    theatre_handle = next(iter(selected_theatres))
    available_theatres = {_handle(row.get("theatre_handle"), "theatre_handle")
                          for row in snapshot["theatres"] if isinstance(row, dict)}
    if theatre_handle not in available_theatres:
        raise ValueError("selected theatre is absent from the current native snapshot")

    verb = "post_create_army" if post else "build_create_army"
    members = " ".join(f"{division_id} 0x{handle:x}" for division_id, handle in selected)
    return (f"{verb} {snapshot['date_raw']} {country} 0x{theatre_handle:x} "
            f"{len(snapshot['units'])} {len(snapshot['armies'])} {len(selected)} {members}")


def create_army(game, country: str, division_ids: list[int], *, request_id: str,
                construct_only: bool = True, operation: str = DEFAULT_OPERATION) -> dict:
    """Read, build or post one new army, and return the engine's separate receipts.

    Posting is explicit with ``construct_only=False``. The native reply reports
    queue acceptance separately from immediate member readback.
    """
    country = _tag(country)
    request_id = _request_id(request_id, max_length=52)
    if type(construct_only) is not bool:
        raise ValueError("construct_only must be boolean")
    if operation not in CREATE_OPERATIONS:
        raise ValueError("army create is unsupported for this native operation")
    snapshot_reply = list_armies(game, country, request_id=request_id + ".list", operation=operation)
    payload = create_army_payload(snapshot_reply, country, division_ids, post=not construct_only)
    return game.call(operation, payload, request_id=request_id + (".build" if construct_only else ".post"))


def reassign_members_payload(snapshot_reply: dict, country: str, target_army_handle: str,
                             division_ids: list[int], *, post: bool = False,
                             expected_current_parents: dict[int, str | None] | None = None) -> str:
    """Build a guarded v5 move/add wire with each division's expected old parent."""
    country = _tag(country)
    if not isinstance(division_ids, list) or not division_ids:
        raise ValueError("select at least one division to reassign")
    if any(type(value) is not int or value <= 0 for value in division_ids):
        raise ValueError("division_ids must contain positive saved unit identities")
    if len(set(division_ids)) != len(division_ids):
        raise ValueError("division_ids contains duplicates")
    snapshot = _snapshot(snapshot_reply, country)
    target, target_theatre, target_members, units, armies = _target_membership(snapshot, target_army_handle)
    if expected_current_parents is not None and (
            not isinstance(expected_current_parents, dict) or set(expected_current_parents) != set(division_ids)):
        raise ValueError("expected_current_parents must specify every selected division exactly once")

    selected = []
    for division_id in division_ids:
        unit = units.get(division_id)
        if unit is None:
            raise ValueError("division is not in the current own-country native inventory")
        handle = _handle(unit.get("unit_handle"), "unit_handle")
        current_parent_raw = unit.get("army_handle")
        current_parent = 0 if current_parent_raw is None else _handle(current_parent_raw, "current_parent_handle")
        if current_parent == target:
            raise ValueError("division already belongs to the target army")
        if expected_current_parents is not None:
            expected_raw = expected_current_parents[division_id]
            expected = 0 if expected_raw is None else _handle(expected_raw, "expected_current_parent")
            if expected != current_parent:
                raise ValueError("expected current parent does not match the fresh native snapshot")
        theatre = _handle(unit.get("theatre_handle"), "theatre_handle")
        if theatre != target_theatre:
            raise ValueError("selected divisions and target army must belong to one theatre")
        if current_parent:
            source = armies.get(current_parent)
            if source is None or handle not in source[2]:
                raise ValueError("current source army does not contain the selected division")
        selected.append((division_id, handle, current_parent))

    expected_theatres = {_handle(row.get("theatre_handle"), "theatre_handle")
                         for row in snapshot["theatres"] if isinstance(row, dict)}
    if target_theatre & 0xFFFFFFFF != 67 or target_theatre not in expected_theatres:
        raise ValueError("target theatre is absent from the current native snapshot")

    verb = "post_reassign_members" if post else "build_reassign_members"
    target_members_wire = " ".join(f"0x{handle:x}" for handle in target_members)
    selected_wire = " ".join(f"{unit_id} 0x{handle:x} " +
                              (f"0x{parent:x}" if parent else "0x0")
                              for unit_id, handle, parent in selected)
    return (f"{verb} {snapshot['date_raw']} {country} {len(snapshot['units'])} {len(snapshot['armies'])} "
            f"0x{target:x} {len(target_members)} {target_members_wire} {len(selected)} {selected_wire}")


def delete_army_payload(snapshot_reply: dict, country: str, target_army_handle: str,
                        *, post: bool = False) -> str:
    """Build a date/count/member-guarded v5 delete wire for one current army."""
    country = _tag(country)
    snapshot = _snapshot(snapshot_reply, country)
    target, _, members, _, _ = _target_membership(snapshot, target_army_handle)
    verb = "post_delete_army" if post else "build_delete_army"
    member_wire = " ".join(f"0x{handle:x}" for handle in members)
    return (f"{verb} {snapshot['date_raw']} {country} {len(snapshot['units'])} {len(snapshot['armies'])} "
            f"0x{target:x} {len(members)} {member_wire}")


def reassign_army_members(game, country: str, target_army_handle: str, division_ids: list[int], *,
                          request_id: str, construct_only: bool = True,
                          expected_current_parents: dict[int, str | None] | None = None,
                          operation: str = REASSIGN_OPERATION) -> dict:
    """Add or move divisions through the corrected explicit COrderAssign operation."""
    country = _tag(country)
    request_id = _request_id(request_id, max_length=52)
    if type(construct_only) is not bool:
        raise ValueError("construct_only must be boolean")
    if operation not in {REASSIGN_OPERATION, OPERATION_V7}:
        raise ValueError("existing army reassignment requires corrected v6 or formal v7; v5 target semantics were refuted")
    snapshot_reply = list_armies(game, country, request_id=request_id + ".list", operation=operation)
    payload = reassign_members_payload(snapshot_reply, country, target_army_handle, division_ids,
                                       post=not construct_only,
                                       expected_current_parents=expected_current_parents)
    return game.call(operation, payload, request_id=request_id + (".build" if construct_only else ".post"))


def delete_army(game, country: str, target_army_handle: str, *, request_id: str,
                construct_only: bool = True,
                operation: str = EXPERIMENTAL_OPERATION) -> dict:
    """Build or explicitly post CDeleteOrderGroup through the experimental v5 operation."""
    country = _tag(country)
    request_id = _request_id(request_id, max_length=52)
    if type(construct_only) is not bool:
        raise ValueError("construct_only must be boolean")
    if operation != EXPERIMENTAL_OPERATION:
        raise ValueError("army deletion is supported only by the explicit experimental v5 operation")
    snapshot_reply = list_armies(game, country, request_id=request_id + ".list", operation=operation)
    payload = delete_army_payload(snapshot_reply, country, target_army_handle, post=not construct_only)
    return game.call(operation, payload, request_id=request_id + (".build" if construct_only else ".post"))


def list_army_hierarchy(game, country: str, *, request_id: str,
                        operation: str = HIERARCHY_OPERATION) -> dict:
    """Read all current-country registered theatres/groups, including empty and child groups."""
    if operation != HIERARCHY_OPERATION:
        raise ValueError("registered hierarchy read requires the explicit v8 hierarchy operation")
    return game.call(operation, "list " + _tag(country), request_id=_request_id(request_id))


def lifecycle_payload(reply: dict, country: str, source_army_handle: str,
                      division_ids: list[int] | None, *, post: bool = False) -> str:
    """Guard one normal top-level source against a complete registered hierarchy."""
    country = _tag(country)
    if type(post) is not bool:
        raise ValueError("post must be boolean")
    if (not isinstance(reply, dict) or reply.get("ok") is not True or
            reply.get("kind") != "own_registered_army_hierarchy" or reply.get("country") != country or
            reply.get("complete_for_country_registered_groups") is not True or reply.get("paused") is not True):
        raise ValueError("lifecycle requires a complete paused own registered hierarchy")
    date = _positive_int(reply.get("date_raw"), "date_raw")
    if type(reply.get("unit_count")) is not int or reply["unit_count"] < 0 or not isinstance(reply.get("groups"), list):
        raise ValueError("hierarchy lacks complete unit/group counts")
    source = _handle(source_army_handle, "source_army_handle")
    matching = [g for g in reply["groups"] if isinstance(g, dict) and _handle(g.get("army_handle"), "army_handle") == source]
    if len(matching) != 1:
        raise ValueError("source must occur exactly once in current registered groups")
    row = matching[0]
    if row.get("kind") != "army" or row.get("parent_army_group_handle") is not None or row.get("child_handles") != []:
        raise ValueError("lifecycle only supports normal top-level armies")
    if not isinstance(row.get("member_handles"), list):
        raise ValueError("source lacks complete member handles")
    members = sorted(_handle(h, "member_handle") for h in row["member_handles"])
    if len(members) != len(set(members)):
        raise ValueError("source has duplicate members")
    if division_ids is not None:
        if not isinstance(division_ids, list) or not division_ids or len(division_ids) != len(set(division_ids)):
            raise ValueError("select distinct source divisions to detach")
        by_id = {h >> 32: h for h in members}
        selected = []
        for unit_id in division_ids:
            _positive_int(unit_id, "division_id")
            if unit_id not in by_id:
                raise ValueError("division is not a current member of source army")
            selected.append(by_id[unit_id])
        verb = "post_detach_members" if post else "build_detach_members"
    else:
        selected = None
        verb = "post_delete_army" if post else "build_delete_army"
    fields = [verb, str(date), country, str(reply["unit_count"]), str(len(reply["groups"])),
              f"0x{source:x}", str(len(members)), *[f"0x{h:x}" for h in members]]
    if selected is not None:
        fields += [str(len(selected)), *[f"0x{h:x}" for h in selected]]
    return " ".join(fields)


def detach_army_members(game, country: str, source_army_handle: str, division_ids: list[int], *,
                        request_id: str, construct_only: bool = True) -> dict:
    """Normal COrderUnassign; detaching the last member also deletes the empty source army."""
    country = _tag(country)
    request_id = _request_id(request_id, max_length=52)
    if type(construct_only) is not bool:
        raise ValueError("construct_only must be boolean")
    state = game.call(LIFECYCLE_OPERATION, "list " + country, request_id=request_id + ".list")
    wire = lifecycle_payload(state, country, source_army_handle, division_ids, post=not construct_only)
    return game.call(LIFECYCLE_OPERATION, wire, request_id=request_id + (".build" if construct_only else ".post"))


def delete_registered_army(game, country: str, source_army_handle: str, *,
                           request_id: str, construct_only: bool = True) -> dict:
    """Normal CDeleteOrderGroup for a fully guarded normal top-level army; detaches its divisions."""
    country = _tag(country)
    request_id = _request_id(request_id, max_length=52)
    if type(construct_only) is not bool:
        raise ValueError("construct_only must be boolean")
    state = game.call(LIFECYCLE_OPERATION, "list " + country, request_id=request_id + ".list")
    wire = lifecycle_payload(state, country, source_army_handle, None, post=not construct_only)
    return game.call(LIFECYCLE_OPERATION, wire, request_id=request_id + (".build" if construct_only else ".post"))
