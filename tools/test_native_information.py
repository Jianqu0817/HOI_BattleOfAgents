"""Frozen information contracts; no model/game/OBS connection."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from native_information import information_from_parsed, frozen_query, information_brief, IDENTITY
from model_trial import call_country, NATIVE_BRIEF_V1, NATIVE_BRIEF_V2, NATIVE_BRIEF_V3, NATIVE_BRIEF_V4, NATIVE_BRIEF_V5, versioned_native_brief, native_projection_schedule
from test_native_observation import observe, active_order_snapshot
from test_showrunner import CONFIG
from showrunner import settings


def state():
    return {'date':'1939.11.18.14','countries':{'ITA':{'units':{'division':[
        {'id':{'id':i},'logical_country':'ITA' if i < 19 else 'GER'} for i in range(1,20)]},
        'fuel_status':{'fuel':100,'max_fuel':200},'production':{'equipments':{'equipment':{'id':{'id':70},'amount':12}}}}},
        'combat':{'land_combat':{'id':{'id':8},'location':778,'duration':10,'terrain':'mountain',
            'attacker':{'unit':[{'id':i} for i in range(1,20)],'front':[{'id':i} for i in (1,2,3,19)],
                'reserves':[{'id':i} for i in range(4,19)],'tactic':7,
                'log':{'combat_side_data':{'tags':{'__items__':['ITA']},'manpower_lost':50}}},
            'defender':{'unit':{'id':999},'front':{'id':999},'secret':'ENEMY'}}}}


def observed():
    own=observe(snapshots=active_order_snapshot(), full_stop_candidates=True)
    own['information_context']={'country':own['country'],'date':own['date'],'battles':[],
        'resources':{'fuel':{'amount':10,'capacity':20}}}
    from native_observation import _digest
    own["observation_id"] = _digest({k:v for k,v in own.items() if k != "observation_id"})
    return own


class InformationTests(unittest.TestCase):
    def test_railway_query_matches_either_endpoint_and_paginates_edges(self):
        from own_railway_topology import COLLECTION, TARGETS

        own = observed()
        identity = {key: own[key] for key in IDENTITY}
        with self.assertRaisesRegex(ValueError, 'Unknown query collection'):
            frozen_query(own, identity, {'collection': COLLECTION})
        tag = own['country']
        edges = [(1, 2), (2, 4), (3, 4)]
        own['information_context']['logistics'] = {'country': tag, 'date': own['date'],
            'query_collections': {TARGETS: [
                {'id': f'{a}:{b}', 'province_a': a, 'province_b': b, 'country': tag, 'date_raw': own['date_raw']}
                for a, b in edges
            ]}}
        query = {'collection': COLLECTION, 'province_id': 2, 'limit': 1}
        first = frozen_query(own, identity, query)
        second = frozen_query(own, identity, {**query, 'offset': first['next_offset']})
        self.assertEqual((first['total'], first['rows'][0]['id'], second['rows'][0]['id'], second['next_offset']),
                         (2, '1:2', '2:4', None))

    def test_real_nested_execution_keeps_order_identity_and_effect(self):
        fixture=json.loads((Path(__file__).parent/'fixtures/information_execution_stop.json').read_text(encoding='utf-8'))
        own=observed()
        own['recent_history']=[{'turn_id':5,'execution':[fixture['execution']]}]
        result=information_brief(own)['recent_outcomes'][0]['execution'][0]
        self.assertEqual((result['id'],result['type']),('5-GER-division_stop-1','division.stop'))
        self.assertEqual(result['args'],{'unit_id':8,'source':11640})
        self.assertEqual((result['status'],result['effect_status']),('applied','full'))
        self.assertIsNone(result['effect_verified'])
        self.assertNotIn('dispatch',result)
        own['recent_history'][0]['execution'][0]['effect_status']=None
        self.assertIsNone(information_brief(own)['recent_outcomes'][0]['execution'][0]['effect_status'])

    def test_real_778_fixture_front_reserves(self):
        fixture=json.loads((Path(__file__).parent/'fixtures/information_778_19391118.json').read_text(encoding='utf-8'))
        result=information_from_parsed(fixture,'ITA')
        battle=result['battles'][0]
        self.assertEqual(fixture['date'],'1939.11.18.14')
        self.assertEqual((len(battle['own_division_ids']),len(battle['front_ids']),len(battle['reserve_ids'])),(18,3,15))
        self.assertTrue(set(battle['front_ids']).isdisjoint(battle['reserve_ids']))

    def test_front_reserves_own_only_cumulative_and_delta(self):
        s=state(); first=information_from_parsed(s,'ITA'); b=first['battles'][0]
        self.assertEqual((len(b['own_division_ids']),len(b['front_ids']),len(b['reserve_ids'])),(18,3,15))
        self.assertNotIn('999',json.dumps(first));self.assertNotIn(19,b['front_ids'])
        self.assertEqual(b['losses']['period'],'battle_log_cumulative');self.assertIsNone(b['loss_delta_since_previous'])
        s['date']='1939.11.19.14';s['combat']['land_combat']['duration']=34
        s['combat']['land_combat']['attacker']['log']['combat_side_data']['manpower_lost']=75
        second=information_from_parsed(s,'ITA',previous=first)
        self.assertEqual(second['battles'][0]['loss_delta_since_previous']['manpower_lost'],25)
        s['combat']['land_combat']['attacker']['log']['combat_side_data']['tags']['__items__'].append('GER')
        mixed=information_from_parsed(s,'ITA')['battles'][0]
        self.assertIsNone(mixed['losses']['manpower_lost']);self.assertIsNone(mixed['losses']['equipment_lost'])

    def test_missing_is_unknown_and_baseline_bound(self):
        s=state();del s['countries']['ITA']['fuel_status'];del s['combat']['land_combat']['attacker']['front']
        info=information_from_parsed(s,'ITA')
        self.assertIsNone(info['resources']['fuel']['amount']);self.assertIsNone(info['battles'][0]['front_ids'])
        with self.assertRaises(ValueError): information_from_parsed(s,'ITA',previous={**info,'country':'GER'})
        with self.assertRaises(ValueError): information_from_parsed(s,'ITA',previous=info)

    def test_query_identity_scope_before_pagination_and_unknown(self):
        own=observed(); own['divisions'].insert(0,{'id':999,'country':'GER','location':10})
        identity={k:own[k] for k in IDENTITY}
        page=frozen_query(own,identity,{'collection':'units','limit':2})
        self.assertEqual([r['id'] for r in page['rows']],[1,2]);self.assertEqual(page['next_offset'],2)
        self.assertEqual(page['total'],32)
        ids=[]; offset=0
        while offset is not None:
            page=frozen_query(own,identity,{'collection':'units','offset':offset,'limit':7})
            ids.extend(r['id'] for r in page['rows']);offset=page['next_offset']
        self.assertEqual(len(ids),32);self.assertNotIn(999,ids)
        self.assertEqual(frozen_query(own,identity,{'collection':'equipment'})['availability'],'unknown')
        for key in IDENTITY:
            with self.assertRaises(ValueError): frozen_query(own,{**identity,key:'wrong'},{'collection':'units'})
        own['information_context']['country']='GER'
        with self.assertRaises(ValueError):frozen_query(own,identity,{'collection':'units'})

    def test_v1_v4_unchanged_new_context_and_phase_summary(self):
        own=observed(); bare=copy.deepcopy(own);del bare['information_context']
        for version in (NATIVE_BRIEF_V1,NATIVE_BRIEF_V2,NATIVE_BRIEF_V3,NATIVE_BRIEF_V4):
            self.assertEqual(versioned_native_brief(own,version),versioned_native_brief(bare,version))
        intent=information_brief(own,'intent');decision=information_brief(own,'decision')
        self.assertNotIn('divisions',intent);self.assertEqual(intent['action_options'],{})
        self.assertEqual(len(decision['action_options']['division.stop']),4)
        self.assertEqual(decision['query_index']['actions']['total'],len([a for rows in own['action_options'].values() for a in rows]))
        self.assertEqual(native_projection_schedule({'config':{'turn_limit':1},'native_projection_versions':[{'from_turn':1,'version':NATIVE_BRIEF_V5}]} )[0]['version'],NATIVE_BRIEF_V5)

    def test_optional_query_intent_then_one_final_result(self):
        own=observed();show=settings({'native_projection_version':NATIVE_BRIEF_V5,'action_limit':1,'step_hours':12},['AUS','ITA'])
        final={'country':'AUS','goal':'保存部队','plan':'依本国战斗调整','concealment':'','predictions':[]}
        samples=[({'queries':[{'collection':'units','limit':1}]},{'requested_model':CONFIG['model']}),
                 (final,{'requested_model':CONFIG['model']})]
        with tempfile.TemporaryDirectory() as folder,patch('model_trial.complete',side_effect=samples) as model:
            self.assertEqual(call_country(Path(folder),CONFIG,own,'intent',[],tags=['AUS','ITA'],show_config=show),final)
            self.assertEqual(model.call_count,2)
            self.assertEqual(call_country(Path(folder),CONFIG,own,'intent',[],tags=['AUS','ITA'],show_config=show),final)
            self.assertEqual(model.call_count,2)

    def test_direct_decision_needs_one_call(self):
        own=observed();show=settings({'native_projection_version':NATIVE_BRIEF_V5,'action_limit':1,'step_hours':12},['AUS','ITA'])
        response={'identity':{k:own[k] for k in IDENTITY},'actions':[],'reason':'维持部署'}
        with tempfile.TemporaryDirectory() as folder, patch('model_trial.complete',return_value=(response,{'requested_model':CONFIG['model']})) as model:
            call_country(Path(folder),CONFIG,own,'decision',[],tags=['AUS','ITA'],show_config=show)
            call_country(Path(folder),CONFIG,own,'decision',[],tags=['AUS','ITA'],show_config=show)
            self.assertEqual(model.call_count,1)
            self.assertFalse((Path(folder)/'model_calls/query_decision_AUS.json').exists())

    def test_fake_query_then_validated_decision_and_cache(self):
        own=observed();config=CONFIG;seen=[]
        def fake(config,messages):
            payload=json.loads(messages[1]['content']);seen.append(payload)
            if len(seen)==1: return {'queries':[{'collection':'actions','action_type':'division.stop','offset':20,'limit':1}]},{'requested_model':config['model']}
            candidate=payload['own_query_results']['results'][0]['rows'][0]
            return {'identity':payload['own_observation']['identity'],'actions':[candidate],'reason':'调整部署'},{'requested_model':config['model']}
        show=settings({'native_projection_version':NATIVE_BRIEF_V5,'action_limit':1,'step_hours':12},['AUS','ITA'])
        with tempfile.TemporaryDirectory() as folder,patch('model_trial.complete',side_effect=fake):
            result=call_country(Path(folder),config,own,'decision',[],tags=['AUS','ITA'],show_config=show)
            self.assertEqual(result['actions'][0]['args']['unit_id'],21)
            repeated=call_country(Path(folder),config,own,'decision',[],tags=['AUS','ITA'],show_config=show)
            self.assertEqual(result,repeated);self.assertEqual(len(seen),2)
            self.assertFalse(any('divisions' in p.get('own_observation',{}) for p in seen))
            from verify_native_campaign import audit_frozen_query
            from verify_campaign import Audit
            record=json.loads((Path(folder)/'model_calls/query_decision_AUS.json').read_text(encoding='utf-8'))
            audit=Audit(Path(folder));audit_frozen_query(audit,record,own,'query_decision_AUS','safe',NATIVE_BRIEF_V5)
            self.assertTrue(all(r['status']=='passed' for r in audit.checks))
            record['query_results']['results'][0]['rows'][0]['args']['unit_id']=999
            audit=Audit(Path(folder));audit_frozen_query(audit,record,own,'query_decision_AUS','tampered',NATIVE_BRIEF_V5)
            self.assertEqual(audit.checks[-1]['status'],'failed')


if __name__=='__main__': unittest.main()

