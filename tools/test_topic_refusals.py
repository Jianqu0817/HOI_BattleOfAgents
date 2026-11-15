"""Unpriced topic refusals close directions without inventing a sale or price."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from negotiation_state import rebuild_state, export_summary
from showrunner import check_message, settings, micro_diplomacy_task
from show_context import deal_show, with_show_events, project_show_event
from verify_campaign import Audit
from verify_native_campaign import audit_show_ledgers

TAGS=['GER','ITA']


def refusal():
    return {'country':'GER','message':'地中海支援不买。','deals':[],
            'topic_refusals':[{'action':'refuse','topic_id':'ITA-GER-med','target':'ITA','direction':'地中海支援','quote':'地中海支援不买'}]}


def quiet():return {'country':'ITA','message':'我先处理现有防务。','deals':[],'topic_refusals':[]}
def record(turn,*rows):return {'turn_id':turn,'public_diplomacy':list(rows)}
def rebuild(rows):return rebuild_state(rows,TAGS,priced_deals=True,topic_refusals=True)


class TopicRefusalTests(unittest.TestCase):
    def test_distinct_consecutive_game_turns_stop_unpriced_direction(self):
        state=rebuild([record(1,refusal(),refusal()),record(2,refusal())])
        self.assertEqual(state['offers'],[])
        topic=state['topics'][0]
        self.assertEqual(topic['refusal_turns'],[1,2]);self.assertEqual(topic['status'],'stopped')
        self.assertEqual(len(topic['sources']),3);self.assertEqual(topic['created_turn'],1)
        summary=export_summary(state)
        self.assertEqual(summary['stopped_topics'][0]['topic_id'],'ITA-GER-med')
        self.assertEqual(summary['active_topics'],[]);self.assertIn('未报价议题关闭',topic['stop_reason'])
        self.assertEqual(summary['archived'],[])

    def test_same_turn_gap_silence_and_negative_analysis_never_fabricate_acceptance_or_refusal(self):
        first=rebuild([record(1,refusal(),refusal())])
        self.assertEqual(first['topics'][0]['refusal_turns'],[1])
        self.assertEqual(first['topics'][0]['status'],'refused')
        analysis={'country':'GER','message':'目前不清楚地中海支援的航程，但我没有拒绝。','deals':[],'topic_refusals':[]}
        state=rebuild([record(1,refusal()),record(2,analysis,quiet()),record(3,refusal())])
        self.assertEqual(state['topics'][0]['status'],'refused')
        self.assertEqual(state['topics'][0]['refusal_turns'],[1,3])
        self.assertEqual(rebuild([record(1,analysis,quiet())])['topics'],[])

    def test_reuse_stable_ids_and_preserve_parties_direction_and_original_quotes(self):
        for change in ('new_id','other_author','direction','quote'):
            row=refusal();event=row['topic_refusals'][0]
            if change=='new_id':event['topic_id']='new-id'
            elif change=='other_author':row['country']='ITA';event['target']='GER'
            elif change=='direction':event['direction']='东线支援'
            else:event['quote']='不存在的拒绝'
            with self.subTest(change=change),self.assertRaises(ValueError):rebuild([record(1,refusal()),record(2,row)])
        state=rebuild([record(1,refusal()),record(2,refusal()),record(3,refusal())])
        self.assertEqual(state['topics'][0]['refusal_turns'],[1,2]);self.assertEqual(state['topics'][0]['stopped_turn'],2)

    def reopened(self):
        text='地中海支援从8月20日前不可用改为8月21日可用。'
        return {'country':'ITA','message':text,'deals':[],
                'topic_refusals':[{'action':'reopen','topic_id':'ITA-GER-med-new','target':'GER','direction':'地中海支援',
                  'quote':text,'supersedes':'ITA-GER-med','changed_conditions':{'before':'8月20日前不可用','after':'8月21日可用'}}]}

    def test_only_original_proposer_reopens_after_public_concrete_change(self):
        history=[record(1,refusal()),record(2,refusal())]
        state=rebuild(history+[record(3,self.reopened())])
        self.assertEqual(state['topics'][0]['status'],'stopped');self.assertEqual(state['topics'][0]['refusal_turns'],[1,2])
        self.assertEqual(state['topics'][1]['status'],'reopened');self.assertEqual(state['topics'][1]['refusal_turns'],[])
        for change in ('actor','same','unspoken','reuse_id'):
            row=self.reopened();event=row['topic_refusals'][0]
            if change=='actor':row['country']='GER';event['target']='ITA'
            elif change=='same':event['changed_conditions']['after']=event['changed_conditions']['before']
            elif change=='unspoken':event['changed_conditions']['after']='免费提供'
            else:event['topic_id']='ITA-GER-med'
            with self.subTest(change=change),self.assertRaises(ValueError):rebuild(history+[record(3,row)])

    def test_opt_in_schema_and_private_boundary_keep_legacy_v2_unchanged(self):
        base={'deal_gavel':True,'micro_diplomacy':True,'priced_deals':True}
        self.assertNotIn('topic_refusals',settings(base,TAGS))
        self.assertEqual(micro_diplomacy_task(1,base),micro_diplomacy_task(1,dict(base,topic_refusals=False)))
        for flags in ({'topic_refusals':True},{**base,'topic_refusals':1}):
            with self.assertRaises(ValueError):settings(flags,TAGS)
        plain={'country':'GER','message':'暂不报价','deals':[]}
        check_message(plain,'GER',TAGS,1,deal_gavel=True,priced_deals=True)
        with self.assertRaises(ValueError):check_message(plain,'GER',TAGS,1,deal_gavel=True,priced_deals=True,topic_refusals=True)
        with self.assertRaises(ValueError):check_message(dict(refusal(),to='ITA'),'GER',TAGS,1,private=True,deal_gavel=True,priced_deals=True,topic_refusals=True)
        state=rebuild_state([record(1,dict(refusal(),to='ITA'),dict(refusal(),visibility='player_private'))],TAGS,priced_deals=True,topic_refusals=True)
        self.assertEqual(state['topics'],[])
        legacy=export_summary(rebuild_state([record(1,plain)],TAGS,priced_deals=True))
        self.assertNotIn('stopped_topics',legacy);self.assertNotIn('topic_schema',legacy)

    def test_show_projection_and_frozen_audit_preserve_stable_public_topics(self):
        show={'deal_gavel':True,'priced_deals':True,'topic_refusals':True,'profiles':{t:{}for t in TAGS},'deal_history':[record(1,refusal())]}
        public=[dict(refusal(),round=1)]
        own={'match_id':'topic','country':'GER','turn_id':2,'date':'1939.8.17.12','date_raw':60791123}
        derived=deal_show(show,public,2,TAGS)
        board=with_show_events(own,derived,public)['public_board']
        self.assertEqual(project_show_event(board[-1])['facts']['stopped_topics'][0]['topic_id'],'ITA-GER-med')
        self.assertNotIn('sources',project_show_event(board[-1])['facts']['stopped_topics'][0])
        with tempfile.TemporaryDirectory()as folder:
            root=Path(folder)
            for number in range(1,4):
                path=root/'public_deal_rounds'/f'r{number-1}.json';path.parent.mkdir(exist_ok=True)
                path.write_text(json.dumps(deal_show(show,[r for r in public if r['round']<number],2,TAGS)['public_deals']),encoding='utf-8')
            state=rebuild(show['deal_history']+[record(2,*public)])
            for name,value in [('negotiation_state.json',state),('public_deals.json',export_summary(state))]:
                (root/name).write_text(json.dumps(value),encoding='utf-8')
            audit=Audit(root);audit_show_ledgers(audit,root,show,{t:dict(own,country=t)for t in TAGS},public,{},TAGS,'good')
            self.assertTrue(all(r['status']=='passed'for r in audit.checks),audit.checks)
            state['topics'][0]['refusal_turns']=[1,1]
            (root/'negotiation_state.json').write_text(json.dumps(state),encoding='utf-8')
            audit=Audit(root);audit_show_ledgers(audit,root,show,{t:dict(own,country=t)for t in TAGS},public,{},TAGS,'bad')
            self.assertTrue(any(r['status']=='failed'for r in audit.checks))

    def test_real_public_call_accepts_topics_without_price_and_repairs_missing_field(self):
        from model_trial import call_country
        from test_native_proposals import proposal_observation
        from test_showrunner import CONFIG
        own=proposal_observation()[0];tags=['AUS','ITA']
        show=settings({'deal_gavel':True,'micro_diplomacy':True,'priced_deals':True,'topic_refusals':True},tags)
        row=refusal();row['country']='AUS'
        samples=[]
        def complete(config,messages):
            payload=json.loads(messages[1]['content']);samples.append(payload)
            if 'validation_error'in payload:self.assertIn('topic_refusals',payload['deal_schema']);return row,{'requested_model':CONFIG['model']}
            return {k:v for k,v in row.items()if k!='topic_refusals'},{'requested_model':CONFIG['model']}
        with tempfile.TemporaryDirectory()as folder,patch('model_trial.complete',side_effect=complete):
            value=call_country(Path(folder),CONFIG,own,'diplomacy',[],tags=tags,show_config=show)
            self.assertEqual(value,row);self.assertEqual(len(samples),2)
            derived=deal_show(show,[value],own['turn_id'],tags)
            self.assertEqual(derived['public_deals']['active_topics'][0]['topic_id'],'ITA-GER-med')
        with tempfile.TemporaryDirectory()as folder,patch('model_trial.complete',return_value=(row,{'requested_model':CONFIG['model']}))as complete:
            value=call_country(Path(folder),CONFIG,own,'diplomacy',[],tags=tags,show_config=show)
            self.assertEqual(value,row);self.assertEqual(complete.call_count,1)


if __name__=='__main__':unittest.main()
