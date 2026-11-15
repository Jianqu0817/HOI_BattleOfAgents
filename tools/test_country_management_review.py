"""Focused independent review of CM information wiring; no game connection."""
import copy
import json
import unittest

from country_management import build_country_management
from native_information import frozen_query, information_brief, IDENTITY


def observation(management=None):
    info = {'country': 'ITA', 'date': '1939.11.18.14',
            'resources': {'fuel': {'amount': 12, 'capacity': 30},
                          'equipment_stockpile': [{'equipment_id': 70, 'amount': 4}]},
            'economy': {'research_slot_count': 4, 'production_lines': []}}
    if management is not None:
        info['country_management'] = management
    return {'match_id': 'review', 'turn_id': 1, 'country': 'ITA',
            'date': '1939.11.18.14', 'observation_id': 'frozen-review',
            'divisions': [], 'information_context': info}


def query(own, collection, **kwargs):
    return frozen_query(own, {k: own[k] for k in IDENTITY}, {'collection': collection, **kwargs})


class CountryManagementInformationReview(unittest.TestCase):
    def test_original_collections_preserve_meaning_with_cm(self):
        management = build_country_management({'date': '1939.11.18.14', 'countries': {'ITA': {}}}, 'ITA')
        bare, enriched = observation(), observation(management)
        for collection in ('units', 'battles', 'theaters', 'resources', 'equipment', 'air', 'air_inventory', 'navy', 'economy', 'actions'):
            with self.subTest(collection=collection):
                self.assertEqual(query(bare, collection), query(enriched, collection))

    def test_country_and_date_binding_reject_mismatched_cm(self):
        management = {'country': 'ITA', 'date': '1939.11.18.14', 'summary': {}, 'query_collections': {}}
        for key, wrong in [('country', 'GER'), ('date', '1939.11.19.14')]:
            own = observation({**management, key: wrong})
            with self.subTest(key=key), self.assertRaises(ValueError):
                information_brief(own)
            with self.subTest(key=key), self.assertRaises(ValueError):
                query(own, 'resources')

    def test_own_scope_before_pagination_and_only_summary_in_brief(self):
        management = {'country': 'ITA', 'date': '1939.11.18.14',
                      'summary': {'political_power': 5}, 'raw': {'secret': 'FULL_RAW_MARKER'},
                      'query_collections': {'ideas': [
                          {'country': 'GER', 'id': 'secret', 'raw': 'ENEMY_MARKER'},
                          {'country': 'ITA', 'id': 'a', 'raw': 'DETAIL_MARKER'},
                          {'country': 'ITA', 'id': 'b'}]}}
        own = observation(management)
        page = query(own, 'management_ideas', limit=1)
        self.assertEqual([r['id'] for r in page['rows']], ['a'])
        self.assertEqual((page['total'], page['next_offset']), (2, 1))
        brief = information_brief(own)
        self.assertEqual(brief['country_management'], {'political_power': 5})
        for marker in ('FULL_RAW_MARKER', 'DETAIL_MARKER', 'ENEMY_MARKER'):
            self.assertNotIn(marker, json.dumps(brief))
        page['rows'][0]['id'] = 'changed'
        self.assertEqual(management['query_collections']['ideas'][1]['id'], 'a')

    def test_missing_resource_shortage_data_is_not_zero_or_available_empty(self):
        missing = build_country_management({'date': '1939.11.18.14', 'countries': {'ITA': {}}}, 'ITA')
        self.assertIsNone(missing['summary']['resource_shortage_lines'])
        self.assertIsNone(missing['query_collections']['resource_shortages'])
        page = query(observation(missing), 'management_resource_shortages')
        self.assertEqual(page['availability'], 'unknown')
        self.assertIsNone(page['total'])

    def test_missing_and_explicit_empty_sources_remain_distinct(self):
        missing = build_country_management({'countries': {'ITA': {}}}, 'ITA')
        empty = build_country_management({'countries': {'ITA': {'politics': {'ideas': []}, 'resources': {}, 'focus_tree': 't'}}}, 'ITA',
                                         static_index={'focus_trees': {'t': {'focuses': {}}}, 'technologies': {}})
        for collection in ('ideas', 'focus_static_options', 'resource_observations', 'technology_static_catalog'):
            with self.subTest(collection=collection):
                self.assertIsNone(missing['query_collections'][collection])
                self.assertEqual(empty['query_collections'][collection], [])

    def test_partial_shortages_keep_evidence_but_not_complete_count(self):
        line = {'id': {'id': 1, 'type': 56}, 'resources': {'__items__': [{'resource': 'steel', 'need': 2}]}}
        own = {'production': {'military_lines': [line, {'id': {'id': 2, 'type': 56}}], 'naval_lines': []}}
        result = build_country_management({'countries': {'ITA': own}}, 'ITA')
        self.assertEqual(len(result['resources']['production_shortages']), 1)
        self.assertEqual(result['resources']['production_shortages_status'], 'partial_or_unknown')
        self.assertIsNone(result['summary']['resource_shortage_lines'])
        self.assertIsNone(result['query_collections']['resource_shortages'])

    def test_missing_variant_handle_never_matches_unidentified_equipment(self):
        parsed = {'countries': {'ITA': {'production': {'military_lines': [{}]}}},
                  'equipments': {'other': [{'name': 'UNIDENTIFIED_OTHER_COUNTRY'},
                                           {'id': {'id': 2}, 'name': 'PARTIAL_HANDLE_OTHER_COUNTRY'}]}}
        result = build_country_management(parsed, 'ITA')
        self.assertIsNone(result['production']['military_lines'][0]['equipment'])
        self.assertNotIn('OTHER_COUNTRY', json.dumps(result))

    def test_full_technology_catalog_is_queryable_not_in_summary(self):
        static = {'technologies': {'known': {'raw': 'STATIC_DETAIL_MARKER'}, 'future': {'raw': 'FUTURE_DETAIL_MARKER'}},
                  'names': {'known': 'Known', 'future': 'Future'}}
        result = build_country_management({'date': '1939.11.18.14', 'countries': {'ITA': {}}}, 'ITA', static_index=static)
        own = observation(result)
        page = query(own, 'management_technology_static_catalog', ids=['future'])
        self.assertEqual(page['total'], 1)
        self.assertEqual(page['rows'][0]['id'], 'future')
        self.assertEqual(page['rows'][0]['availability'], 'not_engine_verified')
        self.assertNotIn('FUTURE_DETAIL_MARKER', json.dumps(information_brief(own)))

    def test_explicit_empty_resource_queues_can_report_zero(self):
        own = {'production': {'military_lines': [], 'naval_lines': []}}
        management = build_country_management({'date': '1939.11.18.14', 'countries': {'ITA': own}}, 'ITA')
        self.assertEqual(management['summary']['resource_shortage_lines'], 0)
        self.assertEqual(management['query_collections']['resource_shortages'], [])


if __name__ == '__main__':
    unittest.main()
