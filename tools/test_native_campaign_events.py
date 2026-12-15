import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from native_campaign_events import _same_pending_instance, confirmed_event_choices, process_pending
from native_event_review import EventReview, installed_text_provider
from test_native_event_review import RecordWorld, World


class CampaignWorld(World):
    def __init__(self):
        super().__init__()
        self.controller = 'GER'
        self.switches = []

    def country_status(self, tag, *, request_id):
        return {'state': {'paused': True, 'date_raw': self.date,
                'played_index': {'GER': 3, 'ITA': 16, 'FRA': 7}[self.controller],
                'country_index': {'GER': 3, 'ITA': 16, 'FRA': 7}[tag]}}

    def control(self, expected, target, *, request_id):
        assert self.controller == expected
        self.switches.append((expected, target))
        self.controller = target
        return {'ok': True}

    def call(self, operation, payload='', *, request_id, allow_pending_replay=True):
        if operation == 'main_status':
            return {'ok': True}
        assert self.controller == 'ITA'
        return super().call(operation, payload, request_id=request_id, allow_pending_replay=allow_pending_replay)

    def read(self, game, main, controls):
        result = self.observe('ITA')
        result['played_index'] = {'GER': 3, 'ITA': 16, 'FRA': 7}[self.controller]
        return result


class CampaignRecordWorld(CampaignWorld, RecordWorld):
    pass


class CampaignEventsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.world = CampaignWorld()
        self.requests = []
        self.config = {'native_event_review': True, 'model': {'model': 'base', 'max_tokens': 123},
                       'show': {'models': {'ITA': {'model': 'italy'}}}}

    def complete(self, model, messages, *, attempts=1):
        self.assertEqual(attempts, 1)
        self.requests.append((model, messages))
        p = json.loads(messages[1]['content'])
        return {k: p[k] for k in ('country', 'date_raw', 'pending_instance_id', 'window_handle')} | {
            'option_index': 0, 'option_key': 'news.12.a'}, {'usage': 'fake'}

    def run_events(self, **kwargs):
        return process_pending(self.world, ['GER', 'ITA'], self.root, self.config,
                               kwargs.pop('model_complete', self.complete),
                               pending_reader=self.world.read, **kwargs)

    def test_same_pending_event_can_gain_its_normal_window_after_switching_owner(self):
        record = RecordWorld().row
        registered = World().row
        self.assertTrue(_same_pending_instance(record, registered))
        self.assertFalse(_same_pending_instance(record, {**registered, "event_handle": "0xABC"}))
        self.assertFalse(_same_pending_instance(record, {**registered, "country": "GER"}))
        self.assertFalse(_same_pending_instance(record, {**registered, "pending_record_present": False}))

    def test_record_scope_routes_to_actual_owner_and_only_remembers_confirmed_selection(self):
        self.world = CampaignRecordWorld()
        self.config["native_event_record_scope"] = True
        result = self.run_events(own_context=lambda tag: {"owner_context": tag})
        self.assertEqual(self.world.switches, [("GER", "ITA"), ("ITA", "GER")])
        self.assertEqual(len(self.requests), 1)
        model, messages = self.requests[0]
        payload = json.loads(messages[1]["content"])
        self.assertEqual(payload["own_context"], {"owner_context": "ITA"})
        self.assertIsNone(payload["window_handle"])
        self.assertEqual(model["model"], "italy")
        self.assertNotIn("scope_handle", payload)
        self.assertEqual(result["handled"][0]["result"]["mode"], "no_window_record")
        self.assertEqual(confirmed_event_choices(self.root, "ITA")[0]["option_key"], "news.12.a")
        self.assertEqual(confirmed_event_choices(self.root, "GER"), [])

    def test_owner_receives_a_live_deadline_and_no_expired_choice_is_requested(self):
        cutoff = {"kind": "stock_window_auto_selection_cutoff", "date_raw": self.world.date + 12,
                  "hours_remaining": 12, "reached": False, "witness": "pending_record_and_window"}
        self.world.row["deadline"] = cutoff
        self.run_events()
        self.assertEqual(json.loads(self.requests[0][1][1]["content"])["deadline"], cutoff)

    def test_expired_event_stops_before_prompt_or_post(self):
        self.world.row["deadline"] = {
            "kind": "stock_window_auto_selection_cutoff", "date_raw": self.world.date,
            "hours_remaining": 0, "reached": True, "witness": "pending_record_and_window"}
        with self.assertRaisesRegex(ValueError, "cutoff reached"):
            self.run_events()
        self.assertEqual(self.requests, [])
        self.assertFalse(any(payload.startswith("select ") for _, payload, _ in self.world.calls))
        self.assertEqual(self.world.controller, "GER")

    def test_meaningful_single_eligible_still_calls_only_owner_private_model(self):
        result = self.run_events(own_context=lambda tag: {'intent': tag + ' private'})
        self.assertEqual(len(self.requests), 1)
        model, messages = self.requests[0]
        self.assertEqual(model, {'model': 'italy', 'max_tokens': 123})
        payload = json.loads(messages[1]['content'])
        self.assertEqual(payload['own_context'], {'intent': 'ITA private'})
        self.assertNotIn('GER private', str(payload))
        self.assertEqual(payload['effects'], 'unknown')
        self.assertEqual(payload['deadline'], 'unknown')
        self.assertEqual(self.world.controller, 'GER')
        self.assertEqual(result['handled'][0]['owner'], 'ITA')
        saved = json.loads(next(self.root.glob('*/model.json')).read_text(encoding='utf-8'))
        self.assertIn('request', saved)
        self.assertIn('response', saved)
        self.assertIn('metadata', saved)
        self.assertEqual(result['handled'][0]['result']['event_effects'], 'unknown')

    def test_passive_proof_auto_ack_but_no_proof_never_auto(self):
        provider = lambda row: {'passive_options': ['news.12.a'], 'fields': {}, 'passive_proof': {
            'unique_installed_script': True, 'kind': 'news_event', 'major': 'yes',
            'no_after_effects': True, 'rule': 'notifications.passive_option'}}
        self.run_events(text_provider=provider)
        self.assertFalse(self.requests)

    def test_illegal_eligible_rejected_and_restore(self):
        def bad(model, messages, **kwargs):
            answer, meta = self.complete(model, messages)
            return answer | {'option_index': 1, 'option_key': 'news.12.b'}, meta
        with self.assertRaisesRegex(ValueError, 'eligible AND executable'):
            self.run_events(model_complete=bad)
        self.assertEqual(self.world.controller, 'GER')
        self.assertFalse(any(c[1].startswith('select ') for c in self.world.calls))

    def test_unknown_scope_and_no_window_stop(self):
        for key, value in [('country', 'IDX_999'), ('window_handle', None)]:
            with self.subTest(key=key):
                self.world.row[key] = value
                with self.assertRaisesRegex(RuntimeError, 'unsupported event'):
                    self.run_events()
                self.assertFalse(self.requests)
                self.assertEqual(self.world.controller, 'GER')
                self.world = CampaignWorld()

    def test_saved_model_answer_reused_after_crash_before_choose(self):
        with patch.object(EventReview, 'choose', side_effect=RuntimeError('crash before choose')):
            with self.assertRaisesRegex(RuntimeError, 'crash before choose'):
                self.run_events()
        self.run_events()
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(len([c for c in self.world.calls if c[1].startswith('select ')]), 1)

    def test_unknown_select_not_resent_even_empty_queue(self):
        self.world.timeout = 'select'
        with self.assertRaises(TimeoutError):
            self.run_events()
        self.world.pending = self.world.window = False
        with self.assertRaisesRegex(RuntimeError, 'unknown mutation'):
            self.run_events()
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(len([c for c in self.world.calls if c[1].startswith('select ')]), 1)
        self.assertEqual(self.world.controller, 'GER')

    def test_confirmed_choice_continues_without_model_or_select(self):
        self.world.defer = True
        with self.assertRaisesRegex(RuntimeError, 'still unresolved'):
            self.run_events()
        self.world.pending = False
        result = self.run_events()
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(len([c for c in self.world.calls if c[1].startswith('select ')]), 1)
        self.assertTrue(result['handled'][0]['result']['window_removed'])

    def test_unknown_model_request_does_not_resample(self):
        def fail(*args, **kwargs):
            raise TimeoutError('model unknown')
        with self.assertRaises(TimeoutError):
            self.run_events(model_complete=fail)
        with self.assertRaisesRegex(RuntimeError, 'do not resample'):
            self.run_events()
        self.assertFalse(self.requests)
        self.assertEqual(self.world.controller, 'GER')

    def test_resolved_only_cleanup_no_player_model_or_select(self):
        self.world.pending = False
        result = self.run_events()
        self.assertFalse(self.requests)
        self.assertFalse(any(c[1].startswith('select ') for c in self.world.calls))
        self.assertFalse(result['handled'][0]['result']['selection_confirmed'])

    def test_crash_recovery_uses_original_controller_not_current_owner(self):
        with patch.object(EventReview, 'choose', side_effect=RuntimeError('crash')):
            with self.assertRaises(RuntimeError):
                self.run_events()
        self.world.controller = 'ITA'  # a process exit can bypass finally
        self.run_events()
        self.assertEqual(self.world.controller, 'GER')
        self.assertEqual(len(self.requests), 1)

    def test_failed_restore_chains_instead_of_masking_the_original_error(self):
        world = self.world
        def control(expected, target, *, request_id):
            if target == 'GER':
                raise RuntimeError('restore refused')
            world.controller = target
            world.switches.append((expected, target))
            return {'ok': True}
        with patch.object(world, 'control', side_effect=control):
            with patch.object(EventReview, 'choose', side_effect=RuntimeError('crash before choose')):
                with self.assertRaisesRegex(RuntimeError, 'crash before choose') as caught:
                    self.run_events()
        self.assertIn('restore refused', str(caught.exception.__cause__))

    def test_can_execute_false_is_not_a_legal_option(self):
        original = self.world.call
        def call(operation, payload='', **kwargs):
            value = original(operation, payload, **kwargs)
            if payload.startswith('inspect '):
                for option in value['options']:
                    option['can_execute'] = False
            return value
        self.world.call = call
        with self.assertRaisesRegex(RuntimeError, 'no eligible AND executable'):
            self.run_events()
        self.assertFalse(self.requests)
        self.assertEqual(self.world.controller, 'GER')

    def test_passive_proof_multiple_eligible_still_asks_owner(self):
        original = self.world.call
        def call(operation, payload='', **kwargs):
            value = original(operation, payload, **kwargs)
            if payload.startswith('inspect '):
                for option in value['options']:
                    option['eligible'] = True
            return value
        self.world.call = call
        provider = lambda row: {'passive_options': ['news.12.a', 'news.12.b'], 'passive_proof': {
            'unique_installed_script': True, 'kind': 'news_event', 'major': 'yes',
            'no_after_effects': True, 'rule': 'notifications.passive_option'}}
        self.run_events(text_provider=provider)
        self.assertEqual(len(self.requests), 1)

    def test_dynamic_desc_branch_does_not_disclose_script_trigger(self):
        self.run_events(text_provider=lambda row: {"fields": {
            "description": {"key": {"trigger": {"secret_flag": "yes"}, "text": "hidden"},
                            "text": None, "status": "unresolved_dynamic_or_missing"}}})
        payload = json.loads(self.requests[0][1][1]["content"])
        self.assertNotIn("secret_flag", str(payload))
        self.assertIsNone(payload["text"]["description"]["key"])

    def test_known_observer_original_controller_is_restored(self):
        self.config['observer_countries'] = ['FRA']
        self.world.controller = 'FRA'
        self.run_events()
        self.assertEqual(self.world.controller, 'FRA')
        self.assertEqual(len(self.requests), 1)

    def test_default_off(self):
        self.config.pop('native_event_review')
        with self.assertRaisesRegex(ValueError, 'native_event_review'):
            self.run_events()
        self.assertFalse(self.world.calls)

    def test_installed_proof_rejects_after_effect_country_event_and_effectful_option(self):
        (self.root / 'events').mkdir()
        file = self.root / 'events' / 'news.txt'
        event = self.world.row
        for kind, after, option, expected in [
            ('news_event', '', 'name = news.12.a', ['news.12.a']),
            ('news_event', 'after = { add_stability = 0.1 }', 'name = news.12.a', []),
            ('country_event', '', 'name = news.12.a', []),
            ('news_event', '', 'name = news.12.a add_stability = 0.1', [])]:
            file.write_text(f'{kind} = {{ id = news.12 major = yes {after} option = {{ {option} }} }}')
            result = installed_text_provider(self.root)(event)
            self.assertEqual(result['passive_options'], expected)
            self.assertNotIn('add_stability', str(result))


if __name__ == '__main__':
    unittest.main()
