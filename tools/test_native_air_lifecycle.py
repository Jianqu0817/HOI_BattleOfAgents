import unittest
from native_air_lifecycle import prepare

class LifecycleTests(unittest.TestCase):
    def setUp(self):self.rows=[{'handle':'0x500000045','base_handle':'0x100000041','split_basis':100},{'handle':'0x600000045','base_handle':'0x100000041','split_basis':100}]
    def test_split(self):
        i=prepare('ITA',123,self.rows,'split',['0x500000045'])
        self.assertEqual(i['payload'],'build_split ITA 123 0x500000045,0x600000045 0x100000041 0x500000045 100 half')
        self.assertEqual(i['affected']['inventory_membership'],['0x500000045','0x600000045'])
    def test_merge(self):
        i=prepare('ITA',123,self.rows,'merge',['0x500000045','0x600000045'])
        self.assertTrue(i['payload'].endswith('0x500000045,0x600000045 normal'))
    def test_unique_and_own(self):
        for selection in [['0x500000045','0x500000045'],['0x700000045']]:
            with self.assertRaises(ValueError):prepare('ITA',123,self.rows,'merge',selection)

if __name__=='__main__':unittest.main()
