"""Domain-only external target contracts; shared merge/replay awaits write window."""
import copy
import unittest
from unittest.mock import Mock
import native_military_access_revoke_actions as a
import test_native_military_access_revoke_actions as fixtures

class Tests(unittest.TestCase):
    def fixture(self):
        b=fixtures.Tests().fixture();pair=b['pairs'].pop('ITA')
        # FIN alone has no captured target pair; ITA stays outside participants.
        reads=dict(identity=dict(ok=True,kind='public_country_identity',requested_tag='ITA',tag='ITA',tag_known=True,
                                 index=16,date_raw=b['date_raw'],private_inbox_read=False),relation=pair)
        return b,reads
    def test_explicit_revision_bind_probe_post_effect_and_own_history(self):
        b,reads=self.fixture();original=copy.deepcopy(b)
        with self.assertRaises(ValueError):a.bind(a.KIND,{'recipient':'ITA'},b,country='FIN',date_raw=b['date_raw'],own_index=28)
        wires=a.supplement_wires('FIN','ITA',b['date_raw'])
        self.assertEqual([x[0]for x in wires],['identity','relation'])
        self.assertTrue(all('inbox'not in w for _,_,w in wires))
        revised=a.extend_target(b,'ITA',reads);self.assertEqual(b,original)
        args=a.bind(a.KIND,{'recipient':'ITA'},revised,country='FIN',date_raw=b['date_raw'],own_index=28)
        self.assertEqual(a.payload('FIN',a.KIND,args,build=True)[1].split()[0],'probe_revoke')
        raw=fixtures.Tests().attempt(args,False);self.assertTrue(a.build_ready(raw,args,country='FIN'))
        op,wire=a.payload('FIN',a.KIND,args);post=fixtures.Tests().attempt(args)
        after=copy.deepcopy(args['before']);after['snapshot']['relations']=[]
        self.assertTrue(a.effect(a.KIND,args,after,attempt=post))
        journal=dict(intent=dict(**b['process_identity'],operation=op,payload=wire,request_id='post.orig'),status='received',
                     receipt=dict(ok=True,id='post.orig',thread_id=4,main_thread_id=4,result=post))
        own=a.target_index_from_records([journal],'FIN');foreign=a.target_index_from_records([journal],'ITA')
        self.assertEqual(set(own['targets']),{'ITA'});self.assertEqual(foreign['targets'],{})
        reader=Mock(return_value=dict(ok=True,kind='native_military_access_revoke_read',snapshot=after['snapshot']))
        captured=a.collect(reader,'FIN',b['date_raw'],28,['FIN'],b['capabilities'],b['enabled'],process_identity=b['process_identity'],target_index=own)
        reader.assert_called_once_with('call',a.OPERATION,f"read_access {b['date_raw']} FIN ITA")
        self.assertTrue(a.validate_target_index(captured,{'post.orig':journal}))
        row=a.collections(captured,'FIN',b['date_raw'])[a.FLAG][0]
        self.assertEqual(row['recipient'],'ITA');self.assertFalse(row['current_direction_active']);self.assertEqual(row['current_access_status'],'known_empty')
        with self.assertRaises(ValueError):a.bind(a.KIND,{'recipient':'ITA'},captured,country='FIN',date_raw=b['date_raw'],own_index=28)
    def test_bad_supplement_and_foreign_index_do_not_extend_or_read(self):
        b,reads=self.fixture()
        for key,value in [('date_raw',1),('index',3),('tag','GER'),('private_inbox_read',True)]:
            bad=copy.deepcopy(reads);bad['identity'][key]=value
            with self.assertRaises(ValueError):a.extend_target(b,'ITA',bad)
        bad=copy.deepcopy(reads);bad['relation']['snapshot']['played_index']=16
        with self.assertRaises(ValueError):a.extend_target(b,'ITA',bad)
        foreign=a.target_index_from_records([],'ITA');reader=Mock()
        with self.assertRaises(ValueError):a.collect(reader,'FIN',b['date_raw'],28,['FIN'],b['capabilities'],b['enabled'],process_identity=b['process_identity'],target_index=foreign)
        reader.assert_not_called()
        with self.assertRaises(ValueError):a.collect(reader,'FIN',b['date_raw'],28,['FIN'],b['capabilities'],{},process_identity=b['process_identity'])
        reader.assert_not_called()
    def test_unknown_history_is_discovery_only_and_sources_are_bound(self):
        b,reads=self.fixture();revised=a.extend_target(b,'ITA',reads)
        args=a.bind(a.KIND,{'recipient':'ITA'},revised,country='FIN',date_raw=b['date_raw'],own_index=28)
        op,wire=a.payload('FIN',a.KIND,args)
        record=dict(intent=dict(**b['process_identity'],operation=op,payload=wire,request_id='unknown'),status='pending')
        index=a.target_index_from_records([record],'FIN');self.assertEqual(index['targets']['ITA'][0]['outcome'],'unknown')
        revised['own_target_index']=index
        self.assertTrue(a.validate_target_index(revised,{'unknown':record}))
        with self.assertRaisesRegex(ValueError,'no resend'):a.bind(a.KIND,{'recipient':'ITA'},revised,country='FIN',date_raw=b['date_raw'],own_index=28)
        tampered=copy.deepcopy(record);tampered['intent']['payload']=wire.replace('ITA','GER')
        with self.assertRaises(ValueError):a.validate_target_index(revised,{'unknown':tampered})

if __name__=='__main__':unittest.main()
