import unittest
from native_air_operations import prepare, adapt_result, NativeAirOperations, OPERATION

class FakeGame:
    def __init__(self): self.calls=[]
    def call(self, op, payload, **kwargs):
        self.calls.append((op,payload,kwargs))
        return {"ok":True,"result":{"ok":True,"constructed_verified":True,"can_execute":True,"posted":True,"queue_accepted":True}}

class AirOperationsTests(unittest.TestCase):
    def setUp(self): self.wing={"handle":"0x500000045","base_handle":"0x100000041","destination_handle":"0x0","daynight":1,"intensity":2}
    def test_exact_transfer(self):
        p=prepare("ITA",123,self.wing,"transfer","0x200000041",post=True)
        self.assertEqual(p["payload"],"post_transfer ITA 123 0x500000045 0x100000041 0x0 0x200000041 normal")
        self.assertEqual(p["affected"]["wing_handles"],["0x500000045"])
        self.wing["daynight"]=0
        self.assertEqual(p["before"]["daynight"],1)
    def test_queue_unknown_effect_and_cost(self):
        g=FakeGame();r=NativeAirOperations(g).apply("ITA",123,self.wing,"daynight",2,request_id="a",post=True)
        self.assertEqual(r["status"],"submitted")
        for key in ("effect_status","arrival_status","support_status"):self.assertEqual(r[key],"unknown")
        self.assertEqual(r["cost"],{"status":"unknown"})
        self.assertEqual(r["native_receipt"]["result"]["queue_accepted"],True)
        self.assertEqual(g.calls[0][0],OPERATION)
    def test_build_is_not_submission(self):
        intent=prepare("ITA",123,self.wing,"intensity",0)
        r=adapt_result(intent,{"ok":True,"constructed_verified":True,"can_execute":True})
        self.assertEqual(r["status"],"validated")
    def test_refusal_and_unknown(self):
        i=prepare("ITA",123,self.wing,"intensity",0,post=True)
        self.assertEqual(adapt_result(i,{"ok":False,"error":"Can false"})["status"],"rejected")
        self.assertEqual(adapt_result(i,{"ok":True,"queue_accepted":True})["status"],"unknown")
    def test_no_bool_enum_or_unsafe_values(self):
        for field,value in [("daynight",True),("daynight",3)]:
            with self.assertRaises(ValueError):prepare("ITA",123,self.wing,field,value)
        with self.assertRaises(ValueError):prepare("ITA",123,self.wing,"transfer","0x0")
        with self.assertRaises(ValueError):prepare("ITA",123,self.wing,"transfer","0x1\npost")
        with self.assertRaises(ValueError):NativeAirOperations(FakeGame()).inspect("ITA",request_id="bad id")

if __name__=="__main__":unittest.main()
