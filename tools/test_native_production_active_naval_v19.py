import copy,json,unittest
from pathlib import Path
import native_production_active_naval_v19 as a

class ActiveNaval19Tests(unittest.TestCase):
    def state(self):
        return dict(country='ITA',date_raw=60793794,paused=True,played=True,queue_count=1,political_power_raw=123,
            lines=[dict(handle='0x200000039',native_type=57,priority=0,requested_factories=1,active_factories=1,equipment_variant={'handle':'0x6a100000046'},
                manufacturer_assignment=dict(known=True,handle=None),naval_work=dict(known=True,produced_raw=2000000,unit_cost_raw=8000000,cached_speed_raw=3000000,fixed_scale=100000,reserved_manpower=0,amount=-1))])
    def test_wire_guards_include_actual_work_and_zero_reserved_crew(self):
        s=self.state();args=a.bind(a.MODEL,'0x200000039',s,'0x6a200000046')
        self.assertEqual(a.payload('ITA',a.MODEL,args,build=True),(a.OPERATION,'naval_model_build ITA 60793794 0x200000039 0 1 1 0x6a100000046 0x6a200000046 2000000 8000000 0'))
        bad=copy.deepcopy(s);bad['lines'][0]['active_factories']=0
        with self.assertRaises(ValueError):a.bind(a.MODEL,'0x200000039',bad,'0x6a200000046')
        bad=copy.deepcopy(s);bad['lines'][0]['naval_work']['produced_raw']=0
        zero=a.bind(a.REMOVE,'0x200000039',bad)
        self.assertEqual(zero['expected_produced_raw'],0)
        self.assertTrue(a.payload('ITA',a.REMOVE,zero,build=True)[1].endswith(' 0 8000000 0'))
    def test_normal_set_reports_lost_industrial_work_and_real_crew_delta(self):
        s=self.state();args=a.bind(a.MODEL,'0x200000039',s,'0x6a200000046');after=copy.deepcopy(s)
        after['lines'][0]['equipment_variant']['handle']='0x6a200000046'
        after['lines'][0]['naval_work'].update(produced_raw=0,unit_cost_raw=93150000,reserved_manpower=250)
        report=a.compare_effect(a.MODEL,args,s,after);self.assertTrue(report['verified']);self.assertEqual(report['discarded_work_raw'],2000000)
        self.assertEqual(report['reserved_manpower_after'],250);self.assertEqual(report['industrial_refund_status'],'not_inferred');self.assertIsNone(report['command_fee_raw'])
        after['political_power_raw']=124;self.assertFalse(a.compare_effect(a.MODEL,args,s,after)['verified'])
    def test_immediate_remove_after_Set_has_no_positive_work_prerequisite(self):
        s=self.state();s['lines'][0]['naval_work'].update(produced_raw=0,unit_cost_raw=93150000,reserved_manpower=250)
        s['lines'][0]['equipment_variant']['handle']='0x6a200000046'
        args=a.bind(a.REMOVE,'0x200000039',s);after=copy.deepcopy(s);after.update(lines=[],queue_count=0)
        report=a.compare_effect(a.REMOVE,args,s,after)
        self.assertTrue(report['verified']);self.assertEqual(report['discarded_work_raw'],0)
        self.assertEqual(report['released_reserved_manpower_expected'],250)
    def test_remove_reports_discarded_work_not_cash_refund(self):
        s=self.state();args=a.bind(a.REMOVE,'0x200000039',s);after=copy.deepcopy(s);after.update(lines=[],queue_count=0)
        report=a.compare_effect(a.REMOVE,args,s,after);self.assertTrue(report['verified']);self.assertEqual(report['discarded_work_raw'],2000000)
        self.assertIsNone(report['actual_manpower_pool_change'])
    def test_exact_save_work_scales_and_inventory_at_save_hour24(self):
        s=self.state();p=dict(date='1936.5.24.24',countries={'ITA':{'production':{'naval_lines':[dict(id={'id':2,'type':57},produced=20,cost=80,speed=30,active_factories=1,requested_factories=1)]}}})
        control=dict(date='1936-05-24T23:00:00',date_raw=s['date_raw'],paused=True,country_index=16,played_index=16)
        self.assertTrue(a.save_work_checks(p,s,control)['verified'])
        p['countries']['ITA']['production']['naval_lines'][0]['speed']=29.99998
        changed=a.save_work_checks(p,s,control)
        self.assertTrue(changed['verified'])
        self.assertEqual(changed['checks'][0]['cached_speed']['difference_raw'],2)
        self.assertFalse(changed['checks'][0]['cached_speed']['matches'])
        p['countries']['ITA']['production']['naval_lines'][0]['produced']=20.00001
        self.assertFalse(a.save_work_checks(p,s,control)['verified'])
        self.assertEqual(a.save_work_checks(p,s,control)['checks'][0]['guarded_state_differences']['produced'],{'save_raw':2000001,'native_raw':2000000})
        p['countries']['ITA']['production']['naval_lines'].append(dict(id={'id':3,'type':57}))
        self.assertFalse(a.save_work_checks(p,s,control)['inventory_verified'])
        control['date_raw']+=1
        with self.assertRaises(ValueError):a.save_work_checks(p,s,control)

if __name__=='__main__':unittest.main()
