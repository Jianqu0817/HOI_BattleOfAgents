"""Own-force naming/mission context without a game process."""
import copy
import unittest
from native_force_context import force_context_from_parsed


class ForceContextTests(unittest.TestCase):
    def setUp(self):
        self.state = {'date': '1939.11.15.14', 'countries': {
            'ITA': {'units': {'fleet': {'id': {'id': 24}, 'name': '第一舰队', 'home_base': 10,
                'strategic_region': {'__items__': [42]}, 'task_force': [
                    {'id': {'id': 7}, 'name': '巡逻队', 'logical_country': 'ITA', 'location': 11,
                     'ship': [{'definition': 'destroyer'}, {'definition': 'destroyer'}],
                     'mission': {'mission': 0}},
                    {'id': {'id': 8}, 'name': '外国舰队', 'logical_country': 'GER'}]}}},
            'GER': {'units': {'fleet': {'id': {'id': 99}, 'name': '不应泄露'}}}},
            'strategic_air': {'air_base': {'id': {'id': 9}, 'state': 12, 'capacity': 400},
                'ITA': {'air_wing_pool': {'id': {'id': 1}, 'definition': 'fighter', 'air_base': {'id': 9},
                    'air_wings': [{'id': {'id': 2}, 'name': '第一联队', 'tag': 'ITA', 'count': 100,
                        'allow_mission_type': 5, 'mission': {'type': 1, 'strategic_region': 42}},
                        {'id': {'id': 3}, 'tag': 'GER', 'name': '外国联队'}]}}}}
        self.context = {'state_names': {'STATE_12': '拉齐奥'}, 'region_names': {'SEA42': '地中海'},
            'map': {'regions': {'42': {'name_key': 'SEA42'}},
                    'provinces': {'10': {'state': 12, 'kind': 'land'}, '11': {'kind': 'sea'}}}}

    def test_named_own_forces_and_unknown_reachability(self):
        result = force_context_from_parsed(self.state, 'ITA', self.context)
        self.assertEqual(len(result['air_wings']), 1)
        air = result['air_wings'][0]
        self.assertEqual(air['name'], '第一联队')
        self.assertEqual(air['base']['name'], '拉齐奥')
        self.assertEqual(air['base']['capacity'], 400)
        self.assertEqual(air['mission_region']['name'], '地中海')
        self.assertEqual([m['code'] for m in air['known_capabilities']], ['air_superiority', 'interception'])
        self.assertIsNone(air['range_km'])
        self.assertIsNone(air['reachable_region_ids'])
        self.assertEqual(result['new_assignment_candidates'], [])
        self.assertEqual(len(result['task_forces']), 1)
        navy = result['task_forces'][0]
        self.assertEqual(navy['ship_count'], 2)
        self.assertEqual(navy['ship_types'], {'destroyer': 2})
        self.assertEqual(navy['mission']['name'], '巡逻')
        self.assertEqual(navy['home_port']['state_name'], '拉齐奥')
        self.assertNotIn('不应泄露', str(result))
        self.assertNotIn('handle', str(result))

    def test_same_date_native_order_wins_and_absent_units_are_excluded(self):
        native = {'date': self.state['date'], 'air': {'units': [
            {'id': 2, 'current': 0, 'region': 0, 'capability_mask': 5}]},
            'navy': {'units': [{'id': 7, 'current': 8, 'regions': []}]}}
        result = force_context_from_parsed(self.state, 'ITA', self.context, native)
        air, navy = result['air_wings'][0], result['task_forces'][0]
        self.assertEqual(air['mission_mask'], 0)
        self.assertFalse(air['saved_order_matches_native'])
        self.assertIsNone(air['executing_mission'])
        self.assertEqual(navy['mission']['name'], '待命')
        self.assertFalse(navy['saved_order_matches_native'])
        self.assertIsNone(navy['path'])
        native['air']['units'] = []
        self.assertEqual(force_context_from_parsed(self.state, 'ITA', self.context, native)['air_wings'], [])

    def test_missing_blocks_names_and_unknown_missions_stay_unknown(self):
        state = copy.deepcopy(self.state)
        del state['strategic_air']
        state['countries']['ITA']['units']['fleet']['task_force'][0]['mission'] = {'mission': 999}
        result = force_context_from_parsed(state, 'ITA')
        self.assertFalse(result['air_data_available'])
        self.assertEqual(result['air_wings'], [])
        self.assertIsNone(result['task_forces'][0]['mission'])
        self.assertIsNone(result['task_forces'][0]['home_port']['state_name'])
        with self.assertRaisesRegex(ValueError, 'date'):
            force_context_from_parsed(state, 'ITA', native_snapshot={'date': '1939.11.16.1'})

class RegionCandidateTests(unittest.TestCase):
    def setUp(self):
        self.context = {'map': {'size': [500, 200], 'provinces': {
            '10': {'state': 1, 'kind': 'land', 'xy': [10, 10]},
            '11': {'state': 2, 'kind': 'land', 'xy': [11, 10]},
            '20': {'kind': 'sea', 'xy': [12, 10]},
            '30': {'state': 99, 'kind': 'land', 'xy': [300, 100]},
            '40': {'kind': 'sea', 'xy': [300, 180]}},
            'regions': {'1': {'provinces': [10], 'naval': False},
                        '2': {'provinces': [11], 'naval': False},
                        '3': {'provinces': [20], 'naval': True},
                        '4': {'provinces': [30], 'naval': False},
                        '5': {'provinces': [40], 'naval': True}}}, 'graph': {'10': [11], '11': [10]}}
        self.forces = {'country': 'ITA', 'date': '1939.11.15.14',
            'air_wings': [{'id': n, 'name': str(n), 'planes': 100, 'base': {'state_id': 1}} for n in [1,2,3]],
            'task_forces': [{'id': n, 'name': str(n), 'fleet': {'id': 10}, 'ship_count': 2,
                'location': {'province_id': 20}, 'home_port': {'province_id': 10}} for n in [7,8]]}
        self.native = {'date': self.forces['date'], 'air': {'country': 'ITA', 'units': [
            {'id': n, 'region': 0, 'current': 0} for n in [1,2,3]]}, 'navy': {'country': 'ITA', 'units': [
            {'id': n, 'fleet_id': 10, 'regions': []} for n in [7,8]]}}

    def candidates(self, **kwargs):
        from native_force_context import region_assignment_candidates
        return region_assignment_candidates(self.forces, self.native, self.context, **kwargs)

    def test_optin_bounds_battle_priority_and_parent_fleet_scope(self):
        self.assertEqual(self.candidates()['action_options'], {'air.region': [], 'navy.regions': []})
        result = self.candidates(enabled=True, own_battles=[{'province_id': 11, 'own_division_ids': [99]},
                                                           {'province_id': 30, 'own_division_ids': [99]}])
        air = result['action_options']['air.region']
        self.assertEqual(len(air), 2)
        self.assertTrue(all(a['args']['target_region'] == 2 for a in air))
        navy = result['action_options']['navy.regions']
        self.assertEqual(len(navy), 1)
        self.assertEqual(navy[0]['args'], {'task_force_id': 7, 'expected_regions': [], 'target_regions': [3]})
        meta = next(c for c in result['context'] if c['action_id'] == navy[0]['id'])
        self.assertEqual(meta['affected_task_force_ids'], [7,8])
        self.assertFalse(meta['mission_change'])

    def test_original_coverage_replaces_geography_for_the_queried_wing(self):
        for wing in self.native['air']['units']:
            wing['handle'] = hex(wing['id'] << 32 | 69)
        known = {'id': 3, 'country': 'ITA', 'availability': 'available', 'wing_handle': '0x300000045',
                 'current_region': 0, 'mission_mask': 0,
                 'regions': [{'region_id': 5, 'covered_provinces': 1, 'total_provinces': 2}]}
        blocked = {'id': 1, 'availability': 'stock_blocked'}
        result = self.candidates(enabled=True, air_coverage=[known, blocked])
        choices = result['action_options']['air.region']
        self.assertEqual(choices[0]['args'], {'wing_id': 3, 'expected_region': 0, 'target_region': 5})
        self.assertNotIn(1, [option['args']['wing_id'] for option in choices])
        self.assertEqual(result['context'][0]['range_coverage'], known['regions'][0])

    def test_no_duplicate_assignments_or_distant_ocean_and_stale_country_rejected(self):
        for wing in self.native['air']['units']:
            wing['region'] = 1
        for tf in self.native['navy']['units']:
            tf['regions'] = [3]
        result = self.candidates(enabled=True)
        self.assertTrue(all(a['args']['target_region'] == 2 for a in result['action_options']['air.region']))
        self.assertEqual(result['action_options']['navy.regions'], [])
        self.native['air']['country'] = 'GER'
        with self.assertRaisesRegex(ValueError, 'country/date'):
            self.candidates(enabled=True)

    def test_saved_port_local_geometry_and_inconsistent_siblings(self):
        for tf in self.forces['task_forces']:
            tf['location'] = {'province_id': 10}
        result = self.candidates(enabled=True)
        self.assertEqual(result['action_options']['navy.regions'][0]['args']['target_regions'], [3])
        self.assertIn('几何候选', result['context'][-1]['basis'])
        self.native['navy']['units'][1]['regions'] = [5]
        self.assertEqual(self.candidates(enabled=True)['action_options']['navy.regions'], [])
        self.context['map']['provinces']['20']['xy'] = [150,100]
        self.native['navy']['units'][1]['regions'] = []
        self.assertEqual(self.candidates(enabled=True)['action_options']['navy.regions'], [])


if __name__ == "__main__":
    unittest.main()
