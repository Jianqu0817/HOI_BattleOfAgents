"""Normal single-wing attachment; application is proved by both native relations."""
from copy import deepcopy

from native_air_operations import _handle
from naval_air_actions import air_wings, many
from show_context import native_date_hours

OPERATION = "native_air_army_attachment_v1"
FLAG = "native_air_army_attachment"
BLOCK = "air_army_attachment_native"
WING_COLLECTION = "native_air_army_attachment_wings"
ARMY_COLLECTION = "native_air_army_attachment_armies"
SCOPE = "played_own_ground_wing_ordinary_army"
ATTACH, DETACH = "air.wing.attach_army", "air.wing.detach_army"
FEATURES = {ATTACH: "air_army_attach", DETACH: "air_army_detach"}
PROPOSALS = {ATTACH: {"wing_handle", "army_handle"}, DETACH: {"wing_handle"}}
FIELDS = {kind: {"wing_handle", "army_handle", "expected_base", "expected_date", "native_state"}
          for kind in PROPOSALS}
WING_FIELDS = {"wing_handle", "base_handle", "destination_handle", "army_handle", "aircraft_count"}
ARMY_FIELDS = {"army_handle", "theatre_handle", "division_count", "wing_handles"}
NONE = "0x0"


def _typed(value, kind, *, nullable=False):
    handle = _handle(value, "attachment handle", zero=nullable)
    if handle == NONE:
        return handle
    bits = int(handle, 16)
    if (bits & 0xffffffff) != kind or not bits >> 32:
        raise ValueError("incorrect typed attachment handle")
    return handle


def abi_ready(status, kind=None):
    """Allow a scoped compatibility fixture to inspect an unpromoted sidecar."""
    flags = FEATURES.values() if kind is None else (FEATURES[kind],) if kind in FEATURES else ()
    return (bool(flags) and isinstance(status, dict) and status.get("operation") == OPERATION
            and all(status.get(field) is True for field in ("ok", "ready", "abi_ready", "normal_command_queue", *flags)))


def ready(status, kind=None):
    return abi_ready(status, kind) and status.get("live_validated") is True and status.get("experimental") is False


def state(raw, country, date_raw=None):
    if (not isinstance(raw, dict) or raw.get("operation") != OPERATION or raw.get("scope") != SCOPE
            or raw.get("country") != country or raw.get("ok") is not True or raw.get("paused") is not True
            or raw.get("played") is not True or type(raw.get("date_raw")) is not int or raw["date_raw"] <= 0
            or (date_raw is not None and raw["date_raw"] != date_raw)
            or not isinstance(raw.get("wings"), list) or not isinstance(raw.get("armies"), list)):
        raise ValueError("attachment requires the current paused own native inventory")

    current = deepcopy(raw)
    army_membership = {}
    armies = set()
    for row in current["armies"]:
        if (not isinstance(row, dict) or row.keys() != ARMY_FIELDS or type(row["division_count"]) is not int
                or row["division_count"] < 0 or not isinstance(row["wing_handles"], list)):
            raise ValueError("incomplete ordinary army row")
        army = _typed(row["army_handle"], 53)
        _typed(row["theatre_handle"], 67)
        if army in armies:
            raise ValueError("duplicate ordinary army")
        armies.add(army)
        for wing in row["wing_handles"]:
            wing = _typed(wing, 69)
            if wing in army_membership:
                raise ValueError("wing is listed more than once in ordinary army inventories")
            army_membership[wing] = army
        row["wing_handles"].sort(key=lambda handle: int(handle, 16))

    wings = set()
    for row in current["wings"]:
        if (not isinstance(row, dict) or row.keys() != WING_FIELDS or type(row["aircraft_count"]) is not int
                or row["aircraft_count"] < 0):
            raise ValueError("incomplete native wing row")
        wing = _typed(row["wing_handle"], 69)
        _typed(row["base_handle"], 65, nullable=True)
        _handle(row["destination_handle"], "destination", zero=True)
        army = _typed(row["army_handle"], 53, nullable=True)
        if wing in wings or army_membership.get(wing, NONE) != army:
            raise ValueError("wing backlink disagrees with the ordinary army's wing list")
        wings.add(wing)
    if set(army_membership) - wings:
        raise ValueError("ordinary army has a wing not present in the own wing roster")
    current["wings"].sort(key=lambda row: int(row["wing_handle"], 16))
    current["armies"].sort(key=lambda row: int(row["army_handle"], 16))
    return current


def _saved_handle(row, kind):
    identity = row.get("id")
    if not isinstance(identity, dict) or identity.get("type") != kind or type(identity.get("id")) is not int:
        raise ValueError("normal save entity handle differs")
    return _typed(hex(identity["id"] << 32 | kind), kind)


def project(parsed, raw, country):
    """Project matching-save labels only; eligibility is still built by the stock command."""
    current = state(raw, country)
    if native_date_hours(parsed["date"]) != current["date_raw"]:
        raise ValueError("matching normal save date differs from the native roster")
    saved_wings = air_wings(parsed, country)
    saved_armies = {
        _saved_handle(army, 53): army.get("name")
        for theatre in many(parsed["countries"][country].get("theatres", {}).get("theatre"))
        for army in many(theatre.get("orders_group"))
    }
    wings = []
    for row in current["wings"]:
        if row["base_handle"] == NONE:
            continue
        wing_id = int(row["wing_handle"], 16) >> 32
        saved = saved_wings.get(wing_id)
        if (saved is None or saved["base_id"] != int(row["base_handle"], 16) >> 32
                or saved["wing"]["count"] != row["aircraft_count"]):
            raise ValueError("normal save/native wing home or aircraft count differs")
        assignment = saved["wing"].get("army")
        saved_army = NONE if assignment is None else _saved_handle({"id": assignment}, 53)
        if saved_army != row["army_handle"]:
            raise ValueError("normal save and native wing attachment differ")
        wings.append({**row, "name": saved["wing"].get("name"), "definition": saved["definition"],
                      "base_state": saved["base_state"]})
    armies = [{**row, "name": saved_armies.get(row["army_handle"])} for row in current["armies"]]
    return {"wings": wings, "armies": armies}


def _one(rows, field, value):
    candidates = [row for row in rows if row[field] == value]
    if len(candidates) != 1:
        raise ValueError("selected wing or ordinary army is not uniquely owned")
    return candidates[0]


def _wing_selection(row):
    if row["base_handle"] == NONE:
        return "not_ground"
    if row["destination_handle"] != NONE:
        return "in_transit"
    if row["aircraft_count"] == 0:
        return "empty"
    return "unattached" if row["army_handle"] == NONE else "attached"


def collections(block, country, date_raw):
    """Named frozen queries are selectors; only stock build/Can quotes legality."""
    current = state(block["state"], country, date_raw)
    catalogue = block["catalog"]
    wings, armies = [], []
    for row in current["wings"]:
        selection = _wing_selection(row)
        if selection == "not_ground":
            continue
        label = _one(catalogue["wings"], "wing_handle", row["wing_handle"])
        wings.append({**row, "id": row["wing_handle"], "country": country, "date_raw": date_raw,
                      "name": label["name"], "definition": label["definition"], "base_state": label["base_state"],
                      "selection": selection})
    for row in current["armies"]:
        label = _one(catalogue["armies"], "army_handle", row["army_handle"])
        armies.append({**row, "id": row["army_handle"], "country": country, "date_raw": date_raw,
                       "name": label["name"], "nonempty_target": row["division_count"] > 0})
    return {WING_COLLECTION: wings, ARMY_COLLECTION: armies}


def _selection(kind, args, country):
    if kind not in FIELDS or set(args) != FIELDS[kind] or type(args["expected_date"]) is not int:
        raise ValueError("invalid frozen attachment fields")
    current = state(args["native_state"], country, args["expected_date"])
    wing = _one(current["wings"], "wing_handle", _typed(args["wing_handle"], 69))
    army = _one(current["armies"], "army_handle", _typed(args["army_handle"], 53))
    if (wing["base_handle"] != _typed(args["expected_base"], 65)
            or _wing_selection(wing) not in ("unattached", "attached")):
        raise ValueError("attachment needs the same nonempty wing stationed at a ground airport")
    if kind == ATTACH and (wing["army_handle"] != NONE or army["division_count"] <= 0):
        raise ValueError("attach needs an unattached wing and a nonempty ordinary army")
    if kind == DETACH and wing["army_handle"] != army["army_handle"]:
        raise ValueError("wing is not attached to this ordinary army")
    return current, wing, army


def bind(kind, target, block, country, date_raw):
    if kind not in PROPOSALS or set(target) != PROPOSALS[kind]:
        raise ValueError("select one own wing and, when attaching, one ordinary army")
    current = state(block["state"], country, date_raw)
    wing = _one(current["wings"], "wing_handle", _typed(target["wing_handle"], 69))
    args = dict(wing_handle=wing["wing_handle"], army_handle=target.get("army_handle", wing["army_handle"]),
                expected_base=wing["base_handle"], expected_date=date_raw, native_state=current)
    _selection(kind, args, country)
    return args


def payload(kind, country, args, *, build=False):
    _selection(kind, args, country)
    verb = ("build" if build else "post") + ("Attach" if kind == ATTACH else "Detach")
    return OPERATION, f"{verb} {country} {args['expected_date']} {args['wing_handle']} {args['expected_base']} {args['army_handle']}"


def resources(kind, args):
    return [("air.command", int(args["wing_handle"], 16) >> 32),
            ("army.air_attachment", int(args["army_handle"], 16))]


def matches_receipt(kind, args, receipt, *, posted):
    _, wing, army = _selection(kind, args, args["native_state"]["country"])
    return (receipt.get("operation") == OPERATION and receipt.get("scope") == SCOPE
            and all(receipt.get(key) is True for key in ("ok", "constructed_verified", "can_execute"))
            and receipt.get("posted") is posted and receipt.get("queue_accepted") is posted
            and receipt.get("before") == wing and receipt.get("effect_status") == "unknown"
            and receipt.get("target_army_handle") == (army["army_handle"] if kind == ATTACH else NONE))


def effect(kind, args, observed, *, after_clock=False):
    country = args["native_state"]["country"]
    expected, wing, army = _selection(kind, args, country)
    current = state(observed, country, None if after_clock else args["expected_date"])
    target = army["army_handle"] if kind == ATTACH else NONE
    if after_clock:
        later_wing = _one(current["wings"], "wing_handle", wing["wing_handle"])
        later_army = _one(current["armies"], "army_handle", army["army_handle"])
        return (current["date_raw"] > args["expected_date"] and later_wing["army_handle"] == target
                and (wing["wing_handle"] in later_army["wing_handles"]) == (kind == ATTACH))
    wing["army_handle"] = target
    if kind == ATTACH:
        army["wing_handles"].append(wing["wing_handle"])
        army["wing_handles"].sort(key=lambda handle: int(handle, 16))
    else:
        army["wing_handles"].remove(wing["wing_handle"])
    return current == expected
