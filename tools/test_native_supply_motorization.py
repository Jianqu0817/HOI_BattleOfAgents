import unittest
from copy import deepcopy
from native_supply_motorization import prepare, adapt_result, setting_effect, NativeSupplyMotorization

class Contract(unittest.TestCase):
    def setUp(self):
        self.node = {'node_key': [17, 3], 'override_present': 0, 'motorization': 0,
                     'settings_field0_raw': 0, 'effective_present': 1, 'effective_motorization': 1}
        self.snapshot = {'ok': True, 'country': 'ITA', 'date_raw': 123, 'paused': True,
                         'played_ref': 40, 'scope': 'played_own_controlled_active_hubs_only', 'nodes': [self.node]}

    def test_payload_and_boundaries(self):
        intent = prepare(self.snapshot, self.node, 2, post=True)
        self.assertEqual(intent['payload'], 'normalPost ITA 123 17 3 0 0 0 1 1 2')
        self.assertFalse(intent['ready'])
        for target in (True, 3, -1):
            with self.assertRaises(ValueError): prepare(self.snapshot, self.node, target)
        altered = deepcopy(self.node); altered['node_key'] = [17]
        with self.assertRaises(ValueError): prepare(self.snapshot, altered, 2)

    def test_queue_is_not_effect_and_receipt_binding(self):
        intent = prepare(self.snapshot, self.node, 2, post=True)
        receipt = {'ok': True, 'country': 'ITA', 'date_raw': 123, 'before': self.node, 'target': 2,
                   'constructed_verified': True, 'can_execute': True, 'posted': True, 'queue_accepted': True}
        result = adapt_result(intent, receipt)
        self.assertEqual(result['status'], 'submitted')
        self.assertIsNone(result['actual_setting_changed']); self.assertIsNone(result['actual_supply_effect'])
        receipt['date_raw'] = 124
        self.assertEqual(adapt_result(intent, receipt)['status'], 'unknown')

    def test_readback_and_zero_restoration(self):
        intent = prepare(self.snapshot, self.node, 2)
        after = deepcopy(self.snapshot); after['nodes'][0].update(override_present=1, motorization=2)
        result = setting_effect(intent, after)
        self.assertTrue(result['actual_setting_changed']); self.assertIsNone(result['actual_supply_effect'])
        restore = prepare(after, after['nodes'][0], 0)
        self.assertTrue(setting_effect(restore, self.snapshot)['target_setting_observed'])
        self.assertEqual(setting_effect(restore, self.snapshot)['after']['override_present'], 0)

    def test_sdk_preserves_request_id(self):
        class Game:
            def call(inner, operation, payload, request_id):
                self.assertEqual(operation, 'native_supply_motorization_exp_v1')
                self.assertEqual(request_id, 'one-request')
                return {'ok': False}
        api = NativeSupplyMotorization(Game()); intent = prepare(self.snapshot, self.node, 1)
        self.assertEqual(api.execute(intent, request_id='one-request')['status'], 'rejected')
        intent['payload'] += ' altered'
        with self.assertRaises(ValueError): api.execute(intent, request_id='two-request')

if __name__ == '__main__': unittest.main()
