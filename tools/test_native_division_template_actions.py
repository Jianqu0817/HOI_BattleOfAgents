import copy
import json
from pathlib import Path
import unittest

import native_division_template as legacy
import native_division_template_actions as a


class FormalDivisionTemplateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = json.loads((Path(__file__).parent / 'fixtures/native_division_template_v3.json').read_text(encoding='utf-8'))

    def f(self):
        return copy.deepcopy(self.fixture)

    def args(self, f, kind=a.DUPLICATE):
        key, handle, quote = ('before', '0x3c00000034', 'duplicate_quote') if kind == a.DUPLICATE else ('before_delete', '0x45000000034', 'delete_quote')
        return a.bind(kind, {'template_handle': handle}, f[key], 'ITA', 60793850, f[quote])

    def test_actual_same_date_duplicate_and_recovery_delete_full_invariants(self):
        f = self.f()
        for kind, after in [(a.DUPLICATE, 'after_duplicate'), (a.DELETE, 'after_delete')]:
            args = self.args(f, kind)
            result = a.impact(kind, args, args['before'], a.state(f[after], 'ITA', 60793850))
            self.assertTrue(result['verified'], result['checks'])
        self.assertEqual(a.created_template(self.args(f), a.state(f['after_duplicate'], 'ITA', 60793850)), '0x45000000034')

    def test_default_off_formal_metadata_and_legacy_contract(self):
        f = self.f(); block = f['before']; self.assertTrue(a.enabled(block))
        block.pop('enabled')
        with self.assertRaises(ValueError): a.quote_payload('ITA', a.DUPLICATE, {'template_handle': '0x3c00000034'}, block, 60793850)
        self.assertFalse(a.ready(dict(f['after_delete']['capabilities'], experimental=True)))
        raw = copy.deepcopy(f['before']['state']); raw.update(schema=legacy.SCHEMA, experimental=True); raw.pop('operation'); raw.pop('paused')
        self.assertEqual(legacy.payload(raw, 'ITA', 60793850, 'duplicate', '0x3c00000034')[0], 'native_division_template_v2')
        with self.assertRaises(ValueError): a._native(raw, 'ITA', 60793850)

    def test_quote_is_bound_to_exact_xp_target_price_and_default_name(self):
        f = self.f(); args = self.args(f)
        self.assertEqual(a.payload('ITA', a.DUPLICATE, args)[1], 'post_duplicate ITA 60793850 15 0x3c00000034 0')
        self.assertTrue(a.build_ready(f['duplicate_quote'], a.DUPLICATE, args))
        for key, value in [('army_xp_cost_raw', 100000), ('army_xp_before_raw', 4727331),
                           ('template_handle', '0x4100000034'), ('default_duplicate_name', 'wrong')]:
            receipt = dict(f['duplicate_quote'], **{key: value})
            self.assertFalse(a.build_ready(receipt, a.DUPLICATE, args))
        args['quote']['army_xp_before_raw'] = 2307
        with self.assertRaises(ValueError): a.payload('ITA', a.DUPLICATE, args)

    def test_engine_reference_mapping_matches_independent_complete_unit_links(self):
        f = self.f(); raw = a.state(f['before'], 'ITA', 60793850)
        self.assertEqual(raw['saved_identities']['0x3c00000034'], '60:52')
        self.assertEqual(raw['native']['unit_count'], 73)
        f['before']['saved']['units'].pop(next(iter(f['before']['saved']['units'])))
        with self.assertRaises(ValueError): a.state(f['before'], 'ITA', 60793850)
        f = self.f(); f['before']['state']['templates'][0]['template_handle'] = '0x3c00001269'
        with self.assertRaises(ValueError): a.state(f['before'], 'ITA', 60793850)

    def test_name_is_not_used_as_target_identity(self):
        f = self.f()
        # Repeated names remain valid when their distinct engine/save references
        # and each complete unit-link ledger agree.
        raw = f['before']['state']; saved = f['before']['saved']['templates']
        raw['templates'][1]['name'] = raw['templates'][0]['name']; saved['61:52']['name'] = saved['60:52']['name']
        args = self.args(f)
        after = f['after_duplicate']; after['state']['templates'][1]['name'] = raw['templates'][0]['name']; after['saved']['templates']['61:52']['name'] = saved['60:52']['name']
        self.assertTrue(a.effect(a.DUPLICATE, args, a.state(after, 'ITA', 60793850)))

    def test_native_xp_one_q15_change_is_rejected(self):
        f = self.f(); args = self.args(f); current = a.state(f['after_duplicate'], 'ITA', 60793850)
        current['native']['army_xp_raw'] -= 3
        result = a.impact(a.DUPLICATE, args, args['before'], current)
        self.assertFalse(result['verified']); self.assertFalse(result['checks']['exact_q15_xp_charge'])

    def test_full_saved_stockpile_unit_mp_original_template_and_recruitment_guards(self):
        for key in ('stockpile', 'units', 'manpower', 'deployment'):
            f = self.f(); args = self.args(f); current = a.state(f['after_duplicate'], 'ITA', 60793850)
            current['saved'][key] = {}
            self.assertFalse(a.effect(a.DUPLICATE, args, current), key)
        f = self.f(); args = self.args(f); current = a.state(f['after_duplicate'], 'ITA', 60793850)
        current['saved']['templates']['60:52']['priority'] = 99
        self.assertFalse(a.effect(a.DUPLICATE, args, current))

    def test_source_baseline_unknown_and_paused_date_guards(self):
        f = self.f(); args = self.args(f); changed = copy.deepcopy(args['before']); changed['native']['army_xp_raw'] += 1
        with self.assertRaises(ValueError): a.baseline(a.DUPLICATE, args, changed)
        for key in ('deployment', 'stockpile', 'manpower'):
            b = copy.deepcopy(f['before']); b['saved'][key] = None
            with self.assertRaises(ValueError): a.state(b, 'ITA', 60793850)
        f['before']['state']['paused'] = False
        with self.assertRaises(ValueError): a.state(f['before'], 'ITA', 60793850)

    def test_frozen_collections_unknown_cost_is_not_free_and_preserve_unicode(self):
        f = self.f(); rows = a.collections(f['before'], 'ITA', 60793850)['native_division_templates']
        self.assertEqual(len(rows), 15); self.assertEqual(rows[0]['id'], '0x3c00000034')
        self.assertIsNone(rows[0]['duplicate_xp_cost_raw']); self.assertEqual(rows[0]['name'], f['before']['state']['templates'][0]['name'])
        self.assertIn(('army_experience', None), a.resources(a.DUPLICATE, self.args(f)))

    def test_post_clock_tracks_same_new_instance_without_asserting_no_daily_xp(self):
        f = self.f(); args = self.args(f); current = a.state(f['after_duplicate'], 'ITA', 60793850)
        current['native']['date_raw'] += 1; current['native']['army_xp_raw'] += 100
        self.assertFalse(a.effect(a.DUPLICATE, args, current, after_clock=True))
        self.assertTrue(a.effect(a.DUPLICATE, args, current, after_clock=True, created_handle='0x45000000034'))
        self.assertFalse(a.effect(a.DUPLICATE, args, current, after_clock=True, created_handle='0x4100000034'))


if __name__ == '__main__': unittest.main()
