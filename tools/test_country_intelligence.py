import copy
import json
from pathlib import Path
import unittest

from country_intelligence import OPERATION, intelligence_rows
from native_information_requests import collect_country, validate_queries
from native_information import information_from_parsed, frozen_query, information_brief, IDENTITY
from test_native_information import observed


class CountryIntelligenceTests(unittest.TestCase):
    def setUp(self):
        self.records = json.loads((Path(__file__).parent / 'fixtures/country_intelligence_60793855.json').read_text(encoding='utf8'))

    def own(self, inputs=None):
        parsed = {'date': '1939.12.9.8', 'countries': {'ITA': {'units': {'division': []}}}}
        info = information_from_parsed(parsed, 'ITA', native_snapshot={'date': parsed['date'], 'date_raw': 60793855}, **(inputs or {}))
        own = observed()
        own.update(country='ITA', date=parsed['date'], date_raw=60793855, information_context=info, divisions=[])
        return own

    def query(self, own, **fields):
        return frozen_query(own, {k: own[k] for k in IDENTITY}, {'collection': 'native_country_intelligence', **fields})

    def test_actual_observer_specific_ranges_are_engine_values_not_shared_truth(self):
        ita = intelligence_rows([self.records['ITA_ENG']], 'ITA', 60793855)[0]
        ger = intelligence_rows([self.records['GER_ENG']], 'GER', 60793855)[0]
        self.assertEqual((ita['army_intel_raw'], ita['army_intel_percent']), (21147, 21.147))
        self.assertEqual(ita['division_count'], {'availability': 'known_range', 'lower': 53, 'upper': 173})
        self.assertEqual(ger['division_count'], {'availability': 'known_range', 'lower': 71, 'upper': 157})
        self.assertNotEqual(ita['army_intel_raw'], ger['army_intel_raw'])
        self.assertIsNone(ita['computed_date_raw'])
        self.assertEqual(intelligence_rows([self.records['ITA_ITA']], 'ITA', 60793855)[0]['division_count']['lower'], 73)

    def test_unknown_zero_whitelist_and_bad_permissions(self):
        raw = copy.deepcopy(self.records['ITA_ENG'])
        raw.update(army_intel_raw=None, true_total=12345, enemy_units=['secret'])
        raw['division_count'] = dict(availability='unknown_insufficient_intel', lower=None, upper=None)
        row = intelligence_rows([raw], 'ITA', 60793855)[0]
        self.assertIsNone(row['army_intel'])
        self.assertNotIn('secret', json.dumps(row))
        self.assertNotIn('true_total', row)
        raw['division_count']['lower'] = 12345
        with self.assertRaises(ValueError): intelligence_rows([raw], 'ITA', 60793855)
        raw['division_count'] = dict(availability='known_range', lower=0, upper=0)
        self.assertEqual(intelligence_rows([raw], 'ITA', 60793855)[0]['division_count']['upper'], 0)

    def test_default_and_empty_selection_add_no_rpc_or_default_details(self):
        calls = []
        self.assertEqual(collect_country(lambda *x: calls.append(x), 'ITA', 60793855, {}), {})
        empty = collect_country(lambda *x: calls.append(x), 'ITA', 60793855, {'country_intelligence_targets': []})
        self.assertEqual(calls, [])
        self.assertNotIn('native_country_intelligence', information_brief(self.own())['query_index'])
        self.assertEqual((self.query(self.own(empty))['availability'], self.query(self.own(empty))['total']), ('available', 0))

    def test_capture_inputs_query_identity_pagination_and_actor_filter(self):
        calls = []
        def call(op, wire):
            calls.append((op, wire))
            return copy.deepcopy(self.records['ITA_' + wire.split()[2]])
        targets = {'country_intelligence_targets': ['ENG', 'ITA']}
        inputs = collect_country(call, 'ITA', 60793855, targets)
        self.assertEqual(calls, [(OPERATION, 'read ITA ENG 60793855'), (OPERATION, 'read ITA ITA 60793855')])
        own = self.own(inputs)
        own['information_context']['native_country_intelligence'].insert(0, {'country': 'GER', 'id': 'private-other-view'})
        page = self.query(own, limit=1)
        self.assertEqual((page['total'], page['next_offset'], page['rows'][0]['id']), (2, 1, 'ENG'))
        self.assertNotIn('private-other-view', json.dumps(page))
        brief = information_brief(own)
        self.assertEqual(brief['query_index']['native_country_intelligence']['total'], 2)
        self.assertNotIn('"lower"', json.dumps(brief))
        self.assertNotIn('army_intel_raw', json.dumps(brief))
        wrong = {k: own[k] for k in IDENTITY}; wrong['country'] = 'GER'
        with self.assertRaises(ValueError): frozen_query(own, wrong, {'collection': 'native_country_intelligence'})

    def test_invalid_targets_and_stale_wrong_backend_reject(self):
        for values in ('ENG', ['eng'], ['ENG', 'ENG'], [True], ['ENG'] * 17):
            with self.subTest(values=values), self.assertRaises(ValueError):
                validate_queries({'ITA': {'country_intelligence_targets': values}}, ['ITA'])
        for change in ({'country': 'GER'}, {'date_raw': 60793854}, {'schema': 'iron.native-country-intelligence.v1'}, {'army_intel_raw': True}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                intelligence_rows([dict(self.records['ITA_ENG'], **change)], 'ITA', 60793855)
        with self.assertRaises(ValueError): intelligence_rows([self.records['ITA_ENG']] * 2, 'ITA', 60793855)
        inputs = {'country_intelligence_native': [self.records['ITA_ENG']]}
        own = self.own(inputs); own['information_context']['native_country_intelligence'][0]['date_raw'] -= 1
        with self.assertRaises(ValueError): self.query(own)


if __name__ == '__main__': unittest.main()
