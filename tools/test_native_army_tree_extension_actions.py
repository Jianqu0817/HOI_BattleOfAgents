import copy
import json
from pathlib import Path
import unittest
import native_army_tree_extension_actions as extension
from test_registered_army_execution import RegisteredGame

def capabilities():return dict(operation=extension.OPERATION,experimental=False,**{k:True for k in ('ready','abi_ready','live_validated','normal_command_queue','delete_army_group','reparent_child_armies','requires_no_parent_commanders_or_plans')})
class ExtensionTests(unittest.TestCase):
    def test_actual_reparent_delete_full_private_snapshots(self):
        root=Path(__file__).resolve().parents[1]/'runs/full_api_20261112/continuous_20261113/tree_reparent_delete'
        if not (root/'live_acceptance.json').is_file():self.skipTest('Root private fixture not present')
        read=lambda name:json.loads((root/name).read_text(encoding='utf-8'))
        cases=[(extension.REPARENT,{'target_group_handle':'0x68900000035','army_handles':['0x67e00000035']},'setup-b-after.json','members-before.json','reparent-after.json','reparent-members.json'),
               (extension.DELETE,{'group_handle':'0x68900000035'},'reparent-after.json','reparent-members.json','delete-after.json','delete-members.json')]
        for kind,target,bh,bm,ah,am in cases:
            block={'capabilities':capabilities(),'state':{'membership':read(bm),'hierarchy':read(bh)}}
            args=extension.bind(kind,target,block,'ITA',60793823)
            after=__import__('native_army_actions').state({'membership':read(am),'hierarchy':read(ah)},'ITA',60793823)
            self.assertTrue(extension.effect(kind,args,after),kind)
            self.assertEqual(extension.payload('ITA',kind,args,build=True)[0],extension.OPERATION)
            after['membership']['units'][0]['army_handle']=None;self.assertFalse(extension.effect(kind,args,after))
    def test_wrong_capability_stops_before_dispatch(self):
        with self.assertRaises(ValueError):extension.bind(extension.DELETE,{'group_handle':'0x100000035'},{'capabilities':{}},'AUS',100)
if __name__=='__main__':unittest.main()
