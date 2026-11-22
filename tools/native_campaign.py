"""Run existing isolated diplomacy and sealed decisions through the native game API."""
from __future__ import annotations

import argparse
import copy
from datetime import datetime, timezone
import getpass
import hashlib
import json
import os
from pathlib import Path
import threading
import time
import uuid

from campaign import (ROOT, apply_model_switch, build_index, build_switch_record, config_digest,
                      effective_resumed_config, key_envs, load_config, load_model_environment, model_slot_fingerprints, model_usage,
                      name_ok, remember_commitments, switch_fingerprint_list, turn_show_config,
                      validate_switch_spec)
from episode import export_episode, generate_commentary
from m0_probe import write_json
from model_client import complete
from model_trial import (decide, digest, own_history, NATIVE_BRIEF_V3, NATIVE_BRIEF_V4,
                         native_projection_schedule, native_projection_version, NATIVE_BRIEF_V5,
                         NATIVE_BRIEF_V6)
from native_capture import capture, static_context, read_world, read_campaign_world
from native_game import NativeGame
from native_observation import build_observation, to_native_plan
from native_turn import NativeTurn, MOVEMENT_KINDS, action_arrival
from native_pacing import select_step_hours
import player_change_review as change_review
import private_review_clock as private_clock
from show_context import select_show_step, war_capture_kwargs, apply_war_stage, turn_show_context, deal_show, with_show_events
from story_channels import build_public_events, compress_own_memory, settle_commitments
from performance import post_seal
from native_campaign_ending import validate_ending, evaluate_ending


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def now():
    return datetime.now(timezone.utc).isoformat()


def load_capture(path, context):
    return {"snapshots": read(path / "snapshots.json"), "state": read(path / "world.json"),
            "observations": read(path / "observations.json"),
            "manifest": read(path / "capture.json"), "map_context": context}


def compact_history(trial, turn, tags):
    """Reuse the existing privacy validator; persist only the two recent own turns."""
    histories = {tag: own_history(trial, turn, tag) for tag in tags}
    for rows in histories.values():
        if rows:
            rows[-1]["public_events"] = turn.get("public_events", rows[-1].get("public_events", []))
    return histories


def operation_review(directory, index, date_raw, public_events, show):
    """Frozen review choice from elapsed game time and verified major public facts."""
    window = show.get("operation_window_hours")
    if window is None:
        return None
    if type(window) is not int or not 1 <= window <= 720:
        raise ValueError("operation_window_hours must be an integer 1..720")
    previous = []
    for turn in range(1, index):
        path = directory / "trials" / f"turn_{turn:03d}" / "review_selection.json"
        row = read(path)
        if row["review_mode"] == "strategic":
            previous.append(row)
    anchor = previous[-1] if previous else None
    major = [row["id"] for row in public_events
             if row.get("source", {}).get("kind") == "native_world_diff"
             and (row.get("kind") in {"war_started", "war_ended", "controller_changed"}
                  or row.get("critical") is True or row.get("decision_required") is True)]
    strategic = anchor is None or date_raw - anchor["date_raw"] >= window or bool(major)
    return {"schema": "iron.operation-review.v1", "review_mode": "strategic" if strategic else "tactical",
            "operation_window_hours": window, "turn_id": index, "date_raw": date_raw,
            "operation_anchor_turn": index if strategic else anchor["turn_id"],
            "reason": "opening" if anchor is None else "verified_major_event" if major else "window_elapsed" if strategic else "within_operation_window",
            "major_event_ids": major}


def apply_operation_review(show, directory, review, tags):
    show.update({key: review[key] for key in ("review_mode", "operation_window_hours", "operation_anchor_turn")})
    if review["review_mode"] == "tactical":
        anchor = directory / "trials" / f"turn_{review['operation_anchor_turn']:03d}" / "private_intents"
        show["operation_anchors"] = {tag: {"turn_id": review["operation_anchor_turn"],
                                         "intent": read(anchor / (tag + ".json")),
                                         "decision": read(anchor.parent / "private_decisions" / (tag + ".json"))}
                                     for tag in tags}
    return show


def require_no_pending_choice(world):
    if world.get("pending_events", {}).get("pending") or world.get("pending_events", {}).get("resolved_windows"):
        raise RuntimeError("registered pending event needs a qualified normal choice; stop before model calls and game orders")


def event_text_provider():
    from types import SimpleNamespace
    from hoi4_live.config import load
    from hoi4_live.gamedata import scriptdb
    from native_event_review import installed_text_provider
    cfg = load()
    return installed_text_provider(cfg.game_dir, scriptdb.mods_for(SimpleNamespace(cfg=cfg)), 'simp_chinese')


def event_own_context(trial, tag):
    result = {}
    for name, folder in (('intent', 'private_intents'), ('decision', 'private_decisions')):
        path = Path(trial) / folder / (tag + '.json')
        if path.exists():
            value = read(path)
            result[name] = {key: copy.deepcopy(value[key]) for key in
                            ('country', 'goal', 'plan', 'reason', 'review_after_hours', 'wait_condition') if key in value}
            if name == 'decision':
                from native_proposals import PLAYER_PROPOSAL_FIELDS
                simple = {'unit_id', 'source', 'target', 'recipient', 'wing_id', 'mission_type', 'mission_bit', 'target_regions'}
                result[name]['requested_actions'] = [
                    {'type': action['type'], 'targets': {key: copy.deepcopy(item) for key, item in action.get('args', {}).items()
                        if key in PLAYER_PROPOSAL_FIELDS.get(action['type'], simple)}}
                    for action in value.get('actions', [])]
    from native_campaign_events import confirmed_event_choices
    choices = confirmed_event_choices(Path(trial) / 'native_event_reviews', tag)
    if choices:
        result['own_event_choices'] = choices
    return result


def capture_after_event(game, tags, directory, name, index, context, config, *,
                        matching_save, previous, capture_management):
    # The same enabled domains as the ordinary before/after captures; no new
    # capability is implied by choosing an event.
    flags = ('native_country_management', 'native_country_systems', 'native_construction',
             'native_decisions', 'native_progression', 'native_construction_enqueue',
             'native_research_replace', 'native_army_organization', 'native_army_reassignment',
             'native_army_hierarchy', 'native_army_lifecycle', 'native_army_tree',
             'native_army_commanders', 'native_army_tree_extension', 'native_army_plan_execution',
             'native_army_plan_lifecycle', 'native_army_offensive', 'native_army_plan_management',
             'native_army_plan_chain_assignment', 'native_recruitment', 'native_logistics_construction',
             'native_division_templates', 'native_division_template_edit', 'native_division_template_in_use',
             'native_air_operations', 'native_air_transfer', 'native_navy_home', 'native_supply_motorization',
             'native_air_lifecycle', 'native_navy_operations', 'native_diplomacy_requests',
             'native_diplomacy_send', 'native_diplomacy_reply', 'native_military_access_revoke',
             'native_justification', 'native_production_lifecycle', 'native_production_extended',
             'native_production_active_naval', 'native_resource_trade', 'native_resource_trade_lifecycle',
             'native_resource_trade_all_resources', 'native_advisors')
    kwargs = {flag: True for flag in flags if config.get(flag)}
    if capture_management:
        kwargs.update(enable_management_actions=True, management_proposals=config.get('management_proposals'))
    if 'native_information_queries' in config:
        kwargs['native_information_queries'] = config['native_information_queries']
    return capture(game, tags, directory, name, index, map_context=context,
                   observer_tags=config.get('observer_countries', ()), matching_save_path=matching_save,
                   **war_capture_kwargs(config, save_path=matching_save),
                   previous_observations=previous, native_army_orders=config.get('native_army_orders', False),
                   native_army_groups=config.get('native_army_groups', False), **kwargs)


def resolve_campaign_events(game, config, tags, trial, phase, *, text_provider):
    from native_campaign_events import process_pending
    directory = Path(trial) / 'native_event_reviews' / phase
    return process_pending(game, tags, directory, config, complete, text_provider=text_provider,
                           own_context=lambda tag: event_own_context(trial, tag))


def resume_event_turn(game, runner, native, config, tags, trial, *, text_provider):
    """Only known event interruptions; the existing runner owns clock reconciliation."""
    while native.get('status') != 'completed' and config.get('native_event_review'):
        interruption = native.get('clock_interruption', {})
        details = interruption.get('details') or {}
        if not (interruption.get('reason') == 'pending_decision'
                or details.get('pending') or details.get('resolved_windows')):
            break
        result = resolve_campaign_events(game, config, tags, trial,
            'clock_' + str(native['date_raw']), text_provider=text_provider)
        if result['date_raw'] != native['date_raw']:
            raise ValueError('event handling changed the interrupted clock date')
        native = runner.resume_interrupted()
    return native


def scenario_control(scenario, world):
    return {province: world["provinces"].get(province, {}).get("controller")
            for province in scenario["opening_control"]}


def check_scenario_opening(scenario, capture, date):
    world = capture["state"]
    wars = [{row["first"], row["second"]} for row in world.get("public_wars", [])]
    if (date != scenario["start_date"] or set(scenario["war"]) not in wars
            or scenario_control(scenario, world) != scenario["opening_control"]):
        raise ValueError("The loaded save does not match the scenario opening date, war and province controllers")


def apply_campaign_switch(manifest, spec, *, reason, source):
    """Record or reuse an auditable resume-time provider switch; returns the effective config and the active record."""
    frozen = manifest["config"]
    recorded = manifest.setdefault("model_switches", [])
    config = frozen
    for previous in recorded:
        config = apply_model_switch(config, previous["spec"])
    spec = validate_switch_spec(spec)
    if recorded:
        last = recorded[-1]
        if last.get("spec") == spec and switch_fingerprint_list(model_slot_fingerprints(config)) == last.get("to_fingerprints"):
            return config, last
    base = recorded[-1] if recorded else None
    reference = config
    candidate = build_switch_record(reference, spec, reason=reason, source=source)
    if base is not None and candidate["from"] != base["to"]:
        raise ValueError("recorded model switches do not chain from the frozen configuration")
    pending = [entry["index"] for entry in manifest["turns"] if entry.get("status") != "completed"]
    if pending:
        candidate["first_affected_turn"] = min(pending)
    elif manifest["turns"]:
        candidate["first_affected_turn"] = frozen["turn_limit"] + 1
    else:
        # Interrupted before the first turn entry was written; the upcoming
        # first turn is the one this switch covers.
        candidate["first_affected_turn"] = 1
    candidate["applied_at"] = now()
    recorded.append(candidate)
    return apply_model_switch(config, spec), candidate


def decision_model_switch(manifest, index):
    """Derive cast snapshots from frozen config/specs, including legacy switch ledgers."""
    config, selected, history = manifest["config"], None, []
    for record in manifest.get("model_switches", []):
        applied = apply_model_switch(config, record["spec"])
        if record["from"] != model_slot_fingerprints(config) or record["to"] != model_slot_fingerprints(applied):
            raise ValueError("Model switch history does not match the frozen configuration")
        if record.get("first_affected_turn", manifest["config"]["turn_limit"] + 1) <= index:
            selected = dict(record)
            before, after = config.get("show", {}), applied.get("show", {})
            if "public_cast" in before or "public_cast" in after:
                selected["public_cast_transition"] = {"from": before.get("public_cast"), "to": after.get("public_cast")}
            if "referee_model" not in record["from"]:
                # Shows without an explicit referee slot derive it from the base model;
                # the frozen fingerprints cannot carry it, so derive the from-era settings.
                from showrunner import model_settings, referee_model
                selected["referee_from_settings"] = model_settings(referee_model(config["model"], config.get("show", {})))
            history.append(selected)
        config = applied
    return {**selected, "history": history} if selected else None


def adapt_actions(native, execution, requests):
    """Bind original sealed actions to the effects of this exact native segment."""
    facts = [json.loads(line) for line in (execution / "audience_facts.jsonl").read_text(encoding="utf-8").splitlines()]
    effects = {(row["country"], row["action"]["id"]): row for row in facts if row["event"] == "action_effect"}
    actions = []
    for tag, request in requests.items():
        for action in request["actions"]:
            effect = effects[(tag, action["id"])]
            verified = effect["effect_verified"]
            pending = action["type"] in MOVEMENT_KINDS and not action_arrival(
                {'kind': action['type'], **action['args']}, effect['observed'])
            actions.append({"country": tag, "action": action, "status": "applied" if verified else "unknown",
                            "effect_status": "ordered" if verified and pending else "full" if verified else "unknown",
                            "ended_at": effect["utc"],
                            "verification": {"verified": verified, "checks": {"native_effect_observed": verified},
                                             "observations": effect["observed"]}})
            if action["type"] == "army.stop_selected":
                from private_review_clock import attach_stop_evidence
                final = next(r for r in native["effects"] if (r["country"], r["action_id"]) == (tag, action["id"]))
                attach_stop_evidence(actions[-1], effect, final, native.get("opening_effects_date_raw", native["date_raw"]))
    import native_diplomacy_actions as diplomacy_actions
    for entry in actions:
        if entry['action']['type']==diplomacy_actions.SEND:
            source=effects[(entry['country'],entry['action']['id'])]
            entry.update(status='submitted' if source.get('submission_verified') else 'unknown',effect_status='unknown',
                submission_verified=source.get('submission_verified',False),submission_scope='this_module_local_queue_evidence',
                delivery_status='unknown',recipient_decision='unknown',access_effect_verified=False)
    import native_air_navy_actions as sea_air
    for entry in actions:
        if entry['action']['type']in sea_air.FIELDS:
            source=effects[(entry['country'],entry['action']['id'])]
            entry.update(native_receipt=copy.deepcopy(source['sea_air_post_receipt']),
                affected_resources=[list(x)for x in sea_air.resources(entry['action']['type'],entry['action']['args'])],
                effect_scope='selected_policy_or_registered_wing_lifecycle',
                cost_status='unknown',arrival_status='unknown',support_status='unknown',
                stock_save_verified=source.get('stock_save_verified',False),
                inventory_verification=copy.deepcopy(source.get('air_inventory_save')))
            if entry['action']['type']==sea_air.SUPPLY:
                entry.update(effect_scope='own_hub_setting_not_actual_supply_gain',supply_save_verification=copy.deepcopy(source.get('supply_save_verification')),supply_save_verified=source.get('supply_save_verified',False),actual_setting_verified=source.get('effect_verified',False),actual_supply_effect=None,cost=None,vehicles_in_use=None)
            if entry['action']['type']==sea_air.HOME:
                entry.update(effect_scope='fleet_home_setting_not_relocation',home_save_verification=copy.deepcopy(source.get('home_save_verification')),home_save_verified=source.get('home_save_verified',False))
            if entry['action']['type']==sea_air.TRANSFER:
                final=next(e for e in native['effects']if e['country']==entry['country']and e['action_id']==entry['action']['id'])
                entry.update(effect_scope='ground_base_transfer_order',transfer_order_verified=source.get('effect_verified',False),arrival_status=final.get('arrival_status','unknown'),arrival_verified=final.get('arrival_verified',False))
    import native_division_template_actions as templates
    import native_recruitment_actions as recruitment
    import native_logistics_construction_actions as logistics
    import native_division_template_edit_actions as template_edit
    for entry in actions:
        if entry['action']['type'] in {**templates.FIELDS,**template_edit.FIELDS}:
            source=effects[(entry['country'],entry['action']['id'])]
            if entry['action']['type'] in template_edit.FIELDS:entry['updated_template_handle']=source.get('updated_template_handle')
            entry.update(native_receipt=copy.deepcopy(source['template_post_receipt']),
                template_impact=copy.deepcopy(source['template_impact']),
                created_template_handle=source.get('created_template_handle'),
                template_inventory_verification=copy.deepcopy(source['template_save_evidence']),
                effect_scope='same_date_complete_template_save_exact_q15',
                affected_resources=[list(r) for r in templates.resources(entry['action']['type'],entry['action']['args'])])
    for entry in actions:
        if entry['action']['type'] in template_edit.in_use.FIELDS:
            source=effects[(entry['country'],entry['action']['id'])]
            entry.update(resource_effects_verified=source['resource_effects_verified'],actual_allocation_changed=source['actual_allocation_changed'],equipment_ledger=copy.deepcopy(source['equipment_ledger']),manpower_ledger=copy.deepcopy(source['manpower_ledger']))
    for entry in actions:
        if entry['action']['type'] in recruitment.FIELDS:
            source=effects[(entry['country'],entry['action']['id'])]
            entry.update(native_receipt=copy.deepcopy(source['recruitment_post_receipt']),
                recruitment_impact=copy.deepcopy(source['recruitment_impact']),
                created_recruitment=copy.deepcopy(source['created_recruitment']),
                recruitment_inventory_verification=copy.deepcopy(source['recruitment_save_evidence']),
                equipment_conservation_verified=source['equipment_conservation_verified'],
                free_manpower_total=None,free_manpower_status='unknown',
                effect_scope='same_hour_recruitment_actual_queue_or_generated_divisions',
                affected_resources=[list(r) for r in recruitment.resources(entry['action']['type'],entry['action']['args'])])
    for entry in actions:
        if entry['action']['type'] in logistics.FIELDS:
            source=effects[(entry['country'],entry['action']['id'])]
            entry.update(native_receipt=copy.deepcopy(source['logistics_post_receipt']),
                logistics_impact=copy.deepcopy(source['logistics_impact']),created_logistics=copy.deepcopy(source['created_logistics']),
                logistics_inventory_verification=copy.deepcopy(source['logistics_save_evidence']),
                cost=None,refund=None,completed=False,effect_scope='same_hour_queue_not_completed_construction',
                affected_resources=[list(r)for r in logistics.resources(entry['action']['type'],entry['action']['args'])])
            final = next((row for row in native.get('effects', [])
                          if row.get('country') == entry['country'] and row.get('action_id') == entry['action']['id']), {})
            if 'logistics_terminal' in final:
                terminal = copy.deepcopy(final['logistics_terminal'])
                entry.update(logistics_terminal=terminal, construction_status=terminal['status'],
                             completed=terminal['completed'],
                             effect_scope='queue_and_verified_final_saved_building_level')
    return actions


def adapt_result(native, execution, trial, observed, after):
    """Preserve sealed requests verbatim while attaching native effect evidence."""
    requests = {tag: read(trial / "requests" / (tag + ".json")) for tag in observed}
    actions = adapt_actions(native, execution, requests)
    first = next(iter(observed.values()))
    final_date = after["snapshots"][first["country"]]["date"]
    return {"execution_backend": "native", "status": "completed_native_turn", "countries": list(observed),
            "match_id": first["match_id"], "turn_id": first["turn_id"], "requests": requests,
            "before_save": {"parsed_date": first["date"]},
            "final_save": {"name": native["save"]["basename"], "path": native["save"].get("path"),
                           "parsed_date": final_date, "sha256": native["save"].get("sha256"),
                           "file_verified": native["save"]["file_verified"]},
            "elapsed_game_hours": native["step_hours"], "actions": actions,
            "native_execution": str(execution), "native_result": native,
            "native_after": after["observations"],
            "military_report": military_report(after["observations"])}


def military_report(observations):
    """Viewer-only factual battle recap; never fed back as public diplomacy."""
    countries = {}
    for tag, own in observations.items():
        army = own.get("army", {})
        units = own.get("divisions", [])
        countries[tag] = {
            "date": own.get("date"), "date_raw": own.get("date_raw"),
            "availability": army.get("military_availability", "unknown"),
            "active_battles": army.get("active_battles"),
            "units_in_or_just_out_of_battle": [unit for unit in units if unit.get("battle_ids") or unit.get("battle_ended_since_previous")],
            "source": army.get("military_source"),
            "metric_units": army.get("metric_units")}
    return {"visibility": "audience_only", "countries": countries,
            "interpretation": "位置不变可能仍在交战；战斗结束不代表胜利或失败；原始数值不视作百分比。"}


def verify_decisions(trial, observed):
    result = read(trial / "decision_result.json")
    requests = {tag: read(trial / "requests" / (tag + ".json")) for tag in observed}
    reviews = {row["country"]: row for row in result["referee"]["reviews"]}
    if result["status"] != "approved" or set(reviews) != set(observed):
        raise ValueError("all countries need their sealed referee approval")
    for tag, request in requests.items():
        original = read(trial / "private_decisions" / (tag + ".json"))
        if request != original or digest(request) != reviews[tag]["request_sha256"] or not reviews[tag]["approved"]:
            raise ValueError("sealed decision changed after the referee reviewed it")
    return requests


def campaign_proposal_handler(game, capture, trial, turn_index, tags):
    """Temporarily select the proposing country, build once, then restore control."""
    from native_observation import merge_proposal_candidates
    from native_proposals import build_player_proposals, rebuild_proposed_observation, reconcile_saved_build_rejection

    lock = threading.Lock()
    original = capture["manifest"].get("restored_country")
    control_session = uuid.uuid4().hex[:8]
    if original not in tags:
        raise ValueError("proposal build needs the captured original player country")

    def check_current(tag, date_raw, stage):
        state = game.country_status(tag, request_id=f"proposal.t{turn_index:03d}.{tag}.{control_session}.{stage}")['state']
        if (state.get("country", state.get("tag")) != tag or state.get("country_index") != state.get("played_index")
                or state.get("paused") is not True or state.get("date_raw") != date_raw):
            raise RuntimeError("proposal build requires current control at the same paused native date")
        return state

    def handle(directory, tag, targets, base_observed):
        if tag not in tags:
            raise ValueError("proposal country is outside the selected campaign")
        checkpoint = Path(directory) / "native_proposals" / "base" / (tag + ".json")
        if checkpoint.exists() and read(checkpoint) != base_observed:
            raise ValueError("persisted base observation differs from the proposal input")
        write_json(checkpoint, base_observed)
        record_path = Path(directory) / "native_proposals" / (tag + ".json")
        legacy_prefix = f'prop.t{turn_index:03d}.{tag}'
        # The bridge deduplicates IDs process-wide, not per campaign journal.
        # Reuse the already frozen identity instead of colliding at every turn 1.
        prefix = f"prop.{base_observed['observation_id'][:16]}.t{turn_index:03d}.{tag}"
        if record_path.exists():
            prior = read(record_path)
            prefix = prior.get('request_prefix', legacy_prefix)
            base_identity = {key: base_observed[key] for key in ("match_id", "turn_id", "country", "date", "observation_id")}
            map_regions = (capture.get("map_context") or {}).get("map", {}).get("regions", {})
            region_ids = sorted(int(value) for value in map_regions if str(value).isdigit() and int(value) > 0)
            if (prior.get("base_identity") != base_identity or prior.get("proposals") != targets
                    or prior.get("base_observation") != base_observed
                    or prior.get("native_snapshot") != capture["snapshots"][tag]
                    or prior.get("native_region_ids") != region_ids):
                raise ValueError("persisted proposal input differs from the resumed model request")
            if prior.get("status") in {"built", "rejected"}:
                proposed = merge_proposal_candidates(base_observed, prior)
                prior["proposed_identity"] = {key: proposed[key] for key in ("match_id", "turn_id", "country", "date", "observation_id")}
                prior["proposed_observation_id"] = proposed["observation_id"]
                prior["proposed_observation"] = proposed
                prior["revision"] = {"base_observation_id": base_observed["observation_id"],
                                     "proposed_observation_id": proposed["observation_id"],
                                     "added_candidate_ids": proposed.get("proposal_revision", {}).get("added_candidate_ids", [])}
                rebuild_proposed_observation(prior)
                write_json(record_path, prior)
                write_json(Path(directory) / "observations" / (tag + ".json"), proposed)
                return {"observation": proposed, "results": prior}
            if prior.get("status") in {"blocked", "transport_error"}:
                reconcile_saved_build_rejection(prior, game, tag)
                if prior.get('status') == 'building':
                    write_json(record_path, prior)
                else:
                    raise RuntimeError(prior.get("error") or prior.get("transport_error", {}).get("message")
                                       or "proposal build is unresolved; reconcile its saved request")
        with lock:
            date_raw = base_observed["date_raw"]
            check_current(original, date_raw, "before")
            unresolved_control = [path for pattern in {prefix + '.*.switch.json', legacy_prefix + '.*.switch.json'}
                                  for path in game.journal.glob(pattern)
                                  if "receipt" not in read(path)]
            if unresolved_control:
                raise RuntimeError("proposal control switch outcome is unresolved; reconcile " + unresolved_control[0].stem)
            switched = False
            try:
                if tag != original:
                    game.control(original, tag, request_id=f"{prefix}.{control_session}.switch")
                    state = game.country_status(tag, request_id=f"proposal.t{turn_index:03d}.{tag}.{control_session}.target")['state']
                    switched = state.get("country_index") == state.get("played_index")
                    if not switched:
                        raise RuntimeError("proposal country switch was not observed")
                    if (state.get("country", state.get("tag")) != tag or state.get("paused") is not True
                            or state.get("date_raw") != date_raw):
                        raise RuntimeError("proposal country is not paused at the frozen native date")
                results = build_player_proposals(game, directory, tag, targets, base_observed,
                                                 request_prefix=prefix,
                                                 audit_context={"base_observation": base_observed,
                                                                "native_snapshot": capture["snapshots"][tag],
                                                                "map_context": capture.get("map_context")})
            finally:
                if switched:
                    game.control(tag, original, request_id=f"{prefix}.{control_session}.restore")
                    check_current(original, date_raw, "after")
            proposed = merge_proposal_candidates(base_observed, results)
            results["proposed_identity"] = {key: proposed[key] for key in ("match_id", "turn_id", "country", "date", "observation_id")}
            results["proposed_observation_id"] = proposed["observation_id"]
            results["proposed_observation"] = proposed
            results["revision"] = {"base_observation_id": base_observed["observation_id"],
                                   "proposed_observation_id": proposed["observation_id"],
                                   "added_candidate_ids": proposed.get("proposal_revision", {}).get("added_candidate_ids", [])}
            rebuild_proposed_observation(results)
            write_json(Path(directory) / "native_proposals" / (tag + ".json"), results)
            write_json(Path(directory) / "observations" / (tag + ".json"), proposed)
            return {"observation": proposed, "results": results}

    return handle


def private_turn_decisions(game, config, tags, trial, show, initial, previous, name, index,
                           context, capture_management, selection, model_dir, start, end, due, orders, native):
    """Capture the same paused hour before calling any of the due players."""
    from model_trial import call_country, validate_trial_request
    from native_observation import _digest
    from showrunner import country_model, settings
    capture_dir = model_dir / "capture"
    if (capture_dir / "capture.json").exists():
        snapshot = load_capture(capture_dir, context)
    else:
        if not native["save"].get("file_verified"):
            raise RuntimeError("Private review needs the verified save of its settled boundary")
        snapshot = capture_after_event(game, tags, capture_dir, name, index, context, config,
            matching_save=native["save"]["path"], previous=previous, capture_management=capture_management)
    if snapshot["manifest"]["date_raw"] != start:
        raise RuntimeError("Private review capture differs from the settled native clock")
    public = read(trial / "public_diplomacy.json")
    published = {**selection, "step_hours": end - start}
    # A private call has no table, public floor, new host cues, or new inbox.
    quiet = {key: value for key, value in show.items()
             if key not in {"review_mode", "tactical_briefings", "table_host", "backstage_gm",
                            "war_milestone", "turn_agenda", "turn_agendas"}}
    quiet = settings({**quiet, "step_hours": end - start}, tags)
    available_hours = list(range(1, end - start + 1))
    observed, requests = {}, {}
    battle_v2 = quiet.get("command_review_version") == "v2"
    if battle_v2:
        from battle_review_brief import CONTROL_KEY, frozen_controls, previous_for_private
    for tag in due:
        own = initial[tag]
        details = private_clock.owner_context(tag, start, end, due, orders)
        if battle_v2:
            previous_battle = previous_for_private(model_dir, own, tag)
        path = model_dir / "observations" / (tag + ".json")
        if path.exists():
            observation = read(path)
        else:
            observation = build_observation(tag, snapshot["snapshots"][tag], name, index,
                {"kind": "native_capture", "capture": snapshot["manifest"]}, state=snapshot["state"],
                map_context=context, history=own.get("recent_history", []),
                move_limit=show.get("move_candidate_limit", 2), review_options=available_hours,
                review_default=change_review.review_default(quiet, published) or end - start,
                force_orders=config.get("native_force_orders", False),
                maneuver_review=show.get("maneuver_review", False),
                player_change_review=change_review.enabled_for(show, tag),
                own_change_review=due[tag]["condition_outcome"],
                full_stop_candidates=show.get("full_stop_candidates", False),
                enable_management_actions=capture_management)
            if battle_v2:
                observation[CONTROL_KEY] = frozen_controls(observation, snapshot["state"], private=details,
                                                           previous=previous_battle)
            observation = change_review.limit_scope(observation, show)
            policies = change_review.private_policies(show, observation)
            if policies:
                observation[change_review.POLICIES] = policies
            for key in ("public_board", "own_memory"):
                if key in own:
                    observation[key] = own[key]
            observation["observation_id"] = _digest({k: v for k, v in observation.items() if k != "observation_id"})
            write_json(path, observation)
        observed[tag] = observation
        inbox = trial / "private_diplomacy" / (tag + ".json")
        intent = trial / "private_intents" / (tag + ".json")
        sealed = model_dir / "requests" / (tag + ".json")
        if sealed.exists():
            request = read(sealed)
        else:
            # Model call journaling reuses the exact archived response if this call was already made.
            call_show = {**quiet, "own_private_review": details}
            if battle_v2:
                call_show["previous_own_battle_observation"] = previous_battle
            request = call_country(model_dir, country_model(config["model"], quiet, tag), observation,
                "decision", public, private=read(inbox) if inbox.exists() else None, tags=tags,
                intent=read(intent) if intent.exists() else None,
                show_config=call_show,
                proposal_handler=(campaign_proposal_handler(game, snapshot, model_dir, index, tags)
                                  if show["native_projection_version"] == NATIVE_BRIEF_V6
                                  and not change_review.maneuver_only(show) else None),
                observation_sink=observed)
            observation = observed[tag]
            validate_trial_request(request, observation, quiet["action_limit"])
            write_json(sealed, request)
        validate_trial_request(request, observation, quiet["action_limit"])
        requests[tag] = request
    return requests, observed


def run_campaign(name, config_path, pid, save_dir, *, resume=False, through_turn=None,
                 provider_check=False, switch_model=None, switch_reason=None, before_turn=None, on_clock_boundary=None):
    directory = ROOT / "runs" / "campaigns" / name_ok(name)
    manifest_path = directory / "manifest.json"
    if resume:
        manifest = read(manifest_path)
        if switch_model is not None:
            if isinstance(switch_model, dict):
                spec = switch_model
            else:
                path = Path(switch_model)
                spec = read(path if path.is_absolute() else ROOT / path)
            config, _ = apply_campaign_switch(manifest, spec,
                                              reason=switch_reason or "resume provider switch",
                                              source="resume command line")
            write_json(manifest_path, manifest)
        else:
            config = effective_resumed_config(manifest)
    else:
        if manifest_path.exists():
            raise ValueError("campaign exists; use --resume to reuse completed model calls")
        if switch_model is not None:
            raise ValueError("--switch-model applies to --resume; set the provider in the model config for a new campaign")
        config = load_config(config_path)
        if config.get("execution_backend") != "native":
            raise ValueError("native campaign requires execution_backend=native")
        config.setdefault("audience_timing", "postmatch")
        manifest = {"schema": "iron.native-campaign.v1", "name": name, "config": config,
                    "native_projection_versions": [{"from_turn": 1, "version": config.get("show", {}).get("native_projection_version", NATIVE_BRIEF_V4)}],
                    "config_sha256": config_digest(config), "started_at": now(),
                    "status": "starting", "turns": [], "usage": {}, "timings": {}}
        write_json(manifest_path, manifest)
    if config.get("audience_timing", "inline") not in ("inline", "postmatch"):
        raise ValueError("audience_timing must be inline or postmatch")
    ending_spec = validate_ending(config.get('native_ending'), participants=config.get('countries', []),
                                  public_countries=config.get('observer_countries', ()))
    if type(config.get('native_event_review', False)) is not bool:
        raise ValueError('native_event_review must be boolean')
    if resume and manifest.get('ending', {}).get('finished') is True:
        return manifest
    limit = config["turn_limit"] if through_turn is None else through_turn
    if not 1 <= limit <= config["turn_limit"]:
        raise ValueError("requested turn count exceeds the frozen campaign")
    projection_schedule = native_projection_schedule(manifest)
    v6_enabled = any(row["version"] == NATIVE_BRIEF_V6 for row in projection_schedule)
    from native_information_requests import validate_queries as validate_information_queries
    information_targets=validate_information_queries(config.get('native_information_queries'),config.get('countries',[]))
    if information_targets and(not config.get('native_country_systems')or not config.get('initial_military_save')):raise ValueError('native information targets require country systems and an explicit initial matching save')
    if type(config.get("native_country_systems", False)) is not bool:
        raise ValueError("native_country_systems must be boolean")
    if type(config.get("native_construction", False)) is not bool:
        raise ValueError("native_construction must be boolean")
    if type(config.get('native_decisions', False)) is not bool:
        raise ValueError('native_decisions must be boolean')
    if type(config.get('native_progression', False)) is not bool:
        raise ValueError('native_progression must be boolean')
    if type(config.get('native_construction_enqueue', False)) is not bool:
        raise ValueError('native_construction_enqueue must be boolean')
    for flag in ('native_army_reassignment','native_army_hierarchy','native_army_lifecycle','native_army_tree','native_army_commanders','native_army_tree_extension','native_army_plan_execution','native_army_plan_lifecycle','native_army_offensive','native_army_plan_management','native_army_plan_chain_assignment','native_recruitment','native_logistics_construction','native_division_templates','native_division_template_edit','native_division_template_in_use','native_air_operations','native_air_transfer','native_navy_home','native_supply_motorization','native_air_lifecycle','native_navy_operations'):
        if type(config.get(flag,False)) is not bool: raise ValueError(flag+' must be boolean')
    if type(config.get('native_army_organization', False)) is not bool:
        raise ValueError('native_army_organization must be boolean')
    for flag in ('native_diplomacy_send','native_diplomacy_reply','native_military_access_revoke','native_justification'):
        if type(config.get(flag,False)) is not bool:raise ValueError(flag+' must be boolean')
    if type(config.get('native_diplomacy_requests', False)) is not bool:
        raise ValueError('native_diplomacy_requests must be boolean')
    if type(config.get('native_advisors', False)) is not bool:
        raise ValueError('native_advisors must be boolean')
    from native_trade_backend import validate_flags
    validate_flags(config)
    if type(config.get('native_resource_trade', False)) is not bool:
        raise ValueError('native_resource_trade must be boolean')
    if type(config.get('native_resource_trade_lifecycle', False)) is not bool:
        raise ValueError('native_resource_trade_lifecycle must be boolean')
    if config.get('native_resource_trade_lifecycle') and not config.get('native_resource_trade'):
        raise ValueError('trade lifecycle requires native_resource_trade')
    if type(config.get('native_production_active_naval',False))is not bool:raise ValueError('native_production_active_naval must be boolean')
    if type(config.get('native_production_extended',False))is not bool:raise ValueError('native_production_extended must be boolean')
    if type(config.get('native_production_lifecycle', False)) is not bool:
        raise ValueError('native_production_lifecycle must be boolean')
    if type(config.get('native_research_replace', False)) is not bool:
        raise ValueError('native_research_replace must be boolean')
    field_only = change_review.maneuver_only(config.get("show"))
    capture_management = config.get("enable_management_actions", False) or (v6_enabled and not field_only) or any(config.get(key, False) for key in ('native_construction', 'native_decisions', 'native_progression', 'native_construction_enqueue', 'native_research_replace', 'native_production_lifecycle', 'native_production_extended','native_production_active_naval'))
    if field_only and capture_management:
        raise ValueError("maneuver scope cannot enable management actions")
    if type(config.get('enable_management_actions', False)) is not bool:
        raise ValueError('enable_management_actions must be boolean')
    from management_candidates import validate_proposals
    proposals = validate_proposals(config.get('management_proposals'), config.get('countries', []))
    if proposals and not config.get('enable_management_actions'):
        raise ValueError('management_proposals requires enable_management_actions')
    game = NativeGame(pid, directory / "native_requests")
    if config.get("clock_policy", {}).get("combat_start_interrupt"):
        from own_battle_information import OPERATION
        try:
            probe_id = "density.combat." + uuid.uuid4().hex[:12]
            capability = game.call(OPERATION, "status", request_id=probe_id)
            if (capability.get("ok") is not True or capability.get("operation") != OPERATION
                    or capability.get("read_only") is not True or capability.get("requires_played_paused") is not True):
                raise RuntimeError("combat boundary requires registered native_battle_information_v2")
            write_json(directory / "combat_reader_preflight.json", capability)
        except Exception as error:
            write_json(directory / "combat_reader_preflight.json", {"status": "failed", "error": str(error),
                "follow_up": "Enable the existing own-battle v2 reader in this game's native preflight; no model/game-clock call was made here."})
            (directory / "节目接口问题单.md").write_text("# 录前接口问题\n\n新交战中断所需本国战斗读取模块未就绪：" + str(error)
                + "\n\n未进入玩家模型决策或推进时钟；由接口负责人交付并登记原生本国战斗读取v2后再录。\n", encoding="utf-8")
            manifest.update(status="needs_inspection", error=str(error), stopped_at=now())
            write_json(manifest_path, manifest)
            raise

    identity = {"pid": pid, "creation_time": game.creation_time}
    if manifest.get("game_identity", identity) != identity:
        raise ValueError("game process changed; original pending orders require reconciliation")
    manifest["game_identity"] = identity
    tags = config["countries"]
    if config.get("prepare_players") and not (directory / "initial_capture" / "capture.json").exists():
        from native_session import prepare_players
        expected_date = config.get('prepare_players_expected_date') or config.get('scenario', {}).get('start_date')
        if expected_date is None and config.get('initial_military_save'):
            from native_checkpoint import checkpoint_date
            expected_date = checkpoint_date(config['initial_military_save'])
        prepared = prepare_players(game, tags, expected_date=expected_date,
                                   observer_countries=config.get("observer_countries", ()))
        write_json(directory / "session_preparation.json", prepared)
    load_model_environment(config)
    for key in key_envs(config):
        if not os.environ.get(key):
            raise ValueError("model API key environment variable is missing: " + key)
    if provider_check and not (directory / "provider_check.json").exists():
        value, metadata = complete({**config["model"], "max_tokens": 64},
                                   [{"role": "user", "content": 'Reply only with JSON {"ready":true}.'}])
        if value != {"ready": True}:
            raise ValueError("provider readiness response was invalid")
        write_json(directory / "provider_check.json", {"value": value, "metadata": metadata})
    context = static_context()
    initial = directory / "initial_capture"
    started = time.monotonic()
    if not (initial / "capture.json").exists():
        baseline = capture(game, tags, initial, name, 1, map_context=context,
                           observer_tags=config.get("observer_countries", ()),
                           **war_capture_kwargs(config, save_path=config.get('initial_military_save')),
                           matching_save_path=config.get("initial_military_save"),
                           native_army_orders=config.get("native_army_orders", False),
                           native_army_groups=config.get('native_army_groups', False),
                           **({'native_country_management': True} if config.get('native_country_management') else {}),
                           **({'enable_management_actions': True, 'management_proposals': config.get('management_proposals')} if capture_management else {}),
                           **({'native_country_systems': True} if config.get('native_country_systems') else {}),
                           **({'native_information_queries':config['native_information_queries']}if 'native_information_queries'in config else {}),
                           **({'native_construction': True} if config.get('native_construction') else {}),
                           **({'native_decisions': True} if config.get('native_decisions') else {}),
                           **({'native_progression': True} if config.get('native_progression') else {}),
                           **({'native_construction_enqueue': True} if config.get('native_construction_enqueue') else {}),
                           **({'native_research_replace': True} if config.get('native_research_replace') else {}),
                           **({'native_army_organization': True} if config.get('native_army_organization') else {}),
                           **{flag: True for flag in ('native_army_reassignment','native_army_hierarchy','native_army_lifecycle','native_army_tree','native_army_commanders','native_army_tree_extension','native_army_plan_execution','native_army_plan_lifecycle','native_army_offensive','native_army_plan_management','native_army_plan_chain_assignment','native_recruitment','native_logistics_construction','native_division_templates','native_division_template_edit','native_division_template_in_use','native_air_operations','native_air_transfer','native_navy_home','native_supply_motorization','native_air_lifecycle','native_navy_operations') if config.get(flag)},
                           **({'native_diplomacy_requests': True} if config.get('native_diplomacy_requests') else {}),
                           **{flag:True for flag in ('native_diplomacy_send','native_diplomacy_reply','native_military_access_revoke','native_justification') if config.get(flag)},
                           **({'native_production_lifecycle': True} if config.get('native_production_lifecycle') else {}),
                           **({'native_production_extended':True} if config.get('native_production_extended')else {}),
                           **({'native_production_active_naval':True}if config.get('native_production_active_naval')else {}),
                           **({'native_resource_trade': True} if config.get('native_resource_trade') else {}),
                           **({'native_resource_trade_lifecycle': True} if config.get('native_resource_trade_lifecycle') else {}),
                           **({'native_resource_trade_all_resources': True} if config.get('native_resource_trade_all_resources') else {}),
                           **({'native_advisors': True} if config.get('native_advisors') else {}))
        manifest["initial_date_raw"] = baseline["manifest"]["date_raw"]
        manifest["initial_date"] = baseline["snapshots"][tags[0]]["date"]
        write_json(manifest_path, manifest)
    else:
        baseline = load_capture(initial, context)
    if v6_enabled and not field_only and any("management_native" not in baseline["snapshots"].get(tag, {}) for tag in tags):
        raise RuntimeError("iron.native-brief.v6 needs a campaign capture with same-date native management state")
    manifest["initial_date_raw"] = baseline["manifest"]["date_raw"]
    manifest["initial_date"] = baseline["snapshots"][tags[0]]["date"]
    scenario = config.get("scenario")
    deadline = None
    if scenario:
        check_scenario_opening(scenario, baseline, manifest["initial_date"])
        deadline = manifest["initial_date_raw"] + scenario["hours"]
    caps = [date for date in (deadline, (ending_spec or {}).get('deadline_date_raw')) if date is not None]
    clock_deadline = min(caps) if caps else None
    write_json(manifest_path, manifest)
    history = {}
    public_board, host_messages = [], []
    event_text = None
    try:
        for index in range(1, limit + 1):
            if ending_spec is not None:
                initial_ending = evaluate_ending(ending_spec, world=baseline['state'],
                    date_raw=baseline['manifest']['date_raw'], turn_index=index - 1,
                    turn_limit=config['turn_limit'], scenario_deadline_raw=deadline)
                if initial_ending['finished']:
                    manifest.update(ending=initial_ending, status='completed')
                    write_json(directory / 'ending.json', initial_ending)
                    break
            remaining = clock_deadline - baseline["manifest"]["date_raw"] if clock_deadline is not None else None
            if remaining == 0:
                break
            trial = directory / "trials" / f"turn_{index:03d}"
            execution = directory / "native_turns" / f"turn_{index:03d}"
            turn = directory / "turns" / f"turn_{index:03d}"
            after_dir = directory / "captures" / f"after_{index:03d}"
            entry = next((item for item in manifest["turns"] if item["index"] == index), None)
            if entry and entry["status"] == "completed":
                baseline = load_capture(after_dir, context)
                history = compact_history(trial, read(turn / "result.json"), tags)
                public_board = read(turn / "public_events.json") if (turn / "public_events.json").exists() else []
                host_messages = read(trial / "performance.json").get("host", []) if (trial / "performance.json").exists() else []
                continue
            if entry and entry.get('event_baseline_capture'):
                baseline = load_capture(Path(entry['event_baseline_capture']), context)
            scenario_war = None
            if config.get('show',{}).get('war_milestone'):
                from scenario_war import ensure_war_milestone
                scenario_war = ensure_war_milestone(game, config['show']['war_milestone'], tags,
                    trial/'scenario_war', baseline['manifest']['date_raw'])
                if scenario_war:
                    from native_checkpoint import save_checkpoint
                    saved=save_checkpoint(game,trial/'scenario_war'/'checkpoint',save_dir,baseline['observations'][tags[0]]['date'])
                    war_capture=directory/'captures'/f'war_before_{index:03d}'
                    if (war_capture/'capture.json').exists():
                        baseline=load_capture(war_capture,context)
                    else:
                        baseline=capture_after_event(game,tags,war_capture,name,index,context,config,
                            matching_save=saved['path'],previous=baseline.get('observations'),capture_management=capture_management)
            if before_turn is not None:
                before_turn(index)
            if entry is None:
                entry = {"index": index, "status": "prepared", "started_at": now(), "trial": str(trial), "turn": str(turn)}
                manifest["turns"].append(entry)
            if scenario_war:
                entry['scenario_war_capture']=str(war_capture.resolve())
                entry['scenario_war_phase']=str((trial/'scenario_war'/'phase.json').resolve())
            turn_start = time.monotonic()
            pending = baseline['state'].get('pending_events', {})
            if config.get('native_event_review') and (pending.get('pending') or pending.get('resolved_windows')):
                if event_text is None:
                    event_text = event_text_provider()
                handled = resolve_campaign_events(game, config, tags, trial,
                    'before_' + str(baseline['manifest']['date_raw']), text_provider=event_text)
                if handled['date_raw'] != baseline['manifest']['date_raw']:
                    raise ValueError('event review no longer matches the frozen opening date')
                from native_checkpoint import save_checkpoint
                folder = trial / 'native_event_reviews' / ('before_' + str(handled['date_raw']))
                saved = save_checkpoint(game, folder, save_dir, baseline['snapshots'][tags[0]]['date'])
                refreshed = directory / 'captures' / ('events_before_' + str(index))
                if (refreshed / 'capture.json').exists():
                    baseline = load_capture(refreshed, context)
                else:
                    baseline = capture_after_event(game, tags, refreshed, name, index, context, config,
                        matching_save=saved['path'], previous=baseline.get('observations'),
                        capture_management=capture_management)
                entry['event_baseline_capture'] = str(refreshed.resolve())
                write_json(manifest_path, manifest)
            require_no_pending_choice(baseline["state"])
            if manifest.get("error"):
                entry.setdefault("previous_stops", []).append({"at": manifest.pop("stopped_at", None),
                                                              "error": manifest.pop("error")})
            manifest["status"] = "running"
            write_json(manifest_path, manifest)
            selection_path = trial / "clock_selection.json"
            if selection_path.exists():
                selection = read(selection_path)
            elif "clock_policy" in config:
                selection = select_show_step(config, index, baseline["manifest"]["date_raw"],
                                              at_war=bool(baseline["state"].get("public_wars")),
                                              public_events=public_board, remaining_hours=remaining)
                write_json(selection_path, selection)
            else:
                selection = {"step_hours": min(config["step_hours"], remaining) if remaining is not None else config["step_hours"], "reason": "fixed"}
            turn_show = turn_show_config(config, directory)
            turn_show = apply_war_stage(turn_show, baseline["manifest"]["date_raw"])
            turn_show = turn_show_context(turn_show, directory, index, tags)
            if scenario_war:
                turn_show['scenario_war_notice']=scenario_war['public_notice']
            turn_show["step_hours"] = selection["step_hours"]
            turn_show["native_projection_version"] = native_projection_version(projection_schedule, index)
            if config.get("native_construction"):
                turn_show["native_construction"] = True
            if config.get('native_decisions'):
                turn_show['native_decisions'] = True
            if config.get('native_progression'):
                turn_show['native_progression'] = True
            if config.get('native_construction_enqueue'):
                turn_show['native_construction_enqueue'] = True
            if config.get('native_research_replace'):
                turn_show['native_research_replace'] = True
            for flag in ('native_army_reassignment','native_army_hierarchy','native_army_lifecycle','native_army_tree','native_army_commanders','native_army_tree_extension','native_army_plan_execution','native_army_plan_lifecycle','native_army_offensive','native_army_plan_management','native_army_plan_chain_assignment','native_recruitment','native_logistics_construction','native_division_templates','native_division_template_edit','native_division_template_in_use','native_air_operations','native_air_transfer','native_navy_home','native_supply_motorization','native_air_lifecycle','native_navy_operations'):
                if config.get(flag): turn_show[flag]=True
            if config.get('native_army_organization'):
                turn_show['native_army_organization'] = True
            for flag in ('native_diplomacy_send','native_diplomacy_reply','native_military_access_revoke','native_justification'):
                if config.get(flag):turn_show[flag]=True
            if config.get('native_diplomacy_requests'):
                turn_show['native_diplomacy_requests'] = True
            if config.get('native_advisors'):
                turn_show['native_advisors'] = True
            if config.get('native_resource_trade'):
                turn_show['native_resource_trade'] = True
            if config.get('native_resource_trade_lifecycle'):
                turn_show['native_resource_trade_lifecycle'] = True
            if config.get('native_resource_trade_all_resources'):
                turn_show['native_resource_trade_all_resources'] = True
            if config.get('native_production_active_naval'):turn_show['native_production_active_naval']=True
            if config.get('native_production_extended'):turn_show['native_production_extended']=True
            if config.get('native_production_lifecycle'):
                turn_show['native_production_lifecycle'] = True
            review = operation_review(directory, index, baseline["manifest"]["date_raw"], public_board, turn_show)
            if review is not None:
                review_path = trial / "review_selection.json"
                if review_path.exists() and read(review_path) != review:
                    raise ValueError("Frozen operation review no longer matches its game evidence")
                write_json(review_path, review)
                apply_operation_review(turn_show, directory, review, tags)
            turn_show = deal_show(turn_show, [], index, tags)
            observed = {}
            review_options = change_review.review_options(turn_show, selection)
            for tag in tags:
                path = trial / "observations" / (tag + ".json")
                if path.exists():
                    observed[tag] = read(path)
                else:
                    observed[tag] = build_observation(tag, baseline["snapshots"][tag], name, index,
                                                      {"kind": "native_capture", "capture": baseline["manifest"]},
                                                      state=baseline["state"], map_context=context, history=history.get(tag, []),
                                                      move_limit=turn_show.get("move_candidate_limit", 2),
                                                      review_options=review_options,
                                                      review_default=change_review.review_default(turn_show, selection) if review_options and turn_show["native_projection_version"] in (NATIVE_BRIEF_V3, NATIVE_BRIEF_V4, NATIVE_BRIEF_V5, NATIVE_BRIEF_V6) else None,
                                                      force_orders=config.get('native_force_orders', False),
                                                      maneuver_review=turn_show.get("maneuver_review", False),
                                                      player_change_review=change_review.enabled_for(turn_show, tag),
                                                      own_change_review=(history.get(tag) or [{}])[-1].get(change_review.OUTCOME),
                                                      full_stop_candidates=turn_show.get('full_stop_candidates', False),
                                                      **({'enable_management_actions': True} if capture_management else {}))
                    change_review.limit_scope(observed[tag], turn_show)
                    if config["show"].get("strict_public_context"):
                        observed[tag]["public_board"] = public_board[-256:]
                        observed[tag]["public_host_messages"] = host_messages
                        observed[tag]["event_status"] = baseline["state"].get("pending_events")
                        memory_path = directory / "own_memory" / (tag + ".json")
                        if memory_path.exists():
                            # Two recent turns are already in the normal brief.
                            memory = compress_own_memory(read(memory_path)[:-2], tag, max_turns=6, max_letters=8,
                                                         compact=bool(turn_show.get("player_prompt_bytes")))
                            while memory["records"] and len(json.dumps(memory, ensure_ascii=False)) > 24000:
                                memory["records"].pop(0)
                            memory["retained_turn_count"] = len(memory["records"])
                            memory["retained_letter_count"] = sum(len(row.get("private_letters", [])) for row in memory["records"])
                            memory["character_budget"] = 24000
                            observed[tag]["own_memory"] = memory
                        from native_observation import _digest
                        observed[tag]["observation_id"] = _digest({key: value for key, value in observed[tag].items() if key != "observation_id"})
                    observed[tag] = with_show_events(observed[tag], turn_show)
                    battle_v2 = turn_show.get("command_review_version") == "v2" and turn_show.get("review_mode") == "tactical"
                    if battle_v2:
                        from battle_review_brief import CONTROL_KEY, frozen_controls
                        observed[tag][CONTROL_KEY] = frozen_controls(observed[tag], baseline["state"])
                    if battle_v2 or any(turn_show.get(k) for k in ('deal_gavel','backstage_gm','war_milestone')):
                        from native_observation import _digest
                        observed[tag]['observation_id'] = _digest({k:v for k,v in observed[tag].items() if k!='observation_id'})
                    write_json(path, observed[tag])
            if turn_show.get("turn_agenda"):
                from turn_agenda import build_turn_agenda
                turn_show["turn_agendas"] = {tag: build_turn_agenda(
                    read(trial / "native_proposals" / "base" / (tag + ".json"))
                    if (trial / "native_proposals" / "base" / (tag + ".json")).exists() else observed[tag], turn_show) for tag in tags}
                for tag, agenda in turn_show["turn_agendas"].items():
                    path = trial / "turn_agendas" / (tag + ".json")
                    if path.exists() and read(path) != agenda:
                        raise ValueError("frozen turn agenda differs from its original observation")
                    write_json(path, agenda)
            if not (trial / "decision_result.json").exists() or read(trial / "decision_result.json")["status"] != "approved":
                entry["status"] = "deciding"; write_json(manifest_path, manifest)
                model_start = time.monotonic()
                turn_switch = decision_model_switch(manifest, index)
                proposal_handler = (campaign_proposal_handler(game, baseline, trial, index, tags)
                                    if turn_show["native_projection_version"] == NATIVE_BRIEF_V6 and not field_only else None)
                decide(trial, config["model"], tags, resume=(trial / "decision_result.json").exists(),
                       communication_rounds=config["communication_rounds"], private_diplomacy=True,
                       show_config=turn_show, model_switch=turn_switch, proposal_handler=proposal_handler)
                entry["model_seconds"] = round(time.monotonic() - model_start, 3)
            if v6_enabled:
                # The proposal callback may have replaced only each proposing country's
                # observation with a new frozen version; use it for seal/plan validation.
                observed = {tag: read(trial / "observations" / (tag + ".json")) for tag in tags}
            requests = verify_decisions(trial, observed)
            if turn_show.get("turn_agenda"):
                from turn_agenda import decision_density_report
                for tag, request in requests.items():
                    write_json(trial / "density_reports" / (tag + ".json"),
                        decision_density_report(request, turn_show["turn_agendas"][tag]))
            deferred = config.get("audience_timing", "inline") == "postmatch"
            performance = post_seal(trial, observed, config["model"], turn_show, config.get("performance", {}),
                                    phase="live" if deferred else "all")
            plan = to_native_plan(requests, observed, step_hours=selection["step_hours"],
                                  label=f"{name} turn {index}", save_basename=f"iron_{name}_t{index}")
            if "policy" in selection:
                plan.update(clock_policy=selection["policy"], clock_selection={"reason": selection["reason"], "shared_clock": True})
            entry["status"] = "approved"; write_json(manifest_path, manifest)
            native_start = time.monotonic()
            def boundary(runner, controls):
                current = (read_campaign_world(game, runner.main_status, controls, config['observer_countries'])
                           if config.get('observer_countries') else read_world(game, runner.main_status, controls))
                changes = build_public_events(baseline['state'], current, tags,
                    {'before': baseline['manifest']['date_raw'], 'after': runner.date_raw})
                return {'war_changed': any(row['kind'] in {'war_started', 'war_ended'} for row in changes),
                        'province_control_changed': any(row['kind'] == 'province_control_changed' for row in changes),
                        'critical': any(row.get('critical') is True for row in changes), 'public_events': changes}
            if config.get("clock_policy", {}).get("combat_start_interrupt"):
                from combat_boundary import CombatBoundary
                combat_reader = CombatBoundary(tags)
                world_boundary = boundary
                def boundary(runner, controls):
                    return {**world_boundary(runner, controls), **combat_reader(runner, controls)}
            if on_clock_boundary is not None:
                game_boundary = boundary
                def boundary(runner, controls):
                    value = game_boundary(runner, controls)
                    on_clock_boundary(index, runner, controls)
                    return value
            if turn_show.get(private_clock.FLAG):
                def execute_segment(path, segment, samples):
                    nonlocal event_text
                    runner = None
                    if (path / "result.json").exists():
                        native = read(path / "result.json")
                        if read(path / "plan.json") != segment:
                            raise ValueError("Existing private segment differs from its sealed plan and deadlines")
                    else:
                        if path.exists():
                            raise ValueError("Private segment has no final receipt; reconcile without replaying orders")
                        runner = NativeTurn(game, segment, path, save_dir=save_dir, poll_interval=0.5,
                                            boundary_observer=boundary, prior_change_samples=samples)
                        native = runner.run()
                    if native["status"] != "completed" and config.get("native_event_review"):
                        event_text = event_text or event_text_provider()
                        runner = runner or NativeTurn(game, segment, path, save_dir=save_dir, poll_interval=0.5,
                                                       boundary_observer=boundary, prior_change_samples=samples)
                        native = resume_event_turn(game, runner, native, config, tags, trial, text_provider=event_text)
                    return native

                def decide_segment(path, start, end, due, orders, last):
                    return private_turn_decisions(game, config, tags, trial, turn_show, observed,
                        baseline.get("observations"), name, index, context, capture_management,
                        selection, path, start, end, due, orders, last)

                entry["status"] = "executing"; write_json(manifest_path, manifest)
                native = private_clock.run_review_loop(execution, trial, requests, observed, plan,
                    selection["step_hours"], execute=execute_segment, decide=decide_segment)
                plan["step_hours"] = selection["step_hours"]
            else:
                runner = None
                if (execution / "result.json").exists():
                    native = read(execution / "result.json")
                    if read(execution / "plan.json") != plan:
                        raise ValueError("existing native execution differs from sealed decisions")
                else:
                    if execution.exists():
                        raise ValueError("native execution has no final receipt; reconcile without replaying orders")
                    entry["status"] = "executing"; write_json(manifest_path, manifest)
                    runner = NativeTurn(game, plan, execution, save_dir=save_dir, poll_interval=0.5,
                                        boundary_observer=boundary if "clock_policy" in config else None)
                    native = runner.run()
                if native.get('status') != 'completed' and config.get('native_event_review'):
                    if event_text is None:
                        event_text = event_text_provider()
                    if runner is None:
                        runner = NativeTurn(game, plan, execution, save_dir=save_dir, poll_interval=0.5,
                                            boundary_observer=boundary if 'clock_policy' in config else None)
                    native = resume_event_turn(game, runner, native, config, tags, trial, text_provider=event_text)
            if native.get("status") != "completed":
                entry.update(status="interrupted", interruption=native.get("clock_interruption"))
                raise RuntimeError("native turn interrupted; preserve sealed orders and reconcile its remaining clock budget")
            entry["native_seconds"] = round(time.monotonic() - native_start, 3)
            if (after_dir / "capture.json").exists():
                after = load_capture(after_dir, context)
                after["observations"] = read(after_dir / "observations.json")
            else:
                after = capture(game, tags, after_dir, name, index + 1, map_context=context,
                                observer_tags=config.get("observer_countries", ()),
                                **war_capture_kwargs(config, native['date_raw']),
                                matching_save_path=native["save"].get("path") if native["save"].get("file_verified") else None,
                                previous_observations=baseline.get("observations"),
                                native_army_orders=config.get("native_army_orders", False),
                                native_army_groups=config.get('native_army_groups', False),
                                **({'native_country_management': True} if config.get('native_country_management') else {}),
                           **({'enable_management_actions': True, 'management_proposals': config.get('management_proposals')} if capture_management else {}),
                           **({'native_country_systems': True} if config.get('native_country_systems') else {}),
                           **({'native_information_queries':config['native_information_queries']}if 'native_information_queries'in config else {}),
                           **({'native_construction': True} if config.get('native_construction') else {}),
                           **({'native_decisions': True} if config.get('native_decisions') else {}),
                           **({'native_progression': True} if config.get('native_progression') else {}),
                           **({'native_construction_enqueue': True} if config.get('native_construction_enqueue') else {}),
                           **({'native_research_replace': True} if config.get('native_research_replace') else {}),
                           **({'native_army_organization': True} if config.get('native_army_organization') else {}),
                           **{flag: True for flag in ('native_army_reassignment','native_army_hierarchy','native_army_lifecycle','native_army_tree','native_army_commanders','native_army_tree_extension','native_army_plan_execution','native_army_plan_lifecycle','native_army_offensive','native_army_plan_management','native_army_plan_chain_assignment','native_recruitment','native_logistics_construction','native_division_templates','native_division_template_edit','native_division_template_in_use','native_air_operations','native_air_transfer','native_navy_home','native_supply_motorization','native_air_lifecycle','native_navy_operations') if config.get(flag)},
                           **({'native_diplomacy_requests': True} if config.get('native_diplomacy_requests') else {}),
                           **{flag:True for flag in ('native_diplomacy_send','native_diplomacy_reply','native_military_access_revoke','native_justification') if config.get(flag)},
                           **({'native_production_lifecycle': True} if config.get('native_production_lifecycle') else {}),
                           **({'native_production_extended':True} if config.get('native_production_extended')else {}),
                           **({'native_production_active_naval':True}if config.get('native_production_active_naval')else {}),
                           **({'native_resource_trade': True} if config.get('native_resource_trade') else {}),
                           **({'native_resource_trade_lifecycle': True} if config.get('native_resource_trade_lifecycle') else {}),
                           **({'native_resource_trade_all_resources': True} if config.get('native_resource_trade_all_resources') else {}),
                           **({'native_advisors': True} if config.get('native_advisors') else {}))
            if turn_show.get("deployment_objectives"):
                from deployment_objectives import build_deployment_objectives
                for tag in tags:
                    write_json(trial / "deployment_outcomes" / (tag + ".json"), {
                        "country": tag, "date": after["observations"][tag]["date"],
                        "source_capture": str(after_dir.resolve()),
                        "objectives": build_deployment_objectives(
                            after["observations"][tag], turn_show["deployment_objectives"])})
            elapsed = native["step_hours"]
            if not 0 < elapsed <= plan["step_hours"] or (elapsed != plan["step_hours"] and not native.get("early_end")):
                raise ValueError("native execution did not honor the sealed clock budget")
            expected = baseline["manifest"]["date_raw"] + elapsed
            if native["date_raw"] != expected or after["manifest"]["date_raw"] != expected:
                raise ValueError("native campaign clock does not match the exact cumulative bound")
            compatibility = adapt_result(native, execution, trial, observed, after)
            if scenario:
                compatibility["scenario_control"] = scenario_control(scenario, after["state"])
            public_board = build_public_events(baseline["state"], after["state"], tags,
                {"before": observed[tags[0]]["date"], "after": after["snapshots"][tags[0]]["date"],
                 "before_raw": baseline["manifest"]["date_raw"], "after_raw": after["manifest"]["date_raw"],
                 "match_id": name, "turn_id": index})
            if turn_show.get("publish_activity_counts"):
                from activity_public import public_activity_event
                issue_counts = {tag: len(list((trial / "interface_issues").glob(tag + ".*.json"))) for tag in tags}
                if turn_show.get('backstage_gm'):
                    activity = public_activity_event(compatibility, tags, mode='adjudication_v1',
                        issues=[read(p) for p in (trial/'interface_issues').glob('*.json')])
                else:
                    activity = public_activity_event(compatibility, tags, issue_counts)
                public_board.append(activity)
            compatibility["public_events"] = public_board
            ending_result = evaluate_ending(ending_spec, world=after['state'], date_raw=native['date_raw'],
                turn_index=index, turn_limit=config['turn_limit'], scenario_deadline_raw=deadline)
            if ending_result is not None:
                compatibility['ending'] = ending_result
                write_json(turn / 'ending.json', ending_result)
            write_json(turn / "public_events.json", public_board)
            write_json(turn / "result.json", compatibility)
            commentary = generate_commentary(trial, turn, config["commentary_model"], show=turn_show) if config.get("model_commentary", True) and not deferred else None
            export_episode(trial, turn, directory / "episodes" / f"turn_{index:03d}", commentary=commentary)
            if config.get("production"):
                from production import export_production
                export_production(directory / "episodes" / f"turn_{index:03d}", config["production"])
            host_messages = performance.get("host", [])
            remember_commitments(config, trial, directory)
            history = compact_history(trial, compatibility, tags)
            if config["show"].get("strict_public_context"):
                for tag in tags:
                    memory_path = directory / "own_memory" / (tag + ".json")
                    older = read(memory_path) if memory_path.exists() else []
                    unique = {row["turn_id"]: row for row in older + history[tag]}
                    write_json(memory_path, list(unique.values())[-12:])
                    promises_path = directory / "diplomacy" / (tag + ".json")
                    if promises_path.exists():
                        entries = settle_commitments(read(promises_path), public_board, native["date_raw"], index)
                        write_json(promises_path, entries)
                        write_json(turn / "promise_settlements" / (tag + ".json"), entries)
            from scoreboard import score
            origin = load_capture(initial, context)["state"]
            finished = native["date_raw"] == deadline if scenario else index == config["turn_limit"]
            if ending_result is not None:
                finished = ending_result['finished']
                manifest['ending'] = ending_result
                write_json(directory / 'ending.json', ending_result)
            manifest["scoreboard"] = score({**origin, "date": manifest["initial_date"]},
                {**after["state"], "date": compatibility["final_save"]["parsed_date"]}, tags,
                context["map"], config["scoring"], finished)
            baseline = after
            completed_at = now()
            wall_seconds = (datetime.fromisoformat(completed_at) - datetime.fromisoformat(entry["started_at"])).total_seconds()
            entry.update(status="completed", final_date=compatibility["final_save"]["parsed_date"],
                         final_date_raw=native["date_raw"],
                         action_counts={tag: len(requests[tag]["actions"]) + sum(len(row["actions"])
                             for row in native.get("private_review_batches", {}).get(tag, [])) for tag in tags},
                         usage=private_clock.model_usage(trial, model_usage), elapsed_seconds=round(wall_seconds, 3),
                         last_attempt_seconds=round(time.monotonic() - turn_start, 3), completed_at=completed_at)
            manifest["usage"] = {key: sum(row.get("usage", {}).get(key, 0) for row in manifest["turns"])
                                 for key in ("calls", "prompt_tokens", "completion_tokens", "total_tokens", "calls_without_usage")}
            manifest["status"] = "completed" if finished else "ready_for_next_turn"
            if scenario and not finished and index == config["turn_limit"]:
                manifest["status"] = "turn_limit_reached"
            manifest.pop("error", None)
            manifest.pop("stopped_at", None)
            write_json(manifest_path, manifest); build_index(directory, manifest)
            print(f"NATIVE TURN {index}/{config['turn_limit']} completed: {entry['final_date']} | actions={sum(entry['action_counts'].values())} | {entry['elapsed_seconds']:.1f}s", flush=True)
            if finished:
                break
    except Exception as error:
        if config.get("show", {}).get("active_player_tools") and not config.get("show", {}).get(private_clock.FLAG) and "trial" in locals():
            from player_incidents import notify_execution_failure
            from model_trial import recorded_complete
            from showrunner import country_model
            try:
                notify_execution_failure(trial, tags, error,
                    {tag: country_model(config["model"], config["show"], tag) for tag in tags},
                    complete=recorded_complete)
            except Exception as notification_error:
                # Keep the original game/decision error authoritative.
                if isinstance(locals().get("entry"), dict) and entry.get("status") != "completed":
                    entry["player_notification_error"] = type(notification_error).__name__
                else:
                    manifest["player_notification_error"] = type(notification_error).__name__
        manifest.update(status="needs_inspection", error=str(error), stopped_at=now())
        write_json(manifest_path, manifest)
        raise
    manifest["timings"]["last_run_seconds"] = round(time.monotonic() - started, 3)
    if manifest["status"] == "completed":
        manifest["completed_at"] = now()
        manifest["elapsed_seconds"] = round((datetime.now(timezone.utc) - datetime.fromisoformat(manifest["started_at"])).total_seconds(), 3)
    write_json(manifest_path, manifest)
    return manifest


def complete_audience(name, *, through_turn=None):
    """Generate viewer-only sidecars from frozen turns, without connecting to the game."""
    directory = ROOT / "runs" / "campaigns" / name_ok(name)
    manifest_path = directory / "manifest.json"
    manifest = read(manifest_path)
    if manifest.get("schema") != "iron.native-campaign.v1":
        raise ValueError("audience completion requires a native campaign")
    for entry in manifest["turns"]:
        index = entry["index"]
        if entry["status"] != "completed" or (through_turn is not None and index > through_turn):
            continue
        audience_start = time.monotonic()
        config = manifest["config"]
        for switch in manifest.get("model_switches", []):
            if switch["first_affected_turn"] <= index:
                config = apply_model_switch(config, switch["spec"])
        trial = directory / "trials" / f"turn_{index:03d}"
        turn = directory / "turns" / f"turn_{index:03d}"
        observed = {tag: read(trial / "observations" / (tag + ".json")) for tag in config["countries"]}
        verify_decisions(trial, observed)
        show = {**config["show"], **read(trial / "show_profiles.json")}
        if (trial / "review_selection.json").exists():
            show.update(read(trial / "review_selection.json"))
        post_seal(trial, observed, config["model"], show, config.get("performance", {}), phase="audience")
        commentary = generate_commentary(trial, turn, config["commentary_model"], show=show) if config.get("model_commentary", True) else None
        output = directory / "episodes_postmatch" / f"turn_{index:03d}"
        export_episode(trial, turn, output, commentary=commentary)
        if config.get("production"):
            from production import export_production
            export_production(output, config["production"])
        entry["usage"] = private_clock.model_usage(trial, model_usage)
        entry["audience_completed_at"] = now()
        entry["audience_seconds"] = round(time.monotonic() - audience_start, 3)
        entry["audience_episode"] = str(output)
        manifest["usage"] = {key: sum(row.get("usage", {}).get(key, 0) for row in manifest["turns"])
                             for key in ("calls", "prompt_tokens", "completion_tokens", "total_tokens", "calls_without_usage")}
        write_json(manifest_path, manifest)
        print(f"AUDIENCE TURN {index}: {output}", flush=True)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name", required=True)
    parser.add_argument("--config", default="configs/campaign.native.example.json")
    parser.add_argument("--pid", type=int)
    parser.add_argument("--save-dir", type=Path)
    parser.add_argument("--postmatch", action="store_true", help="Generate audience interviews and commentary without the game")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--turns", type=int)
    parser.add_argument("--prompt-key", action="store_true")
    parser.add_argument("--provider-check", action="store_true")
    parser.add_argument("--switch-model", help="JSON file with provider identity fields applied to every model slot on resume")
    parser.add_argument("--switch-reason", help="Audit reason recorded with the model switch")
    args = parser.parse_args()
    if not args.postmatch and (args.pid is None or args.save_dir is None):
        parser.error("--pid and --save-dir are required when running the game")
    if args.prompt_key:
        if args.resume or args.postmatch:
            manifest = read(ROOT / "runs" / "campaigns" / name_ok(args.name) / "manifest.json")
            spec = None
            if args.switch_model:
                path = Path(args.switch_model)
                spec = read(path if path.is_absolute() else ROOT / path)
            config = effective_resumed_config(manifest, spec)
        else:
            config = load_config(args.config)
        keys = set(key_envs(config))
        if args.postmatch:
            historical = manifest["config"]
            keys.update(key_envs(historical))
            for switch in manifest.get("model_switches", []):
                historical = apply_model_switch(historical, switch["spec"])
                keys.update(key_envs(historical))
        for key in sorted(keys):
            if not os.environ.get(key):
                from model_client import api_key_from_environment
                value = api_key_from_environment(key)
                if value:
                    os.environ[key] = value
            if not os.environ.get(key):
                os.environ[key] = getpass.getpass(f"{key} (hidden): ")
    if args.postmatch:
        if args.switch_model or args.provider_check:
            parser.error("--postmatch reuses recorded providers and does not perform provider checks")
        manifest = complete_audience(args.name, through_turn=args.turns)
    else:
        manifest = run_campaign(args.name, args.config, args.pid, args.save_dir,
                                resume=args.resume, through_turn=args.turns, provider_check=args.provider_check,
                                switch_model=args.switch_model, switch_reason=args.switch_reason)
    print(json.dumps({"status": manifest["status"], "turns": len(manifest["turns"]),
                      "elapsed_seconds": manifest.get("elapsed_seconds"), "usage": manifest["usage"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
