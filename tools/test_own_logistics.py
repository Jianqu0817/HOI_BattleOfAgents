"""Pure own logistics projection and opt-in parser contracts."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

from own_logistics import logistics_from_parsed
from parse_save import load_save
from native_information import information_from_parsed, frozen_query, IDENTITY


class OwnLogisticsTests(unittest.TestCase):
    def fixture(self):
        return json.loads((Path(__file__).parent/'fixtures/own_logistics_19391207.json').read_text(encoding='utf-8'))

    def test_real_source_unit_and_explicit_zero_vs_unknown(self):
        p=self.fixture(); out=logistics_from_parsed(p,'ITA')['query_collections']
        self.assertEqual(out['unit_logistics'][0]['template_id'],60)
        self.assertEqual(out['unit_logistics'][0]['army_current_supply_ratio_raw'],120)
        self.assertEqual(out['supply_transport'][0]['assigned_trucks'],0)
        self.assertIsNone(out['supply_transport'][0]['priority_raw'])
        self.assertIsNone(out['supply_nodes'])

    def test_missing_units_and_trucks_unknown_not_zero(self):
        p={'countries':{'ITA':{}},'date':'1939.12.7.19','supply_system_2':{'countries':{'ITA':{}}}}
        out=logistics_from_parsed(p,'ITA')['query_collections']
        self.assertIsNone(out['unit_logistics']);self.assertIsNone(out['equipment_requests'])
        self.assertIsNone(out['supply_transport'][0]['assigned_trucks'])
        self.assertIsNone(out['supply_transport'][0]['unfilled_truck_assignment'])

    def test_truck_assignment_difference_is_not_route_bottleneck(self):
        p=self.fixture();p['supply_system_2']['countries']['ITA']={'truck':{'__items__':[{'count':377},{'count':72}]},'wanted_supply_trucks':450}
        r=logistics_from_parsed(p,'ITA')['query_collections']['supply_transport'][0]
        self.assertEqual(r['unfilled_truck_assignment'],1)
        self.assertIn('not_proven_route_bottleneck',r['semantics'])

    def test_native_matching_and_foreign_logical_owner_filter_first(self):
        p=self.fixture(); unit=copy.deepcopy(p['countries']['ITA']['units']['division'][0]);unit['id']={'id':99};unit['logical_country']='GER'
        p['countries']['ITA']['units']['division'].append(unit)
        r=logistics_from_parsed(p,'ITA',matched_ids={99})['query_collections']
        self.assertEqual(r['unit_logistics'],[]);self.assertEqual(r['equipment_requests'],[])
        self.assertEqual(r['template_base_requirements'][0]['own_division_ids'],[])

    def test_template_base_requirements_and_incomplete_definition(self):
        p=self.fixture();static={'definitions':{'infantry':{'need':{'infantry_equipment':100}},'engineer':{'need':{'support_equipment':30}},'artillery':{'need':{'artillery_equipment':12}}}}
        r=logistics_from_parsed(p,'ITA',unit_requirements=static)['query_collections']['template_base_requirements'][0]
        self.assertEqual(r['base_equipment_need'],{'infantry_equipment':600,'support_equipment':30,'artillery_equipment':12})
        del static['definitions']['engineer']
        r=logistics_from_parsed(p,'ITA',unit_requirements=static)['query_collections']['template_base_requirements'][0]
        self.assertIsNone(r['base_equipment_need']);self.assertEqual(r['unresolved_components'],['engineer'])

    def test_dated_requests_keep_date_and_own_template_not_current_deficit(self):
        p=self.fixture();u=p['countries']['ITA']['units']['division'][0]
        u['requests']={'date':'1939.12.1.2','reinforcement':{'request':{'date':'1939.12.4.15','need':{'infantry_equipment':2}}}}
        r=logistics_from_parsed(p,'ITA')['query_collections']['equipment_requests'][0]
        self.assertEqual((r['division_id'],r['template_id'],r['request_date']),(1090,60,'1939.12.4.15'))
        self.assertEqual(r['need_by_archetype'],{'infantry_equipment':2})
        self.assertIn('not_current',r['semantics'])

    def test_air_own_history_excludes_enemy_ally_and_wrong_viewer(self):
        p=self.fixture();p['strategic_air']={'ITA':{'combat_history':{'1':{'tag':'ITA','friend':[{'tag':'ITA','id':1,'time':4},{'tag':'GER','id':2}], 'enemy':{'tag':'ENG','id':3}},'2':{'tag':'GER','friend':{'tag':'ITA','id':4}}}}}
        r=logistics_from_parsed(p,'ITA')['query_collections']['air_own_history']
        self.assertEqual([x['wing_id'] for x in r],[1]);self.assertNotIn('ENG',json.dumps(r))

    def test_real_naval_report_requires_shown_and_own_tag(self):
        p=self.fixture();r=logistics_from_parsed(p,'ITA')['query_collections']['naval_own_reports']
        self.assertEqual(len(r),1);self.assertEqual((r[0]['report_id'],r[0]['report_date']),(14979,'1939.11.10.8'))
        self.assertIsNone(r[0]['enemy_details']);self.assertGreater(len(r[0]['own_ships']),0)
        del p['naval_combat_result'][0]['shown_to_countries']
        self.assertEqual(logistics_from_parsed(p,'ITA')['query_collections']['naval_own_reports'],[])

    def test_default_parser_unchanged_optin_scopes_and_retains_all_reports(self):
        text='HOI4txt\ndate="1939.12.7.19" countries={ITA={} GER={}} supply_system_2={countries={ITA={wanted_supply_trucks=0} GER={wanted_supply_trucks=88}}} naval_combat_result={id={id=1}} naval_combat_result={id={id=2}} combat_log={tag="GER"} combat_log={tag="ITA"}'
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'source.hoi4';path.write_text(text,encoding='utf-8')
            old=load_save(path,['ITA']);new=load_save(path,['ITA'],logistics=True)
        self.assertNotIn('supply_system_2',old);self.assertNotIn('naval_combat_result',old)
        self.assertEqual(set(new['supply_system_2']['countries']),{'ITA'})
        self.assertEqual(len(new['naval_combat_result']),2)
        self.assertEqual([r['tag'] for r in new['combat_log']],['ITA'])
        self.assertTrue(new['logistics_requested'])

    def test_frozen_query_binding_and_pagination(self):
        p=self.fixture();info=information_from_parsed(p,'ITA')
        o={'match_id':'test','turn_id':0,'country':'ITA','date':p['date'],'observation_id':'offline','information_context':info,'divisions':[]}
        identity={k:o[k] for k in IDENTITY}
        q={'collection':'logistics_naval_own_reports','limit':1}
        r=frozen_query(o,identity,q);self.assertEqual(r['total'],1)
        o['information_context']['logistics']['date']='1939.12.8.19'
        with self.assertRaises(ValueError):frozen_query(o,identity,q)


if __name__=='__main__':unittest.main()
