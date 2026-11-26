import unittest

import native_visible_contacts as contacts
from native_information import information_from_parsed, information_brief, query_bundle
from native_information_requests import collect_country


class VisibleLandContactsTest(unittest.TestCase):
    @staticmethod
    def record(province, date, amount, country='ENG'):
        return {'ok': True, 'schema': contacts.SCHEMA, 'country': country,
                'date_raw': date, 'province_id': province, 'source': contacts.SOURCE,
                contacts.LOWER_BOUND: amount}

    def test_not_visible_and_visible_without_contact_both_remain_unknown(self):
        history = contacts.project([self.record(51, 80, 6), self.record(52, 80, 2)], 'ENG', 80)
        # A later unknown observation is not a movement update or a count of zero.
        rows = contacts.project([self.record(51, 100, None), self.record(53, 100, None)], 'ENG', 100,
                                expected_provinces=[51, 53], previous={contacts.COLLECTION: history})
        self.assertEqual(rows[0]['availability'], 'unknown')
        self.assertIsNone(rows[0][contacts.LOWER_BOUND])
        self.assertEqual(rows[0]['last_confirmed'], {'date_raw': 80, contacts.LOWER_BOUND: 6})
        self.assertIsNone(rows[1]['last_confirmed'])
        later = contacts.project([self.record(51, 124, None)], 'ENG', 124, previous={contacts.COLLECTION: rows})
        self.assertEqual(later[0]['last_confirmed'], rows[0]['last_confirmed'])

    def test_new_positive_observation_replaces_history_but_cross_actor_does_not(self):
        old = contacts.project([self.record(51, 80, 6, country='GER')], 'GER', 80)
        hidden = contacts.project([self.record(51, 100, None)], 'ENG', 100, previous={contacts.COLLECTION: old})
        self.assertIsNone(hidden[0]['last_confirmed'])
        fresh = contacts.project([self.record(51, 124, 3)], 'ENG', 124, previous={contacts.COLLECTION: hidden})
        self.assertEqual(fresh[0]['last_confirmed'], {'date_raw': 124, contacts.LOWER_BOUND: 3})
        self.assertEqual(fresh[0]['availability'], 'observed')

    def test_explicit_capture_private_frozen_collection_and_allowlist(self):
        calls = []

        def call(op, wire):
            calls.append((op, wire))
            return dict(self.record(51, 100, 2), unexpected_hidden=['not projected'])

        data = collect_country(call, 'ENG', 100, {contacts.TARGETS: [51]})
        self.assertEqual(calls, [(contacts.OPERATION, 'province ENG 100 51')])
        native = {'date': '1936.1.1.0', 'date_raw': 100}
        info = information_from_parsed({'date': native['date'], 'countries': {'ENG': {}}}, 'ENG',
                                       native_snapshot=native, **data)
        observed = dict(match_id='prove-scope', country='ENG', observation_id='1', turn_id=1,
                        date=native['date'], date_raw=100, information_context=info)
        response = query_bundle(observed, [{'collection': contacts.COLLECTION, 'ids': [51]}])
        row = response['results'][0]['rows'][0]
        self.assertEqual(row[contacts.LOWER_BOUND], 2)
        self.assertNotIn('unexpected_hidden', row)
        self.assertEqual(information_brief(observed, 'decision')['land_contacts']['rows'][0][contacts.LOWER_BOUND], 2)
        self.assertNotIn('land_contacts', information_brief(observed, 'debrief'))

    def test_stale_wrong_actor_wrong_ids_and_zero_are_rejected(self):
        for row in (self.record(51, 99, 1), self.record(51, 100, 2, country='GER'),
                    self.record(52, 100, 2), self.record(51, 100, 0), self.record(51, 100, True)):
            with self.subTest(row=row), self.assertRaises(ValueError):
                contacts.project([row], 'ENG', 100, expected_provinces=[51])


if __name__ == '__main__':
    unittest.main()
