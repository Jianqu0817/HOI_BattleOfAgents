import copy,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from show_context import native_date_hours as save_game_hours
from show_context import (validate_calendar,select_show_step,war_capture_kwargs,apply_war_stage,
                          deal_show,with_show_events,project_show_event,deal_repair_messages)
from native_pacing import select_step_hours
from scenario_war import ensure_war_milestone

SPEC={'actor':'GER','target':'POL','date':'1939.9.1.1'}

class ShowContextTests(unittest.TestCase):
    def test_legacy_and_six_date_calendar(self):
        cfg={'clock_policy':{'peace_hours':72,'war_hours':24,'critical_hours':12,'chunk_hours':1}}
        self.assertEqual(select_show_step(cfg,1,100,at_war=False),select_step_hours(at_war=False,policy=cfg['clock_policy']))
        cfg.update(turn_limit=6,countries=['GER','ITA'],turn_calendar=['1939.8.17.12','1939.8.20.12','1939.8.23.12','1939.8.26.12','1939.9.1.1','1939.9.1.13'])
        validate_calendar(cfg);now=save_game_hours('1939.8.14.12');sizes=[]
        for i in range(1,7):
            x=select_show_step(cfg,i,now,at_war=i==6);sizes.append(x['step_hours']);now+=x['step_hours']
        self.assertEqual(sizes,[72,72,72,72,133,12]);self.assertEqual(now,save_game_hours('1939.9.1.13'))
        cfg['turn_calendar'][2]=cfg['turn_calendar'][1]
        with self.assertRaises(ValueError):validate_calendar(cfg)

    def test_target_read_does_not_introduce_legacy_save_precondition(self):
        with patch('native_checkpoint.checkpoint_date',side_effect=AssertionError('unexpected save IO')):
            self.assertEqual(war_capture_kwargs({}),{})
        cfg={'native_war_targets':['POL'],'show':{'war_milestone':SPEC}}
        self.assertEqual(war_capture_kwargs(cfg,save_game_hours('1939.8.31.24')),{'war_target_tags':[]})
        self.assertEqual(war_capture_kwargs(cfg,save_game_hours('1939.9.1.1')),{'war_target_tags':['POL']})

    def test_gm_context_is_actual_prior_aggregate_and_calendar_not_fake_news(self):
        from host_evidence import build_host_evidence
        e=build_host_evidence(usage=[{'country':'GER','metadata':{'usage':{'total_tokens':24},'reasoning':'SECRET'}}])
        show={'backstage_gm':True,'host_evidence':e,'war_milestone':SPEC}
        own={'country':'GER','match_id':'fixture','turn_id':1,'date':'1939.8.14.12','date_raw':60791051}
        projected=with_show_events(own,show)
        self.assertNotIn('SECRET',json.dumps(projected))
        self.assertEqual(projected['public_board'][0]['facts']['remaining_game_hours'],421)
        fact=projected['public_board'][1];fact['facts']['sealed_order']='SECRET';fact['facts']['provider_usage']['calls'][0]['private_target']='SECRET'
        self.assertNotIn('SECRET',json.dumps(project_show_event(fact)))
        self.assertEqual(project_show_event(fact)['facts']['provider_usage']['calls'][0]['usage']['total_tokens'],24)

    def test_deal_repair_has_stateless_full_contract(self):
        messages=deal_repair_messages({'country':'GER','message':'x'},ValueError('missing'),{'current':[]},['GER','ITA'])
        payload=json.loads(messages[1]['content']);self.assertIn('terms',payload['deal_schema']);self.assertEqual(payload['participants'],['GER','ITA'])

class FakeGame:
    pid=17;creation_time=19
    def __init__(self,root,allowed=True):self.journal=root;self.war=False;self.allowed=allowed;self.posts=0
    def country_status(self,tag,**kw):return {'state':{'country_index':1 if tag=='GER' else 16,'played_index':1,'paused':True,'date_raw':save_game_hours(SPEC['date'])}}
    def war_status(self,actor,target,**kw):return {'actor_index':1,'recipient_index':10,'date_raw':save_game_hours(SPEC['date']),'at_war':self.war,'shared_war_relation_count':int(self.war)}
    def war_goals(self,actor,**kw):return {'goals':[{'handle':'0x39200001269','actor_index':1,'recipient_index':10,'available':True}]}
    def declare_war(self,actor,target,handle,construct_only=False,**kw):
        if construct_only:return {'constructed_verified':True,'can_execute':self.allowed,'posted':False}
        self.posts+=1;self.war=True;return {'posted':True,'queue_accepted':True}

class ScenarioWarTests(unittest.TestCase):
    def test_preset_is_legally_built_observed_and_never_reposted(self):
        with tempfile.TemporaryDirectory()as d:
            root=Path(d);game=FakeGame(root)
            with patch('scenario_war.NativeGame',return_value=game):
                self.assertIsNone(ensure_war_milestone(game,SPEC,['GER','ITA'],root,save_game_hours(SPEC['date'])-1))
                x=ensure_war_milestone(game,SPEC,['GER','ITA'],root,save_game_hours(SPEC['date']))
                y=ensure_war_milestone(game,SPEC,['GER','ITA'],root,save_game_hours(SPEC['date']))
            self.assertEqual(game.posts,1);self.assertEqual(x,y);self.assertEqual(x['source'],'user_authorized_director_preset');self.assertTrue(x['after']['at_war'])
    def test_can_execute_refusal_does_not_post(self):
        with tempfile.TemporaryDirectory()as d:
            game=FakeGame(Path(d),allowed=False)
            with patch('scenario_war.NativeGame',return_value=game),self.assertRaisesRegex(RuntimeError,'engine rejected'):
                ensure_war_milestone(game,SPEC,['GER','ITA'],d,save_game_hours(SPEC['date']))
            self.assertEqual(game.posts,0)

if __name__=='__main__':unittest.main()
