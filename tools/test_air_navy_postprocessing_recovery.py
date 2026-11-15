import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from native_air_navy_acceptance import finish_fixture_postprocessing


class FixturePostprocessingRecoveryTests(unittest.TestCase):
    def seed(self, root, *, status='completed', creation=2):
        def write(name,value):
            p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(value),encoding='utf-8')
        write('native_result.json',{'status':status,'pid':1,'creation_time':creation,
            'save':{'file_verified':True,'path':'existing.hoi4'},'effects':[{'effect_observed_after_clock':True}]})
        write('plan.json',{'countries':[{'tag':'ITA','actions':[{'kind':'air.period.set'}]},{'tag':'GER','actions':[]}]})
        write('native_proposals/ITA.json',{'proposed_observation':{'revision':True},'results':[]})
        write('capture/observations.json',{'ITA':{'revision':False},'GER':{}})
        write('capture/snapshots.json',{'ITA':{}})
        p=root/'execution/audience_facts.jsonl';p.parent.mkdir();p.write_text('')

    def test_completed_execution_only_recaptures_and_audits_existing_result(self):
        with tempfile.TemporaryDirectory()as folder:
            root=Path(folder);self.seed(root);game=SimpleNamespace(pid=1,creation_time=2,journal=root/'rpc')
            def collect(*args,**kwargs):
                p=kwargs['parsed_save_output'];p.parent.mkdir(parents=True,exist_ok=True);p.write_text('{}')
                self.assertTrue(kwargs['native_air_operations']);self.assertEqual(kwargs['matching_parsed_save'],{'cached':True})
                return {'after':True}
            with patch('native_capture.capture',side_effect=collect)as capture, \
                 patch('native_campaign.adapt_result',return_value={}), \
                 patch('native_proposal_audit.audit_proposal_revision'), \
                 patch('verify_native_campaign.audit_native_execution'), \
                 patch('native_turn.NativeTurn.run',side_effect=AssertionError('must not replay execution')):
                report=finish_fixture_postprocessing(game,root,matching_parsed_save={'cached':True})
            self.assertTrue(report['accepted']);self.assertFalse(report['action_and_clock_replayed']);capture.assert_called_once()

    def test_incomplete_execution_or_other_process_is_rejected_before_capture(self):
        for status,creation in [('interrupted',2),('completed',3)]:
            with self.subTest(status=status,creation=creation),tempfile.TemporaryDirectory()as folder:
                root=Path(folder);self.seed(root,status=status,creation=creation)
                with patch('native_capture.capture')as capture,self.assertRaises(ValueError):
                    finish_fixture_postprocessing(SimpleNamespace(pid=1,creation_time=2),root)
                capture.assert_not_called()


if __name__=='__main__':unittest.main()
