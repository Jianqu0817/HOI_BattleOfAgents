"""Versioned meeting prompts: capture final player requests without network/game writes."""
import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from model_trial import call_country, country_messages, NATIVE_BRIEF_V4
from showrunner import (extend_prompt, optional_public_task, player_profile,
                        public_speech_format, settings)
from story_channels import public_context
from test_native_observation import observe
import test_optional_public_speech as optional_tests
from test_priced_deals import priced_offer
from test_showrunner import CONFIG, intent
from test_topic_refusals import refusal


class InterestMeetingTests(unittest.TestCase):
    tags = ['GER', 'ITA']

    def show(self, **extra):
        return settings(dict(meeting_prompt_version='interest_v1', optional_public_speech=True,
                             micro_diplomacy=True, deal_gavel=True, priced_deals=True,
                             topic_refusals=True, strict_public_context=True,
                             public_self_knowledge=True, native_projection_version=NATIVE_BRIEF_V4,
                             common_rules='维持现状时说明它为什么胜过可行替代方案。',
                             profiles={tag: dict(name=tag, persona='PERSONA_' + tag,
                                                experience='EXPERIENCE_' + tag,
                                                scenario_goal='SEALED_ACTION_GOAL_' + tag,
                                                public_goal='PUBLIC_GOAL_' + tag)
                                       for tag in self.tags}, **extra), self.tags)

    def capture(self, value, *, show=None, phase='diplomacy', public=None, round_id=1, observed=None):
        show = show or self.show()
        observed = observed or observe('GER')
        seen = []
        def answer(config, messages):
            seen.append(copy.deepcopy(messages))
            return value, {}
        with TemporaryDirectory() as tmp, patch('model_trial.complete', side_effect=answer):
            result = call_country(Path(tmp), CONFIG, observed, phase, public or [],
                                  tags=self.tags, show_config=show, public_round=round_id,
                                  intent=intent('GER'))
        self.assertEqual(len(seen), 1)
        return result, json.loads(seen[0][1]['content']), seen[0]

    def test_version_validation_and_legacy_defaults(self):
        base = dict(optional_public_speech=True, micro_diplomacy=True, deal_gavel=True)
        old = settings(base, self.tags)
        self.assertNotIn('meeting_prompt_version', old)
        explicit = settings(dict(base, meeting_prompt_version='legacy_v1'), self.tags)
        for n in (1, 2, 3):
            self.assertEqual(optional_public_task('GER', n, old), optional_public_task('GER', n, explicit))
            self.assertIn('offer_id', optional_public_task('GER', n, old))
        for version in ('other', None, 1, {}, []):
            with self.subTest(version=version), self.assertRaisesRegex(ValueError, 'meeting_prompt_version'):
                settings(dict(base, meeting_prompt_version=version), self.tags)
        with self.assertRaisesRegex(ValueError, 'optional_public_speech'):
            settings(dict(meeting_prompt_version='interest_v1'), self.tags)

    def test_first_offer_available_without_previous_trade_or_active_offer(self):
        value = priced_offer()
        value['topic_refusals'] = []
        result, payload, _ = self.capture(value)
        self.assertEqual(result, value)
        self.assertEqual(payload['public_diplomacy'], [])
        self.assertEqual(payload['public_deals']['current'], [])
        self.assertIn('exchange_quantity', payload['public_speech_format'])
        self.assertIn('action=refuse或accept', payload['public_speech_format'])
        self.assertIn('未报价议题拒绝台账', payload['public_speech_format'])
        self.assertNotIn('exchange_quantity', payload['task'])
        self.assertNotIn('例如', payload['task'])

    def test_pass_and_empty_arrays_remain_distinct_from_both_refusals(self):
        passed = dict(country='GER', **{'pass': True})
        result, _, _ = self.capture(passed)
        self.assertEqual(result, passed)
        ordinary = dict(country='GER', message='我调厂转产步枪。', deals=[], topic_refusals=[])
        result, payload, _ = self.capture(ordinary)
        self.assertEqual(result, ordinary)
        self.assertIn('无正式报价或回应时填[]', payload['public_speech_format'])
        self.assertIn('没有明确拒绝/重开时填[]', payload['public_speech_format'])
        with self.assertRaisesRegex(ValueError, 'Invalid public pass'):
            self.capture(dict(passed, deals=[]))
        direction = refusal()
        result, _, _ = self.capture(direction)
        self.assertEqual(result, direction)
        other_offer = priced_offer()
        other_offer.update(country='ITA', round=1, topic_refusals=[])
        other_offer['deals'][0].update(offer_id='ITA-1-air', target='GER')
        decline = dict(country='GER', message='我拒绝这份报价。', topic_refusals=[],
                       deals=[dict(action='refuse', offer_id='ITA-1-air', quote='我拒绝这份报价')])
        result, _, _ = self.capture(decline, public=[other_offer], round_id=2)
        self.assertEqual(result, decline)

    def test_final_player_request_uses_meeting_goal_and_private_boundary(self):
        _, payload, messages = self.capture(dict(country='GER', **{'pass': True}))
        self.assertEqual(payload['own_profile'], dict(name='GER', persona='PERSONA_GER', scenario_goal='PUBLIC_GOAL_GER'))
        self.assertIn('SECRET_PLAN_GER', json.dumps(payload['player_private_context']))
        for secret in ('SEALED_ACTION_GOAL_GER', 'EXPERIENCE_GER', 'SECRET_PLAN_ITA', 'PUBLIC_GOAL_ITA'):
            self.assertNotIn(secret, json.dumps(messages))
        self.assertNotIn('own_private_diplomacy', payload)
        self.assertIn('军令理由留给密封决定', payload['task'])
        self.assertIn('同轮彼此不可见', payload['task'])
        self.assertIn('隐瞒或虚张声势', payload['task'])
        self.assertIn('私信原文不进入公开频道', payload['task'])
        o = observe('GER')
        raw = extend_prompt(country_messages(o, 'diplomacy', []), o, 'diplomacy', self.show(), self.tags,
                            intent('GER'), {'received': [{'country':'ITA', 'message':'PRIVATE_LETTER'}]})
        projected = public_context(raw, o)
        self.assertNotIn('PRIVATE_LETTER', json.dumps(projected))

    def test_private_phases_preserve_complete_old_profile_without_public_goal(self):
        show = self.show()
        expected = {k: v for k, v in show['profiles']['GER'].items() if k != 'public_goal'}
        for phase in ('intent', 'private', 'reply', 'decision'):
            o = observe('GER')
            payload = json.loads(extend_prompt(country_messages(o, phase, []), o, phase,
                                              show, self.tags)[1]['content'])
            self.assertEqual(payload['own_profile'], expected)
            self.assertNotIn('public_speech_format', payload)
        show['profiles']['GER'].pop('public_goal')
        self.assertNotIn('scenario_goal', player_profile(show, 'GER', 'diplomacy'))

    def test_three_invites_and_tactical_progress_only(self):
        show = self.show()
        for number, text in ((1, '局势进展'), (2, '前话已清'), (3, '不用替全桌收尾')):
            _, payload, _ = self.capture(dict(country='GER', **{'pass': True}), round_id=number)
            self.assertIn(text, payload['task'])
            self.assertNotIn('offer_id', payload['task'])
        show.update(review_mode='tactical', tactical_briefings=True,
                    operation_anchors={'GER': dict(turn_id=1, intent=intent('GER'),
                                                  decision=dict(country='GER', reason='守备', actions=[]))})
        ordinary = dict(country='GER', message='我调厂转产步枪。')
        result, payload, _ = self.capture(ordinary, show=show)
        self.assertEqual(result, ordinary)
        self.assertIn('不必附请求，也不必等前线出现重大事件', payload['task'])
        self.assertNotIn('offer_id', payload['public_speech_format'])

    def test_loaded_gm6_keeps_persona_and_experience_loading_without_public_action_policy(self):
        from campaign import load_config
        from active_player import ACTIVE_POLICY
        show = settings(load_config('configs/campaign.axis-gm6.example.json')['show'], self.tags)
        self.assertTrue(show['profiles']['GER']['persona'])
        for phase in ('intent', 'private', 'reply', 'decision'):
            own = player_profile(show, 'GER', phase)
            for key in ('persona', 'experience', 'scenario_goal'):
                self.assertEqual(own.get(key), show['profiles']['GER'].get(key))
        _, payload, _ = self.capture(dict(country='GER', **{'pass': True}), show=show)
        self.assertEqual(payload['own_profile']['scenario_goal'], show['profiles']['GER']['public_goal'])
        self.assertNotIn(ACTIVE_POLICY, payload['task'])
        self.assertIn('军令理由留给密封决定', payload['task'])

    def test_optional_annotations_use_format_reference_and_keep_original_contracts(self):
        show = self.show(audience_asides=True, performance=True, game_time_commitments=True)
        speech = dict(country='GER', message='我下回合答复。', deals=[], topic_refusals=[],
                      commitments=[dict(text='我下回合答复', to='ITA', due_turn=2, condition='')],
                      audience_asides=['先看看她怎么开价。'], public_asides=[])
        result, payload, _ = self.capture(speech, show=show)
        self.assertEqual(result['commitments'], speech['commitments'])
        self.assertNotIn('audience_asides', result)
        self.assertEqual(result['public_asides'], [])
        for field in ('audience_asides', 'public_asides', 'commitments', 'due_date_raw', 'condition_predicate'):
            self.assertIn(field, payload['public_speech_format'])
            self.assertNotIn(field, payload['task'])
        self.assertNotIn('只根据公开材料表态', payload['task'])
        self.assertIn('可选择披露本国情况', payload['task'])
        legacy = copy.deepcopy(show)
        legacy.pop('meeting_prompt_version')
        _, old, _ = self.capture(speech, show=legacy)
        self.assertNotIn('public_speech_format', old)
        for field in ('audience_asides', 'public_asides', 'commitments'):
            self.assertIn(field, old['task'])

    def test_host_invitation_requires_actual_visible_host_comment(self):
        show = self.show(table_host=True)
        public = [dict(country='ITA', message='我已调厂。', id='p1', round=1, deals=[], topic_refusals=[])]
        passed = dict(country='GER', **{'pass':True})
        _, payload, _ = self.capture(passed, show=show, public=public, round_id=2)
        self.assertNotIn('插话', payload['task'])
        own = observe('GER')
        own['public_host_messages'] = [dict(id='h1', visibility='public', source_kind='host_commentary',
                                           message='调了什么？', refs=['p1'])]
        _, payload, _ = self.capture(passed, show=show, public=public, round_id=2, observed=own)
        self.assertIn('public_host_messages中', payload['task'])
        own['public_host_messages'][0]['refs'] = ['UNSEEN']
        _, payload, _ = self.capture(passed, show=show, public=public, round_id=2, observed=own)
        self.assertEqual(payload['public_host_messages'], [])
        self.assertNotIn('插话', payload['task'])

    def test_versioned_meeting_resume_and_prompt_audit(self):
        fixture = optional_tests.OptionalMeeting()
        original = settings
        def versioned(value, tags):
            return original(dict(value, meeting_prompt_version='interest_v1',
                                 profiles={t:dict(scenario_goal='SEALED_' + t, public_goal='PUBLIC_' + t)
                                           for t in tags}), tags)
        with patch('test_optional_public_speech.settings', side_effect=versioned):
            fixture.run_meeting([{}], resume=True)
            fixture.run_meeting([{'AUS':'后方已调厂转产步枪。'}, {}])
            fixture.run_meeting([{'ITA':'我已调厂转产步枪。'}], tactical=True)


if __name__ == '__main__':
    unittest.main()
