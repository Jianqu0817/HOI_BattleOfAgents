import copy,tempfile,unittest
from pathlib import Path
import native_plan_chain_assignment_actions as a
from native_plan_chain_assignment_v42_acceptance import run_cycle
from test_native_plan_management_actions import Game as ManagementGame

class Game(ManagementGame):
    def __init__(self,unknown=False,deleted=False):
        super().__init__('execution');self.unknown=unknown;self.deleted=deleted;self.posts=0
        self.block['capabilities']=dict(operation=a.OPERATION,experimental=False,ready=True,abi_ready=True,live_validated=True,actual_child_target_assignment_live_validated=True,all_empty_same_registration_live_validated=True,normal_command_queue=True,whole_chain_assignment=True,group_related_plans_unassignment=True,keeps_army_membership=True,requires_stopped_unparented_ordinary_single_chain=True,last_unassign_requires_independent_registration_check=True)
        self.block['state']['operation']=a.OPERATION;self.original=copy.deepcopy(self.block)
    def call(self,op,wire='',*,request_id):
        self.calls.append((op,wire));w=wire.split()
        if wire=='status':return copy.deepcopy(self.block['capabilities'])
        if wire.startswith('list '):return copy.deepcopy(self.block['state'])
        assert w[-1]==a.source_wire(self.block['state'])
        post=w[0]=='post_chain'
        if post:
            self.posts+=1;selected=set(w[10:10+int(w[9])]);g=self.block['state']['groups'][0]
            for n in g['orders']:
                if not n['is_auxiliary']:
                    old=set(n['assigned_unit_handles']);n['assigned_unit_handles']=sorted(old|selected if w[8]=='assign'else old-selected,key=lambda h:int(h,16))
            if self.unknown:raise RuntimeError('pipe closed after original Post')
            if self.deleted and self.posts==3:g.update(root_ids_98=[],root_ids_b0=[],root_ids_c8=[],orders=[])
        return dict(ok=True,operation=a.OPERATION,experimental=False,requested_target_order_id=int(w[7]),effect_scope='whole_normal_chain_assignment_not_single_node_remove',constructed_verified=True,can_execute=True,posted=post,queue_accepted=post,effect_verified=False)

class ChainAssignmentTests(unittest.TestCase):
    def test_subset_and_last_empty_roundtrip_via_real_child_targets(self):
        with tempfile.TemporaryDirectory()as f:
            g=Game();r=run_cycle(g,Path(f)/'new','AUS','0x100000035',3)
            self.assertTrue(r['accepted']);self.assertEqual(r['existing_order_ids'],dict(root_order_id=3,auxiliary_order_id=19,arrow_order_id=103,endpoint_order_id=77));self.assertEqual([p['assigned_count']for p in r['phases']],[1,2,0,2]);self.assertEqual(g.block,g.original);self.assertEqual(g.posts,4)
            wires=[w for _,w in g.calls if w.startswith('post_chain')];self.assertEqual(wires[1].split()[7],'103');self.assertEqual(wires[3].split()[7],'77')
            with self.assertRaises(ValueError):run_cycle(g,Path(f)/'new','AUS','0x100000035',3)
            self.assertEqual(g.posts,4)
    def test_unknown_post_never_retries_or_auto_restores(self):
        with tempfile.TemporaryDirectory()as f:
            g=Game(unknown=True)
            with self.assertRaisesRegex(RuntimeError,'original Post'):run_cycle(g,Path(f)/'new','AUS','0x100000035',3)
            self.assertEqual(g.posts,1)
    def test_unexpected_last_registration_change_stops_without_recreation(self):
        with tempfile.TemporaryDirectory()as f:
            g=Game(deleted=True)
            with self.assertRaisesRegex(RuntimeError,'registration differs'):run_cycle(g,Path(f)/'new','AUS','0x100000035',3)
            self.assertEqual(g.posts,3);self.assertFalse(g.block['state']['groups'][0]['orders'])
    def test_public_unassign_has_no_single_node_target_and_frozen_full_effect(self):
        g=Game();target=dict(group_handle='0x100000035',root_order_id=3,unit_handles=['0x700000033']);args=a.bind(a.UNASSIGN,target,g.block,'AUS',100)
        with self.assertRaises(ValueError):a.bind(a.UNASSIGN,dict(target,target_order_id=103),g.block,'AUS',100)
        with self.assertRaises(ValueError):a.bind(a.UNASSIGN,dict(target,unit_handles=['0x900000033']),g.block,'AUS',100)
        changed=copy.deepcopy(args['before']);changed['orders']['groups'][0]['orders'][0]['assigned_unit_handles']=[h for h in changed['orders']['groups'][0]['orders'][0]['assigned_unit_handles']if h!='0x700000033'];self.assertFalse(a.effect(a.UNASSIGN,args,changed))
        changed=copy.deepcopy(args['before']);changed['units']['units'][0]['path']=[11]
        with self.assertRaises(ValueError):a.baseline(a.UNASSIGN,args,changed)
    def test_auxiliary_target_and_mixed_selected_assignment_rejected(self):
        g=Game();target=dict(group_handle='0x100000035',root_order_id=3,unit_handles=['0x700000033']);args=a.bind(a.UNASSIGN,target,g.block,'AUS',100);op,wire=a.payload('AUS',a.UNASSIGN,args);g.call(op,wire,request_id='normal')
        with self.assertRaises(ValueError):a.bind(a.ASSIGN,dict(target,target_order_id=19),g.block,'AUS',100)
        g.block['state']['groups'][0]['orders'][0]['assigned_unit_handles'].append('0x700000033')
        with self.assertRaises(ValueError):a.bind(a.ASSIGN,dict(target,target_order_id=103),g.block,'AUS',100)
if __name__=='__main__':unittest.main()
