import copy
import unittest
from unittest.mock import Mock
import native_military_access_revoke as sdk
import native_military_access_revoke_actions as api

class Tests(unittest.TestCase):
    def fixture(self):
        row=dict(handle="0x248219451c0",vtable_rva=sdk.ACCESS_VTABLE,owner_index=28,first_index=28,second_index=16,start_date_raw=60793813)
        snapshot=dict(date_raw=60793850,paused=True,played_index=28,actor_index=28,recipient_index=16,
                      bilateral_inventory_complete=True,relations=[row,dict(row,owner_index=16)])
        caps=dict(ok=True,operation=api.OPERATION,experimental=False,action="renounce_own_military_access",
                  ready=True,abi_ready=True,live_validated=True,live_effect_verified=True,normal_command_queue=True,
                  supported_actions=["renounce_own_military_access"])
        block=dict(country="FIN",country_index=28,date_raw=60793850,capabilities=caps,enabled={api.FLAG:True},
                   process_identity=dict(pid=40220,creation_time=134389944758295273),
                   pairs={"ITA":dict(ok=True,kind="native_military_access_revoke_read",snapshot=snapshot)})
        return block
    def bind(self,b):
        return api.bind(api.KIND,{"recipient":"ITA"},b,country="FIN",date_raw=60793850,own_index=28)
    def attempt(self,args,posted=True):
        return dict(ok=True,kind="native_military_access_revoke_attempt",action="renounce_own_military_access",
                    normal_ui_available=True,can_execute=True,post_attempted=posted,queue_accepted=posted,
                    before=copy.deepcopy(args["before"]["snapshot"]),effect_verified=False,cost_raw=None,cooldown_raw=None)
    def test_collection_bind_payload_and_receipt(self):
        b=self.fixture();fake=Mock(return_value=b["pairs"]["ITA"])
        collected=api.collect(fake,"FIN",60793850,28,["FIN","ITA"],b["capabilities"],b["enabled"],process_identity=b["process_identity"])
        self.assertEqual(collected,b)
        fake.assert_called_once_with("call",api.OPERATION,"read_access 60793850 FIN ITA")
        args=self.bind(b)
        self.assertEqual(api.payload("FIN",api.KIND,args,build=True),(api.OPERATION,"probe_revoke 60793850 FIN ITA 0x248219451c0 60793813"))
        self.assertEqual(api.payload("FIN",api.KIND,args)[1].split()[0],"post_revoke")
        api.baseline(api.KIND,args,api.read_state(b,api.KIND,args))
        self.assertTrue(api.build_ready(self.attempt(args,False),args,country="FIN"))
        self.assertEqual(api.collections(b,"FIN",60793850)[api.FLAG][0]["recipient"],"ITA")
    def test_tamper_scope_and_process(self):
        b=self.fixture();args=self.bind(b)
        for key,value in (("recipient","GER"),("relation_handle","0x99"),("start_date_raw",60793814),("own_native_index",16)):
            changed=copy.deepcopy(args);changed[key]=value
            with self.assertRaises(ValueError):api.payload("FIN",api.KIND,changed)
        current=copy.deepcopy(args["before"]);current["process_identity"]["pid"]+=1
        with self.assertRaises(ValueError):api.baseline(api.KIND,args,current)
        game=Mock(pid=40221,creation_time=134389944758295273)
        with self.assertRaises(RuntimeError):api.check_process(game,args["process_identity"])
        b["enabled"][api.FLAG]=False
        with self.assertRaises(ValueError):self.bind(b)
    def test_effect_requires_actual_receipt_and_all_mirrors(self):
        b=self.fixture();args=self.bind(b);t=self.attempt(args);after=copy.deepcopy(args["before"])
        after["snapshot"]["relations"]=[]
        self.assertFalse(api.effect(api.KIND,args,after))
        self.assertTrue(api.effect(api.KIND,args,after,attempt=t))
        after["snapshot"]["date_raw"]+=1
        self.assertFalse(api.effect(api.KIND,args,after,attempt=t))
        self.assertTrue(api.effect(api.KIND,args,after,attempt=t,after_clock=True))
        after["snapshot"]["relations"]=[b["pairs"]["ITA"]["snapshot"]["relations"][1]]
        self.assertFalse(api.effect(api.KIND,args,after,attempt=t,after_clock=True))
        after["snapshot"]["relations"]=[];t["queue_accepted"]=False
        self.assertFalse(api.effect(api.KIND,args,after,attempt=t,after_clock=True))
    def test_v2_explicit_and_old_default(self):
        g=Mock();sdk.status(g);self.assertEqual(g.call.call_args.args[0],sdk.OPERATION)
        sdk.status(g,operation=sdk.OPERATION_V2);self.assertEqual(g.call.call_args.args[0],api.OPERATION)
        with self.assertRaises(ValueError):sdk.status(g,operation="unqualified")

if __name__=="__main__":unittest.main()
