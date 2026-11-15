import copy
import json
import os
from pathlib import Path
import subprocess
import unittest
import native_trade_actions_v7 as formal
import native_trade_actions_v6 as experimental
from native_resource_trade import NativeResourceTrade, OPERATION_V7
import test_native_trade_actions_v6 as fixtures


class TradeV7Tests(unittest.TestCase):
    def setUp(self):
        fixture=fixtures.TradeV6Tests();fixture.setUp()
        self.value,self.target,self.receipt=fixture.value,fixture.target,fixture.receipt

    def test_operation_bound_reuse_does_not_upgrade_v6_or_legacy(self):
        args=formal.bind(formal.ADJUST,self.target,self.value)
        receipt=self.receipt(args);receipt['operation']=formal.OPERATION;receipt['quote_source']='native_normal_trade_quote'
        self.assertTrue(formal.build_ready(receipt,args))
        self.assertFalse(experimental.build_ready(receipt,args))
        self.assertEqual(formal.payload('D01',formal.ADJUST,args,build=True)[0],formal.OPERATION)
        after=copy.deepcopy(self.value);after['contracts'][0].update(contract_e0_raw=1,contract_e4_raw=1,contract_98_raw=800000)
        receipt.update(posted=True,queue_accepted=True)
        self.assertTrue(formal.effect(formal.ADJUST,args,self.value,after,receipt))
        self.assertFalse(experimental.effect(formal.ADJUST,args,self.value,after,receipt))

    def test_formal_snapshot_and_catalog_bound_collections(self):
        raw=dict(snapshot=self.value,country='D01',paused=True,played=True,candidates=dict(ok=True,
            operation=formal.OPERATION,country_native_index=42,date_raw=12345,
            source='normal_resource_tab_callback_and_rows',resource_pools=self.value['resource_pools'],
            initial_selected_resource_native_index=7,resource_indices=[4,7],presentation_resource_restored=True,
            posted=False,gameplay_command_posted=False))
        state=formal.snapshot(raw)
        status=dict(operation=formal.OPERATION,**{k:True for k in ('ready','abi_ready','live_validated',
            'normal_command_queue','all_initialized_resources','presentation_selection_restored',
            'normal_cancel_own_contract_route','fresh_positive_trade_gate')})
        block=dict(state=state,capabilities=status)
        self.assertTrue(formal.enabled(block,formal.CREATE))
        self.assertFalse(experimental.enabled(block,experimental.CREATE))
        self.assertEqual(formal.collections(block,'D01',12345)['native_trade_candidates'][0]['id'],'4:51')
        raw['candidates']['resource_indices']=[4,7,8]
        with self.assertRaises(ValueError):formal.snapshot(raw)

    def test_cancel_cost_is_zero_route_not_a_measured_positive_quote(self):
        target={key:self.target[key] for key in formal.PROPOSALS[formal.CANCEL]}
        args=formal.bind(formal.CANCEL,target,self.value)
        receipt=self.receipt(args);receipt.update(operation=formal.OPERATION,
            quote_source='normal_zero_quantity_cancel',available_factories_native=None)
        self.assertTrue(formal.build_ready(receipt,args))
        self.assertFalse(formal.build_ready(dict(receipt,available_factories_native=0),args))
        self.assertFalse(formal.build_ready(dict(receipt,quote_source='native_normal_trade_quote'),args))

    def test_wrapper_and_actual_formal_host(self):
        game=fixtures.Game();api=NativeResourceTrade(game,operation=OPERATION_V7)
        api.resources(42,request_id='v7.resources');api.all_candidates(42,request_id='v7.pools')
        api.set_import_quantity(42,12345,4,51,0,2,request_id='v7.cancel')
        self.assertEqual({call[0] for call in game.calls},{formal.OPERATION})
        host=Path(os.environ.get('IRON_RESOURCE_TRADE_TEST_HOST_V7',str(Path(__file__).resolve().parents[1]/
            'runs/full_api_20261112/continuous_20261113/trade_lifecycle/build_v7b/resource_trade_test_host.exe')))
        if not host.is_file():self.skipTest('Build formal7 host first')
        run=subprocess.run([str(host)],capture_output=True,text=True,check=True)
        self.assertIn('actual-sidecar fakehost: PASS',run.stdout)
        run=subprocess.run([str(host),'status'],capture_output=True,text=True,check=True)
        status=json.loads(run.stdout)
        self.assertTrue(formal.ready(status))
        self.assertFalse(status['unavailable_exporter_natural_live_case_validated'])
        self.assertFalse(experimental.ready(status))
        result=subprocess.run([str(host),'trade_build 7 12345 7 42 0 0'],capture_output=True,text=True,check=True)
        cancel=json.loads(result.stdout)
        self.assertIsNone(cancel['available_factories_native'])
        self.assertEqual(cancel['quote_source'],'normal_zero_quantity_cancel')
        self.assertFalse(cancel['posted'])

if __name__=='__main__':unittest.main()
