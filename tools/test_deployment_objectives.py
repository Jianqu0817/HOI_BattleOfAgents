import copy
import json
from pathlib import Path
import unittest

from deployment_objectives import build_deployment_objectives, validate_deployment_objectives, _date
from turn_agenda import build_turn_agenda, _at
from active_player import prompt_contract, complete_active_turn


CAPTURE = Path('D:/DS_workspace/IRON-recording/runs/campaigns/axis_fresh1939_20261113_take2/initial_capture/observations.json')


def goals():
    return {'GER': [{'id': 'polish_border', 'title': '德波边境部署准备', 'deadline': '1939.8.20.12',
                     'assignments': [{'division_id': 4, 'target_provinces': [9252, 11260]},
                                     {'division_id': 6, 'target_provinces': [479, 9457]}]}],
            'ITA': [{'id': 'alpine_defense', 'title': '法意阿尔卑斯防御', 'deadline': '1939.8.20.12',
                     'assignments': [{'division_id': 1642, 'target_provinces': [611, 6780]}]}]}


def frozen():
    # Exact own-unit positions/path and source date from initial_capture, reduced
    # to the fields used by this pure evaluator so tests also run off-machine.
    return {'country': 'GER', 'date': '1939.8.14.12', 'date_raw': 60791051, 'turn_id': 1,
            'divisions': [{'id': 4, 'location': 6521, 'path': []}, {'id': 6, 'location': 6488, 'path': []}],
            'army': {'military_availability': 'available', 'military_source': {
                'kind': 'matching_text_save', 'date': '1939.8.14.12'}},
            'management_native': {'research_focus': {'state': {'ok': True, 'country': 'GER',
                'date_raw': 60791051, 'slots': [{'slot_id': 0, 'technology': '-'}], 'current_focus': '-'}}}}


class DeploymentTests(unittest.TestCase):
    def test_save_hour_24_and_cross_day_deadline(self):
        config = goals(); config['GER'][0]['deadline'] = '1939.8.20.24'
        validate_deployment_objectives(config)
        source = frozen()
        for date, overdue in [('1939.8.20.23', False), ('1939.8.20.24', False), ('1939.8.21.1', True)]:
            source['date'] = source['army']['military_source']['date'] = date
            row = build_deployment_objectives(source, config)[0]
            self.assertEqual(row['overdue'], overdue)
        for before, after in [('1939.8.20.24', '1939.8.21.1'), ('1939.12.31.24', '1940.1.1.1'),
                              ('1940.2.28.24', '1940.3.1.1')]:
            self.assertEqual(_date(after) - _date(before), 1)
        for invalid in ['1939.8.20.0', '1939.8.20.25', '1940.2.29.1']:
            config['GER'][0]['deadline'] = invalid
            with self.assertRaises(ValueError): validate_deployment_objectives(config)
            with self.assertRaises(ValueError): _date(invalid)

    def test_private_priority_deadline_and_exact_evidence(self):
        source = frozen(); before = copy.deepcopy(source)
        result = build_turn_agenda(source, {'deployment_objectives': goals()})
        row = result['deployment_objectives'][0]
        self.assertEqual(row['status'], 'pending')
        self.assertEqual(row['deadline'], '1939.8.20.12')
        self.assertEqual(result['priority_items'][0]['id'], 'deployment.polish_border')
        self.assertIn('research.idle_slots', [r['id'] for r in result['alerts']])
        self.assertNotIn('alpine_defense', json.dumps(result))
        for e in row['evidence']:
            self.assertEqual(_at(source, e['pointer']), e['value'])
        self.assertEqual(source, before)

    def test_route_arrival_and_completion_are_distinct(self):
        source = frozen()
        source['divisions'][0]['path'] = [9252, 11260]
        row = build_deployment_objectives(source, goals())[0]
        self.assertEqual(row['assignments'][0]['status'], 'in_transit')
        self.assertTrue(row['assignments'][0]['continuing_order'])
        self.assertNotEqual(row['status'], 'completed')
        for u, p in zip(source['divisions'], [9252, 479]): u.update(location=p, path=[])
        self.assertEqual(build_deployment_objectives(source, goals())[0]['status'], 'completed')
        source['divisions'][0]['path'] = [6521]
        self.assertEqual(build_deployment_objectives(source, goals())[0]['status'], 'arrived')

    def test_missing_or_unbound_evidence_never_completes(self):
        source = frozen()
        for u, p in zip(source['divisions'], [9252, 479]): u.update(location=p, path=[])
        source['army']['military_availability'] = 'unavailable'
        self.assertEqual(build_deployment_objectives(source, goals())[0]['status'], 'unknown')
        source = frozen(); source['divisions'].pop()
        self.assertEqual(build_deployment_objectives(source, goals())[0]['status'], 'unknown')
        for patch in ['country', 'date']:
            source = frozen()
            if patch == 'country': source['divisions'][0]['logical_country'] = 'ITA'
            else: source['army']['military_source']['date'] = '1939.8.13.12'
            with self.assertRaises(ValueError): build_deployment_objectives(source, goals())
        source = frozen(); source['army']['military_source']['country'] = 'ITA'
        with self.assertRaises(ValueError): build_deployment_objectives(source, goals())

    def test_deadline_is_report_not_forced_failure_or_score(self):
        source = frozen(); source['date'] = '1939.8.21.12'
        source['army']['military_source']['date'] = source['date']
        row = build_deployment_objectives(source, goals())[0]
        self.assertTrue(row['overdue']); self.assertEqual(row['status'], 'pending')
        self.assertNotIn('score', row)
        for u, p in zip(source['divisions'], [9252, 479]): u.update(location=p, path=[])
        row = build_deployment_objectives(source, goals())[0]
        self.assertEqual(row['status'], 'completed')
        self.assertEqual(row['deadline_status'], 'completion_time_unknown')

    def test_config_validation_and_no_opt_in_compatibility(self):
        self.assertEqual(validate_deployment_objectives(None), {})
        self.assertEqual(build_turn_agenda(frozen()), build_turn_agenda(frozen(), {}))
        self.assertNotIn('deployment_objectives', build_turn_agenda(frozen()))
        with self.assertRaises(ValueError): validate_deployment_objectives(goals(), ['GER'])
        for field, value in [('deadline', 'bad'), ('assignments', [])]:
            config = goals(); config['GER'][0][field] = value
            with self.assertRaises(ValueError): validate_deployment_objectives(config)

    def test_real_frozen_examples(self):
        if not CAPTURE.exists(): self.skipTest('Recording fixture unavailable')
        captures = json.loads(CAPTURE.read_text(encoding='utf-8'))
        for tag in ('GER', 'ITA'):
            row = build_turn_agenda(captures[tag], {'deployment_objectives': goals()})['deployment_objectives'][0]
            self.assertEqual(row['country'], tag); self.assertEqual(row['status'], 'pending')
            self.assertTrue(all(a['path'] == [] for a in row['assignments']))
            for e in row['evidence']: self.assertEqual(_at(captures[tag], e['pointer']), e['value'])

    def test_prompt_and_tool_loop_preserve_private_goal(self):
        import tempfile
        show = {'active_player_tools': True, 'deployment_objectives': goals()}
        self.assertIn('不重复下令', prompt_contract(show))
        self.assertNotIn('截止日期', prompt_contract({'active_player_tools': True}))
        calls = []
        initial_agenda = build_turn_agenda(frozen(), show)
        def complete(directory, label, config, messages, *args):
            calls.append(json.loads(messages[1]['content']))
            if len(calls) == 1:
                return {'response': {'proposals': [{'type': 'research.select', 'args': {'slot_id': 0, 'technology': 'tools'}}]}}
            return {'response': {'actions': [], 'reason': '继续部署'}}
        def build(directory, tag, proposals, own):
            refreshed = copy.deepcopy(own)
            refreshed['divisions'][0]['path'] = [9252]
            return {'observation': refreshed, 'results': {'proposals': proposals, 'results': []}}
        with tempfile.TemporaryDirectory() as tmp:
            complete_active_turn(tmp, 'decision', {}, [{'role':'system','content':''},
                {'role':'user','content':json.dumps({'task':'决定', 'own_turn_agenda':initial_agenda})}],
                frozen(), show, build, None,
                complete=complete, project=lambda data, phase: {'country':data['country']},
                targets=lambda data: {}, fit=lambda messages: messages)
        agenda = calls[0]['own_turn_agenda']
        self.assertEqual(agenda, initial_agenda)
        self.assertEqual(agenda['deployment_objectives'][0]['id'], 'deployment.polish_border')
        self.assertEqual(calls[1]['own_turn_agenda']['deployment_objectives'][0]['assignments'][0]['status'], 'in_transit')
        self.assertTrue(all('turn_agenda' not in call['own_observation'] for call in calls))
        self.assertNotIn('alpine_defense', json.dumps(calls))

    def test_tool_and_final_stage_prompts_and_legacy_unchanged(self):
        import tempfile
        from unittest.mock import patch
        base_task = '外交结束。提交密封决定；只复制候选，不自行拼参数。最多6个动作。'
        notice = '只复制已取得候选。'
        for opt_in in (False, True):
            calls = []
            show = {'active_player_tools': True, 'player_tool_rounds': 2}
            if opt_in: show['deployment_objectives'] = goals()
            def complete(directory, label, config, messages, *args):
                calls.append(json.loads(messages[1]['content']))
                return {'response': {'queries': [{'collection': 'catalog'}]} if len(calls) < 3 else
                        {'actions': [], 'reason': '复核部署'}}
            with tempfile.TemporaryDirectory() as tmp, patch('native_information.query_bundle', return_value={}):
                complete_active_turn(tmp, 'decision', {}, [{'role':'system','content':'国家私有'},
                    {'role':'user','content':json.dumps({'task':base_task})}], frozen(), show, None, None,
                    complete=complete, project=lambda data, phase: {'action_menu_notice':notice},
                    targets=lambda data: {}, fit=lambda messages: messages)
            if opt_in:
                first, final = calls[0]['task'], calls[-1]['task']
                self.assertTrue(first.startswith('当前是活动工具阶段'))
                self.assertIn('本条回复二选一', first)
                self.assertIn('不需要也不依赖平台function工具', first)
                self.assertIn('只约束最终actions', first)
                self.assertIn('可同批查询与提议', first)
                self.assertTrue(final.startswith('当前工具阶段已结束。只回复最终密封JSON'))
                self.assertIn('不要返回queries、proposals或coach_questions', final)
                self.assertNotIn('本条回复二选一', final)
                self.assertTrue(all(base_task in call['task'] for call in calls))
                self.assertNotIn('alpine_defense', json.dumps(calls))
                self.assertIn('仅适用于最终actions', calls[0]['own_observation']['action_menu_notice'])
            else:
                self.assertEqual(calls[0]['task'], base_task + ' 可继续查询、咨询攻略或提交本轮的一批候选提议；已足够就直接提交最终密封决定。')
                self.assertEqual(calls[-1]['task'], base_task + ' 工具阶段结束，现在提交最终密封决定，不返回工具请求。')
                self.assertTrue(all(call['own_observation']['action_menu_notice'] == notice for call in calls))
                self.assertTrue(all('own_turn_agenda' not in call for call in calls))


class MarchSupportTests(unittest.TestCase):
    def test_moving_goal_reviews_real_own_discovery_without_orders(self):
        source = frozen()
        source['divisions'][0]['path'] = [9252]
        source['information_context'] = {'country':'GER', 'date':source['date'],
            'air_execution':[{'id':42, 'type':0, 'active':False}],
            'logistics':{'country':'GER', 'date':source['date'], 'query_collections':{
                'railways':[{'country':'GER', 'province_id':6521, 'availability':'decoded',
                             'edges':[{'neighbor_id':9252, 'level':1}], 'bottleneck':None},
                            {'country':'ITA', 'province_id':6521, 'secret':'other country'}]}}}
        before = copy.deepcopy(source)
        agenda = build_turn_agenda(source, {'deployment_objectives':goals(), 'march_support':True})
        rows = {r['domain']:r for r in agenda['march_support']}
        self.assertEqual(rows['air']['status'], 'needs_review')
        self.assertEqual(rows['motorization']['status'], 'unknown')
        self.assertEqual(rows['construction']['status'], 'needs_review')
        self.assertEqual(rows['construction']['benefit_status'], 'unknown')
        self.assertNotIn('secret', json.dumps(rows))
        self.assertNotIn('actions', rows['construction'])
        self.assertIn('march_support.air', [r['id'] for r in agenda['priority_items']])
        self.assertEqual(source, before)

    def test_no_opt_in_or_no_in_transit_remains_legacy(self):
        source = frozen()
        show = {'deployment_objectives':goals()}
        self.assertNotIn('march_support', build_turn_agenda(source, dict(show, march_support=True)))
        source['divisions'][0]['path'] = [9252]
        self.assertNotIn('march_support', build_turn_agenda(source, show))
        for value in ('yes', 1, None):
            with self.assertRaises(ValueError):
                prompt_contract({'active_player_tools':True, 'march_support':value})
        text = prompt_contract({'active_player_tools':True, 'march_support':True})
        self.assertIn('至少主动检查', text)
        self.assertIn('没有证据先按需query', text)

    def test_real_moving_observation_uses_registered_collections(self):
        path = Path('D:/DS_workspace/IRON-recording/runs/campaigns/axis_muster1939_20261114_take4/captures/after_001/observations.json')
        if not path.exists(): self.skipTest('Recording fixture unavailable')
        source = json.loads(path.read_text(encoding='utf-8'))['GER']
        agenda = build_turn_agenda(source, {'deployment_objectives':goals(), 'march_support':True})
        self.assertEqual(len(agenda['march_support']), 3)
        self.assertTrue(any(r['discovered_objects'] for r in agenda['march_support']))


if __name__ == '__main__': unittest.main()
