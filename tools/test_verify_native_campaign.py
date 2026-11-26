"""Tamper checks for sealed decisions, exact raw time, and private route projection."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

from model_trial import digest
from native_observation import _digest
from showrunner import check_history
from story_channels import interview_messages, public_context
from verify_campaign import Audit
from verify_native_campaign import (audit_annotation, audit_clock, audit_commentary_normalization,
                                    audit_performance, audit_public_prompt, audit_sealed, projected_history,
                                    response_ids_status, verify_native_campaign, native_projection_schedule,
                                    native_projection_version, versioned_native_brief, NATIVE_BRIEF_V1,
                                    NATIVE_BRIEF_V2, audit_export_sources)


class NativeCampaignAuditTests(unittest.TestCase):
    def test_native_post_classifier_counts_subject_mutations_not_builds_or_reads(self):
        from native_occupation_actions import OPERATION
        from verify_native_campaign import native_post_intent
        for wire, expected in (("release_options 60794089 1 6 1 1 1 8 1 64", True),
                               ("promote 60794089 77 1 current next 10 20 5", True),
                               ("quote_release_options 60794089 1 6 1 1", False),
                               ("quote_promote 60794089 77 1", False), ("release_effect 60794089 1 6 1 8", False)):
            with self.subTest(wire=wire):
                self.assertEqual(native_post_intent({"operation": OPERATION, "payload": wire}), expected)
                self.assertFalse(native_post_intent({"operation": "other", "payload": wire}))

    def test_province_post_classifier_is_operation_and_verb_exact(self):
        from native_province_construction_actions import OPERATION
        from verify_native_campaign import native_post_intent
        for verb in ("province_enqueue_post", "province_remove_post"):
            self.assertTrue(native_post_intent({"operation": OPERATION, "payload": verb + " ENG"}))
            self.assertFalse(native_post_intent({"operation": "other", "payload": verb + " ENG"}))
            self.assertFalse(native_post_intent({"operation": OPERATION, "payload": verb + "_fake ENG"}))
        self.assertFalse(native_post_intent({"operation": OPERATION, "payload": "province_enqueue_build ENG"}))

    def test_private_mail_audits_disabled_replies_without_inventing_sidecars(self):
        from m0_probe import write_json
        from verify_native_campaign import audit_private_mail
        tags = ["GER", "ITA"]
        mail = [{"country": "GER", "to": "ITA", "message": "真实私信", "commitments": []}]
        write_json(self.path / "private_messages.json", mail)
        audit = Audit(self.path)
        self.assertEqual(audit_private_mail(audit, self.path, tags, 1, mail, {}, {"private_replies": False},
                                            "off", tactical=False), mail)
        self.assertTrue(all(row["status"] == "passed" for row in audit.checks))
        unexpected = {"reply_ITA": {"response": {"country": "ITA", "replies": []}}}
        audit = Audit(self.path)
        audit_private_mail(audit, self.path, tags, 1, mail, unexpected, {"private_replies": False},
                           "off", tactical=False)
        self.assertEqual([row["check"] for row in audit.checks if row["status"] == "failed"],
                         ["off:replies_disabled:ITA"])

    def test_full_stop_audit_rebuilds_only_explicit_opt_in_from_frozen_snapshot(self):
        from test_native_observation import active_order_snapshot, observe
        from verify_native_campaign import audit_full_stop_candidates
        data = active_order_snapshot()
        full = observe(snapshots=data, full_stop_candidates=True)
        audit = Audit(self.path)
        audit_full_stop_candidates(audit, full, data, {'full_stop_candidates': True}, 'full')
        self.assertEqual(audit.checks[-1]['status'], 'passed')
        # A self-consistent observation hash alone cannot prove a complete menu.
        for change in ('truncate', 'path', 'date', 'empty', 'no_capability'):
            tampered, frozen = copy.deepcopy(full), copy.deepcopy(data)
            if change == 'truncate':
                tampered['action_options']['division.stop'] = tampered['action_options']['division.stop'][:2]
            elif change in ('path', 'date'):
                key, value = ('expected_path', [12]) if change == 'path' else ('expected_date', 101)
                tampered['action_options']['division.stop'][-1]['args'][key] = value
            elif change == 'empty':
                frozen['divisions']['units'][-2]['path'] = []
            else:
                frozen.pop('native_order_capabilities')
            audit = Audit(self.path)
            audit_full_stop_candidates(audit, tampered, frozen, {'full_stop_candidates': True}, 'bad')
            self.assertEqual(audit.checks[-1]['status'], 'failed', change)
        for show in ({}, {'full_stop_candidates': False}):
            audit = Audit(self.path)
            audit_full_stop_candidates(audit, {}, {}, show, 'legacy')
            self.assertFalse(audit.checks)

    def test_management_audit_binds_new_fields_candidates_and_native_flag(self):
        from test_native_observation import snapshot, observe
        from verify_native_campaign import audit_management
        frozen=snapshot()
        action={'id':'research','type':'research.select','args':{'slot_id':2,'expected_technology':'-',
                'technology':'construction2','expected_date':100},
                'evidence':{'country':'AUS','date_raw':100,'guard_verified':True,'can_execute':True}}
        frozen['management_native']={'research_focus':{
            'capabilities':{'operation':'native_research_focus_v2','ready':True,'abi_ready':True,
                            'live_validated':True,'normal_command_queue':True,'research_select':True},
            'state':{'country':'AUS','date_raw':100,'paused':True,'slots':[{'slot_id':2,'technology':'-'}]},
            'coverage':{'mode':'explicit_proposal_subset','exhaustive':False,'accepted':1},'candidates':[action]}}
        observed=observe(snapshots=frozen,enable_management_actions=True)
        plan={'enable_management_actions':True,'countries':[{'tag':'AUS','actions':[
            {'id':action['id'],'kind':action['type'],**action['args']}]}]}
        audit=Audit(self.path)
        audit_management(audit,observed,frozen,{'enable_management_actions':True},'good',plan=plan)
        self.assertTrue(audit.checks)
        self.assertTrue(all(row['status']=='passed' for row in audit.checks))
        for change in ('candidate','native_guard','native_caps','coverage','order','flag',
                       'frozen_guard','frozen_caps','frozen_country','frozen_date'):
            changed, snap, sealed = copy.deepcopy(observed), copy.deepcopy(frozen), copy.deepcopy(plan)
            if change=='candidate': changed['action_options']['research.select'][0]['args']['technology']='construction3'
            elif change=='native_guard': changed['management_native']['research_focus']['candidates'][0]['evidence']['guard_verified']=False
            elif change=='native_caps': changed['management_native']['research_focus']['capabilities']['ready']=False
            elif change=='coverage': changed['management_candidate_coverage']['research_focus']['accepted']=0
            elif change=='order': changed['management_order_constraints']=[]
            elif change=='flag': sealed.pop('enable_management_actions')
            elif change=='frozen_guard': snap['management_native']['research_focus']['candidates'][0]['evidence']['guard_verified']=False
            elif change=='frozen_caps': snap['management_native']['research_focus']['capabilities']['ready']=False
            elif change=='frozen_country': snap['management_native']['research_focus']['state']['country']='GER'
            elif change=='frozen_date': snap['management_native']['research_focus']['state']['date_raw']=101
            audit=Audit(self.path)
            audit_management(audit,changed,snap,{'enable_management_actions':True},'bad',plan=sealed)
            self.assertTrue(any(row['status']=='failed' for row in audit.checks),change)
        for config in ({},{'enable_management_actions':False}):
            audit=Audit(self.path)
            audit_management(audit,{}, {},config,'legacy',plan={})
            self.assertFalse(audit.checks)
        plan['countries'][0]['actions']=[]; plan.pop('enable_management_actions')
        audit=Audit(self.path)
        audit_management(audit,observed,frozen,{'enable_management_actions':True},'empty',plan=plan)
        self.assertTrue(all(row['status']=='passed' for row in audit.checks))

    def test_native_post_count_includes_guarded_moves_and_group_members(self):
        from native_turn import action_commands
        from verify_native_campaign import NATIVE_POST_PREFIXES
        group={'id':'g','kind':'army.redeploy','expected_date':100,'target':11,
               'units':[{'unit_id':7,'source':10,'expected_path':[]},{'unit_id':8,'source':10,'expected_path':[]}]}
        commands=action_commands('AUS',group)
        commands+=action_commands('AUS',{'id':'s','kind':'division.stop','unit_id':9,'source':10,'expected_path':[11],'expected_date':100})
        self.assertEqual(len(commands),3)
        self.assertTrue(all(payload.startswith(NATIVE_POST_PREFIXES) for _,payload in commands))

    def test_group_posts_are_per_member_not_per_high_level_action(self):
        from native_turn import action_commands
        from verify_native_campaign import audit_native_posts
        action = {'id': 'group', 'kind': 'army.redeploy', 'expected_date': 100, 'target': 11,
                  'units': [{'unit_id': 7, 'source': 10, 'expected_path': []},
                            {'unit_id': 8, 'source': 10, 'expected_path': []}]}
        intents, receipts, facts = [], {}, []
        for i, (op, payload) in enumerate(action_commands('AUS', action)):
            rid = str(i)
            intents.append({'operation': op, 'payload': payload, 'request_id': rid})
            receipts[rid] = {'result': {'posted': True, 'queue_accepted': True}}
            facts.append({'event': 'group_member_effect', 'country': 'AUS', 'action_id': 'group',
                          'unit_id': 7+i, 'member_index': i, 'effect_verified': True,
                          'observed': {'province': 10, 'path': [11]}})
        audit = Audit(self.path)
        audit_native_posts(audit, intents, receipts, [('AUS', action)], facts, 'group')
        self.assertTrue(all(row['status'] == 'passed' for row in audit.checks))
        for bad_intents, bad_facts in ((intents + [intents[0]], facts), (intents, facts[:1])):
            audit = Audit(self.path)
            audit_native_posts(audit, bad_intents, receipts, [('AUS', action)], bad_facts, 'group')
            self.assertTrue(any(row['status'] == 'failed' for row in audit.checks))

    def test_declared_projection_cutover_and_strict_version_contents(self):
        from test_native_observation import observe
        from model_trial import native_brief
        manifest = {"config": {"turn_limit": 12}, "native_projection_versions": [
            {"from_turn": 1, "version": NATIVE_BRIEF_V1}, {"from_turn": 6, "version": NATIVE_BRIEF_V2}]}
        schedule = native_projection_schedule(manifest)
        self.assertEqual([native_projection_version(schedule, turn) for turn in (1, 5, 6, 12)],
                         [NATIVE_BRIEF_V1, NATIVE_BRIEF_V1, NATIVE_BRIEF_V2, NATIVE_BRIEF_V2])
        observed = observe()
        current = versioned_native_brief(observed, NATIVE_BRIEF_V2)
        self.assertEqual(current, native_brief(observed))
        self.assertEqual(current["divisions"][1], {"id": 8, "location": 10, "path": [11]})
        old = versioned_native_brief(observed, NATIVE_BRIEF_V1)
        self.assertEqual(set(current) - set(old), {"divisions", "division_notice"})
        self.assertEqual(old, {key: value for key, value in current.items()
                               if key not in ("divisions", "division_notice")})
        self.assertEqual(native_projection_version(native_projection_schedule({"config": {"turn_limit": 12}}), 1),
                         NATIVE_BRIEF_V1)
        with self.assertRaises(ValueError):
            versioned_native_brief(observed, "infer-from-missing-fields")

    def test_projection_schedule_rejects_unknown_unsorted_and_uncovered_versions(self):
        valid = {"from_turn": 1, "version": NATIVE_BRIEF_V1}
        for rows in ([], [{"from_turn": 6, "version": NATIVE_BRIEF_V2}],
                     [{**valid, "version": "unknown"}], [{**valid, "from_turn": True}],
                     [valid, valid], [valid, {"from_turn": 13, "version": NATIVE_BRIEF_V2}],
                     [{**valid, "inferred": True}]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                native_projection_schedule({"config": {"turn_limit": 12}, "native_projection_versions": rows})

    def test_director_persona_is_exact_frozen_input_not_unchecked_extra_payload(self):
        trial, output, turn = self.path / "trial", self.path / "output", self.path / "turn"
        content = {"title": "Summary", "facts": [], "analysis": [], "jokes": [], "highlights": []}
        commentary = {"audience": "audience_full", "content": content, "evidence_sha256": digest([])}
        self.write("output/episode.json", {"turn_id": 1, "events": []})
        self.write("trial/audience_commentary/commentary.json", commentary)
        show = {"table_host": True, "host_table_brief": True, "host_profile": {"persona": "frozen persona"}}
        original = {"turn_id": 1, "events": [], "task": "Explain", "主持人设": "frozen persona"}
        for change, passed in (({}, True), ({"主持人设": "tampered"}, False),
                               ({"admin": "extra"}, False), ({"events": [{"id": "forged"}]}, False)):
            payload = {**original, **change}
            self.write("trial/audience_commentary/model_call.json", {"audience": "audience_full", "response": content,
                       "messages": [{}, {"content": json.dumps(payload)}]})
            audit = Audit(self.path)
            audit_export_sources(audit, output, trial, turn, "director", show=show)
            check = next(row for row in audit.checks if row["check"].endswith("director_exact_audience_evidence"))
            self.assertEqual(check["status"], "passed" if passed else "failed")
        audit = Audit(self.path)
        self.write("trial/audience_commentary/model_call.json", {"audience": "audience_full", "response": content,
                   "messages": [{}, {"content": json.dumps({key: value for key, value in original.items()
                                                            if key != "主持人设"})}]})
        audit_export_sources(audit, output, trial, turn, "missing", show=show)
        self.assertTrue(any(row["status"] == "failed" for row in audit.checks))
        legacy = Audit(self.path)
        audit_export_sources(legacy, output, trial, turn, "legacy")
        self.assertTrue(all(row["status"] == "passed" for row in legacy.checks))

    def test_zero_interviews_are_empty_not_pending_and_reject_unrequested_calls(self):
        self.write("performance.json", {"schema": "iron.performance.v1", "host": [], "interviews": [], "writeback": False})
        self.write("public_diplomacy.json", [])
        config = {"countries": ["AUS"], "audience_timing": "postmatch",
                  "performance": {"enabled": True, "public_host": False, "interviews_per_turn": 0}}
        audit = Audit(self.path)
        audit_performance(audit, self.path, config, self.observations, {}, "done")
        self.assertTrue(all(row["status"] == "passed" for row in audit.checks))
        self.assertFalse(any(row["check"].endswith("audience_interviews_pending") for row in audit.checks))
        for interviews, calls in (([], {"audience_interview_AUS": {}}), ([{"country": "AUS"}], {})):
            self.write("performance.json", {"schema": "iron.performance.v1", "host": [], "interviews": interviews, "writeback": False})
            audit = Audit(self.path)
            audit_performance(audit, self.path, config, self.observations, calls, "unexpected")
            self.assertTrue(any(row["status"] == "failed" for row in audit.checks))

    def test_manifest_contract_accepts_two_to_five_and_rejects_single_or_duplicate_players(self):
        from campaign import config_digest
        tags = ["GER", "ITA", "FRA", "ENG", "SOV", "JAP"]
        for players in [tags[:size] for size in range(1, 7)] + [["GER", "GER"]]:
            with self.subTest(players=players):
                config = {"countries": players, "turn_limit": 1, "step_hours": 24,
                          "execution_backend": "native"}
                manifest = {"name": "case", "schema": "iron.native-campaign.v1", "status": "running",
                            "config": config, "config_sha256": config_digest(config), "turns": [],
                            "game_identity": {}, "initial_date_raw": 100, "usage": {}}
                self.write("runs/campaigns/case/manifest.json", manifest)
                report = verify_native_campaign("case", self.path, write=False)
                contract = next(row for row in report["checks"]
                                if row["check"] == "native_five_country_bounded_campaign_contract")
                expected = "passed" if 2 <= len(set(players)) == len(players) <= 5 else "failed"
                self.assertEqual(contract["status"], expected)

    def test_placeholder_ids_remain_unknown_and_real_duplicates_fail(self):
        self.assertIsNone(response_ids_status(["real-1", "chatcmpl-0", "chatcmpl-0"]))
        self.assertIsNone(response_ids_status([None, "real-1"]))
        self.assertFalse(response_ids_status(["real-1", "real-1"]))
        self.assertTrue(response_ids_status(["real-1", "real-2"]))

    def test_section_contains_attribute_error_instead_of_aborting(self):
        audit = Audit(self.path)
        audit.section("probe", lambda: (None).missing)
        row = next(row for row in audit.checks if row["check"] == "probe")
        self.assertEqual(row["status"], "failed")
        self.assertIn("AttributeError", row.get("detail", ""))

    def test_report_aggregates_effect_verification_counts(self):
        from campaign import config_digest
        config = {"countries": ["GER", "ITA"], "turn_limit": 1, "step_hours": 24,
                  "execution_backend": "native"}
        manifest = {"name": "case", "schema": "iron.native-campaign.v1", "status": "running",
                    "config": config, "config_sha256": config_digest(config), "turns": [],
                    "game_identity": {}, "initial_date_raw": 100, "usage": {}}
        self.write("runs/campaigns/case/manifest.json", manifest)
        report = verify_native_campaign("case", self.path, write=False)
        self.assertEqual(report["effect_verification"],
                         {"verified": 0, "unknown": 0, "not_verified": 0, "missing": 0})

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)
        observation = {"match_id": "fixture", "turn_id": 1, "country": "AUS",
                       "date": "1936.5.24.4", "date_raw": 60762795,
                       "execution_backend": "native", "action_options": {}}
        observation["observation_id"] = _digest(observation)
        self.observations = {"AUS": observation}
        self.request = {key: observation[key] for key in ("match_id", "turn_id", "country", "date", "observation_id")}
        self.request.update(actions=[], reason="Keep current orders")
        self.decisions = {"status": "approved", "request_hashes": {"AUS": digest(self.request)},
                          "referee": {"reviews": [{"country": "AUS", "approved": True,
                                                     "request_sha256": digest(self.request)}]}}
        self.result = {"requests": {"AUS": copy.deepcopy(self.request)}}
        for folder in ("private_decisions", "requests"):
            self.write(folder + "/AUS.json", self.request)
        self.write("model_calls/decision_AUS.json", {"response": self.request})

    def write(self, path, value):
        target = self.path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(value), encoding="utf-8")

    def sealed_audit(self):
        audit = Audit(self.path)
        audit_sealed(audit, self.path, self.observations, self.decisions, self.result, "turn_1", 2)
        return audit

    def test_deferred_interviews_are_pending_not_missing_live_content(self):
        self.write("performance.json", {"schema": "iron.performance.v1", "host": [], "interviews": [], "writeback": False})
        self.write("public_diplomacy.json", [])
        config = {"countries": ["AUS"], "audience_timing": "postmatch",
                  "performance": {"enabled": True, "public_host": False, "interviews_per_turn": 1}}
        audit = Audit(self.path)
        audit_performance(audit, self.path, config, self.observations, {}, "deferred")
        self.assertFalse(any(row["status"] == "failed" for row in audit.checks))
        self.assertTrue(any(row["check"].endswith("audience_interviews_pending") and row["status"] == "unknown"
                            for row in audit.checks))
        config["audience_timing"] = "inline"
        audit = Audit(self.path)
        audit_performance(audit, self.path, config, self.observations, {}, "inline")
        self.assertTrue(any(row["status"] == "failed" for row in audit.checks))

    def test_original_sealed_decision_accepted(self):
        audit = self.sealed_audit()
        self.assertTrue(audit.checks)
        self.assertTrue(all(row["status"] == "passed" for row in audit.checks))

    def test_match_identity_confirmation_preserves_original_orders_and_reason(self):
        from model_trial import match_identity_repair_messages
        raw = {**self.request, 'match_id': 'mistyped'}
        repair_label = 'decision_AUS_match_identity_repair1'
        self.write('model_calls/decision_AUS.json', {'response': raw, 'metadata': {'requested_model': 'same-model'},
                                                  'match_identity_repair': repair_label})
        confirmed = {'phase': 'decision_identity_repair', 'country': 'AUS', 'response': self.request,
                     'messages': match_identity_repair_messages(raw, self.observations['AUS']),
                     'metadata': {'requested_model': 'same-model'}}
        self.write('model_calls/' + repair_label + '.json', confirmed)
        self.assertTrue(all(row['status'] == 'passed' for row in self.sealed_audit().checks))
        confirmed['response'] = {**self.request, 'reason': 'Changed'}
        self.write('model_calls/' + repair_label + '.json', confirmed)
        self.assertTrue(any(row['status'] == 'failed' for row in self.sealed_audit().checks))

    def test_changed_sealed_reason_rejected_even_with_valid_identity(self):
        changed = {**self.request, "reason": "Changed after referee approval"}
        self.write("private_decisions/AUS.json", changed)
        audit = self.sealed_audit()
        self.assertTrue(any(row["status"] == "failed" and "unchanged_model_referee_execution" in row["check"] for row in audit.checks))

    def test_changed_executed_action_list_rejected(self):
        self.result["requests"]["AUS"]["actions"] = [{"id": "invented", "type": "division.move", "args": {}}]
        audit = self.sealed_audit()
        self.assertTrue(any(row["status"] == "failed" for row in audit.checks))

    def test_native_deadline_before_turn_cap_requires_matching_save_and_ending(self):
        from native_campaign_ending import evaluate_ending
        from show_context import native_date_hours
        from verify_native_campaign import audit_native_ending_at_turn

        date = '1939.11.20.14'
        raw = native_date_hours(date)
        spec = {'deadline_date_raw': raw}
        world = {'date_raw': raw, 'provinces': {}}
        captured = {'manifest': {'date_raw': raw}, 'world': world}
        ending = evaluate_ending(spec, world=world, date_raw=raw, turn_index=2, turn_limit=8)
        manifest = {'config': {'turn_limit': 8}, 'status': 'completed', 'ending': ending}
        entry = {'index': 2, 'final_date_raw': raw, 'final_date': date}
        checkpoint = self.path / 'boundary.hoi4'
        checkpoint.write_text(f'HOI4txt\ndate="{date}"\n', encoding='ascii')
        native = {'date_raw': raw, 'save': {'path': str(checkpoint), 'basename': 'boundary',
                                           'file_verified': True, 'handler_ack': {'ok': True}}}
        result = {'ending': ending, 'final_save': {'name': 'boundary', 'path': str(checkpoint),
                                                  'parsed_date': date, 'file_verified': True}}
        self.write('ending.json', ending)
        self.write('turn/ending.json', ending)

        def check():
            audit = Audit(self.path)
            finished = audit_native_ending_at_turn(audit, self.path, self.path / 'turn', manifest, entry,
                result, native, captured, spec, None, 'turn_2', last=True)
            return finished, audit.checks

        finished, checks = check()
        self.assertTrue(finished)
        self.assertTrue(all(row['status'] == 'passed' for row in checks), checks)
        checkpoint.write_text('HOI4txt\ndate="1939.11.20.13"\n', encoding='ascii')
        finished, checks = check()
        self.assertFalse(finished)
        self.assertIn({'check': 'turn_2:ending_same_date_native_save', 'status': 'failed'}, checks)
        checkpoint.write_text(f'HOI4txt\ndate="{date}"\n', encoding='ascii')
        self.write('ending.json', {**ending, 'reason': 'turn_limit'})
        finished, checks = check()
        self.assertFalse(finished)
        self.assertIn({'check': 'turn_2:ending_matches_campaign_commit', 'status': 'failed'}, checks)

    def test_one_extra_native_hour_rejected(self):
        audit = Audit(self.path)
        initial, hours, index = 60762795, 360, 5
        expected = initial + hours * index
        native = {"step_hours": hours, "date_raw": expected}
        capture, entry = {"date_raw": expected}, {"final_date_raw": expected}
        audit_clock(audit, initial, hours, index, native, capture, entry, "original")
        self.assertEqual(audit.checks[-1]["status"], "passed")
        native["date_raw"] += 1
        audit_clock(audit, initial, hours, index, native, capture, entry, "tampered")
        self.assertEqual(audit.checks[-1]["status"], "failed")

    def test_adaptive_clock_uses_previous_actual_endpoint(self):
        audit = Audit(self.path)
        native = {"step_hours": 24, "requested_step_hours": 24, "remaining_budget_hours": 0, "date_raw": 1100}
        audit_clock(audit, 1000, 24, 3, native, {"date_raw": 1100}, {"final_date_raw": 1100}, "adaptive", start_raw=1076)
        self.assertTrue(all(row["status"] == "passed" for row in audit.checks))

    def test_safe_public_boundary_can_finish_before_budget(self):
        audit = Audit(self.path)
        state = {"date_raw": 1006, "paused": True, "played_index": 3, "country_index": 3}
        native = {"step_hours": 6, "requested_step_hours": 24, "remaining_budget_hours": 18,
                  "date_raw": 1006, "early_end": {"reason": "public_state_changed", "remaining_budget_hours": 18,
                    "details": {"war_changed": True}, "state": state, "clock": {"paused": True, "remaining_hours": 0}}}
        audit_clock(audit, 1000, 24, 1, native, {"date_raw": 1006}, {"final_date_raw": 1006}, "safe", start_raw=1000)
        self.assertTrue(all(row["status"] == "passed" for row in audit.checks))
        native["early_end"]["details"]["controller_changed"] = True
        audit_clock(audit, 1000, 24, 1, native, {"date_raw": 1006}, {"final_date_raw": 1006}, "unsafe", start_raw=1000)
        self.assertEqual(audit.checks[-1]["status"], "failed")

    def test_unrecorded_short_clock_and_pending_choice_cannot_complete(self):
        for early in (None, {"reason": "pending_decision"}):
            audit = Audit(self.path)
            native = {"step_hours": 6, "date_raw": 1006, "early_end": early}
            audit_clock(audit, 1000, 24, 1, native, {"date_raw": 1006}, {"final_date_raw": 1006}, "unsafe", start_raw=1000)
            self.assertTrue(any(row["status"] == "failed" for row in audit.checks))

    def public_messages(self):
        observation = self.observations["AUS"]
        messages = [{"role": "system", "content": "public"}, {"role": "user", "content": json.dumps({
            "task": "speak", "own_observation": {"identity": {key: observation[key] for key in
                 ("match_id", "turn_id", "country", "date", "observation_id")}},
            "public_diplomacy": [], "own_memory": {"secret": "own plan"}})}]
        return public_context(messages, observation)

    def test_final_public_prompt_rejects_private_memory_after_projection(self):
        observation = self.observations["AUS"]
        messages = self.public_messages()
        audit = Audit(self.path)
        audit_public_prompt(audit, messages, observation, "safe")
        self.assertTrue(all(row["status"] == "passed" for row in audit.checks))
        payload = json.loads(messages[1]["content"])
        payload["own_observation"]["own_memory"] = {"records": [{"private_letters": ["secret"]}]}
        messages[1]["content"] = json.dumps(payload)
        audit_public_prompt(audit, messages, observation, "leak")
        self.assertTrue(any(row["status"] == "failed" and "final_public_allowlist" in row["check"] for row in audit.checks))

    def test_host_projection_receipt_audits_lossless_array_envelope_and_legacy_dict(self):
        import hashlib
        from story_channels import public_commentary_messages, project_public_commentary, public_commentary_projection_receipt
        from test_native_observation import observe
        own = observe("AUS")
        public = [{"id":"public1", "country":"AUS", "round":1, "message":"继续准备。"}]
        self.write("public_diplomacy.json", public)
        config = {"countries":["AUS"], "show":{},
                  "performance":{"enabled":True,"public_host":True,"interviews_per_turn":0}}
        row = {"ref":"public1", "text":"先把准备办完。"}
        for raw in ({"commentary":[row]}, [row], [row,{"ref":"private-secret","text":"不应发布"}]):
            projected, dropped = project_public_commentary(raw, {"public1"})
            expected = public_commentary_projection_receipt(raw, dropped)
            call = {"messages":public_commentary_messages(own,public,show={}), "response":copy.deepcopy(raw)}
            if expected is not None:
                call["host_projection"] = expected
            host=[]
            for i, item in enumerate(projected["commentary"]):
                identity=hashlib.sha256(json.dumps(item,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
                host.append({"id":"host-"+identity,"visibility":"public","source_kind":"host_commentary",
                             "message":item["text"],"refs":[item["ref"]],"index":i})
            self.write("performance.json",{"schema":"iron.performance.v1","host":host,"interviews":[],"writeback":False})
            audit=Audit(self.path)
            audit_performance(audit,self.path,config,{"AUS":own},{"public_host":call},"good")
            self.assertTrue(all(r["status"]=="passed"for r in audit.checks),audit.checks)
            self.assertEqual(call["response"],raw)
            bad=copy.deepcopy(call);bad["host_projection"]={"method":"sourced_public_commentary.v1","dropped":[]}
            audit=Audit(self.path)
            audit_performance(audit,self.path,config,{"AUS":own},{"public_host":bad},"bad")
            self.assertTrue(any(r["check"].endswith(":host_projection_receipt")and r["status"]=="failed"for r in audit.checks))
            if isinstance(raw,list):
                bad=copy.deepcopy(call);bad.pop("host_projection",None)
                audit=Audit(self.path)
                audit_performance(audit,self.path,config,{"AUS":own},{"public_host":bad},"missing")
                self.assertTrue(any(r["check"].endswith(":host_projection_receipt")and r["status"]=="failed"for r in audit.checks))

    def test_public_host_cannot_cite_a_sealed_decision(self):
        messages = self.public_messages()
        payload = json.loads(messages[1]["content"])
        payload["public_host_messages"] = [{"id": "host-1", "visibility": "public", "source_kind": "host_commentary",
            "message": "I know the secret orders", "refs": ["sealed-AUS"]}]
        messages[1]["content"] = json.dumps(payload)
        audit = Audit(self.path)
        audit_public_prompt(audit, messages, self.observations["AUS"], "host", host=False)
        self.assertEqual(audit.checks[0]["status"], "failed")

    def test_public_commitment_memory_survives_final_prompt_reprojection(self):
        messages = self.public_messages()
        payload = json.loads(messages[1]["content"])
        payload["public_commitment_memory"] = [{"country": "AUS", "to": None, "text": "公开承诺", "visibility": "public"}]
        messages[1]["content"] = json.dumps(payload)
        audit = Audit(self.path)
        audit_public_prompt(audit, messages, self.observations["AUS"], "public")
        self.assertTrue(all(row["status"] == "passed" for row in audit.checks))

    def test_private_commitment_cannot_hide_under_public_memory_alias(self):
        messages = self.public_messages()
        payload = json.loads(messages[1]["content"])
        payload["public_commitment_memory"] = [{"country": "GER", "to": "ITA", "text": "私密承诺", "visibility": "private"}]
        messages[1]["content"] = json.dumps(payload)
        audit = Audit(self.path)
        audit_public_prompt(audit, messages, self.observations["AUS"], "leak")
        self.assertEqual(audit.checks[0]["status"], "failed")

    def test_interview_cannot_receive_another_countrys_seal(self):
        observation = {**self.observations["AUS"], "divisions": [], "army": {"wars": []},
                       "naval_air": {"air_wings": [], "task_forces": []}, "unavailable": {}}
        private, intent = {"sent": [], "received": []}, {"country": "AUS"}
        self.write("private_diplomacy/AUS.json", private)
        self.write("private_intents/AUS.json", intent)
        self.write("public_diplomacy.json", [])
        config = {"countries": ["AUS"], "performance": {"enabled": True, "public_host": False}}
        interview = {"country": "AUS", "answer": "My own answer", "question": "How do you feel?", "visibility": "audience_only"}
        self.write("performance.json", {"schema": "iron.performance.v1", "host": [], "interviews": [interview], "writeback": False})
        call = {"messages": interview_messages(observation, self.request, interview["question"], public=[], private=private, intent=intent),
                "response": {"country": "AUS", "answer": interview["answer"]}}
        audit = Audit(self.path)
        audit_performance(audit, self.path, config, {"AUS": observation}, {"audience_interview_AUS": call}, "safe")
        self.assertTrue(all(row["status"] == "passed" for row in audit.checks))
        payload = json.loads(call["messages"][1]["content"])
        payload["materials"]["locked_decision"] = {"country": "GER", "reason": "Secret enemy orders"}
        call["messages"][1]["content"] = json.dumps(payload)
        audit_performance(audit, self.path, config, {"AUS": observation}, {"audience_interview_AUS": call}, "leak")
        self.assertTrue(any(row["status"] == "failed" and "interview_exact_own_scope" in row["check"] for row in audit.checks))

    def commentary_fixture(self):
        from episode import normalize_commentary_quotes
        base = {"events": [{"id": "T1-E001", "text": "公开发言，接下来继续。"}]}
        raw = {"title": "回顾", "facts": [{"evidence_id": "T1-E001", "quote": "公开发言。"}],
               "analysis": [], "jokes": [], "highlights": []}
        normalized, changes = normalize_commentary_quotes(raw, base)
        call = {"audience": "audience_full", "response": raw,
                "normalized_response": normalized, "normalizations": changes}
        commentary = {"audience": "audience_full", "content": copy.deepcopy(normalized), "normalizations": copy.deepcopy(changes)}
        return base, call, commentary

    def test_commentary_terminal_period_repair_recomputed_from_raw(self):
        base, call, commentary = self.commentary_fixture()
        audit = Audit(self.path)
        audit_commentary_normalization(audit, call, commentary, base, "commentary")
        self.assertTrue(all(row["status"] == "passed" for row in audit.checks))
        self.assertEqual(call["response"]["facts"][0]["quote"], "公开发言。")
        self.assertEqual(commentary["content"]["facts"][0]["quote"], "公开发言")

    def test_commentary_tampered_normalized_value_or_receipt_rejected(self):
        for target in ("normalized_response", "normalizations"):
            base, call, commentary = self.commentary_fixture()
            if target == "normalized_response":
                call[target] = {**call[target], "facts": []}
            else:
                call[target] = []
                commentary[target] = []
            audit = Audit(self.path)
            audit_commentary_normalization(audit, call, commentary, base, "tampered")
            self.assertEqual(audit.checks[-1]["status"], "failed")

    def test_projected_private_history_rejects_unaddressed_inbox(self):
        own = {"own_decision": {"country": "AUS"}, "own_intent": {"country": "AUS"},
               "own_private_diplomacy": {"sent": [], "received": [{"country": "GER", "to": "ITA", "message": "secret"}]}}
        with self.assertRaisesRegex(ValueError, "unaddressed private diplomacy"):
            check_history(projected_history([own]), "AUS")

    def test_annotation_repair_cannot_change_public_speech(self):
        original = {"country": "AUS", "message": "Original exact words", "commitments": []}
        changed = {**original, "message": "Rewritten diplomatic offer"}
        record = {"response": original, "normalized_response": changed, "annotation_repair": "repair"}
        calls = {"repair": {"response": changed, "messages": [{}, {"content": "{}"}]}}
        audit = Audit(self.path)
        audit_annotation(audit, record, calls, "public")
        self.assertEqual(audit.checks[-1]["status"], "failed")

    def annotation_fixture(self):
        from communication_annotations import project_commitment_quotes
        raw = {"country": "SWI", "extra_model_note": "not a typed channel field", "replies": [
            {"to": "ITA", "message": "收到，我知道了。", "commitments": [
                {"text": "我会保持中立", "to": "SWI", "due_turn": 8}]}]}
        typed = {key: value for key, value in raw.items() if key != "extra_model_note"}
        projected, changes = project_commitment_quotes(typed)
        return {"phase": "reply", "response": raw, "normalized_response": projected,
                "messages": [{}, {"content": json.dumps({"own_observation": {"identity": {"turn_id": 8}}})}],
                "normalizations": ["extra_model_note"],
                "annotation_projection": {"method": "literal_commitment_projection.v1", "changes": changes}}

    def test_foreign_promise_annotation_omission_preserves_literal_reply(self):
        record = self.annotation_fixture()
        audit = Audit(self.path)
        audit_annotation(audit, record, {}, "reply")
        self.assertEqual(audit.checks[-1]["status"], "passed")
        self.assertEqual(record["response"]["replies"][0]["commitments"][0]["text"], "我会保持中立")
        self.assertEqual(record["normalized_response"]["replies"][0]["commitments"], [])

    def test_annotation_projection_forged_receipt_or_normalization_rejected(self):
        for field in ("changes", "normalizations", "method"):
            record = self.annotation_fixture()
            if field == "normalizations":
                record[field].append("replies")
            else:
                record["annotation_projection"][field] = [] if field == "changes" else "forged"
            audit = Audit(self.path)
            audit_annotation(audit, record, {}, "forged")
            self.assertEqual(audit.checks[-1]["status"], "failed")

    def test_annotation_projection_cannot_change_speech_recipient_or_aside(self):
        for key in ("message", "to"):
            record = self.annotation_fixture()
            record["normalized_response"]["replies"][0][key] = "forged"
            audit = Audit(self.path)
            audit_annotation(audit, record, {}, "changed")
            self.assertEqual(audit.checks[-1]["status"], "failed")

    def test_projection_handles_null_note_without_rewriting_public_asides(self):
        from communication_annotations import project_commitment_quotes
        raw = {"country": "SWI", "message": "我保持中立，明白。", "commitments_note": None,
               "public_asides": [{"about": "ITA", "stance": "质问", "ref": "speech-1", "text": "你呢？"}],
               "commitments": [{"text": "我保持中立。", "to": None, "due_turn": 8}]}
        expected, changes = project_commitment_quotes({key: value for key, value in raw.items() if key != "commitments_note"})
        record = {"phase": "diplomacy", "response": raw, "normalized_response": expected,
                  "messages": [{}, {"content": json.dumps({"own_observation": {"identity": {"turn_id": 8}}})}],
                  "normalizations": ["null commitments_note"],
                  "annotation_projection": {"method": "literal_commitment_projection.v1", "changes": changes}}
        audit = Audit(self.path)
        audit_annotation(audit, record, {}, "public")
        self.assertEqual(audit.checks[-1]["status"], "passed")
        record["normalized_response"]["public_asides"][0]["text"] = "另一个问题"
        audit_annotation(audit, record, {}, "changed")
        self.assertEqual(audit.checks[-1]["status"], "failed")

    def delivery_fixture(self, *, annotations=False):
        from communication_annotations import project_commitment_quotes, project_reply_routes
        raw = {"country": "ITA", "replies": [
            {"to": "AUS", "message": "我支持你，明白。", "commitments": [{"text": "我支持你。", "to": "AUS", "due_turn": 17}]},
            {"to": "SWI", "message": "未获准送达的原文"},
            {"to": "AUS", "message": "重复回复原文"}]}
        if not annotations:
            raw["replies"][0].pop("commitments")
        received = [{"country": "AUS", "to": "ITA", "message": "来信"}]
        routed, rejected = project_reply_routes(raw, "ITA", received)
        record = {"phase": "reply", "country": "ITA", "response": raw, "normalized_response": routed,
                  "messages": [{}, {"content": json.dumps({"own_observation": {"identity": {"turn_id": 17}},
                                                          "own_private_diplomacy": {"received": received}})}],
                  "delivery_projection": {"method": "current_sender_delivery.v1", "rejected": rejected}}
        if annotations:
            projected, changes = project_commitment_quotes(routed, turn_id=17)
            record["normalized_response"] = projected
            record["annotation_projection"] = {"method": "literal_commitment_projection.v1", "changes": changes}
        return record

    def test_reply_delivery_projection_keeps_first_sender_and_retains_rejections(self):
        record = self.delivery_fixture()
        audit = Audit(self.path)
        audit_annotation(audit, record, {}, "delivery")
        self.assertTrue(all(row["status"] == "passed" for row in audit.checks))
        self.assertEqual(len(record["response"]["replies"]), 3)
        self.assertEqual(len(record["normalized_response"]["replies"]), 1)
        self.assertEqual([row["reason"] for row in record["delivery_projection"]["rejected"]],
                         ["not_a_current_sender", "duplicate_reply"])

    def test_country_whitespace_receipt_composes_with_reply_delivery(self):
        record = self.delivery_fixture()
        record['response']['country'] += '\n'
        record['identity_whitespace_trimmed'] = True
        payload = json.loads(record['messages'][1]['content'])
        payload['own_observation']['identity']['country'] = 'ITA'
        record['messages'][1]['content'] = json.dumps(payload)
        audit = Audit(self.path)
        audit_annotation(audit, record, {}, 'trimmed')
        self.assertTrue(all(row['status'] == 'passed' for row in audit.checks), audit.checks)
        record['response']['country'] = 'AUS\n'
        audit_annotation(audit, record, {}, 'tampered')
        self.assertTrue(any(row['status'] == 'failed' for row in audit.checks))

    def test_country_whitespace_receipt_composes_with_rejected_public_asides(self):
        aside = {'about': 'GER', 'stance': '追问', 'ref': 'missing', 'text': '旁注'}
        raw = {'country': 'AUS\n', 'message': '原话', 'public_asides': [aside]}
        payload = {'own_observation': {'identity': {'country': 'AUS', 'turn_id': 7}},
                   'participants': ['AUS', 'GER'], 'public_diplomacy': [], 'public_board': [],
                   'public_host_messages': [], 'public_history': []}
        record = {'phase': 'diplomacy', 'country': 'AUS', 'response': raw,
                  'normalized_response': {**raw, 'country': 'AUS', 'public_asides': []},
                  'identity_whitespace_trimmed': True, 'messages': [{}, {'content': json.dumps(payload)}],
                  'aside_projection': {'rejected': [{'aside': aside, 'reason': 'Public aside must reference a supplied public source ID'}]}}
        audit = Audit(self.path)
        audit_annotation(audit, record, {}, 'aside')
        self.assertTrue(all(row['status'] == 'passed' for row in audit.checks), audit.checks)
        record['aside_projection']['rejected'][0]['reason'] = 'wrong'
        audit_annotation(audit, record, {}, 'tampered')
        self.assertTrue(any(row['status'] == 'failed' for row in audit.checks))

    def test_reply_route_projection_precedes_literal_commitment_projection(self):
        record = self.delivery_fixture(annotations=True)
        audit = Audit(self.path)
        audit_annotation(audit, record, {}, "chain")
        self.assertTrue(all(row["status"] == "passed" for row in audit.checks))
        self.assertEqual(record["normalized_response"]["replies"][0]["commitments"][0]["text"], "我支持你")

    def test_reply_delivery_receipt_or_retained_speech_tampering_rejected(self):
        for target in ("receipt", "message", "recipient", "inbox"):
            record = self.delivery_fixture()
            if target == "receipt":
                record["delivery_projection"]["rejected"][0]["country"] = "GER"
            elif target == "message":
                record["normalized_response"]["replies"][0]["message"] = "改写"
            elif target == "recipient":
                record["normalized_response"]["replies"][0]["to"] = "SWI"
            else:
                payload = json.loads(record["messages"][1]["content"])
                payload["own_private_diplomacy"]["received"] = []
                record["messages"][1]["content"] = json.dumps(payload)
            audit = Audit(self.path)
            audit_annotation(audit, record, {}, "tampered")
            self.assertTrue(any(row["status"] == "failed" for row in audit.checks))




class MilitaryProjectionAuditTests(unittest.TestCase):
    def test_v3_explicit_and_legacy_briefs_are_frozen(self):
        from model_trial import NATIVE_BRIEF_V3
        from test_native_observation import MilitaryObservationTests, observe
        old = observe()
        enriched = observe(snapshots=MilitaryObservationTests().supplemental())
        # Compare only field-level historical projections; identity/fingerprint
        # naturally changes when the frozen underlying observation is enriched.
        for version in (NATIVE_BRIEF_V1, NATIVE_BRIEF_V2):
            current = versioned_native_brief(enriched, version)
            self.assertNotIn('combat', current)
            self.assertTrue(all(set(row) == {'id', 'location', 'path'}
                                for row in current['divisions_with_available_orders']))
        v3 = versioned_native_brief(enriched, NATIVE_BRIEF_V3)
        self.assertEqual(v3['divisions'][1]['combat_status'], 'attacking')
        self.assertTrue(v3['divisions'][0]['battle_ended_since_previous'])
        unknown = versioned_native_brief(old, NATIVE_BRIEF_V3)
        self.assertIsNone(unknown['combat']['active_battles'])
        self.assertFalse(unknown['combat']['combat_observation_available'])
        schedule = native_projection_schedule({'config': {'turn_limit': 12}, 'native_projection_versions': [
            {'from_turn': 1, 'version': NATIVE_BRIEF_V1}, {'from_turn': 6, 'version': NATIVE_BRIEF_V2},
            {'from_turn': 12, 'version': NATIVE_BRIEF_V3}]})
        self.assertEqual(native_projection_version(schedule, 12), NATIVE_BRIEF_V3)

    def test_frozen_inventory_rebuild_handles_legacy_and_new_supplements(self):
        from verify_native_campaign import frozen_divisions
        from test_native_observation import MilitaryObservationTests, snapshot, observe
        old = snapshot()
        self.assertEqual(frozen_divisions('AUS', old), observe()['divisions'])
        new = MilitaryObservationTests().supplemental()
        self.assertEqual(frozen_divisions('AUS', new), observe(snapshots=new)['divisions'])


if __name__ == "__main__":
    unittest.main()
