import copy
import json
import unittest
from unittest.mock import patch

from country_systems import build_country_systems, battle_equipment_changes


class CountrySystemsTests(unittest.TestCase):
    def test_global_doctrine_parse_is_opt_in_and_country_scoped_before_projection(self):
        from pathlib import Path
        import tempfile
        from parse_save import load_save
        text = '''HOI4txt
date="1939.12.6.16"
countries={ITA={units={
 division={id={id=1 type=51} logical_country=ITA division_template_id={id=7 type=52}}
 division={id={id=2 type=51} logical_country=GER division_template_id={id=7 type=52}}
}} GER={}}
division_templates={
 division_template={country=GER id={id=8 type=52} name=FOREIGN_TEMPLATE}
 division_template={country=ITA id={id=7 type=52} name=infantry regiments={infantry={x=0 y=0}} support={engineer={x=0 y=0}}}
}
doctrine={countries={
 {folder={{folder=land}}}
 {country=GER folder={{folder=land grand_doctrine=FOREIGN_SECRET}}}
 {country=ITA folder={{folder=land grand_doctrine=grand_battleplan tracks={
  {sub_doctrine=great_war_infantry rewards=1 mastery=160.25 mastery_bank=0 daily_mastery=0.53}
  {rewards=0 mastery=0 mastery_bank=23.64 daily_mastery=0.33}
 }}} enable_tactic={41 21 19}}
}}
'''
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'fixture.hoi4'; path.write_text(text, encoding='utf-8')
            legacy = load_save(path, ['ITA'])
            self.assertNotIn('doctrine', legacy)
            self.assertNotIn('division_templates', legacy)
            parsed = load_save(path, ['ITA'], country_systems=True)
        self.assertNotIn('FOREIGN_SECRET', json.dumps(parsed))
        self.assertNotIn('FOREIGN_TEMPLATE', json.dumps(parsed))
        result = build_country_systems(parsed, 'ITA')
        rows = result['query_collections']['doctrine_folders']
        self.assertEqual(result['summary']['grand_doctrines'], {'land': 'grand_battleplan'})
        self.assertEqual(rows[0]['tracks'][0]['mastery'], 160.25)
        self.assertEqual(rows[0]['tracks'][1]['saved_track_ordinal'], 1)
        self.assertEqual(rows[0]['tracks'][1]['command_identity_status'], 'not_a_native_command_id')
        template = result['query_collections']['division_templates'][0]
        self.assertEqual(template['id'], '52:7')
        self.assertEqual(template['own_division_ids'], [1])
        self.assertEqual(build_country_systems(parsed, 'ITA', matched_unit_ids=[])['query_collections']['division_templates'][0]['own_division_ids'], [])
        self.assertEqual(template['regiments']['infantry'], {'x': 0, 'y': 0})
        self.assertEqual(template['support']['engineer'], {'x': 0, 'y': 0})
        self.assertEqual(result['summary']['division_template_count'], 1)
        self.assertIsNone(build_country_systems({'countries': {'ITA': {}}}, 'ITA')['query_collections']['doctrine_folders'])
        duplicate = copy.deepcopy(parsed); duplicate['doctrine']['countries']['__items__'] *= 2
        with self.assertRaises(ValueError): build_country_systems(duplicate, 'ITA')

    def test_scientific_programs_match_same_country_facility_and_recorded_project_links(self):
        from native_information import IDENTITY, frozen_query
        province = 13070
        scientist = {'id': 1467, 'type': 73}
        facility = {'id': 3, 'type': 83}
        project = {'id': {'id': 19, 'type': 86}, 'start': True, 'completed': False,
                   'program': facility, 'progress': {'current_state': 0, 'prototype_state': {
                       'project_progress': 96, 'iterations': 5, 'phase_progress': 16.84595}},
                   'flags': {'HIDDEN_EVENT_MARKER': True}}
        program = {'country': 'ENG', 'id': facility, 'project': 'sp_test',
                   'building': 'naval_facility', 'supply': {'tag': 'ENG', 'province_id': province},
                   'scientist': {'scientist': scientist}, 'unread_prototype_rewards': 5}
        parsed = {'date': '1939.12.7.2', 'countries': {'ENG': {
            'characters': {'character_status': [{'character': scientist, 'scientist': True}]},
            'program_status': {'program': [program, {**program, 'country': 'ITA', 'building': 'air_facility'}],
                               'project_pool': {'project': {'sp_test': project, 'sp_locked': {
                                   **project, 'id': {'id': 20, 'type': 86}, 'start': False}}},
                               'breakthrough': {'specialization_naval': 14411}},
        }}, 'provinces': {str(province): {'buildings': {'naval_facility': {'level': 1, 'healthy_levels': 1}}}}}
        result = build_country_systems(parsed, 'ENG', include_scientific_programs=True)
        self.assertEqual(result['summary']['special_research'], {'facility_count': 1, 'active_program_count': 1})
        self.assertNotIn('HIDDEN_EVENT_MARKER', json.dumps(result))
        self.assertNotIn('sp_locked', json.dumps(result))
        own = {'match_id': 'science', 'turn_id': 1, 'country': 'ENG', 'date': parsed['date'],
               'date_raw': 60793801, 'observation_id': 'bound-science', 'divisions': [],
               'information_context': {'country': 'ENG', 'date': parsed['date'], 'country_systems': result}}
        identity = {key: own[key] for key in IDENTITY}
        project_row, = frozen_query(own, identity, {'collection': 'systems_special_projects'})['rows']
        self.assertEqual(project_row['facility_id'], '83:3')
        self.assertEqual(project_row['progress_raw']['phase_progress'], 16.84595)
        facility_row, = frozen_query(own, identity, {'collection': 'systems_research_facilities',
                                                      'province_id': province})['rows']
        self.assertEqual((facility_row['scientist_id'], facility_row['level']), ('73:1467', 1))
        self.assertNotIn('special_research', build_country_systems(parsed, 'ENG')['summary'])
        project['program'] = {'id': 12, 'type': 83}
        partial = build_country_systems(parsed, 'ENG', include_scientific_programs=True)
        self.assertIsNone(partial['query_collections']['special_projects'][0]['facility_id'])

    def test_equipment_delta_requires_cumulative_own_logs_without_resets(self):
        def information(date, rows, scope='own_country', duration=10):
            return {'country': 'ITA', 'date': date, 'battles': [{'battle_id': 1, 'role': 'attacker', 'duration_raw': duration,
                'losses': {'scope': scope, 'period': 'battle_log_cumulative', 'equipment_lost': rows}}]}
        old = information('1939.11.20.14', [{'equipment_id': 3, 'amount': 2}])
        now = information('1939.11.21.14', [{'equipment_id': 3, 'amount': 5}, {'equipment_id': 4, 'amount': 1}], duration=20)
        self.assertEqual(battle_equipment_changes(now, old)[0]['equipment_lost'], [{'equipment_id': 3, 'amount': 3}, {'equipment_id': 4, 'amount': 1}])
        for changed in (information(now['date'], None), information(now['date'], [], duration=1),
                        information(now['date'], [{'equipment_id': 3, 'amount': 1}], duration=20),
                        information(now['date'], [], scope='unknown_mixed_or_missing_tags')):
            self.assertIsNone(battle_equipment_changes(changed, old)[0]['equipment_lost'])
        self.assertIsNone(battle_equipment_changes(now, None)[0]['equipment_lost'])
        known_empty = information(old['date'], [], duration=5)
        self.assertEqual(len(battle_equipment_changes(now, known_empty)[0]['equipment_lost']), 2)
        with self.assertRaises(ValueError):
            build_country_systems({'date': now['date'], 'countries': {'ITA': {}}}, 'ITA', information=now,
                                  previous_information=dict(old, country='GER'))
    def test_explicit_paths_scope_and_read_only_record_identity(self):
        own = {'command_power': 12, 'experience_status': {'army_experience': 4},
               'units': {'division': [{'id': {'id': 7}, 'logical_country': 'ITA'}, {'id': {'id': 8}, 'logical_country': 'GER'}]},
               'theatres': {'theatre': {'id': {'id': 1, 'type': 67}, 'unit': [{'id': 7}, {'id': 8}],
                   'orders_group': {'id': {'id': 3, 'type': 53}, 'name': 'army',
                      'member': [{'unit': {'id': 7}}, {'unit': {'id': 8}}],
                      'order_instance': {'type': 5, 'states': {'__items__': [1]}, 'scheduled_member': 'DO_NOT_PROJECT'}}}},
               'deployment': {'military_deployment_conveyor': {'id': {'type': 64, 'id': 2}, 'name': 'infantry',
                   'military_deployment_line': {'id': {'type': 63, 'id': 3}, 'military_deployment': {'training': .4, 'max_training': 1}}}},
               'characters': {'character_status': {'character': {'id': 4, 'type': 73}, 'advisor': True}},
               'occupation_status': {'occupation': {'ETH': {'occupation_law': 'law', 'resistance': 11.5}}},
               'intelligence_agency': {'name': 'agency', 'building': 77, 'cryptology': {'secret': 'DO_NOT_PROJECT'}},
               'intel': {'enemy_truth': 'DO_NOT_PROJECT'}, 'delayed_event': {'key': 'DO_NOT_PROJECT'}}
        source = {'date': '1939.11.21.14', 'countries': {'ITA': own, 'GER': {'secret': 'DO_NOT_PROJECT'}}}
        before = copy.deepcopy(source)
        r = build_country_systems(source, 'ITA')
        q = r['query_collections']
        self.assertEqual(q['land_theatres'][0]['own_division_ids'], [7])
        self.assertEqual(q['army_groups'][0]['own_division_ids'], [7])
        self.assertNotIn('scheduled_member', q['army_groups'][0]['orders'][0])
        self.assertEqual(q['recruitment'][0]['id'], '64:2')
        self.assertEqual(q['recruitment'][0]['lines'][0]['training'], .4)
        self.assertEqual(q['character_roles'][0]['id'], '73:4')
        self.assertEqual(q['occupation'][0]['occupied_country'], 'ETH')
        self.assertNotIn('DO_NOT_PROJECT', json.dumps(r))
        self.assertEqual(source, before)
        own['units']['division'][0]['id'] = [{'id': 7, 'type': 51}, {'id': 700, 'type': 51}]
        self.assertEqual(build_country_systems(source, 'ITA')['query_collections']['land_theatres'][0]['own_division_ids'], [7])
        self.assertEqual(build_country_systems(source, 'ITA', matched_unit_ids=[])['query_collections']['land_theatres'][0]['own_division_ids'], [])

    def test_occupation_exposes_only_active_states_and_does_not_infer_default_law(self):
        own = {'occupation_status': {'priority': 2, 'division_template_id': {'id': 705, 'type': 52},
                'occupation': {'LUX': {'states': {'__items__': [8, 7]},
                'occupation_law_list': {'8': 'military_governor_occupation', '9': 'STALE_FOREIGN_RECORD'},
                'state_garrison_data': {'7': {'equipment_need': {}}, '8': {
                    'strength_ratio': .5, 'army_manpower_need': 231,
                    'equipment_need': {'infantry_equipment': 20.75}, 'private': 'DO_NOT_PROJECT'},
                    '9': {'army_manpower_need': 54321}}}}}}
        scoped = build_country_systems({'countries': {'GER': own}}, 'GER')['query_collections']
        self.assertEqual(scoped['garrison_policy'], [
            {'id': 'own_garrison_policy', 'country': 'GER', 'priority': 2,
             'division_template_id': {'id': 705, 'type': 52}}])
        result = scoped['occupation']
        self.assertEqual(result[0]['state_rows'], [
            {'state_id': 7, 'recorded_law': None, 'garrison': {'equipment_need': {}}},
            {'state_id': 8, 'recorded_law': 'military_governor_occupation', 'garrison': {
                'strength_ratio': .5, 'army_manpower_need': 231, 'equipment_need': {'infantry_equipment': 20.75}}}])
        self.assertNotIn('DO_NOT_PROJECT', json.dumps(result))
        self.assertNotIn('STALE_FOREIGN_RECORD', json.dumps(result))

    def test_resistance_requires_selected_controller_and_active_occupation_origin(self):
        from pathlib import Path
        import tempfile
        from parse_save import load_save

        text = '''HOI4txt
date="1939.12.6.16"
states={
 8={owner=GER resistance={resistance=1.19 resistance_speed=0.19 resistance_target=55
    compliance=0.0285 occupied_country_tag=LUX operational_status=yes}}
 9={owner=POL controller=GER resistance={resistance=0 occupied_country_tag=POL}}
 10={owner=POL controller=ITA resistance={resistance=98 compliance=12 occupied_country_tag=POL}}
 11={owner=POL controller=GER resistance={resistance=12 occupied_country_tag=LUX}}
}
countries={GER={occupation_status={occupation={LUX={states={8}} POL={states={9 10 11}}}}}}
'''
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "state_occupation.hoi4"
            path.write_text(text, encoding="utf-8")
            self.assertNotIn("resistance", load_save(path, ["GER"])["states"]["8"])
            parsed = load_save(path, ["GER"], country_systems=True)
        self.assertNotIn("resistance", parsed["states"]["10"])
        own = {r["id"]: r["state_rows"] for r in build_country_systems(parsed, "GER")["query_collections"]["occupation"]}
        self.assertEqual(own["LUX"][0]["resistance_compliance"],
                         {"resistance": 1.19, "resistance_speed": .19, "resistance_target": 55,
                          "compliance": .0285, "operational_status": True})
        self.assertEqual(own["POL"][0]["resistance_compliance"], {"resistance": 0})
        self.assertTrue(all("resistance_compliance" not in r for r in own["POL"][1:]))

    def test_garrison_support_shows_only_the_own_saved_contract_side(self):
        source = {'countries': {
            'GER': {'occupation_status': {'foreign_manpower': {'value': {'tag': 'ROM', 'value': 45000}}}},
            'ROM': {'occupation_status': {'foreign_manpower_receiver': {'__items__': ['GER']},
                                          'foreign_manpower_date': {'GER': '1939.12.19.3'}}},
            'ITA': {'occupation_status': {}},
        }}
        def own(tag):
            return build_country_systems(source,tag)['query_collections']['garrison_support']
        self.assertEqual(own('GER'),[{'id':'receiving:ROM','country':'GER','peer':'ROM','role':'receiving',
                                     'manpower':45000,'since':None}])
        self.assertEqual(own('ROM'),[{'id':'providing:GER','country':'ROM','peer':'GER','role':'providing',
                                     'manpower':None,'since':'1939.12.19.3'}])
        self.assertEqual(own('ITA'),[])

    def test_missing_and_known_empty_are_distinct(self):
        unknown = build_country_systems({'countries': {'ITA': {}}}, 'ITA')
        empty = build_country_systems({'countries': {'ITA': {'characters': {'character_status': []},
            'deployment': {'military_deployment_conveyor': []}, 'occupation_status': {'occupation': {}}}}}, 'ITA')
        self.assertIsNone(unknown['summary']['recruitment_queue_count'])
        self.assertEqual(empty['summary']['recruitment_queue_count'], 0)
        self.assertIsNone(unknown['query_collections']['occupation'])
        self.assertEqual(empty['query_collections']['occupation'], [])
        with self.assertRaises(ValueError): build_country_systems({'countries': {}}, 'ITA')

    def test_matching_capture_reuses_one_parse_and_queries_keep_scope_and_identity(self):
        from native_capture import read_matching_military
        from native_information import information_brief, frozen_query, IDENTITY
        snapshots = {tag: {'control': {'date_raw': 100}, 'date': '1939.11.21.14',
                          'divisions': {'units': []}, 'air': {'units': []}}
                     for tag in ('GER', 'ITA')}
        parsed = {'date': '1939.11.21.14', 'countries': {
            'ITA': {'command_power': 12, 'characters': {'character_status': []}},
            'GER': {'command_power': 99}}}
        with patch('parse_save.load_save', return_value=parsed) as loader:
            military = read_matching_military('explicit.hoi4', snapshots, country_systems_information=True)
        loader.assert_called_once()
        self.assertEqual(loader.call_args.kwargs, {'country_systems': True, 'logistics': True})
        info = military['ITA']['information_context']
        own = {'match_id': 'systems', 'turn_id': 1, 'country': 'ITA', 'date': parsed['date'],
               'date_raw': 100, 'observation_id': 'bound', 'divisions': [], 'information_context': info}
        identity = {k: own[k] for k in IDENTITY}
        result = frozen_query(own, identity, {'collection': 'systems_command_resources', 'limit': 1})
        self.assertEqual(result['rows'][0]['value'], 12)
        self.assertEqual(frozen_query(own, identity, {'collection': 'systems_character_roles'})['rows'], [])
        brief = information_brief(own)
        self.assertNotIn('query_collections', brief['country_systems'])
        self.assertNotIn('99', json.dumps(brief['country_systems']))
        bad = copy.deepcopy(own); bad['information_context']['country_systems']['country'] = 'GER'
        with self.assertRaises(ValueError): information_brief(bad)
        with patch('parse_save.load_save', return_value=parsed):
            legacy = read_matching_military('explicit.hoi4', snapshots)
        self.assertNotIn('country_systems', legacy['ITA']['information_context'])


if __name__ == '__main__': unittest.main()
