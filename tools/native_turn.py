"""Run a frozen, journaled military turn through NativeGame only."""
from __future__ import annotations
import native_military_access_granted_revoke as granted_revoke
import native_diplomatic_guarantee_revoke as guarantee
import native_diplomatic_guarantee_create as guarantee_create
import native_diplomatic_improve_relations as improve_relations
import native_justification_actions as justification
import native_division_template_actions as templates
import native_recruitment_actions as recruitment
import native_logistics_construction_actions as logistics
import native_division_template_edit_actions as template_edit

import argparse
import copy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import time
import uuid

import native_occupation_actions as occupation
import native_garrison_support_actions as support
import native_conditional_peace_actions as surrender
from native_game import NativeGame, BILATERAL_ACTIONS, BILATERAL_MODULES, BILATERAL_SENDS, DIPLOMATIC_RELATION_ACTIONS, MANAGEMENT_FIELDS, MANAGEMENT_MODULES, management_module, management_payload, management_resources, management_action_ready, management_snapshot, construction_target_amount, validate_management_order, MANAGEMENT_ORDER_CONSTRAINT
from native_rpc import NativeRpcError
from native_pacing import event_requires_review, validate_policy
import player_change_review as change_review
import private_review_clock as private_clock
import native_organization_actions as organization
import native_army_actions as army_org
import native_army_tree_actions as army_tree
import native_army_ef_actions as army_ef
import native_air_navy_actions as sea_air
import native_production_actions as lifecycle
import native_production_backend as production_backend
import native_production_active_naval_actions as active_naval
import native_trade_actions as trade
import native_trade_backend as trade_backend
import native_advisor_actions as advisor
import native_diplomacy_actions as diplomacy_actions
import native_army_receipts as army_receipts

SCHEMA = "iron.native-turn.v1"
AIR = "native_air_navy_v2"
WAR = "native_diplomacy_v2"
GROUP_KIND = "army.redeploy"
GROUP_LIMIT = 12
STOP_KIND = "army.stop_selected"
STRATEGIC_KIND = army_receipts.STRATEGIC_KIND
STOP_LIMIT = NativeGame.ARMY_STOP_LIMIT
ROSTER_KINDS = {GROUP_KIND, STOP_KIND}
MOVEMENT_KINDS = frozenset({GROUP_KIND, STRATEGIC_KIND, "division.move", "division.replace", "division.transport"})
ARMY_KINDS = MOVEMENT_KINDS | {"division.stop", STOP_KIND}


def terminal_save_basename(plan, run_id):
    return plan.get("save_basename", "iron_turn") + "_" + run_id


FIELDS = {
    organization.KIND: organization.FIELDS,
    **army_org.FIELDS,
    **army_tree.FIELDS,
    **army_ef.FIELDS,
    **templates.FIELDS,
    **recruitment.FIELDS,
    **logistics.FIELDS,
    **template_edit.FIELDS,
    **{kind: domain.FIELDS[kind] for kind, domain in DIPLOMATIC_RELATION_ACTIONS.items()},
    **justification.FIELDS,
    **sea_air.FIELDS,
    **trade.FIELDS,
    **advisor.FIELDS,
    **diplomacy_actions.FIELDS,
    GROUP_KIND: {"units", "target", "expected_date"},
    STOP_KIND: {"units", "expected_date"},
    "division.move": {"unit_id", "source", "target"},
    "division.stop": {"unit_id", "source", "expected_path", "expected_date"},
    "division.replace": {"unit_id", "source", "target", "expected_path", "expected_date"},
    "division.transport": {"unit_id", "source", "target", "expected_path", "expected_date"},
    STRATEGIC_KIND: {"unit_id", "source", "target", "expected_path", "expected_date"},
    "diplomacy.declare_war": {"recipient", "goal_handle"},
    "air.mission": {"wing_id", "expected_mask", "mission_bit", "enabled"},
    "air.region": {"wing_id", "expected_region", "target_region"},
    "navy.mission": {"task_force_id", "expected_type", "mission_type"},
    "navy.regions": {"task_force_id", "expected_regions", "target_regions"},
}


def _integer(value, *, minimum=1, maximum=0x7fffffff):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f"expected integer {minimum}..{maximum}")


def _tag(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Z]{3}", value):
        raise ValueError("country tags must be three uppercase letters")


def action_units(action):
    """The complete explicitly selected roster, never an inferred army membership."""
    if action["kind"] in ROSTER_KINDS: return action["units"]
    return [{key: action[key] for key in ("unit_id", "source", "expected_path") if key in action}] if action["kind"] in ARMY_KINDS else []


def member_actions(action):
    if action["kind"] != GROUP_KIND: return [action]
    return [{"id": action["id"], "kind": "division.replace", **unit,
             "target": action["target"], "expected_date": action["expected_date"]} for unit in action["units"]]


def arrival_status(action, state):
    units = action_units(action)
    state = state or {}
    rows = {row["unit_id"]: row for row in state.get("units", [])} if action["kind"] == GROUP_KIND else {units[0]["unit_id"]: state}
    arrived, pending, unknown = [], [], []
    for unit in units:
        uid=unit["unit_id"]; row=rows.get(uid)
        if row is None or row.get("available") is False or "province" not in row: unknown.append(uid)
        elif row["province"] == action["target"]: arrived.append(uid)
        else: pending.append(uid)
    return {"all_arrived": bool(units) and len(arrived)==len(units), "arrived_unit_ids": arrived,
            "pending_unit_ids": pending, "unknown_unit_ids": unknown}


def action_arrival(action, state):
    return arrival_status(action, state)["all_arrived"]


def stop_status(action, state):
    rows = {row["unit_id"]: row for row in state.get("units", [])}
    stopped, unconfirmed, unknown = [], [], []
    for unit in action_units(action):
        uid = unit["unit_id"]
        row = rows.get(uid)
        if not row or row.get("available") is False or type(row.get("province")) is not int or not isinstance(row.get("path"), list):
            unknown.append(uid)
        elif row["province"] == unit["source"] and not row["path"]:
            stopped.append(uid)
        else:
            unconfirmed.append(uid)
    return {"stopped_unit_ids": stopped, "unconfirmed_unit_ids": unconfirmed, "unknown_unit_ids": unknown}


def stop_receipt_verified(receipt, action, *, posted):
    """Bind the native constructor's verified handle list to the complete sealed roster."""
    if (receipt.get("kind") != "native_army_stop" or receipt.get("constructed_verified") is not True
            or receipt.get("posted") is not posted or receipt.get("queue_accepted") is not posted
            or receipt.get("date_raw") != action["expected_date"]):
        return False
    before = receipt.get("before")
    units = action_units(action)
    if not isinstance(before, list) or len(before) != len(units):
        return False
    for row, unit in zip(before, units):
        if not isinstance(row, dict):
            return False
        handle = row.get("handle")
        if (not isinstance(handle, str) or not re.fullmatch(r"0x[0-9a-fA-F]{1,16}", handle)
                or int(handle, 16) >> 32 != unit["unit_id"]
                or row.get("province") != unit["source"] or row.get("path") != unit["expected_path"]):
            return False
    return True


GUARANTEE_EFFECT_MODULES = (guarantee, guarantee_create)
DIPLOMATIC_RECORDED_EFFECTS = {kind: module for module in (*GUARANTEE_EFFECT_MODULES, improve_relations)
                              for kind in module.FIELDS}
DIPLOMATIC_BASELINE_SAVES = {guarantee: guarantee.SAVE_PURPOSE + "_before",
                            guarantee_create: "diplomatic_guarantee_create_before",
                            improve_relations: "diplomatic_improve_relations_before"}
MANAGEMENT_EFFECT_SAVES = {domain.SAVE_PURPOSE: domain for domain in
                           (occupation, *BILATERAL_MODULES.values(), *DIPLOMATIC_BASELINE_SAVES)}
MANAGEMENT_EFFECT_SAVES.update({purpose: domain for domain, purpose in DIPLOMATIC_BASELINE_SAVES.items()})
BILATERAL_OPERATIONS = frozenset(domain.OPERATION for domain in BILATERAL_MODULES.values())


def action_commands(tag, action, *, build=False, trade_adapter=trade, production_adapter=lifecycle):
    return [NativeTurn.payload(tag, member, build=build, trade_adapter=trade_adapter, production_adapter=production_adapter) for member in member_actions(action)]


def validate_plan(plan: dict) -> dict:
    """Validate the entire schema before connecting to or changing the game."""
    if not isinstance(plan, dict) or set(plan) - {"schema", "label", "countries", "step_hours", "disable_ai", "save_basename", "clock_policy", "clock_selection", change_review.PLAN, private_clock.PLAN, "enable_management_actions", "native_army_tree", templates.FLAG, recruitment.FLAG, logistics.FLAG, *template_edit.FLAGS, *(domain.FLAG for domain in DIPLOMATIC_RELATION_ACTIONS.values()), justification.FLAG, "native_production_extended", "native_production_active_naval", "native_resource_trade", "native_resource_trade_lifecycle", "native_resource_trade_all_resources", "native_advisors", "native_diplomacy_send", "native_diplomacy_reply", *sea_air.FLAGS, *army_ef.FLAGS}:
        raise ValueError("unknown plan fields")
    if plan.get("schema") != SCHEMA:
        raise ValueError(f"schema must be {SCHEMA}")
    if type(plan.get("enable_management_actions", False)) is not bool: raise ValueError("enable_management_actions must be boolean")
    for flag in diplomacy_actions.FLAGS.values():
        if type(plan.get(flag,False)) is not bool: raise ValueError(flag+' must be boolean')
    if type(plan.get('native_advisors', False)) is not bool: raise ValueError('native_advisors must be boolean')
    for flag in sea_air.FLAGS:
        if type(plan.get(flag,False)) is not bool:raise ValueError(flag+' must be boolean')
    if type(plan.get(justification.FLAG,False))is not bool:raise ValueError("justification flag must be boolean")
    if any(type(plan.get(domain.FLAG, False)) is not bool for domain in DIPLOMATIC_RELATION_ACTIONS.values()):
        raise ValueError("military access cancellation flags must be boolean")
    if type(plan.get(recruitment.FLAG,False)) is not bool:raise ValueError("recruitment flag must be boolean")
    if type(plan.get(logistics.FLAG,False)) is not bool:raise ValueError("logistics construction flag must be boolean")
    for flag in template_edit.FLAGS:
        if type(plan.get(flag,False)) is not bool:raise ValueError("template edit flag must be boolean")
    if type(plan.get(templates.FLAG,False)) is not bool:raise ValueError("template flag must be boolean")
    for flag in army_ef.FLAGS:
        if type(plan.get(flag,False))is not bool:raise ValueError('army E/F flag must be boolean')
    if type(plan.get('native_army_tree',False)) is not bool: raise ValueError('native_army_tree must be boolean')
    trade_backend.validate_flags(plan)
    if type(plan.get(active_naval.FLAG,False))is not bool:raise ValueError(active_naval.FLAG+" must be boolean")
    production_adapter=production_backend.for_plan(plan)
    if plan.get(production_backend.FLAG) and not plan.get("enable_management_actions"):raise ValueError("extended production requires enable_management_actions")
    adapter = trade_backend.for_plan(plan)
    if type(plan.get('native_resource_trade', False)) is not bool: raise ValueError('native_resource_trade must be boolean')
    if type(plan.get('native_resource_trade_lifecycle', False)) is not bool: raise ValueError('native_resource_trade_lifecycle must be boolean')
    if plan.get('native_resource_trade_lifecycle') and not plan.get('native_resource_trade'): raise ValueError('trade lifecycle requires native_resource_trade')
    fields = {**FIELDS, **(MANAGEMENT_FIELDS if plan.get("enable_management_actions") else {})}
    _integer(plan.get("step_hours"), maximum=720)
    if "clock_policy" in plan:
        policy = validate_policy(plan["clock_policy"])
        if plan["step_hours"] > policy["maximum_hours"]:
            raise ValueError("step_hours exceeds the sealed clock policy maximum")
    if "clock_selection" in plan:
        selection = plan["clock_selection"]
        if (not isinstance(selection, dict) or set(selection) != {"reason", "shared_clock"}
                or selection["reason"] not in {"peace", "war", "critical_event", "fixed"}
                or selection["shared_clock"] is not True):
            raise ValueError("clock_selection needs a policy reason and shared_clock=true")
    if type(plan.get("disable_ai", True)) is not bool:
        raise ValueError("disable_ai must be boolean")
    if "save_basename" in plan and (not isinstance(plan["save_basename"], str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,70}", plan["save_basename"])):
        raise ValueError("save_basename must contain 1..70 letters, digits, hyphens or underscores")
    countries = plan.get("countries")
    if not isinstance(countries, list) or not 2 <= len(countries) <= 5:
        raise ValueError("a native turn needs 2..5 countries")
    tags, ids, resources = set(), set(), set()
    for country in countries:
        if not isinstance(country, dict) or set(country) != {"tag", "actions"}:
            raise ValueError("country requires exactly tag and actions")
        tag = country["tag"]; _tag(tag)
        if tag in tags:
            raise ValueError("country tags must be distinct")
        tags.add(tag)
        actions = country["actions"]
        if not isinstance(actions, list) or len(actions) > 6:
            raise ValueError("each country allows at most six actions")
        if any(a.get('kind') in logistics.FIELDS for a in actions) and sum(a.get('kind') in logistics.FIELDS or a.get('kind','').startswith('construction.') for a in actions)>1:raise ValueError('one logistics construction/queue action per frozen country batch')
        for action in actions:
            if not isinstance(action, dict) or action.get("kind") not in fields:
                raise ValueError("unknown native action kind")
            kind = action["kind"]
            expected_fields = fields[kind] | {"id", "kind"}
            if kind in sea_air.GROUND_COMMANDS and sea_air.GROUND_BASELINE in action:
                expected_fields.add(sea_air.GROUND_BASELINE)
                ground = action[sea_air.GROUND_BASELINE]
                if not isinstance(ground, dict) or set(ground) != {'date_raw', 'wing_handle', 'base_handle'}:
                    raise ValueError("invalid frozen own ground-wing baseline")
                _integer(ground['date_raw'])
                wing = int(sea_air._handle(ground['wing_handle'], 'ground wing'), 16)
                base = int(sea_air._handle(ground['base_handle'], 'ground air base'), 16)
                if wing & 0xffffffff != 69 or wing >> 32 != action.get('wing_id') or base & 0xffffffff != 65:
                    raise ValueError("ground-wing identity differs from the selected wing or air base")
            if set(action) != expected_fields:
                raise ValueError(f"wrong fields for {kind}")
            action_id = action["id"]
            if not isinstance(action_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", action_id) or action_id in ids:
                raise ValueError("action IDs must be unique 1..40 character names")
            ids.add(action_id)
            for field in ("unit_id", "source", "target", "wing_id", "task_force_id"):
                if field in action and (kind not in occupation.FIELDS or field != "target"):
                    if kind==sea_air.SUPPLY and field=='target':_integer(action[field],minimum=0,maximum=2)
                    else:_integer(action[field])
            for field in ("expected_mask", "expected_region", "target_region"):
                if field in action: _integer(action[field], minimum=0, maximum=0xffffffff)
            if kind in MOVEMENT_KINDS - {GROUP_KIND} and action["source"] == action["target"]:
                raise ValueError("move source equals target")
            if kind in ARMY_KINDS - (ROSTER_KINDS | {"division.move"}):
                _integer(action["expected_date"])
                NativeGame._path_csv(action["expected_path"])
                if kind == "division.transport" and action["expected_path"]:
                    raise ValueError("stop existing orders before transport")
            if kind == GROUP_KIND:
                _integer(action["expected_date"])
                if not isinstance(action["units"], list) or not 2 <= len(action["units"]) <= GROUP_LIMIT:
                    raise ValueError("group requires 2..12 explicit units")
                for unit in action["units"]:
                    if not isinstance(unit, dict) or set(unit) != {"unit_id", "source", "expected_path"}:
                        raise ValueError("group unit requires unit_id/source/expected_path")
                    _integer(unit["unit_id"]); _integer(unit["source"]); NativeGame._path_csv(unit["expected_path"])
                    if unit["source"] == action["target"]: raise ValueError("group target equals member source")
            if kind == STOP_KIND:
                units = action["units"]
                if not isinstance(units, list) or not 2 <= len(units) <= STOP_LIMIT:
                    raise ValueError(f"selected stop requires 2..{STOP_LIMIT} explicit units")
                NativeGame.army_stop_command(tag, units, action["expected_date"], build=True)
                if any(not unit["expected_path"] for unit in units):
                    raise ValueError("each selected stop unit requires an existing order path")
            if kind == "diplomacy.declare_war":
                _tag(action["recipient"])
                if action["recipient"] == tag or not isinstance(action["goal_handle"], str) or not re.fullmatch(r"0x[0-9a-fA-F]{1,16}", action["goal_handle"]) or int(action["goal_handle"], 16) == 0:
                    raise ValueError("declaration needs another country and a nonzero hexadecimal owned goal handle")
            if kind == "air.mission":
                bit = action["mission_bit"]; _integer(bit, maximum=0x80000000)
                if bit & (bit - 1) or type(action["enabled"]) is not bool:
                    raise ValueError("mission_bit must be a single bit and enabled a boolean")
            if kind == "navy.mission":
                for field in ("expected_type", "mission_type"): _integer(action[field], minimum=0, maximum=9)
                if action["mission_type"] == 8:
                    raise ValueError("navy mission type 8 has no normal UI choice")
            if kind == "navy.regions":
                for field in ("expected_regions", "target_regions"):
                    regions = action[field]
                    if not isinstance(regions, list) or len(regions) > 32:
                        raise ValueError("navy regions must be lists of at most 32 IDs")
                    for value in regions: _integer(value)
                    if len(set(regions)) != len(regions): raise ValueError("duplicate region IDs")
            if kind in diplomacy_actions.FIELDS:
                if plan.get(diplomacy_actions.FLAGS[kind]) is not True: raise ValueError('diplomacy action needs separate opt-in')
                diplomacy_actions.payload(tag,kind,{k:action[k] for k in diplomacy_actions.FIELDS[kind]},build=True)
            if kind in advisor.FIELDS:
                if plan.get('native_advisors') is not True: raise ValueError('advisor requires explicit native_advisors')
                advisor.payload(tag, kind, {k: action[k] for k in advisor.FIELDS[kind]}, build=True)
            if kind in trade.FIELDS:
                if adapter is trade and plan.get('native_resource_trade') is not True: raise ValueError('trade requires explicit native_resource_trade')
                if adapter is trade and kind in trade.LIFECYCLE_KINDS and plan.get('native_resource_trade_lifecycle') is not True: raise ValueError('trade lifecycle requires explicit native_resource_trade_lifecycle')
                adapter.payload(tag, kind, {k: action[k] for k in trade.FIELDS[kind]}, build=True)
            if kind in MANAGEMENT_FIELDS:
                if kind in active_naval.FIELDS and plan.get(active_naval.FLAG)is not True:raise ValueError("active naval action requires explicit independent opt-in")
                management_payload(tag, kind, {k: action[k] for k in MANAGEMENT_FIELDS[kind]}, production_adapter=production_adapter)
            if kind in sea_air.FIELDS:
                if plan.get(sea_air.domain(kind)['flag'])is not True:raise ValueError('sea/air action requires explicit domain flag')
                sea_air.payload(tag,kind,{k:action[k]for k in sea_air.FIELDS[kind]},build=True)
            if kind in justification.FIELDS:
                if plan.get(justification.FLAG)is not True:raise ValueError("justification requires separate opt-in")
                justification.payload(tag,kind,justification.frozen_args(action),build=True)
            if cancellation := DIPLOMATIC_RELATION_ACTIONS.get(kind):
                if plan.get(cancellation.FLAG) is not True:
                    raise ValueError("military access cancellation requires its separate opt-in")
                cancellation.payload(tag, kind, cancellation.frozen_args(action), build=True)
            if kind in template_edit.FIELDS:
                if plan.get(template_edit.domain(kind)['flag']) is not True:raise ValueError("template action requires separate explicit opt-in")
                template_edit.payload(tag,kind,{k:action[k] for k in template_edit.FIELDS[kind]},build=True)
            if kind in recruitment.FIELDS:
                if plan.get(recruitment.FLAG) is not True:raise ValueError("recruitment requires explicit opt-in")
                recruitment.payload(tag,kind,{k:action[k] for k in recruitment.FIELDS[kind]},build=True)
            if kind in logistics.FIELDS:
                if plan.get(logistics.FLAG) is not True:raise ValueError("logistics requires explicit opt-in")
                logistics.payload(tag,kind,{k:action[k] for k in logistics.FIELDS[kind]},build=True)
            if kind in templates.FIELDS:
                if plan.get(templates.FLAG) is not True:raise ValueError("template action requires separate explicit opt-in")
                templates.payload(tag,kind,{k:action[k] for k in templates.FIELDS[kind]},build=True)
            if kind in army_ef.FIELDS:
                if plan.get(army_ef.domain(kind)['flag'])is not True:raise ValueError('army E/F action requires explicit flag')
                army_ef.payload(tag,kind,action,build=True)
            if kind in army_tree.FIELDS:
                if plan.get('native_army_tree') is not True:raise ValueError('ArmyGroup actions require native_army_tree')
                army_tree.payload(tag,kind,{k:action[k] for k in army_tree.FIELDS[kind]},build=True)
            if kind in army_org.FIELDS:
                army_org.payload(tag,kind,{k:action[k] for k in army_org.FIELDS[kind]},build=True)
            if kind == organization.KIND:
                organization.payload(tag,{k:action[k] for k in organization.FIELDS},build=True)
            identity = action.get("unit_id", action.get("wing_id", action.get("task_force_id", action.get("recipient"))))
            affected = [(tag, "division.order", row["unit_id"]) for row in action_units(action)] if kind in ARMY_KINDS else [(tag, kind, identity)]
            if kind in MANAGEMENT_FIELDS: affected = [(tag, *resource) for resource in management_resources(kind, action)]
            if domain := BILATERAL_ACTIONS.get(kind):
                affected = [(domain.MODULE, *sorted((tag, action["peer"])))]
            if kind in diplomacy_actions.FIELDS: affected = justification.scoped_resources(tag,diplomacy_actions.resources(kind,action))
            if kind in DIPLOMATIC_RELATION_ACTIONS: affected = justification.scoped_resources(tag,DIPLOMATIC_RELATION_ACTIONS[kind].resources(kind,action))
            if kind in justification.FIELDS:affected=justification.scoped_resources(tag,justification.resources(kind,action))
            if kind in advisor.FIELDS: affected = [(tag,*resource) for resource in advisor.resources(kind,action)]
            if kind in trade.FIELDS: affected = [(tag,*resource) for resource in trade.resources(kind,action)]
            if kind in sea_air.FIELDS: affected=[(tag,*resource)for resource in sea_air.resources(kind,action)]
            if kind in template_edit.FIELDS:affected=[(tag,*r) for r in template_edit.resources(kind,action)]
            if kind in recruitment.FIELDS:affected=[(tag,*r) for r in recruitment.resources(kind,action)]
            if kind in logistics.FIELDS:affected=[(tag,*r) for r in logistics.resources(kind,action)]
            if kind in templates.FIELDS:affected=[(tag,*r) for r in templates.resources(kind,action)]
            if kind in army_ef.FIELDS: affected=[(tag,*r)for r in army_ef.resources(kind,action)]
            if kind in army_tree.FIELDS: affected = [(tag,*resource) for resource in army_tree.resources(kind,action)]
            if kind in army_org.FIELDS: affected = [(tag,*resource) for resource in army_org.resources(kind,action)]
            if kind == organization.KIND: affected = [(tag,*resource) for resource in organization.resources(action)]
            if kind in sea_air.GROUND_COMMANDS and any(
                    a['kind'] in sea_air.FIELDS or sea_air.GROUND_BASELINE in a for a in actions):
                affected = [(tag, 'air.command', action['wing_id'])]
            elif kind in ('navy.mission', 'navy.regions') and any(a['kind'] in sea_air.FIELDS for a in actions):
                affected = [(tag, 'navy.command', action['task_force_id'])]
            for resource in affected:
                if resource in resources: raise ValueError("two actions change the same guarded field")
                resources.add(resource)
        if any(a['kind'] == advisor.KIND for a in actions) and any(a['kind'] == 'focus.select' for a in actions):
            raise ValueError('advisor change conflicts with focus PP/CP side effects in the same frozen batch')
        validate_management_order([action["kind"] for action in actions])
        sea_air.validate_navy_mutation_batch(action["kind"] for action in actions)
        sea_air.validate_air_training_batch(action["kind"] for action in actions)
        sea_air.validate_construction_queue_batch(action["kind"] for action in actions)
        sea_air.validate_army_inventory_batch(action["kind"] for action in actions)
        sea_air.validate_production_inventory_batch(action["kind"] for action in actions)
        sea_air.validate_scientist_focus_batch(action["kind"] for action in actions)
    selected = [action for country in countries for action in country["actions"]]
    if any(surrender.accepts(action) for action in selected) and len(selected) != 1:
        raise ValueError("Accepting conditional surrender must be the only action of its turn")
    if any(action['kind'] in DIPLOMATIC_RECORDED_EFFECTS for action in selected) and len(selected) != 1:
        raise ValueError("Diplomatic relation actions with exact saved fees need a separate sealed turn")
    if change_review.PLAN in plan:
        change_review.validate_plan_conditions(plan[change_review.PLAN], tags)
    if private_clock.PLAN in plan:
        if change_review.PLAN in plan:
            raise ValueError("A private schedule owns all change conditions")
        private_clock.validate_window(plan[private_clock.PLAN], tags, plan["step_hours"])
    return plan


class NativeTurn:
    def __init__(self, game, plan, output: Path, *, save_dir: Path | None = None,
                 timeout: float = 900, poll_interval: float = 0.1,
                 trajectory_provider=None, event_provider=None, boundary_observer=None, save_parser=None,
                 change_sampler=None, prior_change_samples=(), peace_observer=None):
        self.plan = validate_plan(plan)
        self.trade = trade_backend.for_plan(self.plan)
        self.production=production_backend.for_plan(self.plan)
        self.game, self.output, self.save_dir = game, Path(output), save_dir
        self.save_parser=save_parser
        self.private_clock = self.plan.get(private_clock.PLAN)
        self.change_conditions = (private_clock.active_conditions(self.private_clock) if self.private_clock
                                  else self.plan.get(change_review.PLAN, {}))
        self.prior_change_samples = list(prior_change_samples)
        self.boundary_reason, self.boundary_details = None, None
        self.change_sampler = change_sampler or change_review.sample_native
        if change_sampler is None and change_review.needs_save(self.change_conditions) and save_dir is None:
            raise ValueError("organisation and battle review need a verified normal save destination")
        self.change_samples = []
        self.change_reports = {}
        if any(a['kind'] in {**templates.FIELDS,**template_edit.FIELDS,**recruitment.FIELDS,**logistics.FIELDS} for c in self.plan['countries'] for a in c['actions']) and save_dir is None:
            raise ValueError('template lifecycle requires a verified same-date normal save destination')
        self.template_save_cache = {}
        self.template_mutation_epoch = 0
        if any(a["kind"]in (sea_air.LIFECYCLE|{sea_air.HOME, sea_air.transfer_cancel.KIND}|sea_air.SUPPLY_SETTINGS) for c in self.plan["countries"]for a in c["actions"])and save_dir is None:
            raise ValueError("sea/air inventory action requires a verified same-date normal save destination")
        selected = [action for country in self.plan["countries"] for action in country["actions"]]
        if save_dir is None and any(a["kind"] in occupation.FIELDS or
                (a["kind"] in BILATERAL_ACTIONS and BILATERAL_ACTIONS[a["kind"]].requires_save(a["kind"])) for a in selected):
            raise ValueError("Occupation and bilateral effects need a verified same-date normal save destination")
        if any(a["kind"] in surrender.FIELDS for a in selected) and peace_observer is None:
            raise ValueError("Conditional surrender needs the native peace agenda before dispatch")
        self.timeout, self.poll_interval = timeout, poll_interval
        self.run_id = uuid.uuid4().hex[:16]
        self.sequence = 0
        self.current = self.initial = None
        self.date_raw = None
        self.events = []
        self.first_arrivals = {}
        self.boundary_wars = None
        self.clock_interruption = None
        self.actual_step_hours = None
        self.early_end = None
        self.main_status = None
        self.resuming = False
        self.trajectory_provider = trajectory_provider
        self.event_provider = event_provider
        self.boundary_observer = boundary_observer
        self.peace_observer = peace_observer

    def event(self, event_type, *, durable=False, **data):
        row = {"event": event_type, "utc": datetime.now(timezone.utc).isoformat(), **data}
        self.events.append(row)
        with (self.output / "audience_facts.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
            if durable:
                stream.flush()
                os.fsync(stream.fileno())

    def call(self, op, payload="", *, mutation=False, purpose="read"):
        if mutation and not (op == 'native_control_v1' and payload.startswith(('tag ', 'ai '))):
            self.template_mutation_epoch += 1
        self.sequence += 1
        request_id = f"{self.run_id}.{self.sequence:05d}.{purpose}"
        self.event("intent", request_id=request_id, operation=op, payload=payload, mutation=mutation)
        result = self.game.call(op, payload, request_id=request_id,
                                **({"allow_pending_replay": False} if mutation and op in {occupation.OPERATION, *BILATERAL_OPERATIONS,
                                    sea_air.province.OPERATION, sea_air.province.SUPPLY_OPERATION, sea_air.doctrine.OPERATION, sea_air.factory.OPERATION,
                                    sea_air.repair_priority.OPERATION, sea_air.stockpile_conversion.OPERATION,
                                    sea_air.naval_amount.OPERATION, sea_air.naval_deployment.OPERATION, sea_air.scientist.OPERATION,
                                    sea_air.scientific_project.OPERATION, sea_air.project_lifecycle.OPERATION,
                                    sea_air.navy_exercise.OPERATION,
                                    sea_air.dock_return.OPERATION, sea_air.repair_port.OPERATION,
                                    sea_air.exercise.OPERATION, sea_air.area_defense.OPERATION, sea_air.area_defense_two.OPERATION,
                                    granted_revoke.OPERATION, guarantee.OPERATION, guarantee_create.OPERATION,
                                    improve_relations.OPERATION} else {}))
        if isinstance(result, dict) and result.get("ok") is False:
            raise RuntimeError(f"native operation rejected: {result}")
        self.event("receipt", request_id=request_id, operation=op, result=result)
        return result

    def country(self, tag, *, frozen=True, ai_off=False):
        state = self.call("native_control_v1", "status " + tag)["state"]
        if not state["paused"] or (frozen and self.date_raw is not None and state["date_raw"] != self.date_raw):
            raise RuntimeError("game must remain paused at the frozen turn date")
        if ai_off and state["ai_enabled"]:
            raise RuntimeError(f"AI is enabled for {tag}")
        return state

    def control(self, target):
        if target != self.current:
            self.call("native_control_v1", f"tag {self.current} {target}", mutation=True, purpose="control")
            self.current = target
        state = self.country(target)
        if state["played_index"] != state["country_index"]:
            raise RuntimeError("controller switch was not observed")

    @staticmethod
    def payload(tag, action, *, build=False, trade_adapter=trade, production_adapter=lifecycle):
        kind = action["kind"]; stage = "build" if build else "post"
        if kind in justification.FIELDS:
            return justification.payload(tag,kind,justification.frozen_args(action),build=build)
        if cancellation := DIPLOMATIC_RELATION_ACTIONS.get(kind):
            return cancellation.payload(tag, kind, cancellation.frozen_args(action), build=build)
        if kind in diplomacy_actions.FIELDS:
            return diplomacy_actions.payload(tag,kind,{k:action[k] for k in diplomacy_actions.FIELDS[kind]},build=build)
        if kind in advisor.FIELDS:
            return advisor.payload(tag, kind, {k: action[k] for k in advisor.FIELDS[kind]}, build=build)
        if kind in trade.FIELDS:
            return trade_adapter.payload(tag, kind, {k: action[k] for k in trade.FIELDS[kind]}, build=build)
        if kind in sea_air.FIELDS:
            return sea_air.payload(tag,kind,{k:action[k]for k in sea_air.FIELDS[kind]},build=build)
        if kind in template_edit.FIELDS:
            return template_edit.payload(tag,kind,{k:action[k] for k in template_edit.FIELDS[kind]},build=build)
        if kind in recruitment.FIELDS:
            return recruitment.payload(tag,kind,{k:action[k] for k in recruitment.FIELDS[kind]},build=build)
        if kind in logistics.FIELDS:
            return logistics.payload(tag,kind,{k:action[k] for k in logistics.FIELDS[kind]},build=build)
        if kind in templates.FIELDS:
            return templates.payload(tag,kind,{k:action[k] for k in templates.FIELDS[kind]},build=build)
        if kind in army_ef.FIELDS:
            return army_ef.payload(tag,kind,action,build=build)
        if kind in army_tree.FIELDS:
            return army_tree.payload(tag,kind,{k:action[k] for k in army_tree.FIELDS[kind]},build=build)
        if kind in army_org.FIELDS:
            return army_org.payload(tag,kind,{k:action[k] for k in army_org.FIELDS[kind]},build=build)
        if kind == organization.KIND:
            return organization.payload(tag,{k:action[k] for k in organization.FIELDS},build=build)
        if kind in MANAGEMENT_FIELDS:
            return management_payload(tag, kind, {k: action[k] for k in MANAGEMENT_FIELDS[kind]}, build=build, production_adapter=production_adapter)
        if kind == GROUP_KIND: raise ValueError("group orders use action_commands, not one payload")
        if kind == "division.move":
            return "native_move", f"{stage}_unit {tag} {action['unit_id']} {action['source']} {action['target']}"
        if kind in {"division.stop", STOP_KIND}:
            return NativeGame.army_stop_command(tag, action_units(action), action["expected_date"], build=build)
        if kind in {"division.replace", "division.transport", STRATEGIC_KIND}:
            expected = NativeGame._path_csv(action["expected_path"])
            verb = "strategic" if kind == STRATEGIC_KIND else kind.split(".")[1]
            payload = f"{stage}_{verb} {action['expected_date']} {tag} {action['unit_id']} {action['source']} {expected}"
            payload += f" {action['target']}"
            return "native_army_v1", payload
        if kind == "diplomacy.declare_war":
            return WAR, f"{stage}_declare {tag} {action['recipient']} {action['goal_handle']}"
        if kind == "air.mission":
            return AIR, f"air_{stage} {tag} {action['wing_id']} {action['expected_mask']} {action['mission_bit']} {int(action['enabled'])}"
        if kind == "air.region":
            return AIR, f"air_region_{stage} {tag} {action['wing_id']} {action['expected_region']} {action['target_region']}"
        if kind == "navy.mission":
            return AIR, f"navy_{stage} {tag} {action['task_force_id']} {action['expected_type']} {action['mission_type']}"
        def regions(values): return ",".join(map(str, values)) or "-"
        return AIR, f"navy_regions_{stage} {tag} {action['task_force_id']} {regions(action['expected_regions'])} {regions(action['target_regions'])}"

    def observe(self, tag, action, *, after_clock=False, before=False):
        kind = action["kind"]
        if kind in justification.FIELDS:
            justification.check_process(self.game,action["process_identity"])
            control=self.country(tag)
            raw=self.call(justification.OPERATION,f"list {control['date_raw']} {tag}")
            justification.sdk.snapshot(raw)
            return dict(process_identity={"pid":self.game.pid,"creation_time":self.game.creation_time},actor=tag,recipient=action["recipient"],read=raw)
        if cancellation := DIPLOMATIC_RELATION_ACTIONS.get(kind):
            cancellation.check_process(self.game, action["process_identity"])
            control = self.country(tag)
            ((_, relation_wire),) = cancellation.read_wires(tag, kind, action, control['date_raw'])
            raw = self.call(cancellation.OPERATION, relation_wire)
            if raw.get("ok") is not True:
                raise RuntimeError("diplomatic pair read failed")
            snapshot = guarantee.project_snapshot(raw["snapshot"]) if cancellation is guarantee else raw["snapshot"]
            return {"process_identity": {"pid": self.game.pid, "creation_time": self.game.creation_time},
                    "actor": tag, "recipient": action["recipient"], "snapshot": snapshot}
        if kind in diplomacy_actions.FIELDS:
            diplomacy_actions.check_process(self.game,action['process_identity'])
            control=self.country(tag)
            return {key:self.call(diplomacy_actions.OPERATION,wire) for key,wire in diplomacy_actions.read_wires(tag,kind,action,control['date_raw'])}
        if kind in advisor.FIELDS:
            control = self.country(tag)
            if control['country_index'] != action['own_native_index'] or control['played_index'] != action['own_native_index']:
                raise RuntimeError('advisor full native index differs from current control')
            raw = self.call(advisor.OPERATION, f"list {tag} {action['role']}")
            return {**raw['snapshot'], 'country': tag}
        if kind in trade.FIELDS:
            control = self.country(tag)
            own = action['own_native_index']
            if control['country_index'] != own or control['played_index'] != own:
                raise RuntimeError('trade full native index differs from currently controlled country')
            return self.trade.snapshot({'snapshot': self.call(self.trade.operation(kind), f'inspect {own}'),
                'candidates': self.call(self.trade.operation(kind), f'{"all_candidates" if self.plan.get(trade_backend.FLAG) else "candidates"} {own}'),
                'country': tag, 'paused': control['paused'], 'played': True})
        if kind in sea_air.FIELDS:
            domain=sea_air.domain(kind)
            date=self.country(tag, frozen=not after_clock)['date_raw'] if kind in sea_air.MULTI_KIND_SETTINGS else None
            raw=self.call(domain['operation'],sea_air.list_wire(domain,tag,date))
            if kind in sea_air.LIFECYCLE:raw['mission_inventory']=self.call(AIR,'air_list '+tag)['units']
            return sea_air.state(raw,tag)
        if kind in template_edit.FIELDS:
            return self.observe_templates(tag,action,after_clock=after_clock,adapter=template_edit.adapter(kind))
        if kind in recruitment.FIELDS:
            return self.observe_templates(tag,action,after_clock=after_clock,adapter=recruitment)
        if kind in logistics.FIELDS:
            return self.observe_templates(tag,action,after_clock=after_clock,adapter=logistics)
        if kind in templates.FIELDS:
            return self.observe_templates(tag,action,after_clock=after_clock)
        if kind in army_ef.FIELDS:
            block=army_ef.collect(kind,lambda op,wire:self.call(op,wire),tag)
            return army_ef.state(kind,block,tag)
        if kind in army_org.FIELDS or kind in army_tree.FIELDS:
            from native_army_organization import OPERATION_V7,HIERARCHY_OPERATION
            return army_org.state({'membership':self.call(OPERATION_V7,'list '+tag),
                'hierarchy':self.call(HIERARCHY_OPERATION,'list '+tag)},tag)
        if kind == organization.KIND:
            return organization.state(self.call(organization.OPERATION,'list '+tag),tag)
        if domain := BILATERAL_ACTIONS.get(kind):
            domain.check_process(self.game, action)
            own = self.country(tag, frozen=not after_clock, ai_off=not before)
            date = own["date_raw"]
            return {key: domain.project_read(key, self.call(domain.OPERATION, wire), action, date)
                    for key, wire in domain.read_wires(tag, kind, action, date, before=before)}
        if kind in occupation.FIELDS:
            own = self.country(tag, frozen=not after_clock)
            subject = occupation.subjects.action_scope(kind, action) if kind in occupation.subjects.FIELDS else None
            targets = None if subject is not None else [action["target"]] if action.get("target") is not None else []
            query = lambda wire: self.call(occupation.OPERATION, wire)
            result = occupation.collect(tag, own, targets,
                lambda peer: self.country(peer, frozen=not after_clock), query, kind=kind, subject_scope=subject,
                features={occupation.FEATURES[kind]: True} if subject is not None else None)["snapshot"]
            if subject is not None:
                wire = occupation.effect_read_wire(kind, action, own["date_raw"])
                result.update(occupation.subjects.observe_effect(kind, action, own["date_raw"], query(wire)))
            return result
        if kind in MANAGEMENT_FIELDS:
            module = management_module(kind)
            payload = ('inspect ' + tag + ' ' + action['decision']) if module == 'decisions' else ('line_targets ' if module == 'construction_add' else ("inspect " if module in {"research_focus", "progression", "research_replace"} else "list ")) + tag
            raw = active_naval.collect(self.call,tag) if module==active_naval.MODULE else production_backend.collect(self.call,tag) if module==lifecycle.MODULE and self.production is production_backend.extended else self.call(MANAGEMENT_MODULES[module], payload)
            if module == lifecycle.MODULE and self.production is lifecycle:
                raw['catalog'] = self.call(lifecycle.OPERATION, 'models ' + tag)
            state = management_snapshot(module, raw)
            if state.get("country") != tag or type(state.get("date_raw")) is not int: raise RuntimeError("management readback country/date is invalid")
            return state
        if kind == STOP_KIND:
            return self.observe_selected_stop(tag, action)
        if kind == GROUP_KIND:
            return {"units": [{"unit_id": unit["unit_id"], **self.call("native_move", f"inspect_unit {tag} {unit['unit_id']}")} for unit in action["units"]]}
        if kind==STRATEGIC_KIND:
            control=self.country(tag, frozen=not after_clock)
            return self.call("native_army_v1",f"inspect_strategic {control['date_raw']} {tag} {action['unit_id']}")
        if kind.startswith("division."):
            return self.call("native_move", f"inspect_unit {tag} {action['unit_id']}")
        if kind == "diplomacy.declare_war":
            return self.call(WAR, f"read {tag} {action['recipient']}")
        air = kind.startswith("air.")
        rows = self.call(AIR, ("air_list " if air else "navy_list ") + tag)["units"]
        wanted = action["wing_id"] if air else action["task_force_id"]
        selected = [unit for unit in rows if unit["id"] == wanted]
        if len(selected) != 1: raise RuntimeError("unit ID is absent, ambiguous, or not owned by the requested country")
        if (kind in sea_air.BASIC_NAVY_COMMANDS
                and (self.main_status or {}).get("build") == "6aec984b_35ea878"):
            roster = {str(row["id"]): {key: row[key] for key in ("fleet_id", "current", "regions")} for row in rows}
            if len(roster) != len(rows):
                raise RuntimeError("native task-force identities are not unique")
            return {**selected[0], "navy_setting_roster": roster}
        return selected[0]

    def observe_selected_stop(self, tag, action, *, tolerate_missing=False):
        rows = []
        transport_available = True
        for unit in action_units(action):
            uid = unit["unit_id"]
            raw = {"available": False}
            if transport_available:
                try:
                    raw = self.call("native_move", f"inspect_unit {tag} {uid}")
                except NativeRpcError:
                    if not tolerate_missing: raise
                    # Avoid one timeout per remaining member when the bridge is unavailable.
                    transport_available = False
                except RuntimeError:
                    if not tolerate_missing: raise
                    # Losing a single division must not discard the other readbacks.
            rows.append({**raw, "unit_id": uid})
        return {"units": rows}

    def observe_templates(self, tag, action, *, after_clock=False, adapter=templates):
        """Save-backed immediate evidence; never reuse a cache just by date.

        The preflight save is reused before Post only while no gameplay mutation
        occurred and the complete native inventory is still identical. Post or
        any other state mutation forces a new save. Clock checks use native
        instance retention only; ordinary stock/XP changes are not frozen.
        """
        control = self.country(tag)
        raw = self.call(adapter.OPERATION, f"list {tag} {control['date_raw']}")
        native = adapter._native(raw, tag, control['date_raw'])
        if after_clock:
            return {'native': native, 'saved': None, 'saved_identities': None}
        cached = self.template_save_cache.get(tag)
        if cached is not None and cached['epoch'] == self.template_mutation_epoch and cached['native'] == native:
            return copy.deepcopy(cached['state'])
        saved = self.save_named('iron_template_' + self.run_id + '_' + str(self.sequence), purpose='template_inventory_save')
        if saved.get('file_verified') is not True:
            raise RuntimeError('template same-date save file unavailable')
        if self.save_parser is None:
            from parse_save import load_save
            parser = load_save
        else:
            parser = self.save_parser
        parsed = parser(Path(saved['path']), [tag], country_systems=True, logistics=True)
        from native_capture import _save_date
        if parsed.get('date') != _save_date(control):
            raise RuntimeError('template independent save date differs from frozen control')
        self.country(tag)
        after = self.call(adapter.OPERATION, f"list {tag} {control['date_raw']}")
        if after != raw:
            raise RuntimeError('native template inventory changed during independent save')
        block = {'state': raw, 'saved': (logistics.saved_ledger(parsed,tag,port_ids=action['before']['saved']['ports'],native_state=raw) if adapter is logistics else recruitment.saved_ledger(parsed,tag) if adapter is recruitment else templates.saved_ledger(parsed, tag)), 'saved_date_raw': control['date_raw']}
        current = adapter.state(block, tag, control['date_raw'])
        path = self.output / 'template_inventory_private' / (tag + '_' + str(self.sequence) + '.json')
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({'source_save_path': saved['path'], 'date_raw': control['date_raw'],
                                   'country': tag, 'saved': current['saved']}, ensure_ascii=False, indent=2), encoding='utf-8')
        evidence = {'save': saved, 'path': str(path.resolve()), 'verification_phase': 'paused_same_date_before_clock'}
        self.template_save_cache[tag] = {'epoch': self.template_mutation_epoch, 'native': native,
                                         'state': copy.deepcopy(current), 'evidence': evidence}
        self.event('template_inventory_verified', country=tag, action_id=action['id'], evidence=evidence)
        return current

    @staticmethod
    def check_baseline(action, state, *, trade_adapter=trade, production_adapter=lifecycle):
        kind = action["kind"]
        if kind in justification.FIELDS:
            justification.baseline(kind,action,state)
            return
        if cancellation := DIPLOMATIC_RELATION_ACTIONS.get(kind):
            cancellation.baseline(kind, action, state)
            return
        if kind in diplomacy_actions.FIELDS:
            try: diplomacy_actions.baseline(kind,action,state)
            except (ValueError,KeyError,TypeError) as error: raise RuntimeError('diplomacy baseline changed: '+str(error)) from error
            return
        if kind in advisor.FIELDS:
            try: advisor.baseline_state(kind, action, state)
            except (ValueError, KeyError, TypeError) as error: raise RuntimeError('advisor baseline changed: ' + str(error)) from error
            return
        if kind in trade.FIELDS:
            try: trade_adapter.baseline(kind, {k: action[k] for k in trade.FIELDS[kind]}, state)
            except (ValueError, KeyError, TypeError) as error: raise RuntimeError('trade baseline changed: ' + str(error)) from error
            return
        if domain := BILATERAL_ACTIONS.get(kind):
            bound = (domain.frozen_baseline(kind, action, state) if "pairs" in state
                     else domain.baseline(kind, action, state))
            if not bound:
                raise ValueError(f"{domain.MODULE} action is outside the exact paused baseline")
            return
        if kind in occupation.FIELDS:
            try:
                if occupation.baseline(kind, action, state): return
            except (ValueError, KeyError, TypeError) as error:
                raise RuntimeError("Occupation scope or baseline changed") from error
            raise RuntimeError("Occupation scope or baseline changed")
        if kind in active_naval.FIELDS:
            try:active_naval.baseline(kind,{k:action[k]for k in active_naval.FIELDS[kind]},state)
            except (ValueError,KeyError,TypeError)as error:raise RuntimeError("active naval baseline changed: "+str(error))from error
            return
        if kind in lifecycle.FIELDS:
            try: production_backend.for_state(state).baseline(kind, {k: action[k] for k in lifecycle.FIELDS[kind]}, state)
            except (ValueError, KeyError, TypeError) as error: raise RuntimeError('production lifecycle baseline changed: ' + str(error)) from error
            return
        if kind in sea_air.FIELDS:
            try:sea_air.baseline(kind,action,state)
            except (ValueError,KeyError,TypeError)as error:raise RuntimeError('sea/air baseline changed: '+str(error))from error
            return
        if kind in template_edit.FIELDS:
            try:template_edit.baseline(kind,{k:action[k] for k in template_edit.FIELDS[kind]},state)
            except (ValueError,KeyError,TypeError) as error:raise RuntimeError("template complete baseline changed: "+str(error)) from error
            return
        if kind in recruitment.FIELDS:
            try:recruitment.baseline(kind,{k:action[k] for k in recruitment.FIELDS[kind]},state)
            except (ValueError,KeyError,TypeError) as error:raise RuntimeError("recruitment baseline changed: "+str(error)) from error
            return
        if kind in logistics.FIELDS:
            try:logistics.baseline(kind,{k:action[k] for k in logistics.FIELDS[kind]},state)
            except (ValueError,KeyError,TypeError) as error:raise RuntimeError("logistics baseline changed: "+str(error)) from error
            return
        if kind in templates.FIELDS:
            try:templates.baseline(kind,{k:action[k] for k in templates.FIELDS[kind]},state)
            except (ValueError,KeyError,TypeError) as error:raise RuntimeError("template complete baseline changed: "+str(error)) from error
            return
        if kind in army_ef.FIELDS:
            try:army_ef.baseline(kind,action,state)
            except (ValueError,KeyError,TypeError)as error:raise RuntimeError("army E/F baseline changed: "+str(error))from error
            return
        if kind in army_tree.FIELDS:
            try: army_tree.baseline(kind,action,state)
            except (ValueError,KeyError,TypeError) as error:raise RuntimeError('ArmyGroup baseline changed: '+str(error)) from error
            return
        if kind in army_org.FIELDS:
            try: army_org.baseline(kind,action,state)
            except (ValueError,KeyError,TypeError) as error: raise RuntimeError('registered army baseline changed: '+str(error)) from error
            return
        if kind == organization.KIND:
            try: organization.baseline({k:action[k] for k in organization.FIELDS},state)
            except (ValueError,KeyError,TypeError) as error:raise RuntimeError('army organization baseline changed: '+str(error)) from error
            return
        if kind in MANAGEMENT_FIELDS:
            valid = state.get("date_raw") == action["expected_date"] and state.get("paused") is True
            if kind in {"research.select", "research.replace"}:
                rows = [r for r in state.get("slots", []) if r["slot_id"] == action["slot_id"]]
                valid = valid and len(rows) == 1 and rows[0]["technology"] == action["expected_technology"]
            elif kind == "focus.select": valid = valid and state.get("current_focus") == action["expected_focus"]
            elif kind.startswith("production."):
                rows = [r for r in state.get("lines", []) if int(r["handle"], 16) == int(action["line_handle"], 16)]
                field, expected = ("requested_factories", "expected_requested") if kind == "production.factories" else ("priority", "expected_priority")
                valid = valid and len(rows) == 1 and rows[0][field] == action[expected]
            elif kind == 'construction.enqueue_state':
                valid = (valid and len(state.get('lines', [])) == action['expected_queue_count']
                         and construction_target_amount(state, action) == action['expected_target_amount'])
            elif kind.startswith('construction.'):
                rows = [r for r in state.get('lines', []) if int(r['handle'], 16) == int(action['line_handle'], 16)]
                field, expected = ('priority', 'expected_priority') if kind == 'construction.priority' else ('amount_raw', 'expected_amount')
                valid = valid and len(rows) == 1 and rows[0].get(field) == action[expected]
                if kind == 'construction.remove': valid = valid and rows[0].get('kind') == 'building_construction'
            elif kind == 'decision.select':
                rows = [r for r in state.get('decisions', []) if r.get('id') == action['decision']]
                valid = (valid and state.get('political_power_raw') == action['expected_pp_raw']
                         and len(rows) == 1 and rows[0].get('country_candidate') is True
                         and rows[0].get('targeted') is False and rows[0].get('mission') is False
                         and rows[0].get('visible') is True and rows[0].get('can_execute') is True
                         and rows[0].get('taken') is False and rows[0].get('timed') is False
                         and rows[0].get('cost_known') is True and rows[0].get('cost_raw') == action['expected_cost_raw'])
            elif kind.startswith('focus.continuous.'):
                valid = (valid and state.get('political_power_raw') == action['expected_pp_raw']
                         and (state.get('regular_focus_id') or '-') == action['expected_regular_focus']
                         and (state.get('continuous_focus_id') or '-') == action['expected_continuous_focus'])
                if kind.endswith('.select'):
                    rows = [r for r in state.get('continuous_focuses', []) if r.get('id') == action['focus']]
                    valid = (valid and len(rows) == 1 and state.get('continuous_focus_id') != action['focus']
                             and all(rows[0].get(field) is True for field in ('palette_matches', 'available', 'enabled', 'can_execute'))
                             and type(rows[0].get('daily_cost_raw')) is int and rows[0].get('daily_cost_scale') == 100000)
                else: valid = valid and bool(state.get('continuous_focus_id'))
            else:
                laws = {r["id"]: r for r in state.get("laws", [])}
                old, new = laws.get(action["expected_idea"], {}), laws.get(action["idea"], {})
                valid = valid and state.get("political_power_raw") == action["expected_pp_raw"] and old.get("owned") is True and new.get("owned") is False and old.get("slot") == new.get("slot") and old.get("slot") in {"economy", "trade_laws", "mobilization_laws"}
        elif kind in ROSTER_KINDS:
            rows = {row["unit_id"]: row for row in state["units"]}
            valid = len(rows) == len(action["units"]) and all(
                rows.get(unit["unit_id"], {}).get("province") == unit["source"]
                and rows.get(unit["unit_id"], {}).get("path") == unit["expected_path"]
                for unit in action["units"])
        elif kind == "division.move":
            valid = state["province"] == action["source"] and not state["path"]
        elif kind==STRATEGIC_KIND:
            valid=(state.get("kind")=="native_army_strategic_state" and state.get("ok") is True
                   and state.get("unit_id")==action["unit_id"] and state.get("date_raw")==action["expected_date"]
                   and state.get("full_route_eligible") is True
                   and state["province"]==action["source"] and state["path"]==action["expected_path"])
        elif kind in ARMY_KINDS:
            valid = state["province"] == action["source"] and state["path"] == action["expected_path"]
        elif kind == "diplomacy.declare_war":
            valid = not state["at_war"] and any(int(goal["handle"], 16) == int(action["goal_handle"], 16) and goal["available"] and goal["actor_index"] == state["actor_index"] and goal["recipient_index"] == state["recipient_index"] for goal in state["goals"])
        elif kind == "air.mission":
            valid = state["current"] == action["expected_mask"] and (not action["enabled"] or bool(state["capability_mask"] & action["mission_bit"]))
        elif kind == "air.region": valid = state["region"] == action["expected_region"]
        elif kind == "navy.mission": valid = state["current"] == action["expected_type"]
        else: valid = state["regions"] == action["expected_regions"]
        if not valid: raise RuntimeError(f"stale or invalid action baseline: {action['id']}")

    @staticmethod
    def effect(action, state, *, after_clock=False, before=None, created_handle=None, receipt=None, immediate=None, verified_target=None, trade_adapter=trade, production_adapter=lifecycle):
        kind = action["kind"]
        if kind in justification.FIELDS:
            return justification.effect(kind,action,state,before=before,after_clock=after_clock,attempt=receipt,immediate=immediate)
        if cancellation := DIPLOMATIC_RELATION_ACTIONS.get(kind):
            return cancellation.effect(kind, action, state, before=before, after_clock=after_clock, attempt=receipt)
        if kind in diplomacy_actions.FIELDS:
            return diplomacy_actions.effect(kind,action,state,after_clock=after_clock)
        if kind in advisor.FIELDS:
            return advisor.effect(kind, action, state, before=before, after_clock=after_clock)
        if kind in trade.FIELDS:
            if after_clock: return trade_adapter.persisted(action, state, verified_target)
            return trade_adapter.effect(kind, {k: action[k] for k in trade.FIELDS[kind]}, before, state, receipt or {})
        if kind in active_naval.FIELDS:return active_naval.effect(kind,action,state,before=before,after_clock=after_clock)
        if kind in lifecycle.FIELDS:
            return production_backend.for_state(state).effect(kind, action, state, before=before, after_clock=after_clock, created_handle=created_handle)
        if kind in sea_air.FIELDS:
            return sea_air.effect(kind,action,state,before=before,after_clock=after_clock,created_handle=created_handle,verified_target=verified_target)
        if kind in template_edit.FIELDS:
            return template_edit.effect(kind,action,state,before=before,after_clock=after_clock,created_handle=created_handle)
        if kind in recruitment.FIELDS:
            return recruitment.effect(kind,action,state,before=before,after_clock=after_clock,created_handle=created_handle)
        if kind in logistics.FIELDS:
            return logistics.effect(kind,action,state,before=before,after_clock=after_clock,created_handle=created_handle)
        if kind in templates.FIELDS:
            return templates.effect(kind,action,state,before=before,after_clock=after_clock,created_handle=created_handle)
        if kind in army_ef.FIELDS:
            return army_ef.effect(kind,action,state,before=before,after_clock=after_clock,created_handle=created_handle,verified_target=verified_target)
        if kind in army_tree.FIELDS:
            return army_tree.effect(kind,action,state,before=before,after_clock=after_clock,created_handle=created_handle)
        if kind in army_org.FIELDS:
            return army_org.effect(kind,action,state,before=before,after_clock=after_clock)
        if kind == organization.KIND:
            return organization.effect(action,state,before=before,created_handle=created_handle,after_clock=after_clock)
        if domain := BILATERAL_ACTIONS.get(kind):
            return domain.effect(kind, action, state, after_clock=after_clock)
        if kind in occupation.FIELDS:
            return occupation.effect_with_save(kind, action, state, after_clock=after_clock)
        if kind in MANAGEMENT_FIELDS:
            if kind in {"research.select", "research.replace"}: return any(r.get("slot_id") == action["slot_id"] and r.get("technology") == action["technology"] for r in state.get("slots", []))
            if kind == "focus.select": return state.get("current_focus") == action["focus"]
            if kind.startswith("production."):
                rows = [r for r in state.get("lines", []) if int(r["handle"], 16) == int(action["line_handle"], 16)]
                field, wanted = ("requested_factories", action["expected_requested"] + action["delta"]) if kind == "production.factories" else ("priority", action["priority"])
                return len(rows) == 1 and rows[0].get(field) == wanted
            if kind == 'construction.enqueue_state':
                return construction_target_amount(state, action) == action['expected_target_amount'] + action['amount']
            if kind.startswith('construction.'):
                rows = [r for r in state.get('lines', []) if int(r['handle'], 16) == int(action['line_handle'], 16)]
                if kind == 'construction.priority': return len(rows) == 1 and rows[0].get('priority') == action['priority']
                left = action['expected_amount'] - action['amount']
                return not rows if left == 0 else len(rows) == 1 and rows[0].get('amount_raw') == left
            if kind == 'decision.select':
                rows = [r for r in state.get('decisions', []) if r.get('id') == action['decision']]
                return (len(rows) == 1 and (rows[0].get('taken') is True or rows[0].get('timed') is True)
                        and (after_clock or state.get('political_power_raw') == action['expected_pp_raw'] - action['expected_cost_raw']))
            if kind.startswith('focus.continuous.'):
                if 'regular_focus_id' not in state or 'continuous_focus_id' not in state: return False
                return (state['regular_focus_id'] is None and state['continuous_focus_id'] == action['focus']) if kind.endswith('.select') else state['continuous_focus_id'] is None
            laws = {r["id"]: r for r in state.get("laws", [])}
            return laws.get(action["idea"], {}).get("owned") is True and laws.get(action["expected_idea"], {}).get("owned") is False and (after_clock or state.get("political_power_raw") == action["expected_pp_raw"] - action["expected_cost_raw"])
        if kind == GROUP_KIND:
            if after_clock: return action_arrival(action, state)
            rows = {row["unit_id"]: row for row in state["units"]}
            return len(rows) == len(action["units"]) and all(unit["unit_id"] in rows and NativeTurn.effect(member, rows[unit["unit_id"]]) for unit, member in zip(action["units"], member_actions(action)))
        if kind==STRATEGIC_KIND:
            if state.get("ok") is not True or state.get("kind")!="native_army_strategic_state" or state.get("unit_id")!=action["unit_id"]:
                return False
            if before is not None and before.get("handle")!=state.get("handle"):return False
            routed=(state.get("strategic_redeployment") is True and bool(state["path"])
                    and state["path"][-1]==action["target"])
            return (state["province"]==action["target"] or routed) if after_clock else (state["province"]==action["source"] and routed)
        if kind == "division.transport":
            if before is not None and (not before.get("handle") or state.get("handle") != before["handle"]):
                return False
            return state["province"] == action["target"] if after_clock else bool(state["path"]) or state["province"] == action["target"]
        if kind in MOVEMENT_KINDS:
            return state["province"] == action["target"] if after_clock else state["province"] == action["target"] or action["target"] in state["path"]
        if kind == STOP_KIND:
            return len(stop_status(action, state)["stopped_unit_ids"]) == len(action_units(action))
        if kind == "division.stop": return state["province"] == action["source"] and not state["path"]
        if kind == "diplomacy.declare_war": return state["at_war"] and state["shared_war_relation_count"] > 0
        if kind == "air.mission":
            # The engine may clear mutually exclusive missions while setting this bit.
            return bool(state["current"] & action["mission_bit"]) == action["enabled"]
        if kind == "air.region": return state["region"] == action["target_region"]
        if kind in sea_air.BASIC_NAVY_COMMANDS and before and "navy_setting_roster" in before:
            prior, current = before["navy_setting_roster"], state.get("navy_setting_roster", {})
            chosen = str(action["task_force_id"])
            if chosen not in prior or chosen not in current or current[chosen]["fleet_id"] != prior[chosen]["fleet_id"]:
                return False
            if kind == "navy.mission":
                wanted = {chosen: dict(prior[chosen], current=action["mission_type"])}
                if after_clock:
                    return current[chosen]["current"] == action["mission_type"]
            else:
                parent = prior[chosen]["fleet_id"]
                wanted = {key: dict(row, regions=action["target_regions"]) for key, row in prior.items()
                          if row["fleet_id"] == parent}
                if after_clock:
                    retained = {key: row["regions"] for key, row in current.items() if row["fleet_id"] == parent}
                    return retained == {key: action["target_regions"] for key in wanted}
            return current == {**prior, **wanted}
        if kind == "navy.mission": return state["current"] == action["mission_type"]
        return state["regions"] == action["target_regions"]

    def verify_ground_command(self, tag, action, purpose):
        if sea_air.GROUND_BASELINE in action:
            live = self.call(sea_air.transfer.OPERATION, f"list {tag}", purpose=purpose)
            sea_air.verify_ground_command(live, tag, action)

    def preflight(self):
        for country in self.plan['countries']:
            for action in country['actions']:
                if action['kind'] in DIPLOMATIC_RECORDED_EFFECTS and self.save_dir is None:
                    raise ValueError("Diplomatic relation action requires independent normal effect saves")
                if action['kind']in justification.FIELDS:justification.check_process(self.game,action['process_identity'])
                if cancellation := DIPLOMATIC_RELATION_ACTIONS.get(action['kind']):
                    cancellation.check_process(self.game, action['process_identity'])
                if action['kind'] in diplomacy_actions.FIELDS:
                    diplomacy_actions.check_process(self.game,action['process_identity'])
                if domain := BILATERAL_ACTIONS.get(action['kind']):
                    domain.check_process(self.game, action)
        states = {country["tag"]: self.country(country["tag"]) for country in self.plan["countries"]}
        dates = {state["date_raw"] for state in states.values()}
        played = {state["played_index"] for state in states.values()}
        if len(dates) != 1 or len(played) != 1: raise RuntimeError("country observations do not share one frozen date and controller")
        if len({state["country_index"] for state in states.values()}) != len(states):
            raise RuntimeError("country tags resolved to duplicate native identities")
        self.date_raw = dates.pop()
        if self.private_clock and self.date_raw != self.private_clock["start_raw"]:
            raise ValueError("Private review segment no longer matches its settled game date")
        if not self.private_clock and any(row["date_raw"] != self.date_raw for row in self.change_conditions.values()):
            raise ValueError("wait_condition does not match the frozen native turn date")
        initial = [tag for tag, state in states.items() if state["country_index"] == next(iter(played))]
        if len(initial) != 1: raise RuntimeError("initial played country must appear exactly once in the plan")
        self.current = self.initial = initial[0]
        self.event("frozen_initial", countries=states, initial_country=self.initial)
        if not self.plan.get("disable_ai", True) and any(state["ai_enabled"] for state in states.values()):
            raise RuntimeError("all planned countries must have AI disabled")
        fleet_regions = set()
        for country in self.plan["countries"]:
            if self.private_clock and not country["actions"]:
                continue
            tag = country["tag"]; self.control(tag)
            inputs = {"divisions": self.call("native_move", "units " + tag),
                      "air": self.call(AIR, "air_list " + tag), "navy": self.call(AIR, "navy_list " + tag)}
            self.event("country_inputs", country=tag, inputs=inputs, date_raw=self.date_raw)
            for action in country["actions"]:
                if (action["kind"] in ARMY_KINDS - {"division.move"} or action["kind"] in MANAGEMENT_FIELDS or action['kind']==organization.KIND or action['kind'] in recruitment.FIELDS or action['kind'] in logistics.FIELDS or action['kind'] in templates.FIELDS or action['kind'] in template_edit.FIELDS or action['kind'] in army_ef.FIELDS or action['kind'] in army_tree.FIELDS or action['kind'] in sea_air.FIELDS or action['kind'] in army_org.FIELDS or action['kind'] in trade.FIELDS or action['kind'] in advisor.FIELDS or action['kind'] in diplomacy_actions.FIELDS or action['kind'] in DIPLOMATIC_RELATION_ACTIONS or action['kind']in justification.FIELDS) and action["expected_date"] != self.date_raw:
                    raise RuntimeError("army action expected date differs from frozen turn")
                if action['kind']in justification.FIELDS and not justification.ready(self.call(justification.OPERATION,'status')):raise RuntimeError('justification backend unavailable')
                cancellation = DIPLOMATIC_RELATION_ACTIONS.get(action['kind'])
                if cancellation and not cancellation.ready(self.call(cancellation.OPERATION, 'status')):
                    raise RuntimeError('diplomatic withdrawal backend unavailable')
                if action['kind'] in diplomacy_actions.FIELDS and not diplomacy_actions.ready(self.call(diplomacy_actions.OPERATION,'status')):
                    raise RuntimeError('diplomacy action backend unavailable')
                if action['kind'] in advisor.FIELDS and not advisor.ready(self.call(advisor.OPERATION, 'status')):
                    raise RuntimeError('formal advisor backend is not ready')
                if action['kind'] in trade.FIELDS and not (self.trade.lifecycle_ready if action['kind'] in trade.LIFECYCLE_KINDS else self.trade.ready)(self.call(self.trade.operation(action['kind']), 'status')):
                    raise RuntimeError('formal resource trade backend is not ready')
                guarded_transport = (action["kind"] == "division.transport"
                                     and (self.main_status or {}).get("build") == "6aec984b_35ea878")
                if guarded_transport:
                    capability = self.call("native_army_v1", "status")
                    if not (capability.get("ready") is True and capability.get("division_transport") is True
                            and capability.get("transport_native_gate") is True):
                        raise RuntimeError("original transport eligibility backend is unavailable")
                if action['kind']==STRATEGIC_KIND:
                    status=self.call("native_army_v1","status")
                    if (status.get("ready") is not True or status.get("division_strategic_redeployment") is not True
                            or status.get("strategic_full_route_guard") is not True):
                        raise RuntimeError("original strategic redeployment backend is unavailable")
                if action['kind'] in sea_air.FIELDS and not sea_air.ready(self.call(sea_air.domain(action['kind'])['operation'],'status'),action['kind']):
                    raise RuntimeError('formal sea/air backend unavailable')
                if action['kind'] in template_edit.FIELDS and not template_edit.ready(self.call(template_edit.domain(action['kind'])['operation'],'status')):raise RuntimeError('formal template edit backend unavailable')
                if action['kind'] in logistics.FIELDS and not logistics.ready(self.call(logistics.OPERATION,'status')):raise RuntimeError('formal logistics construction backend unavailable')
                if action['kind'] in recruitment.FIELDS and not recruitment.ready(self.call(recruitment.OPERATION,'status')):raise RuntimeError('formal recruitment backend unavailable')
                if action['kind'] in templates.FIELDS and not templates.ready(self.call(templates.OPERATION,'status')):raise RuntimeError('formal template backend unavailable')
                if action['kind']in army_ef.FIELDS and not army_ef.ready(self.call(army_ef.domain(action['kind'])['operation'],'status'),action['kind']):raise RuntimeError('army E/F backend unavailable')
                if action['kind'] in army_tree.FIELDS and not army_tree.ready(self.call(army_tree.OPERATION,'status')):
                    raise RuntimeError('formal ArmyGroup backend unavailable')
                if action['kind'] in army_org.FIELDS:
                    from native_army_organization import OPERATION_V7,HIERARCHY_OPERATION,LIFECYCLE_OPERATION
                    ops=[OPERATION_V7,HIERARCHY_OPERATION]+([LIFECYCLE_OPERATION] if action['kind']!=army_org.REASSIGN else [])
                    flag=army_org.FLAGS[0] if action['kind']==army_org.REASSIGN else army_org.FLAGS[2]
                    block={'enabled':{flag:True},'capabilities':{op:self.call(op,'status') for op in ops}}
                    if not army_org.enabled(block,action['kind']): raise RuntimeError('registered army backend is not enabled/compatible')
                if action['kind']==organization.KIND and not organization.ready(self.call(organization.OPERATION,'status')):
                    raise RuntimeError('army organization backend is not live ready')
                if action["kind"] in MANAGEMENT_FIELDS:
                    module = management_module(action["kind"])
                    capability = self.call(self.production.OPERATION if module==lifecycle.MODULE else MANAGEMENT_MODULES[module], "status")
                    if module==lifecycle.MODULE and capability.get('operation')!=self.production.OPERATION:raise RuntimeError('production status operation differs from selected explicit backend')
                    if not management_action_ready(action["kind"], capability): raise RuntimeError("management backend is not live ready")
                observed = (self.observe(tag, action, before=True) if action["kind"] in BILATERAL_ACTIONS
                            else self.observe(tag, action))
                self.check_baseline(action, observed, trade_adapter=self.trade, production_adapter=self.production)
                if action["kind"] == "navy.regions":
                    key = (tag, observed["fleet_id"])
                    if key in fleet_regions: raise RuntimeError("two region actions change the same fleet")
                    fleet_regions.add(key)
                self.verify_ground_command(tag, action, 'groundbuild')
                for op, payload in action_commands(tag, action, build=True, trade_adapter=self.trade, production_adapter=self.production):
                    built = self.call(op, payload, purpose="construct")
                    if action['kind'] in advisor.FIELDS and not advisor.build_ready(built, action, country=tag):
                        raise RuntimeError('advisor native build differs from sealed quote')
                    if action['kind'] in trade.FIELDS and not self.trade.build_ready(built, action):
                        raise RuntimeError('trade native build differs from the sealed adjustment')
                    if action["kind"]in justification.FIELDS:
                        if not justification.build_ready(built,action,country=tag,kind=action['kind']):raise RuntimeError("justification build differs from sealed action")
                    elif cancellation := DIPLOMATIC_RELATION_ACTIONS.get(action["kind"]):
                        if not cancellation.build_ready(built, action, country=tag):
                            raise RuntimeError("military access build differs from sealed action")
                    elif action["kind"] in diplomacy_actions.FIELDS:
                        if not diplomacy_actions.build_ready(built,action,country=tag): raise RuntimeError("diplomacy build differs from sealed action")
                    elif action['kind'] in template_edit.FIELDS:
                        if not template_edit.build_ready(built,action['kind'],action):raise RuntimeError('template build differs from sealed exact quote')
                    elif action['kind']in army_ef.QUALIFIED_FIELDS:
                        if not army_ef.build_ready(built,action['kind'],action):raise RuntimeError('plan build did not verify normal constructor/gates and sealed target')
                    elif action['kind'] in recruitment.FIELDS:
                        if not recruitment.build_ready(built,action['kind'],action):raise RuntimeError('recruitment build differs from sealed source')
                    elif action['kind'] in logistics.FIELDS:
                        if not logistics.build_ready(built,action['kind'],action):raise RuntimeError('logistics build differs from sealed source')
                    elif action['kind'] in templates.FIELDS:
                        if not templates.build_ready(built,action['kind'],action):raise RuntimeError('template build differs from sealed exact quote')
                    elif domain := BILATERAL_ACTIONS.get(action['kind']):
                        if not domain.matches_receipt(action["kind"], action, built, posted=False):
                            raise RuntimeError(f"{domain.MODULE} build differs from sealed action")
                    elif action['kind'] in occupation.FIELDS:
                        if not occupation.matches_receipt(action['kind'], action, built, posted=False):
                            raise RuntimeError('Occupation build differs from the exact frozen scope')
                    elif action['kind'] in sea_air.SEA_AIR_RECEIPT_BOUND:
                        if not sea_air.matches_setting_receipt(action['kind'], action, built, posted=False):
                            raise RuntimeError('Sea/air command build differs from the exact frozen scope')
                    elif action['kind']==STRATEGIC_KIND:
                        if not army_receipts.build_ready(built,STRATEGIC_KIND,action):
                            raise RuntimeError("native strategic construction differs from the binding")
                    elif guarded_transport:
                        if (built.get("can_execute") is not True or
                                not army_receipts.build_ready(built, action["kind"], action, units=inputs["divisions"]["units"])):
                            raise RuntimeError("native transport construction differs from the bound division and port")
                    elif action['kind'] == STOP_KIND:
                        if not stop_receipt_verified(built, action, posted=False):
                            raise RuntimeError('native stop construction differs from the sealed roster')
                    elif not built.get("constructed_verified") or ("can_execute" in built and not built["can_execute"]):
                        raise RuntimeError(f"native construction or CanExecute rejected {action['id']}")
                self.event("preflight_action", country=tag, action=action, observed=observed)
        self.control(self.initial)
        self.event("preflight_complete", date_raw=self.date_raw,
                   **({"management_order_constraint": MANAGEMENT_ORDER_CONSTRAINT} if self.plan.get("enable_management_actions") else {}))
        for tag in states:
            state = self.country(tag)
            if state["ai_enabled"]:
                if not self.plan.get("disable_ai", True): raise RuntimeError("AI changed during preflight")
                self.call("native_control_v1", f"ai {tag} 1 0", mutation=True, purpose="disable_ai")
        for tag in states: self.country(tag, ai_off=True)
        self.event("all_ai_disabled", countries=list(states), date_raw=self.date_raw)

    def execute_actions(self):
        for country in self.plan["countries"]:
            if self.private_clock and not country["actions"]:
                continue
            tag = country["tag"]; self.control(tag)
            for action in country["actions"]:
                self.country(tag, ai_off=True)
                domain = BILATERAL_ACTIONS.get(action["kind"])
                before = (self.observe(tag, action, before=True) if domain
                          else self.observe(tag, action))
                self.check_baseline(action, before, trade_adapter=self.trade, production_adapter=self.production)
                if action['kind'] == sea_air.MERGE:
                    sea_air.check_mixed_merge_baseline(action, self.call)
                if action["kind"] == GROUP_KIND:
                    self.execute_group(tag, action)
                    continue
                if action["kind"] == STOP_KIND:
                    self.execute_selected_stop(tag, action)
                    continue
                relation = DIPLOMATIC_RECORDED_EFFECTS.get(action['kind'])
                if relation:
                    relation_base = DIPLOMATIC_BASELINE_SAVES[relation]
                    prior_save, prior_parsed = self.diplomatic_relation_save(tag, action, relation, relation_base)
                self.verify_ground_command(tag, action, 'groundpost')
                op, payload = self.payload(tag, action, trade_adapter=self.trade, production_adapter=self.production)
                receipt = self.call(op, payload, mutation=True, purpose="order")
                guarded_transport = (action["kind"] == "division.transport"
                                     and (self.main_status or {}).get("build") == "6aec984b_35ea878")
                if guarded_transport:
                    unit = {"unit_id": action["unit_id"], **before}
                    if not army_receipts.receipt_ready(receipt, action["kind"], action, posted=True, units=[unit]):
                        raise RuntimeError("transport post differs from the bound division and port")
                if (not justification.receipt_ready(receipt,action,posted=True,kind=action["kind"]) if action["kind"]in justification.FIELDS else not DIPLOMATIC_RELATION_ACTIONS[action["kind"]].receipt_ready(receipt,action,posted=True) if action["kind"] in DIPLOMATIC_RELATION_ACTIONS else not template_edit.receipt_ready(receipt,action["kind"],posted=True,template_handle=action["template_handle"],quote=action["quote"]) if action["kind"] in template_edit.FIELDS else not logistics.receipt_ready(receipt,action["kind"],action,posted=True,quote=action["quote"]) if action["kind"] in logistics.FIELDS else not recruitment.receipt_ready(receipt,action["kind"],action,posted=True,quote=action["quote"]) if action["kind"] in recruitment.FIELDS else not templates.receipt_ready(receipt,action["kind"],posted=True,template_handle=action["template_handle"],quote=action["quote"]) if action["kind"] in templates.FIELDS else not army_ef.receipt_ready(receipt,action['kind'],action,posted=True) if action['kind']in army_ef.QUALIFIED_FIELDS else not receipt.get("queue_accepted") or not receipt.get("posted")):
                    raise RuntimeError("native queue did not acknowledge the order")
                if domain and not domain.matches_receipt(action['kind'], action, receipt, posted=True):
                    raise RuntimeError(f"{domain.MODULE} post receipt differs from sealed action")
                if action['kind'] in occupation.FIELDS and not occupation.matches_receipt(action['kind'],action,receipt,posted=True):
                    raise RuntimeError("Occupation receipt differs from the exact frozen scope")
                if action['kind'] in sea_air.SEA_AIR_RECEIPT_BOUND and not sea_air.matches_setting_receipt(action['kind'], action, receipt, posted=True):
                    raise RuntimeError('Supply settings receipt differs from the exact frozen scope')
                if action['kind'] in diplomacy_actions.FIELDS and not diplomacy_actions.receipt_ready(receipt,action,country=tag,posted=True):
                    raise RuntimeError('diplomacy post differs from sealed action')
                if action['kind'] in advisor.FIELDS and not advisor.receipt_ready(receipt, action, country=tag, posted=True):
                    raise RuntimeError('advisor post receipt differs from the sealed lifecycle quote')
                if action['kind']==STRATEGIC_KIND:
                    expected={key:before[key] for key in ("handle","province","path")}
                    if not army_receipts.receipt_ready(receipt,STRATEGIC_KIND,action,posted=True) or receipt["before"]!=[expected]:
                        raise RuntimeError("strategic post receipt differs from the exact division and frozen route")
                deadline = time.monotonic() + 3
                while True:
                    observed = self.observe(tag, action)
                    verified = (occupation.native_effect(action['kind'], action, observed)
                                if action['kind'] in occupation.FIELDS else
                                domain.native_effect(action['kind'], action, observed) if domain else self.effect(action, observed,before=before if guarded_transport or "navy_setting_roster" in before or action['kind'] in (organization.KIND, STRATEGIC_KIND) or action['kind'] in logistics.FIELDS or action['kind'] in recruitment.FIELDS or action['kind'] in templates.FIELDS or action['kind'] in template_edit.FIELDS or action['kind'] in army_ef.FIELDS or action['kind'] in army_tree.FIELDS or action['kind'] in sea_air.FIELDS or action['kind'] in army_org.FIELDS or action['kind'] in lifecycle.FIELDS or action['kind']in active_naval.FIELDS or action['kind'] in trade.FIELDS else None, receipt=receipt if action['kind'] in trade.FIELDS or action['kind'] in DIPLOMATIC_RELATION_ACTIONS or action['kind']in justification.FIELDS else None, trade_adapter=self.trade, production_adapter=self.production))
                    submitted = (domain.submission(action, observed) if action['kind'] in BILATERAL_SENDS else
                                 action['kind'] == diplomacy_actions.SEND and diplomacy_actions.submission(action, observed))
                    if verified or submitted or time.monotonic() >= deadline: break
                    time.sleep(self.poll_interval)
                extra = {"navy_setting_before": before} if "navy_setting_roster" in before else {}
                if guarded_transport:
                    extra["transport_before"] = before
                if action['kind']==STRATEGIC_KIND:
                    extra.update(strategic_before=before,strategic_post_receipt=receipt)
                if domain:
                    prefix = "support" if domain is support else domain.MODULE
                    extra.update({prefix + "_before": before, prefix + "_post_receipt": receipt})
                    if verified and domain.requires_save(action["kind"]):
                        saved = self.verify_management_effect_save(tag, action, domain, observed=observed)
                        observed["saved"] = saved["checks"]
                        extra[domain.SAVE_PURPOSE] = saved
                        verified = self.effect(action, observed)
                    if action["kind"] == domain.SEND:
                        extra.update(submission_verified=submitted, submission_scope="this_module_local_queue_evidence",
                                     delivery_status="unknown", recipient_decision="unknown")
                if action['kind'] in occupation.FIELDS and verified:
                    saved = self.verify_occupation_save(tag, action)
                    observed["saved"] = saved["checks"]
                    extra.update(occupation_effect_save=saved, occupation_post_receipt=receipt)
                    verified = self.effect(action, observed)
                if action['kind']in justification.FIELDS:
                    extra.update(justification_before=before,justification_after=observed,justification_post_receipt=receipt,verified_field="exact_own_justification_instance_and_preserved_inventory",cancel_cost_quote_raw=None,cooldown_raw=None)
                if action["kind"] in DIPLOMATIC_RELATION_ACTIONS:
                    extra.update(access_revoke_before=before, access_revoke_after=observed,
                                 access_revoke_post_receipt=receipt, verified_field="target_relation_object_all_index_memberships_removed",
                                 cost_raw=None, cooldown_raw=None)
                if relation and verified:
                    after_save, parsed = self.diplomatic_relation_save(tag, action, relation, relation.SAVE_PURPOSE)
                    verified = relation.saved_effect(action, prior_parsed, parsed)
                    extra[relation_base] = {'save': prior_save}
                    extra[relation.SAVE_PURPOSE] = {'save': after_save, 'verified': verified}
                    if relation in GUARANTEE_EFFECT_MODULES:
                        if relation is guarantee_create:
                            extra['verified_field'] = 'exact_new_outgoing_guarantee_and_independent_normal_save'
                        extra.update(cost_raw=action['cost_raw'], tension_quote_raw=action['tension_quote_raw'],
                                     world_tension_before_raw=before['snapshot']['world_tension_raw'],
                                     world_tension_after_raw=observed['snapshot']['world_tension_raw'])
                    else:
                        extra.update(verified_field='exact_directed_stock_relation_and_independent_normal_save',
                                     cost_raw=action['immediate_cost_raw'], daily_cost_quote_raw=action['daily_cost_raw'])
                if action['kind']==diplomacy_actions.SEND:
                    extra.update(submission_verified=submitted,submission_scope='this_module_local_queue_evidence',access_effect_verified=False)
                if action['kind'] in diplomacy_actions.FIELDS:
                    extra.update(diplomacy_before=before,diplomacy_after=observed,diplomacy_post_receipt=receipt,
                               verified_field='local_queue_post_evidence_only' if action['kind']==diplomacy_actions.SEND else 'exact_pending_processed_and_directed_relation',
                               delivery_status='unknown',recipient_decision='unknown',cost_raw=None,cooldown_raw=None)
                if action['kind'] in advisor.FIELDS:
                    extra = {'advisor_before': before, 'advisor_after': observed, 'advisor_post_receipt': receipt,
                             'advisor_effect_checks': advisor.effect_details(action['kind'], action, observed),
                             'verified_field': 'full_selected_set_and_complete_PP_CP_signed_allocation_lifecycle'}
                if action['kind'] in trade.FIELDS:
                    extra = {'trade_before': before, 'trade_after': observed, 'trade_post_receipt': receipt,
                             'verified_trade_target': trade.target_fields(action, observed) if verified else None,
                             'verified_field': 'complete_own_import_inventory_and_native_fee',
                             'resource_quantity_save_verified': False, 'contract_object_identity_preserved': False}
                if action['kind'] in sea_air.FIELDS:
                    extra={'sea_air_before':before,'sea_air_after':observed,'sea_air_post_receipt':receipt,
                        'verified_field':'independent_native_inventory_and_selected_policy_or_count',
                        'stock_save_verified':False,'cost_status':'unknown','arrival_status':'unknown','support_status':'unknown',
                        'created_wing_handle':sea_air.created_wing(action,observed)if action['kind'] in sea_air.CREATES_WING and verified else None,
                        'verified_air_navy_target':sea_air.retention_target(action['kind'],action,observed)if verified else None}
                if action['kind']==sea_air.TRANSFER:
                    extra.update(arrival_status=sea_air.transfer.status(action,observed),transfer_order_verified=verified)
                    load = sea_air.transfer.forecast(action, receipt=receipt)
                    if load is not None:
                        extra['target_airport_load_before_order'] = load
                if action['kind']==sea_air.transfer_cancel.KIND:
                    stage=sea_air.transfer_cancel.status(action,observed) if verified else sea_air.transfer_cancel.UNOBSERVED
                    extra.update(transfer_cancellation_status=stage,cancelled_at_source=stage==sea_air.transfer_cancel.SETTLED)
                if action['kind'] in sea_air.SUPPLY_SETTINGS and verified:
                    inventory=self.verify_supply_save(tag,action,observed)
                    extra.update(supply_save_verification=inventory,supply_save_verified=inventory['checks']['verified'],actual_supply_effect=None,cost=None,vehicles_in_use=None)
                    verified=verified and inventory['checks']['verified']
                    if action['kind'] in {sea_air.NAVAL_MOVEMENT, sea_air.air_training.KIND,
                                          *sea_air.air_reinforcement.FIELDS, sea_air.bombing.KIND, *sea_air.fleet_org.FIELDS,
                                          *sea_air.ship_org.FIELDS}:
                        extra.update(stock_save_verified=verified, stock_save_verification_phase='paused_post_before_clock')
                    if action['kind'] in sea_air.TERMINAL_SAVED_SETTINGS and verified:
                        extra.update(stock_save_verified=True, cost_status=sea_air.PROJECT_COST_STATUS.get(action['kind'], 'unknown'))
                if action['kind']==sea_air.HOME and verified:
                    inventory=self.verify_home_save(tag,action)
                    extra.update(home_save_verification=inventory,home_save_verified=inventory['checks']['verified'])
                    verified=verified and inventory['checks']['verified']
                if action['kind']in sea_air.LIFECYCLE and verified:
                    inventory=self.verify_air_inventory_save(tag,action)
                    extra.update(air_inventory_save=inventory,stock_save_verified=inventory['stock_save_verified'])
                    verified=verified and inventory['stock_save_verified']
                if action['kind'] in army_org.FIELDS:
                    extra={'registered_army_before':before,'registered_army_after':observed,
                           'verified_field':'registered_membership_and_inventory',
                           'experimental':False,'completion_verified':False}
                if action['kind'] in template_edit.FIELDS:
                    extra={'template_before':before,'template_after':observed,'template_post_receipt':receipt,
                        'template_impact':template_edit.impact(action['kind'],action,before,observed),'template_save_evidence':self.template_save_cache[tag]['evidence'],
                        'created_template_handle':None,'updated_template_handle':action['template_handle'] if verified else None,
                        'verified_field':'complete_template_same_date_save_and_exact_q15','experimental':False}
                if action['kind'] in template_edit.in_use.FIELDS:
                    ledger=extra['template_impact']
                    extra.update(resource_effects_verified=ledger['resource_effects_verified'],actual_allocation_changed=ledger['actual_allocation_changed'],equipment_ledger=ledger['equipment_ledger'],manpower_ledger=ledger['manpower_ledger'])
                if action['kind'] in recruitment.FIELDS:
                    checked=recruitment.impact(action['kind'],action,before,observed)
                    extra={'recruitment_before':before,'recruitment_after':observed,'recruitment_post_receipt':receipt,
                        'recruitment_impact':checked,'recruitment_save_evidence':self.template_save_cache[tag]['evidence'],
                        'created_recruitment':checked['created_recruitment'],'verified_field':'same_hour_complete_recruitment_save',
                        'experimental':False,'equipment_conservation_verified':checked['equipment_conservation_verified'],
                        'free_manpower_total':None,'free_manpower_status':'unknown'}
                if action['kind'] in logistics.FIELDS:
                    checked=logistics.impact(action['kind'],action,before,observed)
                    extra={'logistics_before':before,'logistics_after':observed,'logistics_post_receipt':receipt,
                        'logistics_impact':checked,'logistics_save_evidence':self.template_save_cache[tag]['evidence'],
                        'created_logistics':checked['created_logistics'],'verified_field':'same_hour_complete_logistics_save',
                        'experimental':False,'cost':None,'completed':False,'refund':None}
                if action['kind'] in templates.FIELDS:
                    extra={'template_before':before,'template_after':observed,'template_post_receipt':receipt,'template_impact':templates.impact(action['kind'],action,before,observed),
                           'template_save_evidence':self.template_save_cache[tag]['evidence'], 'created_template_handle':templates.created_template(action,observed) if action['kind']==templates.DUPLICATE and verified else None,
                           'verified_field':'complete_template_same_date_save_and_exact_q15','experimental':False}
                if action['kind']in army_ef.FIELDS:
                    extra={'registered_army_before':before,'registered_army_after':observed,'verified_field':'complete_army_domain_effect','experimental':False,'troops_moved_verified':False}
                    if action['kind']==army_ef.lifecycle.CREATE:extra['created_order_id']=army_ef.lifecycle.created_order(action,observed)if verified else None
                    if action['kind'] in {army_ef.paradrop.CREATE, army_ef.amphibious.CREATE} | army_ef.fallback.CREATING:
                        module = army_ef.domain(action['kind'])['module']
                        extra['created_order_id'] = module.created_order(action, observed) if verified else None
                    if action['kind']in army_ef.offensive.FIELDS:extra['created_order_ids']=army_ef.offensive.instance_ids(action['kind'],action,observed)if verified else None
                    if action['kind']in army_ef.RETENTION_FIELDS:extra['verified_plan_management_target']=army_ef.retention_target(action['kind'],action)if verified else None
                if action['kind'] in army_tree.FIELDS:
                    extra={'registered_army_before':before,'registered_army_after':observed,
                        'verified_field':'registered_membership_and_inventory','experimental':False,
                        'created_group_handle':army_tree.created_group(action,observed) if action['kind']==army_tree.CREATE and verified else None}
                if action['kind']==organization.KIND:
                    extra={'organization_before':before,'organization_after':observed,
                           'created_army_handle':organization.created_army(action,observed) if verified else None,
                           'verified_field':'own_army_membership','operation_scope':'unassigned_divisions_to_new_army'}
                if action["kind"] in {"research.select", "research.replace", "focus.select"}:
                    extra["verified_field"] = "selected_technology" if action["kind"].startswith('research.') else "selected_focus"
                    extra["completion_verified"] = False
                if action["kind"] in {"production.factories", "production.priority", *lifecycle.FIELDS, *active_naval.FIELDS}:
                    prior = {r["handle"]: r for r in before["lines"]}
                    after = {r["handle"]: r for r in observed["lines"]}
                    extra = {"production_before": before, "production_after": observed,
                             "production_line_differences": [{"handle": h, "before": prior.get(h), "after": after.get(h)} for h in sorted(set(prior) | set(after))],
                             "verified_field": "requested_factories" if action["kind"] == "production.factories" else "priority",
                             "actual_allocation_separately_observed": True}
                    if action['kind'] in lifecycle.FIELDS:
                        extra.update(verified_field='production_line_lifecycle' if self.production is production_backend.extended else 'military_production_line_lifecycle',
                                     created_line_handle=self.production.created_line(action, before, observed) if action['kind'] == lifecycle.ADD and verified else None,
                                     manufacturer_selection=action.get('manufacturer_selection'),
                                     equipment_produced_verified=False)
                    if action['kind']in active_naval.FIELDS:
                        extra.update(verified_field='active_naval_full_queue_work_and_PP',active_naval_impact=active_naval.impact(action['kind'],action,before,observed),command_fee_raw=None,industrial_refund_status='not_inferred',actual_manpower_pool_change=None)
                if action['kind'] in {'construction.priority', 'construction.remove', 'construction.enqueue_state'}:
                    prior = {r['handle']: r for r in before['lines']}
                    after = {r['handle']: r for r in observed['lines']}
                    extra = {'construction_before': before, 'construction_after': observed,
                             'construction_line_differences': [{'handle': h, 'before': prior.get(h), 'after': after.get(h)} for h in sorted(set(prior) | set(after)) if prior.get(h) != after.get(h)],
                             'verified_field': 'priority' if action['kind'] == 'construction.priority' else 'queued_amount_or_removal',
                             'construction_completed': False}
                if action['kind'] == 'decision.select':
                    extra = {'decision_before': before, 'decision_after': observed,
                             'verified_field': 'native_decision_status_and_immediate_political_power',
                             'script_effects_verified': False}
                if action['kind'].startswith('focus.continuous.'):
                    target_id = action.get('focus', before.get('continuous_focus_id'))
                    targets = [r for r in before.get('continuous_focuses', []) if r.get('id') == target_id]
                    extra = {'progression_before': before, 'progression_after': observed,
                             'verified_field': 'continuous_focus_selection' if action['kind'].endswith('.select') else 'continuous_focus_removed',
                             'definition_base_daily_fee_raw': targets[0].get('daily_cost_raw') if len(targets) == 1 else None,
                             'daily_fee_semantics': 'native_definition_base_fee_not_total_pp_rate',
                             'immediate_political_power_delta_raw': observed['political_power_raw'] - before['political_power_raw'] if type(observed.get('political_power_raw')) is int else None,
                             'completion_verified': False}
                self.event("action_effect", country=tag, action=action, queue_acknowledged=True,
                           effect_verified=verified, observed=observed, **extra)
                if not verified and not submitted and (action["kind"] not in MOVEMENT_KINDS or action["kind"]==STRATEGIC_KIND):
                    raise RuntimeError(f"order effect was not observed: {action['id']}")
        self.control(self.initial)

    def execute_selected_stop(self, tag, action):
        op, payload = self.payload(tag, action)
        error = None
        try:
            receipt = self.call(op, payload, mutation=True, purpose="order")
        except RuntimeError as exc:
            error = exc
            receipt = {}
        queue_acknowledged = stop_receipt_verified(receipt, action, posted=True)
        deadline = time.monotonic() + 3
        while True:
            observed = self.observe_selected_stop(tag, action, tolerate_missing=True)
            status = stop_status(action, observed)
            verified = queue_acknowledged and len(status["stopped_unit_ids"]) == len(action_units(action))
            if verified or not queue_acknowledged or time.monotonic() >= deadline:
                break
            time.sleep(self.poll_interval)
        outcome = ("full" if verified else "partial" if queue_acknowledged and status["stopped_unit_ids"] else "unknown")
        self.event("action_effect", durable=True, country=tag, action=action, queue_acknowledged=queue_acknowledged,
                   effect_verified=verified, observed=observed, stop_status=status, stop_outcome=outcome)
        if error is not None:
            raise error
        if not verified:
            raise RuntimeError(f"selected stop {outcome}; reconcile the original request: {action['id']}")

    def execute_group(self, tag, action):
        posted = []
        for index, member in enumerate(member_actions(action)):
            uid=member["unit_id"]
            try:
                self.country(tag, ai_off=True)
                self.check_baseline(member, self.observe(tag, member))
                op, payload = self.payload(tag, member)
                receipt = self.call(op, payload, mutation=True, purpose="order")
                if not receipt.get("queue_accepted") or not receipt.get("posted"):
                    raise RuntimeError("group member queue did not acknowledge order")
                posted.append(uid)
                deadline=time.monotonic()+3
                while True:
                    observed=self.observe(tag, member); verified=self.effect(member, observed)
                    if verified or time.monotonic()>=deadline: break
                    time.sleep(self.poll_interval)
                self.event("group_member_effect", durable=True, country=tag, action_id=action["id"], member_index=index,
                           unit_id=uid, queue_acknowledged=True, effect_verified=verified, observed=observed)
                if not verified: raise RuntimeError("group member order effect not observed")
            except Exception as error:
                self.event("group_partial", durable=True, country=tag, action_id=action["id"], atomic=False,
                           posted_unit_ids=posted, failed_unit_id=uid, failed_member_index=index,
                           outcome="unknown" if isinstance(error, NativeRpcError) and error.outcome=="unknown" else "rejected_or_unobserved",
                           error=str(error), reconcile_required=True)
                raise
        observed=self.observe(tag, action)
        verified=self.effect(action, observed)
        self.event("action_effect", durable=True, country=tag, action=action, queue_acknowledged=True,
                   effect_verified=verified, observed=observed, atomic=False,
                   posted_unit_ids=posted, member_count=len(posted))
        if not verified:
            rows={row["unit_id"]:row for row in observed["units"]}
            failed=next((m["unit_id"] for m in member_actions(action) if m["unit_id"] not in rows or not self.effect(m,rows[m["unit_id"]])),None)
            self.event("group_partial", durable=True, country=tag, action_id=action["id"], atomic=False,
                       posted_unit_ids=posted, failed_unit_id=failed, outcome="aggregate_effect_unobserved", reconcile_required=True)
            raise RuntimeError("group aggregate effect changed before clock; reconcile members")

    def clock_boundary(self, state, *, track_changes=False, peace_resolution=None):
        """Cheap native-only observations; no planning/model call per chunk.

        boundary_observer(turn, controls) may report combat_started=True (or a
        public_events entry of kind combat_started). The provider owns comparing
        real current combat identities with its initial/previous snapshot: an
        active battle alone must not produce this edge. Missing combat data is
        unknown, never evidence of no combat. The opt-in pacing policy decides
        whether the edge ends this budget at the settled query boundary.
        """
        controls = {country["tag"]: self.country(country["tag"], ai_off=True)
                    for country in self.plan["countries"]}
        if any(value["played_index"] != state["country_index"] for value in controls.values()):
            raise RuntimeError("controller changed during boundary observation")
        if self.trajectory_provider is not None:
            trajectory = self.trajectory_provider(self, controls)
        elif self.main_status and self.main_status.get("synthetic") is False:
            from native_capture import read_trajectories
            trajectory = read_trajectories(self.game, self.main_status, controls, self.plan["countries"])
        else:
            # Synthetic hosts can reuse the typed inspector. Live capture above
            # reads all owners directly and never switches the played country.
            actions = {}
            for country in self.plan["countries"]:
                tag = country["tag"]; self.control(tag)
                for action in country["actions"]:
                    if action["kind"] in MOVEMENT_KINDS:
                        actions[action["id"]] = {"country": tag, "available": True,
                                                  "observed": self.observe(tag, action)}
            self.control(self.initial)
            trajectory = {"date_raw": self.date_raw, "source": "synthetic_typed_inspector", "actions": actions}
        targets = {action["id"]: action for country in self.plan["countries"]
                   for action in country["actions"] if action["kind"] in MOVEMENT_KINDS}
        if trajectory.get("date_raw") != self.date_raw:
            raise RuntimeError("trajectory observation belongs to another date")
        for action_id, row in trajectory["actions"].items():
            if row.get("available") and action_id in targets and action_arrival(targets[action_id], row["observed"]) and action_id not in self.first_arrivals:
                self.first_arrivals[action_id] = {"date_raw": self.date_raw, "observed": row["observed"]}
                self.event("first_arrival", action_id=action_id, country=row["country"], **self.first_arrivals[action_id])
        self.event("trajectory_observation", **trajectory)
        wars_changed = False
        if "public_wars" in trajectory:
            wars = {tuple(sorted((row["first"], row["second"]))) for row in trajectory["public_wars"]}
            wars_changed = self.boundary_wars is not None and wars != self.boundary_wars
            if wars_changed and peace_resolution and wars <= self.boundary_wars:
                ended = self.boundary_wars - wars
                if ended <= {tuple(p) for p in peace_resolution["war_pairs"]}:
                    self.event("peace_war_change_observation", conference=peace_resolution["conference"],
                               ended=sorted(ended), date_raw=self.date_raw, durable=True)
                    wars_changed = False
            self.boundary_wars = wars
        if self.event_provider is not None:
            events = self.event_provider(self, controls)
        elif self.main_status and self.main_status.get("synthetic") is False:
            from native_events import read_pending
            events = read_pending(self.game, self.main_status, controls)
        else:
            from native_events import unavailable
            events = unavailable("synthetic host has no event provider")
        self.event("pending_events_observation", observation=events)
        if self.resuming and not isinstance(events.get("pending"), list):
            raise RuntimeError("pending events are unknown; resume requires reconciliation")
        if events.get("pending") or events.get("resolved_windows"):
            return "pending_decision", events
        if self.peace_observer is not None:
            head = self.peace_observer(self, state)
            if head:
                self.event("peace_conference_boundary", conference=head, date_raw=self.date_raw, durable=True)
                return "peace_conference", {"peace_conference": head}
        if wars_changed:
            return "public_state_changed", {"war_changed": True, "public_wars": trajectory["public_wars"],
                                             "scope": trajectory.get("war_scope")}
        public_review = None
        if self.boundary_observer is not None:
            public = self.boundary_observer(self, controls)
            self.event("public_boundary_observation", observation=public)
            if (public.get("decision_required") is True
                    or any(event.get("decision_required") is True for event in public.get("public_events", []))):
                return "pending_decision", public
            policy = validate_policy(self.plan.get("clock_policy", {}))
            if (event_requires_review(public, policy)
                    or any(event_requires_review(event, policy) for event in public.get("public_events", []))):
                public_review = ("public_state_changed", public)
                if peace_resolution and public.get("public_events"):
                    from native_campaign_peace import expected_war_end
                    if (not public.get("province_control_changed") and
                            all(expected_war_end(event, peace_resolution) for event in public["public_events"])):
                        public_review = None
        if track_changes and self.change_conditions:
            values, evidence = self.change_sampler(self, controls, self.change_conditions)
            sample = {"date_raw": self.date_raw, "values": values, "evidence": evidence}
            self.change_samples.append(sample)
            self.change_reports = self.settled_change_reports()
            self.event(change_review.SAMPLE_EVENT, durable=True, visibility="clock_private", **sample)
            if not public_review and any(row["status"] == "triggered" for row in self.change_reports.values()):
                return change_review.BOUNDARY, None
        return public_review

    def settled_change_reports(self):
        if self.private_clock:
            return private_clock.reports(self.change_conditions, self.prior_change_samples + self.change_samples)
        return change_review.settled_samples(self.change_conditions, self.change_samples)

    def interrupt_clock(self, reason, *, start, state, clock=None, details=None):
        self.date_raw = state["date_raw"]
        self.clock_interruption = {"reason": reason, "requested_hours": self.plan["step_hours"],
                                   "observed_hour_delta": self.date_raw - start,
                                   "remaining_budget_hours": self.plan["step_hours"] - (self.date_raw - start),
                                   "state": state, "clock": clock, "details": details}
        self.event("clock_interrupted", **self.clock_interruption)
        return False

    def finish_boundary(self, reason, *, start, state, clock, details=None):
        """Complete a shorter turn only at a settled, known review boundary."""
        elapsed = state["date_raw"] - start
        if (reason in {"war_changed", "public_state_changed", change_review.BOUNDARY}
                and 0 < elapsed <= self.plan["step_hours"]
                and state.get("paused") is True and clock.get("paused") is True
                and clock.get("remaining_hours") == 0
                and state["played_index"] == state["country_index"]
                and not (details or {}).get("controller_changed")):
            self.actual_step_hours = elapsed
            self.boundary_reason = reason
            self.boundary_details = {"reason": reason, "details": details, "state": state, "clock": clock}
            remaining = self.plan["step_hours"] - elapsed
            if remaining:
                self.early_end = {"reason": reason, "remaining_budget_hours": remaining,
                                  "details": details, "state": state, "clock": clock}
                self.event("clock_early_end", requested_hours=self.plan["step_hours"],
                           observed_hour_delta=elapsed, **self.early_end)
            self.event("clock_effect", durable=True, requested_hours=self.plan["step_hours"],
                       observed_hour_delta=elapsed, early_end=self.early_end, state=state,
                       **({"boundary": self.boundary_details} if self.private_clock else {}))
            return True
        return self.interrupt_clock(reason, start=start, state=state, clock=clock, details=details)

    def advance(self, *, start=None, armed_chunk=None, peace_resolution=None):
        hours, start = self.plan["step_hours"], self.date_raw if start is None else start
        chunk_hours = 1 if self.change_conditions else validate_policy(self.plan.get("clock_policy", {}))["chunk_hours"]
        if not self.private_clock and any(row["date_raw"] != start for row in self.change_conditions.values()):
            raise ValueError("wait_condition does not match the frozen native turn date")
        state = self.country(self.initial, ai_off=True)
        boundary = self.clock_boundary(state, peace_resolution=peace_resolution)
        if boundary:
            return self.interrupt_clock(boundary[0], start=start, state=state, details=boundary[1])
        while self.date_raw - start < hours:
            if armed_chunk is not None:
                chunk_start, chunk = armed_chunk
                already_spent = self.date_raw - chunk_start
                ack = self.call("native_clock_v1", "pause 1 0", mutation=True, purpose="resume_armed")
                if (ack.get("posted") is not True or ack.get("queue_accepted") is not True
                        or ack.get("before", {}).get("remaining_hours") != chunk - already_spent):
                    raise RuntimeError("Peace resume did not acknowledge the existing bounded clock")
                armed_chunk = None
            else:
                chunk_start = self.date_raw
                chunk = min(chunk_hours, hours - (chunk_start - start))
                already_spent = 0
                self.call("native_clock_v1", f"step {chunk}", mutation=True, purpose="step")
            posted_at = time.monotonic()
            controller_changed = False
            tick_progress, last_progress_at = None, posted_at
            peace_hold = None
            # The watchdog bounds one chunk cycle, not the whole turn: a peace
            # advance runs many chunk periods and later chunks poll more than the first.
            deadline = time.monotonic() + self.timeout
            while True:
                state = self.call("native_control_v1", "status " + self.initial)["state"]
                clock = self.call("native_clock_v1", "status")["state"]
                delta = state["date_raw"] - chunk_start
                if delta < 0 or delta > chunk:
                    raise RuntimeError("native clock advanced outside its requested bound")
                if state["played_index"] != state["country_index"]:
                    controller_changed = True
                if tick_progress != (delta, clock.get("remaining_hours")):
                    tick_progress = delta, clock.get("remaining_hours")
                    last_progress_at = time.monotonic()
                if (self.peace_observer is not None and peace_hold is None and not controller_changed
                        and state.get("paused") is False and clock.get("paused") is False
                        and clock.get("remaining_hours") == chunk - delta > 0
                        and time.monotonic() - last_progress_at >= 2):
                    head = self.peace_observer(self, state)
                    if head:
                        self.event("peace_running_observation", conference=head, state=state, clock=clock,
                                   chunk_hours=chunk, chunk_start=chunk_start, durable=True)
                        hold = self.call("native_clock_v1", "pause 0 1", mutation=True, purpose="hold_peace")
                        if not (hold.get("already_desired") is True or
                                hold.get("queue_accepted") is True and hold.get("posted") is True
                                and hold.get("before", {}).get("remaining_hours") == clock["remaining_hours"]):
                            raise RuntimeError("Cannot verify normal pause of the stalled peace conference")
                        peace_hold = head
                if controller_changed and state["paused"]:
                    return self.interrupt_clock("controller_changed", start=start, state=state, clock=clock)
                if state["paused"] and delta == chunk and clock["remaining_hours"] == 0:
                    self.date_raw = state["date_raw"]
                    self.event("clock_chunk", requested_hours=chunk, observed_hour_delta=delta,
                               cumulative_hours=self.date_raw - start, remaining_budget_hours=hours - (self.date_raw - start), state=state)
                    boundary = self.clock_boundary(state, track_changes=bool(self.change_conditions), peace_resolution=peace_resolution)
                    if boundary:
                        return self.finish_boundary(boundary[0], start=start, state=state, clock=clock, details=boundary[1])
                    break
                if state["paused"] and (delta > already_spent or time.monotonic() - posted_at >= 2):
                    # A modal/unknown pause is never answered or unpaused here.
                    # Keep native remaining_hours and the sealed turn budget.
                    self.date_raw = state["date_raw"]
                    boundary = self.clock_boundary(state, peace_resolution=peace_resolution)
                    reason = "peace_conference" if boundary and boundary[0] == "peace_conference" else "unexpected_pause"
                    return self.interrupt_clock(reason, start=start, state=state, clock=clock,
                                                details=boundary[1] if boundary else None)
                if time.monotonic() >= deadline:
                    # The reads above are the watchdog's final check: a chunk that
                    # settled as the deadline passed was handled by the branches
                    # before this line, so only an unsettled game stays fatal.
                    raise TimeoutError("clock receipt exists but bounded completion is unobserved; inspect journal before continuing")
                time.sleep(self.poll_interval)
        self.event("clock_effect", durable=True, requested_hours=hours, observed_hour_delta=self.date_raw - start, state=state)
        self.actual_step_hours = self.date_raw - start
        return True

    def save_named(self,basename,*,purpose="save"):
        saved = self.call("native_control_v1", "save " + basename, mutation=True, purpose=purpose)
        return self.observe_save(basename, saved, purpose=purpose)

    def observe_save(self, basename, saved, *, purpose):
        file_result = {"basename": basename, "handler_ack": saved, "file_verified": False}
        if self.save_dir is not None:
            path = Path(self.save_dir) / (basename + ".hoi4")
            deadline = time.monotonic() + 15; prior = None
            while time.monotonic() < deadline:
                stat = path.stat() if path.is_file() else None
                current = (stat.st_size, stat.st_mtime_ns) if stat else None
                if current and current[0] > 0 and current == prior:
                    file_result.update(file_verified=True, path=str(path.resolve()), bytes=current[0])
                    if purpose not in {change_review.SAVE_PURPOSE, *MANAGEMENT_EFFECT_SAVES}:
                        digest = hashlib.sha256()
                        with path.open("rb") as stream:
                            for block in iter(lambda: stream.read(1048576), b""): digest.update(block)
                        file_result["sha256"] = digest.hexdigest()
                    break
                prior = current; time.sleep(0.2)
            if not file_result["file_verified"]: raise RuntimeError("save acknowledged but output file was not verified")
        self.event("save_observation" if purpose == "save" else purpose if purpose in (
            "template_inventory_save", change_review.SAVE_PURPOSE, *MANAGEMENT_EFFECT_SAVES) else "air_inventory_save",
            durable=purpose == "save", **file_result)
        return file_result

    def diplomatic_relation_save(self, tag, action, domain, purpose):
        control = self.country(tag, ai_off=True)
        save = self.save_named(f"iron_{domain.MODULE}_{self.run_id}_{self.sequence}", purpose=purpose)
        if save['file_verified'] is not True:
            raise RuntimeError(f"normal {domain.MODULE} evidence save unavailable")
        from native_capture import _save_date
        from parse_save import load_save
        parsed = (self.save_parser or load_save)(Path(save['path']), [tag, action['recipient']])
        if (self.country(tag, ai_off=True) != control or parsed.get('player') != tag
                or parsed.get('date') != _save_date(control)):
            raise RuntimeError(f"{domain.MODULE} evidence save does not match the paused actor")
        return save, parsed

    def verify_occupation_save(self, tag, action):
        return self.verify_management_effect_save(tag, action, occupation)

    def verify_management_effect_save(self, tag, action, domain, *, observed=None):
        from native_capture import _save_date
        control = self.country(tag, ai_off=True)
        saved = self.save_named(f"iron_{domain.MODULE}_{self.run_id}_{self.sequence}", purpose=domain.SAVE_PURPOSE)
        if not saved["file_verified"]:
            raise RuntimeError(f"{domain.MODULE} effect save is unavailable")
        if self.save_parser is None:
            from parse_save import load_save
            parser = load_save
        else:
            parser = self.save_parser
        options = {"country_systems": True} if action["kind"] in occupation.subjects.FIELDS else {}
        tags = [tag, action["peer"]] if domain in BILATERAL_MODULES.values() else [tag]
        if domain is surrender:
            options["peace_conferences"] = True
        checks = domain.saved_effect(action["kind"], action, parser(Path(saved["path"]), tags, **options),
                                     tag, _save_date(control), **({"raw": observed} if domain is surrender else {}))
        if self.country(tag, ai_off=True) != control:
            raise RuntimeError(f"{domain.MODULE} effect save no longer matches the paused controller")
        return {"save": saved, "checks": checks, "control": control}

    def verify_supply_save(self,tag,action,observed):
        self.country(tag,ai_off=True)
        saved=self.save_named('iron_supply_inventory_'+self.run_id+'_'+str(self.sequence),purpose='inventory_save')
        if saved.get('file_verified')is not True:raise RuntimeError('supply settings save file unavailable')
        if self.save_parser is None:
            from parse_save import load_save
            parser=load_save
        else:parser=self.save_parser
        kind = action['kind']
        options = {'country_systems': True} if kind in (sea_air.doctrine.FIELDS.keys() | sea_air.PROJECT_SETTINGS.keys()) else {'logistics': True}
        parsed = parser(Path(saved['path']), [tag], **options)
        self.country(tag, ai_off=True)
        checks = sea_air.verify_saved_setting(kind, action, parsed, observed)
        scope = {}
        supply = sea_air.MULTI_KIND_SETTINGS.get(kind) or sea_air.supply_module(kind)
        if supply in sea_air.WORLD_SCOPED_MODULES:
            scope['baseline_evidence'] = supply.read_evidence(action['private_evidence'], tag, self.date_raw)
        ref=supply.write_evidence(parsed,tag,self.date_raw,self.output/'supply_settings_inventory_private'/(action['id']+'.json'),saved['path'],**scope)
        return {'save':saved,'private_evidence':ref,'checks':checks,'verification_phase':'paused_post_before_clock'}

    def verify_home_save(self,tag,action):
        self.country(tag,ai_off=True)
        saved=self.save_named('iron_home_inventory_'+self.run_id+'_'+str(self.sequence),purpose='inventory_save')
        if saved.get('file_verified')is not True:raise RuntimeError('home inventory save file unavailable')
        if self.save_parser is None:
            from parse_save import load_save
            parser=load_save
        else:parser=self.save_parser
        parsed=parser(Path(saved['path']),[tag])
        self.country(tag,ai_off=True)
        checks=sea_air.home.saved_checks(action,parsed)
        ref=sea_air.home.write_evidence(parsed,tag,self.date_raw,self.output/'navy_home_inventory_private'/(action['id']+'.json'),saved['path'])
        return {'save':saved,'private_evidence':ref,'checks':checks,'verification_phase':'paused_post_before_clock'}

    def verify_air_inventory_save(self,tag,action):
        """One paused post-action save; never compare stock after clock advance."""
        self.country(tag,ai_off=True)
        saved=self.save_named('iron_air_inventory_'+self.run_id+'_'+str(self.sequence),purpose='inventory_save')
        if saved.get('file_verified')is not True:raise RuntimeError('air lifecycle inventory save file unavailable')
        if self.save_parser is None:
            from parse_save import load_save
            parser=load_save
        else:parser=self.save_parser
        parsed=parser(Path(saved['path']),[tag])
        self.country(tag,ai_off=True)
        details=sea_air.saved_checks(action['kind'],action,parsed)
        reference=sea_air.write_private_evidence(parsed,tag,self.date_raw,self.output/'air_inventory_private'/(action['id']+'.json'),source_save=saved['path'])
        return {'save':saved,'private_evidence':reference,'checks':details,'stock_save_verified':details['verified'],
                'verification_phase':'paused_post_before_clock'}

    def terminal_basename(self):
        return terminal_save_basename(self.plan, self.run_id)

    def final_observations(self, *, previous_effects=None, terminal_save=None):
        recovering = previous_effects is not None
        previous_effects = previous_effects or {}

        def save_terminal():
            if terminal_save is None:
                return self.save_named(self.terminal_basename())
            if "observation" in terminal_save:
                return terminal_save["observation"]
            return self.observe_save(self.terminal_basename(), terminal_save["handler_ack"], purpose="save")

        # Construction and retention checks use the same paused terminal save.
        logistics_tags = {c['tag'] for c in self.plan['countries'] if any(a['kind'] in logistics.FIELDS for a in c['actions'])}
        setting_tags = {c['tag'] for c in self.plan['countries'] if any(
            a['kind'] in sea_air.TERMINAL_SAVED_SETTINGS for a in c['actions'])}
        project_actions = any(a['kind'] in sea_air.PROJECT_SETTINGS for c in self.plan['countries'] for a in c['actions'])
        cancellation_tags={c['tag'] for c in self.plan['countries'] if any(
            a['kind']==sea_air.transfer_cancel.KIND for a in c['actions'])}
        file_result = None
        terminal_parsed = None
        if logistics_tags or setting_tags or cancellation_tags:
            self.control(self.initial)
            file_result = save_terminal()
            if file_result.get('file_verified') is not True:
                raise RuntimeError('terminal normal save file unavailable for effect verification')
            from parse_save import load_save
            parser = self.save_parser or load_save
            options = {'logistics': True} if logistics_tags else {}
            if project_actions:
                options['country_systems'] = True
            terminal_parsed = parser(Path(file_result['path']), sorted(logistics_tags | setting_tags | cancellation_tags), **options)
        results = []
        for country in self.plan["countries"]:
            if self.private_clock and not country["actions"]:
                continue
            tag = country["tag"]
            if not recovering or any((tag, a["id"]) not in previous_effects for a in country["actions"]):
                self.control(tag)
                self.country(tag, ai_off=True)
            for action in country["actions"]:
                saved_effect = previous_effects.get((tag, action["id"]))
                if saved_effect is not None:
                    results.append(saved_effect)
                    continue
                observed = self.observe(tag, action, after_clock=True) if action["kind"] in {**templates.FIELDS,**template_edit.FIELDS,**recruitment.FIELDS,**logistics.FIELDS,**BILATERAL_ACTIONS,STRATEGIC_KIND:None} else self.observe(tag, action)
                result = {"country": tag, "action_id": action["id"], "kind": action["kind"],
                          "effect_observed_after_clock": self.effect(action, observed, after_clock=True), "observed": observed}
                if action['kind']in justification.FIELDS:
                    prior=[e for e in self.events if e.get('event')=='action_effect'and e.get('country')==tag and e.get('action')==action and e.get('effect_verified')]
                    ack=prior[0].get('justification_post_receipt')if len(prior)==1 else None
                    immediate=prior[0].get('justification_after')if len(prior)==1 else None
                    result.update(effect_observed_after_clock=self.effect(action,observed,after_clock=True,receipt=ack,immediate=immediate))
                if action['kind'] in DIPLOMATIC_RELATION_ACTIONS:
                    prior=[e for e in self.events if e.get('event')=='action_effect' and e.get('country')==tag and e.get('action')==action]
                    ack=prior[0].get('access_revoke_post_receipt') if len(prior)==1 else None
                    result.update(effect_observed_after_clock=self.effect(action,observed,after_clock=True,receipt=ack))
                if action['kind'] in BILATERAL_SENDS:
                    domain = BILATERAL_ACTIONS[action["kind"]]
                    result.update(submission_record_present_after_clock=domain.submission(action, observed, after_clock=True),
                                  submission_scope="this_module_local_queue_evidence", delivery_status="unknown", recipient_decision="unknown")
                if action['kind']==diplomacy_actions.SEND:
                    result.update(submission_record_present_after_clock=diplomacy_actions.submission(action,observed,after_clock=True),
                        submission_scope='this_module_local_queue_evidence',delivery_status='unknown',recipient_decision='unknown',access_effect_verified=False)
                if action['kind'] in trade.FIELDS:
                    prior = [e for e in self.events if e.get('event') == 'action_effect' and e.get('country') == tag and e.get('action') == action and e.get('effect_verified')]
                    target = prior[0].get('verified_trade_target') if len(prior) == 1 else None
                    result.update(verified_trade_target=target, effect_observed_after_clock=self.effect(action, observed, after_clock=True, verified_target=target, trade_adapter=self.trade, production_adapter=self.production))
                if action['kind'] in sea_air.FIELDS:
                    prior=[e for e in self.events if e.get('event')=='action_effect'and e.get('country')==tag and e.get('action')==action and e.get('effect_verified')]
                    handle=prior[0].get('created_wing_handle')if len(prior)==1 else None
                    result.update(created_wing_handle=handle,effect_observed_after_clock=self.effect(action,observed,after_clock=True,created_handle=handle,verified_target=prior[0].get('verified_air_navy_target')if len(prior)==1 else None),
                        stock_save_verified=prior[0].get('stock_save_verified',False)if len(prior)==1 else False,
                        inventory_after_clock_scope='same_instance_and_configuration_only',cost_status='unknown',arrival_status='unknown',support_status='unknown')
                    if (action['kind'] in {sea_air.NAVAL_MOVEMENT, sea_air.air_training.KIND,
                                           *sea_air.air_reinforcement.FIELDS, sea_air.bombing.KIND, *sea_air.fleet_org.FIELDS,
                                          *sea_air.ship_org.FIELDS}
                            and result['stock_save_verified']):
                        result['stock_save_verification_phase'] = 'paused_post_before_clock'
                    if setting := sea_air.TERMINAL_SAVED_SETTINGS.get(action['kind']):
                        from native_capture import _save_date
                        target = prior[0]['verified_air_navy_target'] if len(prior) == 1 else None
                        same_date = terminal_parsed['date'] == _save_date(self.country(tag, ai_off=True))
                        retained = (same_date and setting.saved_retention(
                            action['kind'], action, terminal_parsed, verified_target=target))
                        field = ('navy_exercise_terminal_save_verified' if setting is sea_air.navy_exercise
                                 else 'scientific_project_terminal_save_verified')
                        result[field] = retained
                        result['effect_observed_after_clock'] = result['effect_observed_after_clock'] and retained
                        if result['stock_save_verified']:
                            result['cost_status'] = sea_air.PROJECT_COST_STATUS.get(action['kind'], 'unknown')
                if "navy_setting_roster" in observed:
                    opening = next((event["navy_setting_before"] for event in self.events
                                    if event.get("event") == "action_effect" and event.get("country") == tag
                                    and event.get("action") == action and "navy_setting_before" in event), None)
                    result["effect_observed_after_clock"] = opening is not None and self.effect(
                        action, observed, after_clock=True, before=opening)
                if action['kind']==sea_air.TRANSFER:
                    result.update(arrival_status=sea_air.transfer.status(action,observed),arrival_verified=sea_air.transfer.status(action,observed)=='arrived')
                if action['kind']==sea_air.transfer_cancel.KIND:
                    fields={key:action[key] for key in sea_air.transfer_cancel.FIELDS}
                    saved=sea_air.transfer_cancel.saved_checks(fields,terminal_parsed,observed,after_clock=True)
                    result.update(transfer_cancellation_status=saved['stage'] if saved['verified'] else sea_air.transfer_cancel.UNOBSERVED,
                                  cancelled_at_source=saved['cancelled_at_source'],transfer_cancellation_terminal_save=saved)
                    result['effect_observed_after_clock'] = result['effect_observed_after_clock'] and saved['verified']
                if action['kind'] in template_edit.FIELDS:
                    result.update(updated_template_handle=action['template_handle'],created_template_handle=None,
                        effect_observed_after_clock=self.effect(action,observed,after_clock=True),
                        inventory_after_clock_scope='same_template_instance_not_stock_or_daily_xp')
                if action['kind'] in recruitment.FIELDS:
                    prior=[e for e in self.events if e.get('event')=='action_effect' and e.get('country')==tag and e.get('action')==action and e.get('effect_verified')]
                    identities=prior[0].get('created_recruitment') if len(prior)==1 else None
                    result.update(created_recruitment=identities,effect_observed_after_clock=self.effect(action,observed,after_clock=True,created_handle=identities),
                        inventory_after_clock_scope='same_recruitment_instances_not_hourly_training_or_resources')
                if action['kind'] in logistics.FIELDS:
                    prior=[e for e in self.events if e.get('event')=='action_effect' and e.get('country')==tag and e.get('action')==action and e.get('effect_verified')]
                    identities=prior[0].get('created_logistics') if len(prior)==1 else None
                    from native_capture import _save_date
                    control = self.country(tag, ai_off=True)
                    if control['date_raw'] != self.date_raw or terminal_parsed.get('date') != _save_date(control):
                        raise RuntimeError('construction terminal save date differs from final paused control')
                    neighbors = []
                    terminal_world = None
                    world_evidence = None
                    if action['kind'] == logistics.RAIL and identities and not any(r['handle'] in identities for r in observed['native']['mixed']['snapshot']['lines']):
                        from native_information_requests import collect_country
                        neighbors = collect_country(self.call, tag, self.date_raw,
                            {'railway_provinces': [action['province_a'], action['province_b']]})['railway_neighbors_native']
                        from native_capture import read_world
                        own_controls = {c['tag']: self.country(c['tag'], ai_off=True) for c in self.plan['countries']}
                        world = read_world(self.game, self.main_status, own_controls)
                        terminal_world = {'date_raw': world['date_raw'], 'source': world['source'],
                                          'provinces': {str(p): world['provinces'].get(str(p), {}) for p in (action['province_a'], action['province_b'])}}
                        if any(terminal_world['source'].get(k) != getattr(self.game,k) for k in ('pid','creation_time')):
                            raise RuntimeError('construction terminal world process identity differs')
                        path = self.output / 'logistics_terminal_private' / (tag + '_' + action['id'] + '.json')
                        path.parent.mkdir(parents=True, exist_ok=True)
                        path.write_text(json.dumps(terminal_world,ensure_ascii=False,indent=2),encoding='utf-8')
                        world_evidence = {'path': str(path.resolve()), 'date_raw': world['date_raw'], 'source': world['source']}
                        self.event('logistics_terminal_world',country=tag,action_id=action['id'],evidence=world_evidence,observation=terminal_world)
                    observed['terminal_saved'] = logistics.terminal_saved(terminal_parsed, tag, self.date_raw, action, neighbors, native_world=terminal_world)
                    # Both sides of the normal save/geometry reads must remain at the same paused inventory.
                    if self.call(logistics.OPERATION, f'list {tag} {self.date_raw}') != observed['native']:
                        raise RuntimeError('construction inventory changed during terminal verification')
                    checked = logistics.terminal(action['kind'], action, observed, created_handle=identities)
                    result.update(created_logistics=identities,effect_observed_after_clock=checked['verified'],
                        logistics_terminal=checked, logistics_terminal_evidence={'save': file_result, 'control': control, 'neighbors': neighbors, 'world': world_evidence},
                        inventory_after_clock_scope='same_logistics_instances_or_same_date_saved_completed_level')
                if action['kind'] in templates.FIELDS:
                    prior=[e for e in self.events if e.get('event')=='action_effect' and e.get('country')==tag and e.get('action')==action and e.get('effect_verified')]
                    handle=prior[0].get('created_template_handle') if len(prior)==1 else None
                    result.update(created_template_handle=handle,effect_observed_after_clock=self.effect(action,observed,after_clock=True,created_handle=handle),inventory_after_clock_scope='same_template_instance_not_stock_or_daily_xp')
                if action['kind']in army_ef.RETENTION_FIELDS:
                    prior=[e for e in self.events if e.get('event')=='action_effect'and e.get('country')==tag and e.get('action')==action and e.get('effect_verified')]
                    target=prior[0].get('verified_plan_management_target')if len(prior)==1 else None
                    result.update(verified_plan_management_target=target,effect_observed_after_clock=self.effect(action,observed,after_clock=True,verified_target=target))
                if action['kind']in army_ef.offensive.FIELDS:
                    prior=[e for e in self.events if e.get('event')=='action_effect'and e.get('country')==tag and e.get('action')==action and e.get('effect_verified')]
                    identities=prior[0].get('created_order_ids')if len(prior)==1 else None
                    result.update(created_order_ids=identities,effect_observed_after_clock=self.effect(action,observed,after_clock=True,created_handle=identities))
                if action['kind'] in {army_ef.lifecycle.CREATE, army_ef.paradrop.CREATE, army_ef.amphibious.CREATE} | army_ef.fallback.CREATING:
                    prior=[e for e in self.events if e.get('event')=='action_effect'and e.get('country')==tag and e.get('action')==action and e.get('effect_verified')]
                    ident=prior[0].get('created_order_id')if len(prior)==1 else None
                    result.update(created_order_id=ident,effect_observed_after_clock=self.effect(action,observed,after_clock=True,created_handle=ident))
                if action['kind']==army_tree.CREATE:
                    prior=[e for e in self.events if e.get('event')=='action_effect' and e.get('country')==tag and e.get('action')==action and e.get('effect_verified')]
                    handle=prior[0].get('created_group_handle') if len(prior)==1 else None
                    result.update(created_group_handle=handle,effect_observed_after_clock=self.effect(action,observed,after_clock=True,created_handle=handle))
                if action['kind']==organization.KIND:
                    prior=[e for e in self.events if e.get('event')=='action_effect' and e.get('country')==tag and e.get('action')==action and e.get('effect_verified')]
                    handle=prior[0].get('created_army_handle') if len(prior)==1 else None
                    result.update(created_army_handle=handle,effect_observed_after_clock=self.effect(action,observed,after_clock=True,created_handle=handle))
                if action['kind'] == lifecycle.ADD:
                    prior = [e for e in self.events if e.get('event') == 'action_effect' and e.get('country') == tag and e.get('action') == action and e.get('effect_verified')]
                    handle = prior[0].get('created_line_handle') if len(prior) == 1 else None
                    result.update(created_line_handle=handle, effect_observed_after_clock=self.effect(action, observed, after_clock=True, created_handle=handle))
                if action['kind']==STRATEGIC_KIND:
                    opening=next((e['strategic_before'] for e in self.events if e.get('event')=='action_effect'
                                  and e.get('country')==tag and e.get('action')==action),None)
                    result.update(effect_observed_after_clock=opening is not None and self.effect(action,observed,after_clock=True,before=opening),
                                  strategic_redeployment=observed['strategic_redeployment'],
                                  arrival_status=arrival_status(action,observed))
                if action["kind"] == "division.transport" and (self.main_status or {}).get("build") == "6aec984b_35ea878":
                    opening = next((e.get("transport_before") for e in self.events if e.get("event") == "action_effect"
                                    and e.get("country") == tag and e.get("action") == action), None)
                    result["effect_observed_after_clock"] = (opening is not None and
                        self.effect(action, observed, after_clock=True, before=opening))
                if action["kind"] in MOVEMENT_KINDS:
                    result["arrival_observed_during_clock"] = action["id"] in self.first_arrivals
                    result["first_arrival"] = self.first_arrivals.get(action["id"])
                if action["kind"] == GROUP_KIND: result["arrival_status"] = arrival_status(action, observed)
                if action["kind"] == STOP_KIND: result["stop_status"] = stop_status(action, observed)
                results.append(result); self.event("after_clock_effect", **result)
        self.control(self.initial)
        if file_result is None:
            file_result = save_terminal()
        return {"schema": SCHEMA, "run_id": self.run_id, "status": "completed", "pid": self.game.pid,
                "creation_time": self.game.creation_time, "initial_country_restored": self.initial,
                "step_hours": self.actual_step_hours, "requested_step_hours": self.plan["step_hours"],
                "early_end": self.early_end,
                "remaining_budget_hours": self.plan["step_hours"] - self.actual_step_hours,
                "date_raw": self.date_raw, "effects": results, "save": file_result,
                **({"boundary_reason": self.boundary_reason, "boundary": self.boundary_details}
                   if self.private_clock else {}),
                **({change_review.REPORT: self.change_reports} if self.change_conditions else {})}

    def _write_result(self, result):
        path = self.output / "result.json"
        temporary = path.with_suffix(".tmp")
        with temporary.open("w", encoding="utf-8") as stream:
            json.dump(result, stream, ensure_ascii=False, indent=2)
            stream.flush(); os.fsync(stream.fileno())
        temporary.replace(path)
        return result

    def recover_finalization(self):
        """Read back a settled clock's tail; never replay orders, steps or a save."""
        journal = self.output / "audience_facts.jsonl"
        if not journal.is_file():
            return None
        facts = [json.loads(line) for line in journal.read_text(encoding="utf-8").splitlines()]
        clocks = [(i, row) for i, row in enumerate(facts) if row["event"] == "clock_effect"]
        if not clocks:
            return None
        sessions = [row for row in facts if row["event"] == "session"]
        frozen = [row for row in facts if row["event"] == "frozen_initial"]
        if len(clocks) != 1 or len(sessions) != 1 or len(frozen) != 1:
            raise RuntimeError("ambiguous terminal clock or native session journal")
        if json.loads((self.output / "plan.json").read_bytes()) != self.plan:
            raise RuntimeError("finalization plan differs from the sealed plan")
        session, frozen = sessions[0], frozen[0]
        if (self.game.pid, self.game.creation_time) != (session["pid"], session["creation_time"]):
            raise RuntimeError("finalization process identity differs from the original session")
        self.run_id, self.events, self.initial = session["run_id"], facts, frozen["initial_country"]
        terminal_index, clock = clocks[0]
        expected = self.plan["step_hours"]
        initial = frozen["countries"][self.initial]
        state = clock["state"]
        self.actual_step_hours = state["date_raw"] - initial["date_raw"]
        self.early_end = clock.get("early_end")
        if (not 0 < self.actual_step_hours <= expected or clock["observed_hour_delta"] != self.actual_step_hours
                or clock["requested_hours"] != expected or (self.actual_step_hours < expected and not self.early_end)
                or not state["paused"] or state["played_index"] != initial["country_index"]):
            raise RuntimeError("terminal clock does not match the original turn budget")
        self.date_raw = state["date_raw"]
        self.boundary_details = clock.get("boundary")
        self.boundary_reason = (self.boundary_details or {}).get("reason")
        self.first_arrivals = {row["action_id"]: {"date_raw": row["date_raw"], "observed": row["observed"]}
                               for row in facts if row["event"] == "first_arrival"}
        self.change_samples = [row for row in facts if row["event"] == change_review.SAMPLE_EVENT]
        if self.change_conditions:
            self.change_reports = self.settled_change_reports()

        intents, receipts, save_id = {}, {}, None
        tags = set(frozen["countries"])
        if tags != {row["tag"] for row in self.plan["countries"]}:
            raise RuntimeError("terminal roster differs from the sealed plan")
        basename = self.terminal_basename()
        for i, row in enumerate(facts):
            if row["event"] == "stopped" and row.get("unknown_outcome"):
                raise RuntimeError("unknown native outcome requires manual reconciliation")
            if row["event"] not in {"intent", "receipt"}:
                continue
            rid = row["request_id"]
            if row["event"] == "receipt":
                if rid in receipts or rid not in intents or row["operation"] != intents[rid]["operation"]:
                    raise RuntimeError("invalid receipt identity in finalization journal")
                receipts[rid] = row["result"]
                continue
            match = re.fullmatch(re.escape(self.run_id) + r"\.(\d+)\.[A-Za-z0-9_-]+", rid)
            if not match or int(match[1]) <= self.sequence:
                raise RuntimeError("invalid request sequence in finalization journal")
            self.sequence = int(match[1])
            intents[rid] = row
            if i <= terminal_index or not row["mutation"]:
                continue
            op, words = row["operation"], row["payload"].split()
            if op == "native_control_v1" and words == ["save", basename] and save_id is None:
                save_id = rid
            elif not (op == "native_control_v1" and len(words) == 3 and words[0] == "tag"
                      and set(words[1:]) <= tags):
                raise RuntimeError("unexpected mutation after terminal clock")
        if any(not isinstance(receipts.get(rid), dict) or receipts[rid].get("ok") is False
               for rid, row in intents.items() if row["mutation"]):
            raise RuntimeError("missing or rejected mutation receipt; no automatic replay")
        terminal_save = None
        observations = [row for row in facts if row["event"] == "save_observation"]
        if save_id:
            ack = receipts[save_id]
            if ack.get("ok") is not True:
                raise RuntimeError("terminal save was not acknowledged; no automatic replay")
            terminal_save = {"handler_ack": ack}
            if observations:
                if len(observations) != 1 or observations[0]["basename"] != basename or observations[0]["handler_ack"] != ack:
                    raise RuntimeError("terminal save observation does not match its own acknowledgement")
                saved = {k: v for k, v in observations[0].items() if k not in {"event", "utc"}}
                if self.save_dir is not None:
                    path = Path(self.save_dir) / (basename + ".hoi4")
                    if (saved.get("file_verified") is not True or Path(saved["path"]) != path.resolve()
                            or not path.is_file() or path.stat().st_size != saved["bytes"]):
                        raise RuntimeError("observed terminal save is missing or changed")
                terminal_save["observation"] = saved
        elif observations:
            raise RuntimeError("terminal save observation has no original request")

        effects = {}
        expected_effects = {(c["tag"], a["id"]): a["kind"] for c in self.plan["countries"] for a in c["actions"]}
        for row in facts[terminal_index + 1:]:
            if row["event"] == "after_clock_effect":
                key = row["country"], row["action_id"]
                if key in effects or expected_effects.get(key) != row["kind"]:
                    raise RuntimeError("unexpected or duplicate final action observation")
                effects[key] = {k: v for k, v in row.items() if k not in {"event", "utc"}}

        self.main_status = self.call("main_status")
        controls = {tag: self.country(tag, ai_off=True) for tag in sorted(tags)}
        self.current = next((tag for tag, row in controls.items() if row["country_index"] == row["played_index"]), None)
        if (self.current is None or len({row["played_index"] for row in controls.values()}) != 1
                or any(row["country_index"] != frozen["countries"][tag]["country_index"] for tag, row in controls.items())):
            raise RuntimeError("terminal country/controller identity changed")
        live_clock = self.call("native_clock_v1", "status")["state"]
        if live_clock.get("paused") is not True or live_clock.get("remaining_hours") != 0:
            raise RuntimeError("finalization requires a settled paused clock")
        result = self.final_observations(previous_effects=effects, terminal_save=terminal_save)
        return self._write_result(result)

    def resume_interrupted(self, *, peace_resolution=None):
        """Reconcile a settled interrupted turn, then spend only its clock remainder.

        Existing orders and AI changes are never dispatched again. A rejected or
        unknown reconciliation leaves the clock untouched and requires inspection.
        """
        result_path = self.output / "result.json"
        old_bytes = result_path.read_bytes() if result_path.is_file() else None
        result = json.loads(old_bytes) if old_bytes is not None else None
        if result and result.get("status") == "completed":
            return result
        recovered = self.recover_finalization()
        if recovered is not None:
            return recovered
        if result is None:
            raise RuntimeError("turn lacks a settled terminal clock or an interrupted result; no automatic replay")
        plan_bytes = (self.output / "plan.json").read_bytes()
        if json.loads(plan_bytes) != self.plan:
            raise RuntimeError("resume plan differs from the sealed plan")
        if result.get("schema") != SCHEMA or result.get("status") != "interrupted":
            raise RuntimeError("resume needs an interrupted native turn result")
        facts = [json.loads(line) for line in (self.output / "audience_facts.jsonl").read_text(encoding="utf-8").splitlines()]
        sessions = [row for row in facts if row["event"] == "session"]
        frozen = [row for row in facts if row["event"] == "frozen_initial"]
        if len(sessions) != 1 or len(frozen) != 1:
            raise RuntimeError("resume needs one original session and frozen initial state")
        session, frozen = sessions[0], frozen[0]
        for key in ("run_id", "pid", "creation_time"):
            if session.get(key) != result.get(key):
                raise RuntimeError("result and original session identity differ")
        if self.game.pid != session["pid"] or self.game.creation_time != session["creation_time"]:
            raise RuntimeError("resume process identity differs from the original session")
        self.run_id = session["run_id"]
        self.events = facts.copy()
        intents, receipts, last_sequence = {}, {}, 0
        for row in facts:
            if row["event"] == "stopped" and row.get("unknown_outcome"):
                raise RuntimeError("unknown native outcome requires manual reconciliation")
            if row["event"] not in {"intent", "receipt"}:
                continue
            request_id = row.get("request_id", "")
            match = re.fullmatch(re.escape(self.run_id) + r"\.(\d+)\.[A-Za-z0-9_-]+", request_id)
            if not match:
                raise RuntimeError("journal request belongs to another run")
            sequence = int(match[1])
            if row["event"] == "intent":
                if request_id in intents or sequence <= last_sequence:
                    raise RuntimeError("journal request sequence is not strictly increasing")
                intents[request_id] = row
                last_sequence = sequence
            else:
                if request_id not in intents or request_id in receipts or row["operation"] != intents[request_id]["operation"]:
                    raise RuntimeError("journal has an unmatched or duplicate receipt")
                receipts[request_id] = row
        self.sequence = last_sequence
        mutations = [row for row in intents.values() if row.get("mutation")]
        for intent in mutations:
            receipt = receipts.get(intent["request_id"])
            if not receipt or not isinstance(receipt.get("result"), dict) or receipt["result"].get("ok") is False:
                raise RuntimeError("missing or rejected mutation receipt; no automatic replay")
            # NativeGame retains a second, durable transport journal when used.
            request_path = self.output / "requests" / (intent["request_id"] + ".json")
            if request_path.exists():
                transport = json.loads(request_path.read_text(encoding="utf-8"))
                if transport.get("status") != "received" or not transport.get("receipt", {}).get("ok"):
                    raise RuntimeError("unknown transport mutation outcome requires reconciliation")
        expected_orders = []
        for country in self.plan["countries"]:
            for action in country["actions"]:
                commands = action_commands(country["tag"], action, trade_adapter=self.trade, production_adapter=self.production)
                orders = [row for row in mutations if (row["operation"], row["payload"]) in commands]
                effects = [row for row in facts if row["event"] == "action_effect"
                           and row.get("country") == country["tag"] and row.get("action") == action]
                # Mirror the execution path: movement orders legitimately wait past the
                # effect poll and are journaled unverified; only their posted receipt is required.
                observed_effect = len(effects) == 1 and (effects[0].get("submission_verified") if action["kind"] in {diplomacy_actions.SEND, *BILATERAL_SENDS}
                                   else True if action["kind"] in MOVEMENT_KINDS else effects[0].get("effect_verified"))
                if (len(orders) != len(commands) or len(effects) != 1 or not effects[0].get("queue_acknowledged")
                        or not observed_effect):
                    raise RuntimeError("every sealed action needs one successful order and effect receipt")
                if len({(row["operation"],row["payload"]) for row in orders}) != len(commands):
                    raise RuntimeError("duplicate group member order in original journal")
                for order in orders:
                    receipt = receipts[order["request_id"]]["result"]
                    if (not justification.receipt_ready(receipt,action,posted=True,kind=action["kind"]) if action["kind"]in justification.FIELDS else not DIPLOMATIC_RELATION_ACTIONS[action["kind"]].receipt_ready(receipt,action,posted=True) if action["kind"] in DIPLOMATIC_RELATION_ACTIONS else not receipt.get("queue_accepted") or not receipt.get("posted")):
                        raise RuntimeError("original order queue acknowledgement is missing")
                    expected_orders.append(order["request_id"])
        tags = {country["tag"] for country in self.plan["countries"]}
        effect_saves = {purpose: [row[purpose]["save"] for row in facts
                         if row.get("event") == "action_effect" and row.get("effect_verified") is True and purpose in row]
                        for purpose in MANAGEMENT_EFFECT_SAVES}
        for intent in mutations:
            words = intent["payload"].split()
            known_control = (intent["operation"] == "native_control_v1" and
                             ((len(words) == 3 and words[0] == "tag" and set(words[1:]) <= tags)
                              or (len(words) == 4 and words[0] == "ai" and words[1] in tags and words[2:] == ["1", "0"])))
            known_step = (intent["operation"] == "native_clock_v1" and len(words) == 2
                          and words[0] == "step" and words[1].isdigit() and 1 <= int(words[1]) <= 6)
            saved_receipt = receipts[intent['request_id']]['result']
            purpose = intent['request_id'].rsplit('.', 1)[-1]
            if intent["operation"] == "native_clock_v1" and words == ["pause", "0", "1"] and purpose == "hold_peace":
                index = facts.index(intent)
                evidence = facts[index-1] if index else {}
                known_step = evidence.get("event") == "peace_running_observation" and (
                    saved_receipt.get("already_desired") is True or
                    saved_receipt.get("posted") is True and saved_receipt.get("queue_accepted") is True
                    and saved_receipt.get("before", {}).get("remaining_hours") == evidence["clock"]["remaining_hours"])
            if intent["operation"] == "native_clock_v1" and words == ["pause", "1", "0"] and purpose == "resume_armed":
                prior = [row for row in facts[:facts.index(intent)] if row["event"] == "resume_reconciled"]
                armed = prior[-1].get("armed_chunk") if prior else None
                known_step = (armed is not None and saved_receipt.get("posted") is True
                              and saved_receipt.get("queue_accepted") is True
                              and saved_receipt.get("before", {}).get("remaining_hours") == armed["remaining"])
            prefixes = ('iron_template_',) if purpose == 'template_inventory_save' else (
                ('iron_supply_inventory_', 'iron_home_inventory_', 'iron_air_inventory_') if purpose == 'inventory_save' else
                (change_review.SAVE_PREFIX,) if purpose == change_review.SAVE_PURPOSE and self.change_conditions else ())
            if purpose in effect_saves and len(words) == 2:
                witnessed = [row for row in effect_saves[purpose] if row["basename"] == words[1]
                             and row["handler_ack"] == saved_receipt and row.get("file_verified") is True]
                if len(witnessed) == 1:
                    prefixes = (f"iron_{MANAGEMENT_EFFECT_SAVES[purpose].MODULE}_",)
            known_inventory_save = (intent['operation'] == 'native_control_v1' and len(words) == 2
                and words[0] == 'save' and any(words[1].startswith(prefix + self.run_id + '_') for prefix in prefixes)
                and saved_receipt.get('kind') == 'native_save_ack' and saved_receipt.get('basename') == words[1])
            if intent["request_id"] not in expected_orders and not known_control and not known_step and not known_inventory_save:
                raise RuntimeError("unexpected mutation in the original turn journal")
        interruptions = [row for row in facts if row["event"] == "clock_interrupted"]
        interruption = result.get("clock_interruption", {})
        if not interruptions or any(interruptions[-1].get(key) != value for key, value in interruption.items()):
            raise RuntimeError("interrupted result and latest clock receipt differ")
        self.initial = self.current = frozen["initial_country"]
        if self.initial not in tags or result.get("controller") != self.initial:
            raise RuntimeError("interrupted controller was not the original controller")
        original_start = frozen["countries"][self.initial]["date_raw"]
        expected_date = result["date_raw"]
        elapsed = expected_date - original_start
        if (not 0 <= elapsed <= self.plan["step_hours"]
                or interruption.get("requested_hours") != self.plan["step_hours"]
                or interruption.get("observed_hour_delta") != elapsed
                or interruption.get("remaining_budget_hours") != self.plan["step_hours"] - elapsed
                or interruption.get("state", {}).get("date_raw") != expected_date):
            raise RuntimeError("interrupted clock budget does not match the original frozen date")
        peace_interruption = None
        if peace_resolution is not None:
            settled = {**peace_resolution["conference"], "completed": False}
            prior = [row for row in interruptions if row.get("reason") == "peace_conference"
                     and row.get("state", {}).get("date_raw") == expected_date
                     and (row.get("details") or {}).get("peace_conference") == settled]
            if (not prior or peace_resolution["date_raw"] != expected_date or self.peace_observer is None
                    or interruption.get("reason") not in {"peace_conference", "public_state_changed"}
                    or interruption.get("reason") == "public_state_changed"
                    and not (interruption.get("details") or {}).get("war_changed")):
                raise RuntimeError("Peace resume has no matching interrupted conference")
            peace_interruption = prior[-1]
            if interruption.get("reason") == "public_state_changed":
                before = [row["public_wars"] for row in facts[:facts.index(peace_interruption)]
                          if row["event"] == "trajectory_observation" and "public_wars" in row]
                pair_set = lambda rows: {tuple(sorted((r["first"], r["second"]))) for r in rows}
                current_pairs = pair_set(interruption["details"].get("public_wars", []))
                if (not before or not current_pairs <= pair_set(before[-1])
                        or not pair_set(before[-1]) - current_pairs <= {tuple(p) for p in peace_resolution["war_pairs"]}):
                    raise RuntimeError("Only the completed conference's war changes can be absorbed at peace resume")
        self.date_raw = expected_date
        self.change_samples = [row for row in facts if row["event"] == change_review.SAMPLE_EVENT]
        if self.change_samples:
            self.change_reports = self.settled_change_reports()
        self.first_arrivals = result.get("first_arrivals", {}).copy()
        for row in facts:
            if row["event"] == "first_arrival":
                arrival = {"date_raw": row["date_raw"], "observed": row["observed"]}
                if self.first_arrivals.get(row["action_id"], arrival) != arrival:
                    raise RuntimeError("first arrival history differs from interrupted result")
                self.first_arrivals[row["action_id"]] = arrival
            if row["event"] == "trajectory_observation" and "public_wars" in row:
                self.boundary_wars = {tuple(sorted((war["first"], war["second"]))) for war in row["public_wars"]}
        self.main_status = self.call("main_status")
        controls = {tag: self.country(tag, ai_off=True) for tag in tags}
        initial_index = frozen["countries"][self.initial]["country_index"]
        if any(state["played_index"] != initial_index or state["country_index"] != frozen["countries"][tag]["country_index"]
               for tag, state in controls.items()):
            raise RuntimeError("resume controller or country identity differs from the original state")
        clock = self.call("native_clock_v1", "status")["state"]
        armed = None
        if clock.get("paused") is not True:
            raise RuntimeError("resume requires a paused clock")
        remaining = clock.get("remaining_hours")
        if remaining != 0:
            # A modal can leave the original timer armed. Continue using that
            # timer only if this exact, partly spent chunk is still identified.
            steps = [row for row in mutations if row["operation"] == "native_clock_v1" and row["payload"].startswith("step ")]
            chunks = [row for row in facts if row["event"] == "clock_chunk"]
            chunk_start = original_start + sum(row["observed_hour_delta"] for row in chunks)
            count = int(steps[-1]["payload"].split()[1]) if steps else 0
            held = peace_interruption or interruption
            if (held.get("reason") != "peace_conference" or self.peace_observer is None
                    or (held.get("clock") or {}).get("remaining_hours") != remaining
                    or type(remaining) is not int or not 0 < remaining <= count
                    or len(steps) != len(chunks) + 1 or chunk_start + count - expected_date != remaining
                    or chunk_start + count > original_start + self.plan["step_hours"]):
                raise RuntimeError("resume needs a settled clock or the exact unresolved peace chunk")
            armed = {"start": chunk_start, "hours": count, "remaining": remaining,
                     "step_request_id": steps[-1]["request_id"]}
        if self.peace_observer is not None and self.peace_observer(self, controls[self.initial]):
            self.event("resume_blocked", reason="peace_conference", durable=True)
            return result
        if self.event_provider is not None:
            pending = self.event_provider(self, controls)
        elif self.main_status.get("synthetic") is False:
            from native_events import read_pending
            pending = read_pending(self.game, self.main_status, controls)
        else:
            raise RuntimeError("resume needs a fresh pending-event observation")
        self.event("resume_pending_observation", observation=pending)
        if not isinstance(pending.get("pending"), list):
            raise RuntimeError("pending events are unknown; no automatic resume")
        if pending["pending"] or pending.get("resolved_windows"):
            self.event("resume_blocked", reason="pending_decision", durable=True)
            return result
        archive_index = 1
        while (self.output / f"result.interrupted.{archive_index:04d}.json").exists():
            archive_index += 1
        archive = self.output / f"result.interrupted.{archive_index:04d}.json"
        with archive.open("xb") as stream:
            stream.write(old_bytes); stream.flush(); os.fsync(stream.fileno())
        self.event("resume_reconciled", durable=True, original_run_id=self.run_id,
                   original_start_date_raw=original_start, resume_date_raw=expected_date,
                   remaining_budget_hours=self.plan["step_hours"] - elapsed,
                   plan_sha256=hashlib.sha256(plan_bytes).hexdigest(), successful_order_request_ids=expected_orders,
                   previous_result=archive.name, previous_result_sha256=hashlib.sha256(old_bytes).hexdigest(),
                   clock=clock, controls=controls, pending=pending,
                   **({"armed_chunk": armed} if armed is not None else {}),
                   **({"peace_resolution": peace_resolution} if peace_resolution is not None else {}),
                   first_arrivals=self.first_arrivals, public_wars=sorted(self.boundary_wars) if self.boundary_wars is not None else None)
        self.resuming = True
        try:
            if self.advance(start=original_start, armed_chunk=(armed["start"], armed["hours"]) if armed else None,
                            peace_resolution=peace_resolution):
                result = self.final_observations()
            else:
                result = {"schema": SCHEMA, "run_id": self.run_id, "status": "interrupted",
                          "pid": self.game.pid, "creation_time": self.game.creation_time,
                          "date_raw": self.date_raw, "controller": self.current,
                          "clock_interruption": self.clock_interruption, "first_arrivals": self.first_arrivals,
                          "reconcile_required": True}
        except Exception as error:
            self.event("stopped", error=str(error), unknown_outcome=isinstance(error, NativeRpcError) and error.outcome == "unknown",
                       reconcile_required=True, controller=self.current, initial_controller=self.initial, durable=True)
            raise
        return self._write_result(result)

    def run(self):
        # Existing output may contain a pending native order. Never assign it new IDs.
        self.output.mkdir(parents=True, exist_ok=False)
        (self.output / "plan.json").write_text(json.dumps(self.plan, ensure_ascii=False, indent=2), encoding="utf-8")
        self.event("session", run_id=self.run_id, pid=self.game.pid, creation_time=self.game.creation_time)
        try:
            self.main_status = self.call("main_status")
            self.preflight(); self.execute_actions()
            if self.advance():
                result = self.final_observations()
            else:
                result = {"schema": SCHEMA, "run_id": self.run_id, "status": "interrupted",
                          "pid": self.game.pid, "creation_time": self.game.creation_time,
                          "date_raw": self.date_raw, "controller": self.current,
                          "clock_interruption": self.clock_interruption, "first_arrivals": self.first_arrivals,
                          "reconcile_required": True}
        except Exception as error:
            unknown = isinstance(error, NativeRpcError) and error.outcome == "unknown"
            self.event("stopped", error=str(error), unknown_outcome=unknown,
                       reconcile_required=True, controller=self.current, initial_controller=self.initial)
            # No automatic recovery orders, controller switches, or unpause after failure.
            raise
        return self._write_result(result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--pid", type=int)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--save-dir", type=Path)
    parser.add_argument("--timeout", type=float, default=900)
    parser.add_argument("--execute", action="store_true", help="dispatch the validated plan; otherwise validate schema only")
    parser.add_argument("--resume-clock", action="store_true", help="reconcile an existing interrupted turn and advance only its remaining clock budget")
    args = parser.parse_args()
    plan = validate_plan(json.loads(args.plan.read_text(encoding="utf-8")))
    if not args.execute:
        print(json.dumps({"valid": True, "schema": SCHEMA, "countries": len(plan["countries"]), "actions": sum(len(c["actions"]) for c in plan["countries"]), "executed": False})); return
    if not args.pid or args.timeout <= 0: parser.error("execution requires positive --pid and --timeout")
    if args.output.exists() and not args.resume_clock: parser.error("output exists; use --resume-clock only after reconciling its journal")
    if args.resume_clock and not args.output.exists(): parser.error("--resume-clock requires an existing interrupted turn")
    game = NativeGame(args.pid, args.output / "requests")
    runner = NativeTurn(game, plan, args.output, save_dir=args.save_dir, timeout=args.timeout)
    result = runner.resume_interrupted() if args.resume_clock else runner.run()
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
