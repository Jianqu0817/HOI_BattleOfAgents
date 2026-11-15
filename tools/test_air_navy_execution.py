"""Formal sea/air player chain, journal replay and paused save inventory boundary."""
import copy,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import native_air_navy_actions as a
from native_turn import NativeTurn
from native_proposals import build_player_proposals
from native_observation import merge_proposal_candidates,validate_request,IDENTITY,to_native_plan
from native_information import information_brief
from test_native_air_navy_actions import air,navy,parsed,capabilities
from test_organization_execution import OrganizationGame
from test_native_proposals import proposal_snapshot
from test_native_observation import observe

class SeaAirGame(OrganizationGame):
    def __init__(self,kind,*,unknown=False,inventory_loss=False):
        super().__init__();self.date=100;self.index['ITA']=3;self.ai['ITA']=False;self.kind=kind;self.air_rows=air()['wings'];self.navy_rows=navy()['fleets'];self.parsed=parsed();self.parsed['date']='1936.5.24.4';self.save_dir=None;self.parser_calls=0;self.unknown_post=unknown;self.inventory_loss=inventory_loss
        if kind==a.MERGE:self.split()
    def status(self,kind):return capabilities(kind)
    def raw_policy(self,tag,kind):
        s=air()if kind in(a.PERIOD,a.SPLIT,a.MERGE)else navy();s.update(country=tag,date_raw=self.date)
        s['wings'if'wings'in s else'fleets']=copy.deepcopy(self.air_rows if'wings'in s else self.navy_rows)
        if'wings'in s:s['mission_inventory']=self.missions()
        if kind==a.PERIOD:
            for row in s['wings']:row.pop('split_basis',None)
        return s
    def missions(self):return [{'id':int(w['handle'],16)>>32,'handle':w['handle'],'current':0,'capability_mask':5,'region':0}for w in self.air_rows]
    def split(self):
        old=self.air_rows[0];n=old['split_basis']//2;old['split_basis']-=n;new=copy.deepcopy(old);new.update(handle='0x200000045',split_basis=n);self.air_rows.append(new)
        pool=self.parsed['strategic_air']['AUS']['air_wing_pool'];source=pool['air_wings'];source['count']-=n;source['manpower']-=n*20;source['equipment']['equipment']['amount']-=n
        other=copy.deepcopy(source);other['id']={'id':2};other['count']=n;other['manpower']=n*20;other['equipment']['equipment']['amount']=n;pool['air_wings']=[source,other]
    def merge(self):
        self.air_rows[0]['split_basis']=sum(r['split_basis']for r in self.air_rows);self.air_rows=self.air_rows[:1]
        pool=self.parsed['strategic_air']['AUS']['air_wing_pool'];rows=pool['air_wings'];source=rows[0];source['count']=sum(x['count']for x in rows);source['manpower']=sum(x['manpower']for x in rows);source['equipment']['equipment']['amount']=source['count'];pool['air_wings']=source
    def parse_saved(self,path,tags):self.parser_calls+=1;return json.loads(Path(path).read_text(encoding='utf-8'))
    def _dispatch(self,op,payload,request_id):
        d=next((d for d in a.DOMAINS.values()if d['operation']==op),None)
        if d:
            self.calls.append((op,payload,request_id));w=payload.split();kind=next(iter(d['features']))
            if w[0]=='status':return self.status(kind)
            if w[0]=='list':return self.raw_policy(w[1],kind)
            if w[0].startswith('build_'):return dict(constructed_verified=True,can_execute=True,posted=False,queue_accepted=False)
            if self.unknown_post:
                from native_rpc import NativeRpcError
                raise NativeRpcError('unknown post',request_id=request_id,outcome='unknown')
            if w[0]=='post_daynight':self.air_rows[0]['daynight']=int(w[6])
            elif w[0]=='post_reinforce':self.navy_rows[0]['task_forces'][0]['auto_reinforce']=int(w[7])
            elif w[0]=='post_repair_mode':self.navy_rows[0]['task_forces'][0]['repair_mode']=int(w[7])
            elif w[0]=='post_split_repair':self.navy_rows[0]['task_forces'][0]['split_repair']=int(w[7])
            elif w[0]=='post_split':self.split()
            elif w[0]=='post_merge':self.merge()
            else:raise AssertionError(payload)
            if self.inventory_loss:self.parsed['countries']['AUS']['production']['equipments']['equipment']=[{'id':{'id':99},'amount':1}]
            return dict(constructed_verified=True,can_execute=True,posted=True,queue_accepted=True)
        if op=='native_air_navy_v2'and payload.startswith('air_list '):
            self.calls.append((op,payload,request_id));return {'ok':True,'country':payload.split()[1],'played':True,'units':self.missions()}
        if op=='native_control_v1'and payload.startswith('save ')and self.save_dir is not None:
            self.calls.append((op,payload,request_id));(Path(self.save_dir)/(payload.split()[1]+'.hoi4')).write_text(json.dumps(self.parsed),encoding='utf-8');return {'ok':True}
        result=super().call(op,payload,request_id=request_id)
        if op=='native_clock_v1'and payload.startswith('step '):self.parsed['countries']['AUS']['production']['equipments']['equipment']=[{'id':{'id':999},'amount':17}]
        return result
    def call(self,op,payload='',*,request_id):
        intent=dict(pid=self.pid,creation_time=self.creation_time,operation=op,payload=payload,request_id=request_id)
        path=Path(self.journal)/(request_id+'.json')if hasattr(self,'journal')else None
        if path and path.exists():
            row=json.loads(path.read_text());assert row['intent']==intent
            if'receipt'in row:return copy.deepcopy(row['receipt']['result'])
        if path:path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps({'intent':intent,'status':'pending'}))
        value=self._dispatch(op,payload,request_id)
        if path:path.write_text(json.dumps({'intent':intent,'receipt':{'ok':True,'id':request_id,'thread_id':10,'main_thread_id':10,'result':value}}))
        return value

def make_case(game,kind,root,*,target=None,block_extra=None):
    raw=proposal_snapshot();raw.pop('management_native');d=a.domain(kind);raw[d['block']]={'capabilities':game.status(kind),'state':game.raw_policy('AUS',kind)}
    if block_extra:raw[d['block']].update(copy.deepcopy(block_extra))
    if kind in a.LIFECYCLE:raw[d['block']]['private_evidence']=a.write_private_evidence(game.parsed,'AUS',100,root/'capture/private.json')
    own=observe(snapshots=raw)
    if target is None:target={a.PERIOD:{'wing_handle':'0x100000045','period':0},a.REINFORCE:{'task_force_handle':'0x100000033','enabled':True},a.REPAIR:{'task_force_handle':'0x100000033','mode':2},a.SPLIT_REPAIR:{'task_force_handle':'0x100000033','enabled':True},a.SPLIT:{'wing_handle':'0x100000045'},a.MERGE:{'wing_handles':['0x100000045','0x200000045']}}[kind]
    game.journal=root/'journal'
    record=build_player_proposals(game,root,'AUS',[{'type':kind,'args':target}],own,request_prefix='sea.fake',audit_context={'base_observation':own,'native_snapshot':raw})
    if not record['accepted_candidates']:raise AssertionError(record['results'])
    revised=merge_proposal_candidates(own,record);request={k:revised[k]for k in IDENTITY};request.update(actions=record['accepted_candidates'],reason='sea/air')
    validate_request(request,revised);other=observe('ITA');empty={k:other[k]for k in IDENTITY};empty.update(actions=[],reason='none')
    plan=to_native_plan({'AUS':request,'ITA':empty},{'AUS':revised,'ITA':other},step_hours=1)
    return raw,own,record,revised,plan,request,empty

class SeaAirExecutionTests(unittest.TestCase):
    def test_legacy_player_actions_build_freeze_seal_execute_and_clock(self):
        for kind in (a.PERIOD,a.REINFORCE,a.REPAIR,a.SPLIT_REPAIR,a.SPLIT,a.MERGE):
            with self.subTest(kind=kind),tempfile.TemporaryDirectory()as f:
                root=Path(f);game=SeaAirGame(kind);raw,own,record,revised,p,request,empty=make_case(game,kind,root)
                self.assertTrue(p[a.domain(kind)['flag']]);self.assertFalse(any(w.startswith('post_')for _,w,_ in game.calls))
                self.assertIn('native_'+next(k for k,d in a.DOMAINS.items()if kind in d['features']),information_brief(revised)['query_index'])
                save_dir=root/'saves';save_dir.mkdir();game.save_dir=save_dir
                result=NativeTurn(game,p,root/'turn',save_dir=save_dir,poll_interval=0,save_parser=game.parse_saved).run()
                self.assertEqual(result['status'],'completed');self.assertTrue(result['effects'][0]['effect_observed_after_clock'])
                facts=[json.loads(x)for x in(root/'turn/audience_facts.jsonl').read_text().splitlines()];effect=next(e for e in facts if e['event']=='action_effect')
                self.assertTrue(effect['effect_verified']);self.assertEqual(game.parser_calls,1 if kind in a.LIFECYCLE else 0)
                self.assertEqual(effect['stock_save_verified'],kind in a.LIFECYCLE)
                self.assertEqual(effect['arrival_status'],'unknown');self.assertEqual(effect['support_status'],'unknown');self.assertEqual(effect['cost_status'],'unknown')
                self.assertNotIn('"stock"',json.dumps(record['accepted_candidates']))
    def test_exact_journal_execution_audit_and_proposal_reconstruction(self):
        from verify_campaign import Audit
        from verify_native_campaign import audit_native_execution
        from native_proposal_audit import audit_proposal_revision
        for kind in (a.PERIOD,a.REINFORCE,a.REPAIR,a.SPLIT_REPAIR,a.SPLIT,a.MERGE):
            with self.subTest(kind=kind),tempfile.TemporaryDirectory()as f:
                root=Path(f);game=SeaAirGame(kind);raw,own,record,revised,p,request,empty=make_case(game,kind,root)
                (root/'native_proposals/base').mkdir();(root/'native_proposals/base/AUS.json').write_text(json.dumps(own),encoding='utf-8')
                record.update(proposed_observation=revised,proposed_identity={k:revised[k]for k in IDENTITY},revision={'base_observation_id':own['observation_id'],'proposed_observation_id':revised['observation_id'],'added_candidate_ids':revised['proposal_revision']['added_candidate_ids']})
                (root/'native_proposals/AUS.json').write_text(json.dumps(record),encoding='utf-8');(root/'model_calls').mkdir();(root/'model_calls/native_request_AUS.json').write_text(json.dumps({'response':{'proposals':record['proposals']}}),encoding='utf-8')
                identity={'pid':game.pid,'creation_time':game.creation_time}
                journals=lambda:{q.stem:json.loads(q.read_text())for q in game.journal.glob('*.json')}
                audit=Audit(root);audit_proposal_revision(audit,root,revised,raw,journals(),identity,'sea')
                self.assertEqual(audit.checks[-1]['status'],'passed',audit.checks)
                save=root/'saves';save.mkdir();game.save_dir=save;output=root/'turn'
                result=NativeTurn(game,p,output,save_dir=save,poll_interval=0,save_parser=game.parse_saved).run()
                facts=[json.loads(x)for x in(output/'audience_facts.jsonl').read_text().splitlines()];e=next(r for r in facts if r['event']=='action_effect')
                entry={'country':'AUS','action':record['accepted_candidates'][0],'status':'applied','effect_status':'full','verification':{'observations':e['observed']},
                    'native_receipt':e['sea_air_post_receipt'],'affected_resources':[list(x)for x in a.resources(kind,e['action'])],
                    'cost_status':'unknown','arrival_status':'unknown','support_status':'unknown','stock_save_verified':e['stock_save_verified'],
                    'inventory_verification':e.get('air_inventory_save')}
                compat={'actions':[entry],'final_save':{'sha256':result['save']['sha256']}}
                audit=Audit(root);audit_native_execution(audit,root,output,p,result,compat,journals(),identity,'sea',skip_save_bytes=False)
                self.assertTrue(all(x['status']=='passed'for x in audit.checks),[x for x in audit.checks if x['status']!='passed'])
                entry['support_status']='full'
                audit=Audit(root);audit_native_execution(audit,root,output,p,result,compat,journals(),identity,'sea',skip_save_bytes=False)
                self.assertTrue(any(x['status']=='failed'for x in audit.checks))
    def test_reusable_manual_fixture_runs_without_provider_calls(self):
        from native_air_navy_acceptance import run_fixture
        for kind,target in ((a.PERIOD,{'wing_handle':'0x100000045','period':0}),(a.SPLIT,{'wing_handle':'0x100000045'})):
            with self.subTest(kind=kind),tempfile.TemporaryDirectory()as f:
                root=Path(f);game=SeaAirGame(kind);game.journal=root/'rpc';save=root/'saves';save.mkdir();game.save_dir=save
                def collect(game,tags,output,matchid,turnid,**kwargs):
                    result={'snapshots':{},'observations':{},'map_context':{},'manifest':{'restored_country':game.played}}
                    for tag in tags:
                        raw=proposal_snapshot(tag);raw.pop('management_native');raw['control']['state']['date_raw']=raw['state_date_raw']=game.date
                        raw['date']='1936.5.24.'+str(4+game.date-100)
                        d=a.domain(kind);raw[d['block']]={'capabilities':game.status(kind),'state':game.raw_policy(tag,kind)}
                        if kind in a.LIFECYCLE:
                            material=copy.deepcopy(game.parsed);material['date']=raw['date']
                            if tag!='AUS':material['countries'][tag]=material['countries']['AUS'];material['strategic_air'][tag]=material['strategic_air']['AUS']
                            raw[d['block']]['private_evidence']=a.write_private_evidence(material,tag,game.date,Path(output)/'air_lifecycle_private'/(tag+'.json'))
                        result['snapshots'][tag]=raw;result['observations'][tag]=observe(tag,snapshots=raw)
                    if kwargs.get('parsed_save_output'):
                        _cache=Path(kwargs['parsed_save_output']);_cache.parent.mkdir(parents=True,exist_ok=True);_cache.write_text(json.dumps({'source_path':str(Path(kwargs['matching_save_path']).resolve()),'parsed':game.parsed}),encoding='utf-8')
                    return result
                with patch('native_capture.capture',side_effect=collect),patch('parse_save.load_save',side_effect=game.parse_saved):
                    report=run_fixture(game,root/'actual_fixture',['AUS','ITA'],{'country':'AUS','type':kind,'args':target},root/'before.hoi4',save)
                self.assertTrue(report['accepted'],[x for x in report['audit_checks']if x['status']!='passed']);self.assertEqual(report['provider_calls'],0)
    def test_new_lifecycle_conflicts_with_old_mission_and_private_guard_tampering(self):
        from native_turn import validate_plan
        with tempfile.TemporaryDirectory()as f:
            root=Path(f);game=SeaAirGame(a.SPLIT);*_,p,request,empty=make_case(game,a.SPLIT,root)
            p['countries'][0]['actions'].append({'id':'old-mission','kind':'air.mission','wing_id':1,'expected_mask':0,'mission_bit':1,'enabled':True})
            with self.assertRaisesRegex(ValueError,'same guarded'):validate_plan(p)
            self.assertFalse(any(w.startswith('post_')for _,w,_ in game.calls))
    def test_inventory_loss_stops_before_clock_and_never_reposts(self):
        with tempfile.TemporaryDirectory()as f:
            root=Path(f);game=SeaAirGame(a.SPLIT,inventory_loss=True);*_,p,request,empty=make_case(game,a.SPLIT,root);save=root/'saves';save.mkdir();game.save_dir=save
            with self.assertRaisesRegex(RuntimeError,'effect was not observed'):NativeTurn(game,p,root/'turn',save_dir=save,poll_interval=0,save_parser=game.parse_saved).run()
            self.assertFalse(any(op=='native_clock_v1'and w.startswith('step ')for op,w,_ in game.calls));self.assertEqual(sum(w.startswith('post_split ')for _,w,_ in game.calls),1)
    def test_unknown_post_stops_before_save_and_clock(self):
        from native_rpc import NativeRpcError
        with tempfile.TemporaryDirectory()as f:
            root=Path(f);game=SeaAirGame(a.PERIOD,unknown=True);*_,p,request,empty=make_case(game,a.PERIOD,root)
            with self.assertRaises(NativeRpcError):NativeTurn(game,p,root/'turn',poll_interval=0).run()
            self.assertFalse(any(w.startswith(('step ','save '))for _,w,_ in game.calls))
if __name__=='__main__':unittest.main()
