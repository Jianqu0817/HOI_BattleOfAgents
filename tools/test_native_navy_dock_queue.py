from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import native_navy_dock_queue as a


class DockQueueTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.date = 60794136
        self.key = '0xdb0000003d'
        self.ship, self.other = '0xeb00000033', '0xa700000033'
        self.fleet = '0xda0000003d'
        self.base = dict(ok=True, operation=a.OPERATION, country='ENG', date_raw=self.date, paused=True,
                         played=True, scope=a.SCOPE, tasks=[dict(handle=self.key, fleet_handle=self.fleet,
            repair_mode=5, port=9458, dock_queue=[self.other, self.ship], ships=[
                dict(handle=self.other, queued=True, needs_repair=True),
                dict(handle=self.ship, queued=True, needs_repair=True)])])
        self.saved = {'date':'1939.12.21.1', 'countries':{'ENG':{'strategic_navy':{'naval_base':{
            '9458':{'priority':2, 'ships_in_repair':{'__items__':[{'id':167,'type':51},{'id':235,'type':51}]}},
            '11374':{'priority':1},
            }},'units':{'fleet':{'id':{'id':218,'type':61}, 'task_force':{'id':{'id':219,'type':61},
                'logical_country':'ENG','location':9458,'repair_mode':5,'repair_target':9458,'mission':{'mission':0},
                'ship':[{'id':{'id':167,'type':51},'strength':0.34111},
                        {'id':{'id':235,'type':51},'strength':110}]}}}}}}
        self.block = {'state':self.base, 'private_evidence':a.write_evidence(
            self.saved, 'ENG', self.date, self.root/'before.json')}

    def bind(self, enabled):
        return a.bind({'task_force_handle':self.key,'ship_handle':self.ship,'enabled':enabled},
                      self.block,'ENG',self.date)

    def test_remove_requires_other_own_ship_and_preserves_physical_scope(self):
        args = self.bind(False)
        self.assertEqual(a.payload('ENG', args, build=True)[1],
             f'build ENG {self.date} {self.fleet} {self.key} {self.ship} 9458 5 1 0')
        # The native handler deliberately turns off automatic repairs on the existing force.
        raw = deepcopy(self.base)
        row = raw['tasks'][0]
        row['ships'][1]['queued'] = False
        row['dock_queue'] = [self.other]
        self.assertFalse(a.effect(args, raw))
        row['repair_mode'] = 0
        self.assertTrue(a.effect(args, raw))
        archived = deepcopy(self.saved)
        country = archived['countries']['ENG']
        country['strategic_navy']['naval_base']['9458']['ships_in_repair']['__items__'].pop()
        country['units']['fleet']['task_force']['repair_mode'] = 0
        self.assertTrue(a.saved_checks(args, archived, observed=raw)['verified'])
        country['strategic_navy']['naval_base']['11374']['priority'] = 2
        self.assertFalse(a.saved_checks(args, archived, observed=raw)['verified'])
        self.base['tasks'][0]['ships'][0]['queued'] = False
        self.base['tasks'][0]['dock_queue'] = [self.ship]
        self.assertFalse(a.collections(self.block, 'ENG', self.date)[1]['can_change'])

    def test_no_op_integer_flag_and_unrelated_save_are_refused(self):
        for enabled in (True, 0, 1):
            with self.subTest(enabled=enabled), self.assertRaises(ValueError):
                self.bind(enabled)
        other = deepcopy(self.saved)
        other['countries']['ENG']['units']['fleet']['task_force']['repair_target'] = 11374
        with self.assertRaises(ValueError):
            a.project(other, self.base, 'ENG')
