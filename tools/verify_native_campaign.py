"""Offline audit of recorded native campaigns; no game/API calls."""
from __future__ import annotations
import native_military_access_revoke_actions as access_revoke
import native_diplomatic_guarantee_revoke as guarantee
import native_diplomatic_guarantee_create as guarantee_create
import native_diplomatic_improve_relations as improve_relations
import native_justification_actions as justification
import native_division_template_actions as templates
import native_recruitment_actions as recruitment
import native_logistics_construction_actions as logistics
import native_division_template_edit_actions as template_edit

import argparse
from collections import Counter
import copy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from campaign import (ROOT, apply_model_switch, config_digest, model_slot_fingerprints, model_usage, name_ok,
                      switch_fingerprint_list, validate_switch_spec)
from model_trial import (NATIVE_BRIEF_V1, NATIVE_BRIEF_V2, NATIVE_BRIEF_V3, NATIVE_BRIEF_V4, NATIVE_BRIEF_V5, NATIVE_BRIEF_V6, native_projection_schedule, native_projection_version,
                         versioned_native_brief, native_public_self_context, NATIVE_PUBLIC_SELF_NOTICE)
from model_trial import compact_native_context, decision_private_context, digest, fit_player_prompt, match_identity_repair_messages, normalize_request, private_context, validate_trial_request
from native_capture import SUPPORTED_BUILDS
import native_army_actions as army_org
import native_army_receipts as army_receipts
import native_army_tree_actions as army_tree
import native_army_ef_actions as army_ef
import native_air_navy_actions as sea_air
import native_trade_actions as trade
import native_trade_backend as trade_backend
import native_advisor_actions as advisor
import native_diplomacy_actions as diplomacy_actions
import native_garrison_support_actions as support
import native_conditional_peace_actions as surrender
from native_game import BILATERAL_ACTIONS, BILATERAL_MODULES, BILATERAL_SENDS, DIPLOMATIC_RELATION_ACTIONS
from native_observation import IDENTITY, _digest as observation_digest, build_observation, to_native_plan
import native_production_backend as production_backend
import native_production_active_naval_actions as active_naval
from native_turn import (NativeTurn, MOVEMENT_KINDS, GROUP_KIND, STOP_KIND, DIPLOMATIC_BASELINE_SAVES,
                         GUARANTEE_EFFECT_MODULES, action_commands, action_units,
                         action_arrival, member_actions, stop_receipt_verified, stop_status)
from native_pacing import select_step_hours, validate_policy
from story_channels import (check_public_asides, interview_messages, project_interview_answer,
                            public_commentary_messages, public_context, public_source_ids)
from showrunner import check_history, check_intent, check_replies, ledger, player_prompt_limits, visible_promises
from verify_campaign import Audit, audit_episode, audit_model

NATIVE_POST_PREFIXES = ("construction_enqueue_province_post ", "port_cancel_post ", "railway_post ", "railway_cancel_post ","normalPost ", "naval_model_post ", "naval_remove_post ", "change_post ", "trade_post ","line_add_post ", "line_model_post ", "line_remove_post ", "factories_post ", "priority_post ", "law_post ", "construction_priority_post ", "construction_remove_post ", "construction_enqueue_state_post ", "set_post ", "drop_post ", "post ", "post_", "air_post ", "air_region_post ", "navy_post ", "navy_regions_post ")


def file_hash(path):
    value = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1048576), b""):
            value.update(block)
    return value.hexdigest()


def audit_model_switches(audit, manifest):
    """Validate the recorded provider switch ledger; return the effective configs a record may use."""
    switches = manifest.get("model_switches", [])
    if not switches:
        return []
    steps, config, ok = [], manifest["config"], True
    for record in switches:
        ok = (ok and isinstance(record, dict) and record.get("schema") == "iron.model-switch.v1"
              and isinstance(record.get("reason"), str) and isinstance(record.get("source"), str)
              and isinstance(record.get("applied_at"), str) and type(record.get("first_affected_turn")) is int)
        try:
            expected_from = switch_fingerprint_list(model_slot_fingerprints(config))
            spec = validate_switch_spec(record.get("spec", {}) if isinstance(record, dict) else {})
            config = apply_model_switch(config, spec)
            expected_to = switch_fingerprint_list(model_slot_fingerprints(config))
        except ValueError:
            audit.add("model_switch_ledger", False)
            return []
        ok = ok and switch_fingerprint_list(record.get("from", {})) == expected_from \
            and switch_fingerprint_list(record.get("to", {})) == expected_to
        steps.append({"applied_at": record["applied_at"], "config": config})
    audit.add("model_switch_ledger", ok)
    return steps if ok else []


def effective_config_at(steps, config, started_at):
    """The model configuration effective when a call started; switch boundaries follow recorded timestamps."""
    chosen = config
    for step in steps:
        if started_at and step["applied_at"] <= started_at:
            chosen = step["config"]
    return chosen


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))




def response(record):
    return record.get("normalized_response", record["response"])


def audit_clock(audit, initial, hours, index, native, captured, entry, prefix, *, start_raw=None):
    from player_change_review import BOUNDARY
    start = initial + hours * (index - 1) if start_raw is None else start_raw
    elapsed = native.get("step_hours")
    valid = type(elapsed) is int and 0 < elapsed <= hours
    early = native.get("early_end")
    if valid and elapsed < hours:
        details = early if isinstance(early, dict) else {}
        state, clock = details.get("state") or {}, details.get("clock") or {}
        valid = (isinstance(early, dict) and early.get("reason") in {"war_changed", "public_state_changed", BOUNDARY}
                 and early.get("remaining_budget_hours") == hours - elapsed
                 and state.get("paused") is True and clock.get("paused") is True
                 and clock.get("remaining_hours") == 0 and state.get("date_raw") == native.get("date_raw")
                 and state.get("played_index") is not None and state.get("played_index") == state.get("country_index")
                 and not (early.get("details") or {}).get("controller_changed"))
    elif valid:
        valid = not early
    audit.add(prefix + ":exact_cumulative_raw_clock", bool(valid
              and native.get("requested_step_hours") == hours
              and native.get("remaining_budget_hours") == hours - elapsed))
    expected = start + elapsed if type(elapsed) is int else None
    audit.add(prefix + ":matching_final_raw_clock", valid
              and native.get("date_raw") == captured.get("date_raw") == entry.get("final_date_raw") == expected)


def frozen_divisions(tag, snapshot):
    """Rebuild current supplements while retaining exact historical inventory."""
    if "military" in snapshot:
        from native_observation import military_projection
        return military_projection(tag, snapshot, snapshot["divisions"]["units"])[0]
    return [{"id": row["unit_id"], "location": row["province"], "path": row.get("path", [])}
            for row in snapshot["divisions"]["units"]]


def audit_full_stop_candidates(audit, observation, snapshot, show, prefix):
    """Only opted-in campaigns require a complete frozen-snapshot stop menu."""
    if show.get("full_stop_candidates") is not True:
        return
    rebuilt = build_observation(observation["country"], snapshot, observation["match_id"],
                                observation["turn_id"], {}, full_stop_candidates=True)
    audit.add(prefix + ":full_stop_candidates", observation["action_options"].get("division.stop")
              == rebuilt["action_options"].get("division.stop"))


def audit_management(audit, observation, snapshot, config, prefix, *, plan=None):
    """Rebuild only the opt-in management contract from the frozen capture."""
    if config.get("enable_management_actions") is not True:
        return
    from native_game import MANAGEMENT_FIELDS, management_snapshot
    import native_occupation_actions as occupation
    label = prefix + ":management"
    try:
        blocks = snapshot["management_native"]
        if not isinstance(blocks, dict): raise ValueError("management blocks must be an object")
        control = snapshot["control"].get("state", snapshot["control"])
        tag = observation["country"]
        scopes = {module: config.get(domain.SCOPE, {}).get(tag, []) for module, domain in BILATERAL_MODULES.items()}
        if any((module in blocks) != bool(peers) for module, peers in scopes.items()):
            raise ValueError("Bilateral capture differs from the actor's configured opt-in")
        if scopes[surrender.MODULE] and config.get("native_peace_review") is not True:
            raise ValueError("Conditional peace captures require the existing peace agenda")
        for module, block in blocks.items():
            raw = block.get("state")
            state = management_snapshot(module, raw) if isinstance(raw, dict) else None
            if state and (state.get("country") != observation["country"]
                          or state.get("date_raw") != control["date_raw"]
                          or state.get("paused") is not True):
                raise ValueError("native management snapshot identity/date is not frozen")
            if module in scopes:
                if (not state or state["actor_index"] != control["country_index"]
                        or set(state["pairs"]) != set(scopes[module])
                        or any(row["sender"] != peer or row["sender_index"] != pair["peer_index"]
                               for peer, pair in state["pairs"].items() for row in pair["pending"])):
                    raise ValueError("Bilateral observation includes data outside own configured peers")
            if module == occupation.MODULE:
                scope = config.get(occupation.SCOPE, {})
                subject_scope = config.get(occupation.subjects.SCOPE, {})
                if ((tag not in scope and tag not in subject_scope) or not state
                        or state.get("actor_index") != control["country_index"]
                        or set(state.get("targets", {})) != set(scope.get(tag, []))
                        or (state.get("subject_only") is True) != (tag not in scope)):
                    raise ValueError("occupation baseline is outside the configured country scope")
                subject_state = state.get("subjects", {})
                if (("subjects" in state) != (tag in subject_scope)
                        or set(subject_state.get("release", {})) != set(subject_scope.get(tag, {}).get("release", []))
                        or subject_state.get("promotion", {}).get("overlord") != subject_scope.get(tag, {}).get("overlord")):
                    raise ValueError("release or promotion baseline is outside the configured subject scope")
        rebuilt = build_observation(observation["country"], snapshot, observation["match_id"],
                                    observation["turn_id"], {}, enable_management_actions=True)
    except (ValueError, RuntimeError, KeyError, TypeError) as error:
        audit.add(label + ":valid_frozen_binding", False, detail=str(error))
        return
    audit.add(label + ":valid_frozen_binding", True)
    for field in ("management_native", "management_candidate_coverage", "management_order_constraints"):
        audit.add(label + ":frozen_" + field, observation.get(field) == rebuilt.get(field))
    audit.add(label + ":frozen_candidates", all(
        observation.get("action_options", {}).get(kind, []) == rebuilt["action_options"].get(kind, [])
        for kind in MANAGEMENT_FIELDS))
    if plan is not None:
        selected = any(action.get("kind") in MANAGEMENT_FIELDS for country in plan.get("countries", [])
                       for action in country.get("actions", []))
        flag = plan.get("enable_management_actions", False)
        audit.add(label + ":native_plan_flag", type(flag) is bool and flag == selected)


def audit_capture(audit, directory, tags, expected, identity, prefix, *, information=None):
    manifest = audit.read(directory / "capture.json", prefix + ":manifest")
    if manifest is None:
        return None
    world = manifest.get("world", {})
    expected_hash = SUPPORTED_BUILDS.get(world.get("build"))
    audit.add(prefix + ":native_identity_date", manifest.get("schema") == "iron.native-capture.v1"
              and manifest.get("date_raw") == expected and all(manifest.get(k) == v for k, v in identity.items())
              and expected_hash is not None and world.get("sha256") == expected_hash)
    values = {}
    for filename in ("snapshots.json", "world.json", "observations.json"):
        path = directory / filename
        values[filename] = audit.read(path, prefix + ":" + filename)
        inventory = manifest.get("files", {}).get(filename, {})
        audit.add(prefix + ":hash:" + filename, path.is_file() and inventory.get("bytes") == path.stat().st_size
                  and inventory.get("sha256") == file_hash(path))
    snapshots, world = values["snapshots.json"], values["world.json"]
    if snapshots is not None and world is not None:
        audit.add(prefix + ":same_frozen_world", set(snapshots) == set(tags) and world.get("date_raw") == expected
                  and bool(world.get("states")) and bool(world.get("provinces"))
                  and all(snapshots[tag]["control"]["date_raw"] == snapshots[tag]["state_date_raw"] == expected
                          and snapshots[tag]["control"].get("paused") is True
                          and snapshots[tag]["control"].get("ai_enabled") is False for tag in tags))
    observations = values["observations.json"]
    if snapshots is not None and observations is not None:
        from native_air_superiority import COLLECTION, TARGETS, project
        for tag in tags:
            selected = (information or {}).get(tag, {}).get(TARGETS)
            snapshot = snapshots.get(tag, {})
            raw = snapshot.get("information_native_inputs", {}).get("air_superiority_native")
            info = (observations.get(tag, {}).get("information_context") or {})
            if selected is None and raw is None and COLLECTION not in info:
                continue

            def air_binding():
                return (selected is not None and snapshot["control"]["tag"] == tag
                        and snapshot["control"]["played_index"] == snapshot["control"]["country_index"]
                        and project(raw, tag, expected, expected_regions=selected) == info.get(COLLECTION))

            binding = audit.section(prefix + ":air_scope:" + tag, air_binding)
            audit.add(prefix + ":air_projection:" + tag, binding is True)
        import native_air_region_coverage as air_coverage
        for tag in tags:
            selected = (information or {}).get(tag, {}).get(air_coverage.TARGETS)
            snapshot = snapshots.get(tag, {})
            raw = snapshot.get('information_native_inputs', {}).get(air_coverage.INPUT)
            rows = (observations.get(tag, {}).get('information_context') or {}).get(air_coverage.COLLECTION)
            if selected is None and raw is None and rows is None:
                continue

            def coverage_binding():
                control = snapshot['control']
                return (selected is not None and control['tag'] == tag and control['paused'] is True
                        and control['played_index'] == control['country_index']
                        and air_coverage.project(raw, tag, expected, expected_wings=selected,
                                                 native_air=snapshot['air']) == rows)

            binding = audit.section(prefix + ':air_coverage_scope:' + tag, coverage_binding)
            audit.add(prefix + ':air_coverage_projection:' + tag, binding is True)
        import native_air_telemetry as air_telemetry
        for tag in tags:
            selected = (information or {}).get(tag, {}).get(air_telemetry.TARGETS)
            snapshot = snapshots.get(tag, {})
            raw = snapshot.get('information_native_inputs', {}).get(air_telemetry.INPUT)
            rows = (observations.get(tag, {}).get('information_context') or {}).get(air_telemetry.COLLECTION)
            if selected is None and raw is None and rows is None:
                continue

            def telemetry_binding():
                control = snapshot['control']
                return (selected is not None and control['tag'] == tag and control['paused'] is True
                        and control['played_index'] == control['country_index']
                        and air_telemetry.project(raw, tag, expected, expected_wings=selected,
                                                  native_air=snapshot['air']) == rows)

            binding = audit.section(prefix + ':air_telemetry_scope:' + tag, telemetry_binding)
            audit.add(prefix + ':air_telemetry_projection:' + tag, binding is True)
        import native_air_combat_report as air_combat
        for tag in tags:
            selected = (information or {}).get(tag, {}).get(air_combat.TARGETS)
            snapshot = snapshots.get(tag, {})
            raw = snapshot.get('information_native_inputs', {}).get(air_combat.INPUT)
            rows = (observations.get(tag, {}).get('information_context') or {}).get(air_combat.COLLECTION)
            if selected is None and raw is None and rows is None:
                continue

            def report_binding():
                control = snapshot['control']
                if (selected is None or control['tag'] != tag or control['paused'] is not True
                        or control['played_index'] != control['country_index'] or not isinstance(rows, list)):
                    return False
                totals = [{key: value for key, value in row.items() if key != 'latest_own_recorded_sortie'}
                          for row in rows]
                if air_combat.chart_rows(raw, tag, expected, expected_regions=selected) != totals:
                    return False
                return all('latest_own_recorded_sortie' in row and (
                    row['latest_own_recorded_sortie'] is None or
                    0 < row['latest_own_recorded_sortie']['time_raw'] <= expected) for row in rows)

            binding = audit.section(prefix + ':air_combat_scope:' + tag, report_binding)
            audit.add(prefix + ':air_combat_chart_projection:' + tag, binding is True)
        import native_visible_contacts as contacts
        for tag in tags:
            selected = (information or {}).get(tag, {}).get(contacts.TARGETS)
            snapshot = snapshots.get(tag, {})
            raw = snapshot.get('information_native_inputs', {}).get(contacts.INPUT)
            rows = (observations.get(tag, {}).get('information_context') or {}).get(contacts.COLLECTION)
            if selected is None and raw is None and rows is None:
                continue

            def contacts_binding():
                control = snapshot['control']
                if (selected is None or control['tag'] != tag
                        or control['played_index'] != control['country_index'] or not isinstance(rows, list)):
                    return False
                projected = contacts.project(raw, tag, expected, expected_provinces=selected)
                if len(projected) != len(rows):
                    return False
                for current, actual in zip(projected, rows):
                    last = actual.get('last_confirmed')
                    if current['availability'] == 'unknown' and last is not None:
                        if (set(last) != {'date_raw', contacts.LOWER_BOUND} or type(last['date_raw']) is not int
                                or not 0 < last['date_raw'] < expected or not contacts._amount(last[contacts.LOWER_BOUND])):
                            return False
                        current['last_confirmed'] = last
                return projected == rows

            verified = audit.section(f'{prefix}:land_contact_scope:{tag}', contacts_binding)
            audit.add(f'{prefix}:land_contact_projection:{tag}', verified is True)
        from own_native_logistics import (HUB_INPUT, HUB_TARGETS, supply_hub_rows,
                                          AVAILABILITY_INPUT, AVAILABILITY_TARGETS, supply_availability_rows)
        for tag in tags:
            snapshot = snapshots.get(tag, {})
            info = (observations.get(tag, {}).get('information_context') or {})
            for input_key, targets_key, project_supply in (
                (HUB_INPUT, HUB_TARGETS, supply_hub_rows),
                (AVAILABILITY_INPUT, AVAILABILITY_TARGETS, supply_availability_rows),
            ):
                selected = (information or {}).get(tag, {}).get(targets_key)
                raw = snapshot.get('information_native_inputs', {}).get(input_key)
                rows = info.get('logistics', {}).get('query_collections', {}).get(input_key)
                if selected is None and raw is None and rows is None:
                    continue

                def supply_binding():
                    control = snapshot['control']
                    return (selected is not None and control['tag'] == tag
                            and control['played_index'] == control['country_index']
                            and project_supply(raw, tag, expected, expected_provinces=selected) == rows)

                verified = audit.section(f'{prefix}:{targets_key}_scope:{tag}', supply_binding)
                audit.add(f'{prefix}:{targets_key}_projection:{tag}', verified is True)
        from native_division_equipment import COLLECTION as EQ, TARGETS as EQ_TARGETS, INPUT as EQ_INPUT, project as equipment
        from parse_save import load_save
        import own_railway_topology as railway

        railway_saves = {}

        def railway_binding(tag, snapshot, enabled, raw, rows):
            if enabled is not True:
                return False
            source = snapshot["military"]["source"]
            save_path = source["path"]
            if save_path not in railway_saves:
                railway_saves[save_path] = load_save(Path(save_path), (), logistics=True)
            parsed = railway_saves[save_path]
            control = snapshot["control"]
            return (source["kind"] == "matching_text_save" and source["date"] == parsed["date"] == snapshot["date"]
                    and control["tag"] == tag and control["played_index"] == control["country_index"]
                    and railway.project(parsed, raw, tag, expected, native_world=world) == rows)

        for tag in tags:
            enabled = (information or {}).get(tag, {}).get(railway.TARGETS)
            snapshot = snapshots.get(tag, {})
            raw = snapshot.get("information_native_inputs", {}).get(railway.INPUT)
            info = observations.get(tag, {}).get("information_context") or {}
            rows = info.get("logistics", {}).get("query_collections", {}).get(railway.TARGETS)
            if enabled is True or raw is not None or rows is not None:
                verified = audit.section(prefix + ':railway_network_scope:' + tag,
                                         lambda: railway_binding(tag, snapshot, enabled, raw, rows))
                audit.add(prefix + ':railway_network_projection:' + tag, verified is True)
        save_cache = {}

        def equipment_binding(tag, snapshot, selected, raw, rows):
            if selected is None:
                return False
            military = snapshot["military"]
            save = military["source"]["path"]
            if save not in save_cache:
                wanted = [t for t in tags if EQ_TARGETS in (information or {}).get(t, {})]
                save_cache[save] = load_save(Path(save), wanted)
            frozen = save_cache[save]
            control = snapshot["control"]
            return (control["tag"] == tag and control["played_index"] == control["country_index"]
                    and frozen["date"] == snapshot["date"]
                    and equipment(raw, tag, expected, frozen["countries"][tag], {r["id"] for r in military["divisions"]},
                                  expected_ids=selected) == rows)

        for tag in tags:
            selected = (information or {}).get(tag, {}).get(EQ_TARGETS)
            snapshot = snapshots.get(tag, {})
            raw = snapshot.get("information_native_inputs", {}).get(EQ_INPUT)
            info = (observations.get(tag, {}).get("information_context") or {})
            if selected is None and raw is None and EQ not in info:
                continue
            verified = audit.section(prefix + ":equipment_scope:" + tag,
                                     lambda: equipment_binding(tag, snapshot, selected, raw, info.get(EQ)))
            audit.add(prefix + ":division_equipment_projection:" + tag, verified is True)
    return {"manifest": manifest, "snapshots": snapshots, "world": world, "observations": observations}


def audit_sealed(audit, trial, observed, decisions, result, prefix, limit):
    requests = {}
    reviews = {row["country"]: row for row in decisions.get("referee", {}).get("reviews", [])}
    audit.add(prefix + ":five_referee_approvals", decisions.get("status") == "approved" and set(reviews) == set(observed))
    for tag, observation in observed.items():
        label = prefix + ":sealed:" + tag
        sealed = audit.read(trial / "private_decisions" / (tag + ".json"), label)
        executed = audit.read(trial / "requests" / (tag + ".json"), label + ":request")
        call = audit.read(trial / "model_calls" / ("decision_" + tag + ".json"), label + ":call")
        if sealed is None or executed is None or call is None:
            continue
        validate_trial_request(sealed, observation, limit)
        review = reviews.get(tag, {})
        flattened = normalize_request(call["response"], allow_review=bool(observation.get("review_options_hours")))
        original = normalize_request(call["response"], allow_review=bool(observation.get("review_options_hours")), observed=observation)
        fields = [key for key in IDENTITY if flattened.get(key) != original.get(key)]
        if fields or "identity_whitespace_projection" in call:
            audit.add(label + ":identity_whitespace_receipt", call.get("identity_whitespace_projection") == {
                "method": "observation_identity_whitespace.v1", "fields": fields})
        if call.get("match_identity_repair"):
            repair_label = "decision_" + tag + "_match_identity_repair1"
            repair = audit.read(trial / "model_calls" / (repair_label + ".json"), label + ":match_identity_repair")
            if repair is not None:
                confirmed = normalize_request(repair["response"], allow_review=bool(observation.get("review_options_hours")))
                audit.add(label + ":same_model_match_identity_confirmation",
                          call["match_identity_repair"] == repair_label and original.get("match_id") != observation["match_id"]
                          and all(original.get(key) == observation[key] for key in IDENTITY if key != "match_id")
                          and repair.get("country") == tag and repair.get("phase") == "decision_identity_repair"
                          and repair["messages"] == match_identity_repair_messages(original, observation)
                          and repair["metadata"].get("requested_model") == call["metadata"].get("requested_model")
                          and confirmed == {**original, "match_id": observation["match_id"]})
                original = confirmed
        if call.get('observation_id_repair'):
            from model_trial import observation_id_copy_error, observation_id_repair_messages
            repair_label = 'decision_' + tag + '_observation_id_repair1'
            repair = audit.read(trial / 'model_calls' / (repair_label + '.json'), label + ':observation_id_repair')
            if repair is not None:
                confirmed = normalize_request(repair['response'], allow_review=bool(observation.get('review_options_hours')))
                audit.add(label + ':same_model_observation_id_copy_confirmation',
                          call['observation_id_repair'] == repair_label and observation_id_copy_error(original, observation)
                          and repair.get('country') == tag and repair.get('phase') == 'decision_identity_repair'
                          and repair['messages'] == observation_id_repair_messages(original, observation)
                          and repair['metadata'].get('requested_model') == call['metadata'].get('requested_model')
                          and confirmed == {**original, 'observation_id': observation['observation_id']})
                original = confirmed
        if call.get('observation_id_confirmation'):
            from model_trial import observation_id_copy_error, observation_id_confirmation_messages
            repair_label = 'decision_' + tag + '_observation_id_confirm1'
            repair = audit.read(trial / 'model_calls' / (repair_label + '.json'), label + ':observation_id_confirmation')
            if repair is not None:
                audit.add(label + ':same_model_confirms_observation_id_only',
                          call['observation_id_confirmation'] == repair_label and observation_id_copy_error(original, observation)
                          and repair.get('country') == tag and repair.get('phase') == 'decision_identity_repair'
                          and repair['messages'] == observation_id_confirmation_messages(original, observation)
                          and repair['metadata'].get('requested_model') == call['metadata'].get('requested_model')
                          and repair['response'] == {'confirmed': True} and type(repair['response'].get('confirmed')) is bool)
                original = {**original, 'observation_id': observation['observation_id']}
        from battle_stop_selection import bind
        original = bind(original, observation)
        audit.add(label + ":unchanged_model_referee_execution", original == sealed == executed == result.get("requests", {}).get(tag)
                  and review.get("approved") is True and review.get("request_sha256") == digest(sealed)
                  and decisions.get("request_hashes", {}).get(tag) == digest(sealed))
        requests[tag] = sealed
    return requests


def projected_history(rows):
    """Restore native_brief aliases before applying the established route checks."""
    return [{"private_decision": row.get("own_decision") or {},
             "private_intent": row.get("own_intent") or {},
             "private_diplomacy": row.get("own_private_diplomacy") or {}} for row in rows]


def audit_scenario_war(audit, phase_dir, spec, identity, date_raw, tags, captured, prefix, *, root_journals=None):
    """A director preset has its own journal and counts, never an AI sealed action."""
    from show_context import native_date_hours
    from native_checkpoint import checkpoint_date
    phase_dir = Path(phase_dir)
    phase = audit.read(phase_dir / 'phase.json', prefix + ':scenario_war_phase')
    if phase is None:
        return 0, None
    source = 'user_authorized_director_preset'
    audit.add(prefix + ':scenario_war_identity_and_authority',
              spec is not None and phase.get('spec') == spec and phase.get('source') == source
              and phase.get('status') == 'completed' and date_raw >= native_date_hours(spec['date'])
              and phase.get('date_raw') == date_raw and all(phase.get(k) == v for k, v in identity.items()))
    actor, target, rid = spec['actor'], spec['target'], phase['request_prefix']
    records = {p.stem: read(p) for p in (phase_dir / 'native_requests').glob('*.json')}
    for key, row in records.items():
        intent, receipt = row.get('intent', {}), row.get('receipt', {})
        audit.add(prefix + ':scenario_journal:' + key,
                  intent.get('request_id') == key and all(intent.get(k) == v for k, v in identity.items())
                  and row.get('status') == 'received' and receipt.get('id') == key and receipt.get('ok') is True
                  and receipt.get('thread_id') is not None and receipt.get('thread_id') == receipt.get('main_thread_id')
                  and isinstance(receipt.get('result'), dict) and receipt['result'].get('ok') is True)
    def result(suffix, operation, payload):
        row = records.get(rid + suffix, {})
        audit.add(prefix + ':scenario_request:' + suffix, row.get('intent', {}).get('operation') == operation
                  and row.get('intent', {}).get('payload') == payload)
        return row.get('receipt', {}).get('result', {})
    controls = {tag: result('.initial.' + tag, 'native_control_v1', 'status ' + tag).get('state', {}) for tag in tags}
    initial = [tag for tag, state in controls.items() if state.get('played_index') == state.get('country_index')]
    audit.add(prefix + ':scenario_paused_frozen_control', len(initial) == 1 and all(
        state.get('paused') is True and state.get('date_raw') == date_raw and state.get('tag') == tag
        for tag, state in controls.items()))
    allowed = {rid + '.initial.' + tag for tag in tags} | {rid + '.before'}
    if len(initial) == 1 and initial[0] != actor:
        for suffix, old, new in (('.switch', initial[0], actor), ('.restore', actor, initial[0])):
            control = result(suffix, 'native_control_v1', f'tag {old} {new}').get('state', {})
            audit.add(prefix + ':scenario_control_effect:' + suffix, control.get('tag') == new
                      and control.get('date_raw') == date_raw and control.get('paused') is True
                      and control.get('played_index') == control.get('country_index'))
        allowed |= {rid + '.switch', rid + '.restore'}
    before = result('.before', 'native_diplomacy_v2', f'read {actor} {target}')
    audit.add(prefix + ':scenario_original_war_read', phase.get('before') == before
              and before.get('actor') == actor and before.get('date_raw') == date_raw and before.get('paused') is True
              and before.get('actor_index') == controls.get(actor, {}).get('country_index')
              and before.get('played_index') == before.get('actor_index'))
    expected_posts = 0 if before.get('at_war') is True else 1
    if expected_posts:
        goals = result('.goals', 'native_diplomacy_v2', 'goals ' + actor)
        candidates = [g for g in goals.get('goals', []) if g.get('actor_index') == before.get('actor_index')
                      and g.get('recipient_index') == before.get('recipient_index') and g.get('available') is True]
        handle = phase.get('goal_handle')
        audit.add(prefix + ':scenario_unique_owned_goal', len(candidates) == 1 and candidates[0].get('handle') == handle
                  and goals.get('actor') == actor and goals.get('date_raw') == date_raw and goals.get('paused') is True)
        for suffix, verb, posted in (('.build', 'build_declare', False), ('.post', 'post_declare', True)):
            receipt = result(suffix, 'native_diplomacy_v2', f'{verb} {actor} {target} {handle}')
            frozen = receipt.get('before', {})
            audit.add(prefix + ':scenario_legal_' + verb, phase.get('build' if not posted else 'post') == receipt
                      and receipt.get('actor') == actor and receipt.get('recipient') == target
                      and receipt.get('goal_handle') == handle and receipt.get('constructed_verified') is True
                      and receipt.get('can_execute') is True and receipt.get('posted') is posted
                      and (not posted or receipt.get('queue_accepted') is True)
                      and frozen.get('date_raw') == date_raw and frozen.get('paused') is True
                      and frozen.get('at_war') is False and frozen.get('actor_index') == before.get('actor_index')
                      and frozen.get('recipient_index') == before.get('recipient_index')
                      and frozen.get('played_index') == before.get('actor_index'))
        allowed |= {rid + '.goals', rid + '.build', rid + '.post'}
    after_ids = sorted((key for key in records if key.startswith(rid + '.after') and key[len(rid + '.after'):].isdigit()),
                       key=lambda key: int(key[len(rid + '.after'):]))
    audit.add(prefix + ':scenario_independent_war_read_inventory', bool(after_ids) and after_ids == [rid + '.after' + str(i) for i in range(1, len(after_ids) + 1)])
    for key in after_ids:
        after = result(key[len(rid):], 'native_diplomacy_v2', f'read {actor} {target}')
        audit.add(prefix + ':scenario_same_date_read:' + key, after.get('date_raw') == date_raw
                  and after.get('paused') is True and after.get('actor') == actor
                  and after.get('actor_index') == before.get('actor_index')
                  and after.get('recipient_index') == before.get('recipient_index'))
    after = records.get(after_ids[-1], {}).get('receipt', {}).get('result', {}) if after_ids else {}
    audit.add(prefix + ':scenario_independent_war_effect', phase.get('after') == after and after.get('at_war') is True
              and after.get('shared_war_relation_count', 0) > 0)
    allowed |= set(after_ids)
    posts = [row for row in records.values() if native_post_intent(row.get('intent', {}))]
    audit.add(prefix + ':scenario_only_original_order_once', set(records) == allowed and len(posts) == expected_posts
              and phase.get('posted_by_preset') is bool(expected_posts))
    notice = {'actor': actor, 'target': target, 'date_raw': date_raw, 'at_war': True,
              'source': source if expected_posts else 'already_at_war'}
    audit.add(prefix + ':scenario_public_notice', phase.get('public_notice') == notice)
    checkpoint = audit.read(phase_dir / 'checkpoint' / 'checkpoint.json', prefix + ':scenario_checkpoint')
    if checkpoint is not None:
        save = Path(checkpoint.get('path', ''))
        date = captured['snapshots'][actor]['date']
        audit.add(prefix + ':scenario_normal_checkpoint', all(checkpoint.get(k) == v for k, v in identity.items())
                  and checkpoint.get('expected_date') == date and checkpoint.get('file_verified') is True
                  and checkpoint.get('receipt', {}).get('ok') is True and save.is_file()
                  and (save.stat().st_size == checkpoint.get('bytes') if save.is_file() else False)
                  and (checkpoint_date(save) == date if save.is_file() else False))
        saved = (root_journals or {}).get(checkpoint.get('request_id'), {})
        outer = saved.get('receipt', {})
        audit.add(prefix + ':scenario_checkpoint_journal', saved.get('intent', {}).get('payload') == 'save ' + checkpoint.get('basename', '')
                  and saved.get('intent', {}).get('operation') == 'native_control_v1'
                  and all(saved.get('intent', {}).get(k) == v for k,v in identity.items())
                  and saved.get('intent', {}).get('request_id') == checkpoint.get('request_id')
                  and outer.get('id') == checkpoint.get('request_id') and outer.get('ok') is True
                  and outer.get('thread_id') is not None and outer.get('thread_id') == outer.get('main_thread_id')
                  and outer.get('result') == checkpoint.get('receipt'))
        audit.add(prefix + ':scenario_matching_checkpoint_capture', captured['manifest'].get('date_raw') == date_raw
                  and (captured['manifest'].get('restored_country') == initial[0] if len(initial) == 1 else False)
                  and all(Path(row.get('military', {}).get('source', {}).get('path', '')).resolve() == save.resolve()
                          for row in captured['snapshots'].values()))
    audit.add(prefix + ':scenario_capture_war_relation', any(
        {war.get('first'), war.get('second')} == {actor, target} for war in (captured.get('world') or {}).get('public_wars', [])))
    return len(posts), notice


def audit_show_clock_selection(audit, selection, config, index, date_raw, at_war, public_events, remaining_hours, prefix):
    from show_context import select_show_step
    expected = select_show_step(config, index, date_raw, at_war=at_war, public_events=public_events,
                                remaining_hours=remaining_hours)
    audit.add(prefix + ":frozen_adaptive_clock_selection", selection == expected)


def audit_published_activity(audit, trial, result, tags, show, prefix):
    if not show.get("publish_activity_counts"):
        return
    from activity_public import public_activity_event
    if show.get("backstage_gm"):
        issues = [read(p) for p in (Path(trial) / "interface_issues").glob("*.json")]
        expected = public_activity_event(result, tags, mode="adjudication_v1", issues=issues)
    else:
        counts = {tag: len(list((Path(trial) / "interface_issues").glob(tag + ".*.json"))) for tag in tags}
        expected = public_activity_event(result, tags, counts)
    activity = [e for e in result.get("public_events", []) if e.get("kind") == "activity_summary"]
    audit.add(prefix + ":published_activity_exact_counts", activity == [expected])


def audit_observed_show_events(audit, observed, show, prefix, trial=None):
    from show_context import with_show_events, deal_show
    for tag, own in observed.items():
        public = []
        selected = deal_show(show, public, own['turn_id'], list(observed))
        expected = with_show_events(own, selected, public)
        rows = [r for r in own.get("public_board", []) if r.get("source", {}).get("kind") == "show_verified_context"]
        rebuilt = [r for r in expected.get("public_board", []) if r.get("source", {}).get("kind") == "show_verified_context"]
        audit.add(prefix + ":frozen_verified_show_events:" + tag, rows == rebuilt)


def audit_show_ledgers(audit, trial, show, observed, public, calls, tags, prefix):
    """Rebuild opted-in ledgers and each prompt from actual visible public records."""
    from show_context import deal_show, with_show_events
    from negotiation_state import rebuild_state, export_summary
    from showrunner import check_message
    turn_id = observed[tags[0]]["turn_id"]
    deal_mode = show.get("deal_gavel") and show.get("review_mode") != "tactical"
    if deal_mode:
        numbers = range(1, 4)
        if show.get("optional_public_speech"):
            floor = audit.read(trial / "public_floor.json", prefix + ":deal_public_floor")
            numbers = [row["round"] for row in floor.get("rounds", [])] if isinstance(floor, dict) else []
        for number in numbers:
            visible = [row for row in public if row["round"] < number]
            expected = deal_show(show, visible, turn_id, tags)["public_deals"]
            actual = audit.read(trial / "public_deal_rounds" / f"r{number-1}.json", prefix + f":deal_round_{number}")
            audit.add(prefix + f":frozen_deal_round_{number}", actual == expected)
        state = rebuild_state(show.get("deal_history", []) + [{"turn_id": turn_id, "public_diplomacy": public}],
                              tags, capabilities=show.get("deal_capabilities"), current_turn=turn_id, priced_deals=show.get("priced_deals",False),topic_refusals=show.get("topic_refusals",False))
        audit.add(prefix + ":rebuilt_negotiation_state", audit.read(trial / "negotiation_state.json") == state)
        audit.add(prefix + ":rebuilt_public_deals", audit.read(trial / "public_deals.json") == export_summary(state))
        for row in public:
            value = {k: v for k, v in row.items() if k not in ("round", "id", "visibility", "source_kind")}
            # Aside provenance is checked against each actual prompt below.
            value.pop("public_asides", None)
            check_message(value, row["country"], tags, turn_id, deal_gavel=True, priced_deals=show.get("priced_deals",False),topic_refusals=show.get("topic_refusals",False))
    for label, record in calls.items():
        phase, tag = record.get("phase"), record.get("country")
        if tag not in tags or phase not in ("intent", "diplomacy", "private", "reply", "decision", "native_request", "player_tools"):
            continue
        messages = record.get("base_messages", record["messages"])
        payload = json.loads(messages[1]["content"])
        if phase == "intent":
            visible = []
        elif phase == "diplomacy":
            number = int(label.split("_")[1]) if label.split("_")[1].isdigit() else 1
            visible = [row for row in public if row["round"] < number]
        else:
            visible = public
        derived_show = deal_show(show, visible, turn_id, tags)
        if deal_mode:
            audit.add(prefix + ":prompt_public_deals:" + label, payload.get("public_deals") == derived_show["public_deals"])
        board = payload.get("public_board", payload.get("own_observation", {}).get("public_board", []))
        if phase == "diplomacy" and show.get("strict_public_context"):
            from show_context import project_show_event
            expected_rows = with_show_events(observed[tag], derived_show, visible).get("public_board", [])
            expected_rows = [project_show_event(row) for row in expected_rows if row.get("source", {}).get("kind") == "show_verified_context"]
            actual_rows = [row for row in board if row.get("source", {}).get("kind") == "show_verified_context"]
            audit.add(prefix + ":verified_show_events:" + label, actual_rows == expected_rows)
        if record.get("deal_repair"):
            audit_deal_repair(audit, record, calls, derived_show, visible, turn_id, tags, prefix + ":" + label)
    linked = {row.get("deal_repair", {}).get("model_call") for row in calls.values() if isinstance(row.get("deal_repair"), dict)}
    repairs = {label for label, row in calls.items() if row.get("phase") == "public_deal_repair"}
    audit.add(prefix + ":deal_repair_call_inventory", repairs == linked
              and len(linked) == sum(isinstance(row.get("deal_repair"), dict) for row in calls.values()))


def audit_deal_repair(audit, record, calls, show, public, turn_id, tags, label):
    from showrunner import check_message
    from show_context import validate_deal_response
    receipt = record.get("deal_repair", {})
    repaired = calls.get(receipt.get("model_call"), {})
    try:
        source_payload = json.loads(record.get("messages", [{}, {"content":"{}"}])[1]["content"])
        source_rows = source_payload.get("public_diplomacy", []) + source_payload.get("public_board", []) + source_payload.get("public_host_messages", [])
        for history in source_payload.get("public_history", []):
            source_rows += history.get("public_diplomacy", [])
        sources = {row["id"] for row in source_rows if isinstance(row.get("id"), str)}
        payload = json.loads(repaired["messages"][1]["content"])
        original = payload["original_response"]
        # Existing literal projections are checked against the actual input to
        # the new model call, not falsely equated with the newly spoken answer.
        before = copy.deepcopy(record)
        before.pop("deal_repair", None)
        before["normalized_response"] = original
        audit_annotation(audit, before, calls, label + ":before_reanswer")
        error = None
        try:
            check_message(original, record["country"], tags, turn_id, deal_gavel=True, public_sources=sources, priced_deals=show.get("priced_deals",False),topic_refusals=show.get("topic_refusals",False))
            validate_deal_response(original, show, public, turn_id, tags)
        except ValueError as caught:
            error = str(caught)
        revised = repaired["response"]
        check_message(revised, record["country"], tags, turn_id, deal_gavel=True, public_sources=sources, priced_deals=show.get("priced_deals",False),topic_refusals=show.get("topic_refusals",False))
        validate_deal_response(revised, show, public, turn_id, tags)
        from show_context import deal_repair_messages
        expected_messages = deal_repair_messages(original, error, show["public_deals"], tags, priced_deals=show.get("priced_deals",False),topic_refusals=show.get("topic_refusals",False))
        audit.add(label + ":deal_reanswer_exact_error_and_context", bool(error) and repaired["messages"] == expected_messages
                  and receipt == {"model_call": receipt.get("model_call"), "error": error, "method":"undelivered_public_deal_reanswer.v1"}
                  and record.get("phase") == "diplomacy" and repaired.get("phase") == "public_deal_repair"
                  and repaired.get("country") == record.get("country")
                  and repaired.get("request_config") == record.get("request_config")
                  and revised == response(record))
        if not any(record.get(key) for key in ("annotation_projection", "delivery_projection", "chat_actions_projection", "identity_projection", "identity_whitespace_trimmed", "aside_projection", "audience_asides_projection")):
            audit.add(label + ":deal_reanswer_original_raw", original == record["response"])
    except (KeyError, ValueError, TypeError, IndexError) as error:
        audit.add(label + ":deal_reanswer_valid", False, detail=str(error))


def audit_annotation(audit, record, calls, label):
    if record.get("deal_repair"):
        return  # Audited as a genuine new answer by audit_deal_repair.
    original, normalized = record["response"], response(record)
    routed_original = original
    trimmed = record.get("identity_whitespace_trimmed")
    if trimmed:
        payload = json.loads(record["messages"][1]["content"])
        bound = payload.get("own_observation", {}).get("identity", {}).get("country")
        country = original.get("country")
        audit.add(label + ":country_whitespace_receipt", isinstance(country, str)
                  and country != bound and country.strip() == bound == record.get("country"))
        routed_original = {**original, "country": bound}
        if record.get("phase") == "intent":
            audit.add(label + ":intent_whitespace_only", normalized == routed_original)
            return
    identity = record.get("identity_projection")
    if identity is not None:
        payload = json.loads(record["messages"][1]["content"])
        bound = payload.get("own_observation", {}).get("identity", {}).get("country")
        audit.add(label + ":bound_reply_author_receipt",
                  record.get("phase") == "reply" and "country" not in original
                  and isinstance(original.get("replies"), list) and bound == record.get("country")
                  and identity == {"method": "bound_reply_author.v1", "country": bound})
        routed_original = {"country": bound, **original}

    audience_projection = record.get("audience_asides_projection")
    if audience_projection is not None:
        from story_channels import project_audience_asides
        routed_original, expected_audience = project_audience_asides(routed_original)
        audit.add(label + ":audience_asides_projection_receipt",
                  record.get("phase") == "diplomacy" and audience_projection == expected_audience
                  and "audience_asides" not in normalized)

    def speech(value):
        return {k: value.get(k) for k in ("country", "to", "message")} | {
            "public_asides": value.get("public_asides"),
            "replies": [{k: row.get(k) for k in ("to", "message")} for row in value.get("replies", [])]}

    speech_projection = record.get("speech_projection")
    if speech_projection is not None:
        phase = record.get("phase")
        expected = ({"country": record.get("country"), "to": None, "message": ""} if phase == "private"
                    else {"country": record.get("country"), "replies": []} if phase == "reply"
                    else {"country": record.get("country"), "message": ""})
        audit.add(label + ":speech_projection_receipt",
                  speech_projection.get("method") == "noop_message.v1"
                  and speech_projection.get("raw") == original
                  and isinstance(speech_projection.get("reason"), str)
                  and normalized == expected)
        return

    projection = record.get("annotation_projection")
    delivery = record.get("delivery_projection")
    chat_actions = record.get("chat_actions_projection")
    asides = record.get("aside_projection")
    if projection is not None or delivery is not None or chat_actions is not None or identity is not None or trimmed or asides is not None or audience_projection is not None:
        from communication_annotations import project_commitment_quotes, project_reply_routes
        phase = record.get("phase")
        allowed = ({"country", "replies", "commitments"} if phase == "reply" else
                   {"country", "message", "commitments", "commitments_note"})
        if phase == "private":
            allowed.add("to")
        if phase == "diplomacy":
            allowed.add("public_asides")
            if "public_deals" in json.loads(record["messages"][1]["content"]):
                allowed.add("deals")
                if json.loads(record["messages"][1]["content"])["public_deals"].get("topic_schema"):
                    allowed.add("topic_refusals")
        removed = sorted(set(routed_original) - allowed)
        typed = {key: value for key, value in routed_original.items() if key in allowed}
        if "commitments_note" in typed and typed["commitments_note"] is None:
            typed.pop("commitments_note")
            removed.append("null commitments_note")
        if chat_actions is not None:
            audit.add(label + ":chat_actions_projection_receipt",
                      chat_actions.get("method") == "chat_is_not_execution_envelope.v1"
                      and chat_actions.get("rejected_actions") == original.get("actions"))
        payload = json.loads(record["messages"][1]["content"])
        turn_id = payload.get("own_observation", {}).get("identity", {}).get("turn_id")
        if asides is not None:
            rows = payload.get("public_diplomacy", []) + payload.get("public_board", []) + payload.get("public_host_messages", [])
            for history in payload.get("public_history", []):
                rows += history.get("public_diplomacy", [])
            source_ids = {row["id"] for row in rows if isinstance(row.get("id"), str)}
            kept, rejected = [], []
            raw_asides = typed.get("public_asides", [])
            if not isinstance(raw_asides, list):
                rejected.append({"reason": "Public asides must be a list"})
                raw_asides = []
            for aside in raw_asides:
                try:
                    check_public_asides({"public_asides": kept + [aside]}, payload.get("participants", []), source_ids)
                    kept.append(aside)
                except ValueError as error:
                    rejected.append({"aside": aside, "reason": str(error)})
            audit.add(label + ":aside_projection_from_public_sources", phase == "diplomacy" and bool(rejected) and asides == {"rejected": rejected})
            typed = {**typed, "public_asides": kept}
        routed = typed
        if delivery is not None:
            tag = record.get("country", original.get("country"))
            routed, rejected = project_reply_routes(typed, tag, payload.get("own_private_diplomacy", {}).get("received", []))
            audit.add(label + ":delivery_projection_from_frozen_inbox", phase == "reply" and typed.get("country") == tag
                      and bool(rejected) and delivery == {"method": "current_sender_delivery.v1", "rejected": rejected})
        expected, changes = project_commitment_quotes(routed, turn_id=turn_id) if projection is not None else (routed, [])
        audit.add(label + ":literal_annotation_projection_from_raw",
                  phase in {"diplomacy", "private", "reply"} and (chat_actions is not None or not original.get("actions"))
                  and record.get("annotation_repair") is None and record.get("normalizations", []) == removed
                  and (projection is None or projection == {"method": "literal_commitment_projection.v1", "changes": changes})
                  and normalized == expected and speech(routed) == speech(normalized))
        return

    repair = record.get("annotation_repair")
    if repair is None:
        return
    repaired = calls.get(repair, {})

    def conditions(value):
        return [[{key: promise.get(key) for key in ("to", "due_turn", "due_date_raw", "condition", "predicate", "condition_predicate")}
                 for promise in group.get("commitments", [])] for group in [value] + value.get("replies", [])]

    same_conditions = conditions(original) == conditions(normalized)
    repair_payload = json.loads(repaired.get("messages", [{}, {"content": "{}"}])[1]["content"])
    if repair_payload.get("validation_error") == "A message permits at most three commitments":
        same_conditions = len(normalized.get("commitments", [])) == 3 and all(
            promise in original.get("commitments", []) for promise in normalized["commitments"])
    audit.add(label + ":annotation_preserves_literal_speech", repaired.get("response") == normalized
              and speech(original) == speech(normalized) and same_conditions)


def audit_public_prompt(audit, messages, observation, label, *, host=False, self_context=None, host_show=None):
    """Final prompt must equal the public projection, including nested fields."""
    payload = json.loads(messages[1]["content"])
    reprojection = copy.deepcopy(messages)
    reinput = copy.deepcopy(payload)
    if "public_commitment_memory" in reinput and "own_commitment_memory" not in reinput:
        reinput["own_commitment_memory"] = reinput["public_commitment_memory"]
    reprojection[1]["content"] = json.dumps(reinput, ensure_ascii=False)
    projected = json.loads(public_context(reprojection, observation)[1]["content"])
    if self_context is not None and not host:
        projected['player_private_context'] = self_context
        projected['public_context_notice'] = NATIVE_PUBLIC_SELF_NOTICE
    if host:
        projected.pop("public_speech_format", None)
        if (host_show or {}).get("meeting_prompt_version") == "interest_v1":
            projected["public_context_notice"] = "公开事件与玩家公开说法分开；主持解读不认证玩家主张。"
        projected["visibility"] = "public"
        if projected.get("public_host_messages"):
            projected.pop("public_host_messages")
    audit.add(label + ":final_public_allowlist", payload == projected)
    identity = {key: observation[key] for key in ("match_id", "turn_id", "country", "date", "observation_id")}
    audit.add(label + ":public_own_identity", payload.get("own_observation", {}).get("identity") == identity)
    if host:
        direct = projected.get("public_diplomacy", []) + projected.get("public_board", [])
        for history in projected.get("public_history", []):
            direct += history.get("public_diplomacy", [])
        return {row["id"] for row in direct if isinstance(row.get("id"), str)}
    return public_source_ids(messages, observation)


def audit_performance(audit, trial, config, observed, calls, prefix, switch_steps=()):
    if not config.get("performance", {}).get("enabled"):
        return
    performance = audit.read(trial / "performance.json", prefix + ":performance")
    if performance is None:
        return
    public = read(trial / "public_diplomacy.json")
    tags = config["countries"]
    if config.get("show", {}).get("review_mode") == "tactical":
        audit.add(prefix + ":tactical_no_performance_calls", performance == {
            "schema": "iron.performance.v1", "host": [], "interviews": [], "writeback": False, "review_mode": "tactical"}
            and not any(row.get("phase") in ("public_host", "audience_interview") for row in calls.values()))
        return
    audit.add(prefix + ":performance_no_writeback", performance.get("schema") == "iron.performance.v1"
              and performance.get("writeback") is False)
    skipped_host = (config.get("show", {}).get("optional_public_speech") is True
                    and config.get("show", {}).get("table_host")
                    and not any(row.get("round") == 1 for row in public))
    if skipped_host:
        audit.add(prefix + ":empty_floor_no_host", performance.get("host") == []
                  and "public_host" not in calls and read(trial / "table_host.json") == [])
    elif config["performance"].get("public_host", True):
        call = calls.get("public_host", {})
        table = config.get("show", {}).get("table_host")
        host_input = [row for row in public if row["round"] == 1] if table else public
        host_config = effective_config_at(switch_steps, config, call.get("metadata", {}).get("started_at"))
        host_observation = observed[tags[0]]
        if host_config.get("show", {}).get("native_projection_version") == NATIVE_BRIEF_V6:
            from native_proposal_audit import proposal_base
            host_observation = proposal_base(trial, host_observation)
        host_show = host_config.get("show")
        if any(config.get("show", {}).get(k) for k in ("deal_gavel", "backstage_gm", "war_milestone")):
            host_show = config["show"]
        expected = public_commentary_messages(host_observation, host_input, show=host_show)
        if host_show:
            from show_context import deal_show, with_show_events
            host_observation = with_show_events(host_observation, deal_show(host_show, host_input, host_observation['turn_id'], tags), host_input)
        audit.add(prefix + ":public_host_exact_public_sources", call.get("messages") == expected)
        sources = audit_public_prompt(audit, call["messages"], host_observation, prefix + ":host", host=True, host_show=host_show)
        from story_channels import check_public_commentary, project_public_commentary, public_commentary_projection_receipt
        projected_host, dropped_host = project_public_commentary(call.get("response", {}), sources)
        expected_projection = public_commentary_projection_receipt(call.get("response", {}), dropped_host)
        audit.add(prefix + ":host_projection_receipt", call.get("host_projection") == expected_projection)
        check_public_commentary(projected_host, sources)
        expected_hosts = []
        for index, row in enumerate(projected_host["commentary"]):
            identity = hashlib.sha256(json.dumps(row, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
            expected_hosts.append({"id": "host-" + identity, "visibility": "public", "source_kind": "host_commentary",
                                   "message": row["text"], "refs": [row["ref"]], "index": index})
        audit.add(prefix + ":public_host_literal_response", performance.get("host") == expected_hosts)
        if table:
            audit.add(prefix + ":host_delivered_at_table", read(trial / "table_host.json") == expected_hosts)
    count = config["performance"].get("interviews_per_turn", 1)
    offset = (observed[tags[0]]["turn_id"] - 1) % len(tags)
    interviews = performance.get("interviews", [])
    if count == 0:
        audit.add(prefix + ":zero_configured_interviews", interviews == [] and not any(
            name.startswith("audience_interview_") for name in calls))
        return
    if config.get("audience_timing") == "postmatch" and not interviews and not any(
            name.startswith("audience_interview_") for name in calls):
        audit.add(prefix + ":audience_interviews_pending", None)
        return
    audit.add(prefix + ":interview_rotation", [row.get("country") for row in interviews]
              == [tags[(offset + index) % len(tags)] for index in range(count)])
    for row in interviews:
        tag = row["country"]
        call = calls.get("audience_interview_" + tag, {})
        interview_config = effective_config_at(switch_steps, config, call.get("metadata", {}).get("started_at"))
        expected = interview_messages(observed[tag], read(trial / "private_decisions" / (tag + ".json")), row["question"],
                                      public=public, private=read(trial / "private_diplomacy" / (tag + ".json")),
                                      intent=read(trial / "private_intents" / (tag + ".json")), show=interview_config.get("show"))
        audit.add(prefix + ":interview_exact_own_scope:" + tag, call.get("messages") == expected)
        projected_answer, removed_answer = project_interview_answer(call.get("response", {}), tag)
        audit.add(prefix + ":interview_audience_only:" + tag, row.get("visibility") == "audience_only"
                  and (call.get("response") == {key: row[key] for key in ("country", "answer")}
                       or (call.get("interview_projection") == {"method": "audience_interview_fields.v1", "removed": removed_answer}
                           and projected_answer == {key: row[key] for key in ("country", "answer")})))


def response_ids_status(values):
    if not all(values) or "chatcmpl-0" in values:
        return None
    return len(values) == len(set(values))


def audit_frozen_query(audit, record, observed, label, prefix, projection_version):
    from native_information import query_bundle, information_brief
    payload = json.loads(record["messages"][1]["content"])
    parts = label.split("_")
    phase = parts[1] if len(parts) == 3 else None
    identity = {key: observed[key] for key in IDENTITY}
    queries = record["response"].get("queries")
    audit.add(prefix + ":query_bound:" + label, projection_version == NATIVE_BRIEF_V5
              and phase in ("intent", "decision") and label == "query_" + phase + "_" + observed["country"]
              and record.get("country") == observed["country"]
              and payload.get("own_observation", {}).get("identity") == identity
              and payload.get("own_observation") == information_brief(observed, phase)
              and set(record["response"]) == {"queries"}
              and isinstance(queries, list) and len(queries) <= 3)
    audit.add(prefix + ":query_rebuilt:" + label, record.get("query_results") == query_bundle(observed, queries))


def audit_opt_in_player_guidance(audit, record, observed, show, tags, label):
    """Bind the new military framing to authored settings, including tool calls."""
    military = ((show.get('cooperation_agenda') and show.get('review_mode') != 'tactical')
                or show.get('deployment_objectives'))
    if not military:
        return
    from model_trial import country_messages
    from showrunner import extend_prompt
    phase = 'decision' if record.get('phase') in ('player_tools', 'native_request') else record['phase']
    expected = extend_prompt(country_messages(observed, phase, []), observed, phase, show, tags)[0]['content']
    if show.get('active_player_tools'):
        expected = expected.replace(
            'action_options为空只表示本轮未开放该操作，不代表队列已满或资源不足。',
            'action_options为空表示尚无现成候选，可用本轮已启用的查询/提议构造；不等于功能关闭、队列已满或资源不足。')
    messages = record.get('base_messages', record['messages'])
    audit.add(label + ':military_system', messages[0]['content'] == expected)
    payload = json.loads(messages[1]['content'])
    agenda = show.get('turn_agendas', {}).get(observed['country'], {})
    if phase in ('intent', 'decision') and agenda.get('deployment_objectives'):
        guidance = (' own_turn_agenda.deployment_objectives是本场有截止的正式部署任务，优先于一般内政提醒；'
                    '先核对指定部队的位置与现有路径，选用已启用的军令查询/提议完成部署，科研动作不能代替部署任务。'
                    '现有有效路径不重发，已经到达停驻不重复移动。途中、抵达与完成分开；遇到正常资格拒绝据真实回执调整，'
                    '仍不可行则说明具体阻断及下一步，不能编造已完成。')
        audit.add(label + ':deployment_task', guidance in payload['task'])


def audit_deployment_outcomes(audit, trial, after_dir, after, tags, show, prefix):
    """Recompute post-clock progress from the exact audited after capture."""
    if not show.get('deployment_objectives'):
        return
    from deployment_objectives import build_deployment_objectives
    for tag in tags:
        label = prefix + ':deployment_outcome:' + tag
        record = audit.read(trial / 'deployment_outcomes' / (tag + '.json'), label)
        if record is None:
            continue
        observation = after['observations'][tag]
        expected = {'country': tag, 'date': observation['date'],
                    'source_capture': str(after_dir.resolve()),
                    'objectives': build_deployment_objectives(observation, show['deployment_objectives'])}
        audit.add(label + ':exact_post_clock_evidence', record == expected
                  and observation.get('country') == tag
                  and observation.get('date_raw') == after['manifest']['date_raw'])


def audit_deployment_export(audit, trial, episode, show, prefix):
    if not (show or {}).get('deployment_objectives'):
        return
    expected = []
    for path in sorted((trial / 'deployment_outcomes').glob('*.json')):
        record = read(path)
        expected.append({'country': record['country'], 'visibility': 'private', 'data': record,
                         'text': '\n'.join(row['title'] + '：' + row['status'] + '（' + row['date'] + '）'
                                          for row in record['objectives']),
                         'file': 'trial/' + path.relative_to(trial).as_posix(), 'pointer': ''})
    actual = [{'country': row.get('country'), 'visibility': row.get('visibility'), 'data': row.get('data'),
               'text': row.get('text'), 'file': row.get('source', {}).get('file'),
               'pointer': row.get('source', {}).get('json_pointer')}
              for row in episode['events'] if row.get('kind') == 'deployment_progress']
    audit.add(prefix + ':deployment_progress_private_and_literal', actual == expected)


def audit_private_mail(audit, trial, tags, turn_id, initial, calls, show, prefix, *, tactical):
    private = list(initial)
    replies_enabled = show.get("private_replies", True)
    for tag in tags:
        prior = private_context(tag, initial)["received"]
        path = trial / "private_replies" / (tag + ".json")
        call = calls.get("reply_" + tag)
        if tactical or replies_enabled:
            replies = read(path)
            check_replies(replies, tag, prior, tags, turn_id)
            private.extend({"country": tag, **row, "kind": "reply"} for row in replies["replies"])
            if prior and not tactical:
                audit.add(prefix + ":reply_response:" + tag, call is not None and response(call) == replies)
            else:
                audit.add(prefix + ":empty_reply_without_provider:" + tag, call is None and not replies["replies"])
        else:
            audit.add(prefix + ":replies_disabled:" + tag, not path.exists() and call is None)
    audit.add(prefix + ":canonical_private_mail", private == read(trial / "private_messages.json"))
    return private


def audit_players(audit, trial, config, observed, decisions, prefix, switch_steps=(), *, audience_config=None,
                  completed_at=None, projection_version=NATIVE_BRIEF_V1):
    tags = config["countries"]
    public = read(trial / "public_diplomacy.json")
    calls = {path.stem: read(path) for path in (trial / "model_calls").glob("*.json")}
    from native_proposal_audit import proposal_base, audit_derived_record, proposal_delivery
    if any(config.get("show", {}).get(k) for k in ("deal_gavel", "backstage_gm", "war_milestone")):
        audit_show_ledgers(audit, trial, config["show"], observed, public, calls, tags, prefix)
    bases = {tag: proposal_base(trial, own) for tag, own in observed.items()} if projection_version == NATIVE_BRIEF_V6 else observed
    if config.get("show", {}).get("turn_agenda"):
        from turn_agenda import build_turn_agenda
        agendas = {tag: build_turn_agenda(bases[tag], config['show']) for tag in tags}
        for tag in tags:
            audit.add(prefix + ":frozen_turn_agenda:" + tag,
                      read(trial / "turn_agendas" / (tag + ".json")) == agendas[tag])
        config = {**config, "show": {**config["show"], "turn_agendas": agendas}}
    intents = {tag: check_intent(read(trial / "private_intents" / (tag + ".json")), tag) for tag in tags}
    tactical = config.get("show", {}).get("review_mode") == "tactical"
    briefing = tactical and config.get("show", {}).get("tactical_briefings") is True
    if "tactical_briefings" in config.get("show", {}):
        audit.add(prefix + ":sealed_tactical_briefings", decisions.get("show", {}).get("tactical_briefings")
                  == config["show"]["tactical_briefings"])
    from public_floor_audit import audit_public_floor, is_pass, public_label
    optional = config.get("show", {}).get("optional_public_speech") is True
    limit = ((1 if briefing else 0) if tactical else
             config["communication_rounds"] if optional else
             3 if config.get("show", {}).get("micro_diplomacy") else 2)
    held = audit_public_floor(audit, trial, config["show"], decisions, public, calls, tags, limit, prefix) if limit or optional else []
    initial = [] if tactical else [response(calls["private_" + tag]) for tag in tags]
    required = {"referee"} | {f"{phase}_{tag}" for tag in tags for phase in ("intent", "private", "decision", "diplomacy", "diplomacy_2")}
    if config.get("show", {}).get("micro_diplomacy"):
        required |= {"diplomacy_3_" + tag for tag in tags}
    if tactical:
        required = {"referee"} | {f"{phase}_{tag}" for tag in tags for phase in ("intent", "decision")}
        if briefing:
            required |= {"diplomacy_" + tag for tag in tags}
        allowed_phases = {"intent", "decision", "referee", "decision_identity_repair"}
        if projection_version in (NATIVE_BRIEF_V5, NATIVE_BRIEF_V6):
            allowed_phases.add("frozen_query")
        if projection_version == NATIVE_BRIEF_V6:
            allowed_phases.add("native_request")
        if briefing:
            allowed_phases |= {"diplomacy", "communication_quote_repair", "communication_annotation_repair"}
        if config.get("show", {}).get("active_player_tools"):
            allowed_phases |= {"player_tools", "strategy_coach", "interface_feedback"}
        audit.add(prefix + ":tactical_call_set", required <= set(calls) and all(
            row.get("phase") in allowed_phases for row in calls.values()))
        audit.add(prefix + ":tactical_empty_table", read(trial / "table_host.json") == [])
    if optional:
        required = {name for name in required if not name.startswith("diplomacy_")}
        required |= {public_label(n, tag) for n in held for tag in tags}
    active_tools = config.get("show", {}).get("active_player_tools") is True
    if active_tools:
        from active_player_audit import audit_active_player
        for tag in tags:
            player_config = {**config["model"], **config["show"].get("models", {}).get(tag, {})}
            cap = config["show"].get("phase_max_tokens", {}).get("decision")
            if cap is not None:
                player_config["max_tokens"] = min(player_config["max_tokens"], cap)
            audit_active_player(audit, trial, tag, player_config, config["show"],
                                bases[tag], observed[tag], calls, prefix)
    if projection_version == NATIVE_BRIEF_V6:
        required |= {(('player_tools_' + tag + '_1') if active_tools else ('native_request_' + tag)) for tag in tags}
    audit.add(prefix + ":required_model_calls", required <= set(calls))
    private = audit_private_mail(audit, trial, tags, observed[tags[0]]["turn_id"], initial, calls,
                                 config["show"], prefix, tactical=tactical)
    audit.add(prefix + ":literal_commitments", ledger(public, private, observed[tags[0]]["turn_id"]) == read(trial / "commitments.json"))
    if optional and limit:
        audit.add(prefix + ":public_round_limit", decisions.get("communication_rounds") == limit and (tactical or config["communication_rounds"] == limit))
    elif tactical:
        audit.add(prefix + ":tactical_public_round", (public == [] if not briefing else
                  decisions.get("communication_rounds") == 1 and len(public) == len(tags)
                  and all(sum(row["country"] == tag and row["round"] == 1 for row in public) == 1 for tag in tags)))
    else:
        rounds = 3 if config.get("show", {}).get("micro_diplomacy") else 2
        audit.add(prefix + (":three_public_rounds" if rounds == 3 else ":two_public_rounds"),
                  config["communication_rounds"] == rounds and decisions.get("communication_rounds") == rounds
                  and len(public) == rounds * len(tags)
                  and all(sum(row["country"] == tag and row["round"] == number for row in public) == 1
                          for tag in tags for number in range(1, rounds + 1)))
    response_ids, intent_ends, public_starts = [], [], []
    briefing_ends, decision_starts = [], []
    for label, record in calls.items():
        tag, phase = record.get("country"), record["phase"]
        if tag in tags and phase in ('intent', 'diplomacy', 'private', 'reply', 'decision', 'native_request', 'player_tools'):
            audit_opt_in_player_guidance(audit, record, bases[tag], config['show'], tags, prefix + ':' + label)
        if active_tools and phase in {"player_tools", "strategy_coach", "interface_feedback"}:
            if record.get("actual_model_call") is not False:
                expected = {**config["model"], **config["show"].get("models", {}).get(tag, {})}
                if phase == "strategy_coach":
                    coach_path = Path(config["show"]["strategy_coach"]["model_config"])
                    expected = read(coach_path if coach_path.is_absolute() else ROOT / coach_path)
                elif phase != "interface_feedback":
                    cap = config["show"].get("phase_max_tokens", {}).get("decision")
                    if cap is not None:
                        expected["max_tokens"] = min(expected["max_tokens"], cap)
                start, end = audit_model(audit, record, expected, prefix + ":API:" + label)
                response_ids.append(record.get("metadata", {}).get("response_id"))
                if phase == "decision" and start:
                    decision_starts.append(start)
            continue
        derived = record.get("actual_model_call") is False
        if derived:
            audit.add(prefix + ':derived_only_v6:' + label, projection_version == NATIVE_BRIEF_V6)
            if not (active_tools and record.get("player_tools_contract") == "iron.active-player.v1"):
                audit_derived_record(audit, label, record, calls, bases.get(tag, {}), prefix, show=config["show"])
            if phase == 'frozen_query':
                continue
        if phase == 'native_request':
            value = record.get('response', {})
            envelope = isinstance(value, dict) and bool({'queries', 'proposals'} & set(value))
            final = calls.get('decision_' + str(tag), {})
            audit.add(prefix + ':v6_request_stage:' + label,
                      projection_version == NATIVE_BRIEF_V6 and label == 'native_request_' + str(tag)
                      and record.get('actual_model_call') is True
                      and final.get('native_request_round') == label
                      and (final.get('actual_model_call') is True
                           and not (set(value) - {'queries', 'proposals'}) and any(value.values())
                           if envelope else final.get('record_kind') == 'derived_decision'))
        effective = effective_config_at(switch_steps, config, record.get("metadata", {}).get("started_at"))
        if phase == "audience_interview" and audience_config is not None and completed_at and record.get("metadata", {}).get("started_at", "") > completed_at:
            effective = audience_config
        expected = (effective["show"]["referee_model"] if phase == "referee" else
                    {**effective["model"], **effective["show"].get("models", {}).get(tag, {})})
        cap_phase = ('decision' if phase == 'native_request' else
                     label.split("_")[1] if phase == "frozen_query" else label.split("_")[0])
        cap = config["show"].get("phase_max_tokens", {}).get(cap_phase)
        if cap is not None:
            expected = {**expected, "max_tokens": min(expected["max_tokens"], cap)}
        if phase in ("public_host", "audience_interview"):
            expected = {**expected, "max_tokens": 700 if phase == "public_host" else 600}
        elif phase == "decision_identity_repair":
            expected = {**expected, "max_tokens": min(expected["max_tokens"], 600)}
        if derived:
            start = audit.stamp(record.get('metadata', {}).get('started_at'), prefix + ':derived_start:' + label)
            end = audit.stamp(record.get('metadata', {}).get('ended_at'), prefix + ':derived_end:' + label)
        else:
            start, end = audit_model(audit, record, expected, prefix + ":API:" + label)
        usage = record.get("metadata", {}).get("usage", {})
        audit.add(prefix + ":API_usage:" + label, all(type(usage.get(k)) is int and usage[k] >= 0 for k in ("prompt_tokens", "completion_tokens", "total_tokens"))
                  and usage.get("total_tokens") == usage.get("prompt_tokens", -1) + usage.get("completion_tokens", -1)
                  and isinstance(record.get("metadata", {}).get("elapsed_seconds"), (int, float)))
        if not derived:
            response_ids.append(record.get("metadata", {}).get("response_id"))
        if phase in ("public_host", "audience_interview"):
            continue
        if phase == "frozen_query":
            audit_frozen_query(audit, record, observed[tag], label, prefix, projection_version)
            continue
        if phase == "referee":
            payload = json.loads(record["messages"][1]["content"])
            sha_projection = record.get("sha_projection")
            audit.add(prefix + ":referee_sha_projection_receipt", not sha_projection or
                      (sha_projection.get("method") == "referee_sha_echo.v1"
                       and all(fix["corrected"] == decisions["request_hashes"][fix["country"]] for fix in sha_projection.get("corrections", []))
                       and all(fix["recorded"] != fix["corrected"] for fix in sha_projection.get("corrections", []))))
            audit.add(prefix + ":referee_original_response", response(record) == decisions.get("referee"))
            audit.add(prefix + ":referee_sealed_inputs", all(row["request_sha256"] == decisions["request_hashes"][row["country"]]
                      and row["request"] == read(trial / "private_decisions" / (row["country"] + ".json")) for row in payload["countries"]))
            continue
        if phase == "public_deal_repair":
            audit.add(prefix + ":deal_repair_opt_in:" + label, config["show"].get("deal_gavel") is True and not tactical)
            continue
        if phase in ("communication_quote_repair", "communication_annotation_repair"):
            audit.add(prefix + ":repair_is_annotation_only:" + label,
                      json.loads(record["messages"][1]["content"]).get("original_response", {}).get("country") == tag)
            continue
        if phase == "decision_identity_repair":
            payload = json.loads(record["messages"][1]["content"])
            original = payload.get("original_request", {})
            if 'expected_observation_id' in payload:
                from model_trial import observation_id_copy_error
                audit.add(prefix + ':observation_id_copy_repair_bound_to_observation:' + label,
                          payload['expected_observation_id'] == observed[tag]['observation_id']
                          and observation_id_copy_error(original, observed[tag]))
            else:
                audit.add(prefix + ":match_identity_repair_bound_to_observation:" + label,
                          payload.get("expected_match_id") == observed[tag]["match_id"]
                          and all(original.get(key) == observed[tag][key] for key in IDENTITY if key != "match_id"))
            continue
        audit_annotation(audit, record, calls, prefix + ":" + label)
        payload = json.loads(record["messages"][1]["content"])
        own = payload["own_observation"]
        projection_source = bases[tag] if projection_version == NATIVE_BRIEF_V6 and phase != 'decision' else observed[tag]
        if any(config["show"].get(k) for k in ("deal_gavel", "backstage_gm", "war_milestone")):
            from show_context import deal_show, with_show_events
            visible = [] if phase == 'intent' else ([row for row in public if row['round'] < (int(label.split('_')[1]) if label.split('_')[1].isdigit() else 1)] if phase == 'diplomacy' else public)
            prompt_show = deal_show(config['show'], visible, observed[tag]['turn_id'], tags)
            projection_source = with_show_events(projection_source, prompt_show, visible)
        projection_phase = 'decision' if phase == 'native_request' else phase
        budget, trim = player_prompt_limits(effective["show"], expected["model"])
        if budget:
            audit.add(prefix + ":player_prompt_budget:" + label,
                      sum(len(m["content"].encode("utf-8")) for m in record["messages"]) <= budget)
        check_history(projected_history(own.get("recent_private_history", [])), tag)
        strict_public = phase == "diplomacy" and config["show"].get("strict_public_context")
        if strict_public:
            speaker = projection_source
            if config["show"].get("table_host") and (label == "diplomacy_2_" + tag
                    or config["show"].get("micro_diplomacy") and label == "diplomacy_3_" + tag):
                speaker = {**speaker, "public_host_messages": speaker.get("public_host_messages", []) + read(trial / "table_host.json")}
            self_context = (native_public_self_context(projection_source, intents[tag])
                            if briefing or (projection_version in (NATIVE_BRIEF_V4, NATIVE_BRIEF_V5, NATIVE_BRIEF_V6) and config['show'].get('public_self_knowledge')) else None)
            if self_context is not None and projection_version in (NATIVE_BRIEF_V5, NATIVE_BRIEF_V6):
                from native_information import information_brief
                self_context = {'visibility': 'player_private', 'country': tag, 'own_forces': information_brief(projection_source, phase), 'own_intent': copy.deepcopy(intents[tag])}
            sources = audit_public_prompt(audit, record["messages"], speaker, prefix + ":" + label,
                                          self_context=self_context)
            check_public_asides(response(record), tags, sources)
        else:
            expected_own = versioned_native_brief(projection_source, projection_version)
            if projection_version in (NATIVE_BRIEF_V5, NATIVE_BRIEF_V6):
                from native_information import information_brief
                expected_own = information_brief(projection_source, projection_phase, maneuver_review=config["show"].get("maneuver_review", False))
                from player_change_review import maneuver_only
                if projection_version == NATIVE_BRIEF_V6 and not maneuver_only(config['show']) and phase in ('decision', 'native_request'):
                    from model_trial import native_proposal_targets
                    expected_own['proposal_targets'] = native_proposal_targets(projection_source)
                if projection_version == NATIVE_BRIEF_V5 and phase in ("intent", "decision"):
                    query_label = "query_" + phase + "_" + tag
                    query_record = calls.get(query_label)
                    audit.add(prefix + ":query_delivered_only_to_requester:" + label,
                              (payload.get("own_query_results") == query_record.get("query_results")
                               and record.get("query_round") == query_label) if query_record else
                              "own_query_results" not in payload and "query_round" not in record)
                if projection_version == NATIVE_BRIEF_V6:
                    query_record = calls.get('query_decision_' + tag) if phase == 'decision' else None
                    audit.add(prefix + ':v6_query_private_delivery:' + label,
                              (payload.get('own_query_results') == query_record.get('query_results')
                               and record.get('query_round') == 'query_decision_' + tag) if query_record else
                              'own_query_results' not in payload and 'query_round' not in record)
                    proposal_path = trial / 'native_proposals' / (tag + '.json')
                    proposal = read(proposal_path) if phase == 'decision' and proposal_path.exists() else None
                    audit.add(prefix + ':v6_proposal_private_delivery:' + label,
                              (payload.get('own_proposal_results') == proposal_delivery(proposal)
                               and record.get('proposal_round') == 'native_proposals/' + tag + '.json') if proposal else
                              'own_proposal_results' not in payload and 'proposal_round' not in record)
            from battle_review_brief import KEY as battle_review_key, TASK as battle_task, project as battle_project
            expected_operation = None
            if tactical:
                battle_anchor = config["show"]["operation_anchors"][tag]
                expected_operation = {"country": tag, "source_turn": battle_anchor["turn_id"],
                                      **{k: battle_anchor["intent"][k] for k in ("goal", "plan")},
                                      "sealed_decision": battle_anchor["decision"]}
            expected_own = battle_project(expected_own, projection_source, projection_phase, config["show"],
                                          intent=intents[tag] if projection_phase == "decision" else None,
                                          operation=expected_operation)
            if battle_review_key in expected_own and not (active_tools and
                    (config["show"].get("deployment_objectives") or config["show"].get("march_support"))):
                audit.add(prefix + ":battle_review_task:" + label, payload["task"].startswith(battle_task))
            if config["show"].get("compact_native_context"):
                expected_own = compact_native_context({"own_observation": expected_own})["own_observation"]
            if active_tools and phase == 'decision' and (config['show'].get('deployment_objectives') or config['show'].get('march_support')) and 'action_menu_notice' in expected_own:
                expected_own['action_menu_notice'] = (
                    '以下复制限制仅适用于最终actions，不限制用真实目标参数提交proposals。' + expected_own['action_menu_notice'])
            if budget:
                rebuilt = [record["messages"][0], {"role": "user", "content": json.dumps(
                    {**payload, "own_observation": expected_own}, ensure_ascii=False)}]
                expected_own = json.loads(fit_player_prompt(rebuilt, budget, trim)[1]["content"])["own_observation"]
            audit.add(prefix + ":own_native_projection:" + label, own == expected_own)
            table_fields = set()
            if config["show"].get("table_host") and phase in ("private", "reply", "decision", "native_request"):
                table_fields.add("table_host_messages")
                audit.add(prefix + ":table_speech_in_private_brief:" + label,
                          payload.get("table_host_messages") == read(trial / "table_host.json"))
            agenda = effective["show"].get("turn_agendas", {}).get(tag)
            agenda_fields = {"own_turn_agenda"} if active_tools and phase in ("intent", "decision", "native_request") and agenda is not None else set()
            speech_fields = ({"public_speech_format"} if phase == "diplomacy"
                             and config["show"].get("meeting_prompt_version") == "interest_v1" else set())
            audit.add(prefix + ":own_turn_agenda:" + label,
                      payload.get("own_turn_agenda") == agenda if agenda_fields else "own_turn_agenda" not in payload)
            audit.add(prefix + ":no_audience_or_admin_payload:" + label,
                      set(payload) <= table_fields | agenda_fields | speech_fields | ({"public_deals"} if config["show"].get("deal_gavel") else set()) | {"task", "own_observation", "public_diplomacy", "own_private_diplomacy", "match_rules", "game_guide", "own_profile", "public_cast", "participants", "turn_hours", "own_score_context", "own_commitment_memory", "commitment_memory_notice", "own_pre_diplomacy_intent", "history_notice"} | ({"own_operation_plan", "review_mode"} if tactical else set()) | ({"own_query_results"} if projection_version == NATIVE_BRIEF_V5 and phase in ("intent", "decision") else set()) | ({'own_query_results', 'own_proposal_results'} if projection_version == NATIVE_BRIEF_V6 and phase == 'decision' else set()) | ({'own_tool_history', 'own_strategy_advice', 'own_interface_issues', 'tool_budget'} if active_tools and phase == 'decision' else set()))
        if "public_cast" in payload:
            from showrunner import public_cast
            audit.add(prefix + ":authored_public_cast_only:" + label,
                      payload["public_cast"] == public_cast(effective.get("show", {})))
        from showrunner import player_profile
        profile = player_profile(config["show"], tag, phase)
        if strict_public:
            profile = {key: value for key, value in profile.items() if key in ("name", "persona", "scenario_goal")}
        audit.add(prefix + ":own_profile:" + label, payload.get("own_profile") == profile)
        promises = payload.get("own_commitment_memory", [])
        audit.add(prefix + ":own_visible_commitments:" + label, len(visible_promises(promises, tag)) == len(promises))
        if tactical and not strict_public:
            anchor = config["show"]["operation_anchors"][tag]
            audit.add(prefix + ":tactical_own_anchor:" + label, payload.get("review_mode") == "tactical"
                      and payload.get("own_operation_plan") == {
                          **{key: anchor["intent"][key] for key in ("country", "goal", "plan")},
                          "source_turn": anchor["turn_id"],
                          "sealed_decision": {key: anchor["decision"][key] for key in ("reason", "actions")}})
        if phase == "intent":
            audit.add(prefix + ":intent_inputs:" + tag, payload["public_diplomacy"] == [] and response(record) == intents[tag])
            if end:
                intent_ends.append(end)
        elif not strict_public:
            audit.add(prefix + ":own_intent:" + label, payload.get("own_pre_diplomacy_intent") == intents[tag])
        if phase == "diplomacy":
            number = int(label.split("_")[1]) if label.split("_")[1].isdigit() else 1
            if optional:
                from showrunner import optional_public_task, public_speech_format
                audit.add(prefix + ":optional_public_stage:" + label,
                          optional_public_task(tag, number, config["show"]) in payload["task"])
                if config["show"].get("meeting_prompt_version") == "interest_v1":
                    audit.add(prefix + ":public_speech_format:" + label,
                              payload.get("public_speech_format") == public_speech_format(config["show"]))
            elif config["show"].get("micro_diplomacy") and not briefing:
                from showrunner import micro_diplomacy_task
                audit.add(prefix + ":micro_diplomacy_stage:" + label, micro_diplomacy_task(number, config['show']) in payload["task"])
            if config["show"].get("audience_asides"):
                from story_channels import project_audience_asides
                _, receipt = project_audience_asides(record["response"])
                aside_path = trial / "audience_asides" / (label + ".json")
                expected_aside = ({"country": tag, "round": number, "visibility": "audience_only",
                                   "source_call": "model_calls/" + label + ".json", **receipt} if receipt is not None else None)
                audit.add(prefix + ":audience_asides_private_archive:" + label,
                          record.get("audience_asides_projection") == receipt
                          and (read(aside_path) == expected_aside if receipt is not None else not aside_path.exists())
                          and "audience_asides" not in response(record))
            expected_public = [row for row in public if row["round"] < number]
            if strict_public:
                projected = public_context([{},{"content": json.dumps({"own_observation": own, "public_diplomacy": expected_public})}], observed[tag])
                expected_public = json.loads(projected[1]["content"])["public_diplomacy"]
            audit.add(prefix + ":frozen_public_round:" + label, payload["public_diplomacy"] == expected_public)
            rows = [row for row in public if row["country"] == tag and row["round"] == number]
            audit.add(prefix + ":literal_public_response:" + label, (rows == [] if optional and is_pass(record.get("response"), tag) else len(rows) == 1 and {k: v for k, v in rows[0].items() if k not in ("round", "id", "visibility", "source_kind")} == response(record)))
            if start:
                public_starts.append(start)
            if end:
                briefing_ends.append(end)
        elif phase != "intent":
            audit.add(prefix + ":complete_public_inputs:" + label, payload["public_diplomacy"] == public)
            if phase == "decision" and start:
                decision_starts.append(start)
        if phase in ("decision", "reply", "native_request"):
            audit.add(prefix + ":addressed_private_inputs:" + label,
                      payload.get("own_private_diplomacy") == (None if tactical else private_context(tag, initial) if phase == "reply"
                      else decision_private_context(trial, tag, private)))
        elif "own_private_diplomacy" in payload:
            audit.add(prefix + ":no_early_inbox:" + label, payload["own_private_diplomacy"] in (None, {"sent": [], "received": []}))
    for tag in tags:
        audit.add(prefix + ":mailbox_routes:" + tag, read(trial / "private_diplomacy" / (tag + ".json")) == decision_private_context(trial, tag, private))
    audit.add(prefix + ":unique_actual_response_ids", response_ids_status(response_ids),
              detail="Missing or placeholder provider response IDs cannot independently establish response identity"
              if response_ids_status(response_ids) is None else None)
    audit.add(prefix + ":intents_precede_all_public_rounds", (tactical and not briefing) or len(intent_ends) == len(tags) and bool(public_starts) and max(intent_ends) <= min(public_starts))
    if briefing:
        audit.add(prefix + ":briefings_precede_all_decisions", len(briefing_ends) == len(tags)
                  and len(decision_starts) == len(tags) and max(briefing_ends) <= min(decision_starts))
    audit_performance(audit, trial, config, observed, calls, prefix, switch_steps)
    return calls


def native_post_intent(intent):
    from native_occupation_actions import OPERATION, POST_VERBS
    payload = intent.get("payload", "")
    verb = payload.partition(" ")[0]
    return (payload.startswith(NATIVE_POST_PREFIXES) or
            intent.get("operation") == OPERATION and verb in POST_VERBS or
            intent.get("operation") in {sea_air.province.OPERATION, sea_air.province.SUPPLY_OPERATION}
            and verb in {"province_enqueue_post", "province_remove_post"} or
            intent.get("operation") == sea_air.area_defense.OPERATION and verb in {"postCreate", "postCancel"} or
            intent.get("operation") == sea_air.scientist.OPERATION and verb in {"postAssign", "postRemove"} or
            intent.get("operation") == sea_air.scientific_project.OPERATION and verb == "postStart" or
            intent.get("operation") == sea_air.project_lifecycle.OPERATION and verb in {"postStop", "postRestart"} or
            intent.get("operation") == sea_air.navy_exercise.OPERATION and verb in {"postStart", "postStop"} or
            intent.get("operation") == sea_air.attachment.OPERATION and verb in {"postAttach", "postDetach"} or
            intent.get("operation") == sea_air.transfer_cancel.OPERATION and verb == "postCancel" or
            any(intent.get("operation") == domain.OPERATION and payload.partition(" ")[0] in domain.VERBS.values()
                for domain in BILATERAL_MODULES.values()))


def audit_native_posts(audit, intents, receipts, expected_actions, facts, prefix, *, trade_adapter=trade, production_adapter=production_backend.legacy):
    posts = [row for row in intents if native_post_intent(row)]
    audit.add(prefix + ":no_extra_native_posts", len(posts) == sum(len(action_commands(tag, action, trade_adapter=trade_adapter, production_adapter=production_adapter)) for tag, action in expected_actions))
    for tag, action in expected_actions:
        label = prefix + ":action:" + action["id"]
        if action["kind"] == STOP_KIND:
            (op, wire), = action_commands(tag, action)
            (build_op, build_wire), = action_commands(tag, action, build=True)
            dispatched = [r for r in posts if r["operation"] == op and r["payload"] == wire]
            built = [r for r in intents if r["operation"] == build_op and r["payload"] == build_wire]
            def result(rows):
                return receipts.get(rows[0]["request_id"], {}).get("result", {}) if len(rows) == 1 else {}
            audit.add(label + ":posted_once_acknowledged", len(dispatched) == 1
                      and dispatched[0]["mutation"] is True and stop_receipt_verified(result(dispatched), action, posted=True))
            audit.add(label + ":one_exact_roster_build_before_post", len(built) == len(dispatched) == 1
                      and built[0]["mutation"] is False and intents.index(built[0]) < intents.index(dispatched[0])
                      and stop_receipt_verified(result(built), action, posted=False)
                      and result(built)["before"] == result(dispatched).get("before"))
            continue
        acknowledged = []
        for operation, payload in action_commands(tag, action, trade_adapter=trade_adapter, production_adapter=production_adapter):
            dispatched = [row for row in posts if row["operation"] == operation and row["payload"] == payload]
            ack = receipts.get(dispatched[0]["request_id"], {}).get("result", {}) if len(dispatched) == 1 else {}
            acknowledged.append(len(dispatched)==1 and (justification.receipt_ready(ack,action,posted=True,kind=action["kind"])if action["kind"]in justification.FIELDS else DIPLOMATIC_RELATION_ACTIONS[action["kind"]].receipt_ready(ack,action,posted=True) if action["kind"] in DIPLOMATIC_RELATION_ACTIONS else template_edit.receipt_ready(ack,action["kind"],posted=True,template_handle=action["template_handle"],quote=action["quote"]) if action["kind"] in template_edit.FIELDS else logistics.receipt_ready(ack,action["kind"],action,posted=True,quote=action["quote"]) if action["kind"] in logistics.FIELDS else recruitment.receipt_ready(ack,action["kind"],action,posted=True,quote=action["quote"]) if action["kind"] in recruitment.FIELDS else templates.receipt_ready(ack,action["kind"],posted=True,template_handle=action["template_handle"],quote=action["quote"]) if action["kind"] in templates.FIELDS else army_ef.receipt_ready(ack,action["kind"],action,posted=True)if action["kind"]in army_ef.QUALIFIED_FIELDS else ack.get("queue_accepted")is True and ack.get("posted")is True))
        audit.add(label + ":posted_once_acknowledged", bool(acknowledged) and all(acknowledged))
        if action['kind'] == GROUP_KIND:
            members = [row for row in facts if row['event'] == 'group_member_effect'
                       and row['country'] == tag and row['action_id'] == action['id']]
            expected = member_actions(action)
            audit.add(label + ':every_group_member_observed',
                      len(members) == len(expected) and all(
                          row.get('unit_id') == member['unit_id'] and row.get('member_index') == i
                          and row.get('effect_verified') == NativeTurn.effect(member, row['observed'])
                          for i, (row, member) in enumerate(zip(members, expected))))


def audit_bilateral_management(audit, facts, receipts, identity, tag, action, effect, after, final_date, entry, label):
    kind = action["kind"]
    domain = BILATERAL_ACTIONS[kind]
    prefix = "support" if domain is support else domain.MODULE
    args = {key: action[key] for key in domain.FIELDS[kind]}
    op, wire = domain.payload(tag, kind, args)
    date = args["expected_date"]
    posts = [row for row in facts if row.get("event") == "intent" and row.get("mutation") is True
             and row.get("operation") == op and row.get("payload") == wire]

    def reads(segment, observed_date, *, before=False):
        result = {}
        for key, read_wire in domain.read_wires(tag, kind, args, observed_date, before=before):
            matching = [row for row in segment if row.get("event") == "intent" and row.get("mutation") is False
                        and row.get("operation") == op and row.get("payload") == read_wire]
            result[key] = domain.project_read(key, receipts[matching[-1]["request_id"]]["result"], args, observed_date)
        return result

    try:
        post, = posts
        position, observed_position = facts.index(post), facts.index(effect)
        pre = reads(facts[:position], date, before=True)
        applied = reads(facts[position:observed_position], date)
        retained = reads(facts[observed_position:], final_date)
        ack = receipts[post["request_id"]]["result"]
        _, build_wire = domain.payload(tag, kind, args, build=True)
        built = [receipts[row["request_id"]]["result"] for row in facts[:position]
                 if row.get("event") == "intent" and row.get("mutation") is False
                 and row.get("operation") == op and row.get("payload") == build_wire
                 and row["request_id"].endswith(".construct")]
        good = (args["process_identity"] == identity and len(built) == 1
                and domain.matches_receipt(kind, args, built[0], posted=False)
                and domain.matches_receipt(kind, args, ack, posted=True)
                and pre == effect[prefix + "_before"] and domain.baseline(kind, args, pre)
                and ack == effect[prefix + "_post_receipt"] and retained == after["observed"])
        if domain.requires_save(kind):
            from native_capture import _save_date
            from parse_save import load_save
            proof = effect[domain.SAVE_PURPOSE]
            saved, control = proof["save"], proof["control"]
            path = Path(saved["path"])
            save_intent, = [row for row in facts[position:observed_position]
                            if row.get("event") == "intent" and row.get("mutation") is True
                            and row.get("operation") == "native_control_v1" and row.get("payload") == "save " + saved["basename"]]
            options = {"peace_conferences": True} if domain is surrender else {}
            parsed = load_save(path, [tag, args["peer"]], **options)
            check = domain.saved_effect(kind, args, parsed, tag, _save_date(control),
                                        **({"raw": applied} if domain is surrender else {}))
            good = (good and control["paused"] is True and control["date_raw"] == date
                    and control["played_index"] == control["country_index"] == args["actor_index"]
                    and saved["file_verified"] is True and path.stat().st_size == saved["bytes"]
                    and receipts[save_intent["request_id"]]["result"] == saved["handler_ack"]
                    and check == proof["checks"] and check["verified"] is True)
            applied["saved"] = check
        good = good and applied == effect["observed"]
        if kind == domain.SEND:
            good = (good and domain.submission(args, applied) and domain.submission(args, retained, after_clock=True)
                    and effect.get("submission_verified") is True and effect["effect_verified"] is False
                    and entry.get("submission_verified") is True and entry.get("status") == "submitted"
                    and entry.get("delivery_status") == entry.get("recipient_decision") == "unknown"
                    and after.get("submission_record_present_after_clock") is True)
        else:
            good = good and domain.effect(kind, args, applied) and domain.effect(kind, args, retained, after_clock=True)
        if surrender.accepts(action):
            opened = applied["saved"]["conference"]["id"]
            interruptions = [f for f in facts[observed_position:] if f.get("event") == "clock_interrupted"]
            resumes = [f for f in facts[observed_position:] if f.get("event") == "resume_reconciled"
                       and f.get("peace_resolution", {}).get("conference") == opened]
            steps = [f for f in facts[observed_position:] if f.get("event") == "intent" and f.get("mutation")
                     and f.get("operation") == "native_clock_v1" and f.get("payload", "").startswith("step ")]
            good = (good and bool(interruptions) and len(resumes) == 1 and bool(steps)
                    and interruptions[0].get("reason") == "peace_conference"
                    and interruptions[0].get("observed_hour_delta") == 0
                    and interruptions[0].get("details", {}).get("peace_conference") == {**opened, "completed": False}
                    and facts.index(interruptions[0]) < facts.index(resumes[0]) < facts.index(steps[0]))
    except (IndexError, KeyError, ValueError, TypeError, OSError, RuntimeError):
        good = False
    audit.add(label + (":garrison_exact_receipts_scope_and_effect" if domain is support else
                       ":conditional_peace_exact_receipts_scope_and_effect"), good)


def audit_selected_stop_effect(audit, facts, receipts, tag, action, effect, after, label):
    """Reconstruct the selected members' readback from independently journaled reads."""
    (op, wire), = action_commands(tag, action)
    posted = [i for i, row in enumerate(facts) if row["event"] == "intent"
              and row["operation"] == op and row["payload"] == wire]
    terminal = [i for i, row in enumerate(facts) if row["event"] == "after_clock_effect"
                and row["country"] == tag and row["action_id"] == action["id"]]
    effect_index = facts.index(effect)
    expected_reads = {f"inspect_unit {tag} {unit['unit_id']}": unit["unit_id"] for unit in action_units(action)}

    def readback(start, end):
        units = {}
        for row in facts[start:end]:
            if row["event"] == "intent" and row["operation"] == "native_move" and row["payload"] in expected_reads:
                uid = expected_reads[row["payload"]]
                result = receipts.get(row["request_id"], {}).get("result")
                if row["mutation"] is not False or not isinstance(result, dict) or result.get("ok") is not True:
                    return None
                units[uid] = {**result, "unit_id": uid}
        return {"units": [units[uid] for uid in expected_reads.values()]} if len(units) == len(expected_reads) else None

    immediate = readback(posted[0] + 1, effect_index) if len(posted) == 1 and posted[0] < effect_index else None
    audit.add(label + ":selected_stop_members_immediate", immediate is not None and effect["observed"] == immediate
              and effect["stop_status"] == stop_status(action, immediate) and effect["stop_outcome"] == "full"
              and effect["queue_acknowledged"] is True and effect["effect_verified"] is True)
    last_clock = max((i for i, row in enumerate(facts) if row["event"] == "clock_effect"), default=effect_index)
    final = readback(max(effect_index, last_clock) + 1, terminal[0]) if len(terminal) == 1 else None
    audit.add(label + ":selected_stop_members_after_clock", final is not None and after["observed"] == final
              and after["stop_status"] == stop_status(action, final)
              and after == {k: v for k, v in facts[terminal[0]].items() if k not in {"event", "utc"}})


def audit_native_execution(audit, directory, execution, plan, native, compatibility, journals, identity, prefix,
                           *, skip_save_bytes, prior_samples=()):
    import player_change_review as change_review
    trade = trade_backend.for_plan(plan)
    facts = [json.loads(line) for line in (execution / "audience_facts.jsonl").read_text(encoding="utf-8").splitlines() if line]
    import private_review_clock as private_clock
    window = plan.get(private_clock.PLAN)
    conditions = private_clock.active_conditions(window) if window is not None else None
    change_review.audit_execution(audit, facts, plan, native, prefix, check_final_save=not skip_save_bytes,
                                  conditions_override=conditions, prior_samples=prior_samples)
    if plan.get("clock_policy", {}).get("combat_start_interrupt"):
        from combat_boundary import audit_combat_boundaries
        audit_combat_boundaries(audit, facts, plan, prefix)
    intents = [row for row in facts if row["event"] == "intent"]
    receipt_rows = [row for row in facts if row["event"] == "receipt"]
    receipts = {row["request_id"]: row for row in receipt_rows}
    audit.add(prefix + ":unique_dispatch_intents", len(intents) == len({row["request_id"] for row in intents}))
    audit.add(prefix + ":unique_dispatch_receipts", len(receipt_rows) == len(receipts))
    for row in intents:
        rid = row["request_id"]
        record = journals.get(rid, {})
        recorded_intent = record.get("intent", {})
        receipt = record.get("receipt", {})
        audit.add(prefix + ":journal:" + rid, recorded_intent.get("operation") == row["operation"]
                  and recorded_intent.get("payload") == row["payload"] and recorded_intent.get("request_id") == rid
                  and all(recorded_intent.get(k) == v for k, v in identity.items())
                  and receipt.get("ok") is True and receipt.get("id") == rid
                  and receipt.get("thread_id") == receipt.get("main_thread_id")
                  and receipt.get("result") == receipts.get(rid, {}).get("result"))
    effects = [row for row in facts if row["event"] == "action_effect"]
    effect_counts = {"verified": 0, "unknown": 0, "not_verified": 0, "missing": 0}
    final = {(row["country"], row["action_id"]): row for row in native["effects"]}
    actual = {(row["country"], row["action"]["id"]): row for row in compatibility["actions"]}
    expected_actions = [(country["tag"], action) for country in plan["countries"] for action in country["actions"]]
    audit.add(prefix + ":every_action_has_one_effect", Counter((row["country"], row["action"]["id"]) for row in effects)
              == Counter((tag, action["id"]) for tag, action in expected_actions))
    audit.add(prefix + ":every_action_has_one_final_effect", Counter((row["country"], row["action_id"]) for row in native["effects"])
              == Counter((tag, action["id"]) for tag, action in expected_actions))
    audit_native_posts(audit, intents, receipts, expected_actions, facts, prefix, trade_adapter=trade, production_adapter=production_backend.for_plan(plan))
    logistics_terminal_parsed = {}
    for tag, action in expected_actions:
        label = prefix + ":action:" + action["id"]
        rows = [row for row in effects if row["country"] == tag and row["action"]["id"] == action["id"]]
        if len(rows) != 1:
            effect_counts["missing"] += 1
            continue
        effect, after, entry = rows[0], final[(tag, action["id"])], actual[(tag, action["id"])]
        verified = NativeTurn.effect(action, effect["observed"],before=effect.get('navy_setting_before') or effect.get('strategic_before') or effect.get('sea_air_before',effect.get('trade_before', effect.get('registered_army_before',effect.get('organization_before', effect.get('production_before'))))), receipt=effect.get('justification_post_receipt',effect.get('access_revoke_post_receipt',effect.get('trade_post_receipt'))), trade_adapter=trade)
        if sea_air.GROUND_BASELINE in action:
            ground_reads = {}
            for index, row in enumerate(intents):
                operation = row['operation']
                if operation != sea_air.transfer.OPERATION or row['payload'] != f'list {tag}' or row['mutation']:
                    continue
                phase = row['request_id'].rsplit('.', 1)[-1]
                if phase not in ('groundbuild', 'groundpost'):
                    continue
                live = receipts.get(row['request_id'], {}).get('result')
                try:
                    sea_air.verify_ground_command(live, tag, action)
                except (KeyError, TypeError, ValueError):
                    continue
                ground_reads.setdefault(phase, []).append(index)
            positions = {}
            for name, building in (('build', True), ('post', False)):
                commands = action_commands(tag, action, build=building)
                positions[name] = [i for i, row in enumerate(intents)
                                   if (row['operation'], row['payload']) in commands and row['mutation'] is not building]
            ground_build, ground_post = ground_reads.get('groundbuild', []), ground_reads.get('groundpost', [])
            audit.add(label + ':same_own_stationary_wing_before_build_and_post',
                      len(ground_build) == len(ground_post) == len(positions['build']) == len(positions['post']) == 1
                      and ground_build[0] < positions['build'][0] < ground_post[0] < positions['post'][0])
        if action['kind']in active_naval.FIELDS:
            impact=active_naval.impact(action['kind'],action,effect['production_before'],effect['observed'])
            audit.add(label+':exact_active_naval_work_and_full_queue',impact.get('verified')is True and effect.get('active_naval_impact')==impact and effect.get('verified_field')=='active_naval_full_queue_work_and_PP' and effect.get('industrial_refund_status')=='not_inferred' and effect.get('actual_manpower_pool_change')is None)
        import native_occupation_actions as occupation
        if action["kind"] in occupation.FIELDS:
            kind = action["kind"]
            try:
                from native_capture import _save_date
                from parse_save import load_save
                proof = effect["occupation_effect_save"]
                saved, control = proof["save"], proof["control"]
                save_path = Path(saved["path"])
                dispatched = [r for r in facts if r.get("event") == "intent" and r.get("mutation") is True
                              and r.get("operation") == occupation.OPERATION
                              and r.get("payload") == occupation.payload(tag, kind, {k: action[k] for k in occupation.FIELDS[kind]})[1]]
                save_intents = [r for r in facts if r.get("event") == "intent"
                                and r.get("operation") == "native_control_v1"
                                and r.get("payload") == "save " + saved["basename"]]
                trace_ok = (len(dispatched) == len(save_intents) == 1
                            and facts.index(dispatched[0]) < facts.index(save_intents[0]) < facts.index(effect)
                            and receipts[dispatched[0]["request_id"]]["result"] == effect["occupation_post_receipt"]
                            and receipts[save_intents[0]["request_id"]]["result"] == saved["handler_ack"])
                def exact_read(segment, date, state):
                    wire = occupation.effect_read_wire(kind, action, date)
                    return any(occupation.matches_effect_read(receipts[r["request_id"]]["result"], kind, action, date, state)
                               for r in segment if r.get("event") == "intent" and r.get("operation") == occupation.OPERATION
                               and r.get("payload") == wire and r.get("mutation") is False)
                read_ok = (trace_ok and exact_read(
                    facts[facts.index(dispatched[0])+1:facts.index(save_intents[0])],
                    action["expected_date"], effect["observed"]))
                retained = exact_read(facts[facts.index(effect)+1:], native["date_raw"], after["observed"])
                options = {"country_systems": True} if kind in occupation.subjects.FIELDS else {}
                checked = occupation.saved_effect(kind, action, load_save(save_path, [tag], **options), tag, _save_date(control))
                good = (read_ok and retained and saved["file_verified"] is True and save_path.stat().st_size == saved["bytes"]
                        and control["paused"] is True and control["played_index"] == control["country_index"] == action["actor_index"]
                        and control["date_raw"] == action["expected_date"] and
                        occupation.matches_receipt(kind, action, effect["occupation_post_receipt"], posted=True)
                        and checked == proof["checks"] == effect["observed"]["saved"])
            except (KeyError, ValueError, TypeError, RuntimeError, OSError, IndexError):
                good = False
            audit.add(label + ":occupation_normal_save_and_receipt", good)
        if action["kind"] in BILATERAL_ACTIONS:
            audit_bilateral_management(audit, facts, receipts, identity, tag, action, effect, after, native["date_raw"], entry, label)
        pending = action["kind"] in MOVEMENT_KINDS and not action_arrival(action, effect['observed'])
        audit.add(label + ":truthful_dispatch_effect", effect["effect_verified"] == verified
                  and entry["status"] == ("submitted" if action["kind"] in {diplomacy_actions.SEND, *BILATERAL_SENDS}
                                           and effect.get("submission_verified") else "applied" if verified else "unknown")
                  and entry["effect_status"] == ("ordered" if verified and pending else "full" if verified else "unknown")
                  and entry["verification"]["observations"] == effect["observed"])
        effect_counts["verified" if verified else "unknown" if verified is None else "not_verified"] += 1
        if action["kind"] == STOP_KIND:
            audit_selected_stop_effect(audit, facts, receipts, tag, action, effect, after, label)
        if action['kind']in justification.FIELDS:
            kind=action['kind'];op,wire=justification.payload(tag,kind,justification.frozen_args(action))
            posts=[r for r in intents if r['operation']==op and r['payload']==wire]
            ack=receipts.get(posts[0]['request_id'],{}).get('result')if len(posts)==1 else None
            position=next((i for i,r in enumerate(facts)if r.get('event')=='intent'and len(posts)==1 and r.get('request_id')==posts[0]['request_id']),-1)
            def bound_justification_reads(segment,date):
                ids={r['request_id']for r in segment if r.get('event')=='intent'and r.get('operation')==op and r.get('payload')==f"list {date} {tag}"}
                values=[r['result']for r in segment if r.get('event')=='receipt'and r.get('request_id')in ids]
                return dict(process_identity=identity,actor=tag,recipient=action['recipient'],read=values[-1])if values else None
            previous=bound_justification_reads(facts[:position],action['expected_date'])if position>=0 else None
            following=bound_justification_reads(facts[position:facts.index(effect)],action['expected_date'])if position>=0 else None
            final_reads=bound_justification_reads(facts[facts.index(effect):],native['date_raw'])
            baseline_ok=False
            try:justification.baseline(kind,action,previous);baseline_ok=True
            except (KeyError,TypeError,ValueError):pass
            audit.add(label+':justification_exact_native_receipts',baseline_ok and previous==effect.get('justification_before')and following==effect.get('justification_after')and following==effect['observed']and ack is not None and ack==effect.get('justification_post_receipt')and justification.receipt_ready(ack,action,posted=True,kind=kind)and justification.effect(kind,action,following,attempt=ack))
            audit.add(label+':justification_clock_receipts',final_reads==after['observed'])
        if cancellation := DIPLOMATIC_RELATION_ACTIONS.get(action['kind']):
            kind = action['kind']
            op, wire = cancellation.payload(tag, kind, cancellation.frozen_args(action))
            posts=[r for r in intents if r['operation']==op and r['payload']==wire]
            ack=receipts.get(posts[0]['request_id'],{}).get('result') if len(posts)==1 else None
            position=next((i for i,r in enumerate(facts) if r.get('event')=='intent' and len(posts)==1 and r.get('request_id')==posts[0]['request_id']),-1)
            def bound_revoke_reads(segment,date):
                ((_, wire),) = cancellation.read_wires(tag, kind, action, date)
                ids={r['request_id'] for r in segment if r.get('event')=='intent' and r.get('operation')==op and r.get('payload')==wire}
                values=[r['result'] for r in segment if r.get('event')=='receipt' and r.get('request_id')in ids]
                if not values:return None
                snapshot = values[-1]['snapshot']
                if cancellation is guarantee:
                    snapshot = guarantee.project_snapshot(snapshot)
                return {'process_identity':identity,'actor':tag,'recipient':action['recipient'],'snapshot':snapshot}
            previous=bound_revoke_reads(facts[:position],action['expected_date']) if position>=0 else None
            following=bound_revoke_reads(facts[position:facts.index(effect)],action['expected_date']) if position>=0 else None
            final_reads=bound_revoke_reads(facts[facts.index(effect):],native['date_raw'])
            baseline_ok=False
            try:cancellation.baseline(kind,action,previous);baseline_ok=True
            except (KeyError,TypeError,ValueError):pass
            audit.add(label+':renounce_exact_native_receipts',baseline_ok and previous==effect.get('access_revoke_before')
                and following==effect['observed'] and following==effect.get('access_revoke_after')
                and ack is not None and ack==effect.get('access_revoke_post_receipt')
                and cancellation.receipt_ready(ack,action,posted=True)
                and cancellation.effect(kind,action,following,attempt=ack)
                and effect.get('cost_raw') == (action['cost_raw'] if cancellation in GUARANTEE_EFFECT_MODULES
                    else action['immediate_cost_raw'] if cancellation is improve_relations else None)
                and effect.get('cooldown_raw') is None)
            audit.add(label+':renounce_clock_receipts',final_reads==after['observed'])
            if cancellation in DIPLOMATIC_BASELINE_SAVES:
                def audit_relation_saves():
                    from parse_save import load_save
                    purposes = (DIPLOMATIC_BASELINE_SAVES[cancellation], cancellation.SAVE_PURPOSE)
                    prior, immediate = (effect[purpose]['save'] for purpose in purposes)
                    timeline = []
                    for purpose, save in zip(purposes, (prior, immediate)):
                        registered = [j for j, row in enumerate(facts) if row['event'] == purpose
                                      and save == {k: v for k, v in row.items() if k not in ('event', 'utc')}]
                        requests = [row for row in intents if row['operation'] == 'native_control_v1'
                                    and row['payload'] == 'save ' + save['basename']
                                    and row['request_id'].endswith('.' + purpose)]
                        if (len(registered) != 1 or len(requests) != 1 or not save['file_verified']
                                or receipts[requests[0]['request_id']]['result'] != save['handler_ack']):
                            return False
                        timeline.append(registered[0])
                    if not timeline[0] < position < timeline[1] < facts.index(effect) or effect[cancellation.SAVE_PURPOSE]['verified'] is not True:
                        return False
                    if cancellation in GUARANTEE_EFFECT_MODULES:
                        quote = (effect['tension_quote_raw'] == action['tension_quote_raw']
                                 and effect['world_tension_before_raw'] == previous['snapshot']['world_tension_raw']
                                 and effect['world_tension_after_raw'] == following['snapshot']['world_tension_raw'])
                    else:
                        quote = effect['daily_cost_quote_raw'] == action['daily_cost_raw']
                    pair = [tag, action['recipient']]
                    start = load_save(Path(prior['path']), pair)
                    return (quote and cancellation.saved_effect(action, start, load_save(Path(immediate['path']), pair))
                            and cancellation.saved_effect(action, start, load_save(Path(native['save']['path']), pair), after_clock=True))
                good = audit.section(label + ':' + cancellation.MODULE + '_save_records', audit_relation_saves)
                audit.add(label + ':directed_relation_fees_and_normal_save_retention', good is True)
                if cancellation in GUARANTEE_EFFECT_MODULES:
                    result_fields = {'political_power_cost_raw': effect.get('cost_raw'),
                                     'world_tension_quote_raw': effect.get('tension_quote_raw'),
                                     'world_tension_before_raw': effect.get('world_tension_before_raw'),
                                     'world_tension_after_raw': effect.get('world_tension_after_raw')}
                else:
                    result_fields = {'active': kind == improve_relations.START,
                                     'immediate_political_power_cost_raw': effect.get('cost_raw'),
                                     'daily_political_power_quote_raw': effect.get('daily_cost_quote_raw')}
                audit.add(label + ':relation_result_separates_observed_effect_from_quote',
                          good is True and entry.get(cancellation.MODULE) == {
                              'recipient': action['recipient'], 'same_hour_save_verified': True, **result_fields,
                          })
        if action['kind'] in diplomacy_actions.FIELDS:
            kind=action['kind']
            op,wire=diplomacy_actions.payload(tag,kind,{k:action[k] for k in diplomacy_actions.FIELDS[kind]})
            posts=[r for r in intents if r['operation']==op and r['payload']==wire]
            ack=receipts.get(posts[0]['request_id'],{}).get('result') if len(posts)==1 else None
            position=next((i for i,r in enumerate(facts) if r.get('event')=='intent' and len(posts)==1 and r.get('request_id')==posts[0]['request_id']),-1)
            def bound_diplomacy_reads(segment,date):
                result={}
                for key,read_wire in diplomacy_actions.read_wires(tag,kind,action,date):
                    ids={r['request_id'] for r in segment if r.get('event')=='intent' and r.get('operation')==op and r.get('payload')==read_wire}
                    values=[r['result'] for r in segment if r.get('event')=='receipt' and r.get('request_id') in ids]
                    if values:result[key]=values[-1]
                return result
            previous=bound_diplomacy_reads(facts[:position],action['expected_date']) if position>=0 else {}
            following=bound_diplomacy_reads(facts[position:facts.index(effect)],action['expected_date']) if position>=0 else {}
            baseline_ok=False
            try:
                diplomacy_actions.baseline(kind,action,previous)
                baseline_ok=True
            except (ValueError,KeyError,TypeError):pass
            audit.add(label+':diplomacy_exact_native_receipts',baseline_ok and previous==effect.get('diplomacy_before')
                and following==effect['observed'] and effect.get('diplomacy_after')==following
                and ack is not None and ack==effect.get('diplomacy_post_receipt')
                and diplomacy_actions.receipt_ready(ack,action,country=tag,posted=True)
                and effect.get('delivery_status')=='unknown' and effect.get('recipient_decision')=='unknown'
                and effect.get('cost_raw') is None and effect.get('cooldown_raw') is None)
            final_reads=bound_diplomacy_reads(facts[facts.index(effect):],native['date_raw'])
            audit.add(label+':diplomacy_after_clock_native_receipts',final_reads==after['observed'])
            if kind==diplomacy_actions.SEND:
                audit.add(label+':submission_is_not_delivery_or_effect',
                    effect.get('submission_verified') is True and diplomacy_actions.submission(action,following)
                    and effect.get('effect_verified') is False and effect.get('access_effect_verified') is False
                    and effect.get('submission_scope')=='this_module_local_queue_evidence'
                    and after.get('effect_observed_after_clock') is False
                    and after.get('submission_record_present_after_clock')==diplomacy_actions.submission(action,final_reads,after_clock=True)
                    and entry.get('submission_verified') is True and entry.get('access_effect_verified') is False
                    and entry.get('delivery_status')=='unknown' and entry.get('recipient_decision')=='unknown')
        if action['kind'] in advisor.FIELDS:
            op, wire = advisor.payload(tag, action['kind'], {k: action[k] for k in advisor.FIELDS[action['kind']]})
            post_rows = [r for r in intents if r['operation'] == op and r['payload'] == wire]
            ack = receipts.get(post_rows[0]['request_id'], {}).get('result') if len(post_rows) == 1 else None
            position = next((i for i, r in enumerate(facts) if r.get('event') == 'intent' and len(post_rows) == 1 and r.get('request_id') == post_rows[0]['request_id']), -1)
            read_wire = f"list {tag} {action['role']}"
            def advisor_reads(segment):
                ids = {r['request_id'] for r in segment if r.get('event') == 'intent' and r.get('operation') == op and r.get('payload') == read_wire}
                return [r['result']['snapshot'] for r in segment if r.get('event') == 'receipt' and r.get('request_id') in ids]
            previous = advisor_reads(facts[:position]) if position >= 0 else []
            following = advisor_reads(facts[position:facts.index(effect)]) if position >= 0 else []
            def same_advisor_state(projected, raw):
                return {k: v for k, v in projected.items() if k != 'country'} == raw
            checks = advisor.effect_details(action['kind'], action, effect['observed'])
            audit.add(label + ':advisor_lifecycle_receipt_binding', bool(previous) and bool(following)
                and same_advisor_state(effect.get('advisor_before', {}), previous[-1])
                and same_advisor_state(effect['observed'], following[-1])
                and effect.get('advisor_after') == effect['observed'] and effect.get('advisor_post_receipt') == ack
                and ack is not None and advisor.receipt_ready(ack, action, country=tag, posted=True)
                and effect.get('advisor_effect_checks') == checks
                and effect.get('verified_field') == 'full_selected_set_and_complete_PP_CP_signed_allocation_lifecycle')
        if action['kind'] in trade.FIELDS:
            op, wire = trade.payload(tag, action['kind'], {k: action[k] for k in trade.FIELDS[action['kind']]})
            post_rows = [r for r in intents if r['operation'] == op and r['payload'] == wire]
            ack = receipts.get(post_rows[0]['request_id'], {}).get('result') if len(post_rows) == 1 else None
            post_position = next((i for i, r in enumerate(facts) if r.get('event') == 'intent' and len(post_rows) == 1 and r.get('request_id') == post_rows[0]['request_id']), -1)
            effect_position = facts.index(effect)
            read_payload = 'inspect ' + str(action['own_native_index'])
            def inspections(segment):
                ids = {r['request_id'] for r in segment if r.get('event') == 'intent' and r.get('operation') == op and r.get('payload') == read_payload}
                return [r['result'] for r in segment if r.get('event') == 'receipt' and r.get('request_id') in ids]
            previous_reads = inspections(facts[:post_position]) if post_position >= 0 else []
            after_reads = inspections(facts[post_position:effect_position]) if post_position >= 0 else []
            before = effect.get('trade_before', {})
            observed = effect['observed']
            def matches(state, raw):
                return all(state.get(k) == raw.get(k) for k in ('contracts', 'country_native_index', 'date_raw', 'scope'))
            audit.add(label + ':trade_inventory_receipt_binding', bool(previous_reads) and bool(after_reads)
                and matches(before, previous_reads[-1]) and matches(observed, after_reads[-1])
                and effect.get('trade_post_receipt') == ack
                and effect.get('trade_after') == observed
                and effect.get('verified_trade_target') == trade.target_fields(action, observed)
                and effect.get('verified_field') == 'complete_own_import_inventory_and_native_fee')
        if action['kind']in sea_air.FIELDS:
            try:
                sea_air.baseline(action['kind'],action,effect['sea_air_before']);baseline_ok=True
            except (KeyError,ValueError,TypeError):baseline_ok=False
            op,wire=NativeTurn.payload(tag,action);post_rows=[r for r in intents if r['operation']==op and r['payload']==wire]
            post_result=receipts.get(post_rows[0]['request_id'],{}).get('result')if len(post_rows)==1 else None
            audit.add(label+':sea_air_scope_and_original_receipt',
                baseline_ok and effect.get('sea_air_after')==effect['observed']
                and effect.get('sea_air_post_receipt')==post_result
                and (action['kind'] not in sea_air.SEA_AIR_RECEIPT_BOUND or sea_air.matches_setting_receipt(action['kind'], action, post_result, posted=True))
                and entry.get('native_receipt')==effect.get('sea_air_post_receipt')
                and entry.get('affected_resources')==[list(x)for x in sea_air.resources(action['kind'],action)]
                and entry.get('cost_status') == (sea_air.PROJECT_COST_STATUS.get(action['kind'], 'unknown')
                    if effect.get('supply_save_verified') is True else 'unknown')
                and entry.get('arrival_status')==(sea_air.transfer.status(action,after['observed'])if action['kind']==sea_air.TRANSFER else'unknown')
                and entry.get('support_status')=='unknown')
            if action['kind'] in sea_air.SUPPLY_SETTINGS:
                kind = action['kind']
                supply = sea_air.MULTI_KIND_SETTINGS.get(kind) or sea_air.supply_module(kind)
                inventory=effect.get('supply_save_verification',{})
                try:
                    value=supply.read_evidence(inventory['private_evidence'],tag,action['expected_date'])
                    checked=sea_air.verify_saved_setting(action['kind'],action,supply.private_parsed(value),effect['observed'])
                    save=inventory['save']
                    save_posts=[r for r in intents if r['operation']=='native_control_v1'and r['payload']=='save '+save['basename']]
                    good=(checked==inventory['checks']and checked['verified']is True
                        and effect.get('supply_save_verified')is True and entry.get('supply_save_verified')is True
                        and entry.get('supply_save_verification')==inventory and inventory.get('verification_phase')=='paused_post_before_clock'
                        and entry.get('actual_setting_verified')is True and entry.get('actual_supply_effect')is None
                        and entry.get('cost')is None and entry.get('vehicles_in_use')is None
                        and save.get('file_verified')is True and value.get('source_save_path')==str(Path(save['path']).resolve())and len(save_posts)==1)
                except (KeyError,ValueError,TypeError,OSError):good=False
                audit.add(label+':same_date_supply_full_countrymap_inventory_setting_not_supply_effect',good)
            if action['kind']==sea_air.HOME:
                inventory=effect.get('home_save_verification',{})
                try:
                    value=sea_air.home.read_evidence(inventory['private_evidence'],tag,action['expected_date'])
                    parsed={'date':value['date'],'countries':{tag:{'units':{'fleet':list(value['fleets'].values())},**value['resources']}}}
                    checked=sea_air.home.saved_checks(action,parsed)
                    save=inventory['save']
                    save_posts=[r for r in intents if r['operation']=='native_control_v1'and r['payload']=='save '+save['basename']]
                    good=(checked==inventory['checks']and checked['verified']is True
                        and effect.get('home_save_verified')is True and entry.get('home_save_verified')is True
                        and entry.get('home_save_verification')==inventory and inventory.get('verification_phase')=='paused_post_before_clock'
                        and save.get('file_verified')is True and value.get('source_save_path')==str(Path(save['path']).resolve())and len(save_posts)==1)
                except (KeyError,ValueError,TypeError,OSError):good=False
                audit.add(label+':same_date_home_full_fleet_ship_inventory_and_normal_cache',good)
            if action['kind']in sea_air.LIFECYCLE:
                inventory=effect.get('air_inventory_save',{})
                try:
                    ref=inventory['private_evidence'];value=sea_air.read_private_evidence(ref,tag,action['expected_date'])
                    checks=sea_air.saved_checks(action['kind'],action,sea_air.private_parsed(value))
                    save=inventory['save']
                    save_posts=[r for r in intents if r['operation']=='native_control_v1'and r['payload']=='save '+save['basename']]
                    good=(checks==inventory['checks']and checks['verified']is True and inventory.get('stock_save_verified')is True
                        and effect.get('stock_save_verified')is True and entry.get('stock_save_verified')is True
                        and entry.get('inventory_verification')==inventory and inventory.get('verification_phase')=='paused_post_before_clock'
                        and save.get('file_verified')is True and value.get('source_save_path')==str(Path(save['path']).resolve())and len(save_posts)==1)
                except (KeyError,ValueError,TypeError,OSError):good=False
                audit.add(label+':same_date_air_equipment_and_whole_stock',good)
        if action['kind'] in template_edit.FIELDS:
            try:
                template_edit.baseline(action['kind'],{k:action[k] for k in template_edit.FIELDS[action['kind']]},effect['template_before'])
                checked=template_edit.impact(action['kind'],action,effect['template_before'],effect['observed'])
                evidence=effect['template_save_evidence'];saved=evidence['save'];path=Path(evidence['path'])
                ledger=json.loads(path.read_text(encoding='utf-8'))
                save_posts=[r for r in intents if r['operation']=='native_control_v1' and r['payload']=='save '+saved['basename']]
                good=checked['verified'] and checked==effect['template_impact'] and ledger['saved']==effect['observed']['saved'] and ledger['source_save_path']==saved['path'] and saved.get('file_verified') is True and len(save_posts)==1
            except (ValueError,KeyError,TypeError,OSError):good=False
            audit.add(label+':same_date_template_complete_save_and_exact_q15',good)
            if action['kind'] in template_edit.in_use.FIELDS:
                ledger_ok=(good and effect.get('resource_effects_verified') is False and checked.get('resource_effects_verified') is False
                    and effect.get('equipment_ledger')==checked.get('equipment_ledger') and effect.get('manpower_ledger')==checked.get('manpower_ledger')
                    and effect.get('actual_allocation_changed')==checked.get('actual_allocation_changed') and checked.get('manpower_ledger',{}).get('full_manpower_balance')=='unknown')
                audit.add(label+':in_use_resources_reported_exactly_not_preserved',ledger_ok)

        if action['kind'] in recruitment.FIELDS:
            try:
                recruitment.baseline(action['kind'],{k:action[k] for k in recruitment.FIELDS[action['kind']]},effect['recruitment_before'])
                checked=recruitment.impact(action['kind'],action,effect['recruitment_before'],effect['observed'])
                evidence=effect['recruitment_save_evidence'];saved=evidence['save'];path=Path(evidence['path'])
                ledger=json.loads(path.read_text(encoding='utf-8'))
                save_posts=[r for r in intents if r['operation']=='native_control_v1' and r['payload']=='save '+saved['basename']]
                good=checked['verified'] and checked==effect['recruitment_impact'] and ledger['saved']==effect['observed']['saved'] and ledger['source_save_path']==saved['path'] and saved.get('file_verified') is True and len(save_posts)==1
                good=good and effect.get('equipment_conservation_verified')==checked['equipment_conservation_verified'] and effect.get('free_manpower_total') is None and effect.get('free_manpower_status')=='unknown'
                good=good and entry.get('recruitment_impact')==checked and entry.get('created_recruitment')==checked['created_recruitment']
            except (ValueError,KeyError,TypeError,OSError):good=False
            audit.add(label+':same_hour_recruitment_save_equipment_and_exact_instances',good)
        if action['kind'] in logistics.FIELDS:
            try:
                logistics.baseline(action['kind'],{k:action[k] for k in logistics.FIELDS[action['kind']]},effect['logistics_before'])
                checked=logistics.impact(action['kind'],action,effect['logistics_before'],effect['observed'])
                evidence=effect['logistics_save_evidence'];saved=evidence['save'];path=Path(evidence['path'])
                ledger=json.loads(path.read_text(encoding='utf-8'))
                save_posts=[r for r in intents if r['operation']=='native_control_v1' and r['payload']=='save '+saved['basename']]
                recorded=effect['logistics_impact']
                impact_matches=(checked==recorded if 'allocation_ledger' in recorded else all(checked.get(k)==v for k,v in recorded.items()))
                good=checked['verified'] and impact_matches and ledger['saved']==effect['observed']['saved'] and ledger['source_save_path']==saved['path'] and saved.get('file_verified') is True and len(save_posts)==1
                good=good and effect.get('cost') is None and effect.get('refund') is None and effect.get('completed') is False
                good=good and entry.get('logistics_impact')==recorded and entry.get('created_logistics')==checked['created_logistics']
            except (ValueError,KeyError,TypeError,OSError):good=False
            audit.add(label+':same_hour_logistics_save_and_exact_queue_instances',good)
        if action['kind'] in templates.FIELDS:
            try:
                templates.baseline(action['kind'],{k:action[k] for k in templates.FIELDS[action['kind']]},effect['template_before'])
                checked=templates.impact(action['kind'],action,effect['template_before'],effect['observed'])
                evidence=effect['template_save_evidence'];saved=evidence['save'];path=Path(evidence['path'])
                ledger=json.loads(path.read_text(encoding='utf-8'))
                save_posts=[r for r in intents if r['operation']=='native_control_v1' and r['payload']=='save '+saved['basename']]
                good=checked['verified'] and checked==effect['template_impact'] and ledger['saved']==effect['observed']['saved'] and ledger['source_save_path']==saved['path'] and saved.get('file_verified') is True and len(save_posts)==1
            except (ValueError,KeyError,TypeError,OSError):good=False
            audit.add(label+':same_date_template_complete_save_and_exact_q15',good)
        if action['kind']in army_ef.FIELDS:
            try:army_ef.baseline(action['kind'],action,effect['registered_army_before']);ef_baseline=True
            except (KeyError,ValueError,TypeError):ef_baseline=False
            audit.add(label+':army_ef_complete_effect_contract',ef_baseline and effect.get('registered_army_after')==effect['observed'] and effect.get('verified_field')=='complete_army_domain_effect' and effect.get('experimental')is False)
        if action['kind'] in army_org.FIELDS or action['kind'] in army_tree.FIELDS:
            audit.add(label+':registered_inventory_effect_contract',
                effect.get('registered_army_before') == {k:action[k] for k in ('membership','hierarchy')}
                and effect.get('registered_army_after') == effect['observed']
                and effect.get('verified_field') == 'registered_membership_and_inventory'
                and effect.get('experimental') is False)
        if action['kind']in sea_air.FIELDS:
            handle=effect.get('created_wing_handle') if action['kind'] in sea_air.CREATES_WING else None
            if action['kind'] in sea_air.CREATES_WING:audit.add(label+':created_wing_instance',handle is not None and handle==sea_air.created_wing(action,effect['observed'])and after.get('created_wing_handle')==handle)
            after_verified=NativeTurn.effect(action,after['observed'],after_clock=True,created_handle=handle,verified_target=effect.get('verified_air_navy_target'))
            audit.add(label+':air_navy_clock_scope',after.get('inventory_after_clock_scope')=='same_instance_and_configuration_only'
                and after.get('stock_save_verified')==effect.get('stock_save_verified',False)
                and effect.get('verified_air_navy_target')==sea_air.retention_target(action['kind'],action,effect['observed']))
            if action['kind'] in sea_air.ship_org.FIELDS:
                audit.add(label + ':navy_ship_organization_reports_observed_destination',
                          entry.get('stock_save_verified') is True
                          and entry.get('navy_ship_organization') == effect.get('verified_air_navy_target'))
            if action['kind'] in sea_air.fleet_org.FIELDS:
                audit.add(label + ':navy_organization_reports_observed_destination',
                          entry.get('stock_save_verified') is True
                          and entry.get('navy_organization') == effect.get('verified_air_navy_target'))
            if project := sea_air.PROJECT_SETTINGS.get(action['kind']):
                from parse_save import load_save
                from show_context import native_date_hours

                def audit_project_terminal():
                    parsed = load_save(Path(native['save']['path']), [tag], country_systems=True)
                    return (native_date_hours(parsed['date']) == native['date_raw']
                            and project.saved_retention(
                                action['kind'], action, parsed, verified_target=effect['verified_air_navy_target']))

                retained = audit.section(label + ':scientific_project_terminal_save', audit_project_terminal) is True
                audit.add(label + ':scientific_project_attached_in_terminal_normal_save',
                          retained and after.get('scientific_project_terminal_save_verified') is True)
                checks = (effect.get('supply_save_verification') or {}).get('checks', {})
                verified = {'target': checks.get('target'), 'same_hour_save_verified': True,
                            'after_clock_save_verified': retained}
                if project is sea_air.scientific_project:
                    result_field = 'scientific_project_start'
                    expected_result = {**verified, 'initial_phase': checks.get('phase'),
                                       'breakthrough_cost_points': checks.get('breakthrough_cost_points')}
                else:
                    result_field = 'scientific_project_transition'
                    expected_result = {**verified, 'prototype_state': checks.get('phase'),
                                       'stop_days_remaining': checks.get('stop_days_remaining')}
                audit.add(label + ':scientific_project_result_exposes_verified_stage_and_fee_scope',
                          checks.get('verified') is True and entry.get('stock_save_verified') is True
                          and entry.get(result_field) == expected_result)
                after_verified = after_verified and retained
            if action['kind'] in sea_air.navy_exercise.FIELDS:
                from parse_save import load_save
                from show_context import native_date_hours

                def audit_exercise_terminal():
                    parsed = load_save(Path(native['save']['path']), [tag])
                    return (native_date_hours(parsed['date']) == native['date_raw']
                            and sea_air.navy_exercise.saved_retention(
                                action['kind'], action, parsed, verified_target=effect['verified_air_navy_target']))

                retained = audit.section(label + ':navy_exercise_terminal_save', audit_exercise_terminal) is True
                checks = (effect.get('supply_save_verification') or {}).get('checks', {})
                audit.add(label + ':navy_exercise_result_reports_only_verified_mission_and_route',
                          checks.get('verified') is True and entry.get('stock_save_verified') is True
                          and after.get('navy_exercise_terminal_save_verified') is retained
                          and entry.get('cost_status') == 'unknown'
                          and entry.get('navy_exercise') == {'target': checks.get('target'),
                              'route_after_post': checks.get('observed_route'),
                              'same_hour_save_verified': True, 'after_clock_save_verified': retained})
                after_verified = after_verified and retained
            if action['kind']==sea_air.TRANSFER:
                stage=sea_air.transfer.status(action,after['observed'])
                audit.add(label+':transfer_order_not_arrival',effect.get('transfer_order_verified')is True and effect.get('arrival_status')==sea_air.transfer.status(action,effect['observed'])and after.get('arrival_status')==stage and after.get('arrival_verified')==(stage=='arrived')and entry.get('transfer_order_verified')is True and entry.get('arrival_verified')==(stage=='arrived'))
            if action['kind']==sea_air.transfer_cancel.KIND:
                from parse_save import load_save

                def audit_cancellation_save():
                    fields={key:action[key] for key in sea_air.transfer_cancel.FIELDS}
                    parsed=load_save(Path(native['save']['path']),[tag])
                    checked=sea_air.transfer_cancel.saved_checks(fields,parsed,after['observed'],after_clock=True)
                    return (checked['verified'] is True and checked==after.get('transfer_cancellation_terminal_save')
                            and after.get('transfer_cancellation_status')==entry.get('transfer_cancellation_status')==checked['stage']
                            and after.get('cancelled_at_source') is entry.get('cancelled_at_source') is checked['cancelled_at_source'])

                retained=audit.section(label+':ground_transfer_cancel_terminal_save',audit_cancellation_save) is True
                after_verified=after_verified and retained
        elif action['kind']in justification.FIELDS:
            after_verified=NativeTurn.effect(action,after['observed'],after_clock=True,receipt=effect.get('justification_post_receipt'),immediate=effect.get('justification_after'))
        elif action['kind'] in DIPLOMATIC_RELATION_ACTIONS:
            after_verified=NativeTurn.effect(action,after['observed'],after_clock=True,receipt=effect.get('access_revoke_post_receipt'))
        elif action['kind'] in template_edit.FIELDS:
            handle=effect.get('created_template_handle')
            audit.add(label+':template_instance_and_clock_scope',after.get('created_template_handle')==handle and after.get('inventory_after_clock_scope')=='same_template_instance_not_stock_or_daily_xp')
            after_verified=NativeTurn.effect(action,after['observed'],after_clock=True,created_handle=handle)
        elif action['kind']in army_ef.RETENTION_FIELDS:
            target=effect.get('verified_plan_management_target')
            audit.add(label+':plan_management_same_instances_assignment_and_activation',target==army_ef.retention_target(action['kind'],action)and after.get('verified_plan_management_target')==target)
            after_verified=NativeTurn.effect(action,after['observed'],after_clock=True,verified_target=target)
        elif action['kind']in army_ef.offensive.FIELDS:
            identities=effect.get('created_order_ids')
            audit.add(label+':created_offensive_instances',isinstance(identities,dict)and identities==army_ef.offensive.instance_ids(action['kind'],action,effect['observed'])and after.get('created_order_ids')==identities)
            after_verified=NativeTurn.effect(action,after['observed'],after_clock=True,created_handle=identities)
        elif action['kind'] in recruitment.FIELDS:
            identities=effect.get('created_recruitment')
            audit.add(label+':recruitment_same_instances_and_clock_scope',identities==recruitment.created_identities(action,effect['observed']) and after.get('created_recruitment')==identities and after.get('inventory_after_clock_scope')=='same_recruitment_instances_not_hourly_training_or_resources')
            after_verified=NativeTurn.effect(action,after['observed'],after_clock=True,created_handle=identities)
        elif action['kind'] in logistics.FIELDS:
            identities=effect.get('created_logistics')
            terminal_result = after.get('logistics_terminal')
            scope = ('same_logistics_instances_or_same_date_saved_completed_level' if terminal_result is not None
                     else 'same_logistics_instances_not_hourly_training_or_resources')
            audit.add(label+':logistics_same_instances_and_clock_scope',identities==logistics.created_identities(action,effect['observed']) and after.get('created_logistics')==identities and after.get('inventory_after_clock_scope')==scope and (terminal_result is not None or 'terminal_saved' not in after['observed']))
            if terminal_result is not None:
                good = False
                try:
                    from parse_save import load_save
                    from native_capture import _save_date
                    evidence = after['logistics_terminal_evidence']
                    saved = evidence['save']; control = evidence['control']; neighbors = evidence['neighbors']
                    if saved['path'] not in logistics_terminal_parsed:
                        logistics_terminal_parsed[saved['path']] = load_save(Path(saved['path']), [c['tag'] for c in plan['countries']], logistics=True)
                    parsed = logistics_terminal_parsed[saved['path']]
                    world_evidence = evidence.get('world')
                    terminal_world = None
                    world_verified = True
                    if world_evidence is not None:
                        terminal_world = json.loads(Path(world_evidence['path']).read_text(encoding='utf-8'))
                        world_records = [r for r in facts if r.get('event') == 'logistics_terminal_world' and r.get('country') == tag and r.get('action_id') == action['id']]
                        world_verified = (len(world_records) == 1 and world_records[0].get('evidence') == world_evidence
                                          and world_records[0].get('observation') == terminal_world
                                          and terminal_world['date_raw'] == world_evidence['date_raw'] == native['date_raw']
                                          and terminal_world['source'] == world_evidence['source']
                                          and all(terminal_world['source'].get(k) == v for k,v in identity.items()))
                    witness = logistics.terminal_saved(parsed, tag, native['date_raw'], action, neighbors, native_world=terminal_world)
                    saved_intents = [r for r in facts if r.get('event') == 'intent' and r.get('operation') == 'native_control_v1' and r.get('payload') == 'save ' + saved['basename']]
                    save_position = facts.index(saved_intents[0]) if len(saved_intents) == 1 else len(facts)
                    def bound_terminal_read(op, wire, value):
                        return any(r.get('event') == 'intent' and r.get('operation') == op and r.get('payload') == wire
                                   and receipts.get(r['request_id'], {}).get('result') == value for r in facts[save_position + 1:])
                    native_read = after['observed']['native']
                    controls = [receipts.get(r['request_id'], {}).get('result', {}) for r in facts[save_position + 1:]
                                if r.get('event') == 'intent' and r.get('operation') == 'native_control_v1' and r.get('payload') == 'status ' + tag]
                    good = (world_verified and saved == native['save'] and saved.get('file_verified') is True and len(saved_intents) == 1
                            and control['date_raw'] == native['date_raw'] and parsed.get('date') == _save_date(control)
                            and any(r.get('state') == control for r in controls)
                            and bound_terminal_read(logistics.OPERATION, f"list {tag} {native['date_raw']}", native_read)
                            and witness == after['observed'].get('terminal_saved'))
                    for row in neighbors:
                        good = good and bound_terminal_read('native_information_read_v2', f"neighbors {native['date_raw']} {row['province_id']}", row)
                    recomputed = logistics.terminal(action['kind'], action, dict(after['observed'], terminal_saved=witness), created_handle=identities)
                    good = good and recomputed == terminal_result
                    if 'logistics_terminal' in entry:
                        good = good and entry['logistics_terminal'] == recomputed and entry.get('completed') == recomputed['completed']
                except (ValueError, KeyError, TypeError, OSError):
                    good = False
                audit.add(label+':logistics_terminal_same_date_save_and_native_receipts', good)
            after_verified=NativeTurn.effect(action,after['observed'],after_clock=True,created_handle=identities)
        elif action['kind'] in templates.FIELDS:
            handle=effect.get('created_template_handle')
            audit.add(label+':template_instance_and_clock_scope',after.get('created_template_handle')==handle and after.get('inventory_after_clock_scope')=='same_template_instance_not_stock_or_daily_xp')
            after_verified=NativeTurn.effect(action,after['observed'],after_clock=True,created_handle=handle)
        elif action['kind']in army_ef.offensive.FIELDS:
            identities=effect.get('created_order_ids')
            audit.add(label+':created_offensive_instances',isinstance(identities,dict)and identities==army_ef.offensive.instance_ids(action['kind'],action,effect['observed'])and after.get('created_order_ids')==identities)
            after_verified=NativeTurn.effect(action,after['observed'],after_clock=True,created_handle=identities)
        elif action['kind']==army_ef.lifecycle.CREATE:
            ident=effect.get('created_order_id')
            audit.add(label+':created_plan_instance',type(ident)is int and ident==army_ef.lifecycle.created_order(action,effect['observed'])and after.get('created_order_id')==ident)
            after_verified=NativeTurn.effect(action,after['observed'],after_clock=True,created_handle=ident)
        elif action['kind']==army_tree.CREATE:
            handle=effect.get('created_group_handle')
            audit.add(label+':created_army_group_instance',handle is not None and handle==army_tree.created_group(action,effect['observed']) and after.get('created_group_handle')==handle)
            after_verified=NativeTurn.effect(action,after['observed'],after_clock=True,created_handle=handle)
        elif action['kind']=='army.create':
            import native_organization_actions as organization
            handle=effect.get('created_army_handle')
            audit.add(label+':created_army_instance',handle is not None and handle==organization.created_army(action,effect['observed']) and after.get('created_army_handle')==handle)
            after_verified=NativeTurn.effect(action,after['observed'],after_clock=True,created_handle=handle)
        elif action['kind'] in trade.FIELDS:
            target = effect.get('verified_trade_target')
            after_verified = NativeTurn.effect(action, after['observed'], after_clock=True, verified_target=target, trade_adapter=trade)
            audit.add(label + ':trade_after_clock_target', after.get('verified_trade_target') == target)
        elif action['kind'] == 'production.line.add':
            import native_production_actions as lifecycle
            lifecycle=production_backend.for_state(effect['observed'])
            handle = effect.get('created_line_handle')
            audit.add(label + ':created_production_line_instance', handle is not None and handle == lifecycle.created_line(action, effect.get('production_before'), effect['observed']) and after.get('created_line_handle') == handle)
            after_verified = NativeTurn.effect(action, after['observed'], after_clock=True, created_handle=handle)
        elif action['kind']==army_receipts.STRATEGIC_KIND:
            opening=effect.get('strategic_before',{})
            receipt=effect.get('strategic_post_receipt',{})
            after_verified=NativeTurn.effect(action,after['observed'],after_clock=True,before=opening)
            audit.add(label+':original_strategic_mode_and_same_division',
                      army_receipts.receipt_ready(receipt,action['kind'],action,posted=True)
                      and receipt.get('before')==[{key:opening.get(key) for key in ('handle','province','path')}]
                      and effect['observed'].get('strategic_redeployment') is True
                      and after.get('arrival_status',{}).get('all_arrived') is action_arrival(action,after['observed'])
                      and after.get('strategic_redeployment') is after['observed'].get('strategic_redeployment'))
        else:after_verified=NativeTurn.effect(action,after['observed'],after_clock=True,before=effect.get('navy_setting_before'))
        audit.add(label + ":truthful_after_clock_effect", after["effect_observed_after_clock"] == after_verified)
    steps = [row for row in intents if row["operation"] == "native_clock_v1" and row["payload"].startswith("step ")]
    clock = [row for row in facts if row["event"] == "clock_effect"]
    chunks = [row for row in facts if row["event"] == "clock_chunk"]
    elapsed = native["step_hours"]
    chunk_limit = 1 if change_review.PLAN in plan or conditions else validate_policy(plan.get("clock_policy", {}))["chunk_hours"]
    chunked = bool(chunks)
    audit.add(prefix + ":single_bounded_clock_effect", len(clock) == 1 and bool(steps)
              and clock[0]["requested_hours"] == plan["step_hours"] and clock[0]["observed_hour_delta"] == elapsed
              and clock[0]["state"]["paused"] is True and clock[0]["state"]["date_raw"] == native["date_raw"])
    if chunked:
        cumulative = 0
        valid = len(steps) == len(chunks)
        for step, chunk in zip(steps, chunks):
            hours = chunk.get("observed_hour_delta")
            valid = valid and type(hours) is int and 0 < hours <= chunk_limit
            if type(hours) is not int:
                continue
            cumulative += hours
            valid = (valid and step["payload"] == f"step {hours}" and chunk.get("requested_hours") == hours
                     and chunk.get("cumulative_hours") == cumulative
                     and chunk.get("remaining_budget_hours") == plan["step_hours"] - cumulative
                     and chunk.get("state", {}).get("paused") is True
                     and chunk.get("state", {}).get("date_raw") == native["date_raw"] - elapsed + cumulative)
        audit.add(prefix + ":every_bounded_clock_chunk", valid and cumulative == elapsed)
    else:
        audit.add(prefix + ":legacy_exact_clock_dispatch", len(steps) == 1 and steps[0]["payload"] == f"step {elapsed}")
    runs_stalled = [(i, row) for i, row in enumerate(facts) if row["event"] == "peace_running_observation"]
    pause = [(i, row) for i, row in enumerate(facts)
             if row["event"] == "intent" and row.get("operation") == "native_clock_v1" and row.get("payload") == "pause 0 1"
             and row["request_id"].endswith(".hold_peace")]
    if runs_stalled or pause:
        good = len(runs_stalled) == len(pause)
        for (observed_at, stalled), (posted_at, intent) in zip(runs_stalled, pause):
            ack = receipts.get(intent["request_id"], {}).get("result", {})
            remaining = stalled["clock"]["remaining_hours"]
            good = (good and posted_at == observed_at+1 and intent.get("mutation") is True
                    and stalled["state"]["paused"] is False and stalled["clock"]["paused"] is False
                    and stalled["conference"]["completed"] is False
                    and remaining == stalled["chunk_start"] + stalled["chunk_hours"] - stalled["state"]["date_raw"] > 0
                    and (ack.get("already_desired") is True or
                         ack.get("posted") is True and ack.get("queue_accepted") is True and
                         ack.get("before", {}).get("remaining_hours") == remaining)
                    and any(row["event"] == "clock_interrupted" and row["reason"] == "peace_conference"
                            and row["details"]["peace_conference"] == stalled["conference"]
                            and row["clock"]["remaining_hours"] == remaining
                            for row in facts[posted_at+1:]))
        audit.add(prefix + ":hold_stalled_peace_before_decision", bool(good))
    armed_evidence = [(i, row) for i, row in enumerate(facts)
                      if row["event"] == "resume_reconciled" and "armed_chunk" in row]
    unpause = [(i, row) for i, row in enumerate(facts)
               if row["event"] == "intent" and row.get("operation") == "native_clock_v1"
               and row.get("payload") == "pause 1 0"]
    if armed_evidence or unpause:
        good = True
        counted = 0
        for number, (idx, resumed) in enumerate(armed_evidence):
            end = armed_evidence[number+1][0] if number+1 < len(armed_evidence) else len(facts)
            sent = [(pos, row) for pos, row in unpause if idx < pos < end]
            if not sent:
                # Reconciliation can encounter a same-hour public boundary
                # before dispatching its authorized unpause.
                good = (good and end < len(facts) and any(
                    r["event"] == "clock_interrupted" and r["observed_hour_delta"] ==
                    resumed["resume_date_raw"] - resumed["original_start_date_raw"]
                    for r in facts[idx+1:end]))
                continue
            if len(sent) != 1:
                good = False
                continue
            counted += 1
            posted_at, intent = sent[0]
            armed = resumed["armed_chunk"]
            prior = [r for r in facts[:idx] if r["event"] == "clock_interrupted" and r.get("reason") == "peace_conference"
                     and r["state"]["date_raw"] == resumed["resume_date_raw"]]
            candidate = next((s for s in steps if s["request_id"] == armed["step_request_id"]), None)
            ack = receipts.get(intent["request_id"], {}).get("result", {})
            good = (good and candidate is not None and prior and idx < posted_at
                    and facts.index(candidate) < facts.index(prior[-1]) < idx
                    and prior[-1]["reason"] == "peace_conference"
                    and candidate["payload"] == f"step {armed['hours']}"
                    and resumed["resume_date_raw"] == prior[-1]["state"]["date_raw"]
                    and resumed["remaining_budget_hours"] == prior[-1]["remaining_budget_hours"]
                    and resumed["clock"]["remaining_hours"] == prior[-1]["clock"]["remaining_hours"]
                    == armed["start"] + armed["hours"] - resumed["resume_date_raw"] == armed["remaining"]
                    and intent.get("mutation") is True and intent["request_id"].endswith(".resume_armed")
                    and ack.get("posted") is True and ack.get("queue_accepted") is True
                    and ack.get("before", {}).get("remaining_hours") == armed["remaining"])
        audit.add(prefix + ":resume_unchanged_armed_peace_chunks", bool(good) and counted == len(unpause))
    early_events = [row for row in facts if row["event"] == "clock_early_end"]
    early = native.get("early_end")
    audit.add(prefix + ":early_end_matches_native_receipt", len(early_events) == (1 if early else 0)
              and (not early or (clock[0].get("early_end") == early
                   and all(early_events[0].get(key) == value for key, value in early.items()))))
    if window is not None:
        boundary = native.get("boundary")
        audit.add(prefix + ":private_clock_boundary_in_receipt", len(clock) == 1
                  and boundary == clock[0].get("boundary")
                  and native.get("boundary_reason") == (boundary or {}).get("reason"))
    moves = {action["id"]: action for country in plan["countries"] for action in country["actions"]
             if action["kind"] in MOVEMENT_KINDS}
    audit.add(prefix + ":only_actual_move_arrivals", all(row["action_id"] in moves for row in facts if row["event"] == "first_arrival"))
    for effect in native["effects"]:
        if "arrival_observed_during_clock" not in effect:
            continue
        arrivals = [row for row in facts if row["event"] == "first_arrival" and row["action_id"] == effect["action_id"]]
        first = effect.get("first_arrival")
        audit.add(prefix + ":truthful_first_arrival:" + effect["action_id"],
                  effect["arrival_observed_during_clock"] == bool(arrivals) and len(arrivals) <= 1
                  and (first == {key: arrivals[0][key] for key in ("date_raw", "observed")}
                       and effect['action_id'] in moves and action_arrival(moves[effect['action_id']], first['observed'])
                       and native["date_raw"] - elapsed <= first["date_raw"] <= native["date_raw"]
                       if arrivals else first is None))
    saved = native["save"]
    path = Path(saved["path"])
    audit.add(prefix + ":save_acknowledged_verified", saved.get("file_verified") is True and saved.get("handler_ack", {}).get("ok") is True
              and compatibility["final_save"].get("sha256") == saved.get("sha256"))
    if not skip_save_bytes:
        audit.add(prefix + ":actual_save_bytes_sha256", path.is_file() and path.stat().st_size == saved["bytes"] and file_hash(path) == saved["sha256"])
    audit.add(prefix + ":native_session_identity", native.get("status") == "completed"
              and all(native.get(k) == v for k, v in identity.items()) and native.get("initial_country_restored") is not None)
    return effect_counts


def audit_commentary_normalization(audit, call, commentary, base, prefix, *, explain_only=False):
    from episode import normalize_commentary_quotes
    expected, normalizations = normalize_commentary_quotes(call["response"], base, explain_only=explain_only)
    audit.add(prefix + ":commentary_audience_only", commentary.get("audience") == call.get("audience") == "audience_full"
              and commentary.get("content") == expected)
    audit.add(prefix + ":commentary_normalization_recomputed_from_raw",
              call.get("normalized_response", call["response"]) == expected
              and call.get("normalizations", []) == normalizations
              and commentary.get("normalizations", []) == normalizations)


def audit_export_sources(audit, output, trial, turn, prefix, *, strict_evidence=True, audience_deferred=False,
                         explain_only=False, show=None):
    from episode import validate_commentary
    episode = read(output / "episode.json")
    audit_deployment_export(audit, trial, episode, show, prefix)
    undelivered = [row for path in sorted((trial / "model_calls").glob("reply_*.json"))
                   for row in read(path).get("delivery_projection", {}).get("rejected", [])]
    audience_drafts = [row for row in episode["events"] if row.get("kind") == "undelivered_private"]
    audit.add(prefix + ":undelivered_drafts_are_audience_private", len(undelivered) == len(audience_drafts)
              and all(event.get("visibility") == "private" and event.get("country") == rejected["country"]
                      and event.get("to") == rejected["to"] and event.get("text") == rejected["reply"].get("message", "")
                      and event.get("data") == {"status": "undelivered", "reason": rejected["reason"]}
                      for event, rejected in zip(audience_drafts, undelivered)))
    aside_rows = [(path, read(path)) for path in sorted((trial / "audience_asides").glob("*.json"))]
    expected_asides = [{"country": row["country"], "text": text, "visibility": "audience_only",
                        "data": {"round": row["round"], "source_call": row["source_call"], "writeback": False},
                        "file": "trial/" + path.relative_to(trial).as_posix(), "pointer": f"/asides/{index}"}
                       for path, row in aside_rows for index, text in enumerate(row.get("asides", []))]
    actual_asides = [{"country": row.get("country"), "text": row.get("text"), "visibility": row.get("visibility"),
                      "data": row.get("data"), "file": row.get("source", {}).get("file"),
                      "pointer": row.get("source", {}).get("json_pointer")}
                     for row in episode["events"] if row.get("kind") == "audience_aside"]
    audit.add(prefix + ":audience_asides_export_private_and_literal", actual_asides == expected_asides)
    for index, event in enumerate(episode["events"]):
        source = event.get("source") or {}
        path = source.get("file", "").split("/", 1)
        target = ((trial if path[0] == "trial" else turn) / path[1]) if len(path) == 2 and path[0] in ("trial", "turn") else None
        if event.get("kind") == "commentary":
            ids = {row["id"] for row in episode["events"] if row["kind"] != "commentary"}
            audit.add(prefix + f":source_{index}", target is not None and target.is_file()
                      and event.get("visibility") == "audience_only" and bool(source.get("evidence_ids"))
                      and all(value in ids for value in source["evidence_ids"]))
        else:
            audit.add(prefix + f":source_{index}", target is not None and target.is_file() and file_hash(target) == source.get("sha256"))
    if audience_deferred and not (trial / "audience_commentary/commentary.json").exists():
        audit.add(prefix + ":audience_commentary_pending", None)
        return
    commentary = read(trial / "audience_commentary/commentary.json")
    call = read(trial / "audience_commentary/model_call.json")
    base = {**episode, "events": [row for row in episode["events"] if row["kind"] != "commentary"]}
    audit_commentary_normalization(audit, call, commentary, base, prefix, explain_only=explain_only)
    evidence = [{key: event.get(key) for key in ("id", "kind", "country", "to", "title", "text", "game_date")}
                for event in base["events"]]
    payload = json.loads(call["messages"][1]["content"])
    recorded = payload.get("events", [])
    # Legacy fixed campaigns were re-exported after the native air/navy decoder
    # correction. Preserve those cached prompts; strict campaigns seal all text.
    same_evidence = recorded == evidence if strict_evidence else (
        len(recorded) == len(evidence) and all(
            row == expected or (expected["kind"] == "outcome" and
                {key: value for key, value in row.items() if key != "text"} ==
                {key: value for key, value in expected.items() if key != "text"})
            for row, expected in zip(recorded, evidence)))
    host_fields = ({"主持人设": show["host_profile"]["persona"]}
                   if show and show.get("table_host") and show.get("host_table_brief")
                   and show.get("host_profile", {}).get("persona") else {})
    audit.add(prefix + ":director_exact_audience_evidence", payload.get("turn_id") == base["turn_id"]
              and same_evidence and set(payload) == {"turn_id", "events", "task"} | set(host_fields)
              and all(payload[key] == value for key, value in host_fields.items())
              and commentary.get("evidence_sha256") == digest(base["events"]))
    validate_commentary(commentary["content"], base)
    from episode import _commentary_events
    audit.add(prefix + ":commentary_export_literal_content", [row for row in episode["events"] if row["kind"] == "commentary"]
              == _commentary_events(base, commentary))
    audit.add(prefix + ":commentary_quotes_current_evidence", True)


def audit_production(audit, output, config, root, prefix):
    if not config.get("production"):
        return
    from production import editing_plan, make_lines
    production = config["production"]
    episode = read(output / "episode.json")
    plan = read(output / "editing_plan.json")
    audit.add(prefix + ":director_editing_evidence", plan == editing_plan(episode, target_seconds=production.get("target_seconds", 180)))
    lines = [json.loads(line) for line in (output / "voice_lines.jsonl").read_text(encoding="utf-8").splitlines() if line]
    assignments = production.get("assignments", {})
    audit.add(prefix + ":verbatim_evidence_voice_lines", lines == make_lines(episode, assignments,
              event_ids=[row["evidence_id"] for row in plan["cuts"]]))
    registry_path = Path(production.get("registry", "configs/characters.example.json"))
    registry = read(registry_path if registry_path.is_absolute() else root / registry_path)
    characters = read(output / "characters.json")
    audit.add(prefix + ":configured_character_assignments", characters.get("assignments") == assignments
              and set(characters.get("characters", {})) == set(assignments.values()))
    for identity, character in characters.get("characters", {}).items():
        source_character = registry["characters"][identity]
        audit.add(prefix + ":character_neutral_png:" + identity, "neutral" in character.get("portraits", {})
                  and character.get("name") == source_character["name"])
        for emotion, filename in character.get("portraits", {}).items():
            path = output / filename
            original = Path(source_character["portraits"][emotion])
            original = original if original.is_absolute() else root / original
            audit.add(prefix + ":character_portrait:" + identity + ":" + emotion,
                      path.is_file() and original.is_file() and path.suffix.lower() == ".png"
                      and file_hash(path) == file_hash(original)
                      and path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n")


def audit_private_clock(audit, directory, execution, trial, requests, observed, opening, selection, config,
                        switch_steps, journals, identity, compatibility, prefix, *, skip_save_bytes):
    from native_campaign import adapt_actions
    from native_proposal_audit import audit_derived_record, audit_proposal_revision
    from player_change_review import MANEUVER_ORDERS, maneuver_only, review_default
    from private_review_clock import PLAN, owner_context, run_review_loop
    from showrunner import country_model

    tags = tuple(observed)
    action_total, post_total = 0, 0
    effect_counts = {"verified": 0, "unknown": 0, "not_verified": 0, "missing": 0}
    segments, calls = [], []
    private_requests = requests
    show = config["show"]

    def decide(path, start, end, due, orders, native):
        nonlocal private_requests
        label = prefix + ":" + path.name
        frozen = audit_capture(audit, path / "capture", list(tags), start, identity, label,
                               information=config.get("native_information_queries"))
        audit.add(label + ":only_due_observations_and_seals", all(
            {item.stem for item in (path / folder).glob("*.json")} == set(due)
            for folder in ("observations", "requests")))
        records = {item.stem: read(item) for item in (path / "model_calls").glob("*.json")}
        allowed = {"decision", "native_request", "frozen_query", "decision_identity_repair"}
        if show.get("active_player_tools"):
            allowed |= {"player_tools", "strategy_coach", "interface_feedback"}
        audit.add(label + ":only_due_private_model_calls", all(
            row.get("phase") in allowed and row.get("country") in due for row in records.values()))
        private_requests, own = {}, {}
        for tag in due:
            own[tag] = read(path / "observations" / (tag + ".json"))
            private_requests[tag] = read(path / "requests" / (tag + ".json"))
            decision = records["decision_" + tag]
            validate_trial_request(private_requests[tag], own[tag], config["action_limit"])
            base = audit_proposal_revision(audit, path, own[tag], frozen["snapshots"][tag], journals, identity, label + ":" + tag)
            audit.add(label + ":frozen_own_observation:" + tag,
                      own[tag]["date_raw"] == start and own[tag]["turn_id"] == observed[tag]["turn_id"]
                      and own[tag]["match_id"] == observed[tag]["match_id"]
                      and base["source"]["capture"] == frozen["manifest"]
                      and base["divisions"] == frozen_divisions(tag, frozen["snapshots"][tag])
                      and own[tag]["review_options_hours"] == list(range(1, end - start + 1))
                      and own[tag]["review_default_hours"] == review_default(show, {**selection, "step_hours": end - start}))
            from player_change_review import POLICIES, private_policies
            audit.add(label + ":private_review_policy_options:" + tag,
                      own[tag].get(POLICIES, []) == private_policies(show, own[tag]))
            if maneuver_only(show):
                audit.add(label + ":maneuver_only:" + tag, set(own[tag]["action_options"]) <= MANEUVER_ORDERS
                          and not own[tag].get("proposal_revision"))
            import battle_stop_selection as stop
            if show.get("battle_stop_selection"):
                audit_full_stop_candidates(audit, base, frozen["snapshots"][tag], show, label + ":" + tag)
                audit.add(label + ":bound_stop_roster:" + tag, own[tag].get(stop.KEY, []) == stop.roster(base))
                raw_actions = decision["response"].get("actions")
                audit.add(label + ":model_selected_units:" + tag,
                          stop.bind({"actions": raw_actions}, own[tag])["actions"] == private_requests[tag]["actions"])
            audit.add(label + ":model_sealed_owner:" + tag, decision.get("validated_request") == private_requests[tag])
            query_label = "query_decision_" + tag
            if query := records.get(query_label):
                audit_derived_record(audit, query_label, query, records, base, label, show=show)
                query_payload = json.loads(decision.get("base_messages", decision["messages"])[1]["content"])
                audit.add(label + ":private_query_delivery:" + tag, decision.get("query_round") == query_label
                          and query_payload.get("own_query_results") == query.get("query_results"))
            expected_context = owner_context(tag, start, end, due, orders)
            from battle_review_brief import (CONTROL_KEY, KEY as battle_review_key, TASK as battle_task,
                                             build as battle_build, frozen_controls, previous_for_private)
            battle_input = None
            if show.get("command_review_version") == "v2":
                intent_path = trial / "private_intents" / (tag + ".json")
                battle_input = {"private": expected_context,
                                "intent": read(intent_path) if intent_path.exists() else None,
                                "previous": previous_for_private(path, observed[tag], tag)}
                audit.add(label + ":frozen_battle_province_control:" + tag,
                          base.get(CONTROL_KEY) == frozen_controls(base, frozen["world"], private=expected_context,
                                                                  previous=battle_input["previous"])
                          and own[tag].get(CONTROL_KEY) == base.get(CONTROL_KEY))
            for key, row in records.items():
                if row.get("country") != tag:
                    continue
                if row.get("phase") in {"decision", "native_request", "player_tools"}:
                    payload = json.loads(row.get("base_messages", row["messages"])[1]["content"])
                    audit.add(label + ":owner_only_prompt:" + key,
                              payload.get("own_private_review") == expected_context
                              and payload.get("own_observation", {}).get("identity", {}).get("country") == tag
                              and payload.get("public_diplomacy") == read(trial / "public_diplomacy.json")
                              and not ({"table_host_messages", "public_host_messages"} & set(payload)))
                    own_prompt = payload["own_observation"]
                    prompt_id = own_prompt["identity"]["observation_id"]
                    source = {obs["observation_id"]: obs for obs in (base, own[tag])}.get(prompt_id)
                    expected_battle = (battle_build(source, "decision", **battle_input)
                                       if battle_input is not None and source is not None else None)
                    stage_task = payload["task"].split("\n\n原任务与能力约束：\n")[-1]
                    audit.add(label + ":battle_review_projection:" + key,
                              (battle_input is None or source is not None)
                              and (own_prompt.get(battle_review_key) == expected_battle and stage_task.startswith(battle_task)
                                   if expected_battle is not None else battle_review_key not in own_prompt))
                if row.get("actual_model_call") is False:
                    continue
                metadata = row.get("metadata", {})
                expected_config = effective_config_at(switch_steps, config, metadata.get("started_at"))
                expected_model = country_model(expected_config["model"], expected_config["show"], tag)
                cap = show.get("phase_max_tokens", {}).get("decision")
                if row.get("phase") == "decision_identity_repair":
                    repair_cap = 900 if key.endswith("_identity_envelope_repair1") else 600
                    expected_model = {**expected_model, "max_tokens": min(expected_model["max_tokens"], cap or repair_cap, repair_cap)}
                elif cap is not None:
                    expected_model = {**expected_model, "max_tokens": min(expected_model["max_tokens"], cap)}
                    if isinstance(expected_model.get("request_parameters"), dict) and "max_tokens" in expected_model["request_parameters"]:
                        parameters = expected_model["request_parameters"]
                        expected_model["request_parameters"] = {**parameters, "max_tokens": min(parameters["max_tokens"], cap)}
                if row.get("phase") not in {"strategy_coach", "interface_feedback"}:
                    audit_model(audit, row, expected_model, label + ":" + key)
                calls.append(row)
        return private_requests, own

    def execute(path, plan, prior):
        nonlocal action_total, post_total
        native = read(path / "result.json")
        label = prefix + ":" + (path.name if path != execution else "opening_native_segment")
        start = plan[PLAN]["start_raw"]
        final_raw = native["date_raw"]
        segments.append(path)
        audit.add(label + ":sealed_review_window", plan == read(path / "plan.json"))
        audit_clock(audit, start, plan["step_hours"], 1, native, {"date_raw": final_raw},
                    {"final_date_raw": final_raw}, label, start_raw=start)
        evidence = {"actions": adapt_actions(native, path, private_requests),
                    "final_save": {"sha256": native["save"].get("sha256")}}
        for key, value in audit_native_execution(audit, directory, path, plan, native, evidence, journals, identity,
                               label, skip_save_bytes=skip_save_bytes, prior_samples=prior).items():
            effect_counts[key] += value
        action_total += sum(len(row["actions"]) for row in private_requests.values())
        post_total += sum(len(action_commands(country["tag"], action)) for country in plan["countries"]
                          for action in country["actions"])
        return native

    rebuilt = run_review_loop(execution, trial, requests, observed, opening, selection["step_hours"],
                              execute=execute, decide=decide, persist=False)
    audit.add(prefix + ":aggregate_native_clock_and_private_evidence", rebuilt == compatibility["native_result"])
    audit.add(prefix + ":private_review_segment_inventory",
              set(segments[1:]) == set((execution / "private_reviews").glob("review_*"))
              and {path.name for path in segments[1:]} == {path.name for path in (trial / "private_reviews").glob("review_*")})
    return action_total, post_total, calls, effect_counts


def audit_capitulation_save(world, date_raw, path, spec):
    from native_campaign_ending import capitulation_capture_kwargs, capitulation_snapshot
    from parse_save import load_save
    from show_context import native_date_hours

    options = capitulation_capture_kwargs(spec)
    saved = load_save(path, (), **options)
    return (native_date_hours(saved["date"]) == date_raw
            and world.get("public_capitulations") == capitulation_snapshot(date_raw, saved["public_capitulations"]))


def audit_native_ending_at_turn(audit, directory, turn, manifest, entry, result, native, captured,
                                spec, scenario_deadline_raw, prefix, *, last):
    from native_campaign_ending import evaluate_ending
    from native_checkpoint import checkpoint_date
    from show_context import native_date_hours

    date_raw, index, turn_limit = native["date_raw"], entry["index"], manifest["config"]["turn_limit"]
    expected = evaluate_ending(spec, world=captured["world"], date_raw=date_raw,
                              turn_index=index, turn_limit=turn_limit, scenario_deadline_raw=scenario_deadline_raw)
    caps = [date for date in (expected["deadline_date_raw"], scenario_deadline_raw) if date is not None]
    same_boundary = (expected["world_same_date"] and date_raw == captured["manifest"]["date_raw"] == entry["final_date_raw"]
                     and 1 <= index <= turn_limit and (not caps or date_raw <= min(caps)))
    matched = result.get("ending") == audit.read(turn / "ending.json", prefix + ":ending_sidecar") == expected
    audit.add(prefix + ":ending_recomputed_from_frozen_rules", same_boundary and matched)
    if not last:
        audit.add(prefix + ":no_turn_after_native_ending", not expected["finished"])
        return False
    committed = (manifest.get("ending") == audit.read(directory / "ending.json", prefix + ":campaign_ending_sidecar") == expected
                 and (manifest.get("status") == "completed") == expected["finished"])
    audit.add(prefix + ":ending_matches_campaign_commit", committed)
    if not expected["finished"]:
        return False
    save, final = native["save"], result["final_save"]
    path = Path(save["path"])
    same_save = (save.get("file_verified") is True and save.get("handler_ack", {}).get("ok") is True
                 and final.get("file_verified") is True and final.get("path") == save["path"]
                 and final.get("name") == save["basename"]
                 and final["parsed_date"] == entry["final_date"] == checkpoint_date(path)
                 and native_date_hours(final["parsed_date"]) == date_raw)
    audit.add(prefix + ":ending_same_date_native_save", same_save)
    capitulations_match = True
    if spec.get("capitulations") and same_save:
        capitulations_match = audit_capitulation_save(captured["world"], date_raw, path, spec)
        audit.add(prefix + ":ending_capitulations_match_save", capitulations_match)
    return same_boundary and matched and committed and same_save and capitulations_match


def audit_game_epoch(audit, directory, epoch, tags, before, *, information, skip_save_bytes):
    from native_frontend import OPERATION as frontend_operation
    from native_session import campaign_epoch_path, completed_campaign_checkpoint

    index, date, identity = epoch['before_turn'], epoch['date_raw'], epoch['new_process']
    prefix = f'game_process_before_{index:03d}'
    stage = campaign_epoch_path(directory, index)
    journal = stage / 'native_requests'
    record = read(journal / 'reattachment.json')
    execution = directory / 'native_turns' / f'turn_{index - 1:03d}'
    settled = completed_campaign_checkpoint(execution)
    audit.add(prefix + ':exact_previous_turn',
              record['schema'] == 'iron.native-turn-reattachment.v1'
              and record['previous_turn'] == settled and settled['old_process'] == epoch['old_process']
              and settled['date_raw'] == date and settled['countries'] == tags
              and before['manifest']['date_raw'] == date
              and all(before['manifest'].get(key) == value for key, value in epoch['old_process'].items()))
    path = Path(record['checkpoint_copy'])
    audit.add(prefix + ':unchanged_terminal_save', path.name == settled['save']['basename'] + '.hoi4'
              and path.resolve().parent != Path(settled['save']['path']).resolve().parent
              and (skip_save_bytes or (path.stat().st_size == settled['save']['bytes']
                   and file_hash(path) == settled['save']['sha256'])))
    starting = record['frontend']
    control = record['control']
    setup = starting['loaded_setup']
    audit.add(prefix + ':paused_replacement_verified',
              record['status'] == 'verified' and record['new_process'] == identity
              and record['old_orders_replayed'] is False and starting['effect_verified'] is True
              and setup['filename'] == path.name and setup['date_raw'] == date
              and control['tag'] == settled['country'] and control['date_raw'] == date
              and control['paused'] is True and control['played_index'] == setup['country_index']
              and record['clock']['paused'] is True and record['clock']['remaining_hours'] == 0)
    preparation = read(stage / 'preparation.json')
    audit.add(prefix + ':restore_player_ai_only',
              preparation['effect_verified'] is True and preparation['players'] == tags
              and preparation['date_raw'] == date and set(preparation['changes']) <= set(tags)
              and all(row['paused'] is True and row['date_raw'] == date and row['global_ai'] is True
                      and row['played_index'] == control['played_index']
                      and (row['ai_enabled'] is False if tag in tags else
                           row['ai_enabled'] == preparation['before'][tag]['ai_enabled'])
                      for tag, row in preparation['after'].items()) and set(tags) <= set(preparation['after']))
    requests = {item.stem: read(item) for item in journal.glob('*.json') if item.stem != 'reattachment'}
    token = record['request_id']
    startup = {
        token + '.single': ('open-singleplayer', 'open_singleplayer'),
        token + '.open': ('open-load', 'open_browser'),
        token + '.select': ('load-local ' + path.name, 'selected'),
        token + '.start': (f"start-loaded {path.name} {date} {setup['country_index']}", 'start'),
    }
    audit.add(prefix + ':one_frontend_start_no_gameplay_orders',
              all(row['intent']['request_id'] == rid and row['status'] == 'received'
                  and all(row['intent'].get(key) == value for key, value in identity.items())
                  and row['receipt'].get('ok') is True and not native_post_intent(row['intent'])
                  and (row['intent']['operation'] != 'native_clock_v1' or row['intent']['payload'] == 'status')
                  for rid, row in requests.items())
              and all(requests[rid]['intent']['operation'] == frontend_operation
                      and requests[rid]['intent']['payload'] == payload
                      and requests[rid]['receipt']['result'] == starting[effect]
                      for rid, (payload, effect) in startup.items())
              and {rid for rid, row in requests.items() if row['intent']['operation'] == frontend_operation
                   and row['intent']['payload'].split(' ', 1)[0] in
                   {'open-singleplayer', 'open-load', 'load-local', 'start-loaded'}} == startup.keys())
    captured = audit_capture(audit, stage / 'baseline', tags, date, identity,
                             prefix + ':baseline', information=information)
    audit.add(prefix + ':new_capture_restored_original_country',
              captured is not None and captured['manifest']['restored_country'] == settled['country'])
    return captured


def verify_native_campaign(name, root=ROOT, write=True, *, skip_save_bytes=False, expected_turns=None):
    name_ok(name)
    root = Path(root)
    directory = root / "runs/campaigns" / name
    audit = Audit(root)
    manifest = audit.read(directory / "manifest.json", "manifest")
    total_actions, total_decisions, complete_turns, total_native_posts, actual_native_posts = 0, 0, 0, 0, 0
    effect_totals = {"verified": 0, "unknown": 0, "not_verified": 0, "missing": 0}
    total_private_decisions = 0
    readiness_usage = {}
    scenario_posts = 0
    peace_orders = []
    if manifest is not None:
        config, entries = manifest["config"], manifest["turns"]
        tags, identity = config["countries"], manifest["game_identity"]
        initial_identity = identity
        from native_session import campaign_epoch_path, campaign_process_epochs
        epochs = audit.section("game_process_epoch_ledger", lambda: campaign_process_epochs(manifest)) or {}
        stage_records = set((directory / 'session_epochs').glob('before_*/native_requests/reattachment.json'))
        if epochs or stage_records:
            audit.add("game_process_epoch_inventory",
                      stage_records == {campaign_epoch_path(directory, index) / 'native_requests' / 'reattachment.json'
                                        for index in epochs})
        turn_limit = config["turn_limit"]
        audit.add("frozen_config_sha256", config_digest(config) == manifest.get("config_sha256"))
        switch_steps = audit.section("model_switch_ledger", lambda: audit_model_switches(audit, manifest)) or []
        projection_schedule = audit.section("native_projection_version_schedule",
                                            lambda: native_projection_schedule(manifest))
        if projection_schedule is not None:
            audit.add("native_projection_version_schedule", True)
        # Preserve the historical check key consumed by existing audit reports.
        audit.add("native_five_country_bounded_campaign_contract", manifest.get("schema") == "iron.native-campaign.v1" and 2 <= len(set(tags)) == len(tags) <= 5
                  and config.get("execution_backend") == "native" and type(turn_limit) is int and 1 <= turn_limit <= 50
                  and type(config["step_hours"]) is int and 1 <= config["step_hours"] <= 360)
        if expected_turns is not None:
            audit.add("requested_turn_count", turn_limit == expected_turns)
        audit.add("initial_raw_clock", type(manifest.get("initial_date_raw")) is int)
        scenario = config.get("scenario")
        deadline = manifest["initial_date_raw"] + scenario["hours"] if scenario else None
        from native_campaign_ending import validate_ending
        ending_enabled = config.get("native_ending") is not None
        ending_spec = audit.section("frozen_native_ending_contract", lambda: validate_ending(
            config.get("native_ending"), participants=tags, public_countries=config.get("observer_countries", ())))
        ending_endpoint = False
        endpoint = bool(entries) and entries[-1].get("final_date_raw") == deadline if scenario else len(entries) == turn_limit
        if scenario and not ending_enabled:
            audit.add("scenario_completion_at_deadline", (manifest.get("status") == "completed") == bool(endpoint))
        audit.add("ordered_turn_indices", [row["index"] for row in entries] == list(range(1, len(entries) + 1)))
        journals = {path.stem: read(path) for path in (directory / "native_requests").glob("*.json")}
        audit.add("unique_native_journal_ids", len(journals) == len({row.get("intent", {}).get("request_id") for row in journals.values()}))
        information = config.get("native_information_queries")
        before = audit_capture(audit, directory / "initial_capture", tags, manifest["initial_date_raw"], identity,
                               "initial_capture", information=information)
        if scenario:
            from native_campaign import check_scenario_opening, scenario_control
            check_scenario_opening(scenario, {"state": before["world"]}, before["snapshots"][tags[0]]["date"])
        scenario_dirs = {path.resolve() for path in (directory / 'trials').glob('turn_*/scenario_war') if path.is_dir()}
        referenced_dirs = {Path(row['scenario_war_phase']).resolve().parent for row in entries if row.get('scenario_war_phase')}
        audit.add('scenario_war_phase_inventory', scenario_dirs == referenced_dirs)
        all_usage, returned_models = Counter(), set()
        private_clock_enabled = config.get("show", {}).get("private_player_reviews") is True
        for entry in entries:
            index, prefix = entry["index"], "turn_" + str(entry["index"])
            if index in epochs:
                epoch = epochs[index]
                captured = audit.section(prefix + ':game_process_epoch', lambda: audit_game_epoch(
                    audit, directory, epoch, tags, before, information=information, skip_save_bytes=skip_save_bytes))
                if captured is not None:
                    before = captured
                identity = epoch['new_process']
            if entry.get("status") != "completed":
                audit.add(prefix + ":committed_completion", None)
                continue

            def turn_audit():
                nonlocal before, total_actions, total_decisions, complete_turns, total_native_posts, scenario_posts
                nonlocal total_private_decisions, ending_endpoint, effect_totals
                trial, turn = directory / "trials" / f"turn_{index:03d}", directory / "turns" / f"turn_{index:03d}"
                execution = directory / "native_turns" / f"turn_{index:03d}"
                result = read(turn / "result.json")
                native = read(execution / ("campaign_result.json" if private_clock_enabled else "result.json"))
                scenario_notice = None
                phase_dir = trial / 'scenario_war'
                due = config.get('show', {}).get('war_milestone')
                from show_context import native_date_hours
                war_due = bool(due and before['manifest']['date_raw'] >= native_date_hours(due['date']))
                has_scenario = bool(entry.get('scenario_war_capture') or entry.get('scenario_war_phase'))
                audit.add(prefix + ':scenario_phase_required_only_at_node', has_scenario == war_due)
                if has_scenario:
                    capture_dir = directory / 'captures' / f'war_before_{index:03d}'
                    audit.add(prefix + ':scenario_paths_are_canonical',
                              Path(entry.get('scenario_war_capture', '')).resolve() == capture_dir.resolve()
                              and Path(entry.get('scenario_war_phase', '')).resolve() == (phase_dir / 'phase.json').resolve())
                    captured = audit_capture(audit, capture_dir, tags, before['manifest']['date_raw'], identity,
                                             prefix + ':war_before', information=information)
                    count, scenario_notice = audit_scenario_war(audit, phase_dir, due, identity, before['manifest']['date_raw'], tags,
                                                                captured, prefix, root_journals=journals)
                    scenario_posts += count
                    before = captured
                if entry.get("peace_baseline_capture"):
                    capture_dir = directory / "captures" / f"peace_before_{index:03d}"
                    audit.add(prefix + ":peace_capture_path", Path(entry["peace_baseline_capture"]).resolve() == capture_dir.resolve())
                    before = audit_capture(audit, capture_dir, tags, before["manifest"]["date_raw"],
                                           identity, prefix + ":peace_before", information=information)
                start_raw = before["manifest"]["date_raw"]
                from native_peace_audit import audit_turn as audit_peace_turn
                audited_peace, peace_calls = audit_peace_turn(audit, trial, execution, entry, config,
                                                            journals, identity, prefix, start_raw)
                peace_orders.extend(audited_peace)
                elapsed = native["step_hours"]
                selection_path = trial / "clock_selection.json"
                selection = read(selection_path) if selection_path.exists() else {"step_hours": config["step_hours"], "reason": "fixed"}
                if "clock_policy" in config:
                    previous_events = [] if index == 1 else read(directory / "turns" / f"turn_{index-1:03d}" / "public_events.json")
                    audit.add(prefix + ":frozen_clock_selection_file", selection_path.is_file())
                    audit_show_clock_selection(audit, selection, config, index, start_raw, bool(before["world"].get("public_wars")),
                                               previous_events, deadline-start_raw if scenario else None, prefix)
                after = audit_capture(audit, directory / "captures" / f"after_{index:03d}", tags, start_raw + elapsed,
                                      identity, prefix + ":capture", information=information)
                audit_deployment_outcomes(audit, trial, directory / 'captures' / f'after_{index:03d}',
                                          after, tags, config.get('show', {}), prefix)
                if scenario:
                    audit.add(prefix + ":scenario_map", result.get("scenario_control") == scenario_control(scenario, after["world"]))
                observed = {tag: read(trial / "observations" / (tag + ".json")) for tag in tags}
                battle_v2 = False
                if config["show"].get("command_review_version") == "v2":
                    review_path = trial / "review_selection.json"
                    review_mode = read(review_path).get("review_mode") if review_path.exists() else config["show"].get("review_mode")
                    battle_v2 = review_mode == "tactical"
                for tag, observation in observed.items():
                    from player_change_review import FLAG, review_options as change_review_options, review_default
                    if config["show"].get("default_war_review_hours") or config["show"].get(FLAG):
                        audit.add(prefix + ":review_options:" + tag, observation.get("review_options_hours", []) ==
                                  change_review_options(config["show"], selection))
                    if native_projection_version(projection_schedule or [], index) in (NATIVE_BRIEF_V3, NATIVE_BRIEF_V4, NATIVE_BRIEF_V5, NATIVE_BRIEF_V6) and observation.get("review_options_hours"):
                        audit.add(prefix + ":review_default:" + tag,
                                  observation.get("review_default_hours") == review_default(config["show"], selection))
                    own = dict(observation); observation_id = own.pop("observation_id")
                    check_history(observation.get("recent_history", []), tag)
                    audit.add(prefix + ":observation_identity_hash:" + tag, observation_id == observation_digest(own)
                              and observation["country"] == tag and observation["match_id"] == name and observation["turn_id"] == index
                              and observation["date_raw"] == start_raw)
                    snap = before["snapshots"][tag]
                    base_observation = observation
                    if native_projection_version(projection_schedule or [], index) == NATIVE_BRIEF_V6:
                        from native_proposal_audit import audit_proposal_revision
                        base_observation = audit_proposal_revision(audit, trial, observation, snap, journals, identity, prefix + ':' + tag)
                    from player_change_review import MANEUVER_ORDERS, maneuver_only
                    if battle_v2:
                        from battle_review_brief import CONTROL_KEY, frozen_controls
                        audit.add(prefix + ":frozen_battle_province_control:" + tag,
                                  base_observation.get(CONTROL_KEY) == frozen_controls(base_observation, before["world"])
                                  and observation.get(CONTROL_KEY) == base_observation.get(CONTROL_KEY))
                    if maneuver_only(config["show"]):
                        audit.add(prefix + ":maneuver_only:" + tag, set(observation["action_options"]) <= MANEUVER_ORDERS
                                  and not observation.get("proposal_revision") and "management_native" not in snap)
                    if config["show"].get("battle_stop_selection"):
                        import battle_stop_selection as stop
                        audit.add(prefix + ":bound_stop_roster:" + tag, observation.get(stop.KEY, []) == stop.roster(base_observation))
                    audit_full_stop_candidates(audit, base_observation, snap, config["show"], prefix + ":" + tag)
                    management_config = {**config, 'enable_management_actions': True} if snap.get('management_native') else config
                    audit_management(audit, base_observation, snap, management_config, prefix + ":" + tag,
                                     plan=read(execution / "plan.json"))
                    audit.add(prefix + ":observation_matches_frozen_snapshot:" + tag,
                              observation["divisions"] == frozen_divisions(tag, snap)
                              and observation["date_raw"] == before["manifest"]["date_raw"]
                              and observation["source"].get("capture") == before["manifest"])
                    diplomacy_block=base_observation.get('diplomacy_actions_native',{})
                    if 'outgoing_target_index' in diplomacy_block:
                        try:
                            diplomacy_actions.validate_target_index(diplomacy_block,journals)
                            target_index_valid=True
                        except (KeyError,TypeError,ValueError):target_index_valid=False
                        audit.add(prefix+':diplomacy_own_target_journals:'+tag,target_index_valid)
                    audit.add(prefix + ':diplomacy_actions_matches_frozen_snapshot:' + tag,
                              base_observation.get('diplomacy_actions_native') == snap.get('diplomacy_actions_native')
                              and (not (config.get('native_diplomacy_send') or config.get('native_diplomacy_reply')) or 'diplomacy_actions_native' in snap))
                    audit.add(prefix + ':advisor_matches_frozen_snapshot:' + tag,
                              observation.get('advisor_native') == snap.get('advisor_native')
                              and (not config.get('native_advisors') or 'advisor_native' in snap))
                    audit.add(prefix + ':trade_matches_frozen_snapshot:' + tag,
                              observation.get('trade_native') == snap.get('trade_native')
                              and (not (config.get('native_resource_trade') or config.get('native_resource_trade_all_resources')) or 'trade_native' in snap)
                              and bool(config.get('native_resource_trade_all_resources')) == (snap.get('trade_native', {}).get('backend') == 'native_resource_trade_v7'))
                    for block_name in sea_air.BLOCKS:
                        audit.add(prefix+':sea_air_matches_frozen_snapshot:'+tag+':'+block_name,observation.get(block_name)==snap.get(block_name))
                    for block_name in army_ef.BLOCKS:
                        audit.add(prefix+':army_ef_matches_frozen_snapshot:'+tag+':'+block_name,observation.get(block_name)==snap.get(block_name))
                    audit.add(prefix+':army_tree_matches_frozen_snapshot:'+tag,observation.get('army_tree_native')==snap.get('army_tree_native'))
                    audit.add(prefix + ':registered_army_matches_frozen_snapshot:' + tag,
                              observation.get('registered_army_native') == snap.get('registered_army_native'))
                    if config.get(justification.FLAG)or justification.BLOCK in snap:
                        block=observation.get(justification.BLOCK,{})
                        if 'own_target_index'in block:
                            try:justification.validate_target_index(block,journals);historical_ok=True
                            except (ValueError,KeyError,TypeError):historical_ok=False
                            audit.add(prefix+':justification_own_historical_sources:'+tag,historical_ok)
                        audit.add(prefix+':justification_matches_frozen_snapshot:'+tag,justification.BLOCK in snap and observation.get(justification.BLOCK)==snap.get(justification.BLOCK))
                    for cancellation in dict.fromkeys(DIPLOMATIC_RELATION_ACTIONS.values()):
                        if cancellation is not access_revoke and (config.get(cancellation.FLAG) or cancellation.BLOCK in snap):
                            scope = ('guarantee' if cancellation is guarantee else
                                     'guarantee_create' if cancellation is guarantee_create else
                                     'improve_relations' if cancellation is improve_relations else 'grantor_access')
                            audit.add(prefix + ':' + scope + '_matches_frozen_snapshot:' + tag,
                                cancellation.BLOCK in snap and observation.get(cancellation.BLOCK)==snap.get(cancellation.BLOCK))
                    if config.get(access_revoke.FLAG) or access_revoke.BLOCK in snap:
                        block=observation.get(access_revoke.BLOCK,{})
                        if 'own_target_index' in block:
                            try:access_revoke.validate_target_index(block,journals);historical_ok=True
                            except (ValueError,KeyError,TypeError):historical_ok=False
                            audit.add(prefix+":renounce_own_historical_sources:"+tag,historical_ok)
                        audit.add(prefix+":renounce_matches_frozen_snapshot:"+tag,access_revoke.BLOCK in snap and observation.get(access_revoke.BLOCK)==snap.get(access_revoke.BLOCK))
                    for d in template_edit.DOMAINS:
                        if d.BLOCK in snap:audit.add(prefix+':'+d.MODULE+'_matches_frozen_snapshot:'+tag,observation.get(d.BLOCK)==snap.get(d.BLOCK))
                    if recruitment.BLOCK in snap:
                        audit.add(prefix+":recruitment_matches_frozen_snapshot:"+tag,observation.get(recruitment.BLOCK)==snap.get(recruitment.BLOCK))
                    if logistics.BLOCK in snap:
                        audit.add(prefix+":logistics_matches_frozen_snapshot:"+tag,observation.get(logistics.BLOCK)==snap.get(logistics.BLOCK))
                    if templates.BLOCK in snap:
                        audit.add(prefix+':templates_match_frozen_snapshot:'+tag,observation.get(templates.BLOCK)==snap.get(templates.BLOCK))
                    if "military" in snap:
                        from native_observation import military_projection
                        expected_military = military_projection(tag, snap, snap["divisions"]["units"])[1]
                        audit.add(prefix + ":military_matches_frozen_snapshot:" + tag,
                                  all(observation["army"].get(key) == value for key, value in expected_military.items()))
                    if "information_context" in snap.get("military", {}):
                        audit.add(prefix + ":information_matches_frozen_snapshot:" + tag,
                                  observation.get("information_context") == snap["military"]["information_context"])
                    from native_campaign import compact_history
                    previous = directory / "trials" / f"turn_{index-1:03d}"
                    previous_result = directory / "turns" / f"turn_{index-1:03d}" / "result.json"
                    expected_history = [] if index == 1 else compact_history(previous, read(previous_result), (tag,))[tag]
                    audit.add(prefix + ":exact_own_history_carry:" + tag, observation.get("recent_history", []) == expected_history)
                    from player_change_review import OFFER, OUTCOME, enabled_for, make_offer
                    if config["show"].get(FLAG) or OFFER in observation or OUTCOME in observation:
                        from native_turn import ARMY_KINDS
                        permitted = enabled_for(config["show"], tag)
                        prior_review = (expected_history or [{}])[-1].get(OUTCOME)
                        audit.add(prefix + ":own_change_review:" + tag,
                                  observation.get(OFFER) == (make_offer(base_observation, snap.get("military", {}),
                                      before["world"], expected_history, ARMY_KINDS) if permitted else None)
                                  and observation.get(OUTCOME) == (prior_review if permitted else None))
                audit.add(prefix + ":compatibility_preserves_native_result", result.get("native_result") == native
                          and result.get("elapsed_game_hours") == elapsed)
                decisions = read(trial / "decision_result.json")
                requests = audit_sealed(audit, trial, observed, decisions, result, prefix, config["action_limit"])
                plan = to_native_plan(requests, observed, step_hours=selection["step_hours"], label=f"{name} turn {index}", save_basename=f"iron_{name}_t{index}")
                if "policy" in selection:
                    plan.update(clock_policy=selection["policy"], clock_selection={"reason": selection["reason"], "shared_clock": True})
                private_calls = []
                if private_clock_enabled:
                    action_count, post_count, private_calls, segment_effects = audit_private_clock(audit, directory, execution, trial,
                        requests, observed, plan, selection, config, switch_steps, journals, identity, result,
                        prefix, skip_save_bytes=skip_save_bytes)
                    for key, value in segment_effects.items():
                        effect_totals[key] += value
                    total_actions += action_count
                    total_native_posts += post_count
                    total_private_decisions += sum(map(len, native["private_review_batches"].values()))
                    audit.add(prefix + ":all_sealed_action_counts", entry.get("action_counts") == {
                        tag: len(requests[tag]["actions"]) + sum(len(row["actions"]) for row in
                            native["private_review_batches"].get(tag, [])) for tag in tags})
                    audit_clock(audit, manifest["initial_date_raw"], selection["step_hours"], index, native,
                                after["manifest"], entry, prefix, start_raw=start_raw)
                else:
                    audit.add(prefix + ":unchanged_native_plan", plan == read(execution / "plan.json"))
                    audit_clock(audit, manifest["initial_date_raw"], plan["step_hours"], index, native, after["manifest"], entry, prefix, start_raw=start_raw)
                    for key, value in audit_native_execution(audit, directory, execution, plan, native, result, journals, identity, prefix, skip_save_bytes=skip_save_bytes).items():
                        effect_totals[key] += value
                    total_actions += sum(len(row["actions"]) for row in requests.values())
                    total_native_posts += sum(len(action_commands(country["tag"], action))
                                              for country in plan["countries"] for action in country["actions"])
                if ending_spec is not None:
                    ending_endpoint = audit_native_ending_at_turn(audit, directory, turn, manifest, entry, result,
                        native, after, ending_spec, deadline, prefix, last=entry is entries[-1])
                audit_published_activity(audit, trial, result, tags, config.get("show", {}), prefix)
                audience_config = config
                for switch in manifest.get("model_switches", []):
                    if switch["first_affected_turn"] <= index:
                        audience_config = apply_model_switch(audience_config, switch["spec"])
                player_config = config
                if any(config["show"].get(k) for k in ("deal_gavel", "backstage_gm", "war_milestone")):
                    from show_context import apply_war_stage, turn_show_context, deal_show
                    show = turn_show_context(apply_war_stage(config["show"], start_raw), directory, index, tags)
                    if scenario_notice is not None:
                        show["scenario_war_notice"] = scenario_notice
                    show["step_hours"] = selection["step_hours"]
                    show["native_projection_version"] = native_projection_version(projection_schedule or [], index)
                    show = deal_show(show, [], index, tags)
                    player_config = {**config, "show": show}
                    audit_observed_show_events(audit, observed, show, prefix, trial=trial)
                if config.get("show", {}).get("operation_window_hours") is not None:
                    from native_campaign import operation_review, apply_operation_review
                    events = [] if index == 1 else read(directory / "turns" / f"turn_{index-1:03d}" / "public_events.json")
                    expected_review = operation_review(directory, index, start_raw, events, player_config["show"])
                    audit.add(prefix + ":frozen_operation_review", read(trial / "review_selection.json") == expected_review)
                    player_config = {**player_config, "show": apply_operation_review(dict(player_config["show"]), directory, expected_review, tags)}
                    audit.add(prefix + ":sealed_operation_review", all(decisions.get("show", {}).get(key) == expected_review[key]
                              for key in ("review_mode", "operation_window_hours", "operation_anchor_turn")))
                calls = audit_players(audit, trial, player_config, observed, decisions, prefix, switch_steps,
                                      audience_config=audience_config, completed_at=entry.get("completed_at"),
                                      projection_version=native_projection_version(projection_schedule or [], index))
                from private_review_clock import model_usage as review_model_usage
                usage = review_model_usage(trial, model_usage)
                audit.add(prefix + ":actual_provider_usage_totals", usage == entry.get("usage") and usage["calls_without_usage"] == 0)
                all_usage.update(usage)
                returned_models.update(row["metadata"].get("returned_model") for row in [*calls.values(), *private_calls, *peace_calls]
                                       if row.get('actual_model_call') is not False)
                for key in ("model_seconds", "native_seconds", "elapsed_seconds"):
                    audit.add(prefix + ":recorded_" + key, isinstance(entry.get(key), (int, float)) and entry[key] >= 0)
                output = directory / ("episodes_postmatch" if entry.get("audience_completed_at") else "episodes") / f"turn_{index:03d}"
                deferred = config.get("audience_timing") == "postmatch" and not entry.get("audience_completed_at")
                audit_episode(audit, output, result, prefix + ":episode")
                audit_export_sources(audit, output, trial, turn, prefix + ":episode",
                                     strict_evidence=bool(config["show"].get("strict_public_context")), audience_deferred=deferred,
                                     explain_only=bool(config["show"].get("table_host")), show=config.get("show"))
                audit_production(audit, output, config, root, prefix + ":production")
                commentary_call = trial / "audience_commentary/model_call.json"
                if not deferred or commentary_call.exists():
                    call = read(commentary_call)
                    effective = effective_config_at(switch_steps, config, call.get("metadata", {}).get("started_at"))
                    if entry.get("audience_completed_at") and call.get("metadata", {}).get("started_at", "") > entry.get("completed_at", ""):
                        effective = audience_config
                    audit_model(audit, call, effective["commentary_model"], prefix + ":commentary_API")
                before = after
                total_decisions += len(requests)
                complete_turns += 1

            audit.section(prefix + ":record_structure", turn_audit)
        if ending_enabled and ending_spec is not None and not entries and manifest.get("status") == "completed":
            from native_campaign_ending import evaluate_ending
            date_raw = manifest["initial_date_raw"]
            expected = evaluate_ending(ending_spec, world=before["world"], date_raw=date_raw,
                turn_index=0, turn_limit=turn_limit, scenario_deadline_raw=deadline)
            ending_endpoint = (expected["finished"] is True and expected["world_same_date"] is True
                and manifest.get("ending") == audit.read(directory / "ending.json", "opening_ending_sidecar") == expected)
            audit.add("opening_ending_recomputed_from_frozen_rules", ending_endpoint)
            if ending_spec.get("capitulations"):
                saved = read(directory / "initial_checkpoint" / "checkpoint.json")
                origin = (saved.get("file_verified") is True and saved.get("receipt", {}).get("ok") is True
                          and all(saved.get(key) == value for key, value in initial_identity.items())
                          and audit_capitulation_save(before["world"], date_raw, Path(saved["path"]), ending_spec))
                audit.add("opening_ending_capitulations_match_save", origin)
                ending_endpoint = ending_endpoint and origin
        if len(entries) + 1 in epochs:
            audit.section('ready_game_process_epoch', lambda: audit_game_epoch(
                audit, directory, epochs[len(entries) + 1], tags, before,
                information=information, skip_save_bytes=skip_save_bytes))
        if ending_enabled:
            endpoint = ending_endpoint
        complete = manifest.get("status") == "completed" and endpoint and all(row.get("status") == "completed" for row in entries)
        audit.add("campaign_committed_completion", True if complete else None)
        audit.add("campaign_provider_usage_totals", dict(all_usage) == manifest.get("usage"))
        audit.add("all_sealed_decisions", total_decisions == len(tags) * len(entries) if complete else None)
        index_path = directory / "index.html"
        committed_indices = [entry["index"] for entry in entries if entry.get("status") == "completed"]
        if committed_indices or not complete:
            audit.add("campaign_index_export", index_path.is_file() and all(
                f'episodes/turn_{index:03d}/index.html' in index_path.read_text(encoding="utf-8")
                and (directory / "episodes" / f"turn_{index:03d}" / "index.html").is_file() for index in
                committed_indices) if committed_indices else None)

        committed_dirs = [directory / "native_turns" / f"turn_{index:03d}" for index in committed_indices]
        folders = list((directory / "native_turns").glob("turn_*")) if complete else committed_dirs
        if private_clock_enabled:
            folders += [path for folder in folders for path in (folder / "private_reviews").glob("review_*")]
        paths = [folder / "audience_facts.jsonl" for folder in folders]
        committed_run_ids = {read(folder / "result.json")["run_id"] for folder in folders}
        journal_posts = {rid for rid, row in journals.items() if native_post_intent(row.get("intent", {}))}
        event_posts = [row["request_id"] for path in paths
                       for row in [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
                       if row.get("event") == "intent" and native_post_intent(row)]
        if not complete:
            journal_posts = {rid for rid in journal_posts if rid.split(".", 1)[0] in committed_run_ids}
        actual_native_posts = len(event_posts)
        audit.add("committed_native_orders_once", len(event_posts) == len(set(event_posts))
                  and set(event_posts) == journal_posts and (not complete or len(event_posts) == total_native_posts))
        audit.add("no_unreferenced_or_replayed_native_orders", True if complete and len(event_posts) == len(set(event_posts)) and set(event_posts) == journal_posts and len(event_posts) == total_native_posts else None if not complete else False)
        from native_campaign_peace import FLAG as peace_flag, MUTATIONS as peace_mutations
        from native_peace_round import OPERATION as peace_operation
        peace_journal_ids = {rid for rid, record in journals.items() if record.get("intent", {}).get("operation") == peace_operation
                             and record["intent"]["payload"].partition(" ")[0] in peace_mutations}
        if config.get(peace_flag) or peace_journal_ids:
            audit.add("no_unreferenced_or_replayed_peace_orders", len(peace_orders) == len(set(peace_orders))
                      and (set(peace_orders) == peace_journal_ids if complete else set(peace_orders) <= peace_journal_ids))
        ready_path = directory / "provider_check.json"
        if ready_path.exists():
            ready = read(ready_path)
            metadata = ready.get("metadata", {})
            readiness_usage = {"calls": 1, **{key: metadata.get("usage", {}).get(key, 0)
                                             for key in ("prompt_tokens", "completion_tokens", "total_tokens")}}
            audit.add("recorded_provider_readiness", ready.get("value") == {"ready": True}
                      and metadata.get("requested_model") == metadata.get("returned_model") == config["model"]["model"]
                      and bool(metadata.get("response_id")))
    counts = Counter(row["status"] for row in audit.checks)
    status = "failed" if counts["failed"] else "incomplete" if counts["missing"] or counts["unknown"] else "passed"
    report = {"schema": "iron.native-campaign-verification.v1", "name": name, "status": status,
              "checked_at": datetime.now(timezone.utc).isoformat(), "counts": dict(counts),
              "turns": complete_turns, "sealed_decisions": total_decisions,
              **({"private_sealed_decisions": total_private_decisions} if manifest and private_clock_enabled else {}),
              "actions": total_actions,
              "effect_verification": dict(effect_totals),
              "native_posts": actual_native_posts, "expected_native_posts": total_native_posts,
              "scenario_posts": scenario_posts, "all_native_posts": actual_native_posts + scenario_posts,
              **({"verified_peace_orders": len(peace_orders)} if manifest is not None and config.get("native_peace_review") else {}),
              "usage": dict(all_usage) if manifest is not None else {},
              "provider_readiness_usage": readiness_usage,
              "all_provider_usage": {key: all_usage.get(key, 0) + readiness_usage.get(key, 0)
                                     for key in ("calls", "prompt_tokens", "completion_tokens", "total_tokens")} if manifest is not None else {},
              "returned_models": sorted(model for model in returned_models if model is not None) if manifest is not None else [],
              "elapsed_seconds": manifest.get("elapsed_seconds") if manifest is not None else None,
              "save_bytes_checked": not skip_save_bytes, "checks": audit.checks}
    if write:
        directory.mkdir(parents=True, exist_ok=True)
        temporary = directory / "verification.tmp"
        temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(directory / "verification.json")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name", required=True)
    parser.add_argument("--skip-save-bytes", action="store_true", help="Skip save-file hashing for cheap partial-run checks; final audit hashes all saves")
    parser.add_argument("--expected-turns", type=int, help="Require the frozen campaign to target this many turns")
    args = parser.parse_args()
    report = verify_native_campaign(args.name, skip_save_bytes=args.skip_save_bytes, expected_turns=args.expected_turns)
    print(json.dumps({key: value for key, value in report.items() if key != "checks"}, ensure_ascii=False))
    issues = [row for row in report["checks"] if row["status"] != "passed"]
    if issues:
        print(json.dumps({"issues": issues}, ensure_ascii=False))
    raise SystemExit({"passed": 0, "failed": 1, "incomplete": 2}[report["status"]])


if __name__ == "__main__":
    main()

