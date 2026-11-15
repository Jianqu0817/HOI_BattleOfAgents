import json
from pathlib import Path
import struct
import unittest
from unittest.mock import Mock
import native_justification_v2 as j
from native_justification_task_diagnostic import decode

class Tests(unittest.TestCase):
    def task(self):
        return dict(handle="0x248258ba220",vtable_rva="0x29c1d40",type=0x3407,actor_index=16,recipient_index=20,
                    cb_type_index=1,start_storage_guard_raw=919791264,end_storage_raw=919791264,start_date_raw=None,end_date_override_raw=None,
                    total_cost_raw=2000000,daily_cost_raw=100000,points_raw=0,pay_upfront=True,threat_raw=399096,states=[3])
    def test_unset_guard_is_not_capture_date(self):
        row=self.task();s=dict(date_raw=60793855,paused=True,actor_index=16,played_index=16,political_power_raw=8839752,tasks=[row])
        read=dict(ok=True,kind="native_justification_read",snapshot=s,local_created_handle=row['handle'])
        wire=j.cancellation_payload(read,"ITA","SWI")
        self.assertIn("919791264 1 3 8839752",wire)
        self.assertIsNone(row['start_date_raw'])
        g=Mock();j.post_cancel(g,read,"ITA","SWI",request_id="durable")
        self.assertEqual(g.call.call_args.args[0],j.OPERATION)
    def test_single_object_decoder_fixture_and_wrong_actor(self):
        base=0x140000000;raw=bytearray(0x90)
        struct.pack_into('<Q',raw,0,base+0x29c1d40);struct.pack_into('<i',raw,8,0x3407)
        struct.pack_into('<ii',raw,0x10,16,20)
        for off,value in ((0x18,2000000),(0x20,100000),(0x28,0),(0x38,j.DATE_UNSET),(0x50,j.DATE_UNSET),(0x88,399096)):
            struct.pack_into('<q',raw,off,value)
        result=decode(raw,base,16,20)
        self.assertTrue(result['raw_date_wrappers']['0x30']['equals_constructor_sentinel'])
        self.assertEqual(result['raw_i64_fields']['0x18'],2000000)
        with self.assertRaises(ValueError):decode(raw,base,28,20)
    def test_v2_is_explicit_not_old_default(self):
        import native_justification as old
        g=Mock();old.status(g);self.assertEqual(g.call.call_args.args[0],old.OPERATION)
        j.status(g);self.assertEqual(g.call.call_args.args[0],j.OPERATION)

if __name__=='__main__':unittest.main()
