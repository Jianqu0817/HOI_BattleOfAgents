import unittest
import os
import subprocess
from pathlib import Path
from native_resource_trade import NativeResourceTrade, MAX_QUANTITY, OPERATION, OPERATION_V3, OPERATION_V4, OPERATION_V5

class FakeGame:
    def __init__(self): self.calls=[]
    def call(self, operation, payload, *, request_id):
        self.calls.append((operation,payload,request_id))
        return {'ok':True}

class ResourceTradeWrapperTests(unittest.TestCase):
    def test_native_identity_and_zero_use_separate_existing_transport(self):
        game=FakeGame();trade=NativeResourceTrade(game)
        trade.inspect(42,request_id='inspect_1')
        trade.quote(42,0,16,request_id='quote_1')
        trade.build(42,0,0,request_id='build_cancel_1')
        self.assertEqual(game.calls,[(OPERATION,'inspect 42','inspect_1'),(OPERATION,'quote 42 0 16','quote_1'),(OPERATION,'build 42 0 0','build_cancel_1')])
        self.assertFalse(hasattr(trade,'post'))
    def test_fresh_gate_v3_explicit_post_and_native_raw_precondition(self):
        game=FakeGame();trade=NativeResourceTrade(game,operation=OPERATION_V3)
        trade.candidates(16,request_id='candidate_1')
        trade.set_import_quantity(16,12345,7,1,16,2,request_id='build_1')
        trade.set_import_quantity(16,12345,7,1,0,2,request_id='post_1',post=True)
        self.assertEqual(game.calls[-2:],[(OPERATION_V3,'trade_build 16 12345 7 1 16 2','build_1'),(OPERATION_V3,'trade_post 16 12345 7 1 0 2','post_1')])
        with self.assertRaises(ValueError):NativeResourceTrade(game).set_import_quantity(16,12345,7,1,16,2,request_id='x')
        with self.assertRaises(ValueError):trade.set_import_quantity(16,12345,7,1,16,2,request_id='x',post=1)

    def test_invalid_payloads_never_reach_transport(self):
        game=FakeGame();trade=NativeResourceTrade(game)
        for own,ordinal,quantity in [('D01',0,1),(True,0,1),(0,0,1),(7,-1,1),(7,0,-1),(7,0,MAX_QUANTITY+1),(7,0,True)]:
            with self.subTest(values=(own,ordinal,quantity)),self.assertRaises(ValueError):trade.build(own,ordinal,quantity,request_id='x')
        with self.assertRaises(ValueError):trade.status(request_id='x y')
        self.assertEqual(game.calls,[])
    def test_formal4_preserves_experimental_lifecycle_and_blocks_unaccepted_lifecycle(self):
        game=FakeGame();formal=NativeResourceTrade(game,operation=OPERATION_V4)
        formal.set_import_quantity(42,12345,99,51,8,2,request_id='formal4')
        self.assertEqual(game.calls[-1],(OPERATION_V4,'trade_build 42 12345 99 51 8 2','formal4'))
        for quantity,previous in [(0,2),(8,-1)]:
            with self.assertRaises(ValueError):formal.set_import_quantity(42,12345,99,51,quantity,previous,request_id='blocked')
        experimental=NativeResourceTrade(game,operation=OPERATION_V3)
        experimental.set_import_quantity(42,12345,99,51,0,2,request_id='exp.cancel')
        experimental.set_import_quantity(42,12345,99,51,8,-1,request_id='exp.new')
    def test_formal4_actual_sidecar_fakehost(self):
        host = Path(os.environ.get('IRON_RESOURCE_TRADE_TEST_HOST_V4', str(Path(__file__).resolve().parents[1]/'runs/full_api_20261112/resource_trade/build_formal4_final/resource_trade_test_host.exe')))
        if not host.is_file(): self.skipTest('Build formal4 resource trade host first')
        result = subprocess.run([str(host)], capture_output=True, text=True, check=True)
        self.assertIn('actual-sidecar fakehost: PASS', result.stdout)
        status = subprocess.run([str(host), 'status'], capture_output=True, text=True, check=True)
        self.assertIn('"operation":"native_resource_trade_v4"', status.stdout)
        self.assertIn('"new_contract":false', status.stdout)

    def test_formal5_explicit_lifecycle_wrapper_and_sidecar(self):
        game=FakeGame();api=NativeResourceTrade(game,operation=OPERATION_V5)
        api.set_import_quantity(42,12345,99,51,0,2,request_id='v5.cancel',post=True)
        api.set_import_quantity(42,12345,99,51,8,-1,request_id='v5.create')
        self.assertEqual(game.calls,[(OPERATION_V5,'trade_post 42 12345 99 51 0 2','v5.cancel'),
                                     (OPERATION_V5,'trade_build 42 12345 99 51 8 -1','v5.create')])
        host=Path(os.environ.get('IRON_RESOURCE_TRADE_TEST_HOST_V5',str(Path(__file__).resolve().parents[1]/'runs/full_api_20261112/continuous_20261113/trade_lifecycle/build_v5/resource_trade_test_host.exe')))
        if not host.is_file():self.skipTest('Build formal5 resource trade host first')
        result=subprocess.run([str(host)],capture_output=True,text=True,check=True)
        self.assertIn('actual-sidecar fakehost: PASS',result.stdout)
        result=subprocess.run([str(host),'status'],capture_output=True,text=True,check=True)
        self.assertIn('"operation":"native_resource_trade_v5"',result.stdout)
        self.assertIn('"new_contract":true',result.stdout)

    def test_actual_sidecar_fakehost(self):
        host=Path(__file__).resolve().parents[1]/'runs/full_api_20261112/resource_trade/build_v1_final/resource_trade_test_host.exe'
        if not host.is_file():self.skipTest('Build resource trade host first')
        result=subprocess.run([str(host)],capture_output=True,text=True,check=True)
        self.assertIn('actual-sidecar fakehost: PASS',result.stdout)
        v3=host.parents[1]/'build_v3_final/resource_trade_test_host.exe'
        if v3.is_file():
            result=subprocess.run([str(v3)],capture_output=True,text=True,check=True)
            self.assertIn('actual-sidecar fakehost: PASS',result.stdout)
        v4=host.parents[1]/'build_formal4_final/resource_trade_test_host.exe'
        if v4.is_file():
            result=subprocess.run([str(v4)],capture_output=True,text=True,check=True)
            self.assertIn('actual-sidecar fakehost: PASS',result.stdout)

if __name__=='__main__':unittest.main()

