import copy,json,unittest
from pathlib import Path
import native_army_plans as plans
from test_native_army_tree import sample

def fixtures():
    h=sample();g=h['groups'][0];o={'ok':True,'country':'ITA','date_raw':h['date_raw'],'paused':True,'groups':[{'army_handle':g['army_handle'],'root_ids_98':[],'root_ids_b0':[],'root_ids_c8':[],'orders':[]}]}
    f={'ok':True,'country':'ITA','date_raw':h['date_raw'],'paused':True,'fronts':[{'front_handle':'0x100000042','theatre_handle':g['theatre_handle'],'sections':[{'section_id':1,'province_ids':[281,3384,3288]}]}]}
    return h,o,f
class PlanTests(unittest.TestCase):
    def test_new_root_uses_all_mixed_members_ordered_geometry(self):
        h,o,f=fixtures();wire=plans.new_root_payload(h,o,f,'ITA','0xb00000035','0x100000042',1)
        self.assertEqual(wire,'build_new_root 60793818 ITA 2 1 0xb00000035 0x100000042 1 0 100000 2 0x700000033 0x800001269 3 281 3384 3288')
        with self.assertRaises(ValueError):plans.new_root_payload(h,o,f,'ITA','0xb00000035','0x100000042',1,post=True,probe=True)
        f['date_raw']+=1
        with self.assertRaises(ValueError):plans.new_root_payload(h,o,f,'ITA','0xb00000035','0x100000042',1)
    def test_no_existing_overwrite_or_cross_theatre(self):
        h,o,f=fixtures();o['groups'][0]['root_ids_98']=[7]
        with self.assertRaises(ValueError):plans.new_root_payload(h,o,f,'ITA','0xb00000035','0x100000042',1)
        o['groups'][0]['root_ids_98']=[];f['fronts'][0]['theatre_handle']='0x200000043'
        with self.assertRaises(ValueError):plans.new_root_payload(h,o,f,'ITA','0xb00000035','0x100000042',1)
    def test_type5_delete_is_explicit_and_ec_is_not_universal_gate(self):
        h,o,f=fixtures();p=o['groups'][0];p['root_ids_98']=[7];p['orders']=[dict(order_id=7,order_type_raw=5,delete_gui_gate_raw=15,executing=False,child_order_ids=[],secondary_child_order_ids=[],front_handle='0x0',section_id=0,range_from=0,range_to=100000,assigned_unit_handles=h['groups'][0]['member_handles'])]
        with self.assertRaises(ValueError):plans.delete_root_payload(h,o,'ITA','0xb00000035',7)
        self.assertEqual(plans.delete_leaf_root_payload(h,o,'ITA','0xb00000035',7),'build_delete_leaf_root 60793818 ITA 2 1 0xb00000035 7 5 0x0 0 0 100000 2 0x700000033 0x800001269')
    def test_actual25_full_graph_generates_start_and_stop(self):
        root=Path(__file__).resolve().parents[1]/'runs/full_api_20261112/continuous_20261113/plan_execution25'
        if not (root/'live_acceptance.json').exists():self.skipTest('Root private sample absent')
        read=lambda name:json.loads((root/name).read_text(encoding='utf8'))
        h=read('hierarchy_before.json');o=read('orders_before.json')
        self.assertTrue(plans.execution_payload(h,o,'GER','0x5f300000035',True).endswith('1 225 0 1'))
        self.assertTrue(plans.execution_payload(read('started-hierarchy.json'),read('started-orders.json'),'GER','0x5f300000035',False).endswith('1 225 1 0'))
if __name__=='__main__':unittest.main()
