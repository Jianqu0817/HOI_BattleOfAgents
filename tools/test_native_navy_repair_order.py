from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import native_navy_repair_order as a
import native_air_navy_actions as registry


class RepairOrderTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.date = 60794126
        self.handle = '0xa7c0000003d'
        self.fleet = '0x123e0000003d'
        self.base = dict(ok=True, operation=a.OPERATION, country='GER', date_raw=self.date,
            paused=True, played=True, scope=a.SCOPE, tasks=[
                dict(handle=self.handle, fleet_handle=self.fleet, mission=0, location=241, repair_mode=3,
                     repair_target=0, path=[], detached=False, state_raw=0, nearby_port=241,
                     manual_override=True, repair_needed=True)])
        self.saved = {'date': '1939.12.20.15', 'countries': {'GER': {'units': {'fleet': {
            'id': {'id': 4670, 'type': 61}, 'task_force': {
                'id': {'id': 2684, 'type': 61}, 'logical_country': 'GER',
                'mission': {'mission': 0}, 'location': 241, 'repair_mode': 3}}}}}}
        self.start = self.bind('start', self.base, self.saved)
        self.active = deepcopy(self.base)
        self.active['tasks'][0].update(state_raw=1, repair_target=241, nearby_port=0)
        self.active_save = deepcopy(self.saved)
        self.active_save['countries']['GER']['units']['fleet']['task_force']['repair_target'] = 241

    def bind(self, mode, native, saved):
        block = {'state': native, 'private_evidence': a.write_evidence(
            saved, 'GER', self.date, self.directory / f'{mode}.json')}
        return a.bind({'task_force_handle': self.handle, 'command': mode}, block, 'GER', self.date)

    def test_start_binds_nearest_actual_port_not_idle_internal_flag(self):
        self.assertEqual(a.payload('GER', self.start, build=True)[1],
                         f'build GER {self.date} start {self.fleet} {self.handle} 3 241 normal')
        self.assertTrue(a.effect(self.start, self.active))
        self.assertTrue(a.saved_checks(self.start, self.active_save)['verified'])
        changed = deepcopy(self.active_save)
        changed['countries']['GER']['units']['fleet']['task_force']['repair_target'] = 212
        self.assertFalse(a.saved_checks(self.start, changed)['verified'])
        wrong = deepcopy(self.active)
        wrong['tasks'][0]['fleet_handle'] = '0x20000003d'
        self.assertFalse(a.effect(self.start, wrong))

    def test_cancel_clears_actual_order_and_preserves_lingering_internal_flag(self):
        args = self.bind('cancel', self.active, self.active_save)
        native = deepcopy(self.base)
        native['tasks'][0]['repair_mode'] = 0
        self.assertTrue(a.effect(args, native))
        self.assertTrue(a.effect(args, dict(native, date_raw=self.date+1), after_clock=True,
                                 verified_target=a.retention_target(args)))
        saved = deepcopy(self.saved)
        task = saved['countries']['GER']['units']['fleet']['task_force']
        task['repair_mode'] = 0
        self.assertTrue(a.saved_checks(args, saved)['verified'])
        task['path'] = {'__items__': [322]}
        self.assertFalse(a.saved_checks(args, saved)['verified'])
        native['tasks'][0]['manual_override'] = False
        self.assertFalse(a.effect(args, native))

    def test_start_does_not_erase_an_existing_movement_order(self):
        native = deepcopy(self.base)
        native['tasks'][0].update(path=[500], nearby_port=0)
        p = deepcopy(self.saved)
        p['countries']['GER']['units']['fleet']['task_force']['path'] = {'__items__': [500]}
        ref = a.write_evidence(p, 'GER', self.date, self.directory/'motion.json')
        with self.assertRaises(ValueError):
            a.bind({'task_force_handle': self.handle, 'command': 'start'},
                   {'state': native, 'private_evidence': ref}, 'GER', self.date)

    def test_other_naval_write_must_not_change_frozen_inventory_in_same_batch(self):
        with self.assertRaisesRegex(ValueError, 'separate frozen navy batch'):
            registry.validate_navy_mutation_batch([a.KIND, 'navy.mission'])
        with self.assertRaises(ValueError):
            registry.validate_navy_mutation_batch(['navy.engagement.set', 'navy.repair.mode'])
        registry.validate_navy_mutation_batch(['navy.mission', 'navy.regions'])
        registry.validate_navy_mutation_batch([a.KIND, 'air.period.set'])
