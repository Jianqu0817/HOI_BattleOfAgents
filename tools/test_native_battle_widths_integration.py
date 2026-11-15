"""Opt-in collector through frozen own-query, using actual native width receipts."""
import copy
import json
from pathlib import Path
import unittest

from native_information_requests import collect_country, validate_queries
from native_information import information_from_parsed, frozen_query, information_brief, IDENTITY
from own_battle_information import OPERATION
from test_native_information import observed


class BattleWidthsIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.actual = json.loads((Path(__file__).parent / 'fixtures/own_battle_information_60793842.json').read_text(encoding='utf-8'))['native']
        self.calls = []

    def collect(self, country='ITA', targets=None):
        def call(op, wire):
            self.calls.append((op, wire))
            return copy.deepcopy(self.actual[country])
        return collect_country(call, country, 60793842, targets or {})

    def observation(self, tag='ITA', inputs=None):
        save = {'date': '1939.12.8.19', 'countries': {tag: {'units': {'division': []}}}, 'combat': {'land_combat': []}}
        info = information_from_parsed(save, tag, native_snapshot={'date': save['date'], 'date_raw': 60793842}, **(inputs or {}))
        own = observed()
        own.update(country=tag, date=save['date'], date_raw=60793842, divisions=[], information_context=info)
        return own

    def query(self, own, **fields):
        return frozen_query(own, {k: own[k] for k in IDENTITY}, {'collection': 'native_battle_widths', **fields})

    def test_default_and_false_add_no_rpc_or_brief_collection(self):
        self.assertEqual(self.collect(), {})
        self.assertEqual(self.collect(targets={'battle_widths': False}), {})
        self.assertEqual(self.calls, [])
        self.assertNotIn('native_battle_widths', information_brief(self.observation())['query_index'])

    def test_actual_five_widths_are_paginated_not_dumped_into_default_brief(self):
        inputs = self.collect(targets={'battle_widths': True})
        self.assertEqual(self.calls, [(OPERATION, 'list ITA 60793842')])
        own = self.observation(inputs=inputs)
        page = self.query(own, limit=2)
        self.assertEqual((page['total'], page['next_offset']), (5, 2))
        self.assertEqual([r['actual_combat_width'] for r in page['rows']], [70, 100])
        self.assertEqual(self.query(own, province_id=9738)['rows'][0]['actual_combat_width'], 125)
        brief = information_brief(own)
        self.assertEqual(brief['query_index']['native_battle_widths'], {'total': 5, 'availability': 'available'})
        self.assertNotIn('actual_combat_width_raw', json.dumps(brief))

    def test_actual_empty_is_available_zero_not_unknown(self):
        own = self.observation('GER', self.collect('GER', {'battle_widths': True}))
        self.assertEqual(self.query(own)['availability'], 'available')
        self.assertEqual((self.query(own)['total'], self.query(own)['rows']), (0, []))

    def test_country_scope_is_applied_before_pagination(self):
        own = self.observation(inputs=self.collect(targets={'battle_widths': True}))
        own['information_context']['native_battle_widths'].insert(0, {'country': 'ENG', 'id': 'secret'})
        page = self.query(own, limit=1)
        self.assertEqual(page['total'], 5)
        self.assertEqual(page['rows'][0]['actual_combat_width'], 70)
        self.assertNotIn('secret', json.dumps(page))

    def test_invalid_request_or_receipt_never_becomes_frozen_data(self):
        with self.assertRaises(ValueError): validate_queries({'ITA': {'battle_widths': 1}}, ['ITA'])
        for change in ({'date_raw': 60793841}, {'country': 'ENG'}, {'scope': 'whole_world'}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                collect_country(lambda *_: dict(self.actual['ITA'], **change), 'ITA', 60793842, {'battle_widths': True})
        with self.assertRaises(ValueError):
            information_from_parsed({'date': '1939.12.8.19', 'countries': {'ITA': {}}}, 'ITA', battle_information_native=self.actual['ITA'])

    def test_extra_enemy_fields_do_not_transit_projection_and_stale_frozen_rows_fail(self):
        self.actual['ITA']['battles'][0]['enemy_strength'] = 99999
        own = self.observation(inputs=self.collect(targets={'battle_widths': True}))
        self.assertNotIn('enemy_strength', json.dumps(self.query(own)))
        own['information_context']['native_battle_widths'][0]['date_raw'] -= 1
        with self.assertRaises(ValueError): self.query(own)


if __name__ == '__main__':
    unittest.main()
