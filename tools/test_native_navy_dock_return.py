from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import native_navy_dock_return as repair


class DetachedDockReturnTests(unittest.TestCase):
    child, parent, ship, other = '0x16cb0000003d', '0xdb0000003d', '0xa700000033', '0xeb00000033'
    fleet, date, port, country = '0xda0000003d', 60794206, 9458, 'ENG'

    def setUp(self):
        self.dir = TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        ship = dict(handle=self.ship, hp_raw=568861, max_hp_raw=2500000, damage_raw=0)
        other = dict(handle=self.other, hp_raw=2500000, max_hp_raw=2500000, damage_raw=0)
        shared = dict(fleet_handle=self.fleet, location=self.port, mission=0, path=[], nearby_port=0)
        parent = dict(shared, handle=self.parent, repair_state=0, repair_parent=None, repair_target=0,
                      repair_mode=2, ships=[other])
        child = dict(shared, handle=self.child, repair_state=1, repair_parent=self.parent, repair_target=self.port,
                     repair_mode=0, ships=[ship])
        self.raw = dict(operation=repair.OPERATION, scope=repair.SCOPE, ok=True, played=True, paused=True,
                        country=self.country, date_raw=self.date, tasks=[parent, child],
                        port_queues={str(self.port): [self.ship, self.other]})
        self.saved = {'date': '1939.12.23.23', 'navy_dock_return_private': {
            'ports': {'9458': {'queue': [self.ship, self.other], 'priority': 2},
                      '241': {'queue': [], 'priority': 1}},
            'tasks': {
                self.parent: dict(fleet_handle=self.fleet, location=self.port, mission=0, path=[], repair_state=0,
                                  repair_parent=None, repair_target=0, repair_mode=2, detached=False,
                                  ships={self.other: 2500000}),
                self.child: dict(fleet_handle=self.fleet, location=self.port, mission=0, path=[],
                                 repair_parent=self.parent, repair_target=self.port, repair_mode=0, detached=True,
                                 ships={self.ship: 568861})}}}
        # The stock save does not persist the transient raw repair state.
        del self.saved['navy_dock_return_private']['tasks'][self.parent]['repair_state']
        ref = repair.write_evidence(self.saved, self.country, self.date, Path(self.dir.name) / 'proof.json')
        self.block = dict(state=self.raw, private_evidence=ref)
        self.target = dict(task_force_handle=self.child, ship_handle=self.ship)

    def test_select_only_active_child_of_idle_co_docked_parent(self):
        offers = repair.collections(self.block, self.country, self.date)
        self.assertEqual([(o['task_force_handle'], o['ship_handle'], o['repair_parent']) for o in offers],
                         [(self.child, self.ship, self.parent)])
        args = repair.bind(self.target, self.block, self.country, self.date)
        self.assertEqual(repair.payload(self.country, args, build=True),
                         (repair.OPERATION, 'build ENG 60794206 0xda0000003d 0x16cb0000003d '
                                            '0xdb0000003d 0xa700000033 9458 568861 2'))
        for changes in ({'location': 241}, {'path': [241]}, {'repair_state': 1}, {'repair_parent': '0xf20000003d'}):
            alternate = deepcopy(self.block)
            alternate['state']['tasks'][0].update(changes)
            self.assertEqual(repair.collections(alternate, self.country, self.date), [])
        with self.assertRaises(ValueError):
            repair.bind(dict(task_force_handle=self.parent, ship_handle=self.other), self.block, self.country, self.date)
        with self.assertRaises(ValueError):
            repair.baseline(args, {**self.raw, 'date_raw': self.date + 1})

    def test_receipt_is_not_effect_and_save_requires_other_queues_unchanged(self):
        args = repair.bind(self.target, self.block, self.country, self.date)
        receipt = dict(operation=repair.OPERATION, country=self.country, date_raw=self.date, fleet_handle=self.fleet,
                       task_force_handle=self.child, repair_parent=self.parent, ship_handle=self.ship, port=self.port,
                       hp_raw=568861, parent_policy_before=2, constructed_verified=True, can_execute=True,
                       posted=True, queue_accepted=True, return_effect=None, ok=True)
        self.assertTrue(repair.matches_receipt(args, receipt, posted=True))
        self.assertFalse(repair.matches_receipt(args, {**receipt, 'repair_parent': self.child}, posted=True))
        self.assertFalse(repair.effect(args, self.raw))
        end = deepcopy(self.raw)
        end['tasks'][0]['repair_mode'] = 0
        end['tasks'][1].update(repair_state=4, repair_target=0)
        end['port_queues']['9458'] = [self.other]
        self.assertTrue(repair.effect(args, end))
        after_save = deepcopy(self.saved)
        exact = after_save['navy_dock_return_private']
        exact['tasks'][self.parent]['repair_mode'] = 0
        exact['tasks'][self.child]['repair_target'] = 0
        exact['ports']['9458']['queue'] = [self.other]
        self.assertTrue(repair.saved_checks(args, after_save, observed=end)['verified'])
        exact['ports']['241']['priority'] = 3
        self.assertFalse(repair.saved_checks(args, after_save, observed=end)['verified'])

    def test_after_clock_requires_retired_child_and_ship_in_exact_original_parent(self):
        args = repair.bind(self.target, self.block, self.country, self.date)
        witness = repair.retention_target(args)
        end = deepcopy(self.raw)
        end['tasks'][0]['repair_mode'] = 0
        end['tasks'][0]['ships'].extend(end['tasks'].pop(1)['ships'])
        end['port_queues']['9458'] = [self.other]
        self.assertFalse(repair.effect(args, end, after_clock=True, verified_target=witness))
        end['date_raw'] += 1
        self.assertTrue(repair.effect(args, end, after_clock=True, verified_target=witness))
        self.assertFalse(repair.effect(args, end, after_clock=True, verified_target=None))
        end['tasks'][0]['handle'] = '0x980000003d'
        self.assertFalse(repair.effect(args, end, after_clock=True, verified_target=witness))

    def test_inventory_rejects_foreign_ship_in_queue(self):
        self.raw['port_queues']['9458'].append('0x1234500000033')
        with self.assertRaises(ValueError):
            repair.state(self.raw, self.country, self.date)


if __name__ == '__main__':
    unittest.main()
