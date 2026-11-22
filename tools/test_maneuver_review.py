"""The actual decision/query path retains exact executable orders and observed history."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from model_trial import NATIVE_BRIEF_V6, call_country, own_history
from native_game import NativeGame
from native_information import frozen_query, information_brief
from native_observation import build_observation
from native_turn import GROUP_KIND
from showrunner import settings
from test_native_groups import CAP
import test_native_observation as front_fixture
from test_showrunner import CONFIG


def front():
    raw, state, context = front_fixture.NativeObservationTests().war_front()
    raw['native_order_capabilities'] = {**CAP, 'army_redeploy': NativeGame.group_capabilities(CAP)}
    return build_observation('AUS', raw, 'm', 1, {}, state=state, map_context=context, move_limit=24, maneuver_review=True)


class ManeuverTests(unittest.TestCase):
    def test_actions_stay_copyable_across_pages_and_active_or_single_request(self):
        observed = front()
        show = settings({'native_projection_version': NATIVE_BRIEF_V6, 'maneuver_review': True}, ['AUS', 'ITA'])
        groups = observed['action_options'][GROUP_KIND]
        chosen = groups[0]
        query = {'collection': 'actions', 'action_type': GROUP_KIND, 'ids': [chosen['id']]}
        legacy = information_brief(observed)
        self.assertNotIn('move_context', legacy)
        self.assertNotIn('move_units', frozen_query(observed, legacy['identity'], query))
        for active in (True, False):
            payloads = []
            def answer(config, messages):
                payload = json.loads(messages[1]['content'])
                payloads.append(payload)
                own = payload['own_observation']
                if len(payloads) == 1:
                    single = own['action_options']['division.move'][0]
                    note = next(r for r in own['move_context'] if r['action_id'] == single['id'])
                    self.assertEqual(note['source']['state_name'], 'Home')
                    self.assertEqual(note['target']['controller'], 'ITA')
                    self.assertEqual(note['purpose'], 'attack_confirmed_enemy')
                    return {'queries': [query]}, {'requested_model': CONFIG['model']}
                result = ((payload['own_tool_history'][0]['results']['queries'] if active else payload['own_query_results'])['results'][0])
                self.assertEqual(result['rows'], [chosen])
                note, = result['move_context']
                self.assertEqual(note['unit_ids'], [r['unit_id'] for r in chosen['args']['units']])
                self.assertEqual([r['id'] for r in result['move_units']], note['unit_ids'])
                self.assertEqual(note['target']['state_name'], 'Enemy')
                return {**own['identity'], 'actions': [chosen], 'reason': '向所选省移动'}, {'requested_model': CONFIG['model']}
            with tempfile.TemporaryDirectory() as temp, patch('model_trial.complete', side_effect=answer):
                decision = call_country(Path(temp), CONFIG, observed, 'decision', [], tags=['AUS','ITA'],
                                        show_config={**show, 'active_player_tools': active})
                self.assertEqual(decision['actions'], [chosen])
                from verify_campaign import Audit
                from active_player_audit import audit_active_player
                from native_proposal_audit import audit_derived_record
                root = Path(temp)
                calls = {p.stem: json.loads(p.read_text('utf-8')) for p in (root/'model_calls').glob('*.json')}
                audit = Audit(root)
                if active:
                    self.assertTrue(audit_active_player(audit, root, 'AUS', CONFIG, {**show, 'active_player_tools': True},
                                                        observed, observed, calls, 'maneuver'), audit.checks)
                else:
                    self.assertTrue(audit_derived_record(audit, 'query_decision_AUS', calls['query_decision_AUS'],
                                                         calls, observed, 'maneuver', maneuver_review=True), audit.checks)
        later = {'collection':'actions', 'action_type':'division.move', 'offset':5, 'limit':1}
        page = frozen_query(observed, legacy['identity'], later, maneuver_review=True)
        self.assertEqual(page['move_context'][0]['action_id'], page['rows'][0]['id'])
        self.assertEqual(page['move_context'][0]['target']['province'], page['rows'][0]['args']['target'])
        self.assertIsNotNone(page['move_context'][0]['target']['state_name'])

    def test_v2_maneuver_resume_keeps_original_four_queries_and_delivers_only_three(self):
        from native_information import query_bundle
        from native_proposal_audit import audit_derived_record
        from verify_campaign import Audit

        observed = front()
        show = settings({'native_projection_version':NATIVE_BRIEF_V6, 'maneuver_review':True,
                         'private_player_reviews':True, 'private_review_scope':'maneuver','player_change_review':True,
                         'command_review_version':'v2'}, ['AUS','ITA'])
        queries = [{'collection':'battles','province_id':549}, {'collection':'units','province_id':549},
                   {'collection':'units','ids':[11,7,21,4,4604,8496,10018]},
                   {'collection':'equipment','limit':50}]
        # The normal query contract remains bounded; only the v2 field adapter
        # projects an over-limit reply into explicit executed and skipped entries.
        with self.assertRaisesRegex(ValueError, 'at most three'):
            query_bundle(observed, queries)

        seen = []
        def answer(config, messages):
            payload = json.loads(messages[1]['content'])
            seen.append(payload)
            if 'own_query_results' not in payload:
                return {'queries': queries}, {'requested_model': CONFIG['model']}
            bundle = payload['own_query_results']
            self.assertEqual(bundle['requests'], queries[:3])
            self.assertEqual(bundle['not_executed'], queries[3:])
            self.assertEqual([r['collection'] for r in bundle['results']], ['battles','units','units'])
            self.assertIn('不代表查询无结果', bundle['notice'])
            return {**payload['own_observation']['identity'], 'actions':[], 'reason':'保持部署'}, {'requested_model':CONFIG['model']}

        with tempfile.TemporaryDirectory() as temp, patch('model_trial.complete', side_effect=answer) as model:
            root = Path(temp)
            kwargs = dict(tags=['AUS','ITA'], show_config=show)
            decision = call_country(root, CONFIG, observed, 'decision', [], **kwargs)
            path = root/'model_calls/native_request_AUS.json'
            original = path.read_bytes()
            calls = {p.stem:json.loads(p.read_text('utf-8')) for p in path.parent.glob('*.json')}
            self.assertEqual(calls['native_request_AUS']['response'], {'queries':queries})
            self.assertEqual(calls['query_decision_AUS']['queries'], queries)
            self.assertTrue(audit_derived_record(Audit(root), 'query_decision_AUS', calls['query_decision_AUS'],
                                                 calls, observed, 'test', show=show))
            tampered = copy.deepcopy(calls['query_decision_AUS'])
            tampered['query_results'].pop('not_executed')
            self.assertFalse(audit_derived_record(Audit(root), 'query_decision_AUS', tampered,
                                                  calls, observed, 'test', show=show))
            # Rebuild the derived receipt; both provider calls are reused on resume.
            (path.parent/'query_decision_AUS.json').unlink()
            self.assertEqual(call_country(root, CONFIG, observed, 'decision', [], **kwargs), decision)
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(model.call_count, 2)
            self.assertEqual(len(seen), 2)

    def test_review_after_repeated_holds_joins_real_receipt_to_present_unit_states(self):
        observed = front()
        selected = observed['action_options'][GROUP_KIND][0]
        ids = [r['unit_id'] for r in selected['args']['units']]
        target = selected['args']['target']
        history = []
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            for folder in ('observations','private_decisions','private_intents'):
                (root/folder).mkdir()
            for turn_id in range(1, 5):
                old = {**observed, 'turn_id':turn_id, 'recent_history':history}
                decision = {**information_brief(old)['identity'], 'actions':[selected] if turn_id==1 else [], 'reason':'继续原计划'}
                cases = {'observations/AUS.json':old, 'private_decisions/AUS.json':decision,
                    'private_intents/AUS.json':{'country':'AUS','goal':'牵制','plan':'观察部队路径','concealment':'','predictions':[]},
                    'public_diplomacy.json':[], 'decision_result.json':{'show':{'maneuver_review':True}}}
                for path, item in cases.items():
                    (root/path).write_text(json.dumps(item), encoding='utf-8')
                result = {'match_id':'m','turn_id':turn_id,'requests':{'AUS':decision},'final_save':{'parsed_date':'later'},
                     'actions':[{'country':'AUS','action':selected,'status':'applied','effect_status':'ordered',
                                 'verification':{'observations':{'units':[{'unit_id':i,'province':20,'path':[target]} for i in ids]}}}] if turn_id==1 else []}
                history = own_history(root,result,'AUS')
        now = copy.deepcopy(observed)
        now['recent_history']=history
        unit = next(r for r in now['divisions'] if r['id']==ids[0])
        unit.update(location=20,path=[target],combat_status='attacking')
        last = information_brief(now, maneuver_review=True)['maneuver_review']
        self.assertEqual(last['last_decision_turn'],4)
        self.assertEqual(last['previous_policy']['goal'],'牵制')
        self.assertEqual(last['last_maneuver']['turn_id'],1)
        order, = last['last_maneuver']['orders']
        self.assertEqual(order['unit_ids'], ids)
        self.assertEqual(order['receipt']['effect_status'],'ordered')
        self.assertEqual(len(order['receipt']['readback']),len(ids))
        self.assertEqual(order['target_now']['controller'],'ITA')
        self.assertEqual(last['units_now'][0]['combat_status'],'attacking')
        self.assertEqual(last['units_now'][0]['location'],20)
        self.assertNotIn('maneuver_review',information_brief(now,'diplomacy',maneuver_review=True))
        now['recent_history'][-1]['maneuver_anchor']['country']='ITA'
        with self.assertRaisesRegex(ValueError,'another country'):
            information_brief(now,maneuver_review=True)


if __name__ == '__main__':
    unittest.main()
