import copy
import json
from pathlib import Path
import unittest
from own_battle_information import (OPERATION, SOURCE, SCOPE, SCHEMA,
    list_payload, battle_information_rows, collect_country)


class BattleInformationTests(unittest.TestCase):
    def raw(self):
        return {'ok': True, 'schema': SCHEMA, 'country': 'ITA', 'date_raw': 123,
                'paused': True, 'source': SOURCE, 'scope': SCOPE,
                'fixed_point_scale': 100000,
                'battles': [{'battle_handle': '0x200000044', 'province_id': 778,
                             'actual_combat_width_raw': 7654321}]}

    def test_real_root_receipts_match_own_save_provinces_and_nonstatic_width(self):
        fixture = json.loads((Path(__file__).parent / 'fixtures' /
            'own_battle_information_60793842.json').read_text(encoding='utf-8'))
        own = fixture['own_saved_battles']
        rows = battle_information_rows(fixture['native']['ITA'], 'ITA', 60793842)
        self.assertEqual(len(rows), 5)
        self.assertEqual(battle_information_rows(fixture['native']['GER'], 'GER', 60793842), [])
        # This exact same-date fixture establishes the save/native identity match;
        # the SDK does not generally infer a saved battle_id from handle bits.
        self.assertEqual({int(r['battle_handle'], 16) >> 32: r['province_id'] for r in rows},
                         {r['battle_id']: r['province_id'] for r in own})
        self.assertEqual({r['province_id']: r['actual_combat_width'] for r in rows},
                         {770: 70, 11891: 100, 9738: 125, 778: 50, 7912: 125})
        bases = fixture['static_base_width_comparison_only']
        by_province = {r['province_id']: r for r in rows}
        mountain_widths = {by_province[r['province_id']]['actual_combat_width']
                           for r in own if r['terrain'] == 'mountain'}
        self.assertEqual(mountain_widths, {50, 100, 125})
        self.assertGreater(max(mountain_widths), bases['mountain'])
        self.assertTrue(all(r[k] is None for r in rows for k in
                            ('weather_modifier', 'terrain_modifier', 'supply_modifier')))

    def test_getter_raw_conversion_and_no_enemy_propagation(self):
        raw = self.raw()
        raw['battles'][0]['enemy_strength'] = 999
        before = copy.deepcopy(raw)
        out = battle_information_rows(raw, 'ITA', 123)
        self.assertEqual(out[0]['actual_combat_width'], 76.54321)
        self.assertEqual(out[0]['actual_combat_width_raw'], 7654321)
        self.assertNotIn('enemy_strength', out[0])
        self.assertIsNone(out[0]['weather_modifier'])
        self.assertEqual(raw, before)

    def test_empty_country_is_success(self):
        raw = self.raw(); raw['battles'] = []
        self.assertEqual(battle_information_rows(raw, 'ITA', 123), [])

    def test_binding_rejects_bool_dates_source_and_scale(self):
        for key, value in [('country', 'GER'), ('date_raw', 124), ('date_raw', True),
                           ('paused', False), ('fixed_point_scale', 1),
                           ('source', 'static_base_width'), ('scope', 'all_battles')]:
            with self.subTest(key=key, value=value):
                raw = self.raw(); raw[key] = value
                with self.assertRaises(ValueError):
                    battle_information_rows(raw, 'ITA', 123)

    def test_duplicate_identity_and_invalid_values(self):
        raw = self.raw(); raw['battles'].append(copy.deepcopy(raw['battles'][0]))
        with self.assertRaises(ValueError): battle_information_rows(raw, 'ITA', 123)
        for key, value in [('actual_combat_width_raw', True),
                           ('actual_combat_width_raw', -1), ('actual_combat_width_raw', None),
                           ('province_id', True), ('battle_handle', '0x44')]:
            raw = self.raw(); raw['battles'][0][key] = value
            with self.assertRaises(ValueError): battle_information_rows(raw, 'ITA', 123)

    def test_sdk_uses_one_fresh_explicit_call(self):
        calls = []
        def call(operation, payload):
            calls.append((operation, payload)); return self.raw()
        self.assertEqual(len(collect_country(call, 'ITA', 123)), 1)
        self.assertEqual(calls, [(OPERATION, 'list ITA 123')])
        for country, date in [('ita', 123), ('ITA', True), ('ITA', 0)]:
            with self.assertRaises(ValueError): list_payload(country, date)


if __name__ == '__main__': unittest.main()
