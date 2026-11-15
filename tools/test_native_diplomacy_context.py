"""Frozen recipient inbox isolation and optional native capture."""
import copy
import unittest
import tempfile
from unittest.mock import patch

from native_diplomacy_context import OPERATION, inbox, summary


def block():
    return {'country': 'ITA', 'country_index': 16,
            'capabilities': {'operation': OPERATION, 'ready': True, 'abi_ready': True,
                             'supported_action_types': ['ask_military_access']},
            'inbox': {'ok': True, 'kind': 'recipient_private_diplomacy_inbox',
                      'recipient_index': 16, 'played_index': 16, 'date_raw': 100, 'paused': True,
                      'native_count': 2, 'unqualified_count': 1,
                      'requests': [{'incoming_handle': '0x123', 'action_handle': '0x456',
                                    'action_type': 'ask_military_access', 'from_index': 4, 'to_index': 16,
                                    'from_tag': None, 'from_tag_known': False,
                                    'to_tag': 'ITA', 'to_tag_known': True,
                                    'private_terms_scope': 'recipient_only'}]}}


class DiplomaticContextTests(unittest.TestCase):
    def test_known_index_and_unknown_optional_tag_preserve_inbox(self):
        source = block()
        raw = inbox(source, 'ITA', 100, 16)
        raw['requests'].clear()
        self.assertEqual(len(source['inbox']['requests']), 1)
        brief = summary(source, 'ITA', 100)
        self.assertEqual(brief['supported_request_count'], 1)
        self.assertEqual(brief['other_native_request_count'], 1)
        self.assertFalse(brief['reply_action_available'])
        self.assertFalse(brief['all_action_types_complete'])

    def test_wrong_recipient_date_capability_and_inventory_reject(self):
        for section, key, value in [('inbox', 'played_index', 4), ('inbox', 'recipient_index', 4),
                                    ('inbox', 'date_raw', 101), ('inbox', 'native_count', 3),
                                    ('capabilities', 'ready', False)]:
            with self.subTest(key=key):
                source = block(); source[section][key] = value
                with self.assertRaises(ValueError): inbox(source, 'ITA', 100, 16)
        with self.assertRaises(ValueError): inbox(block(), 'SWE', 100, 4)
        source = block(); source['inbox']['requests'][0]['to_index'] = 4
        with self.assertRaises(ValueError): inbox(source, 'ITA', 100)

    def test_frozen_queries_are_private_and_paginated(self):
        from test_native_observation import observe
        from native_information import frozen_query
        from native_observation import IDENTITY
        own = observe('ITA')
        own['diplomacy_native'] = block()
        query = {'collection': 'native_diplomacy_inbox', 'limit': 1}
        result = frozen_query(own, {key: own[key] for key in IDENTITY}, query)
        self.assertEqual(result['total'], 1)
        self.assertEqual(result['rows'][0]['from_index'], 4)
        selected = frozen_query(own, {key: own[key] for key in IDENTITY},
                                {**query, 'ids': ['0x123'], 'action_type': 'ask_military_access'})
        self.assertEqual(selected['total'], 1)
        self.assertEqual(frozen_query(own, {key: own[key] for key in IDENTITY},
                                     {**query, 'action_type': 'other'})['total'], 0)
        other = copy.deepcopy(own); other['country'] = 'GER'
        with self.assertRaises(ValueError): frozen_query(other, {key: other[key] for key in IDENTITY}, query)

    def test_capture_reads_only_current_recipient_and_restores_player(self):
        from test_native_capture import FakeGame
        from native_capture import capture
        class Game(FakeGame):
            def call(self, op, payload, **kwargs):
                self.calls.append((op, payload, self.current))
                self.assert_operation(op)
                if payload == 'status': return block()['capabilities']
                tag = payload.split()[-1]
                if self.current != tag: raise AssertionError('private inbox read without selecting recipient')
                raw = copy.deepcopy(block()['inbox'])
                raw.update(date_raw=60762795, recipient_index=1 if tag == 'AUS' else 2,
                           played_index=1 if tag == 'AUS' else 2)
                if tag == 'AUS': raw.update(requests=[], native_count=0, unqualified_count=0)
                else: raw['requests'][0].update(to_index=2)
                return raw
            @staticmethod
            def assert_operation(op):
                if op != OPERATION: raise AssertionError(op)
        game = Game(); game.calls = []
        world = {'source': {}, 'states': {}, 'provinces': {}, 'public_wars': []}
        with tempfile.TemporaryDirectory() as folder, \
                patch('native_capture.read_world', return_value=world), \
                patch('native_events.read_pending', return_value={}):
            result = capture(game, ['AUS', 'ITA'], folder, 'test', 1, map_context={},
                             native_diplomacy_requests=True)
        self.assertEqual(game.current, 'AUS')
        self.assertEqual(result['observations']['AUS']['diplomacy_native']['inbox']['requests'], [])
        self.assertEqual(len(result['observations']['ITA']['diplomacy_native']['inbox']['requests']), 1)
        self.assertTrue(all(not payload.startswith(('post', 'step')) for _, payload, _ in game.calls))


if __name__ == '__main__': unittest.main()
