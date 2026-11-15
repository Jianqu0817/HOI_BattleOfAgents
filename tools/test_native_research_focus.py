"""File-only/synthetic tests; never locates or opens a running HOI4 process."""
import json
import os
from pathlib import Path
import subprocess
import unittest

ROOT=Path(__file__).resolve().parents[1]
HOST=Path(os.environ.get('IRON_RESEARCH_FOCUS_TEST_HOST',str(ROOT/'runs/native-research-focus-v1-release-v2/research_focus_test_host.exe')))

class NativeResearchFocusTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not HOST.is_file():
            if 'IRON_RESEARCH_FOCUS_TEST_HOST' in os.environ:
                raise AssertionError('Explicit IRON_RESEARCH_FOCUS_TEST_HOST host does not exist: ' + str(HOST))
            raise unittest.SkipTest('Native synthetic host not built; run the dedicated Windows native job')

    def run_case(self, mode):
        p=subprocess.run([str(HOST),mode],capture_output=True,text=True,check=True)
        return json.loads(p.stdout)

    def test_actual_windows_constructor_bytes_and_build_cleanup(self):
        for mode in ('build','build_focus'):
            with self.subTest(mode=mode):
                r=self.run_case(mode)
                self.assertTrue(r['result']['constructed_verified'])
                self.assertTrue(r['result']['can_execute'])
                self.assertFalse(r['result']['posted'])
                self.assertEqual((r['allocations'],r['deletes'],r['posts']),(1,1,0))
                self.assertEqual(r['readback']['slots'][0]['technology'],'-')
                self.assertEqual(r['readback']['current_focus'],'-')

    def test_post_ownership_and_separate_readback(self):
        for mode in ('post','post_focus'):
            with self.subTest(mode=mode):
                r=self.run_case(mode)
                self.assertTrue(r['result']['queue_accepted'])
                self.assertFalse(r['result']['effect_verified'])
                self.assertEqual((r['allocations'],r['deletes'],r['posts']),(1,0,1))
                if mode=='post':self.assertEqual(r['readback']['slots'][0]['technology'],'basic_machine_tools')
                else:self.assertEqual(r['readback']['current_focus'],'GER_test_focus')

    def test_stale_foreign_and_identity_guards_before_allocation(self):
        for mode in ('wrong_slot','busy','unpaused','foreign_slot','wrong_technology_owner',
                     'foreign_focus','stale_date','foreign_country','unknown_target','stale_focus'):
            with self.subTest(mode=mode):
                r=self.run_case(mode)
                self.assertFalse(r['result']['ok'])
                self.assertEqual((r['allocations'],r['posts']),(0,0))

    def test_engine_rejection_destroys_without_post(self):
        r=self.run_case('engine_reject')
        self.assertFalse(r['result']['ok'])
        self.assertEqual((r['allocations'],r['deletes'],r['posts']),(1,1,0))

    def test_queue_rejection_does_not_double_destroy(self):
        r=self.run_case('queue_reject')
        self.assertFalse(r['result']['ok'])
        self.assertTrue(r['result']['posted'])
        self.assertFalse(r['result']['queue_accepted'])
        self.assertEqual((r['allocations'],r['deletes'],r['posts']),(1,0,1))
        self.assertEqual(r['readback']['slots'][0]['technology'],'-')

if __name__=='__main__':unittest.main()
