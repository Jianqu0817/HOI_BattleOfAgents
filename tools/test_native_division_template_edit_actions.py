import copy
import json
from pathlib import Path
import unittest

import native_division_template_edit as old
import native_division_template_edit_actions as a

FIXTURE = Path(__file__).parent / 'fixtures/native_division_template_edit_v5.json'


class FormalSupportEditTests(unittest.TestCase):
    def f(self): return json.loads(FIXTURE.read_text(encoding='utf-8'))
    def args(self, f): return a.bind(a.REMOVE, f['target'], f['before'], 'ITA', 60793855, f['quote'])

    def test_actual_10xp_same_id_full_native_and_save_contract(self):
        f = self.f(); args = self.args(f)
        result = a.impact(a.REMOVE, args, args['before'], a.state(f['after'], 'ITA', 60793855))
        self.assertTrue(result['verified'], result['checks'])
        self.assertEqual(result['saved_effect']['army_xp_debit_q15'], 327680)
        self.assertEqual(a.payload('ITA', a.REMOVE, args, build=True)[1], 'build_remove_support ITA 60793855 16 0x45300000034 4735068 0 1 artillery')
        self.assertTrue(a.payload('ITA', a.REMOVE, args)[1].endswith(' 1000000'))

    def test_flag_independent_and_old_edit4_default_preserved(self):
        f = self.f(); self.assertTrue(a.enabled(f['before'])); f['before']['enabled'] = False
        with self.assertRaises(ValueError): self.args(f)
        self.assertEqual(old.OPERATION, 'native_division_template_edit_v4')
        legacy = a._legacy(f['after']['state']); self.assertEqual(old.state(legacy, 'ITA', 60793855)['schema'], old.SCHEMA)
        with self.assertRaises(ValueError): a._native(legacy, 'ITA', 60793855)

    def test_original_used_template_remains_outside_declared_slice(self):
        f = self.f(); target = dict(f['target'], template_handle='0x3c00000034')
        with self.assertRaises(ValueError): a.quote_payload('ITA', a.REMOVE, target, f['before'], 60793855)

    def test_quote_slot_price_source_xp_and_gui_build_are_bound(self):
        f = self.f(); args = self.args(f)
        self.assertTrue(a.build_ready(f['quote'], a.REMOVE, args))
        for key, value in [('army_xp_cost_raw', 0), ('army_xp_before_raw', 3735068), ('name', 'rename'),
                           ('normal_save_gate', False), ('removed_support', dict(x=0, y=0, key='engineer'))]:
            self.assertFalse(a.build_ready(dict(f['quote'], **{key: value}), a.REMOVE, args))
        changed = copy.deepcopy(args); changed['quote']['army_xp_before_raw'] = 2307
        with self.assertRaises(ValueError): a.payload('ITA', a.REMOVE, changed)

    def test_baseline_original_inventory_and_one_q15_loss_rejected(self):
        f = self.f(); args = self.args(f); current = a.state(f['after'], 'ITA', 60793855)
        current['native']['army_xp_raw'] -= 3
        self.assertFalse(a.effect(a.REMOVE, args, current))
        with self.assertRaises(ValueError): a.baseline(a.REMOVE, args, current)
        current = a.state(f['after'], 'ITA', 60793855); current['saved']['templates']['60:52']['priority'] = 99
        self.assertFalse(a.effect(a.REMOVE, args, current))

    def test_ledger_checks_all_real_units_stock_mp_and_recruitment(self):
        f = self.f(); args = self.args(f)
        for key in ('units', 'stockpile', 'manpower', 'deployment'):
            current = a.state(f['after'], 'ITA', 60793855)
            if key == 'units': current['saved']['units'][next(iter(current['saved']['units']))]['army_manpower'] = {'changed': True}
            else: current['saved'][key] = {'changed': True}
            self.assertFalse(a.effect(a.REMOVE, args, current), key)

    def test_clock_retains_same_template_composition_without_freezing_daily_xp(self):
        f = self.f(); args = self.args(f); current = a.state(f['after'], 'ITA', 60793855)
        current['native']['date_raw'] += 1; current['native']['army_xp_raw'] += 100; current['saved'] = None
        self.assertTrue(a.effect(a.REMOVE, args, current, after_clock=True))
        current['native']['templates'].pop()
        self.assertFalse(a.effect(a.REMOVE, args, current, after_clock=True))

    def test_frozen_collection_cost_unknown_and_separate_scope(self):
        f = self.f(); rows = a.collections(f['before'], 'ITA', 60793855)['native_division_template_edit']
        self.assertEqual(len(rows), 16); self.assertIsNone(rows[-1]['remove_support_xp_cost_raw'])
        self.assertEqual(rows[-1]['support'], f['before']['state']['templates'][-1]['support'])
        self.assertIn(('army_experience', None), a.resources(a.REMOVE, self.args(f)))


if __name__ == '__main__': unittest.main()
