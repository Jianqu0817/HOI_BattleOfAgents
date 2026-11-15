import copy
import unittest
from unittest.mock import Mock
import native_justification as j

class Tests(unittest.TestCase):
    def fixture(self):
        b=dict(date_raw=123,actor_index=16,played_index=16,paused=True,political_power_raw=8000000,tasks=[],goals=[],task_inventory_complete=True,goal_inventory_complete=True)
        quote=dict(ok=True,kind='native_justification_attempt',operation='quote_create',actor='ITA',recipient='FIN',cb_type_index=1,state_id=111,constructed_verified=True,normal_ui_available=True,can_execute=True,cost_raw=3500000,cost_semantics='normal_engine_dynamic_create_quote',before=b)
        return b,quote
    def test_typed_creation_quote_and_explicit_post(self):
        b,q=self.fixture();g=Mock()
        j.post_create(g,q,request_id='durable')
        g.call.assert_called_once_with(j.OPERATION,'post_create 123 ITA FIN 1 111 8000000 3500000',request_id='durable')
        for value in ('',None):
            with self.assertRaises(ValueError):j.post_create(g,q,request_id=value)
        q['before']['political_power_raw']=4000000000
        self.assertIn('4000000000',j.creation_payload(q,post=True))
        q['can_execute']=False
        with self.assertRaises(ValueError):j.post_create(g,q,request_id='x')
    def test_new_exact_instance_cost_and_cancel(self):
        b,q=self.fixture();before=dict(ok=True,kind='native_justification_read',snapshot=b,local_created_handle=None)
        row=dict(handle='0x123',vtable_rva=j.TASK_VTABLE,type=j.TASK_TYPE,actor_index=16,recipient_index=28,cb_type_index=1,start_date_raw=123,states=[111],remaining_raw=12500000,rate_raw=100000)
        a=dict(b,tasks=[row],political_power_raw=4500000);after=dict(before,snapshot=a,local_created_handle='0x123')
        post=dict(q,operation='post_create',posted=True,queue_accepted=True)
        self.assertTrue(j.verify_create_effect(before,after,post,recipient_index=28)['effect_verified'])
        self.assertFalse(j.verify_create_effect(before,after,post,recipient_index=29)['effect_verified'])
        self.assertEqual(j.cancellation_payload(after,'ITA','FIN'),'probe_cancel 123 ITA FIN 0x123 123 1 111 4500000')
        cancelled=dict(after,snapshot=dict(a,tasks=[]),local_created_handle='0x123')
        receipt=dict(post,operation='post_cancel',before=a,cost_raw=None)
        self.assertTrue(j.verify_cancel_effect(after,cancelled,receipt)['effect_verified'])
        self.assertFalse(j.verify_cancel_effect(after,after,receipt)['effect_verified'])
        wrong=copy.deepcopy(after);wrong['local_created_handle']=None
        with self.assertRaises(ValueError):j.cancellation_payload(wrong,'ITA','FIN',post=True)
    def test_old_tasks_goals_stale_and_queue_unknown(self):
        b,q=self.fixture();old=dict(handle='0x9',type=4,vtable_rva='0x123');b['tasks']=[old]
        row=dict(handle='0x123',vtable_rva=j.TASK_VTABLE,type=j.TASK_TYPE,actor_index=16,recipient_index=28,cb_type_index=1,start_date_raw=123,states=[111])
        before=dict(snapshot=b);after=dict(snapshot=dict(b,tasks=[row],political_power_raw=4500000),local_created_handle='0x123')
        post=dict(q,operation='post_create',posted=True,queue_accepted=True)
        self.assertFalse(j.verify_create_effect(before,after,post,recipient_index=28)['effect_verified'])
        after['snapshot']['tasks'].insert(0,old);post['queue_accepted']=False
        self.assertFalse(j.verify_create_effect(before,after,post,recipient_index=28)['effect_verified'])
        post['queue_accepted']=True;after['snapshot']['date_raw']=124
        self.assertFalse(j.verify_create_effect(before,after,post,recipient_index=28)['effect_verified'])
        after['snapshot']['date_raw']=123;after['snapshot']['goals']=[{'handle':'old-goal-changed'}]
        self.assertFalse(j.verify_create_effect(before,after,post,recipient_index=28)['effect_verified'])

if __name__=='__main__':unittest.main()
