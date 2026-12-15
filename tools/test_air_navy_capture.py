"""Opt-in sea/air capture and same-parse private evidence; no live process."""
import copy,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from native_capture import capture,_save_date
from native_information import native_snapshot_date,information_from_parsed
import test_native_capture as capture_fixture
from test_native_air_navy_actions import air,navy,parsed,capabilities
import native_air_navy_actions as a

class SeaAirCaptureTests(unittest.TestCase):
    def base(self):
        b=capture_fixture.NativeCaptureTests();b.setUp();self.addCleanup(b.doCleanups);return b
    def test_default_and_domain_flags_with_one_matching_save_parse(self):
        b=self.base();calls=[];date=60762795
        def call(op,wire,**kw):
            calls.append((op,wire));kind=next(k for k in a.FIELDS if a.domain(k)['operation']==op)
            if wire=='status':
                status=capabilities(kind)
                if kind in a.LIFECYCLE:
                    status.pop(a.domain(kind)['features'][a.DEPLOY],None)
                    status.pop(a.domain(kind)['features'][a.DISBAND],None)
                return status
            tag=wire.split()[1];s=navy()if kind in(a.REINFORCE,a.REPAIR,a.SPLIT_REPAIR)else air();s.update(country=tag,date_raw=date)
            return s
        b.game.call=call
        b.game.air=lambda tag,**kw:{'country':tag,'units':copy.deepcopy(air()['mission_inventory'])}
        p=parsed();p['date']=_save_date(b.game.country_status('AUS')['state']);p['countries']['ITA']=copy.deepcopy(p['countries'].pop('AUS'));p['countries']['AUS']=copy.deepcopy(p['countries']['ITA']);p['strategic_air']['ITA']=copy.deepcopy(p['strategic_air']['AUS'])
        with tempfile.TemporaryDirectory()as f,patch('native_capture.read_world',return_value=b.world()),patch('parse_save.load_save',return_value=p)as load:
            default=capture(b.game,['AUS','ITA'],Path(f)/'default','m',1,map_context={})
            self.assertFalse(calls);self.assertFalse(any(name in default['snapshots']['AUS']for name in a.BLOCKS))
            enabled=capture(b.game,['AUS','ITA'],Path(f)/'enabled','m',1,map_context={},matching_save_path=Path(f)/'same.hoi4',native_air_operations=True,native_air_lifecycle=True,native_navy_operations=True,parsed_save_output=Path(f)/'parsed-cache.json')
            self.assertEqual(load.call_count,1)
            source=Path(f)/'same.hoi4';source.write_text('explicit synthetic cached source')
            cached=capture(b.game,['AUS','ITA'],Path(f)/'cached','m',1,map_context={},matching_save_path=source,matching_parsed_save=json.loads((Path(f)/'parsed-cache.json').read_text(encoding='utf-8')),native_air_lifecycle=True)
            self.assertEqual(load.call_count,1)
            self.assertIn('private_evidence',cached['snapshots']['ITA']['air_lifecycle_native'])
            self.assertFalse(any(w.startswith(('deploy_stock ', 'bases ')) for _,w in calls))
            for tag in('AUS','ITA'):
                for name in (d['block']for d in a.DOMAINS.values()if d['flag']in ('native_air_operations','native_air_lifecycle','native_navy_operations')):self.assertIn(name,enabled['snapshots'][tag])
                ref=enabled['snapshots'][tag]['air_lifecycle_native']['private_evidence'];self.assertTrue(Path(ref['path']).is_file());self.assertEqual(a.read_private_evidence(ref,tag,date)['stock'],p['countries'][tag]['production']['equipments'])
                self.assertNotIn('stock',json.dumps(enabled['observations'][tag]['air_lifecycle_native']))
    def test_information_input_validation_precedes_any_rpc(self):
        b=self.base()
        def forbidden(*args,**kwargs):raise AssertionError('RPC before input validation')
        b.game.status=forbidden
        with tempfile.TemporaryDirectory()as f:
            for kwargs in ({'native_information_queries':{'ENG':{'tactics':True}}},{'native_information_queries':{'ITA':{'supply_provinces':[True]}}},{'native_information_queries':{'ITA':{'tactics':True}}}):
                with self.assertRaises(ValueError):capture(b.game,['AUS','ITA'],f,'m',1,map_context={},**kwargs)
    def test_information_collector_projects_actual_capture_shape_and_reuses_catalog(self):
        b=self.base();calls=[];date=60762795
        def call(op,wire,**kw):
            calls.append((op,wire))
            if wire.startswith('tactics '):return {'ok':True,'schema':'iron.native-tactics.v1','date_raw':date,'rows':[{'id':1,'key':'tactic_basic_attack','is_null':False}]}
            if wire.startswith('need '):return {'ok':True,'schema':'iron.native-equipment-need.v1','country':'ITA','date_raw':date,'model_handle':'0x68e00000046','archetype_key':None,'normal_production_total_need_raw':74500000}
            raise AssertionError((op,wire))
        b.game.call=call
        p={'date':_save_date(b.game.country_status('AUS')['state']),'countries':{'AUS':{},'ITA':{}},'logistics_requested':True}
        queries={'AUS':{'tactics':True},'ITA':{'tactics':True,'equipment_model_handles':['0x68e00000046']}}
        with tempfile.TemporaryDirectory()as f,patch('native_capture.read_world',return_value=b.world()),patch('parse_save.load_save',return_value=p)as load:
            result=capture(b.game,['AUS','ITA'],f,'m',1,map_context={},matching_save_path='explicit.hoi4',native_country_systems=True,native_information_queries=queries)
        self.assertEqual(load.call_count,1);self.assertEqual(sum(w.startswith('tactics ')for _,w in calls),1)
        self.assertEqual(result['observations']['ITA']['information_context']['logistics']['query_collections']['native_equipment_needs'][0]['normal_production_total_need_raw'],74500000)
        self.assertIn('information_native_inputs',result['snapshots']['ITA'])
    def test_actual_and_legacy_native_date_shapes_match_and_conflict_rejects(self):
        for snapshot in ({'state_date_raw':100,'control':{'date_raw':100}},{'date_raw':100},{'state_date_raw':100,'date_raw':100}):self.assertEqual(native_snapshot_date(snapshot),100)
        with self.assertRaisesRegex(ValueError,'Conflicting'):native_snapshot_date({'state_date_raw':100,'date_raw':101})
if __name__=='__main__':unittest.main()
