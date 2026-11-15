import copy
import json
from pathlib import Path
import tempfile
import unittest
from country_management import build_country_management
from country_management_static import load_static_index

ROOT = Path(__file__).resolve().parents[1]

class CountryManagementTests(unittest.TestCase):
    def test_real_countries(self):
        fixture = json.loads((ROOT/'tools/fixtures/country_management_19391121.json').read_text(encoding='utf8'))
        for tag, idle, count in [('GER',1,18), ('ITA',2,1)]:
            own = fixture['countries'][tag]['own']
            before = copy.deepcopy(own)
            result = build_country_management({'date':fixture['source_date'],'countries':{tag:own}},tag)
            self.assertEqual(result['research']['idle_slot_count'],idle)
            self.assertEqual(len(result['research']['slots']),5)
            self.assertTrue(all(r['raw'].get('level',0)>0 for r in result['research']['researched']))
            self.assertTrue(all(r['technology_record_raw'].get('research_points') is not None for r in result['research']['slots'] if not r['empty']))
            self.assertEqual(len(result['construction']['queue']),count)
            self.assertEqual(result['politics']['political_power']['value'],fixture['countries'][tag]['expected']['political_power'])
            self.assertEqual(result['focus']['progress']['value'],fixture['countries'][tag]['expected']['focus_progress_raw'])
            self.assertIsNone(result['politics']['manpower_reserve']['value'])
            self.assertEqual(result['production']['military_lines'][0]['raw'],own['production']['military_lines'][0])
            self.assertIsNone(result['production']['military_lines'][0]['factory_efficiency']['aggregate'])
            self.assertTrue(all(isinstance(r['id'],str) for rows in result['query_collections'].values() if rows for r in rows))
            self.assertEqual(own,before)
            if tag == 'ITA':
                self.assertIsNone(result['production']['allocation']['military_lines']['active'])
                self.assertEqual(result['construction']['queue'][0]['kind'],'repair')
    def test_explicit_paths_and_scope(self):
        own = {'units':{'political_power':999,'manpower':800,'stability':99},'politics':{'political_power':5}, 'manpower':{'ratio':525000}}
        result = build_country_management({'date':'1','countries':{'GER':own,'ITA':{'politics':{'political_power':'ENEMY_SECRET'}}},
                                           'states':{'1':{'owner':'ITA','buildings':{'secret':'ENEMY_SECRET'}},'2':{'owner':'GER','buildings':{'arms_factory':{'level':5}}}}},'GER')
        self.assertEqual(result['politics']['political_power']['value'],5)
        self.assertIsNone(result['politics']['stability']['value'])
        self.assertNotIn('ENEMY_SECRET',json.dumps(result))
        self.assertEqual(len(result['construction']['owned_buildings']),1)
        self.assertIsNone(result['production']['effective_available_capacity']['value'])
    def test_missing_and_empty_are_distinct(self):
        missing = build_country_management({'countries':{'GER':{}}},'GER')
        empty = build_country_management({'countries':{'GER':{'technology':{'slots':{},'technologies':{}},'production':{'general_lines':{'building':[]},'military_lines':[]}}}},'GER')
        self.assertIsNone(missing['research']['idle_slot_count'])
        self.assertEqual(empty['research']['idle_slot_count'],0)
        self.assertIsNone(missing['construction']['queue'])
        self.assertEqual(empty['construction']['queue'],[])
        with self.assertRaises(ValueError): build_country_management({'countries':{}},'GER')
    def test_singleton_repeated_and_unverified(self):
        own = {'technology':{'slots':{'empty':[{}, {'points':2}],'x':{'points_factor':1.2}},'technologies':{'done':{'level':1}}},
               'politics':{'ideas':{'__items__':['unknown_idea']}},
               'focus_tree':'tree','focus':{'current':'focus','completed':'old','paused':True,'progress':13},
               'production':{'military_lines':{'id':{'id':4,'type':56},'active_factories':2,'requested_factories':3,'resources':{'__items__':[{'resource':'steel','need':2},{}]}},
                             'general_lines':{'building':{'id':{'id':9,'type':59},'amount':1,'building':{'template':'bunker','location':5}}}}}
        static={'focuses':{'focus':{'available':'always = no'}},'focus_trees':{'tree':{'focuses':{'focus':{}}}},'buildings':{'bunker':{'raw':{'level_cap':{'province_max':10}}}}}
        result=build_country_management({'date':'1','countries':{'GER':own}},'GER',static_index=static)
        self.assertEqual(result['research']['idle_slot_count'],2)
        self.assertEqual(result['politics']['ideas'][0]['category'],'unknown')
        self.assertIsNone(result['politics']['ideas'][0]['name'])
        self.assertEqual(result['query_collections']['military_production'][0]['id'],'56:4')
        self.assertEqual(result['query_collections']['military_production'][0]['native_handle'],{'id':4,'type':56})
        self.assertTrue(all(r['native_slot_id'] is None for r in result['research']['slots']))
        self.assertEqual(result['focus']['static_options'][0]['availability'],'not_engine_verified')
        self.assertEqual(result['construction']['queue'][0]['location_kind'],'province')
        self.assertEqual(result['production']['allocation']['military_lines']['known_gaps'],1)
        self.assertEqual(len(result['resources']['production_shortages']),1)
    @unittest.skipUnless((ROOT/'.deps/hoi4-live-tools/hoi4_live').is_dir(), 'requires pinned HLT static-index dependency')
    def test_mod_override_and_replace_path(self):
        with tempfile.TemporaryDirectory() as temp:
            base=Path(temp)/'game'; mod=Path(temp)/'mod'
            for root in (base,mod):
                (root/'common/ideas').mkdir(parents=True)
                (root/'localisation').mkdir()
            (base/'common/ideas/a.txt').write_text('ideas = { country = { spirit = { cost = 1 } } }')
            (mod/'common/ideas/a.txt').write_text('ideas = { country = { spirit = { cost = 7 available = { always = no } } } }')
            (base/'localisation/base_l_simp_chinese.yml').write_text('l_simp_chinese:\n spirit:0 "Base"',encoding='utf8')
            (mod/'localisation/mod_l_simp_chinese.yml').write_text('l_simp_chinese:\n spirit:0 "Mod"',encoding='utf8')
            index=load_static_index(str(base),[{'path':str(mod),'replace_path':[]}])
            self.assertEqual(index['ideas']['spirit']['raw']['cost'],7)
            self.assertEqual(index['ideas']['spirit']['category'],'national_spirit')
            self.assertEqual(index['names']['spirit'],'Mod')
            (mod/'common/ideas/a.txt').unlink()
            index=load_static_index(str(base),[{'path':str(mod),'replace_path':['common/ideas']}])
            self.assertNotIn('spirit',index['ideas'])
    def test_equipment_lookup_only_referenced_variant(self):
        parsed={'countries':{'GER':{'production':{'military_lines':{'equipment_variant_index':{'id':1,'type':70}}}}},
                'equipments':{'rifle':[{'id':{'type':70,'id':1},'name':'Own rifle'}, {'id':{'id':2,'type':70},'name':'SECRET'}]}}
        result=build_country_management(parsed,'GER')
        self.assertEqual(result['production']['military_lines'][0]['equipment']['name'],'Own rifle')
        self.assertNotIn('SECRET',json.dumps(result))

if __name__=='__main__': unittest.main()
