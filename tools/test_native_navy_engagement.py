from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import native_navy_engagement as a


class NavyEngagementTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.date = 60794122
        self.key = '0x200000033'
        self.other = '0x30000003d'
        self.fleet = '0x10000003d'
        self.base = dict(ok=True, operation=a.OPERATION, country='ENG', date_raw=self.date, paused=True,
                         played=True, scope=a.SCOPE, tasks=[
            dict(handle=self.key, fleet_handle=self.fleet, mission=2, rule=2,
                 minimum=1, detached=False, repair_active=False, mode_override_raw=0),
            dict(handle=self.other, fleet_handle=self.fleet, mission=0, rule=2,
                 minimum=0, detached=True, repair_active=True, mode_override_raw=0)])
        self.saved = {'date': '1939.12.20.11', 'countries': {'ENG': {'units': {'fleet': {
            'id': {'id': 1, 'type': 61}, 'task_force': [
                {'id': {'id': 2, 'type': 51}, 'logical_country': 'ENG',
                 'mission': {'mission': 2, 'navy_engagement_rule': 2}},
                {'id': {'id': 3, 'type': 61}, 'logical_country': 'ENG',
                 'mission': {'mission': 0, 'navy_engagement_rule': 2}, 'repair_parent': {'id': 2, 'type': 51}},
            ]}}}}}
        self.block = {'state': self.base, 'private_evidence': a.write_evidence(
            self.saved, 'ENG', self.date, Path(tmp.name) / 'before.json')}

    def test_floor_detached_and_immediate_repair_reject_before_post(self):
        for key, rule in ((self.key, 0), (self.other, 4), (self.key, True), (self.key, 2)):
            with self.subTest(key=key, rule=rule), self.assertRaises(ValueError):
                a.bind({'task_force_handle': key, 'rule': rule}, self.block, 'ENG', self.date)
        self.assertEqual(a.collections(self.block, 'ENG', self.date)[0]['selectable_rules'], [1, 3, 4])
        self.base['tasks'][0].update(repair_active=True, mode_override_raw=1)
        self.assertEqual(a.collections(self.block, 'ENG', self.date)[0]['selectable_rules'], [])
        with self.assertRaises(ValueError):
            a.bind({'task_force_handle': self.key, 'rule': 4}, self.block, 'ENG', self.date)
        self.base['tasks'][0]['repair_active'] = False
        self.assertEqual(a.collections(self.block, 'ENG', self.date)[0]['selectable_rules'], [1, 3, 4])

    def test_receipt_and_exact_native_and_saved_effect_are_separate(self):
        args = a.bind({'task_force_handle': self.key, 'rule': 4}, self.block, 'ENG', self.date)
        self.assertEqual(a.payload('ENG', args, build=True)[1], f'build ENG {self.date} {self.fleet} {self.key} 2 2 4')
        quote = dict(ok=True, operation=a.OPERATION, country='ENG', date_raw=self.date, fleet_handle=self.fleet,
                     handle=self.key, mission=2, before_rule=2, target_rule=4, constructed_verified=True,
                     can_execute=True, posted=False, queue_accepted=False, actual_setting_changed=None)
        self.assertTrue(a.matches_receipt(args, quote, posted=False))
        self.assertFalse(a.matches_receipt(args, dict(quote, handle=self.other), posted=False))
        self.assertFalse(a.effect(args, self.base))
        after = deepcopy(self.base)
        after['tasks'][0]['rule'] = 4
        self.assertTrue(a.effect(args, after))
        saved = deepcopy(self.saved)
        forces = saved['countries']['ENG']['units']['fleet']['task_force']
        forces[0]['mission']['navy_engagement_rule'] = 4
        self.assertTrue(a.saved_checks(args, saved)['verified'])
        forces[1]['mission']['navy_engagement_rule'] = 3
        self.assertFalse(a.saved_checks(args, saved)['verified'])
