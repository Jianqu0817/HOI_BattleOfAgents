"""Offline tests for the auditable resume-time provider/model switch."""
import json
import copy
from datetime import datetime, timezone
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import campaign
from campaign import (apply_model_switch, build_switch_record, effective_resumed_config,
                      model_slot_fingerprints, switch_fingerprint_list, validate_switch_spec)
from model_trial import previous_setup_digest, recorded_complete
from showrunner import model_settings
from verify_campaign import Audit
from verify_native_campaign import audit_model_switches, effective_config_at


OLD = {"base_url": "https://api.siliconflow.cn/v1", "model": "deepseek-ai/DeepSeek-V4.1-Flash",
       "api_key_env": "IRON_SILICONFLOW_API_KEY", "enable_thinking": False, "temperature": 0.3,
       "max_tokens": 1800, "timeout_seconds": 90}
SPEC = {"base_url": "https://kuaipao.ai/v1", "model": "deepseek-v4.1-flash-1017-特价",
        "api_key_env": "IRON_KUAIPAO_API_KEY", "timeout_seconds": 120}


def show_config():
    return {"countries": ["GER", "FRA", "ITA", "AUS", "SWI"], "model": dict(OLD),
            "commentary_model": dict(OLD), "model_commentary": True,
            "show": {"referee_model": dict(OLD), "models": {}}}


class SwitchSpecTests(unittest.TestCase):
    def test_officials_budget_preserves_all_player_models(self):
        config = show_config()
        config["show"]["models"] = {tag: {**OLD, "request_parameters": {"max_tokens": 4096}} for tag in config["countries"]}
        before = model_slot_fingerprints(config)
        applied = apply_model_switch(config, {"target": "officials", "base_url": OLD["base_url"], "model": OLD["model"],
                                            "request_parameters": {"thinking_budget": 1024}})
        after = model_slot_fingerprints(applied)
        self.assertEqual(before["player_models"], after["player_models"])
        self.assertEqual(after["referee_model"]["request_parameters"], {"thinking_budget": 1024})
        self.assertEqual(applied["model"]["request_parameters"], {"thinking_budget": 1024})

    def test_country_budget_switch_preserves_other_players_and_judges(self):
        config = show_config()
        before = model_slot_fingerprints(config)
        spec = {"country": "SWI", "base_url": OLD["base_url"], "model": OLD["model"],
                "request_parameters": {"reasoning_effort": "xhigh", "max_tokens": 8192}}
        applied = apply_model_switch(config, spec)
        after = model_slot_fingerprints(applied)
        for tag in config["countries"]:
            if tag != "SWI":
                self.assertEqual(before["player_models"][tag], after["player_models"][tag])
        self.assertEqual(before["referee_model"], after["referee_model"])
        self.assertEqual(before["commentary_model"], after["commentary_model"])
        self.assertEqual(after["player_models"]["SWI"]["request_parameters"]["max_tokens"], 8192)
        self.assertEqual(config["show"]["models"], {})
        with self.assertRaises(ValueError):
            apply_model_switch(config, {**spec, "country": "USA"})

    def test_targeted_switches_chain_without_resetting_previous_country(self):
        from native_campaign import apply_campaign_switch
        manifest = {"config": show_config(), "turns": [{"index": 3, "status": "deciding"}]}
        first = {**SPEC, "country": "SWI", "request_parameters": {"max_tokens": 8192}}
        second = {**SPEC, "country": "FRA", "request_parameters": {"max_tokens": 6000}}
        apply_campaign_switch(manifest, first, reason="budget", source="test")
        config, record = apply_campaign_switch(manifest, second, reason="other budget", source="test")
        self.assertEqual(config["show"]["models"]["SWI"]["request_parameters"]["max_tokens"], 8192)
        self.assertEqual(config["show"]["models"]["FRA"]["request_parameters"]["max_tokens"], 6000)
        self.assertEqual(record["from"], manifest["model_switches"][0]["to"])

    def test_apply_switch_replaces_every_slot_without_touching_the_frozen_config(self):
        config = show_config()
        applied = apply_model_switch(config, SPEC)
        for slot in (applied["model"], applied["commentary_model"], applied["show"]["referee_model"]):
            self.assertEqual(slot["base_url"], SPEC["base_url"])
            self.assertEqual(slot["model"], SPEC["model"])
            self.assertEqual(slot["api_key_env"], SPEC["api_key_env"])
            self.assertEqual(slot["timeout_seconds"], 120)
        for slot in (applied["model"], applied["commentary_model"], applied["show"]["referee_model"]):
            self.assertEqual(slot["temperature"], 0.3)
            self.assertEqual(slot["max_tokens"], 1800)
        self.assertEqual(config["model"]["base_url"], OLD["base_url"])
        self.assertEqual(config["show"]["referee_model"]["model"], OLD["model"])

    def test_spec_validation_rejects_unknown_fields_and_missing_identity(self):
        with self.assertRaises(ValueError):
            validate_switch_spec({})
        with self.assertRaises(ValueError):
            validate_switch_spec({"base_url": "https://kuaipao.ai/v1", "model": "x", "messages": []})
        with self.assertRaises(ValueError):
            validate_switch_spec({"model": "only-model"})
        self.assertEqual(validate_switch_spec(dict(SPEC)), SPEC)

    def test_fingerprint_lists_cover_player_referee_and_commentary_slots(self):
        config = show_config()
        applied = apply_model_switch(config, SPEC)
        old_list, new_list = switch_fingerprint_list(model_slot_fingerprints(config)), switch_fingerprint_list(model_slot_fingerprints(applied))
        self.assertEqual(len(old_list), len(config["countries"]) + 2)
        self.assertEqual(len(new_list), len(old_list))
        self.assertNotIn(switch_identity_of(model_settings(config["model"])), new_list)
        self.assertIn(switch_identity_of(model_settings(applied["model"])), new_list)
        self.assertNotEqual(old_list, new_list)

    def test_switch_record_requires_a_real_provider_change(self):
        with self.assertRaises(ValueError):
            build_switch_record(show_config(), {"timeout_seconds": 300}, reason="r", source="s")
        record = build_switch_record(show_config(), SPEC, reason="balance", source="resume")
        self.assertEqual(record["schema"], "iron.model-switch.v1")
        self.assertEqual(record["reason"], "balance")
        self.assertEqual(switch_fingerprint_list(record["from"]), switch_fingerprint_list(model_slot_fingerprints(show_config())))
        self.assertEqual(switch_fingerprint_list(record["to"]), switch_fingerprint_list(model_slot_fingerprints(apply_model_switch(show_config(), SPEC))))

    def test_effective_resumed_config_folds_recorded_switches(self):
        manifest = {"config": show_config(), "turns": [], "model_switches": [
            build_switch_record(show_config(), SPEC, reason="balance", source="resume")]}
        applied = effective_resumed_config(manifest)
        self.assertEqual(applied["model"]["base_url"], SPEC["base_url"])
        self.assertEqual(effective_resumed_config({"config": show_config(), "turns": []})["model"]["base_url"], OLD["base_url"])

    def test_re_resuming_with_a_recorded_spec_reuses_the_ledger_entry(self):
        from native_campaign import apply_campaign_switch
        manifest = {"config": show_config(), "turns": [{"index": 5, "status": "deciding"}], "model_switches": []}
        config, first = apply_campaign_switch(manifest, dict(SPEC), reason="balance", source="resume")
        self.assertEqual(len(manifest["model_switches"]), 1)
        self.assertEqual(first["first_affected_turn"], 5)
        budget = {"reasoning_effort": "low", "max_tokens": 4000}
        config2, second = apply_campaign_switch(manifest, dict(SPEC, request_parameters=budget),
                                                reason="budget", source="resume")
        self.assertEqual(len(manifest["model_switches"]), 2)
        self.assertEqual(second["first_affected_turn"], 5)
        self.assertEqual(config2["model"]["request_parameters"], budget)
        again_config, again = apply_campaign_switch(manifest, dict(SPEC, request_parameters=budget),
                                                    reason="budget", source="resume")
        self.assertEqual(len(manifest["model_switches"]), 2)
        self.assertIs(again, second)
        self.assertEqual(again_config["model"]["request_parameters"], budget)
        self.assertEqual(config["model"]["base_url"], SPEC["base_url"])
        self.assertNotIn("request_parameters", config["model"])


def switch_identity_of(fingerprint):
    from campaign import switch_identity
    return switch_identity(fingerprint)


class CachedCallReuseTests(unittest.TestCase):
    MESSAGES = [{"role": "system", "content": "sys"}, {"role": "user", "content": "prompt"}]

    def test_wrapped_failed_reply_is_recovered_only_for_the_same_input_and_model(self):
        archived = self.directory / "failed_model_calls" / "intent_ITA.original.json"
        archived.parent.mkdir()
        raw = '{"country":"I\nTA","go\nal":"守\n约"}'
        archived.write_text(json.dumps({"phase": "intent", "country": "ITA", "messages": self.MESSAGES,
            "request_config": model_settings(self.new_model), "raw_content": raw,
            "metadata": {"finish_reason": "stop", "ended_at": "2026-11-09T00:00:00+00:00",
                         "response_id": "original"}}), encoding="utf-8")
        with mock.patch("model_trial.complete", side_effect=AssertionError("network")):
            with self.assertRaisesRegex(AssertionError, "network"):
                recorded_complete(self.directory, "intent_ITA", self.old_model, self.MESSAGES, "intent", "ITA")
            record = recorded_complete(self.directory, "intent_ITA", self.new_model, self.MESSAGES, "intent", "ITA")
        self.assertEqual(record["response"], {"country": "ITA", "goal": "守约"})
        self.assertEqual(record["metadata"]["response_id"], "original")
        self.assertEqual(record["metadata"]["content_normalization"]["raw_content"], raw)

    def setUp(self):
        self.directory = Path(tempfile.mkdtemp())
        (self.directory / "model_calls").mkdir()
        self.old_model, self.new_model = dict(OLD), {**OLD, **SPEC}
        self.record = {"phase": "intent", "country": "GER", "messages": self.MESSAGES,
                       "response": {"country": "GER", "goal": "hold the line"},
                       "metadata": {"requested_model": OLD["model"], "usage": {"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7}},
                       "request_config": model_settings(self.old_model)}
        (self.directory / "model_calls" / "intent_GER.json").write_text(json.dumps(self.record), encoding="utf-8")
        self.switch = build_switch_record(show_config(), SPEC, reason="balance", source="resume")

    def write_switch(self, value=None):
        if value is not None or value is None and self.switch is not None:
            payload = self.switch if value is None else value
            (self.directory / "model_switch.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    def test_cached_record_is_reused_across_a_recorded_switch_without_a_network_call(self):
        self.write_switch()
        with mock.patch("model_trial.complete", side_effect=AssertionError("network call attempted")):
            record = recorded_complete(self.directory, "intent_GER", self.new_model, self.MESSAGES)
        self.assertEqual(record["response"], {"country": "GER", "goal": "hold the line"})
        self.assertEqual(record["request_config"], model_settings(self.old_model))

    def test_reuse_is_refused_without_a_switch_file_or_with_a_foreign_fingerprint(self):
        with self.assertRaises(ValueError):
            recorded_complete(self.directory, "intent_GER", self.new_model, self.MESSAGES)
        forged = build_switch_record(apply_model_switch(show_config(), {"base_url": "https://elsewhere.example/v1", "model": "third"}), SPEC, reason="r", source="s")
        self.write_switch(forged)
        with self.assertRaises(ValueError):
            recorded_complete(self.directory, "intent_GER", self.new_model, self.MESSAGES)

    def test_prompt_mismatch_is_still_refused_under_a_switch(self):
        self.write_switch()
        with self.assertRaises(ValueError):
            recorded_complete(self.directory, "intent_GER", self.new_model, [{"role": "user", "content": "different"}])

    def test_a_switch_that_changes_nothing_cannot_bridge_two_different_live_models(self):
        with self.assertRaises(ValueError):
            build_switch_record(show_config(), {"max_tokens": 900}, reason="r", source="s")

    def test_request_parameters_count_as_identity_but_plain_limits_do_not(self):
        budget = build_switch_record(show_config(), dict(SPEC, request_parameters={"reasoning_effort": "low", "max_tokens": 4000}),
                                     reason="reasoning budget", source="resume")
        self.assertEqual(budget["schema"], "iron.model-switch.v1")
        self.assertNotEqual(budget["from_fingerprints"], budget["to_fingerprints"])
        with self.assertRaises(ValueError):
            build_switch_record(show_config(), {"max_tokens": 4000}, reason="r", source="s")


class DecideResumeTests(unittest.TestCase):
    def test_partial_intent_resume_changes_only_future_cast_and_model(self):
        from native_campaign import decision_model_switch
        from model_trial import call_country, decide, NATIVE_BRIEF_V4
        from m0_probe import write_json
        from showrunner import settings, public_cast, country_model
        from test_showrunner import intent
        from test_native_observation import observe
        from verify_native_campaign import audit_players
        from performance import post_seal
        tags=['GER','ITA']
        old={'countries':tags,'turn_limit':2,'communication_rounds':2,'model':dict(OLD),
             'performance':{'enabled':True,'interviews_per_turn':0},
             'show':settings({'strict_public_context':True,'native_projection_version':NATIVE_BRIEF_V4,
                 'referee_model':dict(OLD),'table_host':True,'public_cast':[
                    {'country':'GER','role':'player','name':'Author GPT','character_model':'GPT','execution_model':OLD['model']},
                    {'country':'ITA','role':'player','name':'Author Claude','character_model':'Claude','execution_model':OLD['model']},
                    {'country':None,'role':'host','name':'Author Host','character_model':'GLM','execution_model':OLD['model']}]},tags)}
        spec={**SPEC,'country':'ITA'}
        seen=[]
        should_fail=[True]
        private_timeout=[True]
        timeouts=[]
        def complete(config,messages):
            start=datetime.now(timezone.utc).isoformat()
            payload=json.loads(messages[1]['content'])
            if payload.get('visibility')=='public':
                tag,phase=None,'public_host'
                value={'commentary':[]}
            elif 'countries' in payload:
                tag,phase=None,'referee'
                value={'reviews':[{'country':row['country'],'request_sha256':row['request_sha256'],
                    'approved':True,'reason':'legal','concerns':[]} for row in payload['countries']]}
            else:
                tag=payload['own_observation']['identity']['country']
                task=payload['task']
                if '记录一份简短私密决策摘要' in task:
                    phase='intent'
                    value=intent(tag)
                elif '提交密封决定' in task:
                    phase='decision'
                    value={**payload['own_observation']['identity'],'actions':[],'reason':'保持计划'}
                elif '可主动私下联系' in task:
                    phase='private'
                    value={'country':tag,'to':None,'message':'','commitments':[]}
                else:
                    phase='diplomacy'
                    value={'country':tag,'message':'公开通报','commitments':[]}
                seen.append((tag,phase,config['model'],payload['public_cast']))
                timeouts.append((tag,phase,config['timeout_seconds']))
                if tag=='GER' and phase=='private' and private_timeout[0]:
                    private_timeout[0]=False
                    raise RuntimeError('GPT socket timeout')
                if tag=='ITA' and phase=='intent' and should_fail[0]:
                    should_fail[0]=False
                    raise RuntimeError('provider 429')
            return value,{'requested_model':config['model'],'returned_model':config['model'],
                'response_id':str(len(seen))+phase,'usage':{'prompt_tokens':1,'completion_tokens':1,'total_tokens':2},
                'elapsed_seconds':0.1,'started_at':start,'ended_at':datetime.now(timezone.utc).isoformat()}
        with tempfile.TemporaryDirectory() as folder, mock.patch('model_trial.complete',side_effect=complete):
            root=Path(folder)
            observed={tag:observe(tag) for tag in tags}
            for tag,obs in observed.items(): write_json(root/'observations'/f'{tag}.json',obs)
            with self.assertRaisesRegex(RuntimeError,'provider 429'):
                decide(root,old['model'],tags,communication_rounds=2,private_diplomacy=True,show_config=old['show'])
            cache=root/'model_calls/intent_GER.json'
            original_bytes=cache.read_bytes()
            record=build_switch_record(old,spec,reason='429 fallback',source='test')
            record.update(first_affected_turn=1,applied_at=datetime.now(timezone.utc).isoformat())
            manifest={'config':old,'model_switches':[record]}
            switch=decision_model_switch(manifest,1)
            self.assertNotIn('public_cast_transition',record)  # Legacy ledger remains untouched.
            new=apply_model_switch(old,spec)
            # Cast updates are derived; authored identities/rules may not change on resume.
            for mutate in ('rules','persona','cast'):
                changed=copy.deepcopy(new['show'])
                if mutate=='rules': changed['common_rules']='different rules'
                elif mutate=='persona': changed['profiles']={'GER':{'persona':'different persona'}}
                else: changed['public_cast'][0]['name']='different authored actor'
                with self.assertRaisesRegex(ValueError,'Cannot change rules|Public cast does not match'):
                    decide(root,new['model'],tags,resume=True,communication_rounds=2,private_diplomacy=True,
                           show_config=changed,model_switch=switch)
                self.assertEqual(cache.read_bytes(),original_bytes)
            with self.assertRaisesRegex(RuntimeError,'GPT socket timeout'):
                decide(root,new['model'],tags,resume=True,communication_rounds=2,private_diplomacy=True,
                       show_config=new['show'],model_switch=switch)
            successful={path.name:path.read_bytes() for path in (root/'model_calls').glob('*.json')}
            self.assertIn('private_ITA.json',successful)
            timeout_spec={'country':'GER','base_url':OLD['base_url'],'model':OLD['model'],'timeout_seconds':240}
            second=build_switch_record(new,timeout_spec,reason='GPT socket timeout',source='test')
            second.update(first_affected_turn=1,applied_at=datetime.now(timezone.utc).isoformat())
            manifest['model_switches'].append(second)
            chained=decision_model_switch(manifest,1)
            self.assertEqual(len(chained['history']),2)
            forged=copy.deepcopy(manifest)
            forged['model_switches'][0]['from']['player_models']['GER']['model']='unrecorded provider'
            with self.assertRaisesRegex(ValueError,'history does not match'):
                decision_model_switch(forged,1)
            new=apply_model_switch(new,timeout_spec)
            altered=copy.deepcopy(new['show']);altered['common_rules']='different rules'
            with self.assertRaisesRegex(ValueError,'Cannot change rules'):
                decide(root,new['model'],tags,resume=True,communication_rounds=2,private_diplomacy=True,
                       show_config=altered,model_switch=chained)
            decide(root,new['model'],tags,resume=True,communication_rounds=2,private_diplomacy=True,
                   show_config=new['show'],model_switch=chained)
            self.assertEqual(cache.read_bytes(),original_bytes)
            for name,original in successful.items():
                self.assertEqual((root/'model_calls'/name).read_bytes(),original)
            self.assertEqual([timeout for tag,phase,timeout in timeouts if tag=='GER' and phase=='private'],[90,240])
            # Keeping only the latest switch cannot authorize the earlier Haiku cast.
            switch_path=root/'model_switch.json'
            saved_switch=switch_path.read_bytes()
            truncated=json.loads(saved_switch);truncated['history']=truncated['history'][-1:]
            write_json(switch_path,truncated)
            with self.assertRaisesRegex(ValueError,'Saved model call does not match'):
                call_country(root,country_model(new['model'],new['show'],'GER'),observed['GER'],
                             'intent',[],tags=tags,show_config=new['show'])
            switch_path.write_bytes(saved_switch)
            post_seal(root,observed,new['model'],new['show'],new['performance'])
            result=json.loads((root/'decision_result.json').read_text(encoding='utf-8'))
            self.assertEqual(result['status'],'approved')
            self.assertEqual(sum(tag=='GER' and phase=='intent' for tag,phase,_,_ in seen),1)
            later=[row for row in seen if not (row[1]=='intent' and row[2]==OLD['model'])]
            self.assertTrue(later)
            for tag,phase,model,cast in later:
                self.assertEqual(cast,public_cast(new['show']))
                if tag=='ITA': self.assertEqual(model,SPEC['model'])
                else: self.assertEqual(model,OLD['model'])
            cached=json.loads(original_bytes)
            self.assertEqual(json.loads(cached['messages'][1]['content'])['public_cast'],public_cast(old['show']))
            self.assertEqual(cached['request_config']['model'],OLD['model'])
            audit=Audit(root)
            steps=audit_model_switches(audit,manifest)
            with mock.patch('verify_native_campaign.audit_model',side_effect=lambda a,r,*args:(r['metadata']['started_at'],r['metadata']['ended_at'])):
                audit_players(audit,root,old,observed,result,'turn',steps,projection_version=NATIVE_BRIEF_V4)
            self.assertEqual([row for row in audit.checks if row['status']=='failed'],[])
            # Strict-public speech also verifies its actual, time-specific cast.
            path=root/'model_calls/diplomacy_ITA.json'
            modified=json.loads(path.read_text(encoding='utf-8'))
            payload=json.loads(modified['messages'][1]['content'])
            payload['public_cast']=public_cast(old['show'])
            modified['messages'][1]['content']=json.dumps(payload,ensure_ascii=False)
            write_json(path,modified)
            bad=Audit(root)
            with mock.patch('verify_native_campaign.audit_model',side_effect=lambda a,r,*args:(r['metadata']['started_at'],r['metadata']['ended_at'])):
                audit_players(bad,root,old,observed,result,'turn',steps,projection_version=NATIVE_BRIEF_V4)
            self.assertIn({'check':'turn:authored_public_cast_only:diplomacy_ITA','status':'failed'},bad.checks)

    def test_previous_setup_digest_reconstructs_the_frozen_decision_setup(self):
        from showrunner import country_model, referee_model
        from model_trial import digest
        config = {"countries": ["GER", "FRA"], "model": dict(OLD), "show": {"referee_model": dict(OLD)}}
        setup_old = {"countries": ["GER", "FRA"], "communication_rounds": 2, "private_diplomacy": True,
                     "models": {tag: model_settings(country_model(config["model"], config["show"], tag)) for tag in config["countries"]},
                     "referee_model": model_settings(referee_model(config["model"], config["show"])), "show": {"step_hours": 24}}
        stored = digest(setup_old)
        new_default = {**OLD, **SPEC}
        setup_new = {**setup_old, "models": {tag: model_settings(country_model(new_default, config["show"], tag)) for tag in config["countries"]},
                     "referee_model": model_settings(referee_model(new_default, config["show"]))}
        switch = build_switch_record(config, SPEC, reason="balance", source="resume")
        self.assertEqual(previous_setup_digest(setup_new, switch["from"]), stored)
        self.assertNotEqual(digest(setup_new), stored)

    def test_previous_setup_digest_restores_fallback_referee_and_derived_cast(self):
        from showrunner import country_model, referee_model
        from model_trial import digest
        show_old = {"public_cast": [{"country": "GER", "role": "player", "name": "One",
                                     "character_model": "GPT", "execution_model": OLD["model"]}]}
        setup_old = {"countries": ["GER"], "communication_rounds": 1, "private_diplomacy": False,
                     "models": {tag: model_settings(country_model(dict(OLD), show_old, tag)) for tag in ("GER",)},
                     "referee_model": model_settings(referee_model(dict(OLD), show_old)), "show": show_old}
        stored = digest(setup_old)
        new_default = {**OLD, **SPEC}
        cast_new = [{**show_old["public_cast"][0], "execution_model": SPEC["model"]}]
        show_new = {"public_cast": cast_new}
        setup_new = {**setup_old, "models": {tag: model_settings(country_model(new_default, show_new, tag)) for tag in ("GER",)},
                     "referee_model": model_settings(referee_model(new_default, show_new)), "show": show_new}
        fingerprints = model_slot_fingerprints({"countries": ["GER"], "model": dict(OLD), "show": {"models": {}}})
        self.assertNotIn("referee_model", fingerprints)  # fallback-referee shape carries no referee slot
        transition = {"from": show_old["public_cast"], "to": cast_new}
        rebuilt = previous_setup_digest(setup_new, fingerprints, cast_transition=transition,
                                        referee_from_settings=model_settings(referee_model(dict(OLD), show_old)))
        self.assertEqual(rebuilt, stored)
        with self.assertRaisesRegex(ValueError, "Public cast does not match"):
            previous_setup_digest(setup_new, fingerprints, cast_transition={"from": show_old["public_cast"], "to": [{**cast_new[0], "name": "different authored actor"}]},
                                  referee_from_settings=model_settings(referee_model(dict(OLD), show_old)))


class VerifierLedgerTests(unittest.TestCase):
    def test_valid_ledger_passes_and_timeline_selects_by_started_at(self):
        audit = Audit(Path("."))
        manifest = {"config": show_config(),
                    "model_switches": [dict(build_switch_record(show_config(), SPEC, reason="balance", source="resume"),
                                            first_affected_turn=17, applied_at="2026-11-08T15:00:00+00:00")]}
        steps = audit_model_switches(audit, manifest)
        statuses = {row["check"]: row["status"] for row in audit.checks}
        self.assertEqual(statuses.get("model_switch_ledger"), "passed")
        self.assertEqual(len(steps), 1)
        before = effective_config_at(steps, manifest["config"], "2026-11-08T14:00:00+00:00")
        after = effective_config_at(steps, manifest["config"], "2026-11-08T16:00:00+00:00")
        self.assertEqual(before["model"]["base_url"], OLD["base_url"])
        self.assertEqual(after["model"]["base_url"], SPEC["base_url"])
        self.assertEqual(effective_config_at(steps, manifest["config"], None)["model"]["base_url"], OLD["base_url"])

    def test_a_ledger_that_does_not_match_the_frozen_config_fails_the_audit(self):
        audit = Audit(Path("."))
        config = show_config()
        config["model"] = {**OLD, "model": "tampered-model"}
        manifest = {"config": config, "model_switches": [
            dict(build_switch_record(show_config(), SPEC, reason="r", source="s"),
                 first_affected_turn=17, applied_at="2026-11-08T15:00:00+00:00")]}
        steps = audit_model_switches(audit, manifest)
        statuses = {row["check"]: row["status"] for row in audit.checks}
        self.assertEqual(statuses.get("model_switch_ledger"), "failed")
        self.assertEqual(steps, [])


if __name__ == "__main__":
    unittest.main()
