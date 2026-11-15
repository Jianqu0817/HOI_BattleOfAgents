import copy
import unittest
from native_army_commanders import commander_payload,set_army_commander,probe_army_commander,OPERATION,PROBE_OPERATION

def sample():return {'ok':True,'country':'ITA','date_raw':60793823,'paused':True,'availability_known':True,'command_power_raw':14200000,
    'leaders':[{'leader_handle':'0x1bb00001269','character_handle':'0x96d00000049','assigned_group_handle':None,'status_visible':False,'gui_enabled':True,'assignment_cost_raw':200000}],
    'groups':[{'army_handle':'0x67e00000035','leader_handle':None}]}
class CommanderTests(unittest.TestCase):
    def test_visibility_does_not_replace_native_can_and_quote_is_exact(self):
        self.assertEqual(commander_payload(sample(),'ITA','0x67e00000035','0x1bb00001269'),'build_set_commander 60793823 ITA 0x67e00000035 0x0 0x1bb00001269 14200000 200000')
    def test_remove_and_probe_wire(self):
        s=sample();s['groups'][0]['leader_handle']='0x1bb00001269'
        self.assertTrue(commander_payload(s,'ITA','0x67e00000035',None).endswith('0x1bb00001269 0x0 14200000 0'))
        self.assertTrue(commander_payload(sample(),'ITA','0x67e00000035','0x1bb00001269',probe=True).startswith('probe_assignment '))
    def test_foreign_unavailable_or_budget_not_silently_substituted(self):
        for field,value in [('country','GER'),('paused',False),('command_power_raw',0)]:
            s=sample();s[field]=value
            with self.assertRaises(ValueError):commander_payload(s,'ITA','0x67e00000035','0x1bb00001269')
        s=sample();s['leaders'][0]['assigned_group_handle']='0x67f00000035'
        with self.assertRaises(ValueError):commander_payload(s,'ITA','0x67e00000035','0x1bb00001269')
    def test_no_post_by_default_or_in_probe(self):
        class Game:
            def __init__(self):self.calls=[]
            def call(self,op,payload,*,request_id):self.calls.append((op,payload,request_id));return sample() if payload.startswith('list ') else {'posted':payload.startswith('post_')}
        game=Game();self.assertFalse(set_army_commander(game,'ITA','0x67e00000035','0x1bb00001269',request_id='set')['posted'])
        self.assertFalse(probe_army_commander(game,'ITA','0x67e00000035','0x1bb00001269',request_id='probe')['posted'])
        self.assertTrue(set_army_commander(game,'ITA','0x67e00000035','0x1bb00001269',request_id='post',construct_only=False)['posted'])
if __name__=='__main__':unittest.main()
