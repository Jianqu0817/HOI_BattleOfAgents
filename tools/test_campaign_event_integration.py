"""Offline product-entry tests: event routing, original clock recovery and usage."""
import copy
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from campaign import model_usage
from native_campaign import resume_event_turn, run_campaign
from test_native_campaign_completion import CompletionFixture
from test_native_event_review import World


def interrupted(date, reason='pending_decision', details=None):
    return {'status': 'interrupted', 'date_raw': date, 'clock_interruption': {
        'reason': reason, 'details': {} if details is None else details}}


class EventGame(World):
    """Only the fake native operations needed by EventReview and checkpoints."""
    def __init__(self, fixture):
        super().__init__()
        self.fixture, self.controller = fixture, 'AUS'
        self.save_calls = []

    def country_status(self, tag, *, request_id):
        indices = {'AUS': 3, 'ITA': 16}
        return {'state': {'paused': True, 'date_raw': self.date,
                         'played_index': indices[self.controller], 'country_index': indices[tag]}}

    def control(self, expected, target, *, request_id):
        assert expected == self.controller
        self.controller = target
        return {'ok': True}

    def call(self, operation, payload='', *, request_id, allow_pending_replay=True):
        if operation == 'main_status':
            return {'ok': True}
        assert self.controller == 'ITA', 'only the owner may use event commands'
        assert operation == 'native_events_v5', 'unexpected fake native API operation'
        self.fixture.timeline.append(payload.split()[0])
        return super().call(operation, payload, request_id=request_id, allow_pending_replay=allow_pending_replay)

    def read(self, game, main, controls, *, include_record_scope=False, include_display_text=False):
        assert set(controls) == {'AUS', 'ITA'} and not include_record_scope
        value = self.observe('ITA')
        if include_display_text:
            assert self.controller == 'ITA', 'only the current owner may read event text'
            for row in value['pending']:
                row.update(title='国境新闻', description='此时实际显示的正文',
                           localized_text_available=True, localization_source='native_visible_event_window')
                row['options'][0]['display_text'] = '原版显示的选项'
        return value

    def save(self, basename, *, request_id):
        assert not self.pending and not self.window, 'normal save must follow event closure'
        self.fixture.timeline.append('save')
        self.save_calls.append((basename, request_id))
        self.fixture.save_dir.mkdir(exist_ok=True)
        (self.fixture.save_dir / (basename + '.hoi4')).write_text('HOI4txt\ndate="1936.5.24.4"\n', encoding='ascii')
        return {'ok': True}


class EventFixture(CompletionFixture):
    def __init__(self, root, enabled=True):
        self.timeline, self.saved_captures, self.loads = [], {}, []
        self.save_dir = root / 'saves'
        self.game = EventGame(self)
        super().__init__(root)
        self.config.update(native_event_review=enabled, initial_military_save=str(root / 'old.hoi4'))
        self.event_model_calls = []

    def capture(self, *args, **kwargs):
        value = super().capture(*args, **kwargs)
        value['state']['pending_events'] = self.game.observe('ITA')
        if len(args) >= 3:
            directory = Path(args[2]).resolve()
            if directory.name.startswith('events_before_'):
                matching = Path(kwargs['matching_save_path'])
                assert matching.is_file(), 'post-event recapture must use a normal saved checkpoint'
                assert matching != Path(self.config['initial_military_save']), 'old save is invalid after event selection'
                assert not self.game.pending and not self.game.window
                self.timeline.append('event_recapture')
                value['manifest']['event_checkpoint'] = str(matching)
            else:
                self.timeline.append('capture_' + directory.name)
            self.saved_captures[str(directory.resolve())] = copy.deepcopy(value)
            directory.mkdir(parents=True, exist_ok=True)
            (directory / 'capture.json').write_text('{}', encoding='utf-8')
            (directory / 'observations.json').write_text('{}', encoding='utf-8')
        return value

    def load(self, directory, _context):
        self.loads.append(str(Path(directory).resolve()))
        return copy.deepcopy(self.saved_captures[str(directory.resolve())])

    def event_complete(self, model, messages, *, attempts):
        assert attempts == 1
        payload = json.loads(messages[1]['content'])
        assert payload['country'] == 'ITA'
        self.timeline.append('owner_model')
        self.event_model_calls.append(payload)
        return {key: payload[key] for key in ('country', 'date_raw', 'pending_instance_id', 'window_handle')} | {
            'option_index': 0, 'option_key': 'news.12.a'}, {'usage': {'prompt_tokens': 7, 'completion_tokens': 3, 'total_tokens': 10}}

    def __enter__(self):
        super().__enter__()
        self.stack.enter_context(patch('native_campaign.NativeGame', return_value=self.game))
        self.stack.enter_context(patch('native_campaign.load_capture', side_effect=self.load))
        self.stack.enter_context(patch('native_campaign.event_text_provider', return_value=lambda event: {'fields': {}}))
        self.stack.enter_context(patch('native_campaign.complete', side_effect=self.event_complete))
        self.stack.enter_context(patch('native_campaign_events.events.read_pending', side_effect=self.game.read))
        return self


class CampaignEventIntegrationTests(unittest.TestCase):
    def test_event_context_keeps_strategy_without_sealed_native_guards(self):
        from native_campaign import event_own_context
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'private_decisions').mkdir()
            (root / 'private_decisions/ITA.json').write_text(json.dumps({
                'country': 'ITA', 'reason': '改善港口', 'actions': [{'type': 'logistics.port.upgrade',
                    'args': {'province_id': 11833, 'building_type_id': 12790,
                             'before': {'complete_inventory': 'large'}, 'quote': {'private': True}}}]}), encoding='utf-8')
            context = event_own_context(root, 'ITA')
            self.assertEqual(context['decision']['reason'], '改善港口')
            self.assertEqual(context['decision']['requested_actions'][0]['targets'],
                             {'province_id': 11833, 'building_type_id': 12790})
            self.assertNotIn('complete_inventory', json.dumps(context))
            self.assertEqual(event_own_context(root, 'GER'), {})

    def test_initial_pending_is_selected_saved_recaptured_before_decide(self):
        with tempfile.TemporaryDirectory() as folder, EventFixture(Path(folder)) as fake:
            def decide(*args, **kwargs):
                fake.timeline.append('decide')
                self.assertFalse(fake.game.pending)
                self.assertFalse(fake.game.window)
                self.assertIn('event_recapture', fake.timeline)
            fake.decide.side_effect = decide
            result = run_campaign('events', 'unused', 123, fake.save_dir, through_turn=1)
            self.assertEqual(result['status'], 'ready_for_next_turn')
            self.assertEqual(len(fake.event_model_calls), 1)
            event = fake.event_model_calls[0]
            self.assertEqual(event['text']['description']['text'], '此时实际显示的正文')
            self.assertEqual(event['options'], [{'option_index': 0, 'option_key': 'news.12.a',
                'label': {'text': '原版显示的选项', 'status': 'native_visible_event_window'}}])
            self.assertEqual(len(fake.game.save_calls), 1)
            for earlier, later in [('owner_model', 'select'), ('select', 'close_resolved'),
                                   ('close_resolved', 'save'), ('save', 'event_recapture'),
                                   ('event_recapture', 'decide')]:
                self.assertLess(fake.timeline.index(earlier), fake.timeline.index(later))
            self.assertEqual(fake.steps, [24])
            self.assertEqual(fake.game.controller, 'AUS')
            entry = result['turns'][0]
            self.assertTrue(entry['event_baseline_capture'].endswith('events_before_1'))
            refreshed = fake.saved_captures[entry['event_baseline_capture']]
            self.assertIn('iron_event_', refreshed['manifest']['event_checkpoint'])
            event_trial = Path(folder) / 'runs/campaigns/events/trials/turn_001'
            self.assertEqual(model_usage(event_trial)['total_tokens'], 10)

    def test_resume_reuses_event_baseline_capture_without_old_save_or_reselection(self):
        with tempfile.TemporaryDirectory() as folder, EventFixture(Path(folder)) as fake:
            fake.decide.side_effect = RuntimeError('offline stop after frozen event baseline')
            with self.assertRaisesRegex(RuntimeError, 'offline stop'):
                run_campaign('resume_events', 'unused', 123, fake.save_dir, through_turn=1)
            root = Path(folder) / 'runs/campaigns/resume_events'
            manifest = json.loads((root / 'manifest.json').read_text(encoding='utf-8'))
            event_capture = manifest['turns'][0]['event_baseline_capture']
            self.assertTrue(Path(event_capture).is_dir())
            self.assertTrue(fake.saved_captures[str((root / 'initial_capture').resolve())]['state']['pending_events']['pending'])
            fake.decide.side_effect = None
            before = list(fake.timeline)
            result = run_campaign('resume_events', 'unused', 123, fake.save_dir, resume=True, through_turn=1)
            self.assertEqual(result['status'], 'ready_for_next_turn')
            self.assertIn(event_capture, fake.loads)
            self.assertEqual(len(fake.event_model_calls), 1)
            self.assertEqual(len(fake.game.save_calls), 1)
            self.assertEqual(fake.timeline.count('event_recapture'), 1)
            self.assertEqual(sum(c[1].startswith('select ') for c in fake.game.calls), 1)
            self.assertEqual(fake.steps, [24])
            self.assertEqual(before.count('event_recapture'), 1)

    def test_disabled_initial_pending_preserves_stop_before_any_decision(self):
        with tempfile.TemporaryDirectory() as folder, EventFixture(Path(folder), enabled=False) as fake:
            with self.assertRaisesRegex(RuntimeError, 'registered pending event'):
                run_campaign('disabled', 'unused', 123, fake.save_dir, through_turn=1)
            fake.decide.assert_not_called()
            self.assertFalse(fake.event_model_calls)
            self.assertFalse(fake.game.save_calls)
            self.assertFalse(fake.steps)

    def test_run_campaign_retains_same_runner_boundary_across_two_event_pauses(self):
        with tempfile.TemporaryDirectory() as folder, EventFixture(Path(folder)) as fake:
            fake.game.pending = fake.game.window = False
            fake.config['clock_policy'] = {'peace_hours': 24, 'war_hours': 24, 'critical_hours': 6}
            made = []
            def factory(game, plan, execution, **kwargs):
                observer = kwargs['boundary_observer']
                self.assertTrue(callable(observer))
                def run():
                    fake.steps.append(plan['step_hours'])  # sealed orders posted once
                    fake.raw = 104
                    return interrupted(104)
                stages = iter([108, 124])
                def resume():
                    self.assertIs(runner.boundary_observer, observer)
                    fake.raw = next(stages)
                    return (interrupted(fake.raw) if fake.raw < 124 else {
                        'status': 'completed', 'date_raw': 124, 'step_hours': 24, 'save': {}})
                runner = SimpleNamespace(run=Mock(side_effect=run), resume_interrupted=Mock(side_effect=resume),
                                         boundary_observer=observer)
                made.append(runner)
                return runner
            with patch('native_campaign.NativeTurn', side_effect=factory) as native_turn, \
                    patch('native_campaign.resolve_campaign_events', side_effect=[{'date_raw': 104}, {'date_raw': 108}]) as resolve:
                result = run_campaign('clock_events', 'unused', 123, fake.save_dir, through_turn=1)
            self.assertEqual(result['status'], 'ready_for_next_turn')
            self.assertEqual(native_turn.call_count, 1)
            made[0].run.assert_called_once_with()
            self.assertEqual(made[0].resume_interrupted.call_count, 2)
            self.assertEqual(fake.steps, [24])
            self.assertEqual([c.args[4] for c in resolve.call_args_list], ['clock_104', 'clock_108'])
            self.assertFalse(fake.event_model_calls)

    def test_resume_event_turn_only_resumes_original_runner_and_boundary(self):
        marker = object()
        completed = {'status': 'completed', 'date_raw': 124}
        runner = SimpleNamespace(run=Mock(side_effect=AssertionError('must never replay orders')),
                                 resume_interrupted=Mock(return_value=completed), boundary_observer=marker)
        with patch('native_campaign.resolve_campaign_events', return_value={'date_raw': 104}) as resolve:
            result = resume_event_turn(object(), runner, interrupted(104), {'native_event_review': True},
                                       ['AUS', 'ITA'], Path('offline'), text_provider=None)
        self.assertIs(result, completed)
        runner.run.assert_not_called()
        runner.resume_interrupted.assert_called_once_with()
        self.assertIs(runner.boundary_observer, marker)
        self.assertEqual(resolve.call_args.args[4], 'clock_104')

    def test_multiple_event_interruptions_do_not_replay_orders(self):
        completed = {'status': 'completed', 'date_raw': 124}
        runner = SimpleNamespace(run=Mock(side_effect=AssertionError('must never replay orders')),
                                 resume_interrupted=Mock(side_effect=[interrupted(108), completed]))
        with patch('native_campaign.resolve_campaign_events', side_effect=[{'date_raw': 104}, {'date_raw': 108}]) as resolve:
            result = resume_event_turn(object(), runner, interrupted(104), {'native_event_review': True},
                                       ['AUS', 'ITA'], Path('offline'), text_provider=None)
        self.assertIs(result, completed)
        self.assertEqual(runner.resume_interrupted.call_count, 2)
        runner.run.assert_not_called()
        self.assertEqual([c.args[4] for c in resolve.call_args_list], ['clock_104', 'clock_108'])

    def test_unknown_pause_and_disabled_never_resume_or_unpause(self):
        for config, native in [({'native_event_review': True}, interrupted(104, 'external_pause')),
                               ({}, interrupted(104))]:
            with self.subTest(config=config):
                runner = SimpleNamespace(run=Mock(), resume_interrupted=Mock())
                game = Mock(spec=[])
                with patch('native_campaign.resolve_campaign_events') as resolve:
                    result = resume_event_turn(game, runner, native, config, ['AUS', 'ITA'], Path('offline'), text_provider=None)
                self.assertIs(result, native)
                runner.run.assert_not_called()
                runner.resume_interrupted.assert_not_called()
                resolve.assert_not_called()
                self.assertFalse(game.mock_calls)

    def test_event_changed_date_stops_before_clock_resume(self):
        runner = SimpleNamespace(run=Mock(), resume_interrupted=Mock())
        with patch('native_campaign.resolve_campaign_events', return_value={'date_raw': 105}):
            with self.assertRaisesRegex(ValueError, 'changed the interrupted clock date'):
                resume_event_turn(object(), runner, interrupted(104), {'native_event_review': True},
                                  ['AUS', 'ITA'], Path('offline'), text_provider=None)
        runner.run.assert_not_called()
        runner.resume_interrupted.assert_not_called()

    def test_failed_event_response_usage_is_preserved_from_saved_error_metadata(self):
        # ModelJSONError/IncompleteModelError can include actual billed usage.
        # The coordinator durably stores it under error.metadata, not metadata.
        with tempfile.TemporaryDirectory() as folder:
            trial = Path(folder)
            path = trial / 'native_event_reviews/clock_104/111/model.json'
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps({'mode': 'owner_model', 'error': {
                'type': 'IncompleteModelError', 'metadata': {
                    'usage': {'prompt_tokens': 7, 'completion_tokens': 3, 'total_tokens': 10}}}}), encoding='utf-8')
            self.assertEqual(model_usage(trial), {'calls': 1, 'prompt_tokens': 7, 'completion_tokens': 3,
                                                 'total_tokens': 10, 'calls_without_usage': 0})

    def test_usage_includes_owner_event_and_error_but_excludes_passive_and_unanswered(self):
        with tempfile.TemporaryDirectory() as folder:
            trial = Path(folder)
            records = [
                ('model_calls/ordinary.json', {'metadata': {'usage': {'prompt_tokens': 2, 'completion_tokens': 3, 'total_tokens': 5}}}),
                ('native_event_reviews/before_100/111/model.json', {'mode': 'owner_model', 'response': {}, 'metadata': {'usage': {'prompt_tokens': 7, 'completion_tokens': 3, 'total_tokens': 10}}}),
                ('native_event_reviews/clock_104/112/model.json', {'mode': 'passive_notification', 'response': {}, 'metadata': {'usage': {'total_tokens': 999}}}),
                ('native_event_reviews/clock_108/113/model.json', {'mode': 'owner_model', 'request': {}}),
                ('native_event_reviews/clock_112/114/model.json', {'mode': 'owner_model', 'error': {'message': 'offline failure'}}),
            ]
            for path, value in records:
                destination = trial / path
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_text(json.dumps(value), encoding='utf-8')
            self.assertEqual(model_usage(trial), {'calls': 3, 'prompt_tokens': 9, 'completion_tokens': 6,
                                                 'total_tokens': 15, 'calls_without_usage': 1})


if __name__ == '__main__':
    unittest.main()
