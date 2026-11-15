import copy,json,tempfile,unittest
from pathlib import Path
import native_air_navy_actions as a


def capabilities(kind):
    d=a.domain(kind);return dict(operation=d['operation'],experimental=False,ready=True,abi_ready=True,live_validated=True,normal_command_queue=True,**{f:True for f in d['features'].values()})
def air():return {'ok':True,'country':'AUS','date_raw':100,'paused':True,'played':True,'wings':[{'handle':'0x100000045','base_handle':'0x100000041','destination_handle':'0x0','daynight':2,'intensity':0,'split_basis':80}],'mission_inventory':[{'id':1,'handle':'0x100000045','current':0,'capability_mask':5,'region':0}]}
def navy():return {'ok':True,'country':'AUS','date_raw':100,'paused':True,'played':True,'fleets':[{'handle':'0x10000003d','home_province':1,'regions':[],'task_forces':[{'handle':'0x100000033','auto_reinforce':0,'repair_mode':3,'split_repair':0,'location_province':1,'mission_type':8,'path':[]}]}]}
def parsed():return {'date':'1936.1.1.1','countries':{'AUS':{'production':{'equipments':{'equipment':[]}}}},'strategic_air':{'AUS':{'air_wing_pool':{'id':{'id':1},'air_base':{'id':1},'definition':'fighter','air_wings':{'id':{'id':1},'count':80,'experience':0,'manpower':1600,'equipment':{'equipment':{'id':{'id':99},'amount':80}}}}}}}
class ActionsTests(unittest.TestCase):
    def test_period_exact_guard_and_independent_effect(self):
        s=air();b={'capabilities':capabilities(a.PERIOD),'state':s};args=a.bind(a.PERIOD,{'wing_handle':'0x100000045','period':0},b,'AUS',100)
        self.assertEqual(a.payload('AUS',a.PERIOD,args,build=True),('native_air_operations_v5','build_daynight AUS 100 0x100000045 0x100000041 2 0'))
        after=copy.deepcopy(s);after['wings'][0]['daynight']=0;self.assertTrue(a.effect(a.PERIOD,args,after));after['wings'][0]['base_handle']='0x200000041';self.assertFalse(a.effect(a.PERIOD,args,after))
    def test_navy_policies_no_immediate_repair(self):
        for kind,target in [(a.REINFORCE,{'enabled':True}),(a.REPAIR,{'mode':2}),(a.SPLIT_REPAIR,{'enabled':True})]:
            s=navy();args=a.bind(kind,{'task_force_handle':'0x100000033',**target},{'capabilities':capabilities(kind),'state':s},'AUS',100)
            op,wire=a.payload('AUS',kind,args,build=True);self.assertEqual(op,'native_navy_operations_v6b');self.assertTrue(wire.startswith('build_'))
            field={a.REINFORCE:'auto_reinforce',a.REPAIR:'repair_mode',a.SPLIT_REPAIR:'split_repair'}[kind];after=copy.deepcopy(s);after['fleets'][0]['task_forces'][0][field]=2 if kind==a.REPAIR else 1;self.assertTrue(a.effect(kind,args,after))
    def test_unknown_navy_mode_is_lossless_read_not_a_write_enum(self):
        s=navy();task=s['fleets'][0]['task_forces'][0];task['repair_mode']=5
        b={'state':s,'capabilities':capabilities(a.REINFORCE)}
        self.assertEqual(a.state(s,'AUS',100),s)
        row=a.collections(b,'AUS',100)[0]
        self.assertEqual(row['repair_mode'],5);self.assertFalse(row['repair_mode_known']);self.assertIsNone(row['repair_mode_label'])
        args=a.bind(a.REINFORCE,{'task_force_handle':task['handle'],'enabled':True},b,'AUS',100)
        after=copy.deepcopy(s);after['fleets'][0]['task_forces'][0]['auto_reinforce']=1
        self.assertTrue(a.effect(a.REINFORCE,args,after))
        after['fleets'][0]['task_forces'][0]['repair_mode']=3
        self.assertFalse(a.effect(a.REINFORCE,args,after))
        for kind,target in [(a.REPAIR,{'mode':3}),(a.SPLIT_REPAIR,{'enabled':True})]:
            b['capabilities']=capabilities(kind)
            args=a.bind(kind,{'task_force_handle':task['handle'],**target},b,'AUS',100)
            self.assertIn(' 5 0 ',a.payload('AUS',kind,args,build=True)[1])
        task['repair_mode']=3;b['capabilities']=capabilities(a.REPAIR)
        with self.assertRaises(ValueError):
            a.bind(a.REPAIR,{'task_force_handle':task['handle'],'mode':5},b,'AUS',100)
    def test_private_evidence_not_in_query_rows(self):
        with tempfile.TemporaryDirectory()as f:
            ref=a.write_private_evidence(parsed(),'AUS',100,Path(f)/'private.json');b={'state':air(),'capabilities':capabilities(a.SPLIT),'private_evidence':ref}
            args=a.bind(a.SPLIT,{'wing_handle':'0x100000045'},b,'AUS',100)
            self.assertNotIn('stock',json.dumps(args));self.assertEqual(len(a.collections(b,'AUS',100)),1)
            self.assertTrue(a.payload('AUS',a.SPLIT,args,build=True)[1].endswith('80 half'))
            Path(ref['path']).write_text('{}')
            with self.assertRaises(ValueError):a.payload('AUS',a.SPLIT,args,build=True)
    def test_lifecycle_native_count_evidence_not_equipment_claim(self):
        s=air();args={'native_state':s,'expected_date':100,'wing_handle':'0x100000045'};after=copy.deepcopy(s);after['wings'][0]['split_basis']=40;new=copy.deepcopy(after['wings'][0]);new['handle']='0x200000045';after['wings'].append(new);after['mission_inventory'].append({'id':2,'handle':'0x200000045','current':0,'capability_mask':5,'region':0})
        self.assertTrue(a.effect(a.SPLIT,args,after));self.assertEqual(a.created_wing(args,after),'0x200000045')
        self.assertFalse(a.effect(a.SPLIT,args,after,after_clock=True));self.assertTrue(a.effect(a.SPLIT,args,after,after_clock=True,created_handle='0x200000045',verified_target=a.retention_target(a.SPLIT,args,after)))
        target=a.retention_target(a.SPLIT,args,after);after['mission_inventory'][1]['current']=1
        self.assertFalse(a.effect(a.SPLIT,args,after,after_clock=True,created_handle='0x200000045',verified_target=target))
    def test_foreign_or_stale_state_rejected(self):
        for key,value in [('country','ITA'),('date_raw',101),('played',False)]:
            s=air();s[key]=value
            with self.assertRaises(ValueError):a.state(s,'AUS',100)
if __name__=='__main__':unittest.main()
