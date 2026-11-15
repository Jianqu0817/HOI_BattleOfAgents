"""Opt-in advisor capture -> native quote -> sealed execution -> offline audit."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import native_advisor_actions as advisor
from test_native_advisor_actions import FIXTURE
from test_trade_player_execution import TradeGame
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


class AdvisorGame(TradeGame):
    advisor_status = NativeGame.advisor_status
    advisor_state = NativeGame.advisor_state

    def __init__(self, folder, *, unknown=False):
        super().__init__(folder)
        self.advisor_unknown = unknown
        self.chief = copy.deepcopy(FIXTURE['phases'][0]['quote']['before'])
        mapping = {FIXTURE['phases'][0]['quote']['old']: 'old_chief', FIXTURE['phases'][0]['quote']['new']: 'new_chief'}
        for i, row in enumerate(self.chief['candidates']): row['id'] = mapping.get(row['id'], 'other_'+str(i))
        self.chief['active_set'] = 'old_chief'

    def advisor_snapshot(self):
        value = copy.deepcopy(self.chief)
        value.update(country_index=self.index[self.played],date_raw=self.date)
        return value

    def call(self, op, payload='', *, request_id):
        if op != advisor.OPERATION: return super().call(op,payload,request_id=request_id)
        self.calls.append((op,payload,request_id));w=payload.split()
        if w[0]=='status':
            result={key:True for key in ('ready','abi_ready','live_validated','normal_command_queue','advisor_change','signed_cp_lifecycle','empty_effect_resource_neutral_traits_only')}
            result.update(operation=op,live_validated_scope='ITA army_chief replace/remove/add')
        elif w[0]=='list':
            result={'ok':True,'snapshot':self.advisor_snapshot()}
        else:
            before=self.advisor_snapshot();rows={r['id']:r for r in before['candidates']}
            old,new=(w[3],w[4]) if w[0]=='quote' else (w[5],w[6])
            q=copy.deepcopy(FIXTURE['phases'][0]['quote'])
            reserved=before['command_power_allocated_raw']; cp=before['command_power_raw']
            if old!='-' and rows[old]['allocation_bound']:
                reserved-=rows[old]['allocation_raw'];cp=min(cp,before['command_power_cap_raw']-reserved)
            if new!='-':reserved+=rows[new]['allocation_raw']
            context=','.join(map(str,(before['command_power_cap_raw'],before['command_power_allocated_raw'],0,0,
                          rows[old]['allocation_raw'] if old!='-' else 0,int(rows[old]['allocation_bound']) if old!='-' else 0,
                          rows[new]['allocation_raw'] if new!='-' else 0,cp,reserved)))
            total=(rows[old]['removal_pp_cost_raw'] if old!='-' else 0)+(rows[new]['pp_cost_raw'] if new!='-' else 0)
            posted=w[0]=='change_post'
            q.update(operation=op,before=before,old=old,new=new,total_pp_cost_raw=total,
                old_removal_pp_cost_raw=rows[old]['removal_pp_cost_raw'] if old!='-' else 0,
                new_pp_cost_raw=rows[new]['pp_cost_raw'] if new!='-' else 0,cp_context=context,
                expected_command_power_after_raw=cp,expected_command_power_allocated_after_raw=reserved,
                command_power_cap_clamp_loss_raw=before['command_power_raw']-cp,posted=posted,queue_accepted=posted)
            if w[0]!='quote':
                assert w[4]==before['active_set'] and int(w[7])==before['political_power_raw'] and w[11]==context
            result=q
            if posted:
                if self.advisor_unknown:raise NativeRpcError('unknown advisor post',request_id=request_id,outcome='unknown')
                self.chief.update(political_power_raw=before['political_power_raw']-total,command_power_raw=cp,
                                  command_power_allocated_raw=reserved,active_set=new)
                for row in self.chief['candidates']:
                    row.update(selected=row['id']==new,allocation_bound=row['id']==new)
        record={'intent':dict(pid=self.pid,creation_time=self.creation_time,operation=op,payload=payload,request_id=request_id),
                'status':'received','receipt':dict(ok=True,id=request_id,thread_id=4,main_thread_id=4,result=result)}
        (self.journal/(request_id+'.json')).write_text(json.dumps(record),encoding='utf-8')
        return copy.deepcopy(result)


def collect(game, folder, enabled=True):
    world=dict(source={},countries={'AUS':{},'GER':{}},states={},provinces={},public_wars=[])
    with patch('native_capture.read_world',return_value=world),patch('native_events.read_pending',return_value={'pending':[]}):
        return capture(game,['AUS','GER'],Path(folder)/'capture','advisor-test',1,map_context={},native_advisors=enabled)


class AdvisorPlayerExecutionTests(unittest.TestCase):
    def test_capture_native_quote_revision_seal_turn_and_independent_audit(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);game=AdvisorGame(folder);frozen=collect(game,folder)
            own=frozen['observations']['AUS'];raw=frozen['snapshots']['AUS']
            query=frozen_query(own,{k:own[k] for k in IDENTITY},{'collection':'native_advisor_candidates'})
            self.assertEqual(query['total'],5)
            targets=[dict(type=advisor.KIND,args=dict(role='army_chief',old='old_chief',new='new_chief'))]
            record=build_player_proposals(game,root,'AUS',targets,own,request_prefix='prop.advisor',audit_context={'base_observation':own,'native_snapshot':raw})
            self.assertEqual(record['status'],'built',record)
            revised=merge_proposal_candidates(own,record)
            record.update(proposed_observation=revised,proposed_identity={k:revised[k] for k in IDENTITY},
                revision={'base_observation_id':own['observation_id'],'proposed_observation_id':revised['observation_id'],
                          'added_candidate_ids':revised['proposal_revision']['added_candidate_ids']})
            def write(name,value):
                path=root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(value),encoding='utf-8')
            write('native_proposals/AUS.json',record);write('native_proposals/base/AUS.json',own)
            write('model_calls/native_request_AUS.json',{'response':{'proposals':targets}})
            identity=dict(pid=game.pid,creation_time=game.creation_time)
            journals=lambda:{p.stem:json.loads(p.read_text()) for p in game.journal.glob('*.json')}
            audit=Audit(root);audit_proposal_revision(audit,root,revised,raw,journals(),identity,'proposal')
            self.assertTrue(all(r['status']=='passed' for r in audit.checks),audit.checks)
            frozen['observations']['AUS']=revised
            requests={tag:{**{k:o[k] for k in IDENTITY},'actions':record['accepted_candidates'] if tag=='AUS' else [],'reason':'advisor'} for tag,o in frozen['observations'].items()}
            validate_request(requests['AUS'],revised)
            p=to_native_plan(requests,frozen['observations'],step_hours=1)
            self.assertTrue(p['native_advisors']);self.assertNotIn('enable_management_actions',p)
            output=root/'turn';native=NativeTurn(game,p,output,save_dir=game.save_dir,poll_interval=0).run()
            self.assertTrue(native['effects'][0]['effect_observed_after_clock'])
            facts=[json.loads(row) for row in (output/'audience_facts.jsonl').read_text().splitlines()]
            effect=next(r for r in facts if r['event']=='action_effect')
            compatibility={'actions':[dict(country='AUS',action=record['accepted_candidates'][0],status='applied',effect_status='full',verification={'observations':effect['observed']})], 'final_save':{'sha256':native['save']['sha256']}}
            audit=Audit(root);audit_native_execution(audit,root,output,p,native,compatibility,journals(),identity,'advisor',skip_save_bytes=True)
            self.assertTrue(all(r['status']=='passed' for r in audit.checks),[r for r in audit.checks if r['status']!='passed'])
            self.assertEqual(sum(w.startswith('change_post ') for _,w,_ in game.calls),1)

    def test_optin_stale_native_context_unknown_post_and_clock_resume(self):
        with tempfile.TemporaryDirectory() as folder:
            game=AdvisorGame(folder);own=collect(game,folder,False)['observations']['AUS']
            self.assertNotIn('advisor_native',own);self.assertNotIn(advisor.KIND,own['action_options'])
            self.assertFalse(any(op==advisor.OPERATION for op,_,_ in game.calls))
        for scenario in ('disabled','stale','unknown','resume'):
            with self.subTest(scenario=scenario),tempfile.TemporaryDirectory() as folder:
                game=AdvisorGame(folder,unknown=scenario=='unknown');start=game.date
                q=game.call(advisor.OPERATION,'quote AUS army_chief old_chief new_chief',request_id='quote')
                args=advisor.bind(advisor.KIND,dict(role='army_chief',old='old_chief',new='new_chief'),q,country='AUS',date_raw=game.date,own_index=11)
                p=dict(schema='iron.native-turn.v1',step_hours=13,native_advisors=True,countries=[dict(tag='AUS',actions=[dict(id='advisor',kind=advisor.KIND,**args)]),dict(tag='GER',actions=[])])
                if scenario=='disabled':
                    p.pop('native_advisors')
                    with self.assertRaises(ValueError):validate_plan(p)
                    continue
                if scenario=='stale':game.chief['command_power_allocated_raw']+=1
                output=Path(folder)/'turn'
                if scenario=='resume':
                    gate={'pending':True}
                    def pending(turn,controls):return {'pending':[{'id':'decision'}] if gate['pending'] and turn.date_raw>start else []}
                    options=dict(save_dir=game.save_dir,event_provider=pending,poll_interval=0)
                    self.assertEqual(NativeTurn(game,p,output,**options).run()['status'],'interrupted')
                    gate['pending']=False
                    self.assertEqual(NativeTurn(game,p,output,**options).resume_interrupted()['status'],'completed')
                    self.assertEqual(sum(w.startswith('change_post ') for _,w,_ in game.calls),1)
                else:
                    with self.assertRaises((RuntimeError,NativeRpcError)):NativeTurn(game,p,output,poll_interval=0).run()
                    self.assertEqual(sum(w.startswith('change_post ') for _,w,_ in game.calls),1 if scenario=='unknown' else 0)
                    self.assertFalse(any(op=='native_clock_v1' and w.startswith('step ') for op,w,_ in game.calls))
                    with self.assertRaises(FileExistsError):NativeTurn(game,p,output).run()

    def test_other_runtime_role_rejection_and_pp_cp_conflicts(self):
        with tempfile.TemporaryDirectory() as folder:
            game=AdvisorGame(folder);frozen=collect(game,folder);own=frozen['observations']['AUS'];raw=frozen['snapshots']['AUS']
            record=build_player_proposals(game,Path(folder),'AUS',[dict(type=advisor.KIND,args=dict(role='political_advisor',old='old_chief',new='new_chief'))],own,request_prefix='other.role',audit_context={'base_observation':own,'native_snapshot':raw})
            self.assertEqual(record['status'],'rejected');self.assertIn('not captured',record['results'][0]['reason'])
            q=game.call(advisor.OPERATION,'quote AUS army_chief old_chief new_chief',request_id='q')
            args=advisor.bind(advisor.KIND,dict(role='army_chief',old='old_chief',new='new_chief'),q,country='AUS',date_raw=game.date,own_index=11)
            for other in (dict(id='focus',kind='focus.select',expected_date=game.date,expected_focus='-',focus='target'),
                          dict(id='decision',kind='decision.select',expected_date=game.date,decision='target',expected_pp_raw=1,expected_cost_raw=0)):
                p=dict(schema='iron.native-turn.v1',step_hours=1,native_advisors=True,enable_management_actions=True,countries=[dict(tag='AUS',actions=[dict(id='advisor',kind=advisor.KIND,**args),other]),dict(tag='GER',actions=[])])
                with self.assertRaises(ValueError):validate_plan(p)


if __name__=='__main__':unittest.main()
