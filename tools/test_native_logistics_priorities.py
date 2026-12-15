from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import native_air_navy_actions as registry
import native_army_motorization as army
import native_equipment_priorities as equipment
import native_land_equipment_priorities as land
import native_supply_transport_priority as truck

DATE = 60794118
DATE_TEXT = '1939.12.20.7'


def raw(module, **fields):
    return dict(ok=True, operation=module.OPERATION, country='ENG', date_raw=DATE,
                paused=True, played=True, scope=module.SCOPE, **fields)


def saved_id(id_, kind):
    return {'id': id_, 'type': kind}


class LogisticsPrioritiesTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def block(self, module, parsed, native):
        domain = registry.domain(module.KIND)
        caps = dict(operation=module.OPERATION, experimental=False, ready=True,
                    abi_ready=True, live_validated=True, normal_command_queue=True)
        caps[domain['features'][module.KIND]] = True
        module.project(parsed, native, 'ENG')
        return dict(state=native, capabilities=caps, private_evidence=module.write_evidence(
            parsed, 'ENG', DATE, self.tmp / f'{module.FLAG}.json'))

    def test_truck_medium_omission_does_not_allow_buffer_change(self):
        saved = {'date': DATE_TEXT, 'logistics_requested': True,
                 'supply_system_2': {'countries': {'ENG': {'buffer': 1.5, 'priority': 2}}}}
        base = raw(truck, truck_buffer_raw=150000, priority=2)
        args = registry.bind(truck.KIND, {'priority': 1}, self.block(truck, saved, base), 'ENG', DATE)
        self.assertEqual(truck.payload('ENG', args, build=True)[1], 'build ENG 60794118 2 1')
        after = deepcopy(saved)
        transport = after['supply_system_2']['countries']['ENG']
        transport.pop('priority')
        self.assertTrue(truck.saved_checks(args, after)['verified'])
        transport['buffer'] = 1.7
        self.assertFalse(truck.saved_checks(args, after)['verified'])

    def test_equipment_medium_omission_keeps_the_other_setting(self):
        saved = {'date': DATE_TEXT, 'countries': {'ENG': {'reinforcement': {'priority': 2}, 'upgrades': {}}}}
        base = raw(equipment, reinforcement_priority=2, upgrades_priority=1)
        args = registry.bind(equipment.KIND, {'setting': 'upgrades', 'priority': 2},
                             self.block(equipment, saved, base), 'ENG', DATE)
        after = deepcopy(saved)
        after['countries']['ENG']['upgrades']['priority'] = 2
        self.assertTrue(equipment.saved_checks(args, after)['verified'])
        after['countries']['ENG']['reinforcement'] = {}
        self.assertFalse(equipment.saved_checks(args, after)['checks']['other_priority_unchanged'])
        self.assertFalse(equipment.effect(args, dict(base, reinforcement_priority=1, upgrades_priority=2)))

    def test_army_group_immediate_children_and_no_other_scope(self):
        parent, child, other = ('0x100000035', '0x200000035', '0x300000035')
        theater = '0x100000043'
        groups = [
            dict(group_handle=parent, army_group=True, theatre_handle=theater, level=0,
                 child_handles=[child], parent_handle=None, member_handles=[]),
            dict(group_handle=child, army_group=False, theatre_handle=theater, level=0,
                 child_handles=[], parent_handle=parent, member_handles=['0x500000033', '0x600001269']),
            dict(group_handle=other, army_group=False, theatre_handle=theater, level=0,
                 child_handles=[], parent_handle=None, member_handles=[]),
        ]
        saved = {'date': DATE_TEXT, 'countries': {'ENG': {'theatres': {'theatre': {
            'id': saved_id(1, 67), 'field_marshal_group': {'id': saved_id(1, 53),
                'field_marshal_group': True, 'orders_group': saved_id(2, 53), 'motorization_level': 0},
            'orders_group': [{'id': saved_id(i, 53), 'field_marshal_group': False, 'motorization_level': 0}
                             for i in (2, 3)]}}}}}
        base = raw(army, groups=groups)
        args = registry.bind(army.KIND, {'group_handle': parent, 'level': 2},
                             self.block(army, saved, base), 'ENG', DATE)
        self.assertEqual(army.retention_target(args), {parent: 2, child: 2})
        after = deepcopy(base)
        after['groups'][0]['level'] = 2
        self.assertFalse(army.effect(args, after))
        after['groups'][1]['level'] = 2
        self.assertTrue(army.effect(args, after))
        after['groups'][2]['level'] = 2
        self.assertFalse(army.effect(args, after))

    def land_fixture(self):
        base = raw(land,
            theater=[{'handle': '0x400000044', 'parent_handle': '0x300000043', 'priority': 1}],
            recruitment=[{'handle': '0x200000040', 'parent_handle': None, 'priority': 1}])
        saved = {'date': DATE_TEXT, 'countries': {'ENG': {
            'deployment': {'military_deployment_conveyor': {'id': saved_id(2, 64), 'priority': 1}},
            'theatres': {'theatre': {'id': saved_id(3, 67), 'theater_group': {'id': saved_id(4, 68), 'priority': 1}}}
        }}}
        return base, saved

    def test_land_scope_and_exact_constructor_receipt(self):
        base, saved = self.land_fixture()
        block = self.block(land, saved, base)
        key = base['theater'][0]['handle']
        args = registry.bind(land.KIND, {'setting': 'theater', 'handle': key, 'priority': 2}, block, 'ENG', DATE)
        self.assertEqual(land.payload('ENG', args)[1], 'normalPost ENG 60794118 theater 0x400000044 1 2')
        self.assertIn(('army.organization', None), registry.resources(land.KIND, args))
        receipt = dict(ok=True, operation=land.OPERATION, country='ENG', date_raw=DATE, setting='theater',
                       handle=key, before_priority=1, target_priority=2, constructed_verified=True,
                       can_execute=True, posted=False, queue_accepted=False, actual_setting_changed=None)
        self.assertTrue(land.matches_receipt(args, receipt, posted=False))
        self.assertFalse(land.matches_receipt(args, dict(receipt, setting='recruitment'), posted=False))
        self.assertFalse(land.matches_receipt(args, dict(receipt, date_raw=DATE + 1), posted=False))
        for change in ({'setting': 'recruitment'}, {'handle': '0x400000043'}, {'priority': 1}, {'priority': True}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                land.bind(dict({'setting': 'theater', 'handle': key, 'priority': 2}, **change), block, 'ENG', DATE)

    def test_land_same_date_save_binds_theater_parent_and_unrelated_setting(self):
        base, saved = self.land_fixture()
        args = registry.bind(land.KIND, {'setting': 'recruitment', 'handle': '0x200000040', 'priority': 0},
                             self.block(land, saved, base), 'ENG', DATE)
        after = deepcopy(saved)
        own = after['countries']['ENG']
        own['deployment']['military_deployment_conveyor']['priority'] = 0
        self.assertTrue(land.saved_checks(args, after)['verified'])
        after_view = deepcopy(base)
        after_view['recruitment'][0]['priority'] = 0
        self.assertTrue(land.effect(args, after_view))
        self.assertTrue(land.effect(args, dict(after_view, date_raw=DATE + 1),
                                    after_clock=True, verified_target=land.retention_target(args)))
        self.assertFalse(land.saved_checks(args, dict(after, date='1939.12.20.8'))['verified'])
        own['theatres']['theatre']['id']['id'] = 8
        self.assertFalse(land.saved_checks(args, after)['verified'])
        with self.assertRaises(ValueError):
            land.project(saved, dict(base, country='GER'), 'ENG')


if __name__ == '__main__':
    unittest.main()
