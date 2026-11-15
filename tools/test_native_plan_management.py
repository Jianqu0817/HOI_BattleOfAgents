import copy,tempfile,unittest
from pathlib import Path
import native_plan_management as a
from native_plan_management_acceptance import run_cycle
from test_native_offensive_plans_v37 import fixture,row

def block():
    b,_=fixture();b['capabilities']=dict(operation=a.OPERATION,experimental=True,normal_command_queue=True,leaf_front_subset_assignment=True,whole_ordinary_offensive_graph_execution=True,explicit_selection_not_ui_state=True)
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
if __name__=='__main__':unittest.main()
