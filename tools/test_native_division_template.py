import copy
import unittest

from native_division_template import (OPERATION, SCHEMA, new_template, payload,
                                      saved_effect, state, native_xp_q15, saved_xp_q15,
                                      quoted_cost_q15)


class NativeDivisionTemplateTests(unittest.TestCase):
    def native(self):
        return {'ok': True, 'schema': SCHEMA, 'country': 'ITA', 'date_raw': 123,
                'army_xp_raw': 2000000, 'fixed_point_scale': 100000, 'unit_count': 1,
                'templates': [{'template_handle': '0x3c00000034', 'name': '步兵师', 'owner_index': 16,
                               'unit_primary_references': 1, 'unit_secondary_references': 0,
                               'delete_eligible': False}]}

    def saved(self):
        return {'date': '1939.12.9.3', 'division_templates': {'division_template': [
            {'id': {'id': 60, 'type': 52}, 'country': 'ITA', 'name': '步兵师',
             'priority': 1, 'regiments': {'infantry': {'x': 0, 'y': 0}}, 'support': {}}]},
            'countries': {'ITA': {'units': {'division': [
                {'id': [{'id': 1, 'type': 51}, {'id': 1, 'type': 51}],
                 'division_template_id': {'id': 60, 'type': 52},
                 'equipment': {'amount': 100}, 'army_manpower': {'value': 1000}}]},
                'experience_status': {'army_experience': 20, 'army_experience_daily': .02},
                'production': {'equipments': {'equipment': []}}, 'manpower': {'ratio': 250000},
                'deployment': {}}}}

    def duplicate(self):
        p = self.saved(); row = copy.deepcopy(p['division_templates']['division_template'][0])
        row['id']['id'] = 900; row['name'] = '步兵师的复制'
        p['division_templates']['division_template'].append(row)
        p['countries']['ITA']['experience_status']['army_experience'] = 13
        return p

    def test_native_state_preserves_chinese_names(self):
        self.assertEqual(state(self.native(), 'ITA', 123)['templates'][0]['name'], '步兵师')
        for tag, date in [('GER', 123), ('ITA', 124), ('ITA', True)]:
            with self.assertRaises(ValueError): state(self.native(), tag, date)

    def test_duplicate_build_and_quoted_post(self):
        p = self.native()
        self.assertEqual(payload(p, 'ITA', 123, 'duplicate', '0x3c00000034'),
                         (OPERATION, 'build_duplicate ITA 123 1 0x3c00000034'))
        q = {'ok': True, 'posted': False, 'can_execute': True, 'normal_constructor_verified': True,
             'probe_snapshot_unchanged': True, 'template_handle': '0x3c00000034',
             'army_xp_cost_raw': 700000, 'army_xp_before_raw': 2000000, 'fixed_point_scale': 100000}
        self.assertTrue(payload(p, 'ITA', 123, 'duplicate', '0x3c00000034', post=True, quote=q)[1].endswith(' 700000'))
        q['army_xp_cost_raw'] = 0
        self.assertTrue(payload(p, 'ITA', 123, 'duplicate', '0x3c00000034', post=True, quote=q)[1].endswith(' 0'))
        q['army_xp_before_raw'] = 2307
        with self.assertRaises(ValueError): payload(p, 'ITA', 123, 'duplicate', '0x3c00000034', post=True, quote=q)
        with self.assertRaises(ValueError): payload(p, 'ITA', 123, 'delete', '0x3c00000034', post=True)

    def test_unknown_native_fields_are_not_empty(self):
        p = self.native(); del p['templates'][0]['delete_eligible']
        with self.assertRaises(ValueError): state(p, 'ITA', 123)
        p = self.native(); p['templates'] = []
        self.assertEqual(state(p, 'ITA', 123)['templates'], [])

    def test_new_handle_by_exact_inventory_delta(self):
        a, b = self.native(), self.native()
        row = copy.deepcopy(a['templates'][0]); row.update(template_handle='0x38400000034', name='步兵师的复制', unit_primary_references=0, delete_eligible=True)
        b['templates'].append(row)
        self.assertEqual(new_template(a, b, 'ITA', 123, 123)['template_handle'], '0x38400000034')
        b['templates'].pop(0)
        with self.assertRaises(ValueError): new_template(a, b, 'ITA', 123, 123)

    def test_independent_save_duplicate_and_delete(self):
        a, b = self.saved(), self.duplicate()
        r = saved_effect(a, b, 'ITA', 'duplicate', (60, 52), xp_cost_raw=700000)
        self.assertTrue(r['accepted']); self.assertEqual(r['created_saved_identity'], [900, 52])
        c = copy.deepcopy(b); c['division_templates']['division_template'].pop()
        self.assertTrue(saved_effect(b, c, 'ITA', 'delete', (900, 52))['accepted'])

    def test_unit_links_inventory_manpower_and_recruitment_must_hold(self):
        for where, key, changed in [('unit', 'division_template_id', {'id': 900, 'type': 52}),
                                    ('unit', 'equipment', {}), ('unit', 'army_manpower', {}),
                                    ('country', 'manpower', {}), ('country', 'deployment', {'changed': 1})]:
            b = self.duplicate(); c = b['countries']['ITA']
            target = c['units']['division'][0] if where == 'unit' else c
            target[key] = changed
            self.assertFalse(saved_effect(self.saved(), b, 'ITA', 'duplicate', (60, 52), xp_cost_raw=700000)['accepted'])
        b = self.duplicate(); b['countries']['ITA']['production']['equipments'] = {}
        self.assertFalse(saved_effect(self.saved(), b, 'ITA', 'duplicate', (60, 52), xp_cost_raw=700000)['accepted'])

    def test_unknown_saved_stock_is_rejected(self):
        a = self.saved(); del a['countries']['ITA']['production']['equipments']
        with self.assertRaises(ValueError): saved_effect(a, self.duplicate(), 'ITA', 'duplicate', (60, 52), xp_cost_raw=700000)

    def test_wrong_quote_composition_or_original_template_is_not_accepted(self):
        self.assertFalse(saved_effect(self.saved(), self.duplicate(), 'ITA', 'duplicate', (60, 52), xp_cost_raw=0)['accepted'])
        for index in (0, 1):
            b = self.duplicate(); b['division_templates']['division_template'][index]['regiments'] = {}
            self.assertFalse(saved_effect(self.saved(), b, 'ITA', 'duplicate', (60, 52), xp_cost_raw=700000)['accepted'])

    def test_exact_q15_recovers_native_and_save_without_tolerance(self):
        self.assertEqual(native_xp_q15(4727332), saved_xp_q15('47.27331'))
        self.assertEqual(native_xp_q15(4727332), 1549052)
        self.assertEqual(quoted_cost_q15(700000), 7 * 32768)
        self.assertEqual(quoted_cost_q15(100001), 32768)
        b = self.duplicate()
        b['countries']['ITA']['experience_status']['army_experience'] = 12.99996
        self.assertFalse(saved_effect(self.saved(), b, 'ITA', 'duplicate', (60, 52), xp_cost_raw=700000)['accepted'])


if __name__ == '__main__': unittest.main()
