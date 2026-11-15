import unittest
from native_navy_organization import prepare_reassign
class OrganizationTests(unittest.TestCase):
    def setUp(self):self.fleets=[{'handle':'0x30000003d','task_forces':[{'handle':'0x500000033'}]},{'handle':'0x40000003d','task_forces':[]}]
    def test_freezes_two_fleets(self):
        i=prepare_reassign('ITA',123,self.fleets,'0x30000003d','0x40000003d',['0x500000033'])
        self.assertEqual(i['payload'],'build_reassign ITA 123 0x30000003d,0x40000003d 0x30000003d 0x500000033 0x40000003d - 0x500000033 normal')
        self.assertTrue(i['affected']['source_may_become_empty'])
    def test_no_duplicate_or_foreign_selection(self):
        for xs in [['0x500000033','0x500000033'],['0x600000033']]:
            with self.assertRaises(ValueError):prepare_reassign('ITA',123,self.fleets,'0x30000003d','0x40000003d',xs)
if __name__=='__main__':unittest.main()
