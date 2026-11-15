import copy
import unittest
import native_trade_actions as trade


class TradeActionsTests(unittest.TestCase):
    def setUp(self):
        self.state = dict(ok=True, scope='own_existing_import_contracts', country='D01',
                          country_native_index=42, date_raw=12345, paused=True, played=True,
                          selected_resource_native_index=99, auto_import_blocks_manual=False,
                          candidates=[dict(exporter_native_index=51, normal_ui_gate_cached=False)],
                          contracts=[dict(resource_native_index=99, exporter_native_index=51,
                                          contract_e0_raw=2, contract_e4_raw=2, contract_98_raw=1600000),
                                     dict(resource_native_index=4, exporter_native_index=52,
                                          contract_e0_raw=1, contract_e4_raw=1, contract_98_raw=750000)])
        self.target = dict(resource_native_index=99, exporter_native_index=51, quantity=8)
        self.args = trade.bind(trade.ADJUST, self.target, self.state)

    def receipt(self):
        return dict(ok=True, operation=trade.OPERATION, posted=True, queue_accepted=True,
                    fresh_normal_ui_gate=True, constructed_verified=True,
                    country_native_index=42, date_raw=12345, resource_native_index=99,
                    exporter_native_index=51, requested_resource_quantity=8,
                    previous_contract_e0_raw=2, factory_cost_fixed_raw=100000,
                    factory_cost_fixed_scale=100000, gui_factory_cost_rounded=1)

    def test_generic_native_identity_and_frozen_guard_not_sample_whitelist(self):
        self.assertEqual(trade.payload('D01',trade.ADJUST,self.args,build=True),
                         (trade.OPERATION,'trade_build 42 12345 99 51 8 2'))
        trade.baseline(trade.ADJUST,self.args,self.state)
        # Cached false is not eligibility: live native fresh gate decides.
        self.state['contracts'][0]['contract_e0_raw']=3
        with self.assertRaisesRegex(ValueError,'baseline changed'):
            trade.baseline(trade.ADJUST,self.args,self.state)

    def test_absent_zero_unselected_automatic_and_nonpaused_reject(self):
        for update in [dict(quantity=0),dict(resource_native_index=7),dict(exporter_native_index=99)]:
            with self.subTest(update=update),self.assertRaises(ValueError):
                trade.bind(trade.ADJUST,dict(self.target,**update),self.state)
        for update in [dict(paused=False),dict(played=False),dict(auto_import_blocks_manual=True)]:
            with self.subTest(update=update),self.assertRaises(ValueError):
                trade.bind(trade.ADJUST,self.target,dict(self.state,**update))

    def test_complete_inventory_and_quote_effect_not_queue_only(self):
        after=copy.deepcopy(self.state)
        after['contracts'][0].update(contract_e0_raw=1,contract_e4_raw=1,contract_98_raw=800000)
        self.assertTrue(trade.effect(trade.ADJUST,self.args,self.state,after,self.receipt()))
        self.assertFalse(trade.effect(trade.ADJUST,self.args,self.state,self.state,self.receipt()))
        after['contracts'][1]['contract_98_raw']=1
        self.assertFalse(trade.effect(trade.ADJUST,self.args,self.state,after,self.receipt()))

    def test_context_snapshot_and_fee_mismatch(self):
        raw=dict(snapshot=self.state,candidates=dict(ok=True,country_native_index=42,date_raw=12345,
                   resource_native_index=99,auto_import_blocks_manual=False,candidates=self.state['candidates']),
                 country='D01',paused=True,played=True)
        self.assertEqual(trade.snapshot(raw)['selected_resource_native_index'],99)
        raw['candidates']['date_raw']=12346
        with self.assertRaises(ValueError):trade.snapshot(raw)
        after=copy.deepcopy(self.state)
        after['contracts'][0].update(contract_e0_raw=1,contract_e4_raw=1,contract_98_raw=800000)
        receipt=self.receipt();receipt['factory_cost_fixed_raw']=200000
        self.assertFalse(trade.effect(trade.ADJUST,self.args,self.state,after,receipt))

    def test_lifecycle_inventory_identity_null_absence_and_cancel_persistence(self):
        absent=copy.deepcopy(self.state);absent['contracts'].pop(0)
        args=trade.bind(trade.CREATE,self.target,absent)
        self.assertEqual(args['expected_contract_e0_raw'],-1)
        self.assertEqual(trade.payload('D01',trade.CREATE,args)[0],trade.LIFECYCLE_OPERATION)
        receipt=self.receipt();receipt.update(operation=trade.LIFECYCLE_OPERATION,previous_contract_e0_raw=None)
        after=copy.deepcopy(self.state);after['contracts'][0].update(contract_e0_raw=1,contract_e4_raw=1,contract_98_raw=800000)
        self.assertTrue(trade.effect(trade.CREATE,args,absent,after,receipt))
        cancel=trade.bind(trade.CANCEL,{k:self.target[k] for k in trade.PROPOSALS[trade.CANCEL]},after)
        receipt.update(previous_contract_e0_raw=1,requested_resource_quantity=0,factory_cost_fixed_raw=0,gui_factory_cost_rounded=0)
        self.assertTrue(trade.effect(trade.CANCEL,cancel,after,absent,receipt))
        target=trade.target_fields(cancel,absent)
        self.assertEqual(target,{'absent':True})
        self.assertTrue(trade.persisted(cancel,absent,target))
        self.assertFalse(trade.persisted(cancel,after,target))
        with self.assertRaises(ValueError):trade.bind(trade.CREATE,self.target,self.state)
        with self.assertRaises(ValueError):trade.bind(trade.CANCEL,{k:self.target[k] for k in trade.PROPOSALS[trade.CANCEL]},absent)


if __name__=='__main__':unittest.main()
