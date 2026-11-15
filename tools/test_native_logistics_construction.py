import unittest
from native_logistics_construction import ProvinceQuote, quote_province, province_readback, RailwayQuote, quote_railway, railway_readback, NativeLogisticsConstruction, NativeLogisticsRailway, quote_railway_cancel, railway_mixed_readback

class LogisticsConstructionTest(unittest.TestCase):
    def test_province_complete_target_aggregate(self):
        def snapshot(n):
            return dict(ok=True,targets_complete=True,snapshot=dict(country='GER',date_raw=60793971,played=True,paused=True,queue_count=2,lines=[dict(handle='0x10000003b',kind='building_construction',amount_raw=n,reference=dict(location_kind='province',location_id=374,building_type_id=12790,slot_id=0)),dict(handle='0x20000003b',kind='ship_refit')]))
        q=quote_province(snapshot(2),374,12790)
        self.assertEqual(q.payload(), 'construction_enqueue_province_build GER 60793971 2 2 374 12790 1')
        self.assertTrue(province_readback(q,snapshot(3))['queued_level_observed'])
        self.assertFalse(province_readback(q,snapshot(2))['queued_level_observed'])
        raw=snapshot(2);raw['targets_complete']=False
        with self.assertRaises(ValueError):quote_province(raw,374,12790)

    def test_railway_quote_and_independent_targets(self):
        raw=dict(ok=True,paused=True,source='native_CRailwayManager_existing_symmetric_edge',country='GER',date_raw=60793971,queue_count=2,target_aggregate=0,province_a=375,province_b=6521,level=2,target_level=3)
        q=quote_railway(raw)
        self.assertEqual(q.payload(post=True),'railway_post GER 60793971 2 0 375 6521 2 3')
        after=dict(ok=True,country='GER',date_raw=60793971,paused=True,railway_targets_complete=True,railways=[dict(handle='0x10000003b',from_level=2,to_level=3,path=[6521,375])])
        self.assertTrue(railway_readback(q,after)['queued_upgrade_observed'])
        after['railways'][0]['path']=[375,999]
        self.assertFalse(railway_readback(q,after)['queued_upgrade_observed'])
        raw['source']='static_geometry'
        with self.assertRaises(ValueError):quote_railway(raw)

    def test_mode0_exact_prepend_not_arbitrary_reorder(self):
        q=RailwayQuote('GER',60793971,2,0,375,6521,2,3)
        rail=dict(ok=True,country='GER',date_raw=q.date_raw,paused=True,railway_targets_complete=True,
                  railways=[dict(handle='0x445100001269',from_level=2,to_level=3,path=[375,6521])])
        def mixed(lines):
            return dict(ok=True,targets_complete=True,snapshot=dict(country='GER',date_raw=q.date_raw,paused=True,played=True,queue_count=len(lines),lines=lines))
        old=[dict(handle='0x10000003b',kind='building_construction',priority=0,amount_raw=2),
             dict(handle='0x20000003b',kind='building_construction',priority=1,amount_raw=1)]
        front=dict(handle='0x445100001269',kind='railway_construction',priority=0,amount_raw=None)
        new=[front,dict(old[0],priority=1),dict(old[1],priority=2)]
        self.assertTrue(railway_mixed_readback(q,mixed(old),mixed(new),rail)['normal_mode0_prepend_verified'])
        bad=[front,dict(old[1],priority=1),dict(old[0],priority=2)]
        self.assertFalse(railway_mixed_readback(q,mixed(old),mixed(bad),rail)['normal_mode0_prepend_verified'])
        bad=[front,dict(old[0],priority=1,amount_raw=9),dict(old[1],priority=2)]
        self.assertFalse(railway_mixed_readback(q,mixed(old),mixed(bad),rail)['normal_mode0_prepend_verified'])

    def test_normal_railway_cancel_quote(self):
        raw=dict(ok=True,paused=True,railway_targets_complete=True,country='GER',date_raw=60793971,queue_count=3,
                 railways=[dict(handle='0x12340000003b',from_level=2,to_level=3,path=[375,6521])])
        q=quote_railway_cancel(raw,'0x12340000003b')
        self.assertEqual(q.payload(post=True),'railway_cancel_post GER 60793971 3 0x12340000003b 2 3 375 6521')
        raw['railways'][0]['to_level']=4
        with self.assertRaises(ValueError):quote_railway_cancel(raw,'0x12340000003b')
        with self.assertRaises(ValueError):RailwayQuote('GER',10,3,3,375,6521,2,3).payload()

    def test_wrappers_explicit_durable_ids(self):
        class Fake:
            def call(self,op,payload,*,request_id):return op,payload,request_id
        p=NativeLogisticsConstruction(Fake());r=NativeLogisticsRailway(Fake())
        self.assertEqual(p.build(ProvinceQuote('GER',10,0,374,12790,0),request_id='port_build_1')[2],'port_build_1')
        self.assertEqual(r.quote('GER',375,6521,request_id='rail_quote_1')[1],'railway_quote GER 375 6521')
        with self.assertRaises(ValueError):r.targets('GER',request_id='')
        with self.assertRaises(ValueError):RailwayQuote('GER',10,0,0,375,6521,0,1).payload()
        with self.assertRaises(ValueError):ProvinceQuote('GER',10,True,374,12790,0).payload()

if __name__=='__main__':unittest.main()
