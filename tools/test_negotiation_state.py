"""Public quote lifecycle, distinct-turn gavel and legacy opt-in contract."""
import copy
import json
import unittest

from negotiation_state import rebuild_state, export_summary
from showrunner import check_message, settings, micro_diplomacy_task, extend_prompt

TAGS = ['GER', 'ITA']
TERMS = dict(direction='东线空援', quantity=100, unit='架', time_window='下回合', exchange='地中海协助', capability='air_support')


def offer(offer_id='GER-1-air', **kwargs):
    event = dict(action='offer', offer_id=offer_id, target='ITA', terms=copy.deepcopy(TERMS), quote='东线100架，换地中海协助')
    event.update(kwargs)
    return dict(country='GER', message='东线100架，换地中海协助。改为50架。', deals=[event])


def response(action='refuse', offer_id='GER-1-air'):
    return dict(country='ITA', message='我拒绝东线空援。' if action == 'refuse' else '我接受这份报价。',
                deals=[dict(action=action, offer_id=offer_id, quote='我拒绝东线空援' if action == 'refuse' else '我接受这份报价')])


def record(turn, *rows):
    return dict(turn_id=turn, public_diplomacy=list(rows))


class DealStateTests(unittest.TestCase):
    def test_micro_rounds_are_not_game_turns(self):
        state = rebuild_state([record(1, offer(), response(), response())], TAGS)
        self.assertEqual(state['offers'][0]['status'], 'refused')
        self.assertEqual(state['offers'][0]['refusal_turns'], [1])
        state = rebuild_state([record(1, offer(), response()), record(2, response())], TAGS)
        row = state['offers'][0]
        self.assertEqual(row['status'], 'archived')
        self.assertEqual(row['archived_turn'], 2)
        self.assertIn('流拍', row['archive_reason'])
        self.assertEqual(row['sources'][-1]['quote'], '我拒绝东线空援')

    def test_same_offer_reiteration_preserves_refusals_and_created_turn(self):
        state = rebuild_state([record(1, offer(), response(), offer(), offer()),
                               record(2, offer(), response())], TAGS)
        row = state['offers'][0]
        self.assertEqual(len(state['offers']), 1)
        self.assertEqual(row['created_turn'], 1)
        self.assertEqual(row['refusal_turns'], [1, 2])
        self.assertEqual(row['status'], 'archived')
        self.assertEqual(row['archived_turn'], 2)
        self.assertEqual(len(row['sources']), 6)
        self.assertEqual(row['terms'], TERMS)

    def test_same_id_cannot_change_terms_author_target_or_reopen_closed_offer(self):
        changed = offer()
        changed['deals'][0]['terms']['quantity'] = 50
        other_author = offer()
        other_author['country'] = 'ITA'
        other_author['deals'][0]['target'] = 'GER'
        other_target = offer()
        other_target['deals'][0]['target'] = 'FRA'
        for message in (changed, other_author, other_target):
            with self.assertRaisesRegex(ValueError, 'Duplicate offer_id'):
                rebuild_state([record(1, offer(), message)], TAGS + ['FRA'])
        for history in ([record(1, offer(), response('accept'))],
                        [record(1, offer(), response()), record(2, response())]):
            with self.assertRaisesRegex(ValueError, 'Duplicate offer_id'):
                rebuild_state(history + [record(3, offer())], TAGS)

    def test_silence_never_refuses_and_gap_breaks_consecutive_turns(self):
        state = rebuild_state([record(1, offer(), response()), record(2), record(3, response())], TAGS)
        self.assertEqual(state['offers'][0]['status'], 'refused')
        state = rebuild_state([record(1, offer()), record(2), record(3)], TAGS)
        self.assertEqual(state['offers'][0]['refusal_turns'], [])

    def test_public_projection_never_reads_private_records(self):
        history = [dict(**record(1, offer()), private_messages=[response()], private_intent='SECRET'),
                   record(2, dict(**response(), visibility='player_private'), dict(**response(), to='GER'))]
        original = copy.deepcopy(history)
        state = rebuild_state(history, TAGS)
        self.assertEqual(state['offers'][0]['status'], 'open')
        self.assertNotIn('SECRET', json.dumps(export_summary(state)))
        self.assertEqual(history, original)

    def test_reopen_needs_changed_terms_and_preserves_archive(self):
        old = [record(1, offer(), response()), record(2, response())]
        new = offer('GER-3-air', action='reopen', supersedes='GER-1-air', change_reason='改为50架')
        with self.assertRaisesRegex(ValueError, 'changed concrete terms'):
            rebuild_state(old + [record(3, new)], TAGS)
        new['deals'][0]['terms']['capability'] = 'renamed_capability'
        with self.assertRaisesRegex(ValueError, 'changed concrete terms'):
            rebuild_state(old + [record(3, new)], TAGS)
        new['deals'][0]['terms']['quantity'] = 50
        state = rebuild_state(old + [record(3, new)], TAGS)
        summary = export_summary(state)
        self.assertEqual(len(summary['archived']), 1)
        self.assertEqual(summary['current'][0]['supersedes'], 'GER-1-air')
        self.assertEqual(summary['archived'][0]['refusal_turns'], [1, 2])
        with self.assertRaisesRegex(ValueError, 'retain the original'):
            rebuild_state(old + [record(3, offer('GER-3-copy'))], TAGS)

    def test_target_only_and_agreement_is_not_auto_execution(self):
        wrong = response(); wrong['country'] = 'GER'
        with self.assertRaisesRegex(ValueError, 'Only the named target'):
            rebuild_state([record(1, offer(), wrong)], TAGS)
        state = rebuild_state([record(1, offer(), response('accept'))], TAGS)
        self.assertEqual(state['offers'][0]['status'], 'agreed')
        self.assertNotIn('actions', state['offers'][0])
        self.assertEqual(export_summary(state)['current'][0]['status'], 'agreed')
        with self.assertRaisesRegex(ValueError, 'Closed offer'):
            rebuild_state([record(1, offer(), response('accept')), record(2, response())], TAGS)

    def test_capability_confirmation_requires_external_evidence(self):
        rows = [record(1, offer())]
        self.assertEqual(rebuild_state(rows, TAGS)['offers'][0]['capability']['status'], 'unconfirmed')
        for proof in ({'status': 'confirmed'}, {'status': 'confirmed', 'evidence': ''}):
            self.assertEqual(rebuild_state(rows, TAGS, {'air_support': proof})['offers'][0]['capability']['status'], 'unconfirmed')
        proof = {'status': 'confirmed', 'evidence': '公开接口验收回执'}
        self.assertEqual(rebuild_state(rows, TAGS, {'air_support': proof})['offers'][0]['capability'], proof)

    def test_opt_in_schema_and_validation(self):
        check_message(offer(), 'GER', TAGS, 1, deal_gavel=True)
        check_message(dict(country='GER', message='暂不报价', deals=[]), 'GER', TAGS, 1, deal_gavel=True)
        with self.assertRaises(ValueError):
            check_message(dict(country='GER', message='暂不报价'), 'GER', TAGS, 1, deal_gavel=True)
        with self.assertRaises(ValueError):
            check_message(offer(), 'GER', TAGS, 1)
        with self.assertRaises(ValueError):
            check_message(dict(**offer(), to='ITA'), 'GER', TAGS, 1, private=True, deal_gavel=True)
        bad = offer(); bad['deals'][0]['quote'] = '不存在的原文'
        with self.assertRaisesRegex(ValueError, 'verbatim'):
            check_message(bad, 'GER', TAGS, 1, deal_gavel=True)
        for quantity in (True, 0, -1, float('nan'), float('inf')):
            bad = offer(); bad['deals'][0]['terms']['quantity'] = quantity
            with self.assertRaises(ValueError):
                check_message(bad, 'GER', TAGS, 1, deal_gavel=True)
        for flag in ('backstage_gm', 'march_support'):
            self.assertNotIn(flag, settings({}, TAGS))
            self.assertTrue(settings({flag: True}, TAGS)[flag])
            with self.assertRaisesRegex(ValueError, 'must be boolean'):
                settings({flag: 1}, TAGS)
        with self.assertRaisesRegex(ValueError, 'requires micro_diplomacy'):
            settings({'deal_gavel': True}, TAGS)
        with self.assertRaisesRegex(ValueError, 'must be boolean'):
            settings({'deal_gavel': 1, 'micro_diplomacy': True}, TAGS)

    def test_legacy_prompt_unchanged_and_private_reuses_existing_channels(self):
        show = settings({}, TAGS)
        base = [{'role': 'system', 'content': '规则'}, {'role': 'user', 'content': json.dumps({'task': '说话'})}]
        obs = dict(country='GER', turn_id=1)
        self.assertEqual(extend_prompt(base, obs, 'private', show, TAGS),
                         extend_prompt(base, obs, 'private', dict(show, deal_gavel=False), TAGS))
        self.assertEqual(micro_diplomacy_task(1), micro_diplomacy_task(1, {'deal_gavel': False}))
        messages = extend_prompt(base, obs, 'private', dict(show, deal_gavel=True), TAGS)
        self.assertIn('本次私信和随后定向回复', json.loads(messages[1]['content'])['task'])
        self.assertIn('连续两个游戏回合', micro_diplomacy_task(2, {'deal_gavel': True}))


if __name__ == '__main__':
    unittest.main()
