import copy,json,tempfile,unittest
from pathlib import Path
from native_offensive_acceptance_v37 import run_cycle
import native_offensive_plans_v37 as offensive
from test_native_offensive_plans_v37 import fixture,row
class Game:
    pid=100;creation_time=200
    def __init__(self,unknown=False):self.block,self.targets=fixture();self.original=copy.deepcopy(self.block['state']);self.calls=[];self.unknown=unknown
    def registered_army_state(self,tag,*,request_id):return copy.deepcopy(self.block['army_state'])
    def units(self,tag,*,request_id):return copy.deepcopy(self.block['units'])
    def call(self,op,payload='',*,request_id):
        self.calls.append((op,payload,request_id));self.assert_op=op;w=payload.split()
        if w[0]=='status':return copy.deepcopy(self.block['capabilities'])
        if w[0]=='list':return copy.deepcopy(self.block['state'])
        if w[0]=='targets':return copy.deepcopy(self.targets)
        post=w[0].startswith('post_')
        if w[0]=='post_offensive':
            g=self.block['state']['groups'][0];members=g['orders'][0]['assigned_unit_handles'];g['orders'][0].update(child_order_ids=[6],secondary_child_order_ids=[4]);g['orders']+=[row(4,2,aux=True,provinces=[11],aux_parents=[3],aux_targets=[5]),row(5,2,provinces=[11],assigned=members,parents=[6],source=4),row(6,1,provinces=[10],assigned=members,parents=[3],children=[5])]
            if self.unknown:raise RuntimeError('pipe closed before original post receipt')
        if w[0]=='post_delete_offensive':self.block['state']=copy.deepcopy(self.original)
        return dict(ok=True,operation=offensive.OPERATION,constructed_verified=True,can_execute=True,posted=post,queue_accepted=post,effect_verified=False)
class OffensiveAcceptanceTests(unittest.TestCase):
    def test_real_consumer_shape_creates_reads_ids_deletes_and_restores(self):
        game=Game()
        with tempfile.TemporaryDirectory()as f:
            output=Path(f)/'new';r=run_cycle(game,output,'AUS','0x100000035',3)
            self.assertTrue(r['accepted']);self.assertEqual(r['created_ids'],dict(auxiliary_order_id=4,arrow_order_id=6,endpoint_order_id=5));self.assertEqual(game.block['state'],game.original)
            self.assertEqual(sum(w.startswith('post_offensive')for _,w,_ in game.calls),1);self.assertEqual(sum(w.startswith('post_delete_offensive')for _,w,_ in game.calls),1)
            before=len(game.calls)
            with self.assertRaises(ValueError):run_cycle(game,output,'AUS','0x100000035',3)
            self.assertEqual(len(game.calls),before)
    def test_unknown_original_post_is_not_retried_or_auto_deleted(self):
        game=Game(unknown=True)
        with tempfile.TemporaryDirectory()as f:
            with self.assertRaisesRegex(RuntimeError,'pipe closed'):run_cycle(game,Path(f)/'unknown','AUS','0x100000035',3)
        self.assertEqual(sum(w.startswith('post_offensive')for _,w,_ in game.calls),1);self.assertFalse(any(w.startswith('post_delete_offensive')for _,w,_ in game.calls))
if __name__=='__main__':unittest.main()

