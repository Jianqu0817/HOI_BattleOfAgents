"""Native integration must preserve cached chat and sealed decision approvals."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

from model_trial import call_country, compact_native_context, digest, fit_player_prompt, validate_trial_request, native_brief
from native_campaign import verify_decisions, require_no_pending_choice, run_campaign, military_report, adapt_result
from model_trial import NATIVE_BRIEF_V1, NATIVE_BRIEF_V2, NATIVE_BRIEF_V3, NATIVE_BRIEF_V4, native_projection_schedule, native_projection_version, versioned_native_brief
from native_observation import IDENTITY
from showrunner import player_prompt_limits, settings
from test_native_observation import observe, snapshot, active_order_snapshot, STATE, MAP
from test_showrunner import CONFIG


class NativeCampaignTests(unittest.TestCase):
    def test_group_compatibility_does_not_call_partial_arrival_completed(self):
        own = observe()
        action = {'id':'group','type':'army.redeploy','args':{'target':11,'expected_date':100,
                   'units':[{'unit_id':7,'source':10,'expected_path':[]},{'unit_id':8,'source':10,'expected_path':[]}]}}
        request = {**{k:own[k] for k in IDENTITY},'actions':[action],'reason':'群组调防'}
        native = {'step_hours':1,'save':{'basename':'synthetic','file_verified':False}}
        after = {'snapshots':{'AUS':{'date':'1936.5.24.5'}},'observations':{'AUS':own}}
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'requests').mkdir()
            (root/'requests/AUS.json').write_text(json.dumps(request),encoding='utf-8')
            for second, expected in ((10,'ordered'),(11,'full')):
                state={'units':[{'unit_id':7,'province':11,'path':[]},{'unit_id':8,'province':second,'path':[11] if second==10 else []}]}
                fact={'event':'action_effect','country':'AUS','action':{'id':'group'},'effect_verified':True,'observed':state,'utc':'test'}
                (root/'audience_facts.jsonl').write_text(json.dumps(fact)+'\n',encoding='utf-8')
                result=adapt_result(native,root,root,{'AUS':own},after)
                self.assertEqual(result['actions'][0]['effect_status'],expected)
                self.assertEqual(result['requests']['AUS'],request)

    def test_campaign_wires_verified_opening_save_and_only_offers_valid_review_default(self):
        from native_pacing import select_step_hours
        for critical in (False, True):
            with self.subTest(critical=critical), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                show = {'action_limit': 1, 'default_war_review_hours': 24}
                if critical:
                    show['full_stop_candidates'] = True
                config = {'execution_backend': 'native', 'turn_limit': 1, 'countries': ['AUS', 'ITA'],
                          'model': {}, 'communication_rounds': 2, 'show': show,
                          'clock_policy': {'war_hours': 72, 'critical_hours': 12},
                          'initial_military_save': 'explicit_verified_start.hoi4'}
                baseline = {'snapshots': {tag: active_order_snapshot(tag) for tag in config['countries']},
                            'state': STATE, 'manifest': {'date_raw': 100}}
                selection = select_step_hours(at_war=True, policy=config['clock_policy'],
                                              public_events=[{'critical': True}] if critical else [])
                with patch('native_campaign.ROOT', root), patch('native_campaign.load_config', return_value=config), \
                        patch('native_campaign.NativeGame', return_value=SimpleNamespace(creation_time=7)), \
                        patch('native_campaign.load_model_environment'), patch('native_campaign.key_envs', return_value=[]), \
                        patch('native_campaign.static_context', return_value=MAP), \
                        patch('native_campaign.capture', return_value=baseline) as captured, \
                        patch('native_campaign.turn_show_config', return_value=dict(show)), \
                        patch('native_campaign.select_show_step', return_value=selection), \
                        patch('native_campaign.decide', side_effect=RuntimeError('offline decision boundary')):
                    with self.assertRaisesRegex(RuntimeError, 'offline decision boundary'):
                        run_campaign('new', 'unused', 1, 'unused')
                self.assertEqual(captured.call_args.kwargs['matching_save_path'], config['initial_military_save'])
                own = json.loads((root / 'runs/campaigns/new/trials/turn_001/observations/AUS.json').read_text(encoding='utf-8'))
                self.assertEqual(len(own['action_options']['division.stop']), 31 if critical else 2)
                if critical:
                    self.assertNotIn('review_default_hours', own)
                else:
                    self.assertEqual(own['review_default_hours'], 72)

    def test_military_report_preserves_raw_values_and_unknown_outcomes(self):
        unit = {'id': 1098, 'location': 611, 'path': [778], 'battle_ids': [3436], 'organisation': 12.4848}
        report = military_report({'ITA': {'date': '1939.11.15.14', 'army': {'military_availability': 'available',
                    'active_battles': [{'battle_id': 3436, 'province_id': 778}]}, 'divisions': [unit, {'id': 4}]}})
        self.assertEqual(report['visibility'], 'audience_only')
        self.assertEqual(report['countries']['ITA']['units_in_or_just_out_of_battle'], [unit])
        self.assertEqual(report['countries']['ITA']['active_battles'][0]['province_id'], 778)
        self.assertIsNone(military_report({'GER': {}})['countries']['GER']['active_battles'])
    def test_new_campaign_declares_v4_before_any_native_connection(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            config = {"execution_backend": "native", "turn_limit": 12}
            with patch("native_campaign.ROOT", root), patch("native_campaign.load_config", return_value=config), \
                    patch("native_campaign.NativeGame", side_effect=RuntimeError("offline connection boundary")) as game:
                with self.assertRaisesRegex(RuntimeError, "offline connection boundary"):
                    run_campaign("new", "unused.json", 1, "unused")
            manifest = json.loads((root / "runs/campaigns/new/manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["native_projection_versions"], [{"from_turn": 1, "version": NATIVE_BRIEF_V4}])
            game.assert_called_once()

    def test_v3_task_distinguishes_real_battle_and_defaults_full_review_budget(self):
        observed = observe()
        observed.update(review_options_hours=[24, 48, 72], review_default_hours=72)
        from native_observation import _digest
        observed['observation_id'] = _digest({key: value for key, value in observed.items() if key != 'observation_id'})
        response = {**{key: observed[key] for key in IDENTITY}, 'actions': [], 'reason': '继续有效进攻，72小时复议'}
        for version, expected in ((NATIVE_BRIEF_V2, '省略按24小时'), (NATIVE_BRIEF_V3, '省略按72小时'), (NATIVE_BRIEF_V4, '省略按72小时')):
            show = {**settings({}, ['AUS', 'GER', 'FRA']), 'native_projection_version': version,
                    'move_candidate_limit': 24}
            with tempfile.TemporaryDirectory() as folder, patch('model_trial.complete', return_value=(response, {'requested_model': CONFIG['model']})):
                root = Path(folder)
                call_country(root, CONFIG, observed, 'decision', [], tags=['AUS', 'GER', 'FRA'], show_config=show)
                task = json.loads(json.loads((root / 'model_calls/decision_AUS.json').read_text(encoding='utf-8'))['messages'][1]['content'])['task']
            self.assertIn(expected, task)
            self.assertEqual('位置未变不代表没有作战' in task, version in (NATIVE_BRIEF_V3, NATIVE_BRIEF_V4))
            self.assertEqual('没有新目的可以按兵不动' in task, version == NATIVE_BRIEF_V2)
            self.assertEqual('不得改写成5.3%' in task, version == NATIVE_BRIEF_V4)

    def test_v4_exposes_force_meaning_and_capabilities_without_rewriting_v3(self):
        observed = observe()
        observed['naval_air']['force_context'] = {'country': 'AUS', 'air_wings': [{'id': 3, 'name': '本国联队'}], 'task_forces': []}
        observed['army']['native_order_capabilities'] = {'operation': 'native_army_v1', 'ready': True, 'division_stop': True}
        v4 = versioned_native_brief(observed, NATIVE_BRIEF_V4)
        self.assertEqual(v4['naval_air']['air_wings'][0]['name'], '本国联队')
        self.assertTrue(v4['army_order_capabilities']['division_stop'])
        self.assertNotIn('暂不能撤销', v4['division_notice'])
        v3 = versioned_native_brief(observed, NATIVE_BRIEF_V3)
        self.assertNotIn('naval_air', v3)
        self.assertNotIn('army_order_capabilities', v3)

    def test_v4_player_can_use_own_knowledge_in_public_without_revealing_it_to_host(self):
        from model_trial import native_public_self_context
        from verify_native_campaign import audit_public_prompt
        from verify_campaign import Audit
        observed = observe()
        intent = {'country': 'AUS', 'goal': 'OWN_PLAN_CANARY', 'plan': '保留预备队', 'concealment': '', 'predictions': []}
        show = settings({'strict_public_context': True, 'public_self_knowledge': True,
                         'native_projection_version': NATIVE_BRIEF_V4}, ['AUS', 'GER', 'FRA'])
        with tempfile.TemporaryDirectory() as folder, patch('model_trial.complete', return_value=(
                {'country': 'AUS', 'message': '我方愿意支援，先明确方向。'}, {'requested_model': CONFIG['model']})):
            root = Path(folder)
            call_country(root, CONFIG, observed, 'diplomacy', [], tags=['AUS', 'GER', 'FRA'], show_config=show, intent=intent)
            messages = json.loads((root / 'model_calls/diplomacy_AUS.json').read_text(encoding='utf-8'))['messages']
            payload = json.loads(messages[1]['content'])
            self.assertEqual(payload['player_private_context']['own_intent']['goal'], 'OWN_PLAN_CANARY')
            public_payload = json.loads(__import__('story_channels').public_context(messages, observed)[1]['content'])
            self.assertNotIn('player_private_context', public_payload)
            self.assertNotIn('OWN_PLAN_CANARY', json.dumps(public_payload))
            audit = Audit(root)
            audit_public_prompt(audit, messages, observed, 'player', self_context=native_public_self_context(observed, intent))
            self.assertFalse(any(row['status'] == 'failed' for row in audit.checks))
        with self.assertRaisesRegex(ValueError, 'another player'):
            native_public_self_context(observed, {**intent, 'country': 'GER'})

    def test_v4_keeps_guarded_replacement_target_context(self):
        own = observe()
        own['action_options']['division.replace'] = [{'id': 'guarded', 'type': 'division.replace',
            'args': {'unit_id': 7, 'source': 10, 'target': 11, 'expected_path': [], 'expected_date': 100}}]
        own['army']['move_context'] = [{'action_id': 'guarded', 'purpose': '友方战略增援'}]
        self.assertEqual(versioned_native_brief(own, NATIVE_BRIEF_V4)['move_context'], own['army']['move_context'])
        self.assertNotIn('move_context', versioned_native_brief(own, NATIVE_BRIEF_V3))

    def test_raw_supply_percent_is_flagged_without_rewriting_decision(self):
        from model_trial import factual_notes
        own = observe()
        request = {'actions': [], 'reason': '补给约5.3%，维持原命令。'}
        self.assertEqual(factual_notes(request, own), [])
        own['army']['metric_units'] = 'save-native raw values, not percentages'
        self.assertTrue(factual_notes(request, own))
        self.assertEqual(request['reason'], '补给约5.3%，维持原命令。')

    def test_legacy_cached_call_reuses_v1_until_explicit_projection_cutover(self):
        legacy = {"config": {"turn_limit": 12}}
        schedule = native_projection_schedule(legacy)
        self.assertEqual(native_projection_version(schedule, 12), NATIVE_BRIEF_V1)
        show = settings({}, ["AUS", "GER", "FRA"])
        observed = observe()
        response = {**{key: observed[key] for key in IDENTITY}, "actions": [], "reason": "Keep orders"}
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with patch("model_trial.complete", return_value=(response, {"requested_model": CONFIG["model"]})):
                call_country(root, CONFIG, observed, "decision", [], tags=["AUS", "GER", "FRA"], show_config=show)
            path = root / "model_calls/decision_AUS.json"
            original = path.read_bytes()
            stored = json.loads(original)
            self.assertNotIn("divisions", json.loads(stored["messages"][1]["content"])["own_observation"])
            with patch("model_trial.complete") as model:
                self.assertEqual(call_country(root, CONFIG, observed, "decision", [], tags=["AUS", "GER", "FRA"],
                                              show_config=show), response)
                model.assert_not_called()
            self.assertEqual(path.read_bytes(), original)
            # A declared upgrade cannot overwrite an already cached legacy call.
            with patch("model_trial.complete") as model, self.assertRaisesRegex(ValueError, "Saved model call"):
                call_country(root, CONFIG, observed, "decision", [], tags=["AUS", "GER", "FRA"],
                             show_config={**show, "native_projection_version": NATIVE_BRIEF_V2})
            model.assert_not_called()
            self.assertEqual(path.read_bytes(), original)
            legacy["native_projection_versions"] = [{"from_turn": 1, "version": NATIVE_BRIEF_V1},
                                                     {"from_turn": 6, "version": NATIVE_BRIEF_V2}]
            version = native_projection_version(native_projection_schedule(legacy), 6)
            with patch("model_trial.complete", return_value=(response, {"requested_model": CONFIG["model"]})):
                call_country(root / "new_turn", CONFIG, observed, "decision", [], tags=["AUS", "GER", "FRA"],
                             show_config={**show, "native_projection_version": version})
            new = json.loads((root / "new_turn/model_calls/decision_AUS.json").read_text(encoding="utf-8"))
            self.assertEqual(json.loads(new["messages"][1]["content"])["own_observation"]["divisions"], observed["divisions"])

    def test_complete_own_divisions_include_moving_units_outside_new_menu(self):
        data = snapshot()
        data["foreign_divisions"] = {"country": "FRA", "units": [{"unit_id": 999, "province": 12, "path": [10]}]}
        observed = observe(snapshots=data, state=STATE, map_context=MAP)
        observed["divisions"][0]["audit_only"] = "not a current division fact"
        brief = native_brief(observed)
        expected = [{"id": 7, "location": 10, "path": []}, {"id": 8, "location": 10, "path": [11]}]
        self.assertEqual(brief["divisions"], expected)
        self.assertEqual([row["id"] for row in brief["divisions_with_available_orders"]], [7])
        self.assertNotIn(8, [row["args"]["unit_id"] for row in brief["action_options"]["division.move"]])
        self.assertNotIn(999, [row["id"] for row in brief["divisions"]])
        self.assertIn("可下令菜单不是完整军队", brief["division_notice"])
        compact = compact_native_context({"own_observation": brief})
        self.assertEqual(compact["own_observation"]["divisions"], expected)
        self.assertEqual(observed["divisions"][1]["path"], [11])

    def test_actionable_front_context_reaches_native_brief_and_survives_compaction(self):
        state = copy.deepcopy(STATE)
        state["public_wars"] = [{"first": "AUS", "second": "ITA"}]
        observed = observe(snapshots=snapshot(), state=state, map_context=MAP, move_limit=24)
        expected = copy.deepcopy(observed["army"]["move_context"])
        observed["army"]["audit_only"] = {"raw_private_state": "not for the player"}
        observed["army"]["move_context"].append({"action_id": "not-an-available-choice"})
        brief = native_brief(observed)
        self.assertEqual(brief["move_context"], expected)
        self.assertNotIn("audit_only", brief)
        self.assertNotIn("army", brief)
        self.assertEqual({row["action_id"] for row in brief["move_context"]},
                         {row["id"] for row in brief["action_options"]["division.move"]})
        compact = compact_native_context({"own_observation": brief})
        self.assertEqual(compact["own_observation"]["move_context"], expected)
        self.assertNotIn("move_context", native_brief(observe()))

    def test_match_id_typo_requires_same_model_confirmation_without_changing_orders(self):
        observed = observe()
        raw = {key: observed[key] for key in IDENTITY}
        raw.update(match_id='mistyped-match', actions=[], reason='原决定不变')
        confirmed = {**raw, 'match_id': observed['match_id']}
        metadata = {'requested_model': CONFIG['model']}
        with tempfile.TemporaryDirectory() as folder, patch('model_trial.complete', side_effect=[(raw, metadata), (confirmed, metadata)]) as model:
            result = call_country(Path(folder), CONFIG, observed, 'decision', [], tags=['AUS', 'GER', 'FRA'])
            self.assertEqual(result, confirmed)
            self.assertEqual(model.call_count, 2)
            stored = json.loads((Path(folder) / 'model_calls/decision_AUS.json').read_text('utf8'))
            self.assertEqual(stored['response'], raw)
            self.assertEqual(stored['match_identity_repair'], 'decision_AUS_match_identity_repair1')
        changed = {**confirmed, 'reason': '擅改理由'}
        with tempfile.TemporaryDirectory() as folder, patch('model_trial.complete', side_effect=[(raw, metadata), (changed, metadata)]):
            with self.assertRaisesRegex(ValueError, 'Match identity repair changed'):
                call_country(Path(folder), CONFIG, observed, 'decision', [], tags=['AUS', 'GER', 'FRA'])

    def test_observation_id_copy_error_requires_confirmation_and_preserves_the_decision(self):
        from model_trial import observation_id_copy_error
        observed = observe()
        raw = {key: observed[key] for key in IDENTITY}
        raw.update(observation_id=observed['observation_id'] + 'a', actions=[], reason='原决定不变')
        confirmed = {**raw, 'observation_id': observed['observation_id']}
        metadata = {'requested_model': CONFIG['model']}
        self.assertTrue(observation_id_copy_error(raw, observed))
        for bad in ({**raw, 'observation_id': '0' * 64}, {**raw, 'date': '1900.1.1.1'},
                    {**raw, 'observation_id': '0' * 65}):
            self.assertFalse(observation_id_copy_error(bad, observed))
        with tempfile.TemporaryDirectory() as folder, patch('model_trial.complete', side_effect=[(raw, metadata), ({'confirmed': True}, metadata)]) as model:
            result = call_country(Path(folder), CONFIG, observed, 'decision', [], tags=['AUS', 'GER', 'FRA'])
            self.assertEqual(result, confirmed)
            self.assertEqual(model.call_count, 2)
            stored = json.loads((Path(folder)/'model_calls/decision_AUS.json').read_text('utf-8'))
            self.assertEqual(stored['response'], raw)
            self.assertEqual(stored['observation_id_confirmation'], 'decision_AUS_observation_id_confirm1')
        with tempfile.TemporaryDirectory() as folder, patch('model_trial.complete', side_effect=[(raw, metadata), ({'confirmed': True, 'reason': 'changed'}, metadata)]):
            with self.assertRaisesRegex(ValueError, 'did not confirm'):
                call_country(Path(folder), CONFIG, observed, 'decision', [], tags=['AUS', 'GER', 'FRA'])
    def test_native_identity_linewraps_are_removed_only_when_observation_matches(self):
        observed = observe()
        identity = {key: observed[key] for key in IDENTITY}
        identity['date'] = identity['date'][:2] + '\n' + identity['date'][2:]
        identity['observation_id'] = identity['observation_id'][:3] + '\n' + identity['observation_id'][3:]
        raw = {'identity': identity, 'actions': [], 'reason': '保持现有命令'}
        metadata = {'requested_model': CONFIG['model']}
        with tempfile.TemporaryDirectory() as folder, patch('model_trial.complete', return_value=(raw, metadata)) as model:
            result = call_country(Path(folder), CONFIG, observed, 'decision', [], tags=['AUS', 'GER', 'FRA'])
            self.assertEqual(result['date'], observed['date'])
            self.assertEqual(result['observation_id'], observed['observation_id'])
            self.assertEqual(result['actions'], raw['actions'])
            self.assertEqual(model.call_count, 1)
            stored = json.loads((Path(folder) / 'model_calls/decision_AUS.json').read_text('utf8'))
            self.assertEqual(stored['response'], raw)
            self.assertEqual(set(stored['identity_whitespace_projection']['fields']), {'date', 'observation_id'})
        stale = copy.deepcopy(raw)
        stale['identity']['date'] = '1900.1.1.1\n'
        with tempfile.TemporaryDirectory() as folder, patch('model_trial.complete', return_value=(stale, metadata)):
            with self.assertRaisesRegex(ValueError, 'Request does not match observation: date'):
                call_country(Path(folder), CONFIG, observed, 'decision', [], tags=['AUS', 'GER', 'FRA'])

    def test_missing_reply_author_uses_bound_call_identity_without_resampling(self):
        raw = {"replies": [{"to": "GER", "message": "原话保留。"}]}
        private = {"sent": None, "received": [{"country": "GER", "to": "AUS", "message": "来信"}]}
        metadata = {"requested_model": CONFIG["model"]}
        show = settings({"strict_public_context": True}, ["AUS", "GER", "FRA"])
        with tempfile.TemporaryDirectory() as folder, patch("model_trial.complete", return_value=(raw, metadata)) as model:
            args = (Path(folder), CONFIG, observe(), "reply", [], private)
            first = call_country(*args, tags=["AUS", "GER", "FRA"], show_config=show)
            second = call_country(*args, tags=["AUS", "GER", "FRA"], show_config=show)
            self.assertEqual(first, {"country": "AUS", **raw})
            self.assertEqual(first, second)
            self.assertEqual(model.call_count, 1)
            stored = json.loads((Path(folder) / "model_calls/reply_AUS.json").read_text("utf8"))
            self.assertEqual(stored["response"], raw)
            from verify_native_campaign import Audit, audit_annotation
            audit = Audit(Path(folder))
            audit_annotation(audit, stored, {}, "reply")
            self.assertTrue(all(row["status"] == "passed" for row in audit.checks), audit.checks)
            stored["identity_projection"]["country"] = "FRA"
            audit_annotation(audit, stored, {}, "tampered")
            self.assertTrue(any(row["status"] == "failed" for row in audit.checks))

    def test_explicit_wrong_reply_author_is_not_rebound(self):
        show = settings({"strict_public_context": True}, ["AUS", "GER", "FRA"])
        with tempfile.TemporaryDirectory() as folder, patch("model_trial.complete", return_value=({"country": "FRA", "replies": []}, {"requested_model": CONFIG["model"]})):
            with self.assertRaisesRegex(ValueError, "Invalid reply identity"):
                call_country(Path(folder), CONFIG, observe(), "reply", [], {"received": []},
                             tags=["AUS", "GER", "FRA"], show_config=show)

    def test_model_budget_starts_trimming_before_rejecting_required_input(self):
        show = {"player_prompt_bytes": 5000, "player_prompt_limits": {"qwen": {"trim_bytes": 600, "max_bytes": 1500}}}
        payload = {"own_observation": {"own_memory": {"records": [{"turn_id": 1, "text": "旧" * 60}]}},
                   "own_private_diplomacy": "信" * 250}
        messages = [{"role": "user", "content": "规则"}, {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}]
        self.assertEqual(fit_player_prompt(copy.deepcopy(messages), *player_prompt_limits(show, "another")), messages)
        fitted = fit_player_prompt(copy.deepcopy(messages), *player_prompt_limits(show, "qwen"))
        body = json.loads(fitted[1]["content"])
        self.assertEqual(body["own_observation"]["own_memory"]["records"], [])
        self.assertEqual(body["own_private_diplomacy"], payload["own_private_diplomacy"])
        self.assertGreater(len(fitted[1]["content"].encode("utf-8")), 600)
        payload["own_private_diplomacy"] *= 3
        messages[1]["content"] = json.dumps(payload, ensure_ascii=False)
        with self.assertRaisesRegex(ValueError, "exceeds 1500"):
            fit_player_prompt(messages, *player_prompt_limits(show, "qwen"))

    def test_tight_budget_keeps_current_orders_mail_and_commitments(self):
        memory = {"records": [{"turn_id": 1, "private_letters": ["旧信" * 900]}],
                  "retained_turn_count": 1, "retained_letter_count": 1}
        payload = {"own_observation": {"identity": {"country": "AUS"}, "action_options": ["合法动作"], "own_memory": memory},
                   "own_private_diplomacy": ["必须答复的私信"], "own_commitment_memory": ["明天到期"]}
        messages = [{"role": "system", "content": "规则"},
                    {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}]
        result = json.loads(fit_player_prompt(messages, 500)[1]["content"])
        self.assertEqual(result["own_observation"]["own_memory"]["retained_letter_count"], 0)
        self.assertEqual(result["own_observation"]["action_options"], ["合法动作"])
        self.assertEqual(result["own_private_diplomacy"], payload["own_private_diplomacy"])
        self.assertEqual(result["own_commitment_memory"], payload["own_commitment_memory"])
        with self.assertRaisesRegex(ValueError, "exceeds"):
            fit_player_prompt(messages, 20)

    def test_known_unresolved_event_stops_before_paid_planning(self):
        require_no_pending_choice({"pending_events": {"availability": "partial", "pending": None}})
        require_no_pending_choice({"pending_events": {"availability": "partial", "pending": []}})
        with self.assertRaisesRegex(RuntimeError, "before model calls"):
            require_no_pending_choice({"pending_events": {"availability": "partial", "pending": [{"country": "AUS"}]}})

    def test_context_compaction_keeps_speech_conditions_and_current_action_menu(self):
        promise = {'country':'AUS','to':'GER','text':'逐字承诺','due_turn':3,'condition':'条件','visibility':'private','status':'unverified','source':{'file':'large/provenance/path'}}
        speech = {'country':'GER','to':'AUS','message':'完整原话不截断','commitments':[promise]}
        menu = {'division.move': [{'id':'candidate','type':'division.move','args':{'unit_id':1,'source':10,'target':11}}]}
        payload = {'own_observation':{'action_options':menu,'recent_private_history':[
            {'own_decision':{'country':'AUS','actions':[],'reason':'理由','observation_id':'oldhash'},
             'public_diplomacy':[speech],'own_private_diplomacy':{'received':[speech]},
             'execution':[{'dispatch':{'province':10,'path':[11],'division':'RAW_POINTER'}}]}]},
            'own_commitment_memory':[promise,copy.deepcopy(promise)]}
        compact = compact_native_context(copy.deepcopy(payload))
        self.assertEqual(compact['own_observation']['action_options'], menu)
        self.assertEqual(compact['own_observation']['recent_private_history'][0]['own_private_diplomacy']['received'][0]['message'], speech['message'])
        self.assertEqual(compact['own_commitment_memory'][0]['condition'], promise['condition'])
        self.assertEqual(compact['own_commitment_memory'][0]['due_turn'], 3)
        self.assertEqual(len(compact['own_commitment_memory']), 1)
        self.assertNotIn('RAW_POINTER', json.dumps(compact))
        self.assertNotIn('large/provenance', json.dumps(compact))

    def test_normalization_retains_raw_chat_and_avoids_paid_resampling(self):
        raw = {"country": "AUS", "message": "PUBLIC_POSITION", "actions": [], "commitments_note": None,
               "round": 2, "due_turn": 4, "private_annotation": "NOT_FOR_OTHER_PLAYERS"}
        metadata = {"requested_model": CONFIG["model"], "returned_model": CONFIG["model"]}
        with tempfile.TemporaryDirectory() as folder, patch("model_trial.complete", return_value=(raw, metadata)) as model:
            show = settings({"step_hours": 360}, ["AUS", "GER", "FRA"])
            args = (Path(folder), CONFIG, observe(), "diplomacy", [])
            first = call_country(*args, tags=["AUS", "GER", "FRA"], show_config=show)
            second = call_country(*args, tags=["AUS", "GER", "FRA"], show_config=show)
            self.assertEqual(model.call_count, 1)
            self.assertEqual(first, second)
            self.assertEqual(first, {"country": "AUS", "message": "PUBLIC_POSITION"})
            stored = json.loads((Path(folder) / "model_calls/diplomacy_AUS.json").read_text(encoding="utf-8"))
            self.assertEqual(stored["response"], raw)
            self.assertEqual(stored["normalized_response"], first)

    def test_chat_actions_are_projected_with_a_receipt_and_the_message_still_flows(self):
        raw = {"country": "AUS", "message": "position", "actions": [{"type": "division.move"}]}
        metadata = {"requested_model": CONFIG["model"]}
        with tempfile.TemporaryDirectory() as folder, patch("model_trial.complete", return_value=(raw, metadata)):
            value = call_country(Path(folder), CONFIG, observe(), "diplomacy", [],
                                 tags=["AUS", "GER", "FRA"], show_config=settings({}, ["AUS", "GER", "FRA"]))
            self.assertEqual(value, {"country": "AUS", "message": "position"})
            stored = json.loads((Path(folder) / "model_calls/diplomacy_AUS.json").read_text(encoding="utf-8"))
        self.assertEqual(stored["response"], raw)
        self.assertEqual(stored["chat_actions_projection"],
                         {"method": "chat_is_not_execution_envelope.v1", "rejected_actions": raw["actions"]})
        self.assertEqual(stored["normalizations"], ["actions"])
        self.assertEqual(stored["normalized_response"], value)

    def test_decision_shaped_private_payload_becomes_a_recorded_noop_message(self):
        raw = {"country": "AUS", "actions": [], "reason": "维持现状"}
        metadata = {"requested_model": CONFIG["model"]}
        show = settings({}, ["AUS", "GER", "FRA"])
        show["strict_public_context"] = True
        with tempfile.TemporaryDirectory() as folder, patch("model_trial.complete", return_value=(raw, metadata)):
            value = call_country(Path(folder), CONFIG, observe(), "private", [],
                                 tags=["AUS", "GER", "FRA"], show_config=show)
            self.assertEqual(value, {"country": "AUS", "to": None, "message": ""})
            stored = json.loads((Path(folder) / "model_calls/private_AUS.json").read_text(encoding="utf-8"))
        self.assertEqual(stored["response"], raw)
        self.assertEqual(stored["speech_projection"]["method"], "noop_message.v1")
        self.assertEqual(stored["speech_projection"]["raw"], raw)
        self.assertEqual(stored["normalized_response"], value)

    def test_annotation_repair_is_cached_and_never_changes_the_spoken_message(self):
        raw = {"country": "AUS", "message": "我方不援奥", "commitments": [
            {"text": "法方不援奥", "to": "GER", "due_turn": 2, "condition": "对等"}]}
        fixed = copy.deepcopy(raw); fixed['commitments'][0]['text'] = '我方不援奥'
        metadata = {"requested_model": CONFIG['model']}
        with tempfile.TemporaryDirectory() as folder, patch('model_trial.complete', side_effect=[(raw, metadata), (fixed, metadata)]) as model:
            args = (Path(folder), CONFIG, observe(), 'diplomacy', [])
            kwargs = {'tags': ['AUS', 'GER', 'FRA'], 'show_config': settings({}, ['AUS', 'GER', 'FRA'])}
            self.assertEqual(call_country(*args, **kwargs)['message'], raw['message'])
            self.assertEqual(call_country(*args, **kwargs)['commitments'], fixed['commitments'])
            self.assertEqual(model.call_count, 2)
        changed = copy.deepcopy(fixed); changed['message'] = 'NEW_UNAUTHORIZED_SPEECH'
        with tempfile.TemporaryDirectory() as folder, patch('model_trial.complete', side_effect=[(raw, metadata), (changed, metadata)]):
            with self.assertRaisesRegex(ValueError, 'changed speech'):
                call_country(Path(folder), CONFIG, observe(), 'diplomacy', [], **kwargs)

    def test_count_repair_only_selects_original_commitments(self):
        raw = {'country': 'AUS', 'message': '承诺0，承诺1，承诺2，承诺3',
               'commitments': [{'text': f'承诺{i}', 'to': 'GER', 'due_turn': 2, 'condition': '对等'} for i in range(4)]}
        fixed = copy.deepcopy(raw); fixed['commitments'] = fixed['commitments'][:3]
        metadata = {'requested_model': CONFIG['model']}
        with tempfile.TemporaryDirectory() as folder, patch('model_trial.complete', side_effect=[(raw, metadata), (fixed, metadata)]):
            result = call_country(Path(folder), CONFIG, observe(), 'diplomacy', [], tags=['AUS', 'GER', 'FRA'], show_config=settings({}, ['AUS', 'GER', 'FRA']))
            self.assertEqual(result['message'], raw['message'])
            self.assertEqual(result['commitments'], raw['commitments'][:3])

    def test_native_decision_uses_exact_candidate_and_excludes_unactionable_units(self):
        observed = observe()
        action = copy.deepcopy(observed["action_options"]["air.mission"][0])
        request = {**{key: observed[key] for key in IDENTITY}, "actions": [action], "reason": "本国计划"}
        self.assertEqual(validate_trial_request(request, observed), [action])
        request["actions"][0]["args"]["wing_id"] = 999
        with self.assertRaises(ValueError): validate_trial_request(request, observed)
        brief = native_brief(observed)
        self.assertEqual(brief["division_count"], 2)
        self.assertEqual(brief["divisions_with_available_orders"], [])

    def test_referee_hash_binds_the_exact_executed_sealed_decision(self):
        observed = {"AUS": observe()}
        request = {**{key: observed["AUS"][key] for key in IDENTITY}, "actions": [], "reason": "保持"}
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name in ("requests", "private_decisions"):
                (root / name).mkdir()
                (root / name / "AUS.json").write_text(json.dumps(request), encoding="utf-8")
            result = {"status": "approved", "referee": {"reviews": [{"country": "AUS", "approved": True, "request_sha256": digest(request)}]}}
            (root / "decision_result.json").write_text(json.dumps(result), encoding="utf-8")
            self.assertEqual(verify_decisions(root, observed)["AUS"], request)
            request["reason"] = "CHANGED_AFTER_REVIEW"
            (root / "requests/AUS.json").write_text(json.dumps(request), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "changed after"):
                verify_decisions(root, observed)


if __name__ == "__main__":
    unittest.main()
