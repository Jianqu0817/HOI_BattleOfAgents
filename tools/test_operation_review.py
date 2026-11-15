"""Offline operation-window, isolated tactical calls and exact-cache recovery."""
import copy
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from m0_probe import write_json
from model_trial import call_country, decide, own_history, NATIVE_BRIEF_V4
from native_campaign import operation_review, apply_operation_review
from performance import post_seal
from showrunner import settings
from campaign import remember_commitments
from test_showrunner import CONFIG, intent
from test_native_observation import observe
from verify_native_campaign import audit_players
from episode import collect_episode


class Checks:
    def __init__(self): self.rows = {}
    def add(self, label, value, **kwargs): self.rows[label] = value
    def read(self, path, label): return json.loads(path.read_text(encoding='utf-8'))


class OperationReviewTests(unittest.TestCase):
    def test_window_and_verified_major_events(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); show = {'operation_window_hours': 72}
            self.assertIsNone(operation_review(root, 1, 100, [], {}))
            first = operation_review(root, 1, 100, [], show)
            self.assertEqual(first['review_mode'], 'strategic')
            write_json(root/'trials/turn_001/review_selection.json', first)
            for date, mode in ((124, 'tactical'), (171, 'tactical'), (172, 'strategic')):
                self.assertEqual(operation_review(root, 2, date, [], show)['review_mode'], mode)
            for event, mode in (({'kind':'province_control_changed'}, 'tactical'),
                                ({'kind':'war_started'}, 'strategic')):
                event.update(id='verified', source={'kind':'native_world_diff'})
                self.assertEqual(operation_review(root, 2, 124, [event], show)['review_mode'], mode)
            self.assertEqual(operation_review(root, 2, 124, [{'id':'claim','kind':'war_started'}], show)['review_mode'], 'tactical')
            with self.assertRaises(ValueError): operation_review(root, 1, 100, [], {'operation_window_hours':True})

    def test_tactical_empty_sidecars_keep_commitment_ledger_and_own_history(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder); trial=root/'trials/turn_002'
            promise={'id':'1-public-0-0','country':'AUS','to':'ITA','visibility':'public','text':'协同推进','due_turn':4,'condition':'','status':'unverified','source_trial':'turn_001'}
            old=observe('AUS'); old['turn_id']=2
            prior={'turn_id':1,'private_decision':{'country':'AUS'},'commitments':[promise]}
            old['recent_history']=[prior]
            decision={**{key:old[key] for key in ('match_id','turn_id','country','date','observation_id')},'actions':[],'reason':'继续'}
            for file,value in [('observations/AUS.json',old),('private_decisions/AUS.json',decision),
                               ('public_diplomacy.json',[]),('commitments.json',{'entries':[]}),
                               ('decision_result.json',{'show':{'review_mode':'tactical'}})]:
                write_json(trial/file,value)
            turn={'requests':{'AUS':decision},'turn_id':2,'match_id':old['match_id'],
                  'final_save':{'parsed_date':'test'},'actions':[]}
            history=own_history(trial,turn,'AUS')
            self.assertEqual(history[-1]['commitments'],[promise])
            write_json(root/'diplomacy/AUS.json',[promise])
            remember_commitments({'countries':['AUS']},trial,root)
            self.assertEqual(json.loads((root/'diplomacy/AUS.json').read_text(encoding='utf-8')),[promise])
            self.assertEqual(history[-1]['public_diplomacy'],[])

    def test_briefing_flag_is_boolean_and_strategic_prompts_unchanged(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            observed = observe('AUS')
            write_json(root/'observations/AUS.json',observed)
            with self.assertRaisesRegex(ValueError,'tactical_briefings must be boolean'):
                decide(root,CONFIG,['AUS'],show_config={'tactical_briefings':'true'})
            prompts=[]
            def recorded(directory,label,config,messages,*args):
                prompts.append(messages)
                return {'response':{'country':'AUS','message':'公开发言'}}
            with patch('model_trial.recorded_complete',side_effect=recorded):
                for switch in (None,False,True):
                    show=settings({'review_mode':'strategic','strict_public_context':True,
                        'native_projection_version':NATIVE_BRIEF_V4},['AUS','ITA'])
                    if switch is not None: show['tactical_briefings']=switch
                    call_country(root,CONFIG,observed,'diplomacy',[],tags=['AUS','ITA'],
                                 show_config=show,intent=intent('AUS'))
            self.assertEqual(prompts[0],prompts[1])
            self.assertEqual(prompts[0],prompts[2])

    def test_opt_in_briefings_synchronous_private_recoverable_and_in_history(self):
        tags = ['AUS', 'ITA']
        # Fail at each paid boundary; successful calls must be recovered exactly.
        for failure_phase in ('diplomacy', 'decision', 'referee'):
            with self.subTest(failure_phase=failure_phase), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                calls, failed = [], []
                show = settings({'operation_window_hours':72, 'review_mode':'tactical',
                    'tactical_briefings':True, 'strict_public_context':True, 'performance':True,
                    'operation_anchor_turn':1, 'table_host':True,
                    'operation_anchors':{tag:{'turn_id':1,'intent':intent(tag),
                        'decision':{'country':tag,'reason':'既定推进','actions':[]}} for tag in tags},
                    'native_projection_version':NATIVE_BRIEF_V4}, tags)
                observed = {tag:observe(tag, history=[{'turn_id':0, 'private_decision':{'country':tag},
                        'public_diplomacy':[{'country':'ITA','message':'此前请求掩护','round':1}]}]) for tag in tags}
                for tag, obs in observed.items():
                    write_json(root/'observations'/f'{tag}.json',obs)

                def complete(config, messages):
                    start = datetime.now(timezone.utc).isoformat()
                    payload = json.loads(messages[1]['content'])
                    if 'countries' in payload:
                        phase, tag = 'referee', None
                        value = {'reviews':[{'country':row['country'], 'request_sha256':row['request_sha256'],
                            'approved':True, 'reason':'合法', 'concerns':[]} for row in payload['countries']]}
                    else:
                        tag = payload['own_observation']['identity']['country']
                        for other in set(tags)-{tag}:
                            self.assertNotIn('SECRET_PLAN_'+other, json.dumps(payload))
                            self.assertNotIn('SECRET_CONCEALMENT_'+other, json.dumps(payload))
                        if '记录一份简短私密决策摘要' in payload['task']:
                            phase, value = 'intent', intent(tag)
                            self.assertEqual(payload['public_diplomacy'], [])
                        elif '一轮同步公开作战通报' in payload['task']:
                            phase = 'diplomacy'
                            self.assertEqual(payload['public_diplomacy'], [])
                            self.assertEqual(payload['player_private_context']['country'],tag)
                            self.assertEqual(payload['player_private_context']['own_intent'],intent(tag))
                            self.assertEqual(payload['public_history'][0]['public_diplomacy'][0]['message'],'此前请求掩护')
                            self.assertNotIn('own_operation_plan',payload)
                            self.assertEqual({row[0] for row in calls if row[1]=='intent'},set(tags))
                            value = {'country':tag,'message':'保持推进，请盟友掩护', 'commitments':[
                                {'text':'保持推进','to':tags[1-tags.index(tag)],'due_turn':1,'condition':''}]}
                        else:
                            phase = 'decision'
                            self.assertEqual({row['country'] for row in payload['public_diplomacy']},set(tags))
                            self.assertEqual(len(payload['public_diplomacy']),2)
                            self.assertTrue(all(row['round']==1 for row in payload['public_diplomacy']))
                            self.assertIn('自主决定是否调整',payload['task'])
                            value = {**payload['own_observation']['identity'],'actions':[], 'reason':'据盟友通报调整部署判断'}
                    calls.append((tag,phase,payload))
                    if phase==failure_phase and not failed:
                        failed.append(True)
                        raise RuntimeError('test interrupted '+phase)
                    return value, {'requested_model':config['model'],'returned_model':config['model'],
                        'response_id':str(len(calls)),'usage':{'prompt_tokens':1,'completion_tokens':1,'total_tokens':2},
                        'elapsed_seconds':0.1,'finish_reason':'stop','started_at':start,
                        'ended_at':datetime.now(timezone.utc).isoformat()}

                with patch('model_trial.complete',side_effect=complete):
                    with self.assertRaisesRegex(RuntimeError,'test interrupted'):
                        decide(root,CONFIG,tags,communication_rounds=2,private_diplomacy=True,show_config=show)
                    cached = {path.name:json.loads(path.read_text(encoding='utf-8'))
                              for path in (root/'model_calls').glob('*.json')}
                    decide(root,CONFIG,tags,resume=True,communication_rounds=2,private_diplomacy=True,show_config=show)
                self.assertEqual(len(calls),8)  # Seven successes, only the failed call repeated.
                for name,record in cached.items():
                    self.assertEqual(json.loads((root/'model_calls'/name).read_text(encoding='utf-8')),record)
                result = json.loads((root/'decision_result.json').read_text(encoding='utf-8'))
                self.assertEqual(result['communication_rounds'],1)
                self.assertTrue(result['show']['tactical_briefings'])
                public = json.loads((root/'public_diplomacy.json').read_text(encoding='utf-8'))
                self.assertEqual(len(public),2)
                self.assertTrue(all(row['visibility']=='public' and row['id'] for row in public))
                self.assertEqual(len(json.loads((root/'commitments.json').read_text(encoding='utf-8'))['entries']),2)
                for file in ('private_messages.json','table_host.json'):
                    self.assertEqual(json.loads((root/file).read_text(encoding='utf-8')),[])
                with patch('performance.recorded_complete',side_effect=AssertionError('paid performance call')):
                    post_seal(root,observed,CONFIG,show,{'enabled':True},phase='audience')
                show['referee_model']=CONFIG
                config={'countries':tags,'communication_rounds':2,'show':show,'model':CONFIG,'performance':{'enabled':True}}
                audit=Checks()
                with patch('verify_native_campaign.audit_model',side_effect=lambda a,r,*args:(r['metadata']['started_at'],r['metadata']['ended_at'])):
                    audit_players(audit,root,config,observed,result,'turn',projection_version=NATIVE_BRIEF_V4)
                self.assertEqual([key for key,value in audit.rows.items() if value is False],[])
                # The audit must reject a decision made before all briefings finished.
                late_path=root/'model_calls/diplomacy_ITA.json'
                late=json.loads(late_path.read_text(encoding='utf-8'))
                late['metadata']['ended_at']='9999-01-01T00:00:00+00:00'
                write_json(late_path,late)
                bad=Checks()
                with patch('verify_native_campaign.audit_model',side_effect=lambda a,r,*args:(r['metadata']['started_at'],r['metadata']['ended_at'])):
                    audit_players(bad,root,config,observed,result,'turn',projection_version=NATIVE_BRIEF_V4)
                self.assertFalse(bad.rows['turn:briefings_precede_all_decisions'])
                # Completed tactical speech becomes next turn's ordinary public history.
                requests={tag:json.loads((root/'private_decisions'/f'{tag}.json').read_text(encoding='utf-8')) for tag in tags}
                turn={'requests':requests,'turn_id':1,'match_id':observed[tags[0]]['match_id'],
                      'final_save':{'parsed_date':'next date'},'actions':[]}
                for tag in tags:
                    self.assertEqual(own_history(root,turn,tag)[-1]['public_diplomacy'],public)
                turn.update(countries=tags,status='completed_deterministic_turn')
                write_json(root/'turn/result.json',turn)
                exported = collect_episode(root,root/'turn')
                speech = [row for row in exported['events'] if row['kind']=='public']
                self.assertEqual([row['text'] for row in speech],[row['message'] for row in public])
                self.assertTrue(all(row['visibility']=='public' for row in speech))

    def test_tactical_cache_recovery_privacy_audit_and_no_performance_calls(self):
        tags = ['AUS', 'ITA']; calls = []; fail = [True]
        show = settings({'operation_window_hours':72, 'review_mode':'tactical', 'operation_anchor_turn':1,
                         'operation_anchors':{tag:{'turn_id':1,'intent':intent(tag),'decision':{'country':tag,'reason':'协商后前进','actions':[]}} for tag in tags}, 'table_host':True,
                         'native_projection_version':NATIVE_BRIEF_V4}, tags)
        def complete(config, messages):
            payload = json.loads(messages[1]['content']); calls.append(payload)
            if 'countries' in payload:
                if fail[0]:
                    fail[0] = False
                    raise RuntimeError('interrupted referee')
                value = {'reviews':[{'country':row['country'], 'request_sha256':row['request_sha256'],
                                    'approved':True, 'reason':'合法', 'concerns':[]} for row in payload['countries']]}
            else:
                tag = payload['own_observation']['identity']['country']
                for other in set(tags)-{tag}: self.assertNotIn('SECRET_PLAN_'+other, json.dumps(payload))
                self.assertEqual(payload['own_operation_plan']['plan'], 'SECRET_PLAN_'+tag)
                self.assertEqual(payload['own_operation_plan']['sealed_decision']['reason'], '协商后前进')
                self.assertEqual(payload['own_operation_plan']['source_turn'],1)
                if '记录一份简短私密决策摘要' in payload['task']: value = intent(tag)
                else: value = {**payload['own_observation']['identity'], 'actions':[], 'reason':'保持有效作战'}
            return value, {'requested_model':config['model'], 'returned_model':config['model'], 'response_id':str(len(calls)),
                           'usage':{'prompt_tokens':1,'completion_tokens':1,'total_tokens':2}, 'elapsed_seconds':0.1, 'finish_reason':'stop'}
        with tempfile.TemporaryDirectory() as folder, patch('model_trial.complete', side_effect=complete):
            root=Path(folder); observed={tag:observe(tag) for tag in tags}
            for tag in tags: write_json(root/'observations'/f'{tag}.json',observed[tag])
            with self.assertRaisesRegex(RuntimeError,'interrupted referee'):
                decide(root,CONFIG,tags,communication_rounds=2,private_diplomacy=True,show_config=show)
            self.assertEqual(len(calls),5)
            decide(root,CONFIG,tags,resume=True,communication_rounds=2,private_diplomacy=True,show_config=show)
            self.assertEqual(len(calls),6)  # Only failed referee; all four player calls reuse exact records.
            result=json.loads((root/'decision_result.json').read_text(encoding='utf-8'))
            self.assertEqual(result['status'],'approved')
            self.assertEqual(result['communication_rounds'],0)
            self.assertEqual(json.loads((root/'commitments.json').read_text())['entries'],[])
            for file in ('public_diplomacy.json','private_messages.json','table_host.json'):
                self.assertEqual(json.loads((root/file).read_text()),[])
            with patch('performance.recorded_complete', side_effect=AssertionError('paid performance call')):
                perf=post_seal(root,observed,CONFIG,show,{'enabled':True},phase='audience')
                self.assertEqual(perf['host'],[]); self.assertEqual(perf['interviews'],[])
            audit=Checks()
            config={'countries':tags,'communication_rounds':2,'show':show,'model':CONFIG,
                    'performance':{'enabled':True}}
            config['show']['referee_model']=CONFIG
            with patch('verify_native_campaign.audit_model', return_value=(None,None)):
                audit_players(audit,root,config,observed,result,'turn',projection_version=NATIVE_BRIEF_V4)
            failed=[key for key,value in audit.rows.items() if value is False]
            self.assertEqual(failed,[])
            # Tactical auditing still rejects missing decision records, not a global missing-check exemption.
            (root/'model_calls/decision_ITA.json').unlink()
            audit=Checks()
            with patch('verify_native_campaign.audit_model', return_value=(None,None)):
                audit_players(audit,root,config,observed,result,'turn',projection_version=NATIVE_BRIEF_V4)
            self.assertFalse(audit.rows['turn:required_model_calls'])


if __name__ == '__main__': unittest.main()
