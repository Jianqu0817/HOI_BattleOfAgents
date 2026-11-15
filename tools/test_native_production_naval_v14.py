import copy
import unittest
import native_production_naval_actions_v14 as a
from native_production_naval_v14 import NativeProductionNavalV14
from test_native_production_naval_v9 import NavalV9Test, Game

class NavalV14Test(unittest.TestCase):
    def test_model_binding_and_effect(self):
        s=NavalV9Test().state();s['models'].append({'handle':'0x6a200000046','factory_category':'naval','factory_category_known':True})
        target={'line_handle':'0x200000039','target_variant_handle':'0x6a200000046'}
        with self.assertRaises(ValueError):a.bind(a.MODEL,target,s)
        s['line_assignments']=[{'line_handle':'0x200000039','manufacturer_known':True,'manufacturer_handle':None}]
        args=a.bind(a.MODEL,target,s);after=copy.deepcopy(s)
        after['lines'][0]['equipment_variant']['handle']=target['target_variant_handle']
        self.assertTrue(a.effect(a.MODEL,args,after,before=s))
        after['lines'][0]['requested_factories']+=1;self.assertFalse(a.effect(a.MODEL,args,after,before=s))
        self.assertEqual(a.payload('ITA',a.MODEL,args,build=True)[1],'line_model_build ITA 60793823 0x200000039 0 2 0x6a100000046 0x6a200000046')
    def test_wrapper_build(self):
        g=Game();api=NativeProductionNavalV14(g)
        api.set_model('ITA',60793823,'0x200000039',0,2,'0x6a100000046','0x6a200000046',request_id='b')
        self.assertIn('line_model_build',g.calls[0][0][1])
        with self.assertRaises(ValueError):api.set_model('ITA',60793823,'0x200000038',0,2,'0x6a100000046','0x6a200000046',request_id='b')

if __name__=='__main__':unittest.main()
