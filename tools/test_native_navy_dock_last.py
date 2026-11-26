from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import native_air_navy_actions as shared
import native_navy_dock_last as a


class DockFinalShipTest(unittest.TestCase):

    def setUp(self):
        file = TemporaryDirectory()
        self.addCleanup(file.cleanup)
        self.date = 60794204
        self.ship = '0xa700000033'
        self.dockmate = '0xeb00000033'
        self.task = '0xdb0000003d'
        self.fleet = '0xda0000003d'
        self.before = dict(ok=True, operation=a.OPERATION, country='ENG', date_raw=self.date,
                           paused=True, played=True, scope=a.SCOPE, tasks=[
            dict(handle=self.task, fleet_handle=self.fleet, port=9458, repair_mode=5, repair_state=1,
                 dock_queue=[self.ship, self.dockmate], ships=[dict(handle=self.ship, queued=True, needs_repair=True)])
        ])
        self.saved = {'date': '1939.12.23.21', 'navy_dock_queue_private': {
            'ports': {'9458': {'queue': [self.ship, self.dockmate], 'priority': 2}},
            'tasks': {self.task: {'fleet_handle': self.fleet, 'location': 9458, 'repair_target': 9458,
                                 'repair_mode': 5, 'detached': False, 'ships': [self.ship]}}}}
        self.target = {'task_force_handle': self.task, 'ship_handle': self.ship}
        self.block = {'state': self.before, 'capabilities': {
            'operation': a.OPERATION, 'experimental': False, 'ready': True, 'abi_ready': True,
            'live_validated': True, 'normal_command_queue': True, 'navy_dock_queue_last': True},
            'private_evidence': a.write_evidence(self.saved, 'ENG', self.date, Path(file.name) / 'repair.json')}

    def test_sealed_command_only_ends_the_selected_manual_order(self):
        args = shared.bind(a.KIND, self.target, self.block, 'ENG', self.date)
        self.assertEqual(shared.payload('ENG', a.KIND, args, build=True),
                         (a.OPERATION, f'build_last ENG {self.date} {self.fleet} {self.task} {self.ship} 9458 5 1 0'))
        self.assertEqual(shared.payload('ENG', a.KIND, args)[1].split()[0], 'post_last')
        self.assertTrue(a.collections(self.block, 'ENG', self.date)[0]['ends_whole_manual_repair'])
        self.before['tasks'][0]['ships'].append(dict(handle=self.dockmate, queued=True, needs_repair=True))
        self.assertFalse(a.collections(self.block, 'ENG', self.date))

    def test_independent_effect_requires_terminal_state_not_just_an_empty_position(self):
        args = a.bind(self.target, self.block, 'ENG', self.date)
        current = deepcopy(self.before)
        row = current['tasks'][0]
        row['dock_queue'].remove(self.ship)
        row['ships'][0]['queued'] = False
        self.assertFalse(a.effect(args, current))
        row['repair_mode'] = row['repair_state'] = 0
        self.assertTrue(a.effect(args, current))
        observed = deepcopy(current)
        observed['date_raw'] += 1
        self.assertTrue(a.effect(args, observed, after_clock=True, verified_target=a.retention_target(args)))
        observed['tasks'][0]['port'] = 11374
        self.assertFalse(a.effect(args, observed, after_clock=True, verified_target=a.retention_target(args)))
        row['dock_queue'].clear()
        self.assertFalse(a.effect(args, current))

    def test_saved_proof_keeps_ship_membership_and_other_dock_users(self):
        args = a.bind(self.target, self.block, 'ENG', self.date)
        current = deepcopy(self.before)
        row = current['tasks'][0]
        row.update(repair_state=0, repair_mode=0, dock_queue=[self.dockmate])
        row['ships'][0]['queued'] = False
        saved = deepcopy(self.saved)
        inventory = saved['navy_dock_queue_private']
        inventory['ports']['9458']['queue'] = [self.dockmate]
        inventory['tasks'][self.task].update(repair_target=0, repair_mode=0)
        self.assertTrue(shared.verify_saved_setting(a.KIND, args, saved, current)['verified'])
        inventory['tasks'][self.task]['ships'] = []
        self.assertFalse(shared.verify_saved_setting(a.KIND, args, saved, current)['verified'])
