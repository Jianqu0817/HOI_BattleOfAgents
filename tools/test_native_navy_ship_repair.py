from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import native_navy_ship_repair as a


class SingleShipRepairTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir_ = Path(tmp.name)
        self.own = 'GER'
        self.date = 60794134
        self.parent, self.child, self.fleet = ('0xa7c0000003d', '0x16970000003d', '0x123e0000003d')
        self.ship, self.sibling = ('0xb5400000033', '0x4100000033')
        self.base = dict(ok=True, operation=a.OPERATION, country=self.own, date_raw=self.date,
            paused=True, played=True, scope=a.SCOPE, tasks=[dict(handle=self.parent, fleet_handle=self.fleet,
                location=241, repair_state=0, repair_parent=None, repair_target=0, nearby_port=241,
                ships=[dict(handle=self.ship, hp_raw=1010970, max_hp_raw=2250000, damage_raw=0),
                       dict(handle=self.sibling, hp_raw=2250000, max_hp_raw=2250000, damage_raw=0)])])
        self.saved = {'date':'1939.12.20.23', 'countries': {'GER': {'units': {'fleet': {
            'id': {'id':4670, 'type':61}, 'task_force': {'id': {'id':2684, 'type':61},
                'logical_country':'GER', 'location':241, 'ship': [
                    {'id':{'id':2900, 'type':51}, 'strength':10.1097},
                    {'id':{'id':65, 'type':51}, 'strength':22.5}]}}}}}}
        self.block = {'state': self.base, 'private_evidence': a.write_evidence(
            self.saved, self.own, self.date, self.dir_/'before.json')}
        self.args = self.bind(self.ship)
        self.observed = deepcopy(self.base)
        old = self.observed['tasks'][0]
        old['nearby_port'] = 0
        self.observed['tasks'].append(dict(handle=self.child, fleet_handle=self.fleet, location=241,
            repair_state=1, repair_parent=self.parent, repair_target=241, nearby_port=0,
            ships=[old['ships'].pop(0)]))

    def bind(self, ship):
        return a.bind({'task_force_handle': self.parent, 'ship_handle': ship}, self.block, self.own, self.date)

    def test_only_damaged_exact_child_ships_form_normal_candidate(self):
        self.assertEqual(a.payload(self.own, self.args, build=True)[1],
                         f'build GER {self.date} {self.fleet} {self.parent} {self.ship} 1010970 241 normal')
        for key in (self.sibling, '0x15900000033'):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.bind(key)
        self.assertEqual([x['ship_handle'] for x in a.collections(self.block, self.own, self.date)], [self.ship])

    def test_native_and_same_date_save_conserve_all_ship_identities(self):
        self.assertTrue(a.effect(self.args, self.observed))
        target = a.retention_target(self.args, self.observed)
        self.assertEqual(target, {'handle':self.child, 'parent':self.parent, 'fleet':self.fleet,
                                  'ship':self.ship, 'port':241})
        fresh = deepcopy(self.saved)
        fleet = fresh['countries'][self.own]['units']['fleet']
        parent = fleet['task_force']
        ship = parent['ship'].pop(0)
        fleet['task_force'] = [parent, {'id':{'id':5783,'type':61}, 'logical_country':self.own,
                                  'location':241,'repair_parent':{'id':2684,'type':61},'repair_target':241,
                                  'ship':ship}]
        self.assertTrue(a.saved_checks(self.args, fresh, observed=self.observed)['verified'])
        ship['strength'] = 10.2097
        self.assertFalse(a.saved_checks(self.args, fresh, observed=self.observed)['verified'])
        later = dict(deepcopy(self.observed), date_raw=self.date + 1)
        later['tasks'][1]['ships'][0]['hp_raw'] += 10000
        self.assertTrue(a.effect(self.args, later, after_clock=True, verified_target=target))
        later['tasks'][1]['repair_parent'] = '0x13370000003d'
        self.assertFalse(a.effect(self.args, later, after_clock=True, verified_target=target))
