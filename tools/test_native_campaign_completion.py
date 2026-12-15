"""Offline run_campaign integration for explicit endings and legacy checkpoints."""
import copy
from contextlib import ExitStack
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from native_campaign import run_campaign
from test_native_observation import MAP, STATE, snapshot, request


class CompletionFixture:
    """Use the existing observation fixture; replace only external boundaries."""
    def __init__(self, root, *, ending=None, goal_after=True, clock_policy=None, scenario_hours=None):
        self.root, self.raw, self.goal_after = root, 100, goal_after
        self.steps = []
        self.context = copy.deepcopy(MAP)
        for province in self.context['map']['provinces'].values():
            province['kind'] = 'land'
        self.config = dict(execution_backend='native', countries=['AUS', 'ITA'], turn_limit=3,
                           step_hours=24, communication_rounds=2, action_limit=1,
                           model={}, commentary_model={}, model_commentary=False,
                           show={'action_limit': 1}, scoring={'mode': 'exhibition'})
        if ending is not None:
            self.config['native_ending'] = ending
        if clock_policy is not None:
            self.config['clock_policy'] = clock_policy
        if scenario_hours is not None:
            self.config['scenario'] = dict(hours=scenario_hours, start_date='1936.5.24.4',
                                           war=['AUS', 'ITA'], opening_control={'10': 'ITA'})
        self.initial = self.capture()

    def capture(self, *_args, **_kwargs):
        world = copy.deepcopy(STATE)
        world.update(date_raw=self.raw, provinces={'10': {'controller': 'AUS' if self.raw > 100 and self.goal_after else 'ITA'}})
        if 'scenario' in self.config:
            world['public_wars'] = [{'first': 'AUS', 'second': 'ITA'}]
        snapshots = {tag: snapshot(tag, self.raw) for tag in self.config['countries']}
        return dict(state=world, snapshots=snapshots, manifest={'date_raw': self.raw}, observations={})

    def native_turn(self, _game, plan, *_args, **_kwargs):
        def run():
            self.steps.append(plan['step_hours'])
            self.raw += plan['step_hours']
            return dict(status='completed', date_raw=self.raw, step_hours=plan['step_hours'], save={})
        return SimpleNamespace(run=run)

    def adapt(self, native, *_args):
        return {'final_save': {'parsed_date': str(native['date_raw'])}}

    def __enter__(self):
        self.stack = ExitStack()
        replacements = dict(ROOT=self.root, load_config=lambda *_: copy.deepcopy(self.config),
                            NativeGame=lambda *_: SimpleNamespace(creation_time=7),
                            load_model_environment=lambda *_: None, key_envs=lambda *_: [],
                            static_context=lambda: self.context, capture=self.capture,
                            load_capture=lambda *_: self.initial,
                            turn_show_config=lambda *_: dict(self.config['show']),
                            verify_decisions=lambda _trial, observed: {tag: request(own) for tag, own in observed.items()},
                            post_seal=lambda *_a, **_k: {}, NativeTurn=self.native_turn,
                            adapt_result=self.adapt, export_episode=lambda *_a, **_k: None,
                            remember_commitments=lambda *_: None,
                            compact_history=lambda *_: {}, model_usage=lambda *_: {},
                            build_index=lambda *_: None)
        for name, replacement in replacements.items():
            self.stack.enter_context(patch('native_campaign.' + name, replacement))
        self.decide = self.stack.enter_context(patch('native_campaign.decide'))
        # A surprise model call fails rather than reaching any live service.
        self.stack.enter_context(patch('native_campaign.complete', side_effect=AssertionError('unexpected live model boundary')))
        return self

    def __exit__(self, *args):
        self.stack.__exit__(*args)


class CampaignCompletionTests(unittest.TestCase):
    objective = {'objectives': [{'id': 'target', 'winner': 'AUS', 'controller': 'AUS', 'province_ids': [10]}]}

    def test_real_config_loader_explains_clipped_budget_to_players(self):
        from campaign import load_config
        with tempfile.TemporaryDirectory() as folder:
            config = dict(countries=['AUS', 'ITA'], step_hours=24, turn_limit=3, action_limit=1,
                          communication_rounds=1, scoring={'mode': 'exhibition'},
                          model_config=str(Path(__file__).resolve().parents[1] / 'configs/model.example.json'),
                          native_ending={'deadline_date_raw': 105}, show={})
            path = Path(folder) / 'config.json'
            path.write_text(json.dumps(config), encoding='utf-8')
            loaded = load_config(path)
            self.assertIn('最多运行3个回合', loaded['show']['common_rules'])
            self.assertIn('每回合至多24游戏小时', loaded['show']['common_rules'])
            self.assertIn('截止原生游戏小时=105', loaded['show']['common_rules'])

    def test_target_ends_after_first_turn_and_persists_no_next_decision(self):
        with tempfile.TemporaryDirectory() as folder, CompletionFixture(Path(folder), ending=self.objective) as fake:
            result = run_campaign('target', 'unused', 1, 'unused')
            self.assertEqual(result['status'], 'completed')
            self.assertEqual(result['ending']['winners'], ['AUS'])
            self.assertEqual(fake.decide.call_count, 1)
            self.assertEqual(fake.steps, [24])
            root = Path(folder) / 'runs/campaigns/target'
            self.assertFalse((root / 'trials/turn_002').exists())
            for path in ['ending.json', 'turns/turn_001/ending.json']:
                self.assertEqual(json.loads((root / path).read_text())['reason'], 'objectives')
            self.assertEqual(json.loads((root / 'turns/turn_001/result.json').read_text())['ending'], result['ending'])
            self.assertTrue(result['scoreboard']['final'])

    def test_finished_resume_returns_before_native_or_model_setup(self):
        with tempfile.TemporaryDirectory() as folder, CompletionFixture(Path(folder), ending=self.objective):
            first = run_campaign('target', 'unused', 1, 'unused')
            with patch('native_campaign.NativeGame') as game, patch('native_campaign.decide') as decide, \
                    patch('native_campaign.load_model_environment') as environment, patch('native_campaign.capture') as captured:
                resumed = run_campaign('target', 'unused', 1, 'unused', resume=True, provider_check=True)
                self.assertEqual(resumed, first)
                for mock in [game, decide, environment, captured]:
                    mock.assert_not_called()

    def test_deadline_caps_fixed_and_policy_budgets(self):
        for policy in [None, {'war_hours': 72, 'critical_hours': 12}]:
            with self.subTest(policy=policy), tempfile.TemporaryDirectory() as folder, \
                    CompletionFixture(Path(folder), ending={'deadline_date_raw': 105}, clock_policy=policy) as fake:
                result = run_campaign('deadline', 'unused', 1, 'unused')
                self.assertEqual(fake.steps, [5])
                self.assertEqual(fake.raw, 105)
                self.assertEqual(result['ending']['reason'], 'deadline')
                self.assertEqual(result['ending']['winners'], [])
                self.assertEqual(fake.decide.call_count, 1)

    def test_episode_export_reads_the_final_result_bytes_for_both_turns(self):
        seen = {}
        def export(_trial, turn, _output, **_kwargs):
            source = turn / 'result.json'
            seen[source] = source.read_bytes()
        with tempfile.TemporaryDirectory() as folder, CompletionFixture(Path(folder), ending={'deadline_date_raw': 148}), \
                patch('native_campaign.export_episode', side_effect=export):
            manifest = run_campaign('stable_result', 'unused', 1, 'unused')
            self.assertEqual([row['final_date_raw'] for row in manifest['turns']], [124, 148])
            self.assertEqual([json.loads(data)['ending']['finished'] for data in seen.values()], [False, True])
            self.assertTrue(all(path.read_bytes() == data for path, data in seen.items()))

    def test_through_turn_is_checkpoint_not_match_end_with_or_without_optin(self):
        for ending in [None, self.objective]:
            with self.subTest(ending=ending), tempfile.TemporaryDirectory() as folder, \
                    CompletionFixture(Path(folder), ending=ending, goal_after=False) as fake:
                result = run_campaign('checkpoint', 'unused', 1, 'unused', through_turn=1)
                self.assertEqual(result['status'], 'ready_for_next_turn')
                self.assertFalse(result['scoreboard']['final'])
                self.assertEqual(fake.steps, [24])
                self.assertFalse(result.get('ending', {}).get('finished', False))

    def test_uncommitted_replacement_does_not_resume_or_reissue_the_load(self):
        from native_session import campaign_epoch_path
        with tempfile.TemporaryDirectory() as folder, CompletionFixture(Path(folder)) as fake:
            run_campaign('checkpoint', 'unused', 1, 'unused', through_turn=1)
            directory = Path(folder) / 'runs' / 'campaigns' / 'checkpoint'
            journal = campaign_epoch_path(directory, 2) / 'native_requests'
            journal.mkdir(parents=True)
            (journal / 'reattachment.json').write_text('{"status":"loading"}')
            with patch('native_campaign.NativeGame', side_effect=AssertionError('must not reconnect')):
                with self.assertRaisesRegex(ValueError, 'uncommitted game reattachment'):
                    run_campaign('checkpoint', 'unused', 1, 'unused', resume=True)
                with self.assertRaisesRegex(ValueError, 'reconciled; do not load again'):
                    run_campaign('checkpoint', 'unused', 2, 'private/save games', resume=True,
                                 reattach_userdir=Path('private'), creation_time=9)
            self.assertEqual(fake.steps, [24])
            self.assertEqual(fake.decide.call_count, 1)

    def test_legacy_unconfigured_runs_fixed_limit(self):
        with tempfile.TemporaryDirectory() as folder, CompletionFixture(Path(folder)) as fake:
            result = run_campaign('legacy', 'unused', 1, 'unused')
            self.assertEqual(fake.steps, [24, 24, 24])
            self.assertEqual(fake.decide.call_count, 3)
            self.assertEqual(result['status'], 'completed')
            self.assertNotIn('ending', result)

    def test_legacy_scenario_date_and_turn_limit_semantics(self):
        for hours, expected_steps, status in [(48, [24, 24], 'completed'),
                                              (100, [24, 24, 24], 'turn_limit_reached')]:
            with self.subTest(hours=hours), tempfile.TemporaryDirectory() as folder, \
                    CompletionFixture(Path(folder), scenario_hours=hours) as fake:
                result = run_campaign('scenario', 'unused', 1, 'unused')
                self.assertEqual(fake.steps, expected_steps)
                self.assertEqual(result['status'], status)
                self.assertNotIn('ending', result)

    def test_optin_deadline_does_not_extend_scenario(self):
        with tempfile.TemporaryDirectory() as folder, \
                CompletionFixture(Path(folder), scenario_hours=5, ending={'deadline_date_raw': 200}) as fake:
            result = run_campaign('scenario', 'unused', 1, 'unused')
            self.assertEqual(fake.steps, [5])
            self.assertEqual(result['ending']['reason'], 'scenario_deadline')

    def test_already_due_deadline_has_no_turn_or_decision(self):
        with tempfile.TemporaryDirectory() as folder, \
                CompletionFixture(Path(folder), ending={'deadline_date_raw': 99}) as fake:
            result = run_campaign('expired', 'unused', 1, 'unused')
            self.assertEqual(result['status'], 'completed')
            self.assertEqual(result['turns'], [])
            self.assertEqual(fake.steps, [])
            fake.decide.assert_not_called()


if __name__ == '__main__':
    unittest.main()
