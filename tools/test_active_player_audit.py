"""Audit active-player opt-ins against real offline prompt generation."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from active_player_audit import audit_active_player
from model_trial import call_country, NATIVE_BRIEF_V6
from showrunner import settings
from show_context import deal_show, with_show_events
from turn_agenda import build_turn_agenda
from test_native_proposals import proposal_observation, ProposalGame
from test_showrunner import CONFIG
from verify_campaign import Audit
from native_observation import _digest


class ActiveShowAuditTests(unittest.TestCase):
    def test_march_stage_and_dynamic_public_board_replay_without_proposals(self):
        tags=['AUS','ITA']
        own=proposal_observation()[0]
        state=own['management_native']['research_focus']['state']
        state.update(ok=True,country=own['country'],date_raw=own['date_raw'])
        show=settings({'step_hours':72,'action_limit':2,'native_projection_version':NATIVE_BRIEF_V6,
                       'active_player_tools':True,'turn_agenda':True,'march_support':True,
                       'micro_diplomacy':True,'deal_gavel':True,'profiles':{tag:{} for tag in tags}},tags)
        show=deal_show(show,[],own['turn_id'],tags)
        own=with_show_events(own,show)
        own['observation_id']=_digest({k:v for k,v in own.items() if k!='observation_id'})
        show['turn_agendas']={'AUS':build_turn_agenda(own,show)}
        public=[{'country':tag,'message':'保持现有计划','deals':[],'round':1} for tag in tags]
        def answer(config,messages):
            payload=json.loads(messages[1]['content'])
            return {**payload['own_observation']['identity'],'actions':[],'reason':'保持现有有效命令'}, {'requested_model':CONFIG['model']}
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            (root/'public_diplomacy.json').write_text(json.dumps(public),encoding='utf-8')
            sink={'AUS':own}
            with patch('model_trial.complete',side_effect=answer):
                call_country(root,CONFIG,own,'decision',public,tags=tags,show_config=show,observation_sink=sink)
            calls={p.stem:json.loads(p.read_text('utf-8')) for p in (root/'model_calls').glob('*.json')}
            audit=Audit(root)
            self.assertTrue(audit_active_player(audit,root,'AUS',CONFIG,show,own,sink['AUS'],calls,'new'),audit.checks)


    def test_real_proposal_callback_resumes_cached_precheck_failure_without_refreezing_display(self):
        from active_player import complete_active_turn
        from native_campaign import campaign_proposal_handler
        from native_observation import validate_request
        from host_evidence import build_host_evidence
        tags=['AUS','ITA']
        own,raw=proposal_observation()
        for state in (own['management_native']['research_focus']['state'], raw['management_native']['research_focus']['state']):
            state['ok']=True
        show=settings({'step_hours':72,'action_limit':2,'native_projection_version':NATIVE_BRIEF_V6,
                       'active_player_tools':True,'turn_agenda':True,'march_support':True,
                       'micro_diplomacy':True,'deal_gavel':True,'backstage_gm':True,
                       'host_evidence':build_host_evidence(),'profiles':{tag:{}for tag in tags}},tags)
        show=deal_show(show,[],own['turn_id'],tags)
        own=with_show_events(own,show)
        own['observation_id']=_digest({k:v for k,v in own.items()if k!='observation_id'})
        original=copy.deepcopy(own)
        show['turn_agendas']={'AUS':build_turn_agenda(own,show)}
        public=[{'country':tag,'message':'保持现有计划','deals':[],'round':1}for tag in tags]
        samples=[]
        def answer(config,messages):
            payload=json.loads(messages[1]['content']);samples.append(payload)
            if payload.get('own_proposal_results'):
                value={**payload['own_observation']['identity'],
                       'actions':payload['own_proposal_results']['accepted_candidates'],'reason':'合法调动'}
            else:
                value={'proposals':[{'type':'division.move','args':{'unit_id':7,'target':11}}]}
            return value,{'requested_model':CONFIG['model']}
        def old_bug(*args,**kwargs):
            # Reproduce the old implementation using the actual new prompt and
            # the actual native callback, rather than manufacturing a failure.
            args=list(args)
            args[4]=with_show_events(args[4],deal_show(show,public,own['turn_id'],tags),public)
            return complete_active_turn(*args,**kwargs)
        with tempfile.TemporaryDirectory()as folder:
            root=Path(folder);(root/'public_diplomacy.json').write_text(json.dumps(public),encoding='utf-8')
            game=ProposalGame(root/'native_requests')
            builder=campaign_proposal_handler(game,{'manifest':{'restored_country':'AUS'},
                'snapshots':{'AUS':raw},'map_context':{}},root,1,tags)
            with patch('model_trial.complete',side_effect=answer),patch('active_player.complete_active_turn',side_effect=old_bug):
                with self.assertRaisesRegex(ValueError,'not the frozen version'):
                    call_country(root,CONFIG,own,'decision',public,tags=tags,show_config=show,
                                 proposal_handler=builder,observation_sink={'AUS':own})
            cached=root/'model_calls'/'player_tools_AUS_1.json';cached_bytes=cached.read_bytes()
            bad=json.loads((root/'native_proposals'/'AUS.json').read_text('utf-8'))
            self.assertEqual(bad['results'],[]);self.assertEqual(bad['build_receipts'],[])
            self.assertEqual(bad['status'],'building');self.assertEqual(game.calls,[])
            self.assertEqual([k for k in bad['base_observation']if bad['base_observation'][k]!=own.get(k)],['public_board'])
            # Explicit reconciliation archives only the four-equivalent local
            # pre-dispatch records; the old model call stays byte-for-byte.
            archive=root/'reconciliation';archive.mkdir()
            for path in (root/'native_proposals'/'AUS.json',root/'native_proposals'/'base'/'AUS.json'):
                path.rename(archive/(path.parent.name+'_'+path.name))
            sink={'AUS':own}
            with patch('model_trial.complete',side_effect=answer):
                value=call_country(root,CONFIG,own,'decision',public,tags=tags,show_config=show,
                                   proposal_handler=builder,observation_sink=sink)
                sampled=len(samples)
                # Full replay reuses both the old first reply and final reply;
                # the callback resolves its existing receipt, not another build.
                calls_before=len(game.calls)
                call_country(root,CONFIG,own,'decision',public,tags=tags,show_config=show,
                             proposal_handler=builder,observation_sink={'AUS':own})
            self.assertEqual(len(samples),2);self.assertEqual(len(samples),sampled)
            self.assertEqual(len(game.calls),calls_before);self.assertEqual(game.posts,[])
            self.assertEqual(cached.read_bytes(),cached_bytes)
            self.assertEqual(own,original)
            built=json.loads((root/'native_proposals'/'AUS.json').read_text('utf-8'))
            self.assertEqual(built['base_observation'],own)
            self.assertNotEqual(built['base_observation']['public_board'],bad['base_observation']['public_board'])
            validate_request(value,sink['AUS'])
            records={p.stem:json.loads(p.read_text('utf-8'))for p in (root/'model_calls').glob('*.json')}
            audit=Audit(root)
            self.assertTrue(audit_active_player(audit,root,'AUS',CONFIG,show,own,sink['AUS'],records,'fixed'),audit.checks)


if __name__=='__main__':unittest.main()
