import unittest
from native_production_acceptance import _build_player_target
class Game:
    def __init__(self):self.current='ITA';self.calls=[]
    def country_status(self,tag,*,request_id):
        self.calls.append(('status',tag,request_id));return {'state':dict(paused=True,country_index={'ITA':3,'GER':1}[tag],played_index={'ITA':3,'GER':1}[self.current])}
    def control(self,expected,target,*,request_id):
        assert self.current==expected;self.calls.append(('control',expected,target));self.current=target;return {'ok':True}
class AcceptanceControlTests(unittest.TestCase):
    def test_noninitial_target_builds_selected_then_restores(self):
        game=Game();count=[]
        def build():
            self.assertEqual(game.current,'GER');count.append(1);return {'accepted_candidates':[1]}
        result=_build_player_target(game,'ITA','GER',build,request_prefix='fixture.control')
        self.assertEqual(result['accepted_candidates'],[1]);self.assertEqual(count,[1]);self.assertEqual(game.current,'ITA')
        self.assertEqual([x for x in game.calls if x[0]=='control'],[('control','ITA','GER'),('control','GER','ITA')])
    def test_build_failure_restores_without_retry(self):
        game=Game();count=[]
        def build():
            count.append(1);self.assertEqual(game.current,'GER');raise RuntimeError('pipe closed before build receipt')
        with self.assertRaisesRegex(RuntimeError,'pipe closed'):_build_player_target(game,'ITA','GER',build,request_prefix='fixture.control')
        self.assertEqual(count,[1]);self.assertEqual(game.current,'ITA')
    def test_initial_target_has_no_switch(self):
        game=Game();self.assertEqual(_build_player_target(game,'ITA','ITA',lambda:42,request_prefix='fixture.control'),42)
        self.assertFalse(any(c[0]=='control'for c in game.calls))
class CliFixtureTest(unittest.TestCase):
    def test_journal_does_not_precreate_acceptance_output(self):
        import tempfile,sys,io
        from pathlib import Path
        from unittest.mock import patch
        from contextlib import redirect_stdout
        from native_production_acceptance import main
        with tempfile.TemporaryDirectory()as folder:
            root=Path(folder);output=root/'run';journals=[]
            def game(pid,journal):
                journal.mkdir();journals.append(journal);self.assertFalse(output.exists());return object()
            report={'accepted':True,'provider_calls':0,'save':{},'parsed_cache':'cache'}
            args=['fixture','--naval-variants','0x6b000000046','0x6b200000046','--output',str(output),'--matching-save','before','--save-dir',str(root),'--pid','77','--execute']
            with patch.object(sys,'argv',args),patch('native_game.NativeGame',side_effect=game),patch('native_production_acceptance.run_naval_lifecycle',return_value=report),redirect_stdout(io.StringIO()):main()
            self.assertEqual(journals,[root/'run.rpc_requests']);self.assertFalse(output.exists())

class ThreePhaseFixtureTest(unittest.TestCase):
    def test_three_phases_follow_created_identity_and_fresh_save(self):
        import tempfile,json
        from pathlib import Path
        from unittest.mock import patch
        from native_production_acceptance import run_naval_lifecycle
        calls=[]
        with tempfile.TemporaryDirectory()as folder:
            root=Path(folder)
            def phase(game,output,tags,proposal,matching_save,save_dir,**kwargs):
                calls.append((proposal,matching_save,kwargs.get('matching_parsed_save')))
                output.mkdir();cache=output/'parsed.json';cache.write_text(json.dumps({'source_path':str(output/'next.hoi4'),'parsed':{}}))
                return {'accepted':True,'effects':[{'created_line_handle':'0x30000000039'}], 'save':{'path':str(output/'next.hoi4')},'parsed_cache':str(cache)}
            with patch('native_production_acceptance.run_fixture',side_effect=phase):
                report=run_naval_lifecycle(None,root/'run',['ITA','GER'],'0x6b000000046','0x6b200000046','before.hoi4',root,matching_parsed_save={'source_path':'before.hoi4','parsed':{}})
            self.assertTrue(report['accepted']);self.assertEqual(len(calls),3)
            self.assertEqual(calls[1][0]['args']['line_handle'],'0x30000000039')
            self.assertEqual(calls[2][0]['args'],{'line_handle':'0x30000000039'})
            self.assertEqual(calls[1][1],str(root/'run/1/next.hoi4'));self.assertEqual(calls[2][2]['source_path'],str(root/'run/2/next.hoi4'))
    def test_refusal_stops_before_later_phase(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from native_production_acceptance import run_naval_lifecycle
        with tempfile.TemporaryDirectory()as folder,patch('native_production_acceptance.run_fixture',return_value={'accepted':False})as run:
            with self.assertRaises(RuntimeError):run_naval_lifecycle(None,Path(folder)/'run',['ITA','GER'],'0x6b000000046','0x6b200000046','before',folder)
            self.assertEqual(run.call_count,1)

if __name__=='__main__':unittest.main()
