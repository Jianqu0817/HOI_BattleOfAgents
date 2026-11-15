import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import native_justification_acceptance as f
import native_justification_actions as a

class Tests(unittest.TestCase):
    def test_thin_runner_keeps_participants_and_external_target_no_ai_prepare(self):
        game=object();proposal=dict(country='ITA',type=a.CREATE,args=dict(recipient='SWI',cb_type_index=1,state_id=3))
        with patch.object(f,'base_run',return_value={'accepted':True})as run:
            self.assertTrue(f.run_fixture(game,'out',['GER','ITA'],proposal,'save','save_dir',matching_parsed_save={'source_path':'save','parsed':{}})['accepted'])
        self.assertEqual(run.call_args.args[2],['GER','ITA']);self.assertIs(run.call_args.kwargs['domain_module'],a)
        self.assertNotIn('prepare_country',run.call_args.kwargs)
    def test_recovery_uses_only_existing_postprocessing(self):
        with patch.object(f,'base_finish',return_value={'accepted':True})as finish,patch.object(f,'base_run')as run:
            self.assertTrue(f.finish_fixture_postprocessing(object(),'out',after_directory='after_recovered')['accepted'])
        run.assert_not_called();self.assertIs(finish.call_args.kwargs['domain_module'],a)
    def test_dry_cli_never_connects(self):
        with tempfile.TemporaryDirectory()as folder:
            path=Path(folder)/'proposal.json';path.write_text(json.dumps(dict(country='ITA',type=a.CREATE,args=dict(recipient='SWI',cb_type_index=1,state_id=3))),encoding='utf-8-sig')
            out=io.StringIO()
            with patch('sys.argv',['fixture','--proposal-file',str(path),'--output',str(Path(folder)/'out')]),patch('native_game.NativeGame')as client,contextlib.redirect_stdout(out):f.main()
            client.assert_not_called();self.assertFalse(json.loads(out.getvalue())['executed'])

if __name__=='__main__':unittest.main()
