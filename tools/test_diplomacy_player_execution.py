"""Military-access v6 player proposals, frozen revision, real-shape receipts and audits."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import native_diplomacy_actions as dip
from native_capture import capture
from native_information import IDENTITY,frozen_query
from native_observation import merge_proposal_candidates,to_native_plan
from native_proposals import build_player_proposals
from native_proposal_audit import audit_proposal_revision
from native_rpc import NativeRpcError
from native_turn import NativeTurn,validate_plan
from test_trade_player_execution import TradeGame
from verify_campaign import Audit
from verify_native_campaign import audit_native_execution

class DiplomacyGame(TradeGame):
    def __init__(self,folder):
        super().__init__(folder)
        self.pending=[];self.sent={};self.relations=set();self.unknown_post=False;self.can=True;self.respond_on_clock=False
    def call(self,op,payload='',*,request_id):
        if op!=dip.OPERATION:
            result=super().call(op,payload,request_id=request_id)
            if self.respond_on_clock and op=='native_clock_v1' and payload.startswith('step '):
                for row in self.pending[:]:
                    if row['to_tag']=='FRA':
                        self.relations.add((row['from_tag'],row['to_tag']));self.pending.remove(row)
            return result
        self.calls.append((op,payload,request_id));w=payload.split();posted=w[0].startswith('post_')
        if w[0]=='status':r=dict(operation=op,ready=True,abi_ready=True,supported_action_types=['ask_military_access'])
        elif w[0]=='country_identity':
            r=dict(ok=True,kind='public_country_identity',date_raw=self.date,requested_tag=w[2],index=self.index[w[2]],tag=w[2],tag_known=True,private_inbox_read=False)
        elif w[0]=='inbox':
            assert w[2]==self.played,'private recipient inbox leaked'
            rows=[copy.deepcopy(x) for x in self.pending if x['to_tag']==w[2]]
            r=dict(ok=True,kind='recipient_private_diplomacy_inbox',recipient_index=self.index[w[2]],played_index=self.index[self.played],
                date_raw=self.date,paused=True,requests=rows,native_count=len(rows),unqualified_count=0)
        elif w[0]=='read_access':
            actor,recipient=w[2:4];active=(actor,recipient) in self.relations
            r=dict(ok=True,kind='native_military_access_readback',date_raw=self.date,paused=True,actor_index=self.index[actor],
                recipient_index=self.index[recipient],played_index=self.index[self.played],requested_direction='actor_to_recipient',relation_owner='actor_country',
                requested_direction_matches=int(active),reverse_direction_matches=int((recipient,actor) in self.relations),active=active)
        elif w[0]=='read_outgoing':
            actor,recipient=w[2:4];assert actor==self.played
            date=self.sent.get((actor,recipient))
            r=dict(ok=True,kind='sender_diplomacy_result',date_raw=self.date,actor=actor,recipient=recipient,
                local_queue_accepted=True if date else None,local_post_date_raw=date,delivery_status='unknown',recipient_decision='unknown',
                effect_attributed_to_local_request=False,result='effect_active' if (actor,recipient) in self.relations else 'queue_accepted_delivery_unknown' if date else 'send_evidence_unavailable')
        elif w[0] in {'probe_access','post_access'}:
            actor,recipient=w[2:4];assert actor==self.played
            r=dict(ok=True,kind='native_diplomacy_request',action_type='ask_military_access',cost_semantics='unknown',cooldown_semantics='unknown',operation='probe_access' if not posted else 'post_access',actor=actor,recipient=recipient,date_raw=self.date,
                normal_ui_available=True,action_constructed=True,command_constructed=True,can_execute=self.can,
                posted=posted,queue_accepted=posted,cost_raw=None,cooldown_raw=None)
            if posted:
                if self.unknown_post:raise NativeRpcError('unknown send',request_id=request_id,outcome='unknown')
                self.sent[(actor,recipient)]=self.date
                self.pending.append(dict(incoming_handle='0x123',action_handle='0x456',action_type='ask_military_access',from_index=self.index[actor],
                    to_index=self.index[recipient],from_tag=actor,from_tag_known=True,to_tag=recipient,to_tag_known=True,
                    private_terms_scope='recipient_only',action_date_raw=self.date))
        elif w[0] in {'probe_reply','post_reply'}:
            assert w[2]==self.played
            row=next(x for x in self.pending if x['incoming_handle']==w[3]);accept=w[7]=='accept'
            r=dict(ok=True,kind='native_incoming_diplomatic_response',request_type='ask_military_access',operation=w[0],decision=w[7],recipient=w[2],from_index=row['from_index'],incoming_handle=w[3],action_handle=w[5],
                request_action_verified=True,normal_ui_available=True,command_constructed=True,can_execute=True,posted=posted,queue_accepted=posted,
                incoming_status=0,incoming_normal=1,response_status_code=2 if accept else 1,
                followup_preflight_checked=accept,followup_action_verified=accept,followup_command_constructed=accept,
                followup_action_eligible=accept,followup_can_execute=True if accept else None)
            if posted:
                if self.unknown_post:raise NativeRpcError('unknown reply',request_id=request_id,outcome='unknown')
                self.pending.remove(row)
                if accept:self.relations.add((row['from_tag'],row['to_tag']))
        else:raise AssertionError(payload)
        record={'intent':dict(pid=self.pid,creation_time=self.creation_time,operation=op,payload=payload,request_id=request_id),
            'status':'received','receipt':dict(ok=True,id=request_id,thread_id=4,main_thread_id=4,result=r)}
        (self.journal/(request_id+'.json')).write_text(json.dumps(record),encoding='utf-8')
        return copy.deepcopy(r)

def collect(game,root,kind):
    world=dict(source={},countries={'AUS':{},'GER':{}},states={},provinces={},public_wars=[])
    with patch('native_capture.read_world',return_value=world),patch('native_events.read_pending',return_value={'pending':[]}):
        return capture(game,['AUS','GER'],root,'diplomacy-test',1,map_context={},**{dip.FLAGS[kind]:True})

def player_chain(game,root,kind,tag,target):
    frozen=collect(game,root/'capture',kind);own=frozen['observations'][tag];raw=frozen['snapshots'][tag]
    query='native_diplomacy_outgoing' if kind==dip.SEND else 'native_diplomacy_pending'
    assert frozen_query(own,{k:own[k] for k in IDENTITY},{'collection':query})['total']==1
    game.control(game.played,tag,request_id='fixture.control.'+tag)
    proposals=[dict(type=kind,args=target)]
    record=build_player_proposals(game,root,tag,proposals,own,request_prefix='prop.diplomacy.'+tag,audit_context={'base_observation':own,'native_snapshot':raw})
    assert record['status']=='built',record
    revised=merge_proposal_candidates(own,record)
    record.update(proposed_observation=revised,proposed_identity={k:revised[k] for k in IDENTITY},
        revision=dict(base_observation_id=own['observation_id'],proposed_observation_id=revised['observation_id'],added_candidate_ids=revised['proposal_revision']['added_candidate_ids']))
    for name,value in [(f'native_proposals/{tag}.json',record),(f'native_proposals/base/{tag}.json',own),(f'model_calls/native_request_{tag}.json',{'response':{'proposals':proposals}})]:
        p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(value),encoding='utf-8')
    journals=lambda:{p.stem:json.loads(p.read_text()) for p in game.journal.glob('*.json')}
    identity=dict(pid=game.pid,creation_time=game.creation_time)
    audit=Audit(root);audit_proposal_revision(audit,root,revised,raw,journals(),identity,'proposal')
    assert all(r['status']=='passed' for r in audit.checks),audit.checks
    frozen['observations'][tag]=revised
    requests={t:{**{k:o[k] for k in IDENTITY},'actions':record['accepted_candidates'] if t==tag else [],'reason':'fixture'} for t,o in frozen['observations'].items()}
    plan=to_native_plan(requests,frozen['observations'],step_hours=1)
    output=root/'turn';native=NativeTurn(game,plan,output,save_dir=game.save_dir,poll_interval=0).run()
    assert native['effects'][0]['submission_record_present_after_clock'] if kind==dip.SEND else native['effects'][0]['effect_observed_after_clock']
    facts=[json.loads(r) for r in (output/'audience_facts.jsonl').read_text().splitlines()]
    effect=next(r for r in facts if r['event']=='action_effect')
    compatibility={'actions':[dict(country=tag,action=record['accepted_candidates'][0],status='applied',effect_status='full',verification={'observations':effect['observed']})],
                   'final_save':{'sha256':native['save']['sha256']}}
    if kind==dip.SEND:
        compatibility['actions'][0].update(status='submitted',effect_status='unknown',submission_verified=True,access_effect_verified=False,delivery_status='unknown',recipient_decision='unknown')
    audit=Audit(root);audit_native_execution(audit,root,output,plan,native,compatibility,journals(),identity,'diplomacy',skip_save_bytes=True)
    assert all(r['status']=='passed' for r in audit.checks),[r for r in audit.checks if r['status']!='passed']
    return record,plan,native

class DiplomacyPlayerTests(unittest.TestCase):
    def test_send_then_new_recipient_freeze_accept_and_reject(self):
        for decision in ('accept','reject'):
            with self.subTest(decision=decision),tempfile.TemporaryDirectory() as folder:
                root=Path(folder);game=DiplomacyGame(folder)
                record,plan,native=player_chain(game,root/'send',dip.SEND,'AUS',{'recipient':'GER'})
                self.assertTrue(plan['native_diplomacy_send']);self.assertNotIn('native_diplomacy_reply',plan)
                sender_snapshot=record['base_observation']['diplomacy_actions_native']
                self.assertNotIn('inbox',sender_snapshot)
                old_date=game.pending[0]['action_date_raw'];self.assertLess(old_date,game.date)
                _,p,_=player_chain(game,root/'reply',dip.REPLY,'GER',{'incoming_handle':'0x123','decision':decision})
                self.assertTrue(p['native_diplomacy_reply']);self.assertNotIn('native_diplomacy_send',p)
                self.assertEqual(('AUS','GER') in game.relations,decision=='accept')
                game.played='AUS'
                outgoing=game.call(dip.OPERATION,f'read_outgoing {game.date} AUS GER',request_id='final')
                self.assertEqual(outgoing['recipient_decision'],'unknown')

    def test_old_read_only_and_each_write_flag_remain_separate(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);game=DiplomacyGame(folder)
            with patch('native_capture.read_world',return_value=dict(source={},countries={},states={},provinces={},public_wars=[])),patch('native_events.read_pending',return_value={'pending':[]}):
                frozen=capture(game,['AUS','GER'],root/'old','old',1,map_context={},native_diplomacy_requests=True)
            own=frozen['observations']['AUS']
            self.assertIn('diplomacy_native',own);self.assertNotIn('diplomacy_actions_native',own)
            self.assertNotIn(dip.SEND,own['action_options']);self.assertNotIn(dip.REPLY,own['action_options'])
            record=build_player_proposals(game,root,'AUS',[dict(type=dip.SEND,args={'recipient':'GER'})],own,
                request_prefix='noopt',audit_context={'base_observation':own,'native_snapshot':frozen['snapshots']['AUS']})
            self.assertEqual(record['status'],'rejected')
            self.assertFalse(any(w.startswith(('probe_access','post_access','read_outgoing')) for _,w,_ in game.calls))

    def test_native_refusal_unknown_post_and_no_replay(self):
        for scenario in ('refusal','unknown','stale','restarted'):
            with self.subTest(scenario=scenario),tempfile.TemporaryDirectory() as folder:
                root=Path(folder);game=DiplomacyGame(folder);frozen=collect(game,root/'capture',dip.SEND)
                own=frozen['observations']['AUS'];game.can=scenario!='refusal'
                record=build_player_proposals(game,root,'AUS',[dict(type=dip.SEND,args={'recipient':'GER'})],own,
                    request_prefix='proposal',audit_context={'base_observation':own,'native_snapshot':frozen['snapshots']['AUS']})
                if scenario=='refusal':
                    self.assertEqual(record['status'],'rejected');self.assertFalse(game.sent);continue
                revised=merge_proposal_candidates(own,record);frozen['observations']['AUS']=revised
                reqs={t:{**{k:o[k] for k in IDENTITY},'actions':record['accepted_candidates'] if t=='AUS' else [],'reason':'fixture'} for t,o in frozen['observations'].items()}
                plan=to_native_plan(reqs,frozen['observations'],step_hours=1)
                disabled=copy.deepcopy(plan);disabled.pop('native_diplomacy_send')
                with self.assertRaises(ValueError):validate_plan(disabled)
                if scenario=='restarted':game.creation_time+=1
                elif scenario=='stale':game.date+=1
                else:game.unknown_post=True
                output=root/'turn'
                with self.assertRaises((RuntimeError,NativeRpcError)):NativeTurn(game,plan,output,poll_interval=0).run()
                self.assertFalse(any(op=='native_clock_v1' and w.startswith('step ') for op,w,_ in game.calls))
                self.assertEqual(sum(w.startswith('post_access ') for _,w,_ in game.calls),1 if scenario=='unknown' else 0)
                with self.assertRaises(FileExistsError):NativeTurn(game,plan,output).run()

    def test_exact_pending_guards_wrong_direction_and_outbox_lifetime(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);game=DiplomacyGame(folder)
            game.call(dip.OPERATION,f'post_access {game.date} AUS GER',request_id='fixture.send');game.date+=1
            frozen=collect(game,root/'capture',dip.REPLY);block=frozen['observations']['GER']['diplomacy_actions_native']
            args=dip.bind(dip.REPLY,{'incoming_handle':'0x123','decision':'accept'},block,country='GER',date_raw=game.date,own_index=1)
            raw=dip.read_state(block,dip.REPLY,args)
            for key,value in [('incoming_handle','0x999'),('action_handle','0x999'),('from_index',12),('to_index',2),('action_date_raw',game.date)]:
                bad=copy.deepcopy(raw);bad['inbox']['requests'][0][key]=value
                with self.subTest(key=key),self.assertRaises(ValueError):dip.baseline(dip.REPLY,args,bad)
            bad=copy.deepcopy(raw);bad['inbox']['requests']=[];bad['inbox']['native_count']=0
            with self.assertRaises(ValueError):dip.baseline(dip.REPLY,args,bad)
            bad['relation'].update(requested_direction_matches=0,reverse_direction_matches=1,active=False)
            self.assertFalse(dip.effect(dip.REPLY,args,bad))
            bad['relation'].update(requested_direction_matches=1,reverse_direction_matches=0,active=True)
            self.assertTrue(dip.effect(dip.REPLY,args,bad))
            bad['relation']['relation_owner']='recipient_country'
            self.assertFalse(dip.effect(dip.REPLY,args,bad))
            sender=collect(game,root/'send_capture',dip.SEND)['observations']['AUS']['diplomacy_actions_native']
            with self.assertRaisesRegex(ValueError,'prior local Post'):dip.bind(dip.SEND,{'recipient':'GER'},sender,country='AUS',date_raw=game.date,own_index=11)
            game.sent.clear();game.played='AUS'
            outgoing=game.call(dip.OPERATION,f'read_outgoing {game.date} AUS GER',request_id='after.restart')
            self.assertIsNone(outgoing['local_queue_accepted']);self.assertEqual(outgoing['recipient_decision'],'unknown')
            self.assertFalse(dip.submission(dict(actor='AUS',recipient='GER',expected_date=game.date),{'outgoing':outgoing}))

    def test_interrupted_submission_resumes_clock_without_resending_or_cross_process_reuse(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);game=DiplomacyGame(folder);frozen=collect(game,root/'capture',dip.SEND)
            args=dip.bind(dip.SEND,{'recipient':'GER'},frozen['observations']['AUS']['diplomacy_actions_native'],country='AUS',date_raw=game.date,own_index=11)
            plan=dict(schema='iron.native-turn.v1',step_hours=13,native_diplomacy_send=True,countries=[dict(tag='AUS',actions=[dict(id='send',kind=dip.SEND,**args)]),dict(tag='GER',actions=[])])
            start=game.date;gate={'pending':True}
            def pending(turn,controls):return {'pending':[{'id':'decision'}] if gate['pending'] and turn.date_raw>start else []}
            options=dict(save_dir=game.save_dir,event_provider=pending,poll_interval=0)
            output=root/'turn';self.assertEqual(NativeTurn(game,plan,output,**options).run()['status'],'interrupted')
            game.creation_time+=1
            with self.assertRaisesRegex(RuntimeError,'process identity'):NativeTurn(game,plan,output,**options).resume_interrupted()
            game.creation_time-=1;gate['pending']=False
            result=NativeTurn(game,plan,output,**options).resume_interrupted()
            self.assertEqual(result['status'],'completed');self.assertFalse(result['effects'][0]['effect_observed_after_clock'])
            self.assertTrue(result['effects'][0]['submission_record_present_after_clock'])
            self.assertEqual(sum(w.startswith('post_access ') for _,w,_ in game.calls),1)

    def test_external_ai_target_same_schema_revision_and_async_effect_active_is_not_attributed(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);game=DiplomacyGame(folder);game.ai['FRA']=True;game.respond_on_clock=True
            record,plan,result=player_chain(game,root/'external',dip.SEND,'AUS',{'recipient':'FRA'})
            self.assertEqual({r['tag'] for r in plan['countries']},{'AUS','GER'})
            self.assertTrue(game.ai['FRA'])
            self.assertNotIn('FRA',record['base_observation']['diplomacy_actions_native']['outgoing'])
            self.assertIn('FRA',record['proposed_observation']['diplomacy_actions_native']['outgoing'])
            baseline=record['results'][0]['sender_target_baseline']
            self.assertEqual(set(baseline),{'identity','outgoing','relation'})
            query=frozen_query(record['proposed_observation'],record['proposed_identity'],{'collection':'native_diplomacy_outgoing','ids':['FRA']})
            self.assertEqual(query['total'],1);self.assertEqual(query['rows'][0]['recipient'],'FRA')
            self.assertFalse(any(w.startswith('inbox ') for _,w,_ in game.calls))
            self.assertFalse(any(op=='native_control_v1' and 'FRA' in w.split() for op,w,_ in game.calls))
            effect=result['effects'][0]
            self.assertTrue(effect['submission_record_present_after_clock'])
            self.assertFalse(effect['effect_observed_after_clock']);self.assertFalse(effect['access_effect_verified'])
            outgoing=effect['observed']['outgoing']
            self.assertEqual(outgoing['result'],'effect_active');self.assertFalse(outgoing['effect_attributed_to_local_request'])
            self.assertEqual(outgoing['recipient_decision'],'unknown');self.assertEqual(outgoing['delivery_status'],'unknown')

    def test_real_sender_readback_variants_preserve_submission_without_claiming_response(self):
        fixture=json.loads((Path(__file__).parent/'fixtures'/'diplomacy_sender_results_v5.json').read_text(encoding='utf-8'))
        self.assertEqual(fixture['observations']['FIN']['outgoing']['result'],'effect_active')
        self.assertEqual(fixture['observations']['IRE']['outgoing']['result'],'queue_accepted_delivery_unknown')
        for actor,raw in fixture['observations'].items():
            with self.subTest(actor=actor):
                o=raw['outgoing'];r=raw['relation']
                args=dict(actor=actor,recipient=o['recipient'],expected_date=o['local_post_date_raw'],
                          own_native_index=r['actor_index'],actor_index=r['actor_index'],recipient_index=r['recipient_index'])
                self.assertTrue(dip.submission(args,raw,after_clock=True))
                self.assertFalse(dip.effect(dip.SEND,args,raw,after_clock=True))
                self.assertEqual(o['recipient_decision'],'unknown');self.assertEqual(o['delivery_status'],'unknown')
                self.assertFalse(o['effect_attributed_to_local_request'])
                lost=copy.deepcopy(raw);lost['outgoing'].update(local_queue_accepted=None,local_post_date_raw=None)
                self.assertFalse(dip.submission(args,lost,after_clock=True))

    def test_external_target_maximum_prefix_fits_native_request_id_without_changing_short_ids(self):
        for length,suffix in ((44,'identity'),(45,'id')):
            with self.subTest(length=length),tempfile.TemporaryDirectory() as folder:
                root=Path(folder);game=DiplomacyGame(folder);game.ai['FRA']=True
                frozen=collect(game,root/'capture',dip.SEND);own=frozen['observations']['AUS'];raw=frozen['snapshots']['AUS']
                prefix='x'*length
                record=build_player_proposals(game,root,'AUS',[dict(type=dip.SEND,args={'recipient':'FRA'})],own,
                    request_prefix=prefix,audit_context={'base_observation':own,'native_snapshot':raw})
                self.assertEqual(record['status'],'built')
                target_ids=[rid for op,wire,rid in game.calls if wire.startswith('country_identity ')]
                self.assertEqual(target_ids,[prefix+'.p01.target.'+suffix])
                self.assertTrue(all(len(rid)<=64 for _,_,rid in game.calls))
                bad=copy.deepcopy(record);bad['results'][0]['sender_target_baseline']['identity']['index']=99
                with self.assertRaisesRegex(ValueError,'identity/date/relationship mismatch'):merge_proposal_candidates(own,bad)

    def test_later_capture_retains_external_target_from_own_journals_after_restart_without_reproposal(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);game=DiplomacyGame(folder);game.ai['FRA']=True
            player_chain(game,root/'first',dip.SEND,'AUS',{'recipient':'FRA'})
            before_posts=sum(w.startswith('post_access ') for _,w,_ in game.calls)
            for restart in (False,True):
                if restart:game.creation_time+=1;game.sent.clear()
                frozen=collect(game,root/('next_restart' if restart else 'next'),dip.SEND)
                own=frozen['observations']['AUS'];block=own['diplomacy_actions_native']
                query=frozen_query(own,{k:own[k] for k in IDENTITY},{'collection':'native_diplomacy_outgoing','ids':['FRA']})
                self.assertEqual(query['total'],1)
                row=query['rows'][0]
                self.assertEqual(row['historical_target_index_schema'],'iron.diplomacy-own-targets.v1')
                self.assertEqual(row['historical_submission_sources'][0]['outcome'],'queue_accepted')
                self.assertTrue(game.ai['FRA'])
                self.assertFalse(any(w.startswith('inbox ') for _,w,_ in game.calls))
                if restart:
                    self.assertIsNone(row['outgoing']['local_queue_accepted'])
                    self.assertEqual(row['outgoing']['result'],'send_evidence_unavailable')
                    self.assertEqual(row['outgoing']['recipient_decision'],'unknown')
                with self.assertRaisesRegex(ValueError,'prior .*Post'):dip.bind(dip.SEND,{'recipient':'FRA'},block,country='AUS',date_raw=game.date,own_index=11)
                journals={p.stem:json.loads(p.read_text()) for p in game.journal.glob('*.json')}
                self.assertTrue(dip.validate_target_index(block,journals))
            self.assertEqual(sum(w.startswith('post_access ') for _,w,_ in game.calls),before_posts)

    def test_pending_intent_is_unknown_target_not_success_and_other_country_journal_is_private(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);game=DiplomacyGame(folder)
            pending={'intent':dict(pid=90,creation_time=190,operation=dip.OPERATION,payload=f'post_access {game.date-1} AUS FRA',request_id='own.pending'),'status':'pending'}
            foreign=copy.deepcopy(pending);foreign['intent'].update(payload=f'post_access {game.date-1} GER FRA',request_id='foreign.pending')
            rejected=copy.deepcopy(pending);rejected['intent'].update(payload=f'post_access {game.date-1} AUS GER',request_id='own.rejected')
            rejected.update(status='received',receipt=dict(id='own.rejected',ok=True,thread_id=4,main_thread_id=4,result=dict(ok=False,posted=False,queue_accepted=False)))
            for row in (pending,foreign,rejected):(game.journal/(row['intent']['request_id']+'.json')).write_text(json.dumps(row),encoding='utf-8')
            own=collect(game,root/'capture',dip.SEND)['observations']['AUS']
            index=own['diplomacy_actions_native']['outgoing_target_index']
            self.assertEqual(set(index['targets']),{'FRA'})
            self.assertEqual(index['targets']['FRA'][0]['outcome'],'unknown')
            self.assertEqual(index['targets']['FRA'][0]['request_id'],'own.pending')
            query=frozen_query(own,{k:own[k] for k in IDENTITY},{'collection':'native_diplomacy_outgoing','ids':['FRA']})
            self.assertIsNone(query['rows'][0]['outgoing']['local_queue_accepted'])
            self.assertNotIn('foreign.pending',json.dumps(own));self.assertNotIn('own.rejected',json.dumps(index))
            with self.assertRaisesRegex(ValueError,'prior own Post journal'):dip.bind(dip.SEND,{'recipient':'FRA'},own['diplomacy_actions_native'],country='AUS',date_raw=game.date,own_index=11)
