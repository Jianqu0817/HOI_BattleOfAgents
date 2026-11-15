import copy
import json
from pathlib import Path
import unittest
import native_commander_actions as commander
from test_registered_army_execution import RegisteredGame

def fixture():
    game=RegisteredGame();game.date=100
    raw={'ok':True,'operation':commander.OPERATION,'country':'AUS','paused':True,'date_raw':100,'command_power_raw':1000000,'availability_known':True,
         'leaders':[{'leader_handle':'0x100001269','character_handle':'0x200000049','assigned_group_handle':None,'gui_enabled':True,'status_visible':False,'assignment_cost_raw':200000},
                    {'leader_handle':'0x200001269','character_handle':'0x300000049','assigned_group_handle':None,'gui_enabled':True,'status_visible':True,'assignment_cost_raw':0}],
         'groups':[{'army_handle':g['army_handle'],'leader_handle':None} for g in game.groups]}
    caps=dict(operation=commander.OPERATION,experimental=False,**{k:True for k in ('ready','abi_ready','live_validated','normal_command_queue','set_normal_army_commander','normal_gui_row_gate')})
    return {'capabilities':caps,'state':raw,'army_state':game.block()['state']}
class CommanderActionTests(unittest.TestCase):
    def test_nonzero_quote_and_complete_bindings_effect(self):
        block=fixture();args=commander.bind(commander.KIND,{'group_handle':'0x100000035','leader_handle':'0x100001269'},block,'AUS',100)
        self.assertEqual(commander.payload('AUS',commander.KIND,args,build=True),(commander.OPERATION,'build_set_commander 100 AUS 0x100000035 0x0 0x100001269 1000000 200000'))
        after=copy.deepcopy(args['before']);after['commanders']['groups'][0]['leader_handle']='0x100001269';after['commanders']['leaders'][0]['assigned_group_handle']='0x100000035';after['commanders']['command_power_raw']=800000
        self.assertTrue(commander.effect(commander.KIND,args,after))
        after['commanders']['command_power_raw']=799999;self.assertFalse(commander.effect(commander.KIND,args,after))
        after['commanders']['date_raw']+=1;after['army']['hierarchy']['date_raw']+=1;after['army']['membership']['date_raw']+=1
        self.assertTrue(commander.effect(commander.KIND,args,after,after_clock=True))
    def test_gui_gate_stale_cost_and_unrelated_group_are_not_hidden(self):
        block=fixture();block['state']['leaders'][0]['gui_enabled']=False
        with self.assertRaises(ValueError):commander.bind(commander.KIND,{'group_handle':'0x100000035','leader_handle':'0x100001269'},block,'AUS',100)
        block=fixture();args=commander.bind(commander.KIND,{'group_handle':'0x100000035','leader_handle':'0x100001269'},block,'AUS',100)
        args['expected_cost_raw']+=1
        with self.assertRaises(ValueError):commander.payload('AUS',commander.KIND,args,build=True)
    def test_actual_v19_add_remove_evidence_with_formal_metadata_only_fixture(self):
        root=Path(__file__).resolve().parents[1]/'runs/full_api_20261112/continuous_20261113/commander_v19'
        if not (root/'live_acceptance.json').is_file():self.skipTest('private Root fixture not present in this checkout')
        read=lambda file:json.loads((root/file).read_text(encoding='utf-8'))
        for phase in ('assign','remove'):
            before=read('before.json' if phase=='assign' else 'assign-after.json');before['operation']=commander.OPERATION
            block=fixture();block.update(state=before,army_state={'membership':read('members-before.json'),'hierarchy':read('hierarchy-before.json')})
            target={'group_handle':'0x67e00000035','leader_handle':'0x1bb00001269' if phase=='assign' else None}
            args=commander.bind(commander.KIND,target,block,'ITA',60793823)
            raw_after=read(phase+'-after.json');raw_after['operation']=commander.OPERATION
            after_block=dict(block,state=raw_after,army_state={'membership':read(phase+'-members.json'),'hierarchy':read(phase+'-hierarchy.json')})
            self.assertTrue(commander.effect(commander.KIND,args,commander.state(after_block,'ITA',60793823)))
if __name__=='__main__':unittest.main()
