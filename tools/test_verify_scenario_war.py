"""Director preset war is independently journaled and never an AI sealed order."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

from verify_campaign import Audit
from verify_native_campaign import audit_scenario_war, audit_observed_show_events
from show_context import with_show_events
from show_context import native_date_hours


class ScenarioWarAuditTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.root=Path(self.temp.name)
        self.phase_dir=self.root/'scenario_war'
        self.identity={'pid':42,'creation_time':123456}
        self.spec={'actor':'GER','target':'POL','date':'1939.9.1.12'}
        self.date=60791483;self.prefix='scene-war-test'
        self.assertEqual(native_date_hours(self.spec['date']), self.date)
        self.tags=['GER','ITA']

    def tearDown(self):self.temp.cleanup()

    def write(self,path,value):
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(json.dumps(value),encoding='utf-8')

    def fixture(self,already=False):
        raw=self.date;rid=self.prefix
        before={'ok':True,'actor':'GER','actor_index':1,'recipient_index':3,'played_index':1,
                'paused':True,'date_raw':raw,'at_war':already,'shared_war_relation_count':int(already),'goals':[]}
        goal={'handle':'0x123','actor_index':1,'recipient_index':3,'available':True}
        goals=dict(before,goals=[goal])
        build={'ok':True,'actor':'GER','recipient':'POL','goal_handle':'0x123','constructed_verified':True,
               'can_execute':True,'posted':False,'queue_accepted':False,'before':before}
        post=dict(build,posted=True,queue_accepted=True)
        after=dict(before,at_war=True,shared_war_relation_count=1)
        phase={**self.identity,'spec':self.spec,'date_raw':raw,'source':'user_authorized_director_preset',
               'status':'completed','request_prefix':rid,'before':before,'after':after,'posted_by_preset':not already,
               'public_notice':{'actor':'GER','target':'POL','date_raw':raw,'at_war':True,
                                'source':'already_at_war' if already else 'user_authorized_director_preset'}}
        if not already:phase.update(goal_handle='0x123',build=build,post=post)
        records={}
        def journal(suffix,op,payload,result):
            key=rid+suffix
            records[key]={'intent':{**self.identity,'request_id':key,'operation':op,'payload':payload},
                          'status':'received','receipt':{'id':key,'ok':True,'thread_id':7,'main_thread_id':7,'result':result}}
        for tag,index in (('GER',1),('ITA',2)):
            journal('.initial.'+tag,'native_control_v1','status '+tag,{'ok':True,'state':{
                'tag':tag,'country_index':index,'played_index':1,'paused':True,'date_raw':raw}})
        journal('.before','native_diplomacy_v2','read GER POL',before)
        if not already:
            journal('.goals','native_diplomacy_v2','goals GER',goals)
            journal('.build','native_diplomacy_v2','build_declare GER POL 0x123',build)
            journal('.post','native_diplomacy_v2','post_declare GER POL 0x123',post)
        journal('.after1','native_diplomacy_v2','read GER POL',after)
        save=self.root/'normal.hoi4';save.write_text('HOI4txt\ndate="1939.9.1.12"\n',encoding='ascii')
        checkpoint={**self.identity,'expected_date':'1939.9.1.12','file_verified':True,'path':str(save),
                    'bytes':save.stat().st_size,'receipt':{'ok':True},'basename':'normal','request_id':'save-war'}
        captured={'manifest':{'date_raw':raw,'restored_country':'GER'},'world':{'public_wars':[{'first':'GER','second':'POL'}]},
                  'snapshots':{tag:{'date':'1939.9.1.12','military':{'source':{'path':str(save)}}}for tag in self.tags}}
        root_journals={'save-war':{'intent':{**self.identity,'request_id':'save-war','operation':'native_control_v1','payload':'save normal'},
                                 'receipt':{'id':'save-war','ok':True,'thread_id':7,'main_thread_id':7,'result':{'ok':True}}}}
        return phase,records,checkpoint,captured,root_journals

    def run_audit(self,data):
        phase,records,checkpoint,captured,journals=data
        self.write(self.phase_dir/'phase.json',phase)
        for p in (self.phase_dir/'native_requests').glob('*.json'):p.unlink()
        for key,row in records.items():self.write(self.phase_dir/'native_requests'/(key+'.json'),row)
        self.write(self.phase_dir/'checkpoint'/'checkpoint.json',checkpoint)
        audit=Audit(self.root)
        count,notice=audit_scenario_war(audit,self.phase_dir,self.spec,self.identity,self.date,self.tags,captured,'six',root_journals=journals)
        return audit,count,notice

    def test_legal_preset_has_exactly_one_post_independent_effect_and_checkpoint(self):
        audit,count,notice=self.run_audit(self.fixture())
        self.assertEqual([r for r in audit.checks if r['status']!='passed'],[])
        self.assertEqual(count,1)
        self.assertEqual(notice['source'],'user_authorized_director_preset')

    def test_already_at_war_never_posts_again(self):
        audit,count,notice=self.run_audit(self.fixture(already=True))
        self.assertEqual([r for r in audit.checks if r['status']!='passed'],[])
        self.assertEqual(count,0);self.assertEqual(notice['source'],'already_at_war')

    def test_identity_goal_qualification_duplicate_command_effect_and_capture_tampering_fail(self):
        for change in ('pid','date','goal','build','post','duplicate','clock','effect','checkpoint','capture','authority'):
            with self.subTest(change=change):
                data=copy.deepcopy(self.fixture());phase,records,cp,cap,journals=data;rid=self.prefix
                if change=='pid':records[rid+'.post']['intent']['pid']=99
                elif change=='date':phase['date_raw']+=1
                elif change=='goal':records[rid+'.goals']['receipt']['result']['goals'][0]['handle']='0x456'
                elif change=='build':records[rid+'.build']['receipt']['result']['can_execute']=False
                elif change=='post':records[rid+'.post']['receipt']['result']['queue_accepted']=False
                elif change=='duplicate':
                    row=copy.deepcopy(records[rid+'.post']);row['intent']['request_id']=rid+'.post2';row['receipt']['id']=rid+'.post2';records[rid+'.post2']=row
                elif change=='clock':
                    row=copy.deepcopy(records[rid+'.post']);row['intent'].update(request_id=rid+'.step',operation='native_clock_v1',payload='step 24');row['receipt']['id']=rid+'.step';records[rid+'.step']=row
                elif change=='effect':records[rid+'.after1']['receipt']['result']['at_war']=False
                elif change=='checkpoint':journals['save-war']['intent']['payload']='save unrelated'
                elif change=='capture':cap['world']['public_wars']=[]
                else:phase['source']='AI_choice'
                audit,_,_=self.run_audit(data)
                self.assertTrue(any(r['status']=='failed' for r in audit.checks),audit.checks)

    def test_scenario_public_event_accepts_only_bound_notice(self):
        notice=self.fixture()[0]['public_notice']
        show={'war_milestone':self.spec,'scenario_war_notice':notice}
        own={'country':'GER','turn_id':6,'match_id':'six','date':'1939.9.1.12','date_raw':self.date,'public_board':[]}
        own=with_show_events(own,show)
        audit=Audit(self.root);audit_observed_show_events(audit,{'GER':own},show,'good')
        self.assertTrue(all(r['status']=='passed'for r in audit.checks))
        own['public_board'][-1]['facts']['goal_handle']='SECRET'
        audit=Audit(self.root);audit_observed_show_events(audit,{'GER':own},show,'bad')
        self.assertTrue(any(r['status']=='failed'for r in audit.checks))


if __name__=='__main__':unittest.main()
