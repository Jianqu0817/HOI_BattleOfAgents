"""Change an existing ordinary naval production port without changing where any ship is now."""
from copy import deepcopy

from army_actions import many
from naval_air_actions import fleets, task_forces
from native_production_actions import handle
from native_production_equipment_conversion import SAVE_FIELDS, _saved_identity
import native_private_fields as evidence
import native_production_naval_amount as amount

OPERATION = "native_production_naval_deployment_v1"
FLAG = "native_production_naval_deployment"
BLOCK = "production_naval_deployment_native"
PORT = "production.naval_deployment.port"
PROPOSALS = {PORT: {"line_handle", "province_id"}}
FEATURES = {PORT: "naval_deployment_port"}
FIELDS = {kind: fields | {"expected_date", "native_state", "private_evidence"}
          for kind, fields in PROPOSALS.items()}
SCHEMA = "iron.naval-production-deployment-private.v1"
EVIDENCE_SUBDIRECTORY = "production_naval_deployment"


def ready(status, kind=None):
    required = ("ok", "ready", "normal_command_queue", "naval_deployment_port", "ordinary_no_mio_naval_only",
                "own_ports_only")
    return ((kind is None or kind in PROPOSALS) and isinstance(status, dict)
            and status.get("operation") == OPERATION and status.get("automatic_reset") is False
            and all(status.get(key) is True for key in required))


def state(raw, country, date_raw=None):
    if not isinstance(raw, dict) or raw.get("operation") != OPERATION:
        raise ValueError("ordinary naval production deployment inventory unavailable")
    checked = amount.state(dict(raw, operation=amount.OPERATION), country, date_raw)
    checked["operation"] = OPERATION
    ports = checked["ports"]
    if (not isinstance(ports, list) or any(type(pid) is not int or pid < 1 for pid in ports)
            or ports != sorted(set(ports))):
        raise ValueError("invalid native owned port catalog")
    for row in checked["lines"]:
        naval = row["naval"]
        if naval is not None and (
                type(naval["base_province"]) is not int or naval["base_province"] < 0
                or type(naval["formation_target"]) is not bool):
            raise ValueError("invalid original stable deployment target")
    return checked


def _own_port_scope(country, date_raw, native_world):
    if not isinstance(native_world, dict) or native_world.get("date_raw") != date_raw:
        raise ValueError("deployment port evidence requires the frozen live province control")
    return [key for key, row in native_world["provinces"].items() if row.get("controller") == country]


def _saved_ports(parsed, scope):
    result = {}
    for province in scope:
        port = parsed["provinces"].get(str(province), {}).get("buildings", {}).get("naval_base")
        if isinstance(port, dict) and type(port.get("healthy_levels")) is int and port["healthy_levels"] > 0:
            result[str(province)] = {"buildings": {"naval_base": deepcopy(port)}}
    return result


def _ship_membership(parsed, country):
    report = []
    for ident, fleet in sorted(fleets(parsed, country).items()):
        forces = []
        for child, task_force in sorted(task_forces(fleet).items()):
            ships = sorted(_saved_identity(row) for row in many(task_force.get("ship")))
            forces.append({"id": child, "ships": ships})
        report.append({"id": ident, "forces": forces})
    return report


def _saved_match(parsed, raw, port_evidence):
    production, records = amount._saved_match(parsed, raw)
    if any(str(pid) not in port_evidence for pid in raw["ports"]):
        raise ValueError("native controlled port lacks a matching healthy normal save structure")
    for line in raw["lines"]:
        naval = line["naval"]
        if naval is None or naval["formation_target"]:
            continue
        deployment = records[line["line_handle"]]["deployment"]
        if deployment["base"] != naval["base_province"]:
            raise ValueError("normal save line deployment differs from the original target")
    return production, records


def project(parsed, raw, country, *, native_world):
    checked = state(raw, country)
    ports = _saved_ports(parsed, _own_port_scope(country, checked["date_raw"], native_world))
    _saved_match(parsed, checked, ports)
    return checked


def write_evidence(parsed, country, date_raw, path, source_save=None, *, native_world=None, baseline_evidence=None):
    if native_world is not None:
        scope = _own_port_scope(country, date_raw, native_world)
    else:
        if (not isinstance(baseline_evidence, dict)
                or (baseline_evidence["schema"], baseline_evidence["country"], baseline_evidence["date_raw"],
                    baseline_evidence["date"]) != (SCHEMA, country, date_raw, parsed["date"])):
            raise ValueError("independent deployment save requires the frozen own port scope")
        scope = baseline_evidence["settings"]["ports"]
    production = parsed["countries"][country]["production"]
    settings = {
        "player": parsed["player"],
        "production": {key: deepcopy(production[key]) for key in SAVE_FIELDS if key in production},
        "ports": _saved_ports(parsed, scope),
        "ship_membership": _ship_membership(parsed, country),
    }
    return evidence.seal(SCHEMA, country, parsed["date"], date_raw, settings, path, source_save)


def read_evidence(ref, country, date_raw):
    return evidence.read(ref, SCHEMA, country, date_raw)


def private_parsed(value):
    settings = value["settings"]
    return {"date": value["date"], "player": settings["player"], "provinces": settings["ports"],
            "countries": {value["country"]: {"production": settings["production"]}},
            "ship_membership": settings["ship_membership"]}


def _eligible(line, ports):
    naval = line["naval"]
    return (naval is not None and line["active_factories"] > 0 and naval["reserved_crew"] > 0
            and naval["manufacturer_known"] is True and naval["manufacturer_handle"] is None
            and naval["formation_target"] is False and naval["base_province"] in ports)


def _selection(target, raw):
    ident = handle(target["line_handle"], 57)
    line = next((row for row in raw["lines"] if row["line_handle"] == ident), None)
    province = target["province_id"]
    ports = raw["ports"]
    if line is None or not _eligible(line, ports):
        raise ValueError("select one active ship line with an already assigned legal own port")
    if type(province) is not int or province not in ports or province == line["naval"]["base_province"]:
        raise ValueError("choose a different own port; restoring automatic selection is not available")
    return line


def bind(kind, target, block, country, date_raw):
    if kind not in PROPOSALS or set(target) != PROPOSALS[kind] or not ready(block.get("capabilities"), kind):
        raise ValueError("production deployment requires opt-in and an exact target-only proposal")
    args = {**deepcopy(target), "expected_date": date_raw, "native_state": state(block["state"], country, date_raw),
            "private_evidence": deepcopy(block["private_evidence"])}
    payload(country, kind, args, build=True)
    return args


def payload(country, kind, args, *, build=False):
    if kind not in FIELDS or set(args) != FIELDS[kind]:
        raise ValueError("wrong sealed naval deployment fields")
    date = args["expected_date"]
    raw = state(args["native_state"], country, date)
    prior = private_parsed(read_evidence(args["private_evidence"], country, date))
    _saved_match(prior, raw, prior["provinces"])
    selection = _selection(args, raw)
    naval = selection["naval"]
    wire = [
        "build" if build else "normalPost", country, date, raw["queue_count"], selection["line_handle"],
        selection["variant_handle"], selection["priority"], naval["work_raw"], naval["reserved_crew"],
        naval["base_province"], args["province_id"],
    ]
    return OPERATION, " ".join(map(str, wire))


def matches_receipt(kind, args, receipt, *, posted):
    raw = args["native_state"]
    line = _selection(args, raw)
    naval = line["naval"]
    expected = {
        "operation": OPERATION, "ok": True, "country": raw["country"], "date_raw": raw["date_raw"],
        "line_handle": line["line_handle"], "variant_handle": line["variant_handle"],
        "before_province_id": naval["base_province"], "province_id": args["province_id"], "work_raw": naval["work_raw"],
        "reserved_crew": naval["reserved_crew"], "constructed_verified": True, "can_execute": True,
        "probe_snapshot_unchanged": True, "posted": posted, "queue_accepted": posted, "effect_verified": False,
    }
    return isinstance(receipt, dict) and set(expected) <= set(receipt) and all(
        type(receipt[key]) is type(value) and receipt[key] == value for key, value in expected.items()
    )


def resources(kind, args):
    return [("production.line", int(handle(args["line_handle"], 57), 16)),
            ("production.lifecycle", None), ("equipment_inventory", None)]


def baseline(kind, args, current):
    old = args["native_state"]
    if state(current, old["country"], args["expected_date"]) != old:
        raise ValueError("complete own production queue or available deployment ports changed")


def retention_target(kind, args, observed):
    old = args["native_state"]
    current = state(observed, old["country"], args["expected_date"])
    line = _selection(args, old)
    expected = deepcopy(old)
    expected["lines"][line["priority"]]["naval"]["base_province"] = args["province_id"]
    if current != expected:
        raise ValueError("native readback changed more than the selected production line port")
    return {"line_handle": line["line_handle"], "variant_handle": line["variant_handle"],
            "province_id": args["province_id"], "formation_target": False}


def effect(kind, args, current, *, before=None, after_clock=False, verified_target=None):
    try:
        old = args["native_state"]
        if not after_clock:
            if before is not None:
                baseline(kind, args, before)
            retention_target(kind, args, current)
            return True
        line = _selection(args, old)
        witness = {"line_handle": line["line_handle"], "variant_handle": line["variant_handle"],
                   "province_id": args["province_id"], "formation_target": False}
        raw = state(current, old["country"])
        target = next((row for row in raw["lines"] if row["line_handle"] == line["line_handle"]), None)
        return (raw["date_raw"] >= args["expected_date"] and verified_target == witness and target is not None
                and target["variant_handle"] == line["variant_handle"] and target["naval"] is not None
                and target["naval"]["base_province"] == args["province_id"]
                and target["naval"]["formation_target"] is False)
    except (KeyError, TypeError, ValueError):
        return False


def saved_checks(kind, args, parsed, *, observed):
    old = args["native_state"]
    country, date = old["country"], args["expected_date"]
    try:
        prior = private_parsed(read_evidence(args["private_evidence"], country, date))
        if parsed["date"] != prior["date"] or parsed["player"] != country:
            raise ValueError("normal deployment save must be the same hour and acting country")
        witness = retention_target(kind, args, observed)
        after_ports = _saved_ports(parsed, prior["provinces"])
        before, old_lines = _saved_match(prior, old, prior["provinces"])
        after, new_lines = _saved_match(parsed, observed, after_ports)
        selected = witness["line_handle"]
        expected = dict(old_lines)
        expected[selected] = deepcopy(old_lines[selected])
        expected[selected]["deployment"]["base"] = witness["province_id"]
        memberships = parsed.get("ship_membership")
        if memberships is None:
            memberships = _ship_membership(parsed, country)
        if (expected != new_lines or any(before.get(key) != after.get(key) for key in ("general_lines", "equipments"))
                or prior["provinces"] != after_ports or memberships != prior["ship_membership"]):
            raise ValueError("normal deployment changed work, crew, resources, ports or actual fleet membership")
    except (KeyError, TypeError, ValueError) as error:
        return {"verified": False, "checks": {}, "error": str(error), "ship_deployed": False}
    return {
        "verified": True,
        "checks": {"same_date": True, "only_saved_deployment_port_changed": True,
                   "production_work_crew_and_stock_retained": True, "actual_fleet_membership_unchanged": True},
        "effect": witness,
        "before_saved_deployment": old_lines[selected]["deployment"],
        "after_saved_deployment": new_lines[selected]["deployment"],
        "ship_deployed": False,
    }


def collections(block, country, date_raw):
    raw = state(block["state"], country, date_raw)
    lines = [
        {"id": row["line_handle"], "country": country, "date_raw": date_raw, **row}
        for row in raw["lines"] if _eligible(row, raw["ports"]) and len(raw["ports"]) > 1
    ]
    ports = [
        {"id": pid, "province_id": pid, "country": country, "date_raw": date_raw,
         "qualification": "stock_owned_controlled_port"}
        for pid in raw["ports"]
    ]
    return {"native_naval_deployment_lines": lines, "native_naval_deployment_ports": ports}
