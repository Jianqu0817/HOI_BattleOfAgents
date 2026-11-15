import copy
import unittest
from native_army_tree import create_army_group,create_group_payload,OPERATION

def sample():
    return {'ok':True,'kind':'own_registered_army_hierarchy','country':'ITA','date_raw':60793818,'paused':True,
            'complete_for_country_registered_groups':True,'unit_count':2,
            'theatres':[{'theatre_handle':'0x100000043','registered_group_handles':['0xb00000035']}],
            'groups':[{'army_handle':'0xb00000035','theatre_handle':'0x100000043','kind':'army','parent_army_group_handle':None,
                       'child_handles':[],'member_handles':['0x700000033','0x800001269']}]}
class TreeTests(unittest.TestCase):
    def test_exact_source_and_mixed_typed_members(self):
        self.assertEqual(create_group_payload(sample(),'ITA',['0xb00000035']),
            'build_create_army_group 60793818 ITA 2 1 0x100000043 1 0xb00000035 2 0x700000033 0x800001269')
    def test_child_group_unknown_and_foreign_scope_rejected(self):
        for field,value in [('kind','army_group'),('parent_army_group_handle','0xc00000035'),('child_handles',['0xd00000035'])]:
            s=sample();s['groups'][0][field]=value
            with self.assertRaises(ValueError):create_group_payload(s,'ITA',['0xb00000035'])
        with self.assertRaises(ValueError):create_group_payload(sample(),'GER',['0xb00000035'])
        with self.assertRaises(ValueError):create_group_payload(sample(),'ITA',['0xd00000035'])
    def test_explicit_post_and_old_id_suffixes(self):
        class Game:
            def __init__(self):self.calls=[]
            def call(self,op,payload,*,request_id):
                self.calls.append((op,payload,request_id));return sample() if payload.startswith('list ') else {'posted':payload.startswith('post_')}
        game=Game();self.assertFalse(create_army_group(game,'ITA',['0xb00000035'],request_id='group')['posted'])
        self.assertTrue(create_army_group(game,'ITA',['0xb00000035'],request_id='group.post',construct_only=False)['posted'])
        self.assertEqual([c[0] for c in game.calls],[OPERATION]*4)
    def test_empty_ordinary_army_is_not_silently_dropped(self):
        s=sample();s['groups'][0]['member_handles']=[]
        self.assertTrue(create_group_payload(s,'ITA',['0xb00000035']).endswith('0xb00000035 0'))
    def test_delete_group_keeps_complete_child_membership_guards(self):
        from native_army_tree import delete_group_payload
        s=sample();s['groups'][0]['parent_army_group_handle']='0xc00000035'
        s['groups'].append({'army_handle':'0xc00000035','theatre_handle':'0x100000043','kind':'army_group','parent_army_group_handle':None,'child_handles':['0xb00000035'],'member_handles':[]})
        s['theatres'][0]['registered_group_handles'].append('0xc00000035')
        self.assertEqual(delete_group_payload(s,'ITA','0xc00000035'),'build_delete_army_group 60793818 ITA 2 2 0xc00000035 1 0xb00000035 2 0x700000033 0x800001269')
        with self.assertRaises(ValueError):delete_group_payload(s,'ITA','0xb00000035')
if __name__=='__main__':unittest.main()
