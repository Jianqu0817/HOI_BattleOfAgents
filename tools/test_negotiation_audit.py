"""Offline tamper checks for opt-in military prompts and post-clock progress."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from deployment_objectives import build_deployment_objectives
from showrunner import settings
from verify_native_campaign import Audit, audit_deployment_outcomes, audit_opt_in_player_guidance, audit_deployment_export


class NegotiationAuditTests(unittest.TestCase):
    def test_cooperation_three_round_replay_passes_full_player_and_host_audit(self):
        # Reuse the frozen, interrupted/resumed three-round fixture with only the
        # new opt-in varied; its stage assertions must use the opted-in text too.
        from test_micro_diplomacy import MicroDiplomacyTests
        from showrunner import micro_diplomacy_task
        fixture = MicroDiplomacyTests('test_three_round_host_asides_agenda_resume_and_full_audit')
        def opted_settings(value, tags):
            return settings({**value, 'cooperation_agenda': True}, tags)
        with patch('test_micro_diplomacy.settings', side_effect=opted_settings), \
             patch('test_micro_diplomacy.micro_diplomacy_task', side_effect=lambda n: micro_diplomacy_task(n, {'cooperation_agenda': True})):
            fixture.test_three_round_host_asides_agenda_resume_and_full_audit()

    def test_real_player_guidance_and_tampered_system_or_task(self):
        from model_trial import call_country, NATIVE_BRIEF_V6
        from test_native_proposals import proposal_observation
        from test_showrunner import CONFIG, intent
        own = proposal_observation('AUS')[0]
        own['management_native']['research_focus']['state']['ok'] = True
        from native_observation import _digest
        own.pop('observation_id')
        own['observation_id'] = _digest(own)
        show = settings({'micro_diplomacy': True, 'cooperation_agenda': True,
                         'native_projection_version': NATIVE_BRIEF_V6, 'active_player_tools': True,
                         'turn_agenda': True,
                         'deployment_objectives': {'AUS': [{'id': 'deploy', 'title': '部署', 'deadline': '1939.8.20.12',
                             'assignments': [{'division_id': 1, 'target_provinces': [123]}]}]},
                         'turn_agendas': {'AUS': {'deployment_objectives': [{'id': 'deployment.deploy'}]}}}, ['AUS'])
        from turn_agenda import build_turn_agenda
        show['turn_agendas'] = {'AUS': build_turn_agenda(own, show)}
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for phase in ('intent', 'diplomacy', 'decision'):
                def complete(config, messages):
                    if phase == 'intent':
                        return intent('AUS'), {}
                    if phase == 'diplomacy':
                        return {'country': 'AUS', 'message': '讨论支援'}, {}
                    identity = json.loads(messages[1]['content'])['own_observation']['identity']
                    return {**identity, 'actions': [], 'reason': '保持'}, {}
                with patch('model_trial.complete', side_effect=complete):
                    call_country(root, CONFIG, own, phase, [], tags=['AUS'], show_config=show,
                                 intent=intent('AUS') if phase != 'intent' else None)
                names = [phase + '_AUS'] + (['player_tools_AUS_1'] if phase == 'decision' else [])
                for name in names:
                    record = json.loads((root / 'model_calls' / (name + '.json')).read_text(encoding='utf-8'))
                    audit = Audit(root)
                    audit_opt_in_player_guidance(audit, record, own, show, ['AUS'], name)
                    self.assertTrue(audit.checks)
                    self.assertTrue(all(row['status'] == 'passed' for row in audit.checks), audit.checks)
                    for field in ('system', 'task') if phase != 'diplomacy' else ('system',):
                        changed = copy.deepcopy(record)
                        messages = changed.get('base_messages', changed['messages'])
                        if field == 'system':
                            messages[0]['content'] += 'SECRET_INJECTED_RULE'
                        else:
                            payload = json.loads(messages[1]['content'])
                            payload['task'] = payload['task'].replace('科研动作不能代替部署任务。', '')
                            messages[1]['content'] = json.dumps(payload, ensure_ascii=False)
                        audit = Audit(root)
                        audit_opt_in_player_guidance(audit, changed, own, show, ['AUS'], name)
                        self.assertTrue(any(row['status'] == 'failed' for row in audit.checks))
            from active_player_audit import audit_active_player
            calls = {path.stem: json.loads(path.read_text(encoding='utf-8')) for path in (root / 'model_calls').glob('*.json')}
            audit = Audit(root)
            self.assertTrue(audit_active_player(audit, root, 'AUS', CONFIG, show, own, own, calls, 'replay'), audit.checks)
            changed = copy.deepcopy(calls)
            first = changed['player_tools_AUS_1']
            messages = first.get('base_messages', first['messages'])
            payload = json.loads(messages[1]['content'])
            payload['task'] = payload['task'].replace('直接输出一个JSON对象', '调用平台function')
            messages[1]['content'] = json.dumps(payload, ensure_ascii=False)
            audit = Audit(root)
            self.assertFalse(audit_active_player(audit, root, 'AUS', CONFIG, show, own, own, changed, 'tampered'))

    def test_post_clock_outcomes_bind_capture_date_country_and_entire_result(self):
        from test_deployment_objectives import frozen, goals
        source = frozen()
        source['date'] = source['army']['military_source']['date'] = '1939.8.15.12'
        source['date_raw'] += 24
        show = {'deployment_objectives': goals()}
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); trial = root / 'trial'; after_dir = root / 'after_001'
            outcome = trial / 'deployment_outcomes' / 'GER.json'
            outcome.parent.mkdir(parents=True)
            after = {'manifest': {'date_raw': source['date_raw']}, 'observations': {'GER': source}}
            original = {'country': 'GER', 'date': source['date'], 'source_capture': str(after_dir.resolve()),
                        'objectives': build_deployment_objectives(source, goals())}
            def audit_record(record, capture=after):
                outcome.write_text(json.dumps(record), encoding='utf-8')
                audit = Audit(root)
                audit_deployment_outcomes(audit, trial, after_dir, capture, ['GER'], show, 'turn')
                return audit
            self.assertEqual(audit_record(original).checks[-1]['status'], 'passed')
            event = {'kind': 'deployment_progress', 'country': 'GER', 'visibility': 'private', 'data': original,
                     'text': '\n'.join(row['title'] + '：' + row['status'] + '（' + row['date'] + '）'
                                      for row in original['objectives']),
                     'source': {'file': 'trial/deployment_outcomes/GER.json', 'json_pointer': ''}}
            audit = Audit(root)
            audit_deployment_export(audit, trial, {'events': [event]}, show, 'episode')
            self.assertEqual(audit.checks[-1]['status'], 'passed')
            for key, value in [('visibility', 'public'), ('country', 'ITA'), ('data', {}), ('text', 'completed')]:
                changed = copy.deepcopy(event); changed[key] = value
                audit = Audit(root)
                audit_deployment_export(audit, trial, {'events': [changed]}, show, 'episode')
                self.assertEqual(audit.checks[-1]['status'], 'failed', key)
            for field in ('country', 'date', 'source_capture', 'objectives', 'extra'):
                record = copy.deepcopy(original)
                if field == 'objectives': record[field][0]['status'] = 'completed'
                elif field == 'extra': record['extra'] = 'not permitted'
                else: record[field] = 'wrong'
                self.assertEqual(audit_record(record).checks[-1]['status'], 'failed', field)
            capture = copy.deepcopy(after); capture['manifest']['date_raw'] += 1
            self.assertEqual(audit_record(original, capture).checks[-1]['status'], 'failed')
            outcome.unlink()
            audit = Audit(root)
            audit_deployment_outcomes(audit, trial, after_dir, after, ['GER'], show, 'missing')
            self.assertEqual(audit.checks[-1]['status'], 'missing')
            for legacy in ({}, {'deployment_objectives': {}}):
                audit = Audit(root)
                audit_deployment_outcomes(audit, trial, after_dir, None, ['GER'], legacy, 'legacy')
                audit_opt_in_player_guidance(audit, {}, {}, legacy, ['GER'], 'legacy')
                self.assertEqual(audit.checks, [])


if __name__ == '__main__': unittest.main()
