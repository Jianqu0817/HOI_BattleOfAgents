import copy
import unittest
from unittest.mock import Mock
import native_military_access_revoke as api

class Tests(unittest.TestCase):
    def test_typed_client(self):
        game=Mock()
        api.post_revoke(game, 123, "FIN", "ITA", "0x123", 122, request_id="durable")
        game.call.assert_called_once_with(api.OPERATION, "post_revoke 123 FIN ITA 0x123 122", request_id="durable")
        for invalid in ("", None):
            with self.assertRaises(ValueError):
                api.post_revoke(game,123,"FIN","ITA","0x123",122,request_id=invalid)
    def snapshots(self):
        own=dict(handle="0x1",vtable_rva=api.ACCESS_VTABLE,owner_index=1,first_index=1,second_index=16,start_date_raw=122)
        reverse=dict(own,handle="0x2",owner_index=16,first_index=16,second_index=1)
        other=dict(own,handle="0x3",vtable_rva="0x29dcc08")
        before=dict(date_raw=123,paused=True,played_index=1,actor_index=1,recipient_index=16,bilateral_inventory_complete=True,relations=[own,reverse,other])
        after=dict(before,relations=[reverse,other])
        attempt=dict(ok=True,action="renounce_own_military_access",post_attempted=True,queue_accepted=True,normal_ui_available=True,can_execute=True,before=copy.deepcopy(before))
        return before,after,attempt
    def test_effect_removes_only_exact(self):
        b,a,t=self.snapshots()
        self.assertTrue(api.verify_effect(b,a,t)["effect_verified"])
        self.assertFalse(api.verify_effect(b,b,t)["effect_verified"])
        a["relations"]=[]
        self.assertFalse(api.verify_effect(b,a,t)["effect_verified"])
    def test_reverse_unknown_stale_and_foreign_owner(self):
        for field,value in (("date_raw",124),("played_index",16),("bilateral_inventory_complete",False)):
            b,a,t=self.snapshots();a[field]=value
            self.assertFalse(api.verify_effect(b,a,t)["effect_verified"])
        b,a,t=self.snapshots();t["queue_accepted"]=False
        self.assertFalse(api.verify_effect(b,a,t)["effect_verified"])
        b["relations"]=b["relations"][1:]
        with self.assertRaises(ValueError):api.exact_relation(b)
    def test_real_dual_index_mirrors(self):
        # Literal fixture from access_revoke_native/FIN_ITA_initial.json (2026-11-13).
        row = dict(handle="0x248219451c0", vtable_rva=api.ACCESS_VTABLE,
                   owner_index=28, first_index=28, second_index=16, start_date_raw=60793813)
        b = dict(date_raw=60793850, paused=True, played_index=16, actor_index=28,
                 recipient_index=16, bilateral_inventory_complete=True,
                 relations=[row, dict(row, owner_index=16)])
        # Root must control FIN for the normal Post; the captured read was under ITA.
        b["played_index"] = b["actor_index"]
        selected = api.exact_relation(b)
        self.assertEqual(selected["owner_index"], 28)
        self.assertEqual(len(b["relations"]), 2)
        reverse = dict(selected, handle="0x987", owner_index=16, first_index=16, second_index=28)
        other = dict(selected, handle="0x988", vtable_rva="0x29dcc08")
        b["relations"].extend([reverse, other])
        t = dict(ok=True, action="renounce_own_military_access", post_attempted=True, queue_accepted=True,
                 normal_ui_available=True, can_execute=True, before=copy.deepcopy(b))
        a = dict(b, relations=[reverse, other])
        self.assertTrue(api.verify_effect(b, a, t)["effect_verified"])
        # Either leftover membership means the object is not fully unregistered.
        for mirror in b["relations"][:2]:
            partial = dict(b, relations=[mirror, reverse, other])
            self.assertFalse(api.verify_effect(b, partial, t)["effect_verified"])
        changed_identity = dict(b["relations"][1], start_date_raw=60793814)
        mismatch_before = dict(b, relations=[selected, changed_identity, reverse, other])
        t["before"] = copy.deepcopy(mismatch_before)
        self.assertFalse(api.verify_effect(mismatch_before, a, t)["effect_verified"])
    def test_replacement_is_not_restore_or_remove(self):
        b,a,t=self.snapshots();a["relations"].append(dict(b["relations"][0],handle="0x9",start_date_raw=123))
        self.assertFalse(api.verify_effect(b,a,t)["effect_verified"])

if __name__=="__main__":unittest.main()
