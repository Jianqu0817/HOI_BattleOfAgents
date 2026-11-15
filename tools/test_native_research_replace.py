"""Opt-in occupied-slot replacement; old empty-slot selection stays unchanged."""
import json
import os
from pathlib import Path
import subprocess
import unittest

HOST=Path(os.environ.get('IRON_RESEARCH_REPLACE_TEST_HOST',Path(__file__).resolve().parents[1]/'runs/full_api_20261112/research_extension/exp_v1/research_replace_test_host.exe'))

class ResearchReplaceNativeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not HOST.is_file():
            if 'IRON_RESEARCH_REPLACE_TEST_HOST' in os.environ:raise AssertionError('Explicit research replacement host missing')
            raise unittest.SkipTest('Build research replacement host first')
    def host(self,mode):
        p=subprocess.run([str(HOST),mode],check=True,capture_output=True,text=True,encoding='utf-8')
        return json.loads(p.stdout)
    def test_build_is_not_a_replacement_until_post_and_readback(self):
        r=self.host('build');self.assertTrue(r['result']['can_execute']);self.assertFalse(r['result']['posted'])
        self.assertEqual(r['readback']['slots'][0]['technology'],'old_technology')
        r=self.host('post');self.assertTrue(r['result']['queue_accepted']);self.assertEqual(r['posts'],1)
        self.assertEqual(r['readback']['slots'][0]['technology'],'basic_machine_tools')
    def test_exact_old_technology_nonempty_different_target_and_legacy_contract(self):
        for mode in ('stale','same','empty','engine_reject','legacy'):
            with self.subTest(mode=mode):
                r=self.host(mode);self.assertFalse(r['result']['ok']);self.assertEqual(r['posts'],0)

if __name__=='__main__':unittest.main()
