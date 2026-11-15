"""v6 audit refuses rehashed candidates without their captured-state/build chain."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from model_trial import call_country, NATIVE_BRIEF_V6
from native_game import NativeGame
from native_observation import IDENTITY, merge_proposal_candidates
from native_proposals import build_player_proposals
from native_proposal_audit import audit_derived_record, audit_proposal_revision
from showrunner import settings
from test_native_proposals import proposal_observation, army_build_receipt
from test_showrunner import CONFIG
from verify_campaign import Audit


class ProposalAuditTests(unittest.TestCase):
    def test_campaign_proposals_do_not_reuse_native_ids_across_frozen_observations(self):
        from native_campaign import campaign_proposal_handler
        from native_observation import _digest
        from test_native_proposals import CampaignProposalGame
        class ProcessCache(CampaignProposalGame):
            def __init__(self, journal):
                super().__init__(journal); self.native_ids = {}
            def call(self, op, payload='', *, request_id):
                previous = self.native_ids.setdefault(request_id, (op, payload))
                if previous != (op, payload): raise RuntimeError('process-wide native request collision')
                return super().call(op, payload, request_id=request_id)
        own, raw = proposal_observation()
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); game = ProcessCache(root / 'journals')
            capture = {'manifest': {'restored_country': 'AUS'}, 'snapshots': {'AUS': raw}}
            for index in (1, 2):
                base = copy.deepcopy(own); base['match_id'] = 'campaign-' + str(index)
                base['observation_id'] = _digest({k:v for k,v in base.items() if k != 'observation_id'})
                targets = [{'type':'focus.select','args':{'focus':'focus_' + str(index)}}]
                handler = campaign_proposal_handler(game, capture, root / str(index), 1, ['AUS', 'ITA'])
                result = handler(root / str(index), 'AUS', targets, base)
                self.assertEqual(result['results']['status'], 'built')
                handler(root / str(index), 'AUS', targets, base)
            build_ids = [rid for rid in game.native_ids if rid.endswith('.build')]
            self.assertEqual(len(build_ids), 2)
            self.assertTrue(all(len(rid) <= 64 for rid in build_ids))

    def test_interrupted_build_resume_preserves_resource_conflicts(self):
        from test_native_proposals import ProposalGame
        own, raw = proposal_observation(native_construction=True)
        targets = [{'type': 'research.select', 'args': {'slot_id': 2, 'technology': 'construction2'}},
                   {'type': 'research.select', 'args': {'slot_id': 2, 'technology': 'construction3'}},
                   {'type': 'construction.remove', 'args': {'line_handle': '0x300000010', 'amount': 1}}]
        with tempfile.TemporaryDirectory() as folder:
            trial = Path(folder); game = ProposalGame(trial / 'journals')
            context = {'base_observation': own, 'native_snapshot': raw}
            result = build_player_proposals(game, trial, 'AUS', targets, own,
                                           request_prefix='prop.t001.AUS', audit_context=context)
            result.update(status='building', results=result['results'][:1], build_receipts=result['build_receipts'][:1])
            (trial / 'native_proposals/AUS.json').write_text(json.dumps(result), encoding='utf-8')
            game.calls.clear()
            resumed = build_player_proposals(game, trial, 'AUS', targets, own,
                                            request_prefix='prop.t001.AUS', audit_context=context)
            self.assertEqual([row['status'] for row in resumed['results']], ['built', 'rejected', 'built'])
            self.assertIn('conflicts', resumed['results'][1]['reason'])
            self.assertEqual(len(game.calls), 1)

    def test_full_player_audit_counts_only_provider_calls_and_uses_phase_scoped_briefs(self):
        from datetime import datetime, timezone
        from itertools import count
        from model_trial import decide
        from test_showrunner import intent
        from verify_native_campaign import audit_players
        sequence = count(1)
        show = settings({'native_projection_version': NATIVE_BRIEF_V6, 'action_limit': 1,
                         'referee_model': CONFIG}, ['AUS', 'ITA'])
        fixtures = {tag: proposal_observation(tag) for tag in ('AUS', 'ITA')}
        observed = {tag: pair[0] for tag, pair in fixtures.items()}
        def complete(config, messages):
            payload = json.loads(messages[1]['content'])
            if 'countries' in payload and 'rules' in payload:
                result = {'reviews': [{'country': row['country'], 'request_sha256': row['request_sha256'],
                                      'approved': True, 'reason': 'exact'} for row in payload['countries']]}
            else:
                own = payload['own_observation']; tag = own['identity']['country']
                if own['phase'] == 'intent': result = intent(tag)
                elif own['phase'] == 'diplomacy': result = {'country': tag, 'message': '稳住边境。'}
                elif own['phase'] == 'private': result = {'country': tag, 'to': None, 'message': ''}
                elif tag == 'AUS' and 'own_query_results' not in payload:
                    result = {'queries': [{'collection': 'units', 'limit': 1}],
                              'proposals': [{'type': 'focus.select', 'args': {'focus': 'AUS_focus'}}]}
                else: result = {**own['identity'], 'actions': payload.get('own_proposal_results', {}).get('accepted_candidates', []), 'reason': '保持命令'}
            stamp = datetime.now(timezone.utc).isoformat()
            return result, {'requested_model': config['model'], 'returned_model': config['model'],
                            'response_id': 'fixture-' + str(next(sequence)), 'started_at': stamp, 'ended_at': stamp,
                            'usage': {'prompt_tokens': 10, 'completion_tokens': 10, 'total_tokens': 20}, 'elapsed_seconds': .01}
        with tempfile.TemporaryDirectory() as folder, patch('model_trial.complete', side_effect=complete):
            trial = Path(folder); (trial / 'observations').mkdir()
            for tag, own in observed.items():
                (trial / 'observations' / (tag + '.json')).write_text(json.dumps(own), encoding='utf-8')
            from native_campaign import campaign_proposal_handler
            from test_native_proposals import CampaignProposalGame
            handler = campaign_proposal_handler(CampaignProposalGame(trial / 'journals'),
                {'manifest': {'restored_country': 'AUS'}, 'snapshots': {tag: pair[1] for tag, pair in fixtures.items()}},
                trial, 1, ['AUS', 'ITA'])
            decide(trial, CONFIG, ['AUS', 'ITA'], communication_rounds=2, private_diplomacy=True, show_config=show,
                   proposal_handler=handler)
            observed = {tag: json.loads((trial / 'observations' / (tag + '.json')).read_text(encoding='utf-8')) for tag in observed}
            result = json.loads((trial / 'decision_result.json').read_text(encoding='utf-8'))
            audit = Audit(trial)
            config = {'countries': ['AUS', 'ITA'], 'communication_rounds': 2, 'model': CONFIG, 'show': show}
            audit_players(audit, trial, config, observed, result, 'v6', projection_version=NATIVE_BRIEF_V6)
            self.assertFalse([row for row in audit.checks if row['status'] != 'passed'])

    def test_reconstruction_binds_targets_guards_and_actual_native_receipts(self):
        own, raw = proposal_observation(native_construction=True)
        # The real native_control_v1 wire contract calls this field "tag".
        raw['control']['state']['tag'] = raw['control']['state'].pop('country')
        identity = {'pid': 123, 'creation_time': 456}
        targets = [{'type': 'research.select', 'args': {'slot_id': 2, 'technology': 'construction2'}},
                   {'type': 'division.move', 'args': {'unit_id': 7, 'target': 11}},
                   {'type': 'construction.remove', 'args': {'line_handle': '0x300000010', 'amount': 1}}]
        journals = {}

        class Recorded(NativeGame):
            def country_status(self, country, *, request_id):
                return copy.deepcopy(raw['control'])

            def call(self, op, payload='', *, request_id):
                result = {'constructed_verified': True, 'can_execute': True, 'posted': False}
                if op == 'native_army_v1':
                    words = payload.split()
                    result = army_build_receipt(words[0].removeprefix('build_'), int(words[3]), int(words[4]),
                                                [] if words[5] == '-' else list(map(int, words[5].split(','))), int(words[1]))
                journals[request_id] = {'intent': {**identity, 'operation': op, 'payload': payload, 'request_id': request_id},
                    'receipt': {'id': request_id, 'ok': True, 'thread_id': 4, 'main_thread_id': 4, 'result': result}}
                return result

        with tempfile.TemporaryDirectory() as folder:
            trial = Path(folder)
            game = object.__new__(Recorded)
            game.journal = trial / 'journals'
            game.journal.mkdir()
            record = build_player_proposals(game, trial, 'AUS', targets, own, request_prefix='prop.t001.AUS',
                audit_context={'base_observation': own, 'native_snapshot': raw})
            proposed = merge_proposal_candidates(own, record)
            record.update(proposed_observation=proposed, proposed_identity={key: proposed[key] for key in IDENTITY},
                revision={'base_observation_id': own['observation_id'], 'proposed_observation_id': proposed['observation_id'],
                          'added_candidate_ids': proposed['proposal_revision']['added_candidate_ids']})
            (trial / 'native_proposals/base').mkdir()
            (trial / 'native_proposals/base/AUS.json').write_text(json.dumps(own), encoding='utf-8')
            (trial / 'model_calls').mkdir()
            source = {'response': {'proposals': targets}}
            (trial / 'model_calls/native_request_AUS.json').write_text(json.dumps(source), encoding='utf-8')
            for change in (None, 'opcode', 'payload', 'foreign_process', 'receipt', 'missing_journal',
                           'guard', 'caps', 'revision', 'source_target', 'snapshot',
                           'army_date', 'army_handle', 'army_posted'):
                altered, js, snap, model = copy.deepcopy(record), copy.deepcopy(journals), copy.deepcopy(raw), copy.deepcopy(source)
                first = js['prop.t001.AUS.p01.build']
                if change == 'opcode': first['intent']['operation'] = 'other'
                if change == 'payload': first['intent']['payload'] += ' forged'
                if change == 'foreign_process': first['intent']['pid'] = 999
                if change == 'receipt': first['receipt']['result']['can_execute'] = False
                if change == 'missing_journal': js.clear()
                if change in ('army_date', 'army_handle', 'army_posted'):
                    army_result = js['prop.t001.AUS.p02.build']['receipt']['result']
                    if change == 'army_date': army_result['date_raw'] += 1
                    if change == 'army_handle': army_result['before'][0]['handle'] = '0x800000033'
                    if change == 'army_posted': army_result['posted'] = True
                if change == 'guard': altered['results'][0]['candidate']['args']['expected_technology'] = 'forged'
                if change == 'caps': altered['base_observation']['management_native']['research_focus']['capabilities']['ready'] = False
                if change == 'revision': altered['revision']['base_observation_id'] = 'forged'
                if change == 'source_target': model['response']['proposals'][0]['args']['technology'] = 'other'
                if change == 'snapshot': snap['control']['state']['date_raw'] = 101
                (trial / 'native_proposals/AUS.json').write_text(json.dumps(altered), encoding='utf-8')
                (trial / 'model_calls/native_request_AUS.json').write_text(json.dumps(model), encoding='utf-8')
                audit = Audit(trial)
                base = audit_proposal_revision(audit, trial, proposed, snap, js, identity, 'test')
                self.assertEqual(audit.checks[-1]['status'], 'passed' if change is None else 'failed', (change, audit.checks))
                if change is None: self.assertEqual(base, own)

    def test_local_decision_and_query_require_exact_provider_provenance(self):
        own, _ = proposal_observation()
        show = settings({'native_projection_version': NATIVE_BRIEF_V6, 'action_limit': 1,
                         'intents': False, 'private_replies': False}, ['AUS', 'ITA'])
        final = {**{key: own[key] for key in IDENTITY}, 'actions': [], 'reason': '保持'}
        from native_information import query_bundle
        for request in (final, {'queries': [{'collection': 'units', 'limit': 1}]}):
            replies = [(request, {'response_id': 'actual-1'}), (final, {'response_id': 'actual-2'})]
            with tempfile.TemporaryDirectory() as folder, patch('model_trial.complete', side_effect=replies):
                trial = Path(folder)
                call_country(trial, CONFIG, own, 'decision', [], tags=['AUS', 'ITA'], show_config=show)
                calls = {p.stem: json.loads(p.read_text(encoding='utf-8')) for p in (trial / 'model_calls').glob('*.json')}
                label = 'decision_AUS' if request == final else 'query_decision_AUS'
                record = calls[label]
                for change in (None, 'source', 'source_response', 'payload'):
                    row, sources = copy.deepcopy(record), copy.deepcopy(calls)
                    if change == 'source': row['derived_from']['model_call'] = 'native_request_ITA'
                    if change == 'source_response': sources['native_request_AUS']['metadata']['response_id'] = 'other'
                    if change == 'payload':
                        if request == final: row['response']['reason'] = 'forged'
                        else: row['query_results'] = query_bundle(own, [{'collection': 'units', 'limit': 2}])
                    audit = Audit(trial)
                    audit_derived_record(audit, label, row, sources, own, 'test')
                    self.assertEqual(audit.checks[-1]['status'], 'passed' if change is None else 'failed', change)


if __name__ == '__main__':
    unittest.main()
