import copy
import json
from pathlib import Path
import unittest
from own_native_logistics import (
    AVAILABILITY_COLLECTION, AVAILABILITY_OPERATION, HUB_COLLECTION, HUB_OPERATION,
    native_logistics_collections, supply_availability_rows, supply_hub_rows,
)
from native_information_requests import collect_country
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
class NativeOwnSupplyTests(unittest.TestCase):
    def availability(self, **kwargs):
        return dict(dict(ok=True, schema='iron.native-own-supply-availability.v1', country='ENG',
                         date_raw=100, province_id=2038, source='normal_supply_province_tooltip_0x16d4a60',
                         state_local_raw=100000, province_local_node_raw=200000,
                         eligible_hub_flow_raw=271111, hub_flow_deduction_raw=47111, remaining_raw=524000),
                    **kwargs)

    def hub(self, **kwargs):
        return dict(dict(ok=True, schema='iron.native-own-supply-hub.v1', country='ENG', date_raw=100,
                         province_id=385, source='normal_supply_hub_tooltip_0x16d6050',
                         hub={'kind': 'rail_hub', 'connection': 'connected', 'capital_province_id': 6103,
                              'capital_capacity_raw': 16380000, 'connection_supply_raw': 1500000,
                              'bottlenecks': [
                                  {'kind': 'railway', 'from_province_id': 3379, 'to_province_id': 385, 'capacity_raw': 1500000},
                                  {'kind': 'railway', 'from_province_id': 6103, 'to_province_id': 9315, 'capacity_raw': 1500000}]}),
                    **kwargs)

    def test_collect_and_freeze_supply_rows_separately(self):
        calls = []

        def call(op, payload):
            calls.append((op, payload))
            return self.hub() if op == HUB_OPERATION else self.availability()

        snapshot = {'date': '1936.1.1.0', 'date_raw': 100}
        inputs = collect_country(call, 'ENG', 100, {'supply_availability': [2038], 'supply_hubs': [385]})
        info = information_from_parsed({'date': snapshot['date'], 'countries': {'ENG': {}}, 'logistics_requested': True},
                                       'ENG', native_snapshot=snapshot, **inputs)
        observed = {'match_id': 'test', 'turn_id': 1, 'country': 'ENG', **snapshot,
                    'observation_id': 'native-supply', 'information_context': info, 'divisions': []}
        identity = {key: observed[key] for key in IDENTITY}
        hub = frozen_query(observed, identity, {'collection': HUB_COLLECTION, 'ids': [385]})['rows'][0]['hub']
        province = frozen_query(observed, identity, {'collection': AVAILABILITY_COLLECTION, 'province_id': 2038})['rows'][0]
        self.assertEqual(calls, [(HUB_OPERATION, 'hub ENG 100 385'), (AVAILABILITY_OPERATION, 'remaining ENG 100 2038')])
        self.assertEqual(hub['connection_supply'], 15)
        self.assertEqual(len(hub['bottlenecks']), 2)
        self.assertEqual(province['remaining'], 5.24)
        observed['date_raw'] = 101
        with self.assertRaisesRegex(ValueError, 'another frozen date'):
            frozen_query(observed, identity, {'collection': AVAILABILITY_COLLECTION})

    def test_hub_rejects_cross_scope_and_does_not_create_routes(self):
        missing = self.hub(hub=None)
        self.assertIsNone(supply_hub_rows([missing], 'ENG', 100)[0]['hub'])
        disconnected = self.hub()
        disconnected['hub'].update(connection='disconnected', connection_supply_raw=None, bottlenecks=None)
        self.assertIsNone(supply_hub_rows([disconnected], 'ENG', 100)[0]['hub']['bottlenecks'])
        self.assertIsNone(supply_hub_rows([disconnected], 'ENG', 100)[0]['hub']['connection_supply'])
        with self.assertRaisesRegex(ValueError, 'requested provinces'):
            supply_hub_rows([self.hub()], 'ENG', 100, expected_provinces=[386])
        with self.assertRaisesRegex(ValueError, 'country/date'):
            supply_hub_rows([self.hub(country='GER')], 'ENG', 100)

    def test_province_remaining_inputs_are_checked_and_flow_floors_at_zero(self):
        remaining = self.availability(eligible_hub_flow_raw=5, hub_flow_deduction_raw=6, remaining_raw=300000)
        self.assertEqual(supply_availability_rows([remaining], 'ENG', 100)[0]['remaining'], 3)
        for raw in [self.availability(remaining_raw=999), self.availability(hub_flow_deduction_raw=True),
                    self.availability(country='GER'), self.availability(date_raw=99)]:
            with self.assertRaises(ValueError):
                supply_availability_rows([raw], 'ENG', 100)


if __name__=='__main__':unittest.main()
