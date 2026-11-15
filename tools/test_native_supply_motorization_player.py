import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import native_supply_motorization_actions as supply
import native_air_navy_actions as a
from native_turn import NativeTurn
from native_information import frozen_query
from native_observation import IDENTITY
from test_air_navy_execution import SeaAirGame, make_case
from test_native_air_navy_actions import capabilities


class SupplyGame(SeaAirGame):
    def __init__(self, *, unknown=False, foreign_change=False):
        super().__init__(a.SUPPLY)
        self.posts=0; self.unknown=unknown; self.foreign_change=foreign_change
        self.nodes=[dict(node_key=[9904,2],override_present=0,motorization=0,settings_field0_raw=0,effective_present=1,effective_motorization=0)]
        self.parsed.update(logistics_requested=True,supply_system_2={'countries':{'AUS':{'settings':{'node':{'id':{'__items__':[9904,2]},'data':{'disabled':False,'motorization_level':{'GER':2}}}},'truck':{'__items__':[]},'wanted_supply_trucks':0}}})

    def raw_policy(self,tag,kind):
        return dict(ok=True,operation=supply.OPERATION,country=tag,played=True,played_ref=self.index[tag],date_raw=self.date,paused=True,scope=supply.SCOPE,nodes=copy.deepcopy(self.nodes),cost=None,vehicles_in_use=None,actual_supply_effect=None)

    def parse_saved(self,path,tags,**kwargs):
        self.parser_calls+=1
        self.last_parser_kwargs=kwargs
        return json.loads(Path(path).read_text(encoding='utf-8'))

    def projection(self,root):
        supply.project(self.parsed,self.raw_policy('AUS',a.SUPPLY),'AUS')
        return {'private_evidence':supply.write_evidence(self.parsed,'AUS',self.date,root/'private.json')}

    def _dispatch(self,op,payload,request_id):
        if op != supply.OPERATION:return super()._dispatch(op,payload,request_id)
        self.calls.append((op,payload,request_id));w=payload.split()
        if w[0]=='status':return capabilities(a.SUPPLY)
        if w[0]=='list':return self.raw_policy(w[1],a.SUPPLY)
        assert w[0] in ('build','normalPost')
        n=self.nodes[0]
        assert list(map(int,w[3:10])) == [*n['node_key'],n['override_present'],n['motorization'],n['settings_field0_raw'],n['effective_present'],n['effective_motorization']]
        posted=w[0]=='normalPost'
        before=copy.deepcopy(n)
        if posted:
            self.posts+=1
            if self.unknown:
                from native_rpc import NativeRpcError
                raise NativeRpcError('unknown original supply post',request_id=request_id,outcome='unknown')
            target=int(w[10]);n.update(override_present=int(target!=0),motorization=target,effective_motorization=target,effective_present=1)
            levels=self.parsed['supply_system_2']['countries']['AUS']['settings']['node']['data']['motorization_level']
            if target:levels['AUS']=target
            else:levels.pop('AUS',None)
            if self.foreign_change:levels['GER']=1
        return dict(ok=True,constructed_verified=True,can_execute=True,posted=posted,queue_accepted=posted,country=w[1],date_raw=self.date,before=before,target=int(w[10]),actual_supply_effect=None,cost=None,vehicles_in_use=None)


class SupplyTests(unittest.TestCase):
    def test_full_player_chain_and_both_offline_audits(self):
        from native_proposal_audit import audit_proposal_revision
        from verify_native_campaign import audit_native_execution
        from verify_campaign import Audit
        with tempfile.TemporaryDirectory()as folder:
            root=Path(folder);game=SupplyGame();target={'node_key':[9904,2],'target':1}
            raw,own,record,revised,plan,_,_=make_case(game,a.SUPPLY,root,target=target,block_extra=game.projection(root))
            self.assertTrue(plan[supply.FLAG]);self.assertEqual(game.posts,0)
            query=frozen_query(own,{k:own[k]for k in IDENTITY},{'collection':'native_supply_motorization','limit':50})
            self.assertEqual(query['total'],1);self.assertNotIn('private_evidence',json.dumps(query))
            record.update(proposed_observation=revised,proposed_identity={k:revised[k]for k in IDENTITY},revision={'base_observation_id':own['observation_id'],'proposed_observation_id':revised['observation_id'],'added_candidate_ids':revised['proposal_revision']['added_candidate_ids']})
            for name,value in [('native_proposals/base/AUS.json',own),('native_proposals/AUS.json',record),('model_calls/native_request_AUS.json',{'response':{'proposals':[{'type':a.SUPPLY,'args':target}]}})]:
                p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(value),encoding='utf-8')
            identity={'pid':game.pid,'creation_time':game.creation_time}
            journals=lambda:{p.stem:json.loads(p.read_text())for p in game.journal.glob('*.json')}
            audit=Audit(root);audit_proposal_revision(audit,root,revised,raw,journals(),identity,'supply')
            self.assertTrue(all(c['status']=='passed'for c in audit.checks),audit.checks)
            saves=root/'saves';saves.mkdir();game.save_dir=saves
            result=NativeTurn(game,plan,root/'turn',save_dir=saves,poll_interval=0,save_parser=game.parse_saved).run()
            self.assertEqual(result['status'],'completed');self.assertEqual(game.posts,1)
            self.assertEqual(game.parser_calls,1);self.assertEqual(game.last_parser_kwargs,{'logistics':True})
            facts=[json.loads(r)for r in(root/'turn/audience_facts.jsonl').read_text().splitlines()]
            immediate=next(r for r in facts if r['event']=='action_effect')
            self.assertTrue(immediate['supply_save_verified']);self.assertTrue(result['effects'][0]['effect_observed_after_clock'])
            self.assertIsNone(immediate['actual_supply_effect']);self.assertIsNone(immediate['cost'])
            entry={'country':'AUS','action':record['accepted_candidates'][0],'status':'applied','effect_status':'full','verification':{'observations':immediate['observed']},
                'native_receipt':immediate['sea_air_post_receipt'],'affected_resources':[list(x)for x in a.resources(a.SUPPLY,immediate['action'])],
                'cost_status':'unknown','arrival_status':'unknown','support_status':'unknown','supply_save_verified':True,'supply_save_verification':immediate['supply_save_verification'],
                'actual_setting_verified':True,'actual_supply_effect':None,'cost':None,'vehicles_in_use':None}
            compat={'actions':[entry],'final_save':{'sha256':result['save']['sha256']}}
            audit=Audit(root);audit_native_execution(audit,root,root/'turn',plan,result,compat,journals(),identity,'supply',skip_save_bytes=False)
            self.assertTrue(all(c['status']=='passed'for c in audit.checks),[c for c in audit.checks if c['status']!='passed'])
            entry['supply_save_verification']=None
            audit=Audit(root);audit_native_execution(audit,root,root/'turn',plan,result,compat,journals(),identity,'supply',skip_save_bytes=False)
            self.assertTrue(any(c['status']=='failed'for c in audit.checks))

    def test_capture_default_off_single_matching_parse_and_existing_logistics_query(self):
        from native_capture import capture,_save_date
        from test_native_capture import NativeCaptureTests
        fixture=NativeCaptureTests();fixture.setUp()
        try:
            game=SupplyGame();game.date=60762795;calls=[]
            def call(op,wire,**kwargs):
                calls.append((op,wire))
                if wire=='status':return capabilities(a.SUPPLY)
                if wire.startswith('list '):return game.raw_policy(wire.split()[1],a.SUPPLY)
                raise AssertionError((op,wire))
            fixture.game.call=call
            material=copy.deepcopy(game.parsed);material['date']=_save_date(fixture.game.country_status('AUS')['state']);material['countries']['ITA']=copy.deepcopy(material['countries']['AUS']);material['supply_system_2']['countries']['ITA']=copy.deepcopy(material['supply_system_2']['countries']['AUS'])
            with tempfile.TemporaryDirectory()as folder,patch('native_capture.read_world',return_value=fixture.world()),patch('parse_save.load_save',return_value=material)as parser:
                off=capture(fixture.game,['AUS','ITA'],Path(folder)/'off','m',1,map_context={})
                self.assertEqual(calls,[]);self.assertNotIn(supply.BLOCK,off['snapshots']['AUS'])
                on=capture(fixture.game,['AUS','ITA'],Path(folder)/'on','m',1,map_context={},matching_save_path=Path(folder)/'explicit.hoi4',native_supply_motorization=True)
                self.assertEqual(parser.call_count,1);self.assertTrue(parser.call_args.kwargs['logistics'])
                own=on['observations']['AUS'];query=frozen_query(own,{k:own[k]for k in IDENTITY},{'collection':'logistics_supply_transport','limit':50})
                self.assertEqual(query['total'],1)
        finally:fixture.doCleanups()

    def test_existing_acceptance_fixture_dispatcher_and_adapt_result(self):
        self._fixture_target(1)

    def test_target_zero_complete_fixture_restores_absent_country_override(self):
        self._fixture_target(0)

    def test_other_generic_target_and_identity_zero_still_rejected(self):
        from test_native_turn import plan
        from native_turn import validate_plan
        for field in ('target','unit_id'):
            candidate=plan();candidate['countries'][0]['actions'][0][field]=0
            with self.subTest(field=field),self.assertRaises(ValueError):validate_plan(candidate)

    def _fixture_target(self,target):
        from native_air_navy_acceptance import run_fixture
        from test_native_proposals import proposal_snapshot
        from test_native_observation import observe
        with tempfile.TemporaryDirectory()as folder:
            root=Path(folder);game=SupplyGame();game.journal=root/'rpc';save=root/'saves';save.mkdir();game.save_dir=save
            if target==0:
                game.nodes[0].update(override_present=1,motorization=1,effective_motorization=1)
                game.parsed['supply_system_2']['countries']['AUS']['settings']['node']['data']['motorization_level']['AUS']=1
            def collect(game,tags,output,matchid,turnid,**kwargs):
                result={'snapshots':{},'observations':{},'map_context':{},'manifest':{'restored_country':game.played}}
                for tag in tags:
                    raw=proposal_snapshot(tag);raw.pop('management_native');raw['control']['state']['date_raw']=raw['state_date_raw']=game.date
                    raw['date']='1936.5.24.'+str(4+game.date-100)
                    material=copy.deepcopy(game.parsed);material['date']=raw['date']
                    material['countries'].setdefault(tag,copy.deepcopy(material['countries']['AUS']))
                    if tag!='AUS':
                        material['supply_system_2']['countries'][tag]=copy.deepcopy(material['supply_system_2']['countries']['AUS'])
                        levels=material['supply_system_2']['countries'][tag]['settings']['node']['data']['motorization_level']
                        if 'AUS'in levels:levels[tag]=levels.pop('AUS')
                    state=game.raw_policy(tag,a.SUPPLY)
                    block={'capabilities':capabilities(a.SUPPLY),'state':state,'private_evidence':supply.write_evidence(material,tag,game.date,Path(output)/'private'/(tag+'.json'))}
                    raw[supply.BLOCK]=block;result['snapshots'][tag]=raw;result['observations'][tag]=observe(tag,snapshots=raw)
                if kwargs.get('parsed_save_output'):
                    path=Path(kwargs['parsed_save_output']);path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps({'source_path':str(Path(kwargs['matching_save_path']).resolve()),'parsed':game.parsed}),encoding='utf-8')
                return result
            with patch('native_capture.capture',side_effect=collect),patch('parse_save.load_save',side_effect=game.parse_saved):
                report=run_fixture(game,root/'fixture',['AUS','ITA'],{'country':'AUS','type':a.SUPPLY,'args':{'node_key':[9904,2],'target':target}},root/'before.hoi4',save)
            self.assertTrue(report['accepted'],[c for c in report['audit_checks']if c['status']!='passed'])
            self.assertEqual(game.posts,1)
            if target==0:
                self.assertEqual(game.nodes[0]['override_present'],0)
                self.assertNotIn('AUS',game.parsed['supply_system_2']['countries']['AUS']['settings']['node']['data']['motorization_level'])
                self.assertEqual(game.parsed['supply_system_2']['countries']['AUS']['settings']['node']['data']['motorization_level']['GER'],2)
                self.assertTrue(report['effects'][0]['effect_observed_after_clock'])
            compat=json.loads((root/'fixture/compatibility_result.json').read_text(encoding='utf-8'))
            self.assertEqual(compat['actions'][0]['effect_scope'],'own_hub_setting_not_actual_supply_gain')
            self.assertIsNone(compat['actions'][0]['actual_supply_effect'])

    def test_unknown_and_foreign_countrymap_change_stop_before_clock(self):
        for mode in ('unknown','foreign_change'):
            with self.subTest(mode=mode),tempfile.TemporaryDirectory()as folder:
                root=Path(folder);game=SupplyGame(**{mode:True})
                *_,plan,_,_=make_case(game,a.SUPPLY,root,target={'node_key':[9904,2],'target':1},block_extra=game.projection(root))
                saves=root/'saves';saves.mkdir();game.save_dir=saves
                try:NativeTurn(game,plan,root/'turn',save_dir=saves,poll_interval=0,save_parser=game.parse_saved).run()
                except Exception:pass
                self.assertEqual(game.posts,1);self.assertFalse(any(op=='native_clock_v1'and wire.startswith('step ')for op,wire,_ in game.calls))

    def test_unknown_inventory_and_exact_zero_restore(self):
        with tempfile.TemporaryDirectory()as folder:
            root=Path(folder);game=SupplyGame();raw=game.raw_policy('AUS',a.SUPPLY)
            missing=copy.deepcopy(game.parsed);missing.pop('logistics_requested')
            with self.assertRaises(ValueError):supply.project(missing,raw,'AUS')
            extra=game.projection(root);args=supply.bind({'node_key':[9904,2],'target':1},{'state':raw,**extra},'AUS',100)
            game.parsed['supply_system_2']['countries']['AUS']['settings']['node']['data']['motorization_level']['AUS']=1
            self.assertTrue(supply.saved_checks(args,game.parsed)['verified'])
            after=copy.deepcopy(raw);after['nodes'][0].update(override_present=1,motorization=1,effective_motorization=1)
            ref=supply.write_evidence(game.parsed,'AUS',100,root/'after.json')
            inverse=supply.bind({'node_key':[9904,2],'target':0},{'state':after,'private_evidence':ref},'AUS',100)
            levels=game.parsed['supply_system_2']['countries']['AUS']['settings']['node']['data']['motorization_level'];levels.pop('AUS')
            self.assertTrue(supply.saved_checks(inverse,game.parsed)['verified'])
            levels['AUS']=0
            self.assertFalse(supply.saved_checks(inverse,game.parsed)['verified'])
            self.assertTrue(a.ready(capabilities(a.SUPPLY),a.SUPPLY))

if __name__=='__main__':unittest.main()
