import copy,tempfile,unittest
from pathlib import Path
import native_plan_management_actions as a
from unittest.mock import patch
import native_plan_management_acceptance as acceptance
def run_cycle(*args,**kwargs):
    with patch.object(acceptance,'a',a):return acceptance.run_cycle(*args,**kwargs)
from test_native_offensive_plans_v37 import fixture,row

def block():
    b,_=fixture();b['capabilities']=dict(operation=a.OPERATION,experimental=False,ready=True,abi_ready=True,live_validated=True,execution_activation_date_readback=True,first_activation_date_retained=True,normal_command_queue=True,leaf_front_subset_assignment=True,whole_ordinary_offensive_graph_execution=True,explicit_selection_not_ui_state=True)
    b['state'].update(operation=a.OPERATION,source='own_registered_group_arrays_98_b0_c8_then_order_children_1f8_2d0',front_reference_and_range_known=True)
    for g in b['state']['groups']:
        for n in g['orders']:n['execution_activation_date_raw']=0
    return b
class Game:
    pid=100;creation_time=200
    def __init__(self,mode='assignment',unknown=False):
        self.block=block();self.calls=[];self.unknown=unknown
        if mode=='execution':
            g=self.block['state']['groups'][0];members=g['orders'][0]['assigned_unit_handles'];g['orders'][0].update(child_order_ids=[103],secondary_child_order_ids=[19]);g['orders']+=[row(19,2,aux=True,provinces=[11],aux_parents=[3],aux_targets=[77]),row(77,2,provinces=[11],parents=[103],assigned=members,source=19),row(103,1,provinces=[10],parents=[3],children=[77],assigned=members)]
        for g in self.block['state']['groups']:
            for n in g['orders']:n.setdefault('execution_activation_date_raw',0)
        self.original=copy.deepcopy(self.block)
    def registered_army_state(self,tag,*,request_id):return copy.deepcopy(self.block['army_state'])
    def units(self,tag,*,request_id):return copy.deepcopy(self.block['units'])
    def call(self,op,wire='',*,request_id):
        self.calls.append((op,wire));w=wire.split()
        if wire=='status':return self.block['capabilities']
        if wire.startswith('list '):return copy.deepcopy(self.block['state'])
        post=w[0]=='post_manage'
        if post:
            graph=self.block['state']['groups'][0]
            if w[6]=='execute':
                for n in graph['orders']:
                    if not n['is_auxiliary']:
                        n['executing']=bool(int(w[8]))
                        if n['executing']and n['execution_activation_date_raw']==a.UNSET_ACTIVATION_DATE_RAW:n['execution_activation_date_raw']=int(w[1])
            else:
                selected=set(w[10:10+int(w[9])]);old=set(graph['orders'][0]['assigned_unit_handles']);graph['orders'][0]['assigned_unit_handles']=sorted(old|selected if w[6]=='assign'else old-selected,key=lambda h:int(h,16))
            if self.unknown:raise RuntimeError('pipe closed after original Post')
        return dict(ok=True,operation=a.OPERATION,constructed_verified=True,can_execute=True,posted=post,queue_accepted=post,effect_verified=False)
class ManagementTests(unittest.TestCase):
    def test_both_real_consumer_roundtrips_preserve_full_snapshot(self):
        for mode in ('assignment','execution'):
            with self.subTest(mode=mode),tempfile.TemporaryDirectory()as f:
                g=Game(mode);r=run_cycle(g,Path(f)/'new','AUS','0x100000035',3,mode)
                self.assertTrue(r['accepted']);self.assertEqual(g.block,g.original);self.assertEqual(sum(w.startswith('post_')for _,w in g.calls),2)
                before=len(g.calls)
                with self.assertRaises(ValueError):run_cycle(g,Path(f)/'new','AUS','0x100000035',3,mode)
                self.assertEqual(len(g.calls),before)
    def test_normal_execution_activation_date_is_not_rolled_back_by_stop(self):
        with tempfile.TemporaryDirectory()as f:
            g=Game('execution')
            for n in g.block['state']['groups'][0]['orders']:
                if not n['is_auxiliary']:n['execution_activation_date_raw']=a.UNSET_ACTIVATION_DATE_RAW
            r=run_cycle(g,Path(f)/'new','AUS','0x100000035',3,'execution')
            self.assertTrue(r['normal_inverse_full_snapshot_verified']);self.assertFalse(r['original_full_snapshot_restored'])
            self.assertTrue(all(n['execution_activation_date_raw']==100 for n in g.block['state']['groups'][0]['orders']if not n['is_auxiliary']))
    def test_unknown_original_post_never_retries_or_inverse_cleans(self):
        with tempfile.TemporaryDirectory()as f:
            g=Game(unknown=True)
            with self.assertRaisesRegex(RuntimeError,'original Post'):run_cycle(g,Path(f)/'new','AUS','0x100000035',3,'assignment')
            self.assertEqual(sum(w.startswith('post_')for _,w in g.calls),1)
    def test_selection_full_source_and_qualification_guards(self):
        b=block();target=dict(group_handle='0x100000035',root_order_id=3,unit_handles=['0x700000033'],assigned=False)
        args=a.bind(a.ASSIGN,target,b,'AUS',100);op,wire=a.payload('AUS',a.ASSIGN,args,build=True);self.assertEqual(op,a.OPERATION);self.assertIn(' unassign 3 0 1 0x700000033 {',wire)
        changed=a.state(b,'AUS');changed['units']['units'][0]['path']=[99]
        with self.assertRaises(ValueError):a.baseline(a.ASSIGN,args,changed)
        for selected in ([],['0x700000033','0x700000033'],['0x900000033']):
            with self.assertRaises(ValueError):a.bind(a.ASSIGN,dict(target,unit_handles=selected),b,'AUS',100)
        b['army_state']['hierarchy']['groups'][0]['parent_army_group_handle']='0xe00000035'
        with self.assertRaises(ValueError):a.bind(a.ASSIGN,target,b,'AUS',100)
    def test_source_wire_is_key_order_independent_and_never_truncated(self):
        b=block();raw=b['state'];reverse={k:raw[k]for k in reversed(raw)};reverse['groups']=[{k:g[k]for k in reversed(g)}for g in raw['groups']]
        self.assertEqual(a.source_wire(raw),a.source_wire(reverse))
        b['state']['groups'][0]['orders'][0]['source_province_ids']=list(range(20000))
        with self.assertRaisesRegex(ValueError,'packet'):a.bind(a.ASSIGN,dict(group_handle='0x100000035',root_order_id=3,unit_handles=['0x700000033'],assigned=False),b,'AUS',100)
class FormalManagementTests(unittest.TestCase):
    def advance(self,current,date):
        current=copy.deepcopy(current);current['orders']['date_raw']=date
        for key in ('membership','hierarchy'):current['army'][key]['date_raw']=date
        current['units']['units'][0]['path']=[11]
        return current
    def test_formal_ready_frozen_collections_and_structural_targets(self):
        b=block();self.assertTrue(a.ready(b['capabilities']))
        bad=copy.deepcopy(b['capabilities']);bad['experimental']=True;self.assertFalse(a.ready(bad))
        rows=a.collections(b,'AUS',100);self.assertEqual(len(rows['native_army_plan_management_targets']),1)
        target=rows['native_army_plan_management_targets'][0]
        self.assertEqual(target['execution_enabled_choices'],[True]);self.assertTrue(target['assignment_candidates'][0]['currently_assigned']);self.assertEqual(target['normal_qualification'],'native_constructor_and_can_required')
        self.assertEqual(a.resources(a.EXECUTE,{}),[('army.organization',None),('army.plan',None)])
        game=Game('execution');current=a.state(game.block,'AUS');r=a.targets(current)[0]
        self.assertEqual(r['assignment_candidates'],[]);self.assertEqual(r['executable_order_ids'],[3,103,77])
        malformed=copy.deepcopy(b);malformed['state']['groups'][0]['orders'][0]['execution_activation_date_raw']=None
        with self.assertRaises(ValueError):a.collections(malformed,'AUS',100)
    def test_clock_keeps_first_activation_epoch_and_existing_instances(self):
        g=Game('execution')
        for n in g.block['state']['groups'][0]['orders']:
            if not n['is_auxiliary']:n['execution_activation_date_raw']=a.UNSET_ACTIVATION_DATE_RAW
        args=a.bind(a.EXECUTE,dict(group_handle='0x100000035',root_order_id=3,enabled=True),g.block,'AUS',100)
        op,wire=a.payload('AUS',a.EXECUTE,args);g.call(op,wire,request_id='fake.post')
        current=a.state(g.block,'AUS');self.assertTrue(a.effect(a.EXECUTE,args,current))
        later=self.advance(current,101);self.assertTrue(a.effect(a.EXECUTE,args,later,after_clock=True))
        expected=a.retention_target(a.EXECUTE,args);self.assertEqual({n['execution_activation_date_raw']for n in expected['orders']if not n['is_auxiliary']},{100})
        bad=copy.deepcopy(later);bad['orders']['groups'][0]['orders'][0]['execution_activation_date_raw']=101;self.assertFalse(a.effect(a.EXECUTE,args,bad,after_clock=True))
        bad=copy.deepcopy(later);bad['orders']['groups'][0]['orders'][1]['order_id']=999;self.assertFalse(a.effect(a.EXECUTE,args,bad,after_clock=True))
        raw_army=copy.deepcopy(g.block['army_state'])
        raw_army['membership']['snapshot']['date_raw']=101;raw_army['hierarchy']['date_raw']=101
        stop_block=dict(g.block,state=later['orders'],army_state=raw_army,units=later['units'])
        stop=a.bind(a.EXECUTE,dict(group_handle='0x100000035',root_order_id=3,enabled=False),stop_block,'AUS',101)
        stopped=copy.deepcopy(later)
        for n in stopped['orders']['groups'][0]['orders']:
            if not n['is_auxiliary']:n['executing']=False
        final=self.advance(stopped,102);self.assertTrue(a.effect(a.EXECUTE,stop,final,after_clock=True))
        final['orders']['groups'][0]['orders'][0]['execution_activation_date_raw']=a.UNSET_ACTIVATION_DATE_RAW;self.assertFalse(a.effect(a.EXECUTE,stop,final,after_clock=True))
    def test_assignment_clock_retains_exact_subset_not_unit_path(self):
        b=block();args=a.bind(a.ASSIGN,dict(group_handle='0x100000035',root_order_id=3,unit_handles=['0x700000033'],assigned=False),b,'AUS',100)
        current=copy.deepcopy(args['before']);current['orders']['groups'][0]['orders'][0]['assigned_unit_handles'].remove('0x700000033')
        later=self.advance(current,101);self.assertTrue(a.effect(a.ASSIGN,args,later,after_clock=True))
        later['orders']['groups'][0]['orders'][0]['assigned_unit_handles']=[];self.assertFalse(a.effect(a.ASSIGN,args,later,after_clock=True))
    def test_receipt_is_formal_queue_ack_not_effect(self):
        receipt=dict(ok=True,operation=a.OPERATION,experimental=False,constructed_verified=True,normal_gui_selection_verified=True,can_execute=True,posted=False,effect_verified=False)
        self.assertTrue(a.build_ready(receipt,a.ASSIGN));receipt.update(posted=True,queue_accepted=True);self.assertTrue(a.receipt_ready(receipt,a.EXECUTE,posted=True))
        receipt['normal_gui_selection_verified']=False;self.assertFalse(a.receipt_ready(receipt,a.EXECUTE,posted=True))

if __name__=='__main__':unittest.main()
