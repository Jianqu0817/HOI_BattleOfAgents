import copy
import unittest
import native_production_actions_v17 as a
from native_production_v17 import NativeProductionV17, OPERATION
from test_native_production_naval_v9 import NavalV9Test,Game

class FormalProductionTest(unittest.TestCase):
    def state(self):
        s=NavalV9Test().state();s['lines'][0].update(requested_factories=1,active_factories=0)
        s['models'].append({'handle':'0x6a200000046','factory_category':'naval','factory_category_known':True})
        s['line_assignments']=[{'line_handle':'0x200000039','manufacturer_known':True,'manufacturer_handle':None}]
        return s
    def test_no_mio_naval_model_and_inventory(self):
        s=self.state();target={'line_handle':'0x200000039','target_variant_handle':'0x6a200000046'}
        args=a.bind(a.MODEL,target,s);self.assertEqual(a.payload('ITA',a.MODEL,args,build=True)[0],OPERATION)
        after=copy.deepcopy(s);after['lines'][0]['equipment_variant']['handle']='0x6a200000046'
        self.assertTrue(a.effect(a.MODEL,args,after,before=s))
        s['lines'][0]['active_factories']=1
        with self.assertRaises(ValueError):a.bind(a.MODEL,target,s)
    def test_add_naval_effect(self):
        s=self.state();args=a.bind(a.ADD,{'target_variant_handle':'0x6a100000046','manufacturer_selection':'none'},s)
        after=copy.deepcopy(s);after['queue_count']=2;after['lines'].append({'handle':'0x30000000039','priority':1,'requested_factories':1,'equipment_variant':{'handle':'0x6a100000046'}})
        self.assertTrue(a.effect(a.ADD,args,after,before=s));self.assertEqual(a.created_line(args,s,after),'0x30000000039')
        self.assertTrue(a.effect(a.ADD,args,after,after_clock=True,created_handle='0x30000000039'))
        self.assertFalse(a.effect(a.ADD,args,s,before=s))
    def test_no_assignment_and_refit_writes_fail(self):
        s=self.state();s['line_assignments']=[]
        with self.assertRaises(ValueError):a.bind(a.REMOVE,{'line_handle':'0x200000039'},s)
        with self.assertRaises(ValueError):a.payload('ITA',a.REMOVE,{'line_handle':'0x200000047'})
    def test_sdk_build_only_and_old_guard(self):
        g=Game();api=NativeProductionV17(g)
        api.add_line('ITA',60793833,8,'0x6a100000046',manufacturer_selection='none',request_id='b')
        api.efficiency('ITA',request_id='e')
        self.assertEqual(g.calls[0][0],(OPERATION,'line_add_build ITA 60793833 8 0x6a100000046 none'))
        with self.assertRaises(ValueError):api.remove_line('ENG',60793833,'0xd00000047',17,1,'0x600000046',request_id='r')

if __name__=='__main__':unittest.main()
