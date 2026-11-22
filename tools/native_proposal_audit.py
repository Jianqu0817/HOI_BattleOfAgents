"""Offline reconstruction of v6 proposal inputs against native request journals."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import tempfile

from native_game import NativeGame
from native_proposals import build_player_proposals, rebuild_proposed_observation, proposal_delivery


def proposal_base(trial, observed):
    path = Path(trial) / 'native_proposals' / (observed['country'] + '.json')
    return json.loads(path.read_text(encoding='utf-8'))['base_observation'] if path.exists() else observed


def audit_proposal_revision(audit, trial, observed, snapshot, journals, identity, prefix):
    """Re-run the normal target/guard/builder logic using receipts, never the game.

    A self-consistent revised observation is insufficient: every accepted target
    must reconstruct from the original capture and an exactly bound build receipt.
    """
    path = Path(trial) / 'native_proposals' / (observed['country'] + '.json')
    if not path.exists():
        audit.add(prefix + ':proposal_absent', 'proposal_revision' not in observed)
        return observed
    try:
        record = json.loads(path.read_text(encoding='utf-8'))
        base = record['base_observation']
        checkpoint = Path(trial) / 'native_proposals' / 'base' / (observed['country'] + '.json')
        if json.loads(checkpoint.read_text(encoding='utf-8')) != base:
            raise ValueError('proposal base checkpoint differs')
        if record['native_snapshot'] != snapshot or rebuild_proposed_observation(record) != observed:
            raise ValueError('proposal revision differs from capture or final observation')
        source_label = record.get('source_model_call', 'native_request_' + observed['country'])
        if (not isinstance(source_label, str) or Path(source_label).name != source_label):
            raise ValueError('invalid proposal source label')
        source = json.loads((Path(trial) / 'model_calls' / (source_label + '.json')).read_text(encoding='utf-8'))
        if record.get('source_model_call') and (source.get('country') != base['country'] or source.get('phase') not in ('native_request', 'player_tools')):
            raise ValueError('proposal source has the wrong country/phase')
        if source.get('response', {}).get('proposals') != record['proposals']:
            raise ValueError('proposal inputs differ from original model response')
        import native_military_access_revoke_actions as access_revoke
        block=base.get(access_revoke.BLOCK,{})
        if 'own_target_index' in block:access_revoke.validate_target_index(block,journals)
        import native_justification_actions as justification
        block=base.get(justification.BLOCK,{})
        if 'own_target_index'in block:justification.validate_target_index(block,journals)
        control = snapshot['control'].get('state', snapshot['control'])

        class Replay(NativeGame):
            def country_status(self, country, *, request_id):
                if country != base['country']:
                    raise ValueError('foreign country in replay')
                return {'state': copy.deepcopy(control)}

            def call(self, op, payload='', *, request_id):
                row = journals.get(request_id, {})
                intent, receipt = row.get('intent', {}), row.get('receipt', {})
                if (intent != {**identity, 'operation': op, 'payload': payload, 'request_id': request_id}
                        or receipt.get('ok') is not True or receipt.get('id') != request_id
                        or receipt.get('thread_id') != receipt.get('main_thread_id')):
                    raise ValueError('missing or mismatched native proposal journal: ' + request_id)
                return copy.deepcopy(self._result(receipt))

        with tempfile.TemporaryDirectory(prefix='iron-proposal-audit-') as temporary:
            game = object.__new__(Replay)
            game.pid=identity['pid'];game.creation_time=identity['creation_time']
            game.journal = Path(temporary) / 'journals'
            game.journal.mkdir()
            context = {'map': {'regions': {str(value): {} for value in record['native_region_ids']}}}
            rebuilt = build_player_proposals(game, temporary, base['country'], record['proposals'], base,
                request_prefix=record.get('request_prefix', f"prop.t{base['turn_id']:03d}.{base['country']}"),
                audit_context={'base_observation': base, 'native_snapshot': snapshot, 'map_context': context})
        rebuilt = json.loads(json.dumps(rebuilt))
        for field in ('status', 'results', 'build_receipts', 'accepted_candidates', 'system_notes'):
            if rebuilt.get(field) != record.get(field):
                raise ValueError('proposal reconstruction differs: ' + field)
        audit.add(prefix + ':proposal_native_reconstruction', True)
        return base
    except (OSError, ValueError, RuntimeError, KeyError, TypeError) as error:
        audit.add(prefix + ':proposal_native_reconstruction', False, detail=str(error))
        return observed


def audit_derived_record(audit, label, record, calls, base, prefix, *, maneuver_review=False, show=None):
    """Validate explicitly local projections before excluding them from API totals."""
    from native_information import native_request_queries
    tag = record.get('country')
    source_label = 'native_request_' + str(tag)
    source = calls.get(source_label, {})
    valid = (source.get('phase') == 'native_request' and source.get('country') == tag
             and source.get('actual_model_call') is True
             and record.get('derived_from') == {'model_call': source_label,
                 'response_id': source.get('metadata', {}).get('response_id')})
    if record.get('record_kind') == 'derived_decision':
        excluded = {'phase', 'record_kind', 'actual_model_call', 'derived_from', 'native_request_round'}
        # Decision normalization receipts are added after provider completion.
        valid = (valid and label == 'decision_' + str(tag) and record.get('phase') == 'decision'
                 and record.get('native_request_round') == source_label
                 and all(record.get(key) == value for key, value in source.items() if key not in excluded)
                 and not ({'queries', 'proposals'} & set(source.get('response', {}))))
    elif record.get('record_kind') == 'derived_frozen_query':
        queries = source.get('response', {}).get('queries')
        valid = (valid and label == 'query_decision_' + str(tag)
                 and record.get('phase') == 'frozen_query'
                 and record.get('source_model_call') == source_label
                 and record.get('queries') == queries
                 and record.get('query_results') == native_request_queries(
                     base, queries, show if show is not None else {'maneuver_review': maneuver_review})
                 and record.get('identity') == record.get('query_results', {}).get('identity'))
    else:
        valid = False
    audit.add(prefix + ':derived_record:' + label, valid)
    return valid

