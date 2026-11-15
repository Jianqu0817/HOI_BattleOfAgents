import copy
import unittest
import native_army_tree_actions as tree
from test_registered_army_execution import RegisteredGame

def status():return dict(operation=tree.OPERATION,experimental=False,**{k:True for k in ('ready','abi_ready','live_validated','normal_command_queue','create_army_group','assign_top_level_armies','remove_child_armies','last_child_auto_deletes_parent')})
class TreeActionTests(unittest.TestCase):
    def before(self):
        game=RegisteredGame();game.date=60762795;return {'capabilities':status(),'state':game.block()['state']}
    def test_create_whole_tree_and_exact_instance_after_clock(self):
        block=self.before();args=tree.bind(tree.CREATE,{'army_handles':['0x100000035']},block,'AUS',60762795)
        current={'membership':copy.deepcopy(args['membership']),'hierarchy':copy.deepcopy(args['hierarchy'])}
        group={'army_handle':'0x300000035','theatre_handle':'0x100000043','kind':'army_group','parent_army_group_handle':None,'child_handles':['0x100000035'],'member_handles':[]}
        current['hierarchy']['groups'].append(group);current['hierarchy']['groups'][0]['parent_army_group_handle']=group['army_handle']
        current['hierarchy']['theatres'][0]['registered_group_handles'].append(group['army_handle'])
        self.assertTrue(tree.effect(tree.CREATE,args,current))
        self.assertTrue(tree.effect(tree.CREATE,args,current,after_clock=True,created_handle=group['army_handle']))
        self.assertFalse(tree.effect(tree.CREATE,args,current,after_clock=True,created_handle='0x400000035'))
        current['membership']['units'][0]['army_handle']=None
        self.assertFalse(tree.effect(tree.CREATE,args,current))
    def test_remove_last_child_unregisters_parent_without_reassigning_divisions(self):
        block=self.before();h=block['state']['hierarchy'];parent={'army_handle':'0x300000035','theatre_handle':'0x100000043','kind':'army_group','parent_army_group_handle':None,'child_handles':['0x100000035'],'member_handles':[]}
        h['groups'][0]['parent_army_group_handle']=parent['army_handle'];h['groups'].append(parent);h['theatres'][0]['registered_group_handles'].append(parent['army_handle'])
        args=tree.bind(tree.REMOVE,{'target_group_handle':'0x300000035','army_handles':['0x100000035']},block,'AUS',60762795)
        after={'membership':copy.deepcopy(args['membership']),'hierarchy':copy.deepcopy(args['hierarchy'])}
        after['hierarchy']['groups'].pop();after['hierarchy']['groups'][0]['parent_army_group_handle']=None;after['hierarchy']['theatres'][0]['registered_group_handles'].pop()
        self.assertTrue(tree.effect(tree.REMOVE,args,after))
        self.assertEqual(tree.payload('AUS',tree.REMOVE,args,build=True)[0],tree.OPERATION)
        self.assertFalse(tree.effect(tree.REMOVE,args,{'membership':args['membership'],'hierarchy':args['hierarchy']}))
    def test_guard_change_is_rejected(self):
        block=self.before();args=tree.bind(tree.CREATE,{'army_handles':['0x100000035']},block,'AUS',60762795)
        current=copy.deepcopy({k:args[k] for k in ('membership','hierarchy')});current['hierarchy']['groups'][0]['member_handles'].pop()
        with self.assertRaises(ValueError):tree.baseline(tree.CREATE,args,current)
if __name__=='__main__':unittest.main()
