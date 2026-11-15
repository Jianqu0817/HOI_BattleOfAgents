import copy
import unittest

from native_session import prepare_players


class Game:
    def __init__(self):
        self.states = {tag: {'tag': tag, 'date_raw': 100, 'date': '1939-11-15T13:00:00',
                           'country_index': i, 'played_index': 2, 'paused': True,
                           'ai_enabled': True, 'global_ai': True}
                       for i, tag in enumerate(('GER', 'ITA', 'FRA'), 1)}
        self.mutations = []

    def country_status(self, tag, **_):
        return {'state': copy.deepcopy(self.states[tag])}

    def set_ai(self, tag, expected, enabled, **_):
        assert self.states[tag]['ai_enabled'] == expected
        self.mutations.append((tag, enabled))
        self.states[tag]['ai_enabled'] = enabled
        return {'effect_verified': True}


class NativeSessionTests(unittest.TestCase):
    def test_restart_ai_is_disabled_only_for_players_without_advancing(self):
        game = Game()
        result = prepare_players(game, ['GER', 'ITA'], expected_date='1939.11.15.14', observer_countries=['FRA'])
        self.assertEqual(game.mutations, [('GER', False), ('ITA', False)])
        self.assertTrue(result['after']['FRA']['ai_enabled'])
        self.assertEqual(result['date_raw'], 100)
        self.assertEqual(result['after']['GER']['played_index'], 2)
        game.mutations.clear()
        prepare_players(game, ['GER', 'ITA'], expected_date='1939.11.15.14')
        self.assertEqual(game.mutations, [])

    def test_wrong_date_or_running_clock_is_rejected_before_mutations(self):
        for running in (False, True):
            game = Game()
            if running:
                game.states['ITA']['paused'] = False
            with self.assertRaises(ValueError):
                prepare_players(game, ['GER', 'ITA'], expected_date='1939.11.15.14' if running else '1939.11.16.14')
            self.assertEqual(game.mutations, [])

    def test_unverified_override_stops_the_session(self):
        game = Game()
        game.set_ai = lambda *args, **kwargs: {'effect_verified': False}
        with self.assertRaisesRegex(RuntimeError, 'not observed'):
            prepare_players(game, ['GER', 'ITA'], expected_date='1939.11.15.14')


if __name__ == '__main__':
    unittest.main()
