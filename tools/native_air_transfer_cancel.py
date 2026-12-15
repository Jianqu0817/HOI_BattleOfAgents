"""Ordinary cancellation of an existing, unattached ground-wing transfer."""
from copy import deepcopy

from native_air_operations import _handle
from naval_air_actions import air_wings, ident, many
from show_context import native_date_hours

OPERATION = "native_air_transfer_cancel_v1"
FLAG = "native_air_transfer_cancel"
BLOCK = "air_transfer_cancel_native"
COLLECTION = "native_air_transfer_cancel_wings"
KIND = "air.base.transfer.cancel"
PROPOSAL = {"wing_handle"}
FIELDS = {"wing_handle", "source_handle", "destination_handle", "expected_date", "native_state"}
SCOPE = "played_own_unattached_ground_wing_transfer"
EMPTY = "0x0"
PENDING = "cancel_pending"
SETTLED = "cancelled_at_source"
UNOBSERVED = "not_observed"
WING_FIELDS = {"wing_handle", "base_handle", "destination_handle", "aircraft_count", "army_attached",
               "cancellation_pending", "transfer_progress_raw"}


def _typed(value, kind):
    handle = _handle(value, "transfer handle")
    bits = int(handle, 16)
    if (bits & 0xffffffff) != kind or not bits >> 32:
        raise ValueError("wrong typed transfer identity")
    return handle


def abi_ready(status):
    return (isinstance(status, dict) and status.get("operation") == OPERATION
            and all(status.get(key) is True for key in ("ok", "ready", "abi_ready", "normal_command_queue",
                                                         "in_transit_cancel")))


def ready(status):
    return abi_ready(status) and status.get("live_validated") is True and status.get("experimental") is False


def state(raw, country, date_raw=None):
    if (not isinstance(raw, dict) or raw.get("operation") != OPERATION or raw.get("scope") != SCOPE
            or raw.get("ok") is not True or raw.get("country") != country or raw.get("played") is not True
            or raw.get("paused") is not True or type(raw.get("date_raw")) is not int or raw["date_raw"] <= 0
            or (date_raw is not None and raw["date_raw"] != date_raw)
            or not isinstance(raw.get("wings"), list)):
        raise ValueError("current paused own ground-wing inventory required")
    result = deepcopy(raw)
    ids = set()
    for wing in result["wings"]:
        if (not isinstance(wing, dict) or wing.keys() != WING_FIELDS
                or any(type(wing[key]) is not bool for key in ("army_attached", "cancellation_pending"))
                or type(wing["aircraft_count"]) is not int or wing["aircraft_count"] < 0
                or type(wing["transfer_progress_raw"]) is not int):
            raise ValueError("invalid native transfer cancellation row")
        identity = _typed(wing["wing_handle"], 69)
        if identity in ids:
            raise ValueError("duplicate own wing")
        ids.add(identity)
        _typed(wing["base_handle"], 65)
        _handle(wing["destination_handle"], "current destination", zero=True)
    result["wings"].sort(key=lambda wing: int(wing["wing_handle"], 16))
    return result


def _wing(current, handle):
    matches = [row for row in current["wings"] if row["wing_handle"] == handle]
    if len(matches) != 1:
        raise ValueError("selected own wing absent or ambiguous")
    return matches[0]


def _check_baseline(args, country):
    if set(args) != FIELDS:
        raise ValueError("wrong frozen cancellation fields")
    current = state(args["native_state"], country, args["expected_date"])
    wing = _wing(current, _typed(args["wing_handle"], 69))
    source = _typed(args["source_handle"], 65)
    destination = _typed(args["destination_handle"], 65)
    if (wing["base_handle"] != source or wing["destination_handle"] != destination or source == destination
            or wing["army_attached"] or wing["cancellation_pending"] or wing["aircraft_count"] <= 0):
        raise ValueError("only the same ordinary unattached in-transit wing can be cancelled")
    return current, wing


def bind(target, block, country, date_raw):
    if set(target) != PROPOSAL:
        raise ValueError("select only the own wing already transferring")
    current = state(block["state"], country, date_raw)
    wing = _wing(current, _typed(target["wing_handle"], 69))
    args = dict(wing_handle=wing["wing_handle"], source_handle=wing["base_handle"],
                destination_handle=wing["destination_handle"], expected_date=date_raw, native_state=current)
    _check_baseline(args, country)
    return args


def payload(country, args, *, build=False):
    _check_baseline(args, country)
    verb = "buildCancel" if build else "postCancel"
    return OPERATION, f"{verb} {country} {args['expected_date']} {args['wing_handle']} {args['source_handle']} {args['destination_handle']}"


def resources(args):
    return [("air.command", int(args["wing_handle"], 16) >> 32)]


def matches_receipt(args, receipt, *, posted):
    _, before = _check_baseline(args, args["native_state"]["country"])
    return (receipt.get("operation") == OPERATION and receipt.get("scope") == SCOPE
            and all(receipt.get(key) is True for key in ("ok", "constructed_verified", "can_execute"))
            and receipt.get("posted") is posted and receipt.get("queue_accepted") is posted
            and receipt.get("before") == before and receipt.get("effect_status") == "unknown")


def _status(args, selected):
    if selected["base_handle"] != args["source_handle"] or selected["army_attached"]:
        return UNOBSERVED
    if selected["destination_handle"] == args["destination_handle"] and selected["cancellation_pending"]:
        return PENDING
    if (selected["destination_handle"] == EMPTY and not selected["cancellation_pending"]
            and selected["transfer_progress_raw"] == 0):
        return SETTLED
    return UNOBSERVED


def status(args, observed):
    current = state(observed, args["native_state"]["country"])
    return _status(args, _wing(current, args["wing_handle"]))


def effect(args, observed, *, after_clock=False):
    country = args["native_state"]["country"]
    expected, wing = _check_baseline(args, country)
    current = state(observed, country, None if after_clock else args["expected_date"])
    selected = _wing(current, args["wing_handle"])
    stage = _status(args, selected)
    if stage == UNOBSERVED:
        return False
    if after_clock:
        return current["date_raw"] > args["expected_date"]

    # At the paused order hour, the same source pool, wing count, and every
    # other wing must stay unchanged. Only the true cancel fields may differ.
    if stage == PENDING:
        wing["cancellation_pending"] = True
    else:
        wing.update(destination_handle=EMPTY, cancellation_pending=False, transfer_progress_raw=0)
    return current == expected


def _saved_transfer(parsed, country, handle):
    wing_id = int(handle, 16) >> 32
    row = air_wings(parsed, country)[wing_id]
    stock = row["wing"]
    return {"base_id": row["base_id"], "base_state": row["base_state"],
            "aircraft_count": stock["count"], "name": stock.get("name"),
            "destination_state": stock.get("transferring_to"),
            "progress": stock.get("transfer_progress", 0),
            "cancellation_pending": stock.get("transfer_cancelled", False)}


def _destination_state(parsed, handle):
    identity = int(handle, 16) >> 32
    matches = [row["state"] for row in many(parsed["strategic_air"].get("air_base"))
               if ident(row.get("id")) == identity]
    if len(matches) != 1:
        raise ValueError("matching save lacks exact destination base identity")
    return matches[0]


def saved_checks(args, parsed, observed, *, after_clock=False):
    country = args["native_state"]["country"]
    current = state(observed, country)
    selected = _wing(current, args["wing_handle"])
    if ((not after_clock and parsed["player"] != country)
            or native_date_hours(parsed["date"]) != current["date_raw"]):
        raise ValueError("matching normal save and observed cancellation hour differ")
    stock = _saved_transfer(parsed, country, args["wing_handle"])
    stage = _status(args, selected)
    if stage == PENDING:
        destination = _destination_state(parsed, args["destination_handle"])
        stock_effect = stock["destination_state"] == destination and stock["cancellation_pending"] is True
    elif stage == SETTLED:
        stock_effect = (stock["destination_state"] in (None, 0) and stock["cancellation_pending"] is False
                        and stock["progress"] == 0)
    else:
        stock_effect = False
    verified = (effect(args, current, after_clock=after_clock) and stock_effect
                and stock["base_id"] == int(args["source_handle"], 16) >> 32
                and stock["aircraft_count"] == selected["aircraft_count"])
    return {"verified": verified, "stage": stage, "cancelled_at_source": verified and stage == SETTLED,
            "source_handle": args["source_handle"], "stock": stock}


def project(parsed, raw, country):
    current = state(raw, country)
    if native_date_hours(parsed["date"]) != current["date_raw"]:
        raise ValueError("matching normal save and cancellation inventory have different hours")
    result = []
    for wing in current["wings"]:
        if wing["destination_handle"] == EMPTY:
            continue
        try:
            destination = _typed(wing["destination_handle"], 65)
        except ValueError:
            continue
        stock = _saved_transfer(parsed, country, wing["wing_handle"])
        if (stock["base_id"] != int(wing["base_handle"], 16) >> 32
                or stock["destination_state"] != _destination_state(parsed, destination)
                or stock["aircraft_count"] != wing["aircraft_count"]
                or stock["cancellation_pending"] is not wing["cancellation_pending"]):
            raise ValueError("matching normal save and in-transit native wing disagree")
        selection = (PENDING if wing["cancellation_pending"] else "army_attached" if wing["army_attached"]
                     else "empty" if wing["aircraft_count"] == 0 else "in_transit")
        result.append({**wing, "id": wing["wing_handle"], "country": country, "date_raw": current["date_raw"],
                       "name": stock["name"], "source_state": stock["base_state"],
                       "destination_state": stock["destination_state"], "selection": selection})
    return result


def collections(block, country, date_raw):
    state(block["state"], country, date_raw)
    return {COLLECTION: deepcopy(block["catalog"])}
