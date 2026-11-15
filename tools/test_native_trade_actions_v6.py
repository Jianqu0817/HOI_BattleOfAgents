import copy
import os
from pathlib import Path
import subprocess
import unittest
import native_trade_actions_v6 as trade
import native_trade_actions as legacy
from native_resource_trade import NativeResourceTrade, OPERATION_V6


class Game:
    def __init__(self): self.calls=[]
    def call(self, operation, payload, *, request_id):
        self.calls.append((operation,payload,request_id));return {}


class TradeV6Tests(unittest.TestCase):
    def setUp(self):
        self.value=dict(ok=True,scope='own_existing_import_contracts',country='D01',
          country_native_index=42,date_raw=12345,paused=True,played=True,
          selected_resource_native_index=7,auto_import_blocks_manual=False,
          contracts=[dict(resource_native_index=4,exporter_native_index=51,
                         contract_e0_raw=2,contract_e4_raw=2,contract_98_raw=1600000),
                     dict(resource_native_index=7,exporter_native_index=52,
                         contract_e0_raw=1,contract_e4_raw=1,contract_98_raw=800000)],
          resource_pools=[dict(ok=True,country_native_index=42,date_raw=12345,resource_native_index=r,
                            auto_import_blocks_manual=False,candidates=rows) for r,rows in
                         [(4,[dict(exporter_native_index=51,normal_ui_gate_cached=False)]),(7,[])]])
        self.target=dict(resource_native_index=4,exporter_native_index=51,quantity=8)

    def receipt(self,args,post=False):
        return dict(ok=True,operation=trade.OPERATION,posted=post,queue_accepted=post,
            country_native_index=42,date_raw=12345,resource_native_index=args['resource_native_index'],
            exporter_native_index=args['exporter_native_index'],requested_resource_quantity=args['quantity'],
            previous_contract_e0_raw=None if args['expected_contract_e0_raw']==-1 else args['expected_contract_e0_raw'],
            fresh_normal_ui_gate=args['quantity']!=0,normal_cancel_contract_gate=args['quantity']==0,
            normal_trade_eligibility_verified=True,constructed_verified=True,engine_structural_can_execute=True,
            presentation_resource_restored=True,factory_cost_fixed_raw=0 if args['quantity']==0 else 100000,
            factory_cost_fixed_scale=100000,gui_factory_cost_rounded=0 if args['quantity']==0 else 1)

    def test_cross_resource_and_legacy_unchanged(self):
        args=trade.bind(trade.ADJUST,self.target,self.value)
        self.assertEqual(trade.payload('D01',trade.ADJUST,args,build=True),
                         (trade.OPERATION,'trade_build 42 12345 4 51 8 2'))
        self.assertTrue(trade.build_ready(self.receipt(args),args))
        with self.assertRaisesRegex(ValueError,'not currently selected'):
            legacy.bind(legacy.ADJUST,self.target,dict(self.value,candidates=[]))
        self.assertEqual(legacy.operation(legacy.ADJUST),'native_resource_trade_v4')
        self.assertEqual(legacy.operation(legacy.CANCEL),'native_resource_trade_v5')

    def test_unavailable_exporter_cancel_uses_exact_own_contract(self):
        self.value['resource_pools'][0]['candidates']=[]
        target={k:self.target[k] for k in trade.PROPOSALS[trade.CANCEL]}
        args=trade.bind(trade.CANCEL,target,self.value)
        self.assertEqual(args['quantity'],0)
        with self.assertRaises(ValueError):trade.bind(trade.ADJUST,self.target,self.value)
        after=copy.deepcopy(self.value);after['contracts'].pop(0)
        receipt=self.receipt(args,post=True)
        self.assertTrue(trade.effect(trade.CANCEL,args,self.value,after,receipt))
        self.assertEqual(trade.target_fields(args,after),{'absent':True})
        self.assertTrue(trade.persisted(args,after,{'absent':True}))
        after['contracts'][0]['contract_98_raw']=0
        self.assertFalse(trade.effect(trade.CANCEL,args,self.value,after,receipt))
        for field in ['normal_cancel_contract_gate','normal_trade_eligibility_verified','presentation_resource_restored']:
            bad=dict(receipt);bad[field]=False
            self.assertFalse(trade.build_ready(dict(bad,posted=False,queue_accepted=False),args))
        with self.assertRaises(ValueError):trade.bind(trade.CANCEL,target,dict(self.value,contracts=[]))

    def test_new_adjust_effect_requires_independent_complete_inventory(self):
        args=trade.bind(trade.ADJUST,self.target,self.value)
        after=copy.deepcopy(self.value);after['contracts'][0].update(contract_e0_raw=1,contract_e4_raw=1,contract_98_raw=800000)
        receipt=self.receipt(args,post=True)
        self.assertTrue(trade.effect(trade.ADJUST,args,self.value,after,receipt))
        self.assertFalse(trade.effect(trade.ADJUST,args,self.value,self.value,receipt))
        absent=copy.deepcopy(self.value);absent['contracts'].pop(0)
        create=trade.bind(trade.CREATE,self.target,absent)
        self.assertTrue(trade.effect(trade.CREATE,create,absent,after,self.receipt(create,post=True)))
        stale=copy.deepcopy(self.value);stale['contracts'][0]['contract_e0_raw']=4
        with self.assertRaisesRegex(ValueError,'baseline changed'):trade.baseline(trade.ADJUST,args,stale)

    def test_snapshot_pool_context_duplicates_and_restoration(self):
        raw=dict(snapshot=self.value,country='D01',paused=True,played=True,candidates=dict(ok=True,
            operation=trade.OPERATION,country_native_index=42,date_raw=12345,
            source='normal_resource_tab_callback_and_rows',resource_pools=self.value['resource_pools'],
            initial_selected_resource_native_index=7,resource_indices=[4,7],presentation_resource_restored=True,
            posted=False,gameplay_command_posted=False))
        self.assertEqual(trade.snapshot(raw)['selected_resource_native_index'],7)
        for field in ['presentation_resource_restored','gameplay_command_posted']:
            bad=copy.deepcopy(raw);bad['candidates'][field]=not bad['candidates'][field]
            with self.assertRaises(ValueError):trade.snapshot(bad)
        bad=copy.deepcopy(raw);bad['candidates']['resource_pools'][0]['date_raw']+=1
        with self.assertRaises(ValueError):trade.snapshot(bad)
        bad=copy.deepcopy(raw);bad['candidates']['resource_pools'].append(bad['candidates']['resource_pools'][0])
        with self.assertRaises(ValueError):trade.snapshot(bad)

    def test_explicit_wrapper_and_not_ready_until_live_acceptance(self):
        game=Game();api=NativeResourceTrade(game,operation=OPERATION_V6)
        api.resources(42,request_id='v6.resources');api.all_candidates(42,request_id='v6.pools')
        api.set_import_quantity(42,12345,4,51,0,2,request_id='v6.cancel')
        self.assertEqual([c[1] for c in game.calls],['resources 42','all_candidates 42','trade_build 42 12345 4 51 0 2'])
        with self.assertRaises(ValueError):NativeResourceTrade(game).all_candidates(42,request_id='no')
        self.assertFalse(trade.ready(dict(operation=trade.OPERATION,ready=False)))

    def test_actual_v6_host(self):
        host=Path(os.environ.get('IRON_RESOURCE_TRADE_TEST_HOST_V6',str(Path(__file__).resolve().parents[1]/
            'runs/full_api_20261112/continuous_20261113/trade_lifecycle/build_v6b/resource_trade_test_host.exe')))
        if not host.is_file():self.skipTest('Build v6 host first')
        result=subprocess.run([str(host)],capture_output=True,text=True,check=True)
        self.assertIn('actual-sidecar fakehost: PASS',result.stdout)
        status=subprocess.run([str(host),'status'],capture_output=True,text=True,check=True)
        self.assertIn('"live_validated":false',status.stdout)

if __name__=='__main__':unittest.main()

