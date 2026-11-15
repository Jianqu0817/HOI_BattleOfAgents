import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import native_plan_management_player_acceptance as fixture
import native_plan_management_actions as a
class ManagementPlayerFixtureTests(unittest.TestCase):
    def test_exact_four_targets_pass_to_common_runner_with_matching_cache(self):
        for mode,desired in [('assignment',False),('assignment',True),('execution',True),('execution',False)]:
            with self.subTest(mode=mode,desired=desired),patch.object(fixture,'run_fixture',return_value={'accepted':True})as run:
                cache=dict(source_path='exact.hoi4',parsed={})
                report=fixture.run_phase(object(),'new',['GER','ITA'],'exact.hoi4','saves',country='ITA',group_handle='0x100000035',root_order_id=68,mode=mode,desired=desired,unit_handles=['0x700000033']if mode=='assignment'else None,matching_parsed_save=cache)
                self.assertTrue(report['accepted']);args,kw=run.call_args;proposal=args[3];self.assertEqual(proposal['args']['root_order_id'],68);self.assertEqual(proposal['args']['assigned'if mode=='assignment'else'enabled'],desired);self.assertEqual(proposal['type'],a.ASSIGN if mode=='assignment'else a.EXECUTE);self.assertIs(kw['matching_parsed_save'],cache)
    def test_unknown_common_phase_never_retried(self):
        with patch.object(fixture,'run_fixture',side_effect=RuntimeError('unknown original Post'))as run:
            with self.assertRaisesRegex(RuntimeError,'unknown original Post'):fixture.run_phase(object(),'new',['ITA'],'exact','saves',country='ITA',group_handle='0x100000035',root_order_id=68,mode='assignment',desired=False,unit_handles=['0x700000033'])
            self.assertEqual(run.call_count,1)
if __name__=='__main__':unittest.main()
