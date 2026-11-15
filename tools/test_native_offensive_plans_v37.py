import copy,unittest
import native_offensive_plans_v37 as offensive
from test_registered_army_execution import RegisteredGame

def row(ident,kind,*,aux=False,provinces=None,assigned=None,parents=None,children=None,secondary=None,source=0,aux_parents=None,aux_targets=None,front='0x0',section=0):
    return dict(order_id=ident,executing=False,order_type_raw=kind,special=False,is_auxiliary=aux,mode_flags=[0,0],auxiliary_source_id=source,source_province_ids=provinces or[],parent_order_ids=parents or[],child_order_ids=children or[],secondary_child_order_ids=secondary or[],auxiliary_parent_ids=aux_parents or[],auxiliary_target_ids=aux_targets or[],front_handle=front,section_id=section,range_from=0,range_to=100000,assigned_unit_handles=assigned or[])
def fixture():
    game=RegisteredGame();game.date=100;army=game.block()['state'];groups=army['hierarchy']['groups'];members=groups[0]['member_handles'];source=row(3,2,assigned=members,front='0x100000042',section=1)
    orders=dict(ok=True,operation=offensive.OPERATION,country='AUS',date_raw=100,paused=True,groups=[dict(army_handle=g['army_handle'],root_ids_98=[3]if i==0 else[],root_ids_b0=[],root_ids_c8=[],orders=[source]if i==0 else[])for i,g in enumerate(groups)])
    caps=dict(operation=offensive.OPERATION,experimental=True,**dict.fromkeys(('normal_command_queue','ordinary_offensive_create_delete','one_adjacent_land_target','normal_geometry_segment_gate','own_gameplay_source_graph','display_geometry_cache_excluded'),True))
    block=dict(capabilities=caps,state=orders,army_state=army,units=dict(ok=True,country='AUS',units=[dict(unit_id=u['unit_id'],handle=u['unit_handle'],province=10,path=[])for u in game.members]))
    targets=dict(ok=True,operation=offensive.OPERATION,country='AUS',date_raw=100,army_handle=groups[0]['army_handle'],parent_order_id=3,targets=[dict(province_ids=[11],normal_segment_count=1)])
    return block,targets
class OffensiveTests(unittest.TestCase):
    def test_full_source_graph_create_and_same_auxiliary_delete(self):
        block,targets=fixture();target=dict(group_handle='0x100000035',parent_order_id=3,province_ids=[11]);args=offensive.bind(offensive.CREATE,target,block,'AUS',100,targets=targets)
        op,wire=offensive.payload('AUS',offensive.CREATE,args,build=True);self.assertEqual(op,offensive.OPERATION);self.assertTrue(wire.endswith('2 0x700000033 0x800001269 1 11'),wire)
        after=copy.deepcopy(args['before']);graph=after['orders']['groups'][0];members=graph['orders'][0]['assigned_unit_handles'];graph['orders'][0].update(child_order_ids=[6],secondary_child_order_ids=[4]);graph['orders']+=[row(4,2,aux=True,provinces=[11],aux_parents=[3],aux_targets=[5]),row(5,2,provinces=[11],assigned=members,parents=[6],source=4),row(6,1,provinces=[10,11],assigned=members,parents=[3],children=[5])]
        self.assertEqual(offensive.created_graph(args,after),dict(auxiliary_order_id=4,arrow_order_id=6,endpoint_order_id=5));self.assertTrue(offensive.effect(offensive.CREATE,args,after))
        after_block=dict(block,state=after['orders']);deletion=offensive.bind(offensive.DELETE,dict(group_handle='0x100000035',parent_order_id=3,auxiliary_order_id=4),after_block,'AUS',100)
        self.assertTrue(offensive.payload('AUS',offensive.DELETE,deletion,build=True)[1].endswith('1 11 4 6 5'));self.assertTrue(offensive.effect(offensive.DELETE,deletion,args['before']))
        bad=copy.deepcopy(after);bad['orders']['groups'][0]['orders'][0]['range_from']=25000;self.assertFalse(offensive.effect(offensive.CREATE,args,bad))
        bad=copy.deepcopy(after);bad['orders']['groups'][0]['orders'][2]['assigned_unit_handles']=[];self.assertIsNone(offensive.created_graph(args,bad))
    def test_no_unqualified_target_or_parented_or_old_graph_overwrite(self):
        block,targets=fixture();target=dict(group_handle='0x100000035',parent_order_id=3,province_ids=[11]);targets['date_raw']+=1
        with self.assertRaises(ValueError):offensive.bind(offensive.CREATE,target,block,'AUS',100,targets=targets)
        block,targets=fixture();block['army_state']['hierarchy']['groups'][0]['parent_army_group_handle']='0xe00000035'
        with self.assertRaises(ValueError):offensive.bind(offensive.CREATE,target,block,'AUS',100,targets=targets)
        block,targets=fixture();block['state']['groups'][0]['orders'][0]['child_order_ids']=[99]
        with self.assertRaises(ValueError):offensive.bind(offensive.CREATE,target,block,'AUS',100,targets=targets)
if __name__=='__main__':unittest.main()
