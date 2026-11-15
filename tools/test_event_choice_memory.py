"""Private event-choice continuity from confirmed native receipts, entirely offline."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from native_campaign_events import confirmed_event_choices, process_pending
from native_event_review import EventReview
from model_trial import own_history, country_messages, NATIVE_BRIEF_V4, NATIVE_BRIEF_V6
from showrunner import check_history
from story_channels import compress_own_memory, public_context
from test_native_campaign_events import CampaignWorld
import test_model_trial
from test_native_observation import observe


class EventChoiceMemoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.world = CampaignWorld()

    def choose(self, phase='clock_100', *, country='ITA'):
        self.world.pending = self.world.window = True
        self.world.row['country'] = country
        folder = self.root / 'native_event_reviews' / phase / '111-100'
        folder.mkdir(parents=True, exist_ok=True)
        self.world.controller = 'ITA'
        review = EventReview(self.world, observe=self.world.observe)
        snapshot = review.query(country)
        review.choose(snapshot, 111, 0, 'news.12.a', request_id=phase, journal=folder / 'choice.json')
        self.world.controller = 'GER'
        return folder / 'choice.json'

    def test_only_confirmed_own_resolved_choices_are_projected_without_native_guards(self):
        path = self.choose()
        tx = json.loads(path.read_text(encoding='utf-8'))
        result = confirmed_event_choices(self.root / 'native_event_reviews', 'ITA')
        self.assertEqual(result, [{'country': 'ITA', 'visibility': 'player_private', 'date_raw': 100,
            'event_key': 'news.12', 'option_key': 'news.12.a', 'confirmation': 'selection_confirmed_resolved',
            'event_effects': 'unknown', 'source': {'kind': 'native_event_review', 'request_id': 'clock_100'}}])
        self.assertEqual(confirmed_event_choices(self.root / 'native_event_reviews', 'GER'), [])
        for key in ('window_handle', 'event_handle', 'pending_instance_id', 'played_index', 'pid', 'probe'):
            self.assertNotIn(key, str(result))
        for change in ('unknown_select', 'pending', 'window_present', 'wrong_receipt'):
            row = copy.deepcopy(tx)
            if change == 'unknown_select':
                row['mutations']['select'].pop('receipt')
            elif change == 'pending':
                row['result']['resolved'] = False
            elif change == 'window_present':
                row['result']['window_removed'] = False
            else:
                row['mutations']['select']['receipt']['option_native_key'] = 'other'
            path.write_text(json.dumps(row), encoding='utf-8')
            self.assertEqual(confirmed_event_choices(self.root / 'native_event_reviews', 'ITA'), [])

    def test_bounded_digest_excludes_resolved_only_cleanup(self):
        first = self.choose('clock_100')
        self.choose('clock_101')
        projected = confirmed_event_choices(self.root / 'native_event_reviews', 'ITA', limit=1)
        self.assertEqual(len(projected), 1)
        self.assertEqual(projected[0]['source']['request_id'], 'clock_101')
        tx = json.loads(first.read_text(encoding='utf-8'))
        tx['mode'] = 'close_resolved'
        tx.pop('option')
        tx['mutations'].pop('select')
        tx['result'].update(queue_accepted=None, selection_confirmed=False)
        first.write_text(json.dumps(tx), encoding='utf-8')
        self.assertEqual(len(confirmed_event_choices(self.root / 'native_event_reviews', 'ITA')), 1)

    def history(self):
        fixture = test_model_trial.ModelTrialTests()
        fixture.setUp()
        old = fixture.observed
        decision = {**fixture.request, 'reason': 'own private plan'}
        for relative, value in [('observations/GER.json', old), ('private_decisions/GER.json', decision),
                                ('public_diplomacy.json', []), ('decision_result.json', {'referee': {}})]:
            path = self.root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(value), encoding='utf-8')
        turn = {'match_id': old['match_id'], 'turn_id': old['turn_id'], 'requests': {'GER': decision},
                'final_save': {'parsed_date': '1936.3.31.11'}, 'actions': []}
        return old, turn

    def test_own_history_and_compaction_retain_only_own_confirmed_choices(self):
        self.choose(country='GER')
        old, turn = self.history()
        history = own_history(self.root, turn, 'GER')
        self.assertEqual(history[-1]['own_event_choices'][0]['event_key'], 'news.12')
        for compact in (False, True):
            memory = compress_own_memory(history, 'GER', compact=compact)
            self.assertEqual(memory['records'][0]['own_event_choices'], history[-1]['own_event_choices'])
        history[-1]['own_event_choices'][0]['country'] = 'ITA'
        with self.assertRaisesRegex(ValueError, 'event choice'):
            check_history(history, 'GER')

    def test_no_event_records_preserves_legacy_history_and_compaction_fields(self):
        old, turn = self.history()
        history = own_history(self.root, turn, 'GER')
        self.assertNotIn('own_event_choices', history[-1])
        self.assertNotIn('own_event_choices', compress_own_memory(history, 'GER')['records'][0])

    def test_native_player_prompt_retains_choice_but_public_host_context_removes_it(self):
        self.choose(country='GER')
        choices = confirmed_event_choices(self.root / 'native_event_reviews', 'GER')
        observed = observe('GER')
        observed['recent_history'] = [{'turn_id': 1, 'private_decision': {'country': 'GER'},
                                       'own_event_choices': choices}]
        for version in (NATIVE_BRIEF_V4, NATIVE_BRIEF_V6):
            with self.subTest(version=version):
                messages = country_messages(observed, 'decision', [], projection_version=version)
                self.assertIn('news.12.a', messages[1]['content'])
                self.assertNotIn('window_handle', messages[1]['content'])
                public = public_context(messages, observed)
                self.assertNotIn('news.12.a', str(public))
                self.assertNotIn('own_event_choices', str(public))
        foreign = observe('ITA')
        self.assertNotIn('news.12.a', str(country_messages(foreign, 'decision', [], projection_version=NATIVE_BRIEF_V6)))

    def test_v6_older_compacted_memory_reaches_only_own_private_prompt(self):
        self.choose(country='GER')
        choices = confirmed_event_choices(self.root / 'native_event_reviews', 'GER')
        observed = observe('GER')
        history = [{'turn_id': 1, 'private_decision': {'country': 'GER'}, 'own_event_choices': choices}]
        observed['own_memory'] = compress_own_memory(history, 'GER', compact=True)
        messages = country_messages(observed, 'decision', [], projection_version=NATIVE_BRIEF_V6)
        self.assertIn('news.12.a', messages[1]['content'])
        self.assertNotIn('news.12.a', str(public_context(messages, observed)))
        observed['own_memory']['country'] = 'ITA'
        with self.assertRaisesRegex(ValueError, 'another country|another scope'):
            country_messages(observed, 'decision', [], projection_version=NATIVE_BRIEF_V6)

    def test_no_event_v4_v6_payload_has_no_new_optional_fields(self):
        observed = observe('GER')
        for version in (NATIVE_BRIEF_V4, NATIVE_BRIEF_V6):
            original = country_messages(observed, 'decision', [], projection_version=version)
            observed['recent_history'] = [{'turn_id': 1, 'private_decision': {'country': 'GER'}}]
            without = country_messages(observed, 'decision', [], projection_version=version)
            observed['recent_history'][0]['own_event_choices'] = []
            with_empty = country_messages(observed, 'decision', [], projection_version=version)
            self.assertEqual(without, with_empty)
            self.assertNotIn('own_event_choices', str(original))
            self.assertNotIn('own_event_choices', str(with_empty))
            observed.pop('recent_history')

    def test_same_batch_next_event_context_includes_confirmed_own_selection(self):
        phase = self.root / 'native_event_reviews' / 'clock_100'
        self.choose('clock_100')
        # The next event is distinct but can use the same fake native keys.
        self.world.row['pending_instance_id'] = 112
        self.world.row['window_handle'] = '0x101'
        self.world.pending = self.world.window = True
        original_call = self.world.call
        def call(operation, payload='', **kwargs):
            receipt = original_call(operation, payload, **kwargs)
            if operation != 'main_status':
                receipt['pending_instance_id'] = 112
            return receipt
        self.world.call = call
        captured = []
        def complete(model, messages, **kwargs):
            payload = json.loads(messages[1]['content'])
            captured.append(payload)
            return {key: payload[key] for key in ('country', 'date_raw', 'pending_instance_id', 'window_handle')} | {
                'option_index': 0, 'option_key': 'news.12.a'}, {}
        process_pending(self.world, ['GER', 'ITA'], phase, {'native_event_review': True}, complete,
                        own_context=lambda tag: {'intent': tag + ' intent'}, pending_reader=self.world.read)
        context = captured[0]['own_context']
        self.assertEqual(context['intent'], 'ITA intent')
        self.assertEqual(context['own_event_choices'][0]['source']['request_id'], 'clock_100')
        self.assertNotIn('window_handle', str(context))


if __name__ == '__main__':
    unittest.main()
