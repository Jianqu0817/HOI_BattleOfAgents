from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import native_navy_movement as a


class TaskForceMovementTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.date = 60794130
        self.key = '0x4e10000003d'
        self.fleet = '0xda0000003d'
        self.base = dict(ok=True, operation=a.OPERATION, country='ENG', date_raw=self.date, paused=True,
            played=True, scope=a.SCOPE, tasks=[
                dict(handle=self.key, fleet_handle=self.fleet, mission=0, location=9458, detached=False,
                     repair_state=0, order_target_raw=0, path=[2895])])
        self.saved = {'date': '1939.12.20.19', 'countries': {'ENG': {'units': {'fleet': {
            'id': {'id': 218, 'type': 61}, 'task_force': {
                'id': {'id': 1249, 'type': 61}, 'logical_country': 'ENG',
                'mission': {'mission': 0}, 'location': 9458, 'repair_mode': 3,
                'path': {'__items__': [2895]}}}}}}}
        self.block = {'state': self.base, 'private_evidence': a.write_evidence(
            self.saved, 'ENG', self.date, self.tmp/'before.json')}

    def bind(self, mode='append', destination=13007):
        return a.bind({'task_force_handle': self.key, 'mode': mode, 'destination_province_id': destination},
                      self.block, 'ENG', self.date)

    def test_append_keeps_existing_prefix_and_corroborates_exact_save_route(self):
        args = self.bind()
        self.assertEqual(a.payload('ENG', args, build=True)[1],
                         f'build ENG {self.date} move {self.fleet} {self.key} 9458 0 0 2895 13007 1')
        after = deepcopy(self.base)
        aft = after['tasks'][0]
        aft['path'] = [4370, 13007]
        self.assertFalse(a.effect(args, after))
        aft['path'] = [2895, 4370, 13007]
        self.assertTrue(a.effect(args, after))
        check = deepcopy(self.saved)
        row = check['countries']['ENG']['units']['fleet']['task_force']
        row['path'] = {'__items__': [2895, 10203, 13007]}
        self.assertFalse(a.saved_checks(args, check, observed=after)['verified'])
        row['path'] = {'__items__': [2895, 4370, 13007]}
        self.assertTrue(a.saved_checks(args, check, observed=after)['verified'])
        aft['location'] = 13007
        self.assertFalse(a.effect(args, after), 'a same-hour position jump is not route confirmation')

    def test_after_clock_uses_same_route_suffix_or_actual_endpoint(self):
        args = self.bind()
        posted = deepcopy(self.base)
        posted['tasks'][0]['path'] = [2895, 4370, 13007]
        witness = a.retention_target(args, posted)
        later = dict(deepcopy(posted), date_raw=self.date + 1)
        row = later['tasks'][0]
        row.update(location=2895, path=[4370, 13007])
        self.assertTrue(a.effect(args, later, after_clock=True, verified_target=witness))
        row['path'] = [5521, 13007]
        self.assertFalse(a.effect(args, later, after_clock=True, verified_target=witness))
        row.update(location=13007, path=[])
        self.assertTrue(a.effect(args, later, after_clock=True, verified_target=witness))
        self.assertFalse(a.effect(args, later, after_clock=True))

    def test_cancel_manual_route_without_canceling_native_patrol(self):
        self.base['tasks'][0]['mission'] = a.PATROL_MISSION
        self.saved['countries']['ENG']['units']['fleet']['task_force']['mission']['mission'] = a.PATROL_MISSION
        self.block['private_evidence'] = a.write_evidence(
            self.saved, 'ENG', self.date, self.tmp/'patrol.json')
        args = self.bind('stop', None)
        canceled = deepcopy(self.base)
        canceled['tasks'][0]['path'] = []
        self.assertTrue(a.effect(args, canceled))
        witness = a.retention_target(args, canceled)
        after = dict(deepcopy(canceled), date_raw=self.date + 1)
        row = after['tasks'][0]
        row['path'] = [8965]
        self.assertTrue(a.effect(args, after, after_clock=True, verified_target=witness))
        row['path'] = [2895]
        self.assertFalse(a.effect(args, after, after_clock=True, verified_target=witness))
        row['path'] = [8965]
        row['mission'] = 0
        self.assertFalse(a.effect(args, after, after_clock=True, verified_target=witness))

    def test_repair_or_wrong_stop_selector_is_never_sealed(self):
        for mode, val in (('stop', 2895), ('replace', 9458), ('append', 2895), ('replace', True)):
            with self.subTest(mode=mode, val=val), self.assertRaises(ValueError):
                self.bind(mode, val)
        self.base['tasks'][0]['path'] = [2895, 13007]
        saved = deepcopy(self.saved)
        saved['countries']['ENG']['units']['fleet']['task_force']['path']['__items__'].append(13007)
        self.block['private_evidence'] = a.write_evidence(saved, 'ENG', self.date, self.tmp/'existing_waypoint.json')
        with self.assertRaisesRegex(ValueError, 'already on the route'):
            self.bind('append', 2895)
        self.bind('replace', 2895)
        stop = self.bind('stop', None)
        self.assertIn(' stop ', a.payload('ENG', stop)[1])
        self.base['tasks'][0]['repair_state'] = 1
        with self.assertRaises(ValueError):
            self.bind('stop', None)
