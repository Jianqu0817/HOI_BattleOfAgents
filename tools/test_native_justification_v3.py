import copy
import json
import unittest
from unittest.mock import Mock
import native_justification_v3 as j
import native_justification_v3_actions as a

IDENTITY={"pid":40220,"creation_time":134389944758295273}
HANDLE="0x248258b9aa0"
def row():return dict(handle=HANDLE,vtable_rva=j.TASK_VTABLE,type=j.TASK_TYPE,actor_index=16,recipient_index=28,cb_type_index=1,start_storage_guard_raw=j.DATE_UNSET,end_storage_raw=j.DATE_UNSET,start_date_raw=None,end_date_override_raw=None,total_cost_raw=2000000,daily_cost_raw=100000,points_raw=0,pay_upfront=True,threat_raw=399096,progress_fraction_raw=0,ui_remaining_days=20,ui_estimated_end_date_raw=60794335,date_semantics="optional_storage_plus_current_engine_estimate_not_completion_evidence",states=[111])
def read(tasks=None,date=60793855,pp=8839752):
    s=dict(date_raw=date,actor_index=16,played_index=16,paused=True,political_power_raw=pp,tasks=tasks or [],goals=[dict(handle="0x123",actor_index=16,recipient_index=21,type_token=1,available=True)],task_inventory_complete=True,goal_inventory_complete=True)
    return dict(ok=True,kind="native_justification_read",snapshot=s,baseline_token=json.dumps(s,separators=(",",":")).encode().hex(),local_created_handle=None)
def block(r):return dict(country="ITA",country_index=16,date_raw=r["snapshot"]["date_raw"],process_identity=IDENTITY,capabilities=dict(ok=True,operation=j.OPERATION,abi_ready=True,normal_ctor_queue=True,experimental=True),enabled={a.FLAG:True},read=r,types=dict(ok=True,date_raw=r["snapshot"]["date_raw"],types=[dict(index=1,key="take_state")]),recipients={"FIN":dict(ok=True,date_raw=r["snapshot"]["date_raw"],recipient_index=28,states=[111])},quotes={})
def attempt(r,verb="post_create",posted=True):return dict(ok=True,kind="native_justification_attempt",operation=verb,actor="ITA",recipient="FIN",recipient_index=28,cb_type_index=1,state_id=111,constructed_verified=True,normal_ui_available=True,can_execute=True,posted=posted,queue_accepted=posted,effect_verified=False,cost_raw=None if "cancel"in verb else 400000,cost_semantics="unknown_cancel_refund"if"cancel"in verb else"normal_engine_dynamic_create_quote",before=copy.deepcopy(r["snapshot"]),before_token=r["baseline_token"])
def current(r):return dict(process_identity=IDENTITY,actor="ITA",recipient="FIN",read=r)
def create_args():
    b=block(read());q=attempt(b["read"],"quote_create",False)
    return a.bind(a.CREATE,dict(recipient="FIN",cb_type_index=1,state_id=111),a.with_quote(b,"ITA",q),country="ITA",date_raw=60793855,own_index=16)

class Tests(unittest.TestCase):
    def test_fresh_existing_cancel_not_module_local_and_after_clock(self):
        r=read([row()],date=60793856);r["snapshot"]["tasks"][0]["points_raw"]=4166;r["baseline_token"]=json.dumps(r["snapshot"],separators=(",",":")).encode().hex()
        args=a.bind(a.CANCEL,dict(recipient="FIN",handle=HANDLE),block(r),country="ITA",date_raw=60793856,own_index=16)
        op,wire=a.payload("ITA",a.CANCEL,args)
        self.assertEqual(op,j.OPERATION);self.assertIn("post_cancel 60793856 ITA FIN",wire)
        self.assertIn(str(j.DATE_UNSET),wire)
        after=read(date=60793856,pp=8839752)
        self.assertTrue(a.effect(a.CANCEL,args,current(after),attempt=attempt(r,"post_cancel")))
        self.assertEqual(j.verify_cancel_effect(r,after,attempt(r,"post_cancel"),handle=HANDLE)["observed_pp_delta_raw"],0)
    def test_ambiguous_wrong_owner_direction_and_incomplete(self):
        for mutate in (lambda r:r["snapshot"]["tasks"].append(dict(row(),handle="0x248258b9bb0")),lambda r:r["snapshot"]["tasks"][0].update(actor_index=28),lambda r:r["snapshot"].update(task_inventory_complete=False)):
            r=read([row()]);mutate(r);r["baseline_token"]=json.dumps(r["snapshot"],separators=(",",":")).encode().hex()
            with self.assertRaises(ValueError):j.exact_instance(r,HANDLE)
        b=block(read([row()]));b["recipients"]["FIN"]["recipient_index"]=20
        with self.assertRaises(ValueError):a.bind(a.CANCEL,dict(recipient="FIN",handle=HANDLE),b,country="ITA",date_raw=60793855,own_index=16)
    def test_full_before_and_process_not_silently_changed(self):
        args=create_args();bad=copy.deepcopy(args);bad["before"]["snapshot"]["political_power_raw"]+=1
        with self.assertRaises(ValueError):a.payload("ITA",a.CREATE,bad)
        bad=current(args["before"]);bad["process_identity"]={"pid":1,"creation_time":2}
        with self.assertRaises(ValueError):a.baseline(a.CREATE,args,bad)
    def test_dynamic_quote_explicit_revision_and_inventory(self):
        b=block(read());saved=copy.deepcopy(b);q=attempt(b["read"],"quote_create",False)
        with self.assertRaises(ValueError):a.bind(a.CREATE,dict(recipient="FIN",cb_type_index=1,state_id=111),b,country="ITA",date_raw=60793855,own_index=16)
        revised=a.with_quote(b,"ITA",q);self.assertEqual(b,saved);self.assertEqual(len(revised["quotes"]),1)
        args=create_args();self.assertTrue(a.payload("ITA",a.CREATE,args)[1].endswith(q["before_token"]))
        q["before"]["date_raw"]+=1
        with self.assertRaises(ValueError):a.with_quote(b,"ITA",q)
    def test_create_effect_and_real_receipt_required_for_clock(self):
        args=create_args();post=attempt(args["before"]);after=read([row()],pp=8439752)
        self.assertTrue(a.effect(a.CREATE,args,current(after),attempt=post))
        progressed=row();progressed.update(points_raw=4166,progress_fraction_raw=208,ui_remaining_days=20,ui_estimated_end_date_raw=60794336)
        later=read([progressed],date=60793856,pp=8440000)
        self.assertTrue(a.effect(a.CREATE,args,current(later),attempt=post,after_clock=True,immediate=current(after)))
        self.assertFalse(a.effect(a.CREATE,args,current(later),attempt=post,after_clock=True))
        unknown=copy.deepcopy(post);unknown["queue_accepted"]=False
        self.assertFalse(a.effect(a.CREATE,args,current(after),attempt=unknown))
        progressed["states"]=[112]
        self.assertFalse(a.effect(a.CREATE,args,current(read([progressed],date=60793856)),attempt=post,after_clock=True,immediate=current(after)))
    def test_cancel_clock_removal_preserves_other_inventory(self):
        r=read([row()]);args=a.bind(a.CANCEL,dict(recipient="FIN",handle=HANDLE),block(r),country="ITA",date_raw=60793855,own_index=16)
        post=attempt(r,"post_cancel");im=current(read());later=current(read(date=60793856,pp=8840000))
        self.assertTrue(a.effect(a.CANCEL,args,later,attempt=post,after_clock=True,immediate=im))
        self.assertFalse(a.effect(a.CANCEL,args,later,attempt=post,after_clock=True))
        self.assertFalse(a.effect(a.CANCEL,args,current(r),attempt=post))
    def test_collect_only_own_and_public_and_frozen_collections(self):
        b=block(read());calls=[]
        def call(mode,op,wire):
            calls.append(wire)
            return copy.deepcopy(b["read"]if wire.startswith("list")else b["types"]if wire.startswith("types")else b["recipients"]["FIN"])
        result=a.collect(call,"ITA",60793855,16,["ITA","FIN"],b["capabilities"],b["enabled"],process_identity=IDENTITY)
        self.assertEqual(calls,["list 60793855 ITA","types 60793855 ITA","states 60793855 ITA FIN"])
        c=a.collections(result,"ITA",60793855);c["justification_recipients"]["FIN"]["states"].append(222)
        self.assertEqual(result["recipients"]["FIN"]["states"],[111])
    def test_v1_v2_stay_frozen_and_explicit_post_id(self):
        import native_justification as v1
        import native_justification_v2 as v2
        self.assertNotEqual(v1.OPERATION,j.OPERATION);self.assertNotEqual(v2.OPERATION,j.OPERATION)
        args=create_args();g=Mock()
        with self.assertRaises(ValueError):j.post_create(g,args["quote"],request_id="")
        g.call.assert_not_called()
        j.post_create(g,args["quote"],request_id="durable");self.assertEqual(g.call.call_args.args[0],j.OPERATION)
        with self.assertRaises(ValueError):j.snapshot(dict(args["before"],baseline_token="00"))

if __name__=="__main__":unittest.main()
