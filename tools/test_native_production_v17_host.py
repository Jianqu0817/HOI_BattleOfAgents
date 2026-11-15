import json,os,subprocess,unittest
from pathlib import Path
HOST=os.environ.get('IRON_PRODUCTION_V17_HOST')
@unittest.skipUnless(HOST,'formal17 included-sidecar host not supplied')
class FormalHostTest(unittest.TestCase):
    def run_host(self,*commands):
        result=subprocess.run([HOST],input='\n'.join(commands)+'\n',text=True,capture_output=True,check=True)
        return [json.loads(line)for line in result.stdout.splitlines()]
    def test_requested_one_normal_chain(self):
        r=self.run_host('host_extra_naval_target','line_add_post ITA 60793794 3 0x6a100000046 none','line_model_build ITA 60793794 0x30000000039 3 1 0x6a100000046 0x6a200000046','line_model_post ITA 60793794 0x30000000039 3 1 0x6a100000046 0x6a200000046','line_remove_post ITA 60793794 0x30000000039 3 1 0x6a200000046','list ITA')
        self.assertTrue(all(x['ok']for x in r));self.assertFalse(r[1]['posted']);self.assertEqual(r[-1]['snapshot']['queue_count'],3)
    def test_refit_read_only_and_independent_pool(self):
        r=self.run_host('host_refit_line','list ITA','refit_remove_post ITA 60793794 0x200000047 2 2 0x6a100000046 0x100000033','host_counts')
        self.assertEqual(r[0]['snapshot']['lines'][2]['native_type'],71);self.assertFalse(r[1]['ok']);self.assertEqual(r[2]['posts'],0)
        r=self.run_host('host_naval_bad_vtable','models ITA','mios ITA 0x6a100000046')
        self.assertTrue(r[0]['ok']);self.assertFalse(r[1]['line_assignments_complete'])
if __name__=='__main__':unittest.main()
