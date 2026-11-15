import unittest
from native_navy_operations import prepare, OPERATION_V3

class NavyOperationsTests(unittest.TestCase):
    def setUp(self):self.fleet={"handle":"0x30000003f","home_province":1,"task_forces":[{"handle":"0x50000003d","auto_reinforce":0},{"handle":"0x60000003d","auto_reinforce":1}]}
    def test_home_freezes_all_members(self):
        p=prepare("ITA",123,self.fleet,"home",2,post=True)
        self.assertEqual(p["payload"],"post_home ITA 123 0x30000003f 0x50000003d,0x60000003d 1 2")
        self.assertEqual(p["affected"]["task_force_handles"],["0x50000003d","0x60000003d"])
    def test_reinforcement_scope_one(self):
        p=prepare("ITA",123,self.fleet,"reinforce",1,task_handle="0x50000003d")
        self.assertEqual(p["payload"],"build_reinforce ITA 123 0x30000003f 0x50000003d,0x60000003d 0x50000003d 0 1")
        self.assertEqual(p["affected"]["task_force_handles"],["0x50000003d"])
    def test_move_freezes_path_and_location(self):
        self.fleet["task_forces"][0].update(location_province=1, mission_type=0, path=[2,3])
        p=prepare("ITA",123,self.fleet,"move",4,task_handle="0x50000003d")
        self.assertEqual(p["payload"],"build_move ITA 123 0x30000003f 0x50000003d 1 0 2,3 4 0")
        self.assertEqual(p["affected"]["expected_path"],[2,3])
    def test_repair_rule_version_and_exact_state(self):
        self.fleet["task_forces"][0].update(repair_mode=2,split_repair=0)
        with self.assertRaises(ValueError):prepare("ITA",123,self.fleet,"repair_mode",3,task_handle="0x50000003d")
        p=prepare("ITA",123,self.fleet,"repair_mode",3,task_handle="0x50000003d",operation=OPERATION_V3)
        self.assertEqual(p["payload"],"build_repair_mode ITA 123 0x30000003f 0x50000003d 2 0 3 normal")
        self.assertFalse(p["affected"]["immediate_repair_requested"])
    def test_raw_source_is_guard_not_target_enum(self):
        from native_navy_operations import OPERATION_V6B
        self.fleet['task_forces'][0].update(repair_mode=5,split_repair=0)
        for action,target in [('repair_mode',3),('split_repair',1)]:
            p=prepare('ITA',123,self.fleet,action,target,task_handle='0x50000003d',operation=OPERATION_V6B)
            self.assertEqual(p['operation'],OPERATION_V6B)
            self.assertIn(' 5 0 '+str(target)+' normal',p['payload'])
        with self.assertRaises(ValueError):
            prepare('ITA',123,self.fleet,'repair_mode',5,task_handle='0x50000003d',operation=OPERATION_V6B)
    def test_duplicate_or_unowned(self):
        with self.assertRaises(ValueError):prepare("ITA",123,self.fleet,"reinforce",1,task_handle="0x70000003d")
        self.fleet["task_forces"].append(self.fleet["task_forces"][0])
        with self.assertRaises(ValueError):prepare("ITA",123,self.fleet,"home",2)

if __name__=="__main__":unittest.main()
