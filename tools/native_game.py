"""Typed Windows game API. No screen input or automatic mutation retries."""
from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path
import re

from native_rpc import process_creation_time, request
import native_production_actions as lifecycle
import native_production_backend as production_backend
import native_production_active_naval_actions as active_naval
import native_occupation_actions as occupation
import native_garrison_support_actions as support
import native_conditional_peace_actions as surrender
import native_military_access_revoke_actions as access_revoke
import native_military_access_granted_revoke as granted_revoke
import native_diplomatic_guarantee_revoke as guarantee
import native_diplomatic_guarantee_create as guarantee_create
import native_diplomatic_improve_relations as improve_relations


BILATERAL_MODULES = {domain.MODULE: domain for domain in (support, surrender)}
BILATERAL_ACTIONS = {kind: domain for domain in BILATERAL_MODULES.values() for kind in domain.FIELDS}
BILATERAL_SENDS = frozenset(domain.SEND for domain in BILATERAL_MODULES.values())
ACCESS_CANCELLATION = {domain.KIND: domain for domain in (access_revoke, granted_revoke, guarantee)}
DIPLOMATIC_RELATION_ACTIONS = {**ACCESS_CANCELLATION,
                              **dict.fromkeys(improve_relations.KINDS, improve_relations),
                              guarantee_create.KIND: guarantee_create}


MANAGEMENT_MODULES = {"research_focus": "native_research_focus_v2", "production": "native_production_v1", "politics": "native_politics_v2",
                      "construction": "native_construction_v2", "decisions": "native_decisions_v5",
                      "progression": "native_progression_v4", "construction_add": "native_construction_add_v5",
                      "research_replace": "native_research_replace_v2", lifecycle.MODULE: lifecycle.OPERATION, active_naval.MODULE:active_naval.OPERATION,
                      occupation.MODULE: occupation.OPERATION,
                      **{name: domain.OPERATION for name, domain in BILATERAL_MODULES.items()}}
MANAGEMENT_FIELDS = {
    **occupation.FIELDS,
    **support.FIELDS,
    **surrender.FIELDS,
    **lifecycle.FIELDS,
    **active_naval.FIELDS,
    "research.select": {"slot_id", "expected_technology", "technology", "expected_date"},
    "research.replace": {"slot_id", "expected_technology", "technology", "expected_date"},
    "focus.select": {"expected_focus", "focus", "expected_date"},
    "production.factories": {"line_handle", "expected_requested", "delta", "expected_date"},
    "production.priority": {"line_handle", "expected_priority", "priority", "expected_date"},
    "politics.law": {"expected_idea", "idea", "expected_pp_raw", "expected_cost_raw", "expected_date"},
    "construction.priority": {"line_handle", "expected_priority", "priority", "expected_date"},
    "construction.remove": {"line_handle", "expected_amount", "amount", "expected_date"},
    "construction.enqueue_state": {"state_id", "building_type_id", "amount", "expected_date", "expected_queue_count", "expected_target_amount"},
    "decision.select": {"decision", "expected_pp_raw", "expected_cost_raw", "expected_date"},
    "focus.continuous.select": {"focus", "expected_regular_focus", "expected_continuous_focus", "expected_pp_raw", "expected_date"},
    "focus.continuous.drop": {"expected_regular_focus", "expected_continuous_focus", "expected_pp_raw", "expected_date"},
}


def management_module(kind):
    if kind in active_naval.FIELDS:return active_naval.MODULE
    if kind in lifecycle.FIELDS: return lifecycle.MODULE
    if kind == 'research.replace': return 'research_replace'
    if kind == 'construction.enqueue_state': return 'construction_add'
    if kind == 'decision.select': return 'decisions'
    if kind in {'focus.continuous.select', 'focus.continuous.drop'}: return 'progression'
    return "research_focus" if kind in ("research.select", "focus.select") else kind.split(".")[0]


def management_ready(module, status):
    return (isinstance(status, dict) and (status.get("operation") == MANAGEMENT_MODULES[module] or module==lifecycle.MODULE and status.get("operation")==production_backend.extended.OPERATION)
            and (status.get("ready") is True and status.get("normal_command_queue") is True if module == "production" else
                 status.get("ready") is True and status.get("abi_ready") is True and status.get("live_validated") is True
                 and status.get("normal_command_queue") is True))


def management_action_ready(kind, status):
    if kind in occupation.FIELDS:
        return management_ready(occupation.MODULE, status) and status.get(occupation.FEATURES[kind]) is True
    if domain := BILATERAL_ACTIONS.get(kind):
        feature = "post" if kind == domain.SEND else domain.VERBS[kind]
        return management_ready(domain.MODULE, status) and status.get(feature) is True
    if kind in active_naval.FIELDS:return management_ready(active_naval.MODULE,status) and status.get(active_naval.FEATURES[kind])is True
    if kind in lifecycle.FIELDS:
        return management_ready(lifecycle.MODULE, status) and status.get(lifecycle.FEATURES[kind]) is True
    feature = {"research.select": "research_select", "research.replace": "research_replace", "focus.select": "focus_select", "production.factories": "factories_delta", "production.priority": "queue_priority", "politics.law": "law_replace",
               "construction.priority": "construction_priority", "construction.remove": "construction_remove",
               "decision.select": "ordinary_decision_select", "focus.continuous.select": "continuous_focus_set",
               "focus.continuous.drop": "continuous_focus_drop", "construction.enqueue_state": "construction_enqueue"}[kind]
    return management_ready(management_module(kind), status) and status.get(feature) is True


def management_resources(kind, args):
    if kind in occupation.FIELDS: return occupation.resources(kind, args)
    if domain := BILATERAL_ACTIONS.get(kind): return domain.resources(kind, args)
    if kind in active_naval.FIELDS:return [("production.lifecycle",None)]
    if kind in lifecycle.FIELDS: return [('production.lifecycle', None)]
    if kind == 'construction.enqueue_state': return [('construction.enqueue', None)]
    if kind in {'focus.continuous.select', 'focus.continuous.drop'}: return [('focus.select', None), ('political_power', None)]
    if kind == 'decision.select': return [(kind, None), ('political_power', None)]
    if kind == 'politics.law': return [(kind, None), ('political_power', None)]
    if kind in {"research.select", "research.replace"}: return [("research.select", args["slot_id"]), ("research.technology", args["technology"])]
    if kind.startswith("production."): return [("production.line", int(args["line_handle"], 16)), ("production.order", None)] if kind == "production.priority" else [("production.line", int(args["line_handle"], 16))]
    if kind.startswith("construction."): return [("construction.line", int(args["line_handle"], 16)), ("construction.order", None)] if kind == "construction.priority" else [("construction.line", int(args["line_handle"], 16))]
    return [(kind, None)]


MANAGEMENT_ORDER_CONSTRAINT = {
    "before": "politics.law", "after": "focus.select",
    "reason": "Selecting a focus can charge political power; execute the law against its sealed exact PP baseline first.",
}
CONSTRUCTION_ORDER_CONSTRAINT = {
    "before": "construction.priority", "after": "construction.remove",
    "reason": "Removing a queue line renumbers later priorities.",
}
DECISION_ORDER_CONSTRAINT = {
    'before': 'decision.select', 'after': 'focus.select',
    'reason': 'The decision binds exact political power; focus selection may charge it.',
}


def validate_management_order(kinds):
    if any(kind in lifecycle.FIELDS or kind in active_naval.FIELDS for kind in kinds) and sum(k.startswith('production.') for k in kinds) > 1:
        raise ValueError('a lifecycle action must be the only production action in its country batch; queue/model guards share one snapshot')
    if 'construction.enqueue_state' in kinds and sum(k.startswith('construction.') for k in kinds) > 1:
        raise ValueError('construction.enqueue_state must be the only construction action in its country batch: queue guards would become stale')
    # Preserve the sealed order and arguments. A focus PP charge would stale the law guard.
    if "politics.law" in kinds and "focus.select" in kinds and kinds.index("focus.select") < kinds.index("politics.law"):
        raise ValueError("politics.law must precede focus.select: focus selection can change political power")
    if "construction.priority" in kinds and "construction.remove" in kinds and kinds.index("construction.remove") < kinds.index("construction.priority"):
        raise ValueError("construction.priority must precede construction.remove: removal renumbers priorities")
    if 'decision.select' in kinds and 'focus.select' in kinds and kinds.index('focus.select') < kinds.index('decision.select'):
        raise ValueError('decision.select must precede focus.select: focus selection can change political power')


def management_snapshot(module, raw):
    """Project new wire shapes once; keep established module snapshots unchanged."""
    if module == active_naval.MODULE:return active_naval.snapshot(raw)
    if module == lifecycle.MODULE: return production_backend.for_raw(raw).snapshot(raw)
    state = raw.get('state', raw) if module == 'progression' else raw.get('snapshot', raw)
    if module == 'construction_add' and state:
        state = copy.deepcopy(state)
        state['targets_complete'] = raw.get('targets_complete') is True
        if 'catalog' in raw: state['buildings'] = copy.deepcopy(raw['catalog'].get('buildings', []))
        return state
    if module != 'decisions' or not state: return state
    state = copy.deepcopy(state)
    tag = state.get('tag', state.get('country'))
    if state.get('country', tag) != tag:
        raise ValueError('decision snapshot country aliases disagree')
    state['country'] = tag
    state['decisions'] = copy.deepcopy(raw['decisions'] if 'decisions' in raw else [raw['decision']])
    return state


def construction_target_amount(state, args):
    """Sum the native building references, including merged queue lines."""
    if state.get('targets_complete') is not True: raise ValueError('complete native construction targets are required')
    total = 0
    for row in state.get('lines', []):
        ref = row.get('reference')
        if ref and ref.get('location_kind') == 'state' and (ref.get('location_id'), ref.get('building_type_id'), ref.get('slot_id')) == (args['state_id'], args['building_type_id'], 0):
            amount = row.get('amount_raw')
            if type(amount) is not int or amount < 0: raise ValueError('unknown native construction amount')
            total += amount
    return total


def management_payload(tag, kind, args, *, build=False, production_adapter=lifecycle):
    if kind in occupation.FIELDS: return occupation.payload(tag, kind, args, build=build)
    if domain := BILATERAL_ACTIONS.get(kind): return domain.payload(tag, kind, args, build=build)
    if kind in active_naval.FIELDS:return active_naval.payload(tag,kind,args,build=build)
    if kind in lifecycle.FIELDS: return production_adapter.payload(tag, kind, args, build=build)
    if kind not in MANAGEMENT_FIELDS or set(args) != MANAGEMENT_FIELDS[kind]:
        raise ValueError("wrong management action fields")
    for key, value in args.items():
        if kind == 'research.replace' and key in {'expected_technology', 'technology'}:
            if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,200}', value) or value == '-': raise ValueError('replacement requires nonempty native technology IDs')
        elif kind.startswith('focus.continuous.') and key in {'focus', 'expected_regular_focus', 'expected_continuous_focus'}:
            if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,200}', value): raise ValueError('invalid continuous focus ID')
            if key == 'focus' and value == '-': raise ValueError('continuous focus target is empty')
        elif key == 'decision':
            if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_.]{1,127}', value): raise ValueError('invalid native decision ID')
        elif (kind == 'decision.select' or kind.startswith('focus.continuous.')) and key in {'expected_pp_raw', 'expected_cost_raw'}:
            if type(value) is not int or not -(1 << 63) <= value < (1 << 63): raise ValueError('political-power/cost guards must be signed 64-bit integers')
        elif key in {"expected_technology", "technology", "expected_focus", "focus", "expected_idea", "idea"}:
            if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,160}", value): raise ValueError("invalid engine ID")
            if key in {"technology", "focus", "idea"} and value == "-": raise ValueError("target engine ID is empty")
        elif key == "line_handle":
            if not isinstance(value, str) or not re.fullmatch(r"0x[0-9a-fA-F]{1,16}", value) or int(value, 16) == 0: raise ValueError("invalid complete production handle")
        elif type(value) is not int or not (-0x7fffffff <= value <= 0x7fffffffffffffff): raise ValueError("management values must be integers")
        elif key not in {"delta", "expected_pp_raw", "expected_cost_raw"} and value < (1 if key == "expected_date" else 0): raise ValueError("invalid management value")
    if kind == "production.factories" and (args["delta"] == 0 or args["expected_requested"] + args["delta"] < 0): raise ValueError("invalid factory delta")
    if kind == "construction.remove" and not 0 < args["amount"] <= args["expected_amount"]:
        raise ValueError("remove amount must be positive and no greater than the frozen queued amount")
    if kind == 'construction.enqueue_state':
        if args['amount'] != 1: raise ValueError('state construction currently permits exactly one building')
        for key in ('state_id', 'building_type_id', 'expected_date'): NativeGame._positive(args[key])
        for key in ('expected_queue_count', 'expected_target_amount'):
            if args[key] > 0x7fffffff: raise ValueError('construction guard exceeds native integer range')
    if kind == 'research.replace':
        NativeGame._positive(args['expected_date'])
        if not 0 <= args['slot_id'] < 64: raise ValueError('native research slot must be in 0..63')
    stage = "build" if build else "post"
    date = args["expected_date"]
    if kind == 'construction.enqueue_state':
        payload = f"construction_enqueue_state_{stage} {tag} {date} {args['expected_queue_count']} {args['expected_target_amount']} {args['state_id']} {args['building_type_id']} {args['amount']}"
    elif kind.startswith('focus.continuous.'):
        NativeGame._positive(date)
        verb = 'set' if kind.endswith('.select') else 'drop'
        payload = f"{verb}_{stage} {date} {tag} {args['expected_regular_focus']} {args['expected_continuous_focus']} {args['expected_pp_raw']}"
        if verb == 'set': payload += ' ' + args['focus']
    elif kind == 'decision.select':
        NativeGame._positive(date)
        payload = f"{stage} {tag} {date} {args['expected_pp_raw']} {args['expected_cost_raw']} {args['decision']}"
    elif kind in {"research.select", "research.replace"}:
        if kind == 'research.replace' and args['expected_technology'] == args['technology']: raise ValueError('replacement target is unchanged')
        payload = f"{stage}_research{'_replace' if kind == 'research.replace' else ''} {date} {tag} {args['slot_id']} {args['expected_technology']} {args['technology']}"
    elif kind == "focus.select": payload = f"{stage}_focus {date} {tag} {args['expected_focus']} {args['focus']}"
    elif kind == "production.factories": payload = f"factories_{stage} {tag} {date} {args['line_handle']} {args['expected_requested']} {args['delta']}"
    elif kind == "production.priority": payload = f"priority_{stage} {tag} {date} {args['line_handle']} {args['expected_priority']} {args['priority']}"
    elif kind == "construction.priority": payload = f"construction_priority_{stage} {tag} {date} {args['line_handle']} {args['expected_priority']} {args['priority']}"
    elif kind == "construction.remove": payload = f"construction_remove_{stage} {tag} {date} {args['line_handle']} {args['expected_amount']} {args['amount']}"
    else: payload = f"law_{stage} {tag} {date} {args['expected_idea']} {args['idea']} {args['expected_pp_raw']} {args['expected_cost_raw']}"
    return MANAGEMENT_MODULES[management_module(kind)], payload


def acknowledged_submission(game, operation, payload, request_id, action):
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", request_id):
        raise ValueError("Invalid request ID")
    original = Path(game.journal) / (request_id + ".json")
    if not original.exists():
        return False
    previous = json.loads(original.read_text(encoding="utf-8"))
    expected = {"pid": game.pid, "creation_time": game.creation_time, "operation": operation,
                "payload": payload, "request_id": request_id}
    if previous["intent"] != expected:
        raise ValueError("Request ID belongs to another intent")
    if previous.get("status") != "received" or "receipt" not in previous:
        raise RuntimeError(f"Original {action} outcome is unknown; no automatic repost")
    return True


class NativeResultRejected(RuntimeError):
    """A registered handler replied with a typed rejection, not a transport failure."""

    def __init__(self, receipt):
        self.receipt = receipt
        super().__init__(json.dumps(receipt, ensure_ascii=False))


class NativeGame:
    ARMY_STOP_LIMIT = 64

    def __init__(self, pid: int, journal: Path):
        if type(pid) is not int or pid <= 0:
            raise ValueError("pid must be a positive integer")
        self.pid = pid
        self.journal = Path(journal)
        self.creation_time = process_creation_time(pid)

    def call(self, op: str, payload: str = "", *, request_id: str, allow_pending_replay: bool = True) -> dict:
        """Persist intent before dispatch, and retain receipt for reconciliation."""
        if ((op == "native_army_v1" and payload.startswith("post_transport "))
                or (op in {"native_air_bombing_priorities_v2", "native_navy_organization_v6",
                           "native_navy_ship_organization_v1"}
                    and payload.startswith("normalPost "))):
            allow_pending_replay = False
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", request_id):
            raise ValueError("invalid request ID")
        self.journal.mkdir(parents=True, exist_ok=True)
        path = self.journal / (request_id + ".json")
        if process_creation_time(self.pid) != self.creation_time:
            raise RuntimeError("game process restarted; reconcile the original session")
        intent = {"pid": self.pid, "creation_time": self.creation_time,
                  "operation": op, "payload": payload, "request_id": request_id}
        if path.exists():
            record = json.loads(path.read_text(encoding="utf-8"))
            if record["intent"] != intent:
                raise ValueError("request ID already has a different intent")
            if "receipt" in record:
                return self._result(record["receipt"])
            if not allow_pending_replay:
                raise RuntimeError("Original native outcome is unknown; no automatic repost")
        else:
            # Exclusive creation prevents overwriting another pending submission.
            with path.open("x", encoding="utf-8") as stream:
                json.dump({"intent": intent, "status": "pending"}, stream, indent=2)
        receipt = request(self.pid, op, payload, request_id=request_id)
        if process_creation_time(self.pid) != self.creation_time:
            # A receipt from a replaced process is not credited to this journal;
            # the pending intent stays on disk for reconciliation (native_capture
            # checks both sides of its reads the same way).
            raise RuntimeError("game process restarted during request; reconcile the original session")
        record = {"intent": intent, "status": "received", "receipt": receipt}
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(path)
        return self._result(receipt)

    @staticmethod
    def _result(receipt: dict) -> dict:
        if not receipt.get("ok"):
            raise RuntimeError(json.dumps(receipt, ensure_ascii=False))
        result = receipt["result"]
        if isinstance(result, dict) and result.get("ok") is False:
            raise NativeResultRejected(receipt)
        return result

    def status(self, *, request_id: str) -> dict:
        return self.call("main_status", request_id=request_id)

    def clock(self, *, request_id: str) -> dict:
        return self.call("native_clock_v1", "status", request_id=request_id)

    def step(self, hours: int, *, request_id: str) -> dict:
        if type(hours) is not int or not 1 <= hours <= 360:
            raise ValueError("turn hours must be 1..360")
        return self.call("native_clock_v1", f"step {hours}", request_id=request_id)

    def country_status(self, country: str, *, request_id: str) -> dict:
        return self.call("native_control_v1", "status " + self._country(country), request_id=request_id)

    def registered_army_state(self, country: str, *, request_id: str) -> dict:
        from native_army_organization import OPERATION_V7, HIERARCHY_OPERATION
        return {'membership': self.call(OPERATION_V7, 'list ' + country, request_id=request_id + '.members'),
                'hierarchy': self.call(HIERARCHY_OPERATION, 'list ' + country, request_id=request_id + '.groups')}

    def organization_status(self, *, request_id: str) -> dict:
        from native_organization_actions import OPERATION
        return self.call(OPERATION, 'status', request_id=request_id)

    def organization_state(self, country: str, *, request_id: str) -> dict:
        from native_organization_actions import OPERATION
        return self.call(OPERATION, 'list '+self._country(country), request_id=request_id)

    def control(self, expected: str, target: str, *, request_id: str) -> dict:
        return self.call("native_control_v1", f"tag {self._country(expected)} {self._country(target)}",
                         request_id=request_id)

    def set_ai(self, country: str, expected: bool, enabled: bool, *, request_id: str) -> dict:
        if type(expected) is not bool or type(enabled) is not bool:
            raise ValueError("AI states must be booleans")
        return self.call("native_control_v1", f"ai {self._country(country)} {int(expected)} {int(enabled)}",
                         request_id=request_id)

    def save(self, basename: str, *, request_id: str) -> dict:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,96}", basename):
            raise ValueError("save must be a simple basename")
        return self.call("native_control_v1", "save " + basename, request_id=request_id)

    def war_goals(self, country: str, *, request_id: str) -> dict:
        return self.call("native_diplomacy_v2", "goals " + self._country(country), request_id=request_id)

    def war_status(self, country: str, recipient: str, *, request_id: str) -> dict:
        return self.call("native_diplomacy_v2", f"read {self._country(country)} {self._country(recipient)}",
                         request_id=request_id)

    def declare_war(self, country: str, recipient: str, goal_handle: str, *, request_id: str,
                    construct_only: bool = False) -> dict:
        if not isinstance(goal_handle, str) or not re.fullmatch(r"0x[0-9a-fA-F]{1,16}", goal_handle):
            raise ValueError("goal handle must come from the owned goal snapshot")
        if country == recipient:
            raise ValueError("a country cannot declare war on itself")
        action = "build_declare" if construct_only else "post_declare"
        return self.call("native_diplomacy_v2",
                         f"{action} {self._country(country)} {self._country(recipient)} {goal_handle}",
                         request_id=request_id)

    def air(self, country: str, *, request_id: str) -> dict:
        return self.call("native_air_navy_v2", "air_list " + self._country(country), request_id=request_id)

    def navy(self, country: str, *, request_id: str) -> dict:
        return self.call("native_air_navy_v2", "navy_list " + self._country(country), request_id=request_id)

    def air_mission(self, country: str, wing_id: int, expected_mask: int, mission_bit: int,
                    enabled: bool, *, request_id: str, construct_only: bool = False) -> dict:
        self._positive(wing_id)
        self._nonnegative(expected_mask)
        self._positive(mission_bit)
        if mission_bit & (mission_bit - 1) or type(enabled) is not bool:
            raise ValueError("choose one supported mission bit and a boolean enabled state")
        action = "air_build" if construct_only else "air_post"
        return self.call("native_air_navy_v2",
                         f"{action} {self._country(country)} {wing_id} {expected_mask} {mission_bit} {int(enabled)}",
                         request_id=request_id)

    def air_region(self, country: str, wing_id: int, expected: int, target: int, *, request_id: str,
                   construct_only: bool = False) -> dict:
        self._positive(wing_id)
        self._nonnegative(expected)
        self._nonnegative(target)
        action = "air_region_build" if construct_only else "air_region_post"
        return self.call("native_air_navy_v2", f"{action} {self._country(country)} {wing_id} {expected} {target}",
                         request_id=request_id)

    def navy_mission(self, country: str, task_force_id: int, expected: int, target: int, *, request_id: str,
                     construct_only: bool = False) -> dict:
        self._positive(task_force_id)
        self._nonnegative(expected)
        if type(target) is not int or target not in (0, 1, 2, 3, 4, 5, 6, 7, 9):
            raise ValueError("unsupported naval mission type")
        action = "navy_build" if construct_only else "navy_post"
        return self.call("native_air_navy_v2", f"{action} {self._country(country)} {task_force_id} {expected} {target}",
                         request_id=request_id)

    def navy_regions(self, country: str, task_force_id: int, expected: list[int], target: list[int], *,
                     request_id: str, construct_only: bool = False) -> dict:
        """Set the selected task force's parent fleet regions, including its siblings."""
        self._positive(task_force_id)
        action = "navy_regions_build" if construct_only else "navy_regions_post"
        return self.call("native_air_navy_v2",
                         f"{action} {self._country(country)} {task_force_id} {self._region_csv(expected)} {self._region_csv(target)}",
                         request_id=request_id)

    @classmethod
    def _region_csv(cls, values: list[int]) -> str:
        if not isinstance(values, list) or len(values) > 32:
            raise ValueError("regions must be a list of at most 32 distinct IDs")
        for value in values:
            cls._positive(value)
        if len(set(values)) != len(values):
            raise ValueError("duplicate regions")
        return ",".join(map(str, values)) or "-"

    def diplomacy_request_action(self, country, kind, args, *, request_id, construct_only=False,
                                 native_diplomacy_send=False, native_diplomacy_reply=False):
        import native_diplomacy_actions as actions
        flags={'native_diplomacy_send':native_diplomacy_send,'native_diplomacy_reply':native_diplomacy_reply}
        if kind not in actions.FIELDS or flags[actions.FLAGS[kind]] is not True:
            raise ValueError('diplomacy write requires its separate explicit opt-in')
        if not actions.ready(self.call(actions.OPERATION,'status',request_id=request_id+'.cap')):
            raise RuntimeError('formal diplomacy request backend unavailable')
        op,payload=actions.payload(country,kind,args,build=construct_only)
        return self.call(op,payload,request_id=request_id)

    def advisor_status(self, *, request_id):
        from native_advisor_actions import OPERATION
        return self.call(OPERATION, 'status', request_id=request_id)

    def advisor_state(self, country, role, *, request_id):
        from native_advisors import NativeAdvisors
        from native_advisor_actions import OPERATION
        return NativeAdvisors(self, operation=OPERATION).inspect(country, role=role, request_id=request_id)

    def advisor_change(self, country, args, *, request_id, construct_only=False, native_advisors=False):
        import native_advisor_actions as advisor
        if native_advisors is not True: raise ValueError('advisor change requires explicit native_advisors')
        if not advisor.ready(self.advisor_status(request_id=request_id+'.cap')):
            raise RuntimeError('formal advisor backend is not ready')
        op, payload = advisor.payload(country, advisor.KIND, args, build=construct_only)
        return self.call(op, payload, request_id=request_id)

    def trade_status(self, *, request_id, all_resources=False):
        from native_trade_backend import for_plan, FLAG
        adapter = for_plan({FLAG: all_resources})
        return self.call(adapter.OPERATION, 'status', request_id=request_id)

    def trade_state(self, country, own_native_index, *, request_id, all_resources=False):
        from native_trade_backend import for_plan, FLAG
        adapter = for_plan({FLAG: all_resources})
        OPERATION, snapshot = adapter.OPERATION, adapter.snapshot
        control = self.country_status(country, request_id=request_id + '.control')['state']
        if control['country_index'] != own_native_index or control['played_index'] != own_native_index:
            raise RuntimeError('trade native identity differs from the currently played country')
        return snapshot({'snapshot': self.call(OPERATION, f'inspect {own_native_index}', request_id=request_id + '.inspect'),
                         'candidates': self.call(OPERATION, f'{"all_candidates" if all_resources else "candidates"} {own_native_index}', request_id=request_id + '.candidates'),
                         'country': country, 'paused': control['paused'], 'played': True})

    def units(self, country: str, *, request_id: str) -> dict:
        return self.call("native_move", "units " + self._country(country), request_id=request_id)

    def inspect(self, country: str, unit_id: int, *, request_id: str) -> dict:
        self._positive(unit_id)
        return self.call("native_move", f"inspect_unit {self._country(country)} {unit_id}", request_id=request_id)

    def move(self, country: str, unit_id: int, source: int, target: int, *, request_id: str,
             construct_only: bool = False) -> dict:
        for value in (unit_id, source, target):
            self._positive(value)
        if source == target:
            raise ValueError("source equals target")
        operation = "build_unit" if construct_only else "post_unit"
        return self.call("native_move", f"{operation} {self._country(country)} {unit_id} {source} {target}",
                         request_id=request_id)

    def army_stop(self, country: str, units: list[dict], expected_date: int, *, request_id: str,
                  construct_only: bool = False) -> dict:
        """Cancel 1..64 owned division orders with one vanilla queue command.

        Each unit requires unit_id, source and expected_path. An accepted queue
        receipt must be followed by observation; it is not a verified stop.
        """
        op, payload = self.army_stop_command(country, units, expected_date, build=construct_only)
        return self.call(op, payload, request_id=request_id)

    @classmethod
    def army_stop_command(cls, country: str, units: list[dict], expected_date: int, *, build=False):
        cls._positive(expected_date)
        if not isinstance(units, list) or not 1 <= len(units) <= cls.ARMY_STOP_LIMIT:
            raise ValueError(f"stop requires 1..{cls.ARMY_STOP_LIMIT} guarded units")
        rows, ids = [], set()
        for unit in units:
            if not isinstance(unit, dict) or set(unit) != {"unit_id", "source", "expected_path"}:
                raise ValueError("stop unit needs unit_id, source and expected_path")
            cls._positive(unit["unit_id"]); cls._positive(unit["source"])
            if unit["unit_id"] in ids: raise ValueError("duplicate unit")
            ids.add(unit["unit_id"])
            rows.append(f"{unit['unit_id']} {unit['source']} {cls._path_csv(unit['expected_path'])}")
        verb = "build_stop" if build else "post_stop"
        return "native_army_v1", f"{verb} {expected_date} {cls._country(country)} " + " ".join(rows)

    def army_replace(self, country: str, unit_id: int, source: int, expected_path: list[int],
                     target: int, expected_date: int, *, request_id: str,
                     construct_only: bool = False) -> dict:
        """Replace an existing order through the normal move constructor/queue."""
        for value in (unit_id, source, target, expected_date): self._positive(value)
        if source == target: raise ValueError("use army_stop to cancel an order")
        action = "build_replace" if construct_only else "post_replace"
        return self.call("native_army_v1", f"{action} {expected_date} {self._country(country)} {unit_id} {source} {self._path_csv(expected_path)} {target}", request_id=request_id)

    @staticmethod
    def group_capabilities(native_status: dict) -> dict:
        """Software batch availability requires the actually loaded native backend."""
        if not (native_status.get("operation") == "native_army_v1" and native_status.get("ready") is True
                and native_status.get("division_replace") is True):
            raise RuntimeError("group redeployment needs the ready native_army_v1 backend")
        return {"ready": True, "kind": "army.redeploy", "maximum_units": 12,
                "backend": "journaled_native_army_v1", "atomic": False}

    def army_redeploy(self, country: str, units: list[dict], target: int, expected_date: int, *,
                      request_id: str, construct_only: bool = False) -> dict:
        """Seal up to 64 explicit units, then post individually journaled orders.

        All native constructions must pass before the first post. This is not
        atomic: on rejection/unknown outcome, stop and reconcile the journal.
        """
        self._country(country); self._positive(target); self._positive(expected_date)
        if not isinstance(request_id, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,48}", request_id):
            raise ValueError("batch request ID must contain 1..48 safe characters")
        if not isinstance(units, list) or not 1 <= len(units) <= 64:
            raise ValueError("redeployment requires 1..64 guarded units")
        ids = set()
        for unit in units:
            if not isinstance(unit, dict) or set(unit) != {"unit_id", "source", "expected_path"}:
                raise ValueError("redeployment unit needs unit_id, source and expected_path")
            self._positive(unit["unit_id"]); self._positive(unit["source"]); self._path_csv(unit["expected_path"])
            if unit["unit_id"] in ids or unit["source"] == target: raise ValueError("duplicate unit or target equals source")
            ids.add(unit["unit_id"])
        built = [self.army_replace(country, unit["unit_id"], unit["source"], unit["expected_path"], target, expected_date,
                    request_id=f"{request_id}.build.{i:02d}", construct_only=True) for i, unit in enumerate(units)]
        if any(row.get("constructed_verified") is not True for row in built):
            raise RuntimeError("batch construction incomplete; no orders posted")
        receipts = []
        if not construct_only:
            for i, unit in enumerate(units):
                receipt = self.army_replace(country, unit["unit_id"], unit["source"], unit["expected_path"], target, expected_date,
                            request_id=f"{request_id}.post.{i:02d}")
                if receipt.get("queue_accepted") is not True or receipt.get("posted") is not True:
                    raise RuntimeError("batch order rejected; reconcile individual request journals")
                receipts.append({"unit_id": unit["unit_id"], "request_id": f"{request_id}.post.{i:02d}", "receipt": receipt})
        return {"ok": True, "kind": "native_army_redeployment_batch", "constructed_count": len(built),
                "posted_count": len(receipts), "effect_verified": False, "atomic": False, "orders": receipts}

    def army_transport(self, country: str, unit_id: int, source: int, target: int, expected_date: int, *,
                       request_id: str, construct_only: bool = False) -> dict:
        """Request normal port-to-port transport, with no existing movement path."""
        for value in (unit_id, source, target, expected_date): self._positive(value)
        if source == target: raise ValueError("source equals target")
        action = "build_transport" if construct_only else "post_transport"
        return self.call("native_army_v1", f"{action} {expected_date} {self._country(country)} {unit_id} {source} - {target}", request_id=request_id)

    @classmethod
    def _path_csv(cls, values: list[int]) -> str:
        if not isinstance(values, list) or len(values) > 8192:
            raise ValueError("path must be a list of at most 8192 province IDs")
        for value in values: cls._positive(value)
        return ",".join(map(str, values)) or "-"

    def management_status(self, module: str, *, request_id: str) -> dict:
        return self.call(MANAGEMENT_MODULES[module], "status", request_id=request_id)

    def management_state(self, module: str, country: str, *, request_id: str) -> dict:
        if module == occupation.MODULE:
            control = self.country_status(country, request_id=request_id + ".control")["state"]
            return occupation.collect(country, control, [], None,
                                      lambda wire: self.call(occupation.OPERATION, wire, request_id=request_id))
        verb = 'line_targets' if module == 'construction_add' else ("inspect" if module in {"research_focus", "progression", "research_replace"} else "list")
        result = self.call(MANAGEMENT_MODULES[module], f"{verb} {self._country(country)}", request_id=request_id)
        if module == lifecycle.MODULE:
            result['catalog'] = self.call(lifecycle.OPERATION, 'models ' + self._country(country), request_id=request_id + '.models')
        return result

    def garrison_support_state(self, country: str, peers: list[str], *, request_id: str) -> dict:
        support.validate_scope({country: peers}, [country])
        control = self.country_status(country, request_id=request_id + ".own")["state"]
        return support.collect(country, control, peers,
            lambda peer: self.country_status(peer, request_id=request_id + ".peer." + peer)["state"],
            lambda wire: self.call(support.OPERATION, wire, request_id=request_id + "." + wire.split()[0] + "." + wire.split()[-1]),
            {"pid": self.pid, "creation_time": self.creation_time})["snapshot"]

    def management_action(self, country: str, kind: str, args: dict, *, request_id: str,
                          construct_only: bool = False, enable_management_actions: bool = False) -> dict:
        if not enable_management_actions:
            raise ValueError("management actions require explicit enable_management_actions")
        op, payload = management_payload(self._country(country), kind, args, build=construct_only)
        capability = self.management_status(management_module(kind), request_id=request_id + ".cap")
        if not management_action_ready(kind, capability): raise RuntimeError("management backend is not live ready for this action")
        if domain := BILATERAL_ACTIONS.get(kind):
            domain.check_process(self, args)
            reads = {key: self.call(op, wire, request_id=request_id + "." + key)
                     for key, wire in domain.read_wires(country, kind, args, args["expected_date"], before=True)}
            if not domain.baseline(kind, args, reads):
                raise RuntimeError(f"{domain.MODULE} order disagrees with the current own observation")
            result = self.call(op, payload, request_id=request_id, allow_pending_replay=construct_only)
            if not domain.matches_receipt(kind, args, result, posted=not construct_only):
                raise RuntimeError(f"{domain.MODULE} receipt differs from the sealed action; inspect the original journal")
            return result
        if kind in occupation.FIELDS:
            control = self.country_status(country, request_id=request_id + ".control")["state"]
            subject = occupation.subjects.action_scope(kind, args) if kind in occupation.subjects.FIELDS else None
            targets = None if subject is not None else [args["target"]] if args.get("target") is not None else []
            snapshot = occupation.collect(country, control, targets,
                lambda tag: self.country_status(tag, request_id=request_id + ".target")["state"],
                lambda wire: self.call(op, wire, request_id=request_id + "." + wire.replace(" ", ".").split(".")[0]),
                kind=kind, subject_scope=subject, features=capability if subject is not None else None)
            if not occupation.baseline(kind, args, snapshot["snapshot"]):
                raise RuntimeError("Occupation command disagrees with the currently controlled government")
            return self.call(op, payload, request_id=request_id, allow_pending_replay=construct_only)
        return self.call(op, payload, request_id=request_id)

    @staticmethod
    def _country(value: str) -> str:
        if not re.fullmatch(r"[A-Z]{3}", value):
            raise ValueError("country must be a three-letter tag")
        return value

    @staticmethod
    def _positive(value: int):
        if type(value) is not int or not 0 < value <= 0x7fffffff:
            raise ValueError("IDs must be positive 32-bit integers")

    @staticmethod
    def _nonnegative(value: int):
        if type(value) is not int or not 0 <= value <= 0x7fffffff:
            raise ValueError("state values must be nonnegative 32-bit integers")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--journal", type=Path, required=True)
    parser.add_argument("--request-id", required=True)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status")
    sub.add_parser("clock")
    step = sub.add_parser("step")
    step.add_argument("hours", type=int)
    country_status = sub.add_parser("country")
    country_status.add_argument("country")
    control = sub.add_parser("control")
    control.add_argument("expected")
    control.add_argument("target")
    ai = sub.add_parser("ai")
    ai.add_argument("country")
    ai.add_argument("expected", type=int, choices=(0, 1))
    ai.add_argument("enabled", type=int, choices=(0, 1))
    save = sub.add_parser("save")
    save.add_argument("basename")
    for command in ("war-goals", "air", "navy"):
        sub.add_parser(command).add_argument("country")
    war_status = sub.add_parser("war-status")
    war_status.add_argument("country")
    war_status.add_argument("recipient")
    war = sub.add_parser("war")
    war.add_argument("country")
    war.add_argument("recipient")
    war.add_argument("goal_handle")
    war.add_argument("--construct-only", action="store_true")
    for command, fields in (("air-mission", ("wing_id", "expected_mask", "mission_bit", "enabled")),
                            ("air-region", ("wing_id", "expected", "target")),
                            ("navy-mission", ("task_force_id", "expected", "target"))):
        action = sub.add_parser(command)
        action.add_argument("country")
        for field in fields:
            action.add_argument(field, type=int, choices=(0, 1) if field == "enabled" else None)
        action.add_argument("--construct-only", action="store_true")
    navy_regions = sub.add_parser("navy-regions")
    navy_regions.add_argument("country")
    navy_regions.add_argument("task_force_id", type=int)
    navy_regions.add_argument("expected", type=json.loads, help="JSON array, e.g. []")
    navy_regions.add_argument("target", type=json.loads, help="JSON array, e.g. [9]")
    navy_regions.add_argument("--construct-only", action="store_true")
    units = sub.add_parser("units")
    units.add_argument("country")
    inspect = sub.add_parser("inspect")
    inspect.add_argument("country")
    inspect.add_argument("unit_id", type=int)
    for command in ("build", "move"):
        action = sub.add_parser(command)
        action.add_argument("country")
        for field in ("unit_id", "source", "target"):
            action.add_argument(field, type=int)
    stop = sub.add_parser("army-stop")
    stop.add_argument("country")
    stop.add_argument("expected_date", type=int)
    stop.add_argument("units", type=json.loads, help='JSON [{"unit_id":1098,"source":611,"expected_path":[778]}]')
    stop.add_argument("--construct-only", action="store_true")
    replace = sub.add_parser("army-replace")
    replace.add_argument("country")
    for field in ("expected_date", "unit_id", "source", "target"): replace.add_argument(field, type=int)
    replace.add_argument("expected_path", type=json.loads)
    replace.add_argument("--construct-only", action="store_true")
    transport = sub.add_parser("army-transport")
    transport.add_argument("country")
    for field in ("expected_date", "unit_id", "source", "target"): transport.add_argument(field, type=int)
    transport.add_argument("--construct-only", action="store_true")
    redeploy = sub.add_parser("army-redeploy")
    redeploy.add_argument("country")
    redeploy.add_argument("expected_date", type=int)
    redeploy.add_argument("target", type=int)
    redeploy.add_argument("units", type=json.loads)
    redeploy.add_argument("--construct-only", action="store_true")
    for command in ("management-status", "management-state", "management-action"):
        action = sub.add_parser(command)
        action.add_argument("module", choices=MANAGEMENT_MODULES)
        if command != "management-status": action.add_argument("country")
        if command == "management-action":
            action.add_argument("kind", choices=MANAGEMENT_FIELDS)
            action.add_argument("args", type=json.loads)
            action.add_argument("--construct-only", action="store_true")
            action.add_argument("--enable-management-actions", action="store_true")
    args = parser.parse_args()
    game = NativeGame(args.pid, args.journal)
    kwargs = {"request_id": args.request_id}
    if args.command == "management-status":
        result = game.management_status(args.module, **kwargs)
    elif args.command == "management-state":
        result = game.management_state(args.module, args.country, **kwargs)
    elif args.command == "management-action":
        if management_module(args.kind) != args.module: parser.error("kind does not belong to module")
        result = game.management_action(args.country, args.kind, args.args, construct_only=args.construct_only,
                                        enable_management_actions=args.enable_management_actions, **kwargs)
    elif args.command == "status":
        result = game.status(**kwargs)
    elif args.command == "clock":
        result = game.clock(**kwargs)
    elif args.command == "step":
        result = game.step(args.hours, **kwargs)
    elif args.command == "country":
        result = game.country_status(args.country, **kwargs)
    elif args.command == "control":
        result = game.control(args.expected, args.target, **kwargs)
    elif args.command == "ai":
        result = game.set_ai(args.country, bool(args.expected), bool(args.enabled), **kwargs)
    elif args.command == "save":
        result = game.save(args.basename, **kwargs)
    elif args.command == "war-goals":
        result = game.war_goals(args.country, **kwargs)
    elif args.command == "war-status":
        result = game.war_status(args.country, args.recipient, **kwargs)
    elif args.command == "war":
        result = game.declare_war(args.country, args.recipient, args.goal_handle,
                                  construct_only=args.construct_only, **kwargs)
    elif args.command in ("air", "navy"):
        result = getattr(game, args.command)(args.country, **kwargs)
    elif args.command == "air-mission":
        result = game.air_mission(args.country, args.wing_id, args.expected_mask, args.mission_bit,
                                  bool(args.enabled), construct_only=args.construct_only, **kwargs)
    elif args.command == "air-region":
        result = game.air_region(args.country, args.wing_id, args.expected, args.target,
                                 construct_only=args.construct_only, **kwargs)
    elif args.command == "navy-mission":
        result = game.navy_mission(args.country, args.task_force_id, args.expected, args.target,
                                   construct_only=args.construct_only, **kwargs)
    elif args.command == "navy-regions":
        result = game.navy_regions(args.country, args.task_force_id, args.expected, args.target,
                                   construct_only=args.construct_only, **kwargs)
    elif args.command == "army-stop":
        result = game.army_stop(args.country, args.units, args.expected_date, construct_only=args.construct_only, **kwargs)
    elif args.command == "army-replace":
        result = game.army_replace(args.country, args.unit_id, args.source, args.expected_path, args.target,
                                   args.expected_date, construct_only=args.construct_only, **kwargs)
    elif args.command == "army-transport":
        result = game.army_transport(args.country, args.unit_id, args.source, args.target,
                                     args.expected_date, construct_only=args.construct_only, **kwargs)
    elif args.command == "army-redeploy":
        result = game.army_redeploy(args.country, args.units, args.target,
                                    args.expected_date, construct_only=args.construct_only, **kwargs)
    elif args.command == "units":
        result = game.units(args.country, **kwargs)
    elif args.command == "inspect":
        result = game.inspect(args.country, args.unit_id, **kwargs)
    else:
        result = game.move(args.country, args.unit_id, args.source, args.target,
                           construct_only=args.command == "build", **kwargs)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
