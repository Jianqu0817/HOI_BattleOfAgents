"""New deployment scene, private prompt routing and mandatory context retention."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from model_trial import call_country, fit_player_prompt, NATIVE_BRIEF_V6
from showrunner import settings
from turn_agenda import build_turn_agenda
from test_native_proposals import proposal_observation
from test_showrunner import CONFIG, intent
from campaign import load_config

class MusterIntegrationTests(unittest.TestCase):
    def test_own_goals_reach_intent_without_other_country_leak(self):
        own = proposal_observation('AUS')[0]
        own['management_native']['research_focus']['state']['ok'] = True
        goals = {tag: [{'id': tag, 'title': marker, 'deadline': '1939.8.20.12',
                        'assignments': [{'division_id': 1, 'target_provinces': [611]}]}]
                 for tag, marker in [('AUS', 'OWN_MUSTER'), ('ITA', 'OTHER_PRIVATE_CANARY')]}
        show = settings({'turn_agenda': True, 'active_player_tools': True,
                         'deployment_objectives': goals, 'native_projection_version': NATIVE_BRIEF_V6}, ['AUS','ITA'])
        show['turn_agendas'] = {'AUS': build_turn_agenda(own, show)}
        with tempfile.TemporaryDirectory() as folder, patch('model_trial.complete', return_value=(intent('AUS'), {})):
            root = Path(folder)
            call_country(root, CONFIG, own, 'intent', [], tags=['AUS','ITA'], show_config=show)
            messages = json.loads((root/'model_calls/intent_AUS.json').read_text('utf-8'))['messages']
        text = json.dumps(messages, ensure_ascii=False)
        self.assertIn('OWN_MUSTER', text)
        self.assertNotIn('OTHER_PRIVATE_CANARY', text)
        self.assertNotIn('本次为接口试验', text)
        payload = json.loads(messages[1]['content'])
        self.assertEqual(payload['own_turn_agenda'], show['turn_agendas']['AUS'])
        self.assertIn('科研动作不能代替部署任务', payload['task'])

    def test_post_clock_progress_is_private_episode_evidence(self):
        from test_episode import EpisodeTests
        from episode import collect_episode
        fixture = EpisodeTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        path = fixture.trial/'deployment_outcomes/GER.json'
        row = {'country':'GER', 'date':'1939.8.17.12', 'source_capture':'frozen/after_001',
               'objectives':[{'country':'GER', 'title':'部署', 'status':'in_transit', 'date':'1939.8.17.12'}]}
        fixture.put(path, row)
        events = collect_episode(fixture.trial, fixture.turn)['events']
        progress = [event for event in events if event['kind'] == 'deployment_progress']
        self.assertEqual(len(progress), 1)
        self.assertEqual(progress[0]['visibility'], 'private')
        self.assertIn('in_transit', progress[0]['text'])
        row['objectives'][0]['country'] = 'ITA'
        fixture.put(path, row)
        with self.assertRaisesRegex(ValueError, 'another country'):
            collect_episode(fixture.trial, fixture.turn)

    def test_prompt_fitting_never_sacrifices_mandatory_goal(self):
        goal = {'deployment_objectives': [{'id':'deployment.must_keep', 'assignments': [1,2,3]}]}
        payload = {'task':'decide', 'own_turn_agenda':goal,
                   'own_observation': {'own_memory': {'records':[{'text':'x'*10000}]}}}
        messages = [{'role':'system','content':'system'}, {'role':'user','content':json.dumps(payload)}]
        result = fit_player_prompt(copy.deepcopy(messages), 700)
        self.assertEqual(json.loads(result[1]['content'])['own_turn_agenda'], goal)
        with self.assertRaisesRegex(ValueError, 'exceeds'):
            fit_player_prompt(copy.deepcopy(messages), 30)

    def test_new_profile_uses_precise_sampling_and_original_profile_stays_unchanged(self):
        old = load_config('configs/campaign.axis-merged.example.json')
        new = load_config('configs/campaign.axis-muster.example.json')
        self.assertNotIn('deployment_objectives', old['show'])
        self.assertNotIn('cooperation_agenda', old['show'])
        self.assertEqual(old['clock_policy']['chunk_hours'], 6)
        self.assertEqual(new['clock_policy']['chunk_hours'], 1)
        self.assertTrue(new['show']['cooperation_agenda'])
        self.assertEqual(new['prepare_players_expected_date'], '1939.8.14.12')
        self.assertEqual(set(new['show']['deployment_objectives']), {'GER','ITA'})
        for goals in new['show']['deployment_objectives'].values():
            self.assertLessEqual(len(goals[0]['assignments']),new['action_limit'])

if __name__ == '__main__': unittest.main()
