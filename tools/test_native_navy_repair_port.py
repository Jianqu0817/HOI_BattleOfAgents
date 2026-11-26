from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import native_navy_repair_port as repair


class ExplicitRepairPortTests(unittest.TestCase):
    task, fleet = '0xdb0000003d', '0xda0000003d'
    country, date, port, current = 'ENG', 60794208, 11064, 9458

    def setUp(self):
        self.dir = TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        task = dict(handle=self.task, fleet_handle=self.fleet, mission=0, location=self.current,
                    repair_mode=0, state_raw=0, repair_target=0, nearby_port=0, detached=False,
                    manual_override=False, repair_needed=True, path=[2895, 4370, 8618])
        self.raw = dict(operation=repair.OPERATION, scope=repair.SCOPE, ok=True, played=True, paused=True,
                        country=self.country, date_raw=self.date, tasks=[task])
        self.saved = {'date': '1939.12.24.1', 'navy_repair_port_private': {
            'known_ports': [9458, self.port, 11374], 'tasks': {
                self.task: dict(fleet_handle=self.fleet, mission=0, location=self.current,
                                repair_mode=0, repair_target=0, path=[2895, 4370, 8618], detached=False)}}}
        ref = repair.write_evidence(self.saved, self.country, self.date, Path(self.dir.name) / 'proof.json')
        self.block = dict(state=self.raw, private_evidence=ref)
        self.target = dict(task_force_handle=self.task, port_province=self.port)
        self.args = repair.bind(self.target, self.block, self.country, self.date)

    def test_quote_explicit_port_with_frozen_prior_route(self):
        offers = repair.collections(self.block, self.country, self.date)
        self.assertEqual(offers[0]['candidate_repair_ports'], [self.port, 11374])
        self.assertEqual(offers[0]['current_route'], [2895, 4370, 8618])
        self.assertEqual(repair.payload(self.country, self.args, build=True),
                         (repair.OPERATION, 'build ENG 60794208 0xda0000003d 0xdb0000003d 0 11064 9458 0 2895,4370,8618'))
        for destination in (9458, 8618, True):
            with self.assertRaises(ValueError):
                repair.bind({**self.target, 'port_province': destination}, self.block, self.country, self.date)
        changed = deepcopy(self.raw)
        changed['tasks'][0]['path'] = [8618]
        with self.assertRaises(ValueError):
            repair.baseline(self.args, changed)

    def test_exact_same_date_save_keeps_old_route_until_engine_recalculates(self):
        self.assertFalse(repair.effect(self.args, self.raw))
        immediate = deepcopy(self.raw)
        immediate['tasks'][0].update(state_raw=1, repair_target=self.port, manual_override=True)
        self.assertTrue(repair.effect(self.args, immediate))
        after_save = deepcopy(self.saved)
        saved = after_save['navy_repair_port_private']['tasks'][self.task]
        saved['repair_target'] = self.port
        self.assertTrue(repair.saved_checks(self.args, after_save, observed=immediate)['verified'])
        saved['path'] = [self.port]
        self.assertFalse(repair.saved_checks(self.args, after_save, observed=immediate)['verified'])
        immediate['tasks'][0]['path'] = []
        self.assertFalse(repair.effect(self.args, immediate))

    def test_after_clock_requires_route_or_arrival_at_exact_selected_port(self):
        witness = repair.retention_target(self.args)
        after = deepcopy(self.raw)
        after['date_raw'] += 1
        after['tasks'][0].update(location=2895, path=[4370, self.port], state_raw=1, repair_target=self.port,
                                 manual_override=True)
        self.assertTrue(repair.effect(self.args, after, after_clock=True, verified_target=witness))
        after['tasks'][0]['path'][-1] = 8618
        self.assertFalse(repair.effect(self.args, after, after_clock=True, verified_target=witness))
        after['tasks'][0].update(location=self.port, path=[])
        self.assertTrue(repair.effect(self.args, after, after_clock=True, verified_target=witness))

    def test_no_existing_route_remains_valid_for_an_explicit_override(self):
        raw = deepcopy(self.raw)
        raw['tasks'][0].update(path=[], nearby_port=self.current)
        saved = deepcopy(self.saved)
        saved['navy_repair_port_private']['tasks'][self.task]['path'] = []
        ref = repair.write_evidence(saved, self.country, self.date, Path(self.dir.name) / 'no_route.json')
        args = repair.bind(self.target, {'state': raw, 'private_evidence': ref}, self.country, self.date)
        self.assertTrue(repair.payload(self.country, args, build=True)[1].endswith(' 9458 0 -'))


if __name__ == '__main__':
    unittest.main()
