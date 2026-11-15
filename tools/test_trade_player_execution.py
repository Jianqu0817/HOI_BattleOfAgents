"""Opt-in capture -> player proposal -> sealed native turn -> offline audit."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import native_trade_actions as trade
from native_capture import capture
from native_game import NativeGame
from native_information import IDENTITY, frozen_query
from native_observation import merge_proposal_candidates, to_native_plan, validate_request
from native_proposals import build_player_proposals
from native_proposal_audit import audit_proposal_revision
from native_rpc import NativeRpcError
from native_turn import NativeTurn, validate_plan
from test_native_turn import FakeGame
from verify_campaign import Audit
from verify_native_campaign import audit_native_execution


class TradeGame(FakeGame):
    trade_status = NativeGame.trade_status
    trade_state = NativeGame.trade_state

    def __init__(self, folder, *, unknown=False):
        super().__init__()
        self.journal = Path(folder)/'journals'; self.journal.mkdir()
        self.save_dir = Path(folder)/'saves'; self.save_dir.mkdir()
        self.ai = {key: False for key in self.ai}
        self.trade_unknown = unknown
        self.trade_rows = [dict(ordinal=0, exporter_native_index=51, resource_native_index=99,
                               contract_e0_raw=2, contract_e4_raw=2, contract_98_raw=1600000),
                           dict(ordinal=1, exporter_native_index=52, resource_native_index=4,
                               contract_e0_raw=1, contract_e4_raw=1, contract_98_raw=700000)]

    def status(self, *, request_id): return self.call('main_status', request_id=request_id)
    def country_status(self, tag, *, request_id): return self.call('native_control_v1','status '+tag,request_id=request_id)
    def control(self, expected, target, *, request_id): return self.call('native_control_v1',f'tag {expected} {target}',request_id=request_id)
    def units(self, tag, *, request_id): return self.call('native_move','units '+tag,request_id=request_id)
    def air(self, tag, *, request_id): return self.call('native_air_navy_v2','air_list '+tag,request_id=request_id)
    def navy(self, tag, *, request_id): return self.call('native_air_navy_v2','navy_list '+tag,request_id=request_id)
    def war_goals(self, tag, *, request_id): return {'country':tag,'goals':[]}
    def war_status(self, tag, other, *, request_id): return {'at_war':False,'goals':[]}

    def call(self, op, payload='', *, request_id):
        words=payload.split()
        if op in (trade.OPERATION, trade.LIFECYCLE_OPERATION):
            self.calls.append((op,payload,request_id))
            own=self.index[self.played]
            if words[0]=='status':
                result=dict(operation=op,ready=True,abi_ready=True,live_validated=True,
                            normal_command_queue=True,existing_manual_positive_adjust=True)
                if op == trade.LIFECYCLE_OPERATION: result.update(new_contract=True,cancel_contract=True)
            elif words[0]=='inspect':
                result=dict(ok=True,scope='own_existing_import_contracts',country_native_index=own,
                            date_raw=self.date,contracts=copy.deepcopy(self.trade_rows))
            elif words[0]=='candidates':
                result=dict(ok=True,country_native_index=own,date_raw=self.date,
                            resource_native_index=99,auto_import_blocks_manual=False,
                            candidates=[dict(exporter_native_index=51,normal_ui_gate_cached=False)])
            else:
                posted=words[0]=='trade_post'
                if posted and self.trade_unknown:
                    raise NativeRpcError('unknown post receipt',request_id=request_id,outcome='unknown')
                quantity=int(words[5]); fee=(quantity+7)//8
                result=dict(ok=True,operation=op,country_native_index=int(words[1]),date_raw=int(words[2]),
                            resource_native_index=int(words[3]),exporter_native_index=int(words[4]),
                            requested_resource_quantity=quantity,previous_contract_e0_raw=None if int(words[6]) == -1 else int(words[6]),
                            factory_cost_fixed_raw=fee*100000,factory_cost_fixed_scale=100000,
                            gui_factory_cost_rounded=fee, fresh_normal_ui_gate=True,
                            engine_structural_can_execute=True,constructed_verified=True,
                            posted=posted,queue_accepted=posted)
                if posted:
                    key = int(words[3]), int(words[4])
                    row = next((r for r in self.trade_rows if (r['resource_native_index'],r['exporter_native_index']) == key), None)
                    if quantity == 0: self.trade_rows.remove(row)
                    elif row is None:
                        self.trade_rows.append(dict(ordinal=len(self.trade_rows),resource_native_index=key[0],exporter_native_index=key[1],contract_e0_raw=fee,contract_e4_raw=fee,contract_98_raw=quantity*100000))
                    else: row.update(contract_e0_raw=fee,contract_e4_raw=fee,contract_98_raw=quantity*100000)
        else:
            result=super().call(op,payload,request_id=request_id)
            if op=='native_control_v1' and words[0]=='status': result['state'].update(tag=words[1],date='1936-05-24T02:00:00')
            if op=='native_control_v1' and words[0]=='save':
                (self.save_dir/(words[1]+'.hoi4')).write_text('synthetic test save',encoding='utf-8')
        record={'intent':dict(pid=self.pid,creation_time=self.creation_time,operation=op,payload=payload,request_id=request_id),
                'status':'received','receipt':dict(ok=True,id=request_id,thread_id=4,main_thread_id=4,result=result)}
        (self.journal/(request_id+'.json')).write_text(json.dumps(record),encoding='utf-8')
        return copy.deepcopy(result)


def collect(game, folder, enabled=True, lifecycle=False):
    world=dict(source={},countries={'AUS':{},'GER':{}},states={},provinces={},public_wars=[])
    with patch('native_capture.read_world',return_value=world), patch('native_events.read_pending',return_value={'pending':[]}):
        return capture(game,['AUS','GER'],Path(folder)/'capture','trade-test',1,
                       map_context={},native_resource_trade=enabled,native_resource_trade_lifecycle=lifecycle)


class TradePlayerExecutionTests(unittest.TestCase):
    def test_capture_propose_revision_seal_turn_and_audits(self):
        self.player_chain(trade.ADJUST)

    def test_lifecycle_create_cancel_complete_player_chain_and_audits(self):
        for kind in (trade.CREATE, trade.CANCEL):
            with self.subTest(kind=kind): self.player_chain(kind)

    def player_chain(self, kind):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);game=TradeGame(folder)
            if kind == trade.CREATE: game.trade_rows.pop(0)
            frozen=collect(game,folder,lifecycle=kind in trade.LIFECYCLE_KINDS)
            own=frozen['observations']['AUS']; raw=frozen['snapshots']['AUS']
            query=frozen_query(own,{k:own[k] for k in IDENTITY},{'collection':'native_trade_contracts'})
            self.assertEqual(query['total'],1 if kind == trade.CREATE else 2)
            target=dict(resource_native_index=99,exporter_native_index=51)
            if kind != trade.CANCEL: target['quantity']=8
            targets=[dict(type=kind,args=target)]
            record=build_player_proposals(game,root,'AUS',targets,own,request_prefix='prop.trade',
                audit_context={'base_observation':own,'native_snapshot':raw})
            self.assertEqual(record['status'],'built')
            revised=merge_proposal_candidates(own,record)
            record.update(proposed_observation=revised,proposed_identity={k:revised[k] for k in IDENTITY},
                          revision={'base_observation_id':own['observation_id'],
                                    'proposed_observation_id':revised['observation_id'],
                                    'added_candidate_ids':revised['proposal_revision']['added_candidate_ids']})
            def write(name,value):
                path=root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(value),encoding='utf-8')
            write('native_proposals/AUS.json',record);write('native_proposals/base/AUS.json',own)
            write('model_calls/native_request_AUS.json',{'response':{'proposals':targets}})
            identity=dict(pid=game.pid,creation_time=game.creation_time)
            journals=lambda:{p.stem:json.loads(p.read_text()) for p in game.journal.glob('*.json')}
            audit=Audit(root)
            audit_proposal_revision(audit,root,revised,raw,journals(),identity,'proposal')
            self.assertTrue(all(r['status']=='passed' for r in audit.checks),audit.checks)
            frozen['observations']['AUS']=revised
            requests={tag:{**{k:o[k] for k in IDENTITY},'actions':record['accepted_candidates'] if tag=='AUS' else [],'reason':'trade'}
                      for tag,o in frozen['observations'].items()}
            validate_request(requests['AUS'],revised)
            p=to_native_plan(requests,frozen['observations'],step_hours=1)
            self.assertTrue(p['native_resource_trade'])
            self.assertEqual(p.get('native_resource_trade_lifecycle',False),kind in trade.LIFECYCLE_KINDS)
            output=root/'turn';native=NativeTurn(game,p,output,save_dir=game.save_dir,poll_interval=0).run()
            self.assertTrue(native['effects'][0]['effect_observed_after_clock'])
            facts=[json.loads(row) for row in (output/'audience_facts.jsonl').read_text().splitlines()]
            effect=next(r for r in facts if r['event']=='action_effect')
            compatibility={'actions':[dict(country='AUS',action=record['accepted_candidates'][0],status='applied',effect_status='full',
                         verification={'observations':effect['observed']})], 'final_save':{'sha256':native['save']['sha256']}}
            audit=Audit(root)
            audit_native_execution(audit,root,output,p,native,compatibility,journals(),identity,'trade',skip_save_bytes=True)
            self.assertTrue(all(r['status']=='passed' for r in audit.checks),[r for r in audit.checks if r['status']!='passed'])
            # A forged fee is not a truthful native effect even with queue ack.
            bad=copy.deepcopy(effect['trade_post_receipt']);bad['gui_factory_cost_rounded']=9
            action=p['countries'][0]['actions'][0]
            self.assertFalse(NativeTurn.effect(action,effect['observed'],before=effect['trade_before'],receipt=bad))

    def test_explicit_optin_stale_guard_and_unknown_post_never_replay(self):
        with tempfile.TemporaryDirectory() as folder:
            game=TradeGame(folder); frozen=collect(game,folder,False)
            self.assertNotIn('trade_native',frozen['observations']['AUS'])
            self.assertNotIn(trade.ADJUST,frozen['observations']['AUS']['action_options'])
            self.assertFalse(any(op==trade.OPERATION for op,_,_ in game.calls))
        for scenario in ('disabled','stale','unknown'):
            with self.subTest(scenario=scenario),tempfile.TemporaryDirectory() as folder:
                game=TradeGame(folder,unknown=scenario=='unknown')
                own=game.trade_state('AUS',11,request_id='state')
                args=trade.bind(trade.ADJUST,dict(resource_native_index=99,exporter_native_index=51,quantity=8),own)
                p=dict(schema='iron.native-turn.v1',step_hours=1,native_resource_trade=True,
                       countries=[dict(tag='AUS',actions=[dict(id='trade',kind=trade.ADJUST,**args)]),dict(tag='GER',actions=[])])
                if scenario=='disabled':
                    p.pop('native_resource_trade')
                    with self.assertRaises(ValueError):validate_plan(p)
                    continue
                if scenario=='stale':game.trade_rows[0]['contract_e0_raw']=3
                output=Path(folder)/'turn'
                with self.assertRaises((RuntimeError,NativeRpcError)):
                    NativeTurn(game,p,output,poll_interval=0).run()
                posts=sum(payload.startswith('trade_post ') for _,payload,_ in game.calls)
                self.assertEqual(posts,1 if scenario=='unknown' else 0)
                self.assertFalse(any(op=='native_clock_v1' and payload.startswith('step ') for op,payload,_ in game.calls))
                with self.assertRaises(FileExistsError):NativeTurn(game,p,output).run()

    def test_lifecycle_is_separately_opted_in_and_unknown_post_stops(self):
        with tempfile.TemporaryDirectory() as folder:
            game=TradeGame(folder);frozen=collect(game,folder)
            own=frozen['observations']['AUS']
            self.assertNotIn(trade.CREATE,own['action_options'])
            self.assertNotIn(trade.CANCEL,own['action_options'])
            self.assertFalse(any(op==trade.LIFECYCLE_OPERATION for op,_,_ in game.calls))
            with self.assertRaisesRegex(ValueError,'lifecycle requires'):
                collect(game,folder,enabled=False,lifecycle=True)
        for kind in (trade.CREATE,trade.CANCEL):
            with self.subTest(kind=kind),tempfile.TemporaryDirectory() as folder:
                game=TradeGame(folder,unknown=True)
                if kind==trade.CREATE:game.trade_rows.pop(0)
                state=game.trade_state('AUS',11,request_id='state')
                target=dict(resource_native_index=99,exporter_native_index=51)
                if kind==trade.CREATE:target['quantity']=8
                args=trade.bind(kind,target,state)
                p=dict(schema='iron.native-turn.v1',step_hours=1,native_resource_trade=True,
                       countries=[dict(tag='AUS',actions=[dict(id='lifecycle',kind=kind,**args)]),dict(tag='GER',actions=[])])
                with self.assertRaisesRegex(ValueError,'explicit native_resource_trade_lifecycle'):validate_plan(p)
                p['native_resource_trade_lifecycle']=True
                with self.assertRaises(NativeRpcError):NativeTurn(game,p,Path(folder)/'turn',poll_interval=0).run()
                self.assertEqual(sum(op==trade.LIFECYCLE_OPERATION and payload.startswith('trade_post ') for op,payload,_ in game.calls),1)
                self.assertFalse(any(op=='native_clock_v1' and payload.startswith('step ') for op,payload,_ in game.calls))

    def test_clock_resume_does_not_post_trade_twice(self):
        with tempfile.TemporaryDirectory() as folder:
            game=TradeGame(folder);initial=game.date
            own=game.trade_state('AUS',11,request_id='state')
            args=trade.bind(trade.ADJUST,dict(resource_native_index=99,exporter_native_index=51,quantity=8),own)
            p=dict(schema='iron.native-turn.v1',step_hours=13,native_resource_trade=True,
                   countries=[dict(tag='AUS',actions=[dict(id='trade',kind=trade.ADJUST,**args)]),dict(tag='GER',actions=[])])
            gate={'pending':True}
            def pending(turn,controls):return {'pending':[{'id':'decision'}] if gate['pending'] and turn.date_raw>initial else []}
            output=Path(folder)/'turn';options=dict(save_dir=game.save_dir,event_provider=pending,poll_interval=0)
            interrupted=NativeTurn(game,p,output,**options).run()
            self.assertEqual(interrupted['status'],'interrupted')
            gate['pending']=False
            result=NativeTurn(game,p,output,**options).resume_interrupted()
            self.assertEqual(result['status'],'completed')
            self.assertTrue(result['effects'][0]['effect_observed_after_clock'])
            self.assertEqual(sum(payload.startswith('trade_post ') for _,payload,_ in game.calls),1)


if __name__=='__main__':unittest.main()
