import copy
import unittest
import native_recruitment as r
from m0_probe import save_game_hours

DATE = save_game_hours('1939.12.13.20') + 5000 * 365 * 24
T, C, L = '0x100000031', '0x20000003f', '0x30000003f'


def state(conveyors=True):
    return {'ok': True, 'schema': r.SCHEMA, 'operation': r.OPERATION, 'country': 'ITA',
            'date_raw': DATE, 'paused': True, 'training_scale': 100000,
            'templates': [{'template_handle': T, 'name': '步兵'}], 'units': [],
            'conveyors': [{'conveyor_handle': C, 'template_handle': T, 'location': 2,
                           'amount': 1, 'lines': [{'line_handle': L, 'amount': 1,
                                                'normal_deploy_gate': False, 'training_raw': 50000,
                                                'max_training_raw': 100000}]}] if conveyors else []}


def parsed():
    return {'date': '1939.12.13.20', 'countries': {'ITA': {'deployment': {
        'military_deployment_conveyor': {'id': {'id': 2, 'type': 63}, 'location': 2,
         'military_deployment_line': {'id': {'id': 3, 'type': 63}, 'military_deployment': {
             'training': .5, 'max_training': 1, 'army_manpower_value': {'value': 6600},
             'army_manpower_need': {'value': 6600}, 'max_manpower': 6600,
             'equipment': {'equipment': {'id': {'id': 2, 'type': 70}, 'amount': 32}}}}}}}}}


class RecruitmentTests(unittest.TestCase):
    def test_legacy_v1_retains_own_operation(self):
        raw = state(False); raw['operation'] = r.LEGACY_OPERATION; raw['schema'] = r.SCHEMAS[r.LEGACY_OPERATION]
        self.assertEqual(r.payload(raw, 'ITA', DATE, 'create', T)[0], r.LEGACY_OPERATION)

    def test_empty_queue_create(self):
        self.assertEqual(r.payload(state(False), 'ITA', DATE, 'create', T)[1], f'build_create ITA {DATE} 0 {T}')

    def test_no_saved_handle_commands(self):
        for h in ('63:2', '0x3f', {'id': 2, 'type': 63}):
            with self.assertRaises(ValueError): r.payload(state(), 'ITA', DATE, 'remove', h)

    def test_date_pause_and_ownership(self):
        for key, value in [('date_raw', DATE+1), ('paused', False), ('country', 'GER')]:
            raw = state(); raw[key] = value
            with self.assertRaises(ValueError): r.state(raw, 'ITA', DATE)
        with self.assertRaises(ValueError): r.payload(state(), 'ITA', DATE, 'remove', '0x40000003f')

    def test_deploy_uses_real_line_gate(self):
        with self.assertRaises(ValueError): r.payload(state(), 'ITA', DATE, 'deploy', C)
        raw = state(); raw['conveyors'][0]['lines'][0]['normal_deploy_gate'] = True
        self.assertIn('build_deploy', r.payload(raw, 'ITA', DATE, 'deploy', C)[1])

    def test_post_exact_build(self):
        quote = {'ok': True, 'operation': r.OPERATION, 'posted': False, 'can_execute': True,
                 'normal_constructor_verified': True, 'probe_snapshot_unchanged': True,
                 'target_handle': C, 'location': 2, 'action': 'location', 'country': 'ITA',
                 'date_raw': DATE, 'conveyor_count_before': 1}
        self.assertIn('post_location', r.payload(state(), 'ITA', DATE, 'location', C, location=2, post=True, quote=quote)[1])
        for key, value in [('action', 'remove'), ('date_raw', DATE+1), ('can_execute', False)]:
            wrong = dict(quote); wrong[key] = value
            with self.assertRaises(ValueError): r.payload(state(), 'ITA', DATE, 'location', C, location=2, post=True, quote=wrong)

    def test_matching_saved_logistics(self):
        enriched = r.with_saved_logistics(state(), 'ITA', DATE, parsed(), '1939.12.13.20')
        line = enriched['conveyors'][0]['lines'][0]
        self.assertEqual(line['manpower']['max_manpower'], 6600)
        self.assertEqual(line['equipment']['equipment']['amount'], 32)
        self.assertNotIn('equipment', state()['conveyors'][0]['lines'][0])

    def test_saved_id_location_training_and_date_drift(self):
        for mutate in (
                lambda p: p.update(date='1939.12.13.21'),
                lambda p: p['countries']['ITA']['deployment']['military_deployment_conveyor'].update(location=3),
                lambda p: p['countries']['ITA']['deployment']['military_deployment_conveyor']['id'].update(id=4),
                lambda p: p['countries']['ITA']['deployment']['military_deployment_conveyor']['military_deployment_line']['military_deployment'].update(training=.6)):
            p = parsed(); mutate(p)
            with self.assertRaises(ValueError): r.with_saved_logistics(state(), 'ITA', DATE, p, '1939.12.13.20')

    def test_missing_components_stay_unknown(self):
        p = parsed(); progress = p['countries']['ITA']['deployment']['military_deployment_conveyor']['military_deployment_line']['military_deployment']
        del progress['equipment']; del progress['max_manpower']
        line = r.with_saved_logistics(state(), 'ITA', DATE, p, '1939.12.13.20')['conveyors'][0]['lines'][0]
        self.assertIsNone(line['equipment']); self.assertIsNone(line['manpower']['max_manpower'])

    def test_create_remove_effect(self):
        result = r.effect(state(False), state(), 'ITA', DATE, 'create', T)
        self.assertEqual(result['created_line_handle'], L)
        self.assertTrue(r.effect(state(), state(False), 'ITA', DATE, 'remove', C)['effect_verified'])
        broken = state(); broken['units'] = ['0x100001269']
        with self.assertRaises(ValueError): r.effect(state(False), broken, 'ITA', DATE, 'create', T)

    def test_deploy_same_template_identity(self):
        before = state(); before['conveyors'][0]['lines'][0]['normal_deploy_gate'] = True
        after = state(False); after['units'] = ['0x100001269']; after['unit_templates'] = {'0x100001269': T}
        self.assertEqual(r.effect(before, after, 'ITA', DATE, 'deploy', C)['created_unit_handles'], ['0x100001269'])
        after['unit_templates']['0x100001269'] = '0x900000031'
        with self.assertRaises(ValueError): r.effect(before, after, 'ITA', DATE, 'deploy', C)

    def test_location_gate_changes_are_derived(self):
        new = state(); new['conveyors'][0]['location'] = 3
        new['conveyors'][0]['lines'][0]['normal_deploy_gate'] = True
        self.assertTrue(r.effect(state(), new, 'ITA', DATE, 'location', C, location=3)['effect_verified'])
        new['conveyors'][0]['lines'][0]['training_raw'] = 90000
        with self.assertRaises(ValueError): r.effect(state(), new, 'ITA', DATE, 'location', C, location=3)


if __name__ == '__main__': unittest.main()
