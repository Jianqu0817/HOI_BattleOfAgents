import copy,json,unittest
from pathlib import Path
import native_plan_actions as plans
class PlanActionTests(unittest.TestCase):
    def test_real25_full_ledger_and_clock_scope(self):
        root=Path(__file__).resolve().parents[1]/'runs/full_api_20261112/continuous_20261113/plan_execution25'
        if not(root/'live_acceptance.json').exists():self.skipTest('private sample absent')
        read=lambda n:json.loads((root/n).read_text(encoding='utf8'))
        orders=read('orders_before.json');orders['operation']=plans.OPERATION
        hierarchy=read('hierarchy_before.json')
        self.assertEqual(next(r for r in orders['groups']if r['army_handle']=='0x5f300000035')['orders'][0]['order_id'],225)
        from native_army_plans import execution_payload
        self.assertTrue(execution_payload(hierarchy,orders,'GER','0x5f300000035',True).endswith('1 225 0 1'))
        # Full normalized fake state exercises immediate unrelated-path rejection versus clock evolution.
        from test_army_ef_execution import EFGame
        g=EFGame(plans.KIND);b=g.ef_block('AUS');args=plans.bind(plans.KIND,dict(group_handle='0x100000035',enabled=True),b,'AUS',100)
        after=copy.deepcopy(args['before']);after['orders']['groups'][0]['orders'][0]['executing']=True
        self.assertTrue(plans.effect(plans.KIND,args,after))
        after['units']['units'][0]['path']=[999];self.assertFalse(plans.effect(plans.KIND,args,after));self.assertTrue(plans.effect(plans.KIND,args,after,after_clock=True))
if __name__=='__main__':unittest.main()
