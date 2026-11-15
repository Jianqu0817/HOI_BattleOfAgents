import json
from pathlib import Path
import unittest
from own_railways import own_railways

class OwnRailwayTests(unittest.TestCase):
    def fixture(self):return json.loads((Path(__file__).parent/'fixtures/own_railway17_19391207.json').read_text(encoding='utf-8'))
    def test_actual_native_order_decodes_saved_edges(self):
        f=self.fixture();r=own_railways(f['parsed'],'GER',[f['native_neighbors']],60793818)[0]
        self.assertEqual(r['edges'],[{'neighbor_id':6558,'level':3},{'neighbor_id':11515,'level':3}])
        self.assertEqual(r['zero_level_neighbor_count'],5);self.assertIsNone(r['flow']);self.assertIsNone(r['bottleneck'])
    def test_enemy_or_missing_controller_never_exposed(self):
        f=self.fixture();self.assertEqual(own_railways(f['parsed'],'ITA',[f['native_neighbors']],60793818),[])
        del f['parsed']['provinces']['17']['controller'];self.assertEqual(own_railways(f['parsed'],'GER',[f['native_neighbors']],60793818),[])
    def test_native_controller_fills_omitted_saved_controller(self):
        f=self.fixture();del f['parsed']['provinces']['17']['controller']
        world={'date_raw':60793818,'source':{'kind':'native_read_only_memory'},'provinces':{'17':{'controller':'GER'}}}
        rows=own_railways(f['parsed'],'GER',[f['native_neighbors']],60793818,native_world=world)
        self.assertEqual(rows[0]['source_control'],'explicit_own_native_controller')
        self.assertEqual(rows[0]['edges'][0],{'neighbor_id':6558,'level':3})
        self.assertEqual(own_railways(f['parsed'],'ITA',[f['native_neighbors']],60793818,native_world=world),[])
        world['provinces']['17']={'owner':'GER'}
        self.assertEqual(own_railways(f['parsed'],'GER',[f['native_neighbors']],60793818,native_world=world),[])
        world['date_raw']+=1
        with self.assertRaises(ValueError):own_railways(f['parsed'],'GER',[f['native_neighbors']],60793818,native_world=world)

    def test_native_world_passes_information_logistics_chain(self):
        from native_information import information_from_parsed
        from test_native_observation import snapshot
        f=self.fixture();f['parsed']['logistics_requested']=True
        del f['parsed']['provinces']['17']['controller']
        world={'date_raw':60793818,'source':{'kind':'native_read_only_memory'},'provinces':{'17':{'controller':'GER'}}}
        native=snapshot('GER',60793818);native['date']=f['parsed']['date']
        info=information_from_parsed(f['parsed'],'GER',native_snapshot=native,railway_neighbors_native=[f['native_neighbors']],native_world=world)
        self.assertEqual(info['logistics']['query_collections']['railways'][0]['source_control'],'explicit_own_native_controller')
        self.assertNotIn('native_world',info)

    def test_mismatched_vector_unknown_not_truncated(self):
        f=self.fixture();f['native_neighbors']['neighbor_ids'].pop();r=own_railways(f['parsed'],'GER',[f['native_neighbors']],60793818)[0]
        self.assertIsNone(r['edges']);self.assertTrue(r['availability'].startswith('unknown'))
    def test_date_and_duplicate_neighbor_guard(self):
        f=self.fixture()
        with self.assertRaises(ValueError):own_railways(f['parsed'],'GER',[f['native_neighbors']],60793819)
        f['native_neighbors']['neighbor_ids'][0]=f['native_neighbors']['neighbor_ids'][1]
        with self.assertRaises(ValueError):own_railways(f['parsed'],'GER',[f['native_neighbors']],60793818)
if __name__=='__main__':unittest.main()
