import copy
import unittest

import native_division_template_edit as e


class TemplateEdit4Tests(unittest.TestCase):
    def native(self):
        cells = [dict(x=0, y=0, definition_id=2, key='engineer'), dict(x=0, y=1, definition_id=3, key='artillery')]
        original = dict(template_handle='0x3c00000034', name='步兵师', owner_index=16,
            unit_primary_references=1, unit_secondary_references=0, normal_editable=True,
            normal_delete_eligible=False, local_edit4_scope_eligible=False,
            regiments=[dict(x=0, y=0, definition_id=1, key='infantry')], support=cells)
        copied = copy.deepcopy(original); copied.update(template_handle='0x38400000034', name='步兵师复制',
            unit_primary_references=0, normal_delete_eligible=True, local_edit4_scope_eligible=True)
        return dict(ok=True, operation=e.OPERATION, schema=e.SCHEMA, country='ITA', date_raw=123,
                    paused=True, army_xp_raw=4000000, fixed_point_scale=100000, unit_count=1, templates=[original, copied])

    def quote(self):
        return dict(ok=True, operation=e.OPERATION, experimental=True, posted=False,
            effect_verified=False, normal_constructor_verified=True, normal_save_gate=True,
            normal_slot_state=0, probe_snapshot_unchanged=True, can_execute=True,
            template_handle='0x38400000034', name='步兵师复制', army_xp_before_raw=4000000,
            army_xp_cost_raw=1000000, fixed_point_scale=100000,
            removed_support=dict(x=0, y=1, key='artillery'),
            draft_support=[dict(x=0, y=0, definition_id=2, key='engineer')])

    def saved(self):
        original = dict(id={'id': 60, 'type': 52}, country='ITA', name='步兵师', priority=1,
                        regiments={'infantry': {'x': 0, 'y': 0}},
                        support={'engineer': {'x': 0, 'y': 0}, 'artillery': {'x': 0, 'y': 1}})
        copied = copy.deepcopy(original); copied.update(id={'id': 900, 'type': 52}, name='步兵师复制')
        return dict(date='1939.12.9.8', division_templates={'division_template': [original, copied]},
            countries={'ITA': dict(units={'division': [dict(id={'id': 1, 'type': 51},
                division_template_id={'id': 60, 'type': 52}, equipment={'equipment': []},
                army_manpower={'value': 1000})]}, production={'equipments': {'equipment': []}},
                manpower={'ratio': 250000}, deployment={}, experience_status={'army_experience': 40, 'army_experience_daily': .02})})

    def after_saved(self):
        result = self.saved(); result['division_templates']['division_template'][1]['support'].pop('artillery')
        result['countries']['ITA']['experience_status']['army_experience'] = 30
        return result

    def test_guarded_build_post_and_real_positive_quote(self):
        raw, q = self.native(), self.quote()
        self.assertEqual(e.remove_support_payload(raw, 'ITA', 123, '0x38400000034', 0, 1)[1],
            'build_remove_support ITA 123 2 0x38400000034 4000000 0 1 artillery')
        self.assertTrue(e.remove_support_payload(raw, 'ITA', 123, '0x38400000034', 0, 1, post=True, quote=q)[1].endswith(' 1000000'))
        for key, value in [('normal_save_gate', False), ('can_execute', False), ('army_xp_before_raw', 2307),
                           ('template_handle', '0x3c00000034'), ('name', 'rename'), ('posted', True)]:
            with self.assertRaises(ValueError): e.remove_support_payload(raw, 'ITA', 123, '0x38400000034', 0, 1, post=True, quote=dict(q, **{key: value}))

    def test_in_use_original_or_foreign_target_is_not_touched_by_first_slice(self):
        for target in ('0x3c00000034', '0x3d00000034'):
            with self.assertRaises(ValueError): e.remove_support_payload(self.native(), 'ITA', 123, target, 0, 1)
        with self.assertRaises(ValueError): e.remove_support_payload(self.native(), 'ITA', 123, '0x38400000034', 1, 1)

    def test_saved_update_same_identity_true_10xp_debit_and_every_inventory(self):
        result = e.saved_effect(self.saved(), self.after_saved(), 'ITA', (900, 52), self.quote())
        self.assertTrue(result['accepted'], result['checks']); self.assertEqual(result['army_xp_debit_q15'], 10 * 32768)
        self.assertFalse(e.saved_effect(self.saved(), self.after_saved(), 'ITA', (900, 52), dict(self.quote(), army_xp_cost_raw=0))['accepted'])

    def test_saved_original_template_units_stock_mp_or_recruit_changes_are_detected(self):
        for key in ('manpower', 'deployment', 'units'):
            after = self.after_saved()
            if key == 'units': after['countries']['ITA']['units']['division'][0]['division_template_id']['id'] = 900
            else: after['countries']['ITA'][key] = {'changed': 1}
            self.assertFalse(e.saved_effect(self.saved(), after, 'ITA', (900, 52), self.quote())['accepted'])
        after = self.after_saved(); after['countries']['ITA']['production']['equipments'] = {'equipment': [{'amount': 10}]}
        self.assertFalse(e.saved_effect(self.saved(), after, 'ITA', (900, 52), self.quote())['accepted'])
        after = self.after_saved(); after['division_templates']['division_template'][0]['priority'] = 2
        self.assertFalse(e.saved_effect(self.saved(), after, 'ITA', (900, 52), self.quote())['accepted'])

    def test_preserves_default_chinese_name_and_exact_original_other_fields(self):
        after = self.after_saved(); after['division_templates']['division_template'][1]['name'] = 'different'
        self.assertFalse(e.saved_effect(self.saved(), after, 'ITA', (900, 52), self.quote())['accepted'])
        q = self.quote(); q['draft_support'] = []
        with self.assertRaises(ValueError): e.remove_support_payload(self.native(), 'ITA', 123, '0x38400000034', 0, 1, post=True, quote=q)

    def test_native_independent_update_and_exact_q15(self):
        old, new = self.native(), self.native(); new['templates'][1]['support'].pop(); new['army_xp_raw'] = 3000000
        self.assertTrue(e.native_effect(old, new, 'ITA', 123, '0x38400000034', self.quote()))
        new['army_xp_raw'] -= 3
        self.assertFalse(e.native_effect(old, new, 'ITA', 123, '0x38400000034', self.quote()))
        after = self.after_saved(); after['countries']['ITA']['experience_status']['army_experience'] = 29.99996
        self.assertFalse(e.saved_effect(self.saved(), after, 'ITA', (900, 52), self.quote())['accepted'])

    def test_normal_compaction_uses_actual_draft_coordinates(self):
        q = self.quote(); q['removed_support'] = dict(x=0, y=0, key='engineer')
        q['draft_support'] = [dict(x=0, y=0, definition_id=3, key='artillery')]
        self.assertIn(' 0 0 engineer ', e.remove_support_payload(self.native(), 'ITA', 123, '0x38400000034', 0, 0, post=True, quote=q)[1])
        after = self.after_saved(); after['division_templates']['division_template'][1]['support'] = {'artillery': {'x': 0, 'y': 0}}
        self.assertTrue(e.saved_effect(self.saved(), after, 'ITA', (900, 52), q)['accepted'])

    def test_unknown_slots_are_not_empty_and_no_create_delete_shortcut(self):
        raw = self.native(); raw['templates'][1]['support'] = None
        with self.assertRaises(ValueError): e.state(raw, 'ITA', 123)
        raw['templates'][1]['support'] = []
        self.assertEqual(e.state(raw, 'ITA', 123)['templates'][1]['support'], [])
        after = self.after_saved(); after['division_templates']['division_template'][1]['id']['id'] = 901
        with self.assertRaises(ValueError): e.saved_effect(self.saved(), after, 'ITA', (900, 52), self.quote())


if __name__ == '__main__': unittest.main()
