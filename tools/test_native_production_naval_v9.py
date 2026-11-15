import copy
import unittest
import native_production_naval_actions_v9 as a
from native_production_naval_v9 import NativeProductionNavalV9, OPERATION

class Game:
    def __init__(self): self.calls=[]
    def call(self,*args,**kw): self.calls.append((args,kw));return {}

class NavalV9Test(unittest.TestCase):
    def state(self):
        return {'country':'ITA','date_raw':60793823,'paused':True,'played':True,'queue_count':1,
                'lines':[{'handle':'0x200000039','priority':0,'requested_factories':2,'equipment_variant':{'handle':'0x6a100000046'}}],
                'models':[{'handle':'0x6a100000046','factory_category':'naval','factory_category_known':True}]}
    def test_bind_inventory_and_partial(self):
        s=self.state();args=a.bind(a.ADD,{'target_variant_handle':'0x6a100000046','manufacturer_selection':'none'},s)
        self.assertEqual(a.payload('ITA',a.ADD,args,build=True),(OPERATION,'line_add_build ITA 60793823 1 0x6a100000046 none'))
        self.assertFalse(a.effect(a.ADD,args,s,before=s))
        after=copy.deepcopy(s);after['queue_count']=2;after['lines'].append({'handle':'0x30000000039','priority':1,'requested_factories':0,'equipment_variant':{'handle':'0x6a100000046'}})
        self.assertTrue(a.effect(a.ADD,args,after,before=s))
        after['lines'][0]['requested_factories']=3
        self.assertFalse(a.effect(a.ADD,args,after,before=s))
    def test_remove_and_guards(self):
        s=self.state();args=a.bind(a.REMOVE,{'line_handle':'0x200000039'},s)
        after=copy.deepcopy(s);after['lines']=[];after['queue_count']=0
        self.assertTrue(a.effect(a.REMOVE,args,after,before=s))
        with self.assertRaises(ValueError):a.bind(a.REMOVE,{'line_handle':'0x200000038'},s)
        changed=copy.deepcopy(s);changed['lines'][0]['priority']=1
        with self.assertRaises(ValueError):a.baseline(a.REMOVE,args,changed)
        with self.assertRaises(ValueError):a.payload('ITA',a.MODEL,{},build=True)
    def test_wrapper_explicit_build(self):
        g=Game();api=NativeProductionNavalV9(g)
        api.add('ITA',60793823,1,'0x6a100000046',request_id='build1',manufacturer_selection='none')
        self.assertEqual(g.calls[0][0][0],OPERATION);self.assertIn('line_add_build',g.calls[0][0][1])
        with self.assertRaises(ValueError):api.add('ITA',60793823,1,'0x6a100000046',request_id='bad',manufacturer_selection=None)
        with self.assertRaises(ValueError):api.remove('ITA',60793823,'0x200000038',0,2,'0x6a100000046',request_id='bad')
        self.assertEqual(len(g.calls),1)

if __name__=='__main__':unittest.main()
