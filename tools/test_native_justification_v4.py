import copy
import json
import unittest
from unittest.mock import Mock
import native_justification_v4 as j
import native_justification_actions as a

IDENTITY={"pid":40220,"creation_time":134389944758295273}
HANDLE="0x248258b9aa0"
def row():return dict(handle=HANDLE,vtable_rva=j.TASK_VTABLE,type=j.TASK_TYPE,actor_index=16,recipient_index=28,cb_type_index=1,start_storage_guard_raw=j.DATE_UNSET,end_storage_raw=j.DATE_UNSET,start_date_raw=None,end_date_override_raw=None,total_cost_raw=2000000,daily_cost_raw=100000,points_raw=0,pay_upfront=True,threat_raw=399096,progress_fraction_raw=0,ui_remaining_days=20,ui_estimated_end_date_raw=60794335,date_semantics="optional_storage_plus_current_engine_estimate_not_completion_evidence",states=[111])
def read(tasks=None,date=60793855,pp=8839752):
    s=dict(date_raw=date,actor_index=16,played_index=16,paused=True,political_power_raw=pp,tasks=tasks or [],goals=[dict(handle="0x123",actor_index=16,recipient_index=21,type_token=1,available=True)],task_inventory_complete=True,goal_inventory_complete=True)
    return dict(ok=True,kind="native_justification_read",snapshot=s,baseline_token=json.dumps(s,separators=(",",":")).encode().hex(),local_created_handle=None)
def identity(tag,date=60793855):return dict(ok=True,kind="public_country_identity",requested_tag=tag,tag=tag,tag_known=True,private_inbox_read=False,date_raw=date,index=28)
def block(r):return dict(country="ITA",country_index=16,date_raw=r["snapshot"]["date_raw"],process_identity=IDENTITY,capabilities=dict(ok=True,operation=j.OPERATION,abi_ready=True,normal_ctor_queue=True,experimental=False,ready=True,live_validated=True,live_effect_verified=True,cross_hour_cancel_live_validated=True,frozen_existing_own_instance_cancel_live_validated=True),enabled={a.FLAG:True},read=r,types=dict(ok=True,date_raw=r["snapshot"]["date_raw"],types=[dict(index=1,key="take_state")]),recipients={"FIN":dict(ok=True,date_raw=r["snapshot"]["date_raw"],recipient_index=28,states=[111])},recipient_identities={"FIN":identity("FIN",r["snapshot"]["date_raw"])},quotes={})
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
            return copy.deepcopy(b["read"]if wire.startswith("list")else b["types"]if wire.startswith("types")else identity("FIN")if wire.startswith("country_identity")else b["recipients"]["FIN"])
        result=a.collect(call,"ITA",60793855,16,["ITA","GER"],b["capabilities"],b["enabled"],process_identity=IDENTITY,requested_targets=("FIN",))
        self.assertEqual(calls,["list 60793855 ITA","types 60793855 ITA","country_identity 60793855 FIN","states 60793855 ITA FIN"])
        c=a.collections(result,"ITA",60793855);c["native_justification_recipients"][0]["states"].append(222)
        self.assertEqual(result["recipients"]["FIN"]["states"],[111])
        self.assertTrue(all(isinstance(v,list)for v in c.values()))
        self.assertEqual(a.domain(a.CREATE)["operation"],j.OPERATION)
    def test_v1_v2_stay_frozen_and_explicit_post_id(self):
        import native_justification as v1
        import native_justification_v2 as v2
        self.assertNotEqual(v1.OPERATION,j.OPERATION);self.assertNotEqual(v2.OPERATION,j.OPERATION)
        args=create_args();g=Mock()
        with self.assertRaises(ValueError):j.post_create(g,args["quote"],request_id="")
        g.call.assert_not_called()
        j.post_create(g,args["quote"],request_id="durable");self.assertEqual(g.call.call_args.args[0],j.OPERATION)
        with self.assertRaises(ValueError):j.snapshot(dict(args["before"],baseline_token="00"))

    def test_default_flag_false_zero_rpc_and_no_implicit_participant_target(self):
        b=block(read());call=Mock()
        with self.assertRaises(ValueError):a.collect(call,"ITA",60793855,16,["GER","ITA"],b["capabilities"],{},process_identity=IDENTITY)
        call.assert_not_called()
        calls=[]
        def active(mode,op,wire):
            calls.append(wire);return b["read"]if wire.startswith("list")else b["types"]
        out=a.collect(active,"ITA",60793855,16,["GER","ITA"],b["capabilities"],b["enabled"],process_identity=IDENTITY)
        self.assertEqual(calls,["list 60793855 ITA","types 60793855 ITA"])
        self.assertEqual(a.target_state(out,"ITA","FIN")["status"],"unrequested")
    def test_nonparticipant_supplement_quote_revision_original_journal_replay(self):
        b=block(read());b["recipients"]={};b["recipient_identities"]={};original=copy.deepcopy(b)
        target=dict(recipient="FIN",cb_type_index=1,state_id=111)
        wires=a.supplement_wires("ITA","FIN",60793855)+a.quote_wires("ITA",target,60793855)
        q=attempt(b["read"],"quote_create",False)
        raws={"identity":identity("FIN"),"states":dict(ok=True,date_raw=60793855,recipient_index=28,states=[111]),"quote":q}
        journals={};ids={}
        for i,(key,op,wire)in enumerate(wires):
            rid=f"read-{i}";ids[key]=rid;journals[rid]=dict(status="received",intent=dict(request_id=rid,operation=op,payload=wire,**IDENTITY),receipt=dict(id=rid,ok=True,thread_id=7,main_thread_id=7,result=raws[key]))
        revision=a.revision_from_journals(b,"FIN",ids,journals,quote_target=target)
        self.assertEqual(b,original);self.assertEqual(a.target_state(revision,"ITA","FIN")["status"],"known_empty")
        args=a.bind(a.CREATE,target,revision,country="ITA",date_raw=60793855,own_index=16)
        post=attempt(b["read"]);self.assertTrue(a.effect(a.CREATE,args,current(read([row()],pp=8439752)),attempt=post))
        broken=copy.deepcopy(journals);broken[ids["quote"]]["intent"]["pid"]=1
        with self.assertRaises(ValueError):a.revision_from_journals(b,"FIN",ids,broken,quote_target=target)
        missing=dict(ids);missing.pop("quote")
        with self.assertRaises(ValueError):a.revision_from_journals(b,"FIN",missing,journals,quote_target=target)
        stale=copy.deepcopy(raws);stale["identity"]["date_raw"]-=1
        with self.assertRaises(ValueError):a.extend_target(b,"FIN",{k:stale[k]for k in("identity","states")})
        inbox=copy.deepcopy(raws);inbox["identity"]["private_inbox_read"]=True
        with self.assertRaises(ValueError):a.extend_target(b,"FIN",{k:inbox[k]for k in("identity","states")})
        with self.assertRaises(ValueError):a.bind(a.CANCEL,dict(recipient="FIN",handle=HANDLE),revision,country="ITA",date_raw=60793855,own_index=16)
    def test_own_history_discovery_unknown_no_repost_and_player_isolation(self):
        args=create_args();op,wire=a.payload("ITA",a.CREATE,args);rid="original-post"
        raw=attempt(args["before"])
        rec=dict(status="received",intent=dict(request_id=rid,operation=op,payload=wire,**IDENTITY),receipt=dict(id=rid,ok=True,thread_id=9,main_thread_id=9,result=raw))
        index=a.target_index_from_records([rec],"ITA")
        self.assertEqual(set(index["targets"]),{"FIN"});self.assertEqual(a.target_index_from_records([rec],"GER")["targets"],{})
        b=block(read());b["own_target_index"]=index
        self.assertTrue(a.validate_target_index(b,{rid:rec}))
        q=attempt(b["read"],"quote_create",False);b=a.with_quote(b,"ITA",q)
        a.bind(a.CREATE,dict(recipient="FIN",cb_type_index=1,state_id=111),b,country="ITA",date_raw=60793855,own_index=16)
        unknown=copy.deepcopy(rec);unknown["status"]="sent";unknown.pop("receipt")
        self.assertEqual(a.target_index_from_records([unknown],"ITA")["targets"]["FIN"][0]["outcome"],"unknown")
        unresolved=copy.deepcopy(b);unresolved["own_target_index"]=a.target_index_from_records([unknown],"ITA")
        with self.assertRaises(ValueError):a.bind(a.CREATE,dict(recipient="FIN",cb_type_index=1,state_id=111),unresolved,country="ITA",date_raw=60793855,own_index=16)
        preflight=copy.deepcopy(rec);preflight["receipt"]["result"].update(posted=False,queue_accepted=False)
        self.assertEqual(a.target_index_from_records([preflight],"ITA")["targets"],{})
        # Followup capture discovers only this player's historical public target, not participants.
        calls=[]
        def call(mode,op,wire):
            calls.append(wire)
            return b["read"]if wire.startswith("list")else b["types"]if wire.startswith("types")else identity("FIN")if wire.startswith("country_identity")else b["recipients"]["FIN"]
        captured=a.collect(call,"ITA",60793855,16,["ITA","GER"],b["capabilities"],b["enabled"],process_identity=IDENTITY,target_index=index)
        self.assertEqual(set(captured["recipients"]),{"FIN"})
        self.assertEqual(a.target_state(captured,"ITA","FIN")["status"],"known_empty")
        forged=copy.deepcopy(index);forged["country"]="GER"
        with self.assertRaises(ValueError):a.collect(Mock(),"ITA",60793855,16,[],b["capabilities"],b["enabled"],process_identity=IDENTITY,target_index=forged)

    def test_ger_ita_participants_external_swi_create_clock_domain_chain(self):
        b=block(read());b["recipients"]={};b["recipient_identities"]={};participants=["GER","ITA"];original=copy.deepcopy(b)
        public=identity("SWI");public["index"]=20
        b=a.extend_target(b,"SWI",dict(identity=public,states=dict(ok=True,date_raw=60793855,recipient_index=20,states=[3])))
        q=attempt(b["read"],"quote_create",False);q.update(recipient="SWI",recipient_index=20,state_id=3)
        b=a.with_quote(b,"ITA",q)
        args=a.bind(a.CREATE,dict(recipient="SWI",cb_type_index=1,state_id=3),b,country="ITA",date_raw=60793855,own_index=16)
        post=copy.deepcopy(q);post.update(operation="post_create",posted=True,queue_accepted=True)
        r=row();r.update(recipient_index=20,states=[3]);created=read([r],pp=8439752)
        now=dict(current(created),recipient="SWI")
        self.assertTrue(a.effect(a.CREATE,args,now,attempt=post))
        later=read([dict(r,ui_estimated_end_date_raw=60794336)],date=60793856,pp=8440000)
        self.assertTrue(a.effect(a.CREATE,args,dict(current(later),recipient="SWI"),attempt=post,after_clock=True,immediate=now))
        self.assertEqual(participants,["GER","ITA"]);self.assertEqual(original["recipients"],{})
        self.assertFalse(a.effect(a.CREATE,args,now,attempt=dict(post,posted=False,queue_accepted=False)))

    def test_existing_pp_resource_key_and_actor_scoping_contract(self):
        import native_advisor_actions as advisor
        args=create_args()
        own_resources=a.resources(a.CREATE,args)
        advisor_resources=advisor.resources(advisor.KIND,dict(role="army_chief"))
        self.assertIn(("political_power",None),own_resources)
        self.assertIn(("political_power",None),advisor_resources)
        # Shared integration must globalize only the diplomatic pair, not the PP tuple.
        def scoped(tag,resources):
            return {r if r[0]=="diplomacy.justification.pair"else(tag,*r)for r in resources}
        self.assertIn(("ITA","political_power",None),scoped("ITA",own_resources)&scoped("ITA",advisor_resources))
        self.assertFalse(scoped("ITA",own_resources)&scoped("GER",advisor_resources))
        self.assertEqual({r for r in scoped("ITA",own_resources)if r[0]=="diplomacy.justification.pair"},{r for r in scoped("FIN",own_resources)if r[0]=="diplomacy.justification.pair"})
    def test_native_turn_action_shape_strips_only_id_kind_keeps_all_guards(self):
        args=create_args();action=dict(copy.deepcopy(args),id="H4-create-1",kind=a.CREATE)
        clean=a.frozen_args(action)
        self.assertEqual(clean,args);self.assertEqual(set(clean),a.FIELDS[a.CREATE])
        self.assertEqual(a.payload("ITA",a.CREATE,clean),a.payload("ITA",a.CREATE,args))
        with self.assertRaises(ValueError):a.payload("ITA",a.CREATE,action)
        clean["before"]["snapshot"]["political_power_raw"]+=1
        self.assertEqual(action["before"],args["before"])
        a.baseline(a.CREATE,action,current(args["before"]))
        self.assertTrue(a.effect(a.CREATE,action,current(read([row()],pp=8439752)),attempt=attempt(args["before"])))
        with self.assertRaises(ValueError):a.frozen_args(action,a.CANCEL)
        with self.assertRaises(ValueError):a.frozen_args(dict(action,unexpected_guard=123))
        missing=copy.deepcopy(action);missing.pop("process_identity")
        with self.assertRaises(KeyError):a.frozen_args(missing)

if __name__=="__main__":unittest.main()
