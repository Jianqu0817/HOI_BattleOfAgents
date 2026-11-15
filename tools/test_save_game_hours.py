"""Strict text-save chronology, separate from zero-based engine receipts."""
import unittest

from m0_probe import game_hours, save_game_hours
from native_information import information_from_parsed


class SaveGameHoursTests(unittest.TestCase):
    def test_save_midnight_is_one_hour_not_equal_or_twenty_five(self):
        self.assertEqual(save_game_hours('1939.12.7.24') + 1,
                         save_game_hours('1939.12.8.1'))
        for hour in range(1, 24):
            self.assertEqual(save_game_hours(f'1939.12.7.{hour}') + 1,
                             save_game_hours(f'1939.12.7.{hour + 1}'))

    def test_noleap_month_and_year_rollover(self):
        for before, after in (('1936.2.28.24', '1936.3.1.1'),
                              ('1939.4.30.24', '1939.5.1.1'),
                              ('1939.12.31.24', '1940.1.1.1')):
            with self.subTest(before=before):
                self.assertEqual(save_game_hours(before) + 1, save_game_hours(after))
        for bad in ('1936.2.29.1', '1939.4.31.1', '1939.13.1.1',
                    '1939.1.0.1', '1939.1.1.0', '1939.1.1.25'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                save_game_hours(bad)

    def test_original_clock_contract_is_unchanged(self):
        self.assertEqual(game_hours('1939.12.7.23') + 1, game_hours('1939.12.8.0'))
        self.assertEqual(game_hours('1936.2.28.0') + 24, game_hours('1936.3.1.0'))
        with self.assertRaises(ValueError):
            game_hours('1939.12.7.24')
        for hour in range(24):
            self.assertEqual(game_hours(f'1939.12.7.{hour}'),
                             save_game_hours(f'1939.12.7.{hour + 1}'))

    def test_information_previous_save_at_24_can_advance_to_next_day(self):
        parsed = {'date': '1939.12.7.24', 'countries': {'ITA': {'fuel_status': {'fuel': 100}}}}
        previous = information_from_parsed(parsed, 'ITA')
        parsed['date'] = '1939.12.8.1'
        parsed['countries']['ITA']['fuel_status']['fuel'] = 90
        current = information_from_parsed(parsed, 'ITA', previous=previous)
        self.assertEqual(current['resources']['fuel']['delta_since_previous'], -10)
        self.assertEqual(current['resources']['fuel']['comparison_date'], '1939.12.7.24')
        for date in ('1939.12.7.23', '1939.12.7.24'):
            parsed['date'] = date
            with self.subTest(date=date), self.assertRaisesRegex(ValueError, 'earlier and own-country'):
                information_from_parsed(parsed, 'ITA', previous=previous)
        parsed['date'] = '1939.12.8.0'
        with self.assertRaises(ValueError):
            information_from_parsed(parsed, 'ITA', previous=previous)


    def test_country_systems_previous_save_midnight_is_strict(self):
        from country_systems import build_country_systems
        previous = {'country': 'ITA', 'date': '1939.12.7.24'}
        parsed = {'date': '1939.12.8.1', 'countries': {'ITA': {}}}
        build_country_systems(parsed, 'ITA', previous_information=previous)
        for date in ('1939.12.7.23', '1939.12.7.24'):
            parsed['date'] = date
            with self.subTest(date=date), self.assertRaisesRegex(ValueError, 'earlier and own-country'):
                build_country_systems(parsed, 'ITA', previous_information=previous)
        parsed['date'] = '1939.12.8.1'
        with self.assertRaisesRegex(ValueError, 'earlier and own-country'):
            build_country_systems(parsed, 'ITA', previous_information=dict(previous, country='GER'))


if __name__ == '__main__':
    unittest.main()
