import copy
import unittest
from native_information_requests import collect_country, validate_queries, GEOMETRY_OPERATION, SUPPLY_OPERATION, NEED_OPERATION


class NativeInformationRequestsTests(unittest.TestCase):
    def call(self, op, wire):
        self.calls.append((op, wire))
        if wire.startswith('tactics '):
            return dict(ok=True,schema='iron.native-tactics.v1',date_raw=100,rows=[dict(id=1,key='tactic_basic_attack',is_null=False)])
        if wire.startswith('neighbors '):
            return dict(ok=True,schema='iron.native-province-neighbors.v1',date_raw=100,province_id=17,neighbor_ids=[18])
        if wire.startswith('province '):
            return dict(ok=True,schema='iron.native-own-supply-flow.v1',country='ITA',date_raw=100,province_id=11837,
                        scope='own_controlled_province_own_country_sources_only',sources=[dict(node_index=45,saved_node_key=[11837,3],normal_tooltip_contribution_raw=348000)])
        return dict(ok=True,schema='iron.native-equipment-need.v1',country='ITA',date_raw=100,model_handle='0x68e00000046',
                    archetype_key=None,normal_production_total_need_raw=74500000)

    def setUp(self):
        self.calls=[]
        self.targets=dict(tactics=True,railway_provinces=[17],supply_provinces=[11837],equipment_model_handles=['0x68e00000046'])

    def test_only_explicit_targets_and_validated_input_keywords(self):
        result=collect_country(self.call,'ITA',100,self.targets)
        self.assertEqual(self.calls,[(GEOMETRY_OPERATION,'tactics 100'),(GEOMETRY_OPERATION,'neighbors 100 17'),
                                    (SUPPLY_OPERATION,'province ITA 100 11837'),(NEED_OPERATION,'need ITA 100 0x68e00000046')])
        self.assertEqual(set(result),{'tactics_native','railway_neighbors_native','native_supply_flows','native_equipment_needs'})
        self.assertIsNone(result['native_equipment_needs'][0]['archetype_key'])

    def test_default_empty_targets_do_not_call_and_catalog_reuses_one_rpc(self):
        self.assertEqual(validate_queries(None,['ITA']),{})
        self.assertEqual(collect_country(self.call,'ITA',100,{}),{})
        raw=collect_country(self.call,'ITA',100,{'tactics':True})['tactics_native']
        second=collect_country(self.call,'GER',100,{'tactics':True},tactics_native=raw)
        self.assertEqual(len(self.calls),1)
        self.assertEqual(second['tactics_native'],raw)

    def test_railway_graph_reads_only_an_explicit_true_switch(self):
        import own_railway_topology as rail

        receipt = dict(ok=True, schema=rail.SCHEMA, scope=rail.SCOPE, source=rail.SOURCE,
                       country='ITA', date_raw=100, played=True, paused=True, province_count=0, provinces=[])

        def graph(op, wire):
            self.calls.append((op, wire))
            return receipt

        self.assertEqual(collect_country(graph, 'ITA', 100, {rail.TARGETS: False}), {})
        self.assertEqual(self.calls, [])
        with self.assertRaisesRegex(ValueError, 'must be boolean'):
            collect_country(graph, 'ITA', 100, {rail.TARGETS: 1})
        self.assertEqual(collect_country(graph, 'ITA', 100, {rail.TARGETS: True}), {rail.INPUT: receipt})
        self.assertEqual(self.calls, [(rail.OPERATION, 'graph ITA 100')])

    def test_air_chart_freezes_exact_regions_and_preserves_no_record(self):
        import native_air_combat_report as report

        totals = [dict(samples=1, values_raw=[0] * 24) for period in report.PERIODS]
        raw = dict(ok=True, read_only=True, schema=report.SCHEMA, country='ITA', date_raw=100,
                   regions=[dict(region_id=225, totals=totals), dict(region_id=1, totals=None)])

        def collect(reply):
            return collect_country(lambda op, wire: reply, 'ITA', 100, {report.TARGETS: [225, 1]})

        self.assertEqual(collect(raw), {report.INPUT: raw})
        first, missing = report.chart_rows(raw, 'ITA', 100)
        self.assertEqual(first['periods']['days']['friendly_raw']['bombers_lost'], 0)
        self.assertEqual(missing['availability'], 'no_history')
        self.assertIsNone(missing['periods'])
        for changed in ({'country': 'GER'}, {'date_raw': 99}, {'regions': list(reversed(raw['regions']))}):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                collect({**raw, **changed})

    def test_invalid_full_target_set_is_rejected_before_rpc(self):
        for bad in ({'tactics':1},{'supply_provinces':[True]}, {'equipment_model_handles':['0x12']},
                    {'railway_provinces':[17,17]},{'all_enemy_units':True}):
            with self.subTest(bad=bad),self.assertRaises(ValueError):collect_country(self.call,'ITA',100,bad)
        with self.assertRaises(ValueError):validate_queries({'ENG':{}},['ITA'])
        self.assertEqual(self.calls,[])

    def test_stale_foreign_and_wrong_target_receipts_are_not_frozen(self):
        for mutation in ({'date_raw':99},{'country':'GER'},{'province_id':1}):
            def bad(op,wire):return dict(self.call(op,wire),**mutation)
            with self.subTest(mutation=mutation),self.assertRaises(ValueError):
                collect_country(bad,'ITA',100,{'supply_provinces':[11837]})
        with self.assertRaises(ValueError):
            collect_country(self.call,'ITA',101,{'tactics':True},tactics_native=self.call(GEOMETRY_OPERATION,'tactics 100'))


if __name__=='__main__':unittest.main()
