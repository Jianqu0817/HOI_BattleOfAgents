import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import native_navy_home as home
import native_air_navy_actions as a
from native_turn import NativeTurn, validate_plan
from native_information import frozen_query
from native_observation import IDENTITY
from test_air_navy_execution import SeaAirGame, make_case
from test_native_air_navy_actions import capabilities


class HomeGame(SeaAirGame):
    def __init__(self, *, unknown=False, bad_ship=False):
        super().__init__(a.HOME)
        self.posts=0; self.unknown=unknown; self.bad_ship=bad_ship
        self.navy_rows[0]['task_forces'][0]['accessible_regions_range_raw']=200000000
        self.parsed['provinces']={str(i):{'buildings':{'naval_base':{'healthy_levels':2}}}for i in (1,2,3)}
        self.parsed['countries']['AUS']['units']={'fleet':{'id':{'id':1},'home_base':1,
            'task_force':{'id':{'id':1},'mission':{'mission':8,'accessible_regions_range':2000},
                'ship':{'id':{'id':10},'strength':100}}}}

    def raw_policy(self, tag, kind):
        raw=super().raw_policy(tag,kind);raw['operation']=home.OPERATION
        return raw

    def projection(self, root):
        raw=self.raw_policy('AUS',a.HOME)
        return {'ports':home.project(self.parsed,raw,{'date_raw':self.date,'provinces':{'1':{'controller':'AUS'},'2':{'controller':'AUS'},'3':{'controller':'ENG'}}},'AUS'),
            'private_evidence':home.write_evidence(self.parsed,'AUS',self.date,root/'private.json')}

    def _dispatch(self, op, payload, request_id):
        if op!=home.OPERATION:
            result=super()._dispatch(op,payload,request_id)
            if op=='native_clock_v1'and payload.startswith('step '):
                self.navy_rows[0]['task_forces'][0]['accessible_regions_range_raw']=150000000
            return result
        self.calls.append((op,payload,request_id));w=payload.split()
        if w[0]=='status':return capabilities(a.HOME)
        if w[0]=='list':return self.raw_policy(w[1],a.HOME)
        assert w[0]in ('build_home','post_home')
        f=self.navy_rows[0]
        assert w[3]==f['handle']and w[4]==','.join(t['handle']for t in f['task_forces'])and int(w[5])==f['home_province']
        posted=w[0]=='post_home'
        if posted:
            self.posts+=1
            if self.unknown:
                from native_rpc import NativeRpcError
                raise NativeRpcError('unknown original home Post',request_id=request_id,outcome='unknown')
            f['home_province']=int(w[6]);f['task_forces'][0]['accessible_regions_range_raw']=-100000
            sf=self.parsed['countries']['AUS']['units']['fleet'];sf['home_base']=int(w[6]);sf['task_force']['mission']['accessible_regions_range']=-1
            if self.bad_ship:sf['task_force']['ship']['strength']=90
        return dict(constructed_verified=True,can_execute=True,posted=posted,queue_accepted=posted,scope='fleet',cost_status='unknown',effect_status='unknown')


class HomeTests(unittest.TestCase):
    def test_player_chain_query_build_revision_seal_native_clock_save_two_audits(self):
        from native_proposal_audit import audit_proposal_revision
        from verify_native_campaign import audit_native_execution
        from verify_campaign import Audit
        with tempfile.TemporaryDirectory()as folder:
            root=Path(folder);game=HomeGame();target={'fleet_handle':'0x10000003d','target_province_id':2}
            raw,own,record,revised,plan,_,_=make_case(game,a.HOME,root,target=target,block_extra=game.projection(root))
            self.assertTrue(plan['native_navy_home']);self.assertEqual(game.posts,0)
            ports=frozen_query(own,{k:own[k]for k in IDENTITY},{'collection':'native_navy_home_ports','limit':50})
            self.assertEqual(ports['total'],2)
            self.assertNotIn('ship',json.dumps(ports))
            record.update(proposed_observation=revised,proposed_identity={k:revised[k]for k in IDENTITY},revision={'base_observation_id':own['observation_id'],'proposed_observation_id':revised['observation_id'],'added_candidate_ids':revised['proposal_revision']['added_candidate_ids']})
            for name,value in [('native_proposals/base/AUS.json',own),('native_proposals/AUS.json',record),('model_calls/native_request_AUS.json',{'response':{'proposals':[{'type':a.HOME,'args':target}]}})]:
                p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(value),encoding='utf-8')
            identity={'pid':game.pid,'creation_time':game.creation_time}
            journals=lambda:{p.stem:json.loads(p.read_text())for p in game.journal.glob('*.json')}
            audit=Audit(root);audit_proposal_revision(audit,root,revised,raw,journals(),identity,'home')
            self.assertTrue(all(c['status']=='passed'for c in audit.checks),audit.checks)
            saves=root/'saves';saves.mkdir();game.save_dir=saves
            result=NativeTurn(game,plan,root/'turn',save_dir=saves,poll_interval=0,save_parser=game.parse_saved).run()
            self.assertEqual(result['status'],'completed');self.assertEqual(game.posts,1)
            facts=[json.loads(r)for r in(root/'turn/audience_facts.jsonl').read_text().splitlines()]
            immediate=next(r for r in facts if r['event']=='action_effect')
            self.assertTrue(immediate['home_save_verified']);self.assertTrue(result['effects'][0]['effect_observed_after_clock'])
            self.assertEqual(immediate['home_save_verification']['checks']['resource_status']['political_power'],'unknown')
            self.assertEqual(immediate['home_save_verification']['checks']['resource_status']['fuel'],'unknown')
            self.assertEqual(result['effects'][0]['observed']['fleets'][0]['task_forces'][0]['accessible_regions_range_raw'],150000000)
            entry={'country':'AUS','action':record['accepted_candidates'][0],'status':'applied','effect_status':'full','verification':{'observations':immediate['observed']},
                'native_receipt':immediate['sea_air_post_receipt'],'affected_resources':[list(x)for x in a.resources(a.HOME,immediate['action'])],
                'cost_status':'unknown','arrival_status':'unknown','support_status':'unknown','home_save_verified':True,'home_save_verification':immediate['home_save_verification']}
            compat={'actions':[entry],'final_save':{'sha256':result['save']['sha256']}}
            audit=Audit(root);audit_native_execution(audit,root,root/'turn',plan,result,compat,journals(),identity,'home',skip_save_bytes=False)
            self.assertTrue(all(c['status']=='passed'for c in audit.checks),[c for c in audit.checks if c['status']!='passed'])
            entry['home_save_verification']=None
            audit=Audit(root);audit_native_execution(audit,root,root/'turn',plan,result,compat,journals(),identity,'home',skip_save_bytes=False)
            self.assertTrue(any(c['status']=='failed'for c in audit.checks))

    def test_capture_default_off_known_ports_and_same_save_parse_once(self):
        from native_capture import capture, _save_date
        from test_native_capture import NativeCaptureTests
        fixture=NativeCaptureTests();fixture.setUp()
        try:
            game=HomeGame();game.date=60762795;calls=[]
            def call(op,wire,**kwargs):
                calls.append((op,wire))
                if wire=='status':return capabilities(a.HOME)
                if wire.startswith('list '):return game.raw_policy(wire.split()[1],a.HOME)
                raise AssertionError((op,wire))
            fixture.game.call=call
            material=copy.deepcopy(game.parsed);material['date']=_save_date(fixture.game.country_status('AUS')['state'])
            material['countries']['ITA']=copy.deepcopy(material['countries']['AUS'])
            world=fixture.world();world['provinces'].update({'1':{'controller':'AUS'},'2':{'controller':'AUS'},'3':{'controller':'ENG'}})
            with tempfile.TemporaryDirectory()as folder,patch('native_capture.read_world',return_value=world),patch('parse_save.load_save',return_value=material)as parser:
                off=capture(fixture.game,['AUS','ITA'],Path(folder)/'off','m',1,map_context={})
                self.assertEqual(calls,[]);self.assertNotIn('navy_home_native',off['snapshots']['AUS'])
                on=capture(fixture.game,['AUS','ITA'],Path(folder)/'on','m',1,map_context={},matching_save_path=Path(folder)/'explicit.hoi4',native_navy_home=True)
                self.assertEqual(parser.call_count,1)
                self.assertEqual([p['province_id']for p in on['observations']['AUS']['navy_home_native']['ports']],[1,2])
                self.assertEqual(on['observations']['ITA']['navy_home_native']['ports'],[])
                self.assertEqual(on['observations']['ITA']['navy_home_native']['port_discovery']['availability'],'known')
                self.assertFalse(any(wire.startswith('ports ')for _,wire in calls))
        finally:fixture.doCleanups()

    def test_acceptance_fixture_reuses_dispatcher_and_adapt_result(self):
        from native_air_navy_acceptance import run_fixture
        from test_native_proposals import proposal_snapshot
        from test_native_observation import observe
        with tempfile.TemporaryDirectory()as folder:
            root=Path(folder);game=HomeGame();game.journal=root/'rpc';save=root/'saves';save.mkdir();game.save_dir=save
            def collect(game,tags,output,matchid,turnid,**kwargs):
                result={'snapshots':{},'observations':{},'map_context':{},'manifest':{'restored_country':game.played}}
                for tag in tags:
                    raw=proposal_snapshot(tag);raw.pop('management_native');raw['control']['state']['date_raw']=raw['state_date_raw']=game.date
                    raw['date']='1936.5.24.'+str(4+game.date-100)
                    material=copy.deepcopy(game.parsed);material['date']=raw['date']
                    if tag!='AUS':material['countries'][tag]=copy.deepcopy(material['countries']['AUS'])
                    state=game.raw_policy(tag,a.HOME)
                    block={'capabilities':capabilities(a.HOME),'state':state,
                        'ports':home.project(material,state,{'date_raw':game.date,'provinces':{'1':{'controller':tag},'2':{'controller':tag}}},tag),
                        'private_evidence':home.write_evidence(material,tag,game.date,Path(output)/'private'/(tag+'.json'))}
                    raw['navy_home_native']=block;result['snapshots'][tag]=raw;result['observations'][tag]=observe(tag,snapshots=raw)
                if kwargs.get('parsed_save_output'):
                    path=Path(kwargs['parsed_save_output']);path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps({'source_path':str(Path(kwargs['matching_save_path']).resolve()),'parsed':game.parsed}),encoding='utf-8')
                return result
            with patch('native_capture.capture',side_effect=collect),patch('parse_save.load_save',side_effect=game.parse_saved):
                report=run_fixture(game,root/'fixture',['AUS','ITA'],{'country':'AUS','type':a.HOME,'args':{'fleet_handle':'0x10000003d','target_province_id':2}},root/'before.hoi4',save)
            self.assertTrue(report['accepted'],[c for c in report['audit_checks']if c['status']!='passed']);self.assertEqual(game.posts,1)

    def test_unknown_and_unexpected_ship_change_stop_before_clock_no_repost(self):
        for mode in ('unknown','bad_ship'):
            with self.subTest(mode=mode),tempfile.TemporaryDirectory()as folder:
                root=Path(folder);game=HomeGame(**{mode:True});target={'fleet_handle':'0x10000003d','target_province_id':2}
                *_,plan,_,_=make_case(game,a.HOME,root,target=target,block_extra=game.projection(root))
                saves=root/'saves';saves.mkdir();game.save_dir=saves
                try:NativeTurn(game,plan,root/'turn',save_dir=saves,poll_interval=0,save_parser=game.parse_saved).run()
                except Exception:pass
                self.assertEqual(game.posts,1)
                self.assertFalse(any(op=='native_clock_v1'and wire.startswith('step ')for op,wire,_ in game.calls))

    def test_whole_fleet_conflicts_with_old_mission_regions_and_policy(self):
        with tempfile.TemporaryDirectory()as folder:
            root=Path(folder);game=HomeGame();*_,plan,_,_=make_case(game,a.HOME,root,target={'fleet_handle':'0x10000003d','target_province_id':2},block_extra=game.projection(root))
            for action in ({'id':'old','kind':'navy.mission','task_force_id':1,'expected_mission':8,'mission':0},
                    {'id':'old','kind':'navy.regions','task_force_id':1,'expected_regions':[],'regions':[1]}):
                candidate=copy.deepcopy(plan);candidate['countries'][0]['actions'].append(action)
                with self.assertRaises(ValueError):validate_plan(candidate)
            args=plan['countries'][0]['actions'][0]
            self.assertIn(('navy.command',1),a.resources(a.HOME,args))
            stale=copy.deepcopy(game.raw_policy('AUS',a.HOME));stale['fleets'][0]['task_forces'][0]['path']=[2]
            with self.assertRaises(ValueError):a.baseline(a.HOME,args,stale)
            block={'state':game.raw_policy('AUS',a.HOME),'capabilities':capabilities(a.HOME),**game.projection(root)}
            with self.assertRaises(ValueError):a.bind(a.HOME,{'fleet_handle':'0x10000003d','target_province_id':3},block,'AUS',100)

if __name__=='__main__':unittest.main()
