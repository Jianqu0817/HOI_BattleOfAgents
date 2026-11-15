import copy
import json
from pathlib import Path
import unittest
from own_native_logistics import native_logistics_collections
from native_information import information_from_parsed,frozen_query,IDENTITY

class NativeOwnLogisticsTests(unittest.TestCase):
    def fixture(self):return json.loads((Path(__file__).parent/'fixtures/native_own_logistics_60793823.json').read_text(encoding='utf-8'))
    def test_real_readbacks_preserve_raw_nullable_name_and_scope(self):
        f=self.fixture();r=native_logistics_collections('ITA',60793823,supply_flows=[f['supply_flow']],equipment_needs=[f['equipment_need']])
        self.assertEqual(r['native_supply_flows'][0]['own_source_contribution_total_raw'],986520)
        need=r['native_equipment_needs'][0];self.assertEqual(need['normal_production_total_need_raw'],74500000)
        self.assertIsNone(need['archetype_key']);self.assertIsNone(need['template_breakdown']);self.assertIn('not_template_deficit',need['scope'])
    def test_country_date_type_and_duplicate_fail_closed(self):
        f=self.fixture()
        for country,date in [('GER',60793823),('ITA',60793824),('ITA',None)]:
            with self.assertRaises(ValueError):native_logistics_collections(country,date,equipment_needs=[f['equipment_need']])
        with self.assertRaises(ValueError):native_logistics_collections('ITA',60793823,equipment_needs=[f['equipment_need']]*2)
        f['equipment_need']['normal_production_total_need_raw']=False
        with self.assertRaises(ValueError):native_logistics_collections('ITA',60793823,equipment_needs=[f['equipment_need']])
    def test_supply_nodes_duplicate_and_missing_amount_rejected(self):
        f=self.fixture();s=f['supply_flow'];s['sources'].append(copy.deepcopy(s['sources'][0]))
        with self.assertRaises(ValueError):native_logistics_collections('ITA',60793823,supply_flows=[s])
        s['sources'].pop();del s['sources'][0]['normal_tooltip_contribution_raw']
        with self.assertRaises(ValueError):native_logistics_collections('ITA',60793823,supply_flows=[s])
    def test_same_date_info_and_frozen_queries(self):
        f=self.fixture();p={'date':'1939.12.8.0','countries':{'ITA':{}},'logistics_requested':True}
        info=information_from_parsed(p,'ITA',native_snapshot={'date':p['date'],'date_raw':60793823},native_supply_flows=[f['supply_flow']],native_equipment_needs=[f['equipment_need']])
        observed={'match_id':'test','turn_id':1,'country':'ITA','date':p['date'],'observation_id':'frozen','information_context':info,'divisions':[]}
        q=frozen_query(observed,{k:observed[k] for k in IDENTITY},{'collection':'logistics_native_equipment_needs'})
        self.assertEqual(q['total'],1);self.assertEqual(q['rows'][0]['normal_production_total_need_raw'],74500000)
        with self.assertRaises(ValueError):information_from_parsed(p,'ITA',native_snapshot={'date':'1939.12.7.19','date_raw':60793823},native_equipment_needs=[f['equipment_need']])
if __name__=='__main__':unittest.main()
