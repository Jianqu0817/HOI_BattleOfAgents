from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

import native_air_navy_actions as sea_air
import native_supply_allies_actions as allies


class AlliedSupplyActionsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.base = {'date': '1939.12.19.14', 'logistics_requested': True,
                     'supply_system_2': {'countries': {'ENG': {'settings': {'node': [{
                         'id': {'__items__': [1269, 3]}, 'data': {'disabled': False}}]}}}}}
        self.state = {'ok': True, 'operation': allies.OPERATION, 'country': 'ENG', 'date_raw': 60794101,
                      'paused': True, 'played': True, 'scope': allies.SCOPE,
                      'nodes': [{'node_key': [385, 2], 'disabled_for_allies': False},
                                {'node_key': [1269, 3], 'disabled_for_allies': False}]}
        caps = {'operation': allies.OPERATION, 'experimental': False, 'ready': True, 'abi_ready': True,
                'live_validated': True, 'normal_command_queue': True, 'supply_allies_set': True}
        self.block = {'state': self.state, 'capabilities': caps, 'private_evidence':
                      allies.write_evidence(self.base, 'ENG', 60794101, self.tmp / 'base.json')}

    def test_proposal_receipt_and_same_node_conflict(self):
        args = sea_air.bind(allies.KIND, {'node_key': [385, 2], 'enabled': False},
                            self.block, 'ENG', 60794101)
        self.assertEqual(sea_air.payload('ENG', allies.KIND, args, build=True),
                         (allies.OPERATION, 'build ENG 60794101 385 2 0 1'))
        self.assertEqual(sea_air.resources(allies.KIND, args), sea_air.resources(sea_air.SUPPLY, args))
        quote = {'ok': True, 'operation': allies.OPERATION, 'country': 'ENG', 'date_raw': 60794101,
                 'before': self.state['nodes'][0], 'target_disabled_for_allies': True,
                 'constructed_verified': True, 'can_execute': True,
                 'posted': False, 'queue_accepted': False, 'actual_setting_changed': None}
        self.assertTrue(allies.matches_receipt(args, quote, posted=False))
        self.assertFalse(allies.matches_receipt(args, dict(quote, before=self.state['nodes'][1]), posted=False))
        self.assertFalse(allies.matches_receipt(args, dict(quote, target_disabled_for_allies=False), posted=False))

    def test_saved_default_wrapper_and_real_unrelated_change(self):
        args = allies.bind({'node_key': [385, 2], 'enabled': False}, self.block, 'ENG', 60794101)
        fresh = deepcopy(self.base)
        nodes = fresh['supply_system_2']['countries']['ENG']['settings']['node']
        nodes.append({'id': {'__items__': [385, 2]}, 'data': {'disabled': True, 'motorization_level': {}}})
        self.assertTrue(allies.saved_checks(args, fresh)['verified'])
        nodes[-1]['data']['motorization_level'] = {'ENG': 2}
        self.assertFalse(allies.saved_checks(args, fresh)['checks']['selected_other_settings'])

    def test_independent_effect_fails_with_foreign_or_unselected_changes(self):
        args = allies.bind({'node_key': [1269, 3], 'enabled': False}, self.block, 'ENG', 60794101)
        current = deepcopy(self.state)
        current['nodes'][1]['disabled_for_allies'] = True
        self.assertTrue(allies.effect(args, current))
        self.assertTrue(allies.effect(args, dict(current, date_raw=60794102),
                                      after_clock=True, verified_target=allies.retention_target(args)))
        current['nodes'][0]['disabled_for_allies'] = True
        self.assertFalse(allies.effect(args, current))
        self.assertFalse(allies.effect(args, dict(current, country='GER')))

    def test_no_op_and_foreign_key_cannot_be_sealed(self):
        for key, value in (([385, 2], True), ([6521, 2], False), ([385, 2], 0)):
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                allies.bind({'node_key': key, 'enabled': value}, self.block, 'ENG', 60794101)


if __name__ == '__main__':
    unittest.main()
