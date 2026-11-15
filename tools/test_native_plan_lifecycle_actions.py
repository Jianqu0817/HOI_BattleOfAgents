import copy,json,unittest
from pathlib import Path
import native_plan_lifecycle_actions as lifecycle

def status():return dict(operation=lifecycle.OPERATION,experimental=False,**dict.fromkeys(('ready','abi_ready','live_validated','normal_command_queue','create_full_section_front_root','delete_single_stopped_leaf_front_root','requires_unparented_ordinary_army','requires_all_members','new_root_requires_no_existing_plans','type2_only','full_section_only'),True))
class RealPlanLifecycleTests(unittest.TestCase):
    def test_actual29_31_independent_followup_not_async_receipt(self):
        root=Path(__file__).resolve().parents[1]/'runs/full_api_20261112/continuous_20261113/plan29_ITA'
        if not(root/'live_acceptance.json').exists():self.skipTest('Root actual fixture absent')
        read=lambda n:json.loads((root/n).read_text(encoding='utf8'))
        def block(n):
            r=read(n);orders=r['orders'];orders['operation']=lifecycle.OPERATION
            return dict(capabilities=status(),state=orders,army_state={k:r[k]for k in ('membership','hierarchy')},units=r['units'],fronts=read('fronts.json'))
        before=block('before.json');after=block('after_create.json');restored=block('restored.json')
        target=dict(group_handle='0x67e00000035',front_handle='0xb300000042',section_id=2)
        args=lifecycle.bind(lifecycle.CREATE,target,before,'ITA',60793842);current=lifecycle.state(after,'ITA')
        self.assertEqual(lifecycle.created_order(args,current),55);self.assertTrue(lifecycle.effect(lifecycle.CREATE,args,current))
        self.assertFalse(lifecycle.effect(lifecycle.CREATE,args,current,after_clock=True));self.assertTrue(lifecycle.effect(lifecycle.CREATE,args,current,after_clock=True,created_order_id=55));self.assertFalse(lifecycle.effect(lifecycle.CREATE,args,current,after_clock=True,created_order_id=56))
        deletion=lifecycle.bind(lifecycle.DELETE,dict(group_handle=target['group_handle'],order_id=55),after,'ITA',60793842)
        self.assertTrue(lifecycle.effect(lifecycle.DELETE,deletion,lifecycle.state(restored,'ITA')))
        bad=copy.deepcopy(current);bad['orders']['groups'][0]['orders'][0]['front_handle']='0x100000042';self.assertFalse(lifecycle.effect(lifecycle.CREATE,args,bad))
        for kind in (1,5,6):
            bad=copy.deepcopy(after);bad['state']['groups'][0]['orders'][0]['order_type_raw']=kind
            with self.assertRaises(ValueError):lifecycle.bind(lifecycle.DELETE,dict(group_handle=target['group_handle'],order_id=55),bad,'ITA',60793842)
    def test_async_receipt_contract_never_uses_effect_or_zero_created_id(self):
        receipt=dict(ok=True,operation=lifecycle.OPERATION,normal_constructor_verified=True,probe_snapshot_unchanged=True,can_execute=True,gui_eligibility_verified=True,posted=True,effect_verified=False,created_order_id=0)
        self.assertTrue(lifecycle.receipt_ready(receipt,lifecycle.CREATE,posted=True))
        self.assertFalse(lifecycle.receipt_ready(dict(receipt,operation='native_army_root_exp_v29'),lifecycle.CREATE,posted=True))
        self.assertFalse(lifecycle.receipt_ready(dict(receipt,gui_eligibility_verified=False),lifecycle.CREATE,posted=True))
        self.assertFalse(lifecycle.build_ready(receipt,lifecycle.CREATE))
    def test_partial_delete_preserves_exact_source_geometry_guard(self):
        from test_plan_lifecycle_execution import LifecycleGame
        game=LifecycleGame(lifecycle.DELETE);block=game.ef_block('AUS');row=block['state']['groups'][0]['orders'][0];row.update(range_from=25000,range_to=75000)
        args=lifecycle.bind(lifecycle.DELETE,dict(group_handle='0x100000035',order_id=66),block,'AUS',100)
        op,wire=lifecycle.payload('AUS',lifecycle.DELETE,args,build=True);self.assertEqual(op,lifecycle.OPERATION);self.assertIn(' 1 25000 75000 ',wire)
        changed=lifecycle.state(copy.deepcopy(block),'AUS');changed['orders']['groups'][0]['orders'][0]['range_from']=0
        with self.assertRaises(ValueError):lifecycle.baseline(lifecycle.DELETE,args,changed)
        after=lifecycle.state(copy.deepcopy(block),'AUS');after['orders']['groups'][0].update(root_ids_98=[],root_ids_b0=[],root_ids_c8=[],orders=[])
        self.assertTrue(lifecycle.effect(lifecycle.DELETE,args,after))
if __name__=='__main__':unittest.main()
