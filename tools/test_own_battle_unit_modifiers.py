import copy
import json
from pathlib import Path
import unittest
from own_battle_unit_modifiers import (OPERATION, SCHEMA, SOURCE, SCOPE,
    modifier_rows, collect_country)


class UnitModifierTests(unittest.TestCase):
    def raw(self):
        return {'ok': True, 'schema': SCHEMA, 'source': SOURCE, 'scope': SCOPE,
                'country': 'ITA', 'date_raw': 123, 'paused': True, 'fixed_point_scale': 100000,
                'units': [{'unit_handle': '0x100001269', 'battle_handle': '0x20000003e',
                           'province_id': 778, 'role': 'attacker',
                           'cache_attribution': 'single_current_battle',
                           'modifiers': {'weather': None, 'supply': None,
                               'terrain': {'engine_modifier_id': 27, 'key': 'BM_TERRAIN',
                                           'attack_delta_raw': -25000, 'defence_delta_raw': 0}}}]}

    def test_real_native_29_own_units_null_weather_and_independent_raws(self):
        fixture = json.loads((Path(__file__).parent / 'fixtures' /
            'own_battle_unit_modifiers_60793850.json').read_text(encoding='utf-8'))
        rows = modifier_rows(fixture['native']['ITA'], 'ITA', 60793850)
        self.assertEqual(len(rows), 29)
        self.assertEqual(modifier_rows(fixture['native']['GER'], 'GER', 60793850), [])
        self.assertTrue(all(r['cache_attribution'] == 'single_current_battle' for r in rows))
        self.assertTrue(all(r['modifiers']['weather'] is None for r in rows))
        terrains = [r['modifiers']['terrain'] for r in rows if r['modifiers']['terrain'] is not None]
        supplies = [r['modifiers']['supply'] for r in rows if r['modifiers']['supply'] is not None]
        self.assertEqual(len(terrains), 12)
        self.assertEqual(len(supplies), 24)
        self.assertEqual({(v['attack_delta_raw'], v['defence_delta_raw']) for v in terrains},
                         {(-60000, -60000), (-58571, -58571), (-50000, -50000), (10000, 10000)})
        self.assertIn((-22683, -9721),
                      {(v['attack_delta_raw'], v['defence_delta_raw']) for v in supplies})
        self.assertTrue(all(r['observed_date_raw'] == 60793850 and
                            r['computed_date_raw'] is None for r in rows))

    def test_percentage_and_zero_vs_unknown_and_whitelist(self):
        raw = self.raw(); raw['units'][0]['enemy'] = 999
        before = copy.deepcopy(raw)
        rows = modifier_rows(raw, 'ITA', 123)
        terrain = rows[0]['modifiers']['terrain']
        self.assertEqual(terrain['attack_delta'], -0.25)
        self.assertEqual(terrain['attack_delta_percent'], -25)
        self.assertEqual(terrain['defence_delta_raw'], 0)
        self.assertIsNone(rows[0]['modifiers']['weather'])
        self.assertNotIn('enemy', rows[0])
        self.assertEqual(raw, before)

    def test_own_empty_and_multibattle_unsupported(self):
        raw = self.raw(); raw['units'] = []
        self.assertEqual(modifier_rows(raw, 'ITA', 123), [])
        raw = self.raw(); row = raw['units'][0]
        row['cache_attribution'] = 'unsupported_multiple_current_battles'
        row['modifiers'] = {'weather': None, 'terrain': None, 'supply': None}
        self.assertIsNone(modifier_rows(raw, 'ITA', 123)[0]['modifiers']['terrain'])
        row['modifiers']['terrain'] = self.raw()['units'][0]['modifiers']['terrain']
        with self.assertRaises(ValueError): modifier_rows(raw, 'ITA', 123)

    def test_context_identity_and_numeric_bool_rejected(self):
        for key, value in [('country', 'GER'), ('date_raw', 124), ('date_raw', True),
                           ('paused', False), ('source', 'simulation'), ('fixed_point_scale', True)]:
            raw = self.raw(); raw[key] = value
            with self.assertRaises(ValueError): modifier_rows(raw, 'ITA', 123)
        for key, value in [('engine_modifier_id', 28), ('attack_delta_raw', True),
                           ('defence_delta_raw', None), ('key', 'BM_WEATHER')]:
            raw = self.raw(); raw['units'][0]['modifiers']['terrain'][key] = value
            with self.assertRaises(ValueError): modifier_rows(raw, 'ITA', 123)

    def test_duplicate_handles_rejected_and_alias_accepted(self):
        raw = self.raw(); self.assertEqual(len(modifier_rows(raw, 'ITA', 123)), 1)
        raw['units'].append(copy.deepcopy(raw['units'][0]))
        with self.assertRaises(ValueError): modifier_rows(raw, 'ITA', 123)

    def test_sdk_one_call(self):
        calls = []
        def call(operation, payload):
            calls.append((operation, payload)); return self.raw()
        self.assertEqual(len(collect_country(call, 'ITA', 123)), 1)
        self.assertEqual(calls, [(OPERATION, 'list ITA 123')])


if __name__ == '__main__': unittest.main()
