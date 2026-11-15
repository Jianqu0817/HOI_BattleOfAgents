"""Formal7 opt-in capture/propose/reconstruct/seal/execute/audit fixture."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import native_trade_actions as legacy
import native_trade_actions_v7 as trade
import native_trade_backend as backend
from native_capture import capture
from native_information import IDENTITY, frozen_query
from native_observation import merge_proposal_candidates, to_native_plan
from native_proposals import build_player_proposals, rebuild_proposed_observation
from native_proposal_audit import audit_proposal_revision
from native_turn import NativeTurn, validate_plan
from test_trade_player_execution import TradeGame
from verify_campaign import Audit
from verify_native_campaign import audit_native_execution


class TradeAllGame(TradeGame):
    def call(self, op, payload='', *, request_id):
        if op != trade.OPERATION:
            return super().call(op,payload,request_id=request_id)
        verb=payload.split()[0]; own=self.index[self.played]
        if verb=='all_candidates':
            self.calls.append((op,payload,request_id))
            result=dict(ok=True,operation=op,country_native_index=own,date_raw=self.date,
                source='normal_resource_tab_callback_and_rows',resource_indices=[99,4],
                resource_pools=[dict(ok=True,country_native_index=own,date_raw=self.date,
                    resource_native_index=r,auto_import_blocks_manual=False,candidates=(
                      [] if getattr(self,'exporter_unavailable',False) and r==4 else
                      [dict(exporter_native_index=51 if r==99 else 52,normal_ui_gate_cached=False)])) for r in [99,4]],
                initial_selected_resource_native_index=99,presentation_resource_restored=True,
                posted=False,gameplay_command_posted=False)
        else:
            result=super().call(legacy.LIFECYCLE_OPERATION,payload,request_id=request_id)
            self.calls[-1]=(op,payload,request_id)
            if verb=='status':
                result.update(operation=op,all_initialized_resources=True,presentation_selection_restored=True,
                              normal_cancel_own_contract_route=True,fresh_positive_trade_gate=True)
            elif verb.startswith('trade_'):
                cancel=int(payload.split()[5])==0
                result.update(operation=op,normal_trade_eligibility_verified=True,
                    normal_cancel_contract_gate=cancel,fresh_normal_ui_gate=not cancel,
                    presentation_resource_restored=True,initial_selected_resource_native_index=99,
                    quote_source='normal_zero_quantity_cancel' if cancel else 'native_normal_trade_quote',
                    available_factories_native=None if cancel else 100)
        record={'intent':dict(pid=self.pid,creation_time=self.creation_time,operation=op,payload=payload,request_id=request_id),
                'status':'received','receipt':dict(ok=True,id=request_id,thread_id=4,main_thread_id=4,result=result)}
        (self.journal/(request_id+'.json')).write_text(json.dumps(record),encoding='utf-8')
        return copy.deepcopy(result)


def collect(game, folder, **flags):
    world=dict(source={},countries={'AUS':{},'GER':{}},states={},provinces={},public_wars=[])
    with patch('native_capture.read_world',return_value=world),patch('native_events.read_pending',return_value={'pending':[]}):
        return capture(game,['AUS','GER'],Path(folder)/'capture','trade-all-test',1,map_context={},**flags)


class TradeAllPlayerTests(unittest.TestCase):
    def test_three_intents_cross_resource_and_missing_exporter_cancel(self):
        for kind in [trade.ADJUST,trade.CREATE,trade.CANCEL]:
            with self.subTest(kind=kind),tempfile.TemporaryDirectory() as folder:
                self.chain(folder,kind)

    def chain(self,folder,kind):
        root=Path(folder);game=TradeAllGame(folder)
        if kind==trade.CREATE:game.trade_rows.pop(1)
        game.exporter_unavailable=kind==trade.CANCEL
        frozen=collect(game,folder,native_resource_trade_all_resources=True)
        own,raw=frozen['observations']['AUS'],frozen['snapshots']['AUS']
        self.assertEqual(own['trade_native']['backend'],trade.OPERATION)
        query=frozen_query(own,{k:own[k] for k in IDENTITY},{'collection':'native_trade_candidates'})
        self.assertEqual(query['total'],1 if kind==trade.CANCEL else 2)
        target=dict(resource_native_index=4,exporter_native_index=52)
        if kind!=trade.CANCEL:target['quantity']=16
        proposals=[dict(type=kind,args=target)]
        record=build_player_proposals(game,root,'AUS',proposals,own,request_prefix='prop.tradeall',
            audit_context={'base_observation':own,'native_snapshot':raw})
        self.assertEqual(record['status'],'built',record)
        self.assertEqual(record['results'][0]['build_receipt']['operation'],trade.OPERATION)
        revised=merge_proposal_candidates(own,record)
        record.update(proposed_observation=revised,proposed_identity={k:revised[k] for k in IDENTITY},
            revision={'base_observation_id':own['observation_id'],'proposed_observation_id':revised['observation_id'],
                      'added_candidate_ids':revised['proposal_revision']['added_candidate_ids']})
        self.assertEqual(rebuild_proposed_observation(record),revised)
        def write(name,value):
            path=root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(value),encoding='utf-8')
        write('native_proposals/AUS.json',record);write('native_proposals/base/AUS.json',own)
        write('model_calls/native_request_AUS.json',{'response':{'proposals':proposals}})
        identity=dict(pid=game.pid,creation_time=game.creation_time)
        journals=lambda:{p.stem:json.loads(p.read_text())for p in game.journal.glob('*.json')}
        audit=Audit(root);audit_proposal_revision(audit,root,revised,raw,journals(),identity,'proposal')
        self.assertTrue(all(r['status']=='passed'for r in audit.checks),audit.checks)
        observations=dict(frozen['observations'],AUS=revised)
        requests={tag:{**{k:o[k] for k in IDENTITY},'actions':record['accepted_candidates']if tag=='AUS'else [],'reason':'trade'}for tag,o in observations.items()}
        plan=to_native_plan(requests,observations,step_hours=1)
        self.assertTrue(plan[backend.FLAG]);self.assertNotIn('native_resource_trade',plan)
        self.assertNotIn('native_resource_trade_lifecycle',plan)
        bad=dict(plan);bad.pop(backend.FLAG)
        with self.assertRaisesRegex(ValueError,'explicit native_resource_trade'):validate_plan(bad)
        forged=copy.deepcopy(record);forged['results'][0]['build_receipt']['operation']=legacy.OPERATION
        with self.assertRaises(ValueError):merge_proposal_candidates(own,forged)
        output=root/'turn';native=NativeTurn(game,plan,output,save_dir=game.save_dir,poll_interval=0).run()
        self.assertTrue(native['effects'][0]['effect_observed_after_clock'])
        facts=[json.loads(line)for line in (output/'audience_facts.jsonl').read_text().splitlines()]
        effect=next(r for r in facts if r['event']=='action_effect')
        compatibility={'actions':[dict(country='AUS',action=record['accepted_candidates'][0],status='applied',effect_status='full',verification={'observations':effect['observed']})],
                       'final_save':{'sha256':native['save']['sha256']}}
        audit=Audit(root);audit_native_execution(audit,root,output,plan,native,compatibility,journals(),identity,'all_trade',skip_save_bytes=True)
        self.assertTrue(all(r['status']=='passed'for r in audit.checks),[r for r in audit.checks if r['status']!='passed'])
        trade_calls=[op for op,payload,_ in game.calls if payload.startswith('trade_')]
        self.assertTrue(trade_calls);self.assertEqual(set(trade_calls),{trade.OPERATION})

    def test_parameterized_acceptance_entry_and_completed_resume_never_repost(self):
        from native_trade_acceptance import run
        with tempfile.TemporaryDirectory() as folder:
            game=TradeAllGame(folder);root=Path(folder)/'acceptance'
            fixture=dict(player='AUS',countries=['AUS','GER'],phases=[dict(type=trade.ADJUST,
                args=dict(resource_native_index=4,exporter_native_index=52,quantity=16))])
            world=dict(source={},countries={'AUS':{},'GER':{}},states={},provinces={},public_wars=[])
            with patch('native_capture.read_world',return_value=world),patch('native_events.read_pending',return_value={'pending':[]}):
                result=run(game,fixture,root,game.save_dir)
                self.assertEqual(result['phases'][0]['execution_audit'],'passed')
                posts=sum(payload.startswith('trade_post')for op,payload,_ in game.calls)
                resumed=run(game,fixture,root,game.save_dir)
                self.assertEqual(resumed,result)
                self.assertEqual(sum(payload.startswith('trade_post')for op,payload,_ in game.calls),posts)

    def test_independent_default_config_conflicts_and_missing_capability(self):
        with tempfile.TemporaryDirectory()as folder:
            game=TradeAllGame(folder);frozen=collect(game,folder)
            self.assertNotIn('trade_native',frozen['observations']['AUS'])
            self.assertFalse(any(op==trade.OPERATION for op,_,_ in game.calls))
        for flags in [{backend.FLAG:1},{backend.FLAG:True,'native_resource_trade':True},
                      {backend.FLAG:True,'native_resource_trade_lifecycle':True}]:
            with self.assertRaises(ValueError):backend.validate_flags(flags)

if __name__=='__main__':unittest.main()
