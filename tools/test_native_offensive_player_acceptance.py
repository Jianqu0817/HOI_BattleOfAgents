import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import native_offensive_player_acceptance as fixture
import native_offensive_actions as a
class OffensivePlayerFixtureTests(unittest.TestCase):
    def test_uses_actual_nonconsecutive_ids_and_phase1_exact_save_cache(self):
        with tempfile.TemporaryDirectory()as f:
            root=Path(f);cache=root/'parsed.json';cache.write_text(json.dumps(dict(source_path='create.hoi4',parsed={'date':101})))
            calls=[];ids=dict(auxiliary_order_id=19,arrow_order_id=103,endpoint_order_id=77)
            def run(game,output,tags,proposal,save,save_dir,**kw):
                calls.append((proposal,save,kw));return dict(accepted=True,save=dict(path='create.hoi4'if len(calls)==1 else'delete.hoi4'),parsed_cache=str(cache),effects=[dict(kind=proposal['type'],created_order_ids=ids)])
            with patch.object(fixture,'run_fixture',side_effect=run):
                report=fixture.run_cycle(object(),root/'cycle',['GER','ITA'],'source.hoi4',root,group_handle='0x100000035',parent_order_id=3,province_id=282,matching_parsed_save={'source_path':'source.hoi4','parsed':{}})
                self.assertTrue(report['accepted']);self.assertEqual(calls[1][0]['args']['auxiliary_order_id'],19);self.assertEqual(calls[1][1],'create.hoi4');self.assertEqual(calls[1][2]['matching_parsed_save']['source_path'],'create.hoi4')
                with self.assertRaises(ValueError):fixture.run_cycle(object(),root/'cycle',['ITA'],'source',root,group_handle='0x100000035',parent_order_id=3,province_id=282,matching_parsed_save={})
                self.assertEqual(len(calls),2)
    def test_unknown_create_outcome_never_retries_or_deletes(self):
        with tempfile.TemporaryDirectory()as f,patch.object(fixture,'run_fixture',side_effect=RuntimeError('unknown original Post'))as run:
            with self.assertRaisesRegex(RuntimeError,'unknown original Post'):fixture.run_cycle(object(),Path(f)/'cycle',['ITA'],'source',f,group_handle='0x100000035',parent_order_id=3,province_id=282,matching_parsed_save={})
            self.assertEqual(run.call_count,1)
if __name__=='__main__':unittest.main()
