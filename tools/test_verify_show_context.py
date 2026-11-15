"""Frozen-show audit rejects ledger, repair, calendar and adjudication tampering."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

from verify_campaign import Audit
from verify_native_campaign import (audit_show_ledgers, audit_deal_repair, audit_observed_show_events,
                                    audit_published_activity, audit_show_clock_selection)
from negotiation_state import rebuild_state, export_summary
from show_context import deal_show, with_show_events, select_show_step
from show_context import native_date_hours
from test_negotiation_state import offer, response, record, TAGS


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')


class FrozenShowAuditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.show = dict(deal_gavel=True, micro_diplomacy=True, profiles={t:{} for t in TAGS},
                         deal_history=[record(1, offer(), response())])
        self.public = [dict(**response(), round=1), dict(country='GER', message='知道了', deals=[], round=1)]
        self.own = dict(match_id='audit', country='GER', turn_id=2, date='1939.8.20.12',
                        date_raw=60791195, public_board=[])
        self.observed = {tag:dict(self.own, country=tag) for tag in TAGS}

    def tearDown(self):
        self.temp.cleanup()

    def passed(self, audit):
        self.assertTrue(audit.checks)
        self.assertEqual([r for r in audit.checks if r['status'] != 'passed'], [])

    def save_ledgers(self):
        for n in range(1,4):
            summary = deal_show(self.show, [r for r in self.public if r['round'] < n], 2, TAGS)['public_deals']
            write(self.root/'public_deal_rounds'/f'r{n-1}.json', summary)
        state = rebuild_state(self.show['deal_history']+[record(2,*self.public)], TAGS, current_turn=2)
        write(self.root/'negotiation_state.json', state)
        write(self.root/'public_deals.json', export_summary(state))
        return state

    def test_ledger_and_each_round_are_rebuilt_not_trusted(self):
        state = self.save_ledgers()
        audit=Audit(self.root)
        audit_show_ledgers(audit,self.root,self.show,self.observed,self.public,{},TAGS,'good')
        self.passed(audit)
        for filename in ('negotiation_state.json','public_deals.json','public_deal_rounds/r0.json'):
            self.save_ledgers()
            path=self.root/filename
            value=json.loads(path.read_text('utf-8'))
            if filename=='negotiation_state.json': value['offers'][0]['refusal_turns']=[1,1]
            elif filename=='public_deals.json': value['archived'][0]['archive_reason']='只因沉默就归档'
            else: value['current'][0]['terms']['quantity']=999
            write(path,value)
            audit=Audit(self.root)
            audit_show_ledgers(audit,self.root,self.show,self.observed,self.public,{},TAGS,'bad')
            self.assertTrue(any(r['status']=='failed' for r in audit.checks),filename)

    def test_calendar_backstage_and_extra_public_fields_cannot_be_forged(self):
        from host_evidence import build_host_evidence
        show=dict(self.show, war_milestone={'actor':'GER','target':'POL','date':'1939.9.1.12'},
                  backstage_gm=True,host_evidence=build_host_evidence())
        show=deal_show(show,[],2,TAGS)
        observed={tag:with_show_events(own,show) for tag,own in self.observed.items()}
        audit=Audit(self.root);audit_observed_show_events(audit,observed,show,'good');self.passed(audit)
        for change in ('calendar','classification','private_field'):
            forged=copy.deepcopy(observed)
            rows=forged['GER']['public_board']
            if change=='calendar': rows[0]['facts']['remaining_game_hours']=0
            elif change=='classification': rows[1]['facts']['adjudication']['counts']['legal_rejection']=55
            else: rows[2]['facts']['SECRET_PRIVATE_ORDER']='hidden'
            audit=Audit(self.root);audit_observed_show_events(audit,forged,show,'bad')
            self.assertTrue(any(r['status']=='failed' for r in audit.checks),change)

    def test_published_classification_uses_original_issues_and_explicit_mode(self):
        from activity_public import public_activity_event
        issue={'country':'GER','stage':'proposal_legality','status':'rejected',
               'details':{'build_receipt':{'ok':False,'posted':False,'can_execute':False}}}
        write(self.root/'interface_issues'/'GER.1.json',issue)
        result={'match_id':'audit','turn_id':2,'final_save':{'parsed_date':'1939.8.20.12'},'actions':[]}
        event=public_activity_event(result,TAGS,mode='adjudication_v1',issues=[issue])
        result['public_events']=[event]
        show={'publish_activity_counts':True,'backstage_gm':True}
        audit=Audit(self.root);audit_published_activity(audit,self.root,result,TAGS,show,'good');self.passed(audit)
        for change in ('legal_as_transport','legacy_mode','extra_secret'):
            forged=copy.deepcopy(result);e=forged['public_events'][0]
            if change=='legal_as_transport':
                e['facts']['countries'][0].update(legal_rejection_count=0,transport_failure_count=1,interface_issue_count=1)
            elif change=='legacy_mode':e['source'].pop('mode')
            else:e['facts']['private_command']='SECRET'
            audit=Audit(self.root);audit_published_activity(audit,self.root,forged,TAGS,show,'bad')
            self.assertEqual(audit.checks[-1]['status'],'failed')
        legacy=public_activity_event(result,TAGS,{'GER':1,'ITA':0})
        old=dict(result,public_events=[legacy]);audit=Audit(self.root)
        audit_published_activity(audit,self.root,old,TAGS,{'publish_activity_counts':True},'old');self.passed(audit)

    def test_calendar_selection_is_derived_from_current_frozen_date(self):
        config={'turn_limit':2,'turn_calendar':['1939.8.21.12','1939.8.23.12'],
                'clock_policy':{'peace_hours':120,'war_hours':24,'critical_hours':12}}
        date=60791195
        self.assertEqual(native_date_hours('1939.8.20.12'),date)
        selection=select_show_step(config,1,date,at_war=False)
        audit=Audit(self.root);audit_show_clock_selection(audit,selection,config,1,date,False,[],None,'good');self.passed(audit)
        self.assertEqual(selection['step_hours'],24)
        forged=dict(selection,step_hours=120)
        audit=Audit(self.root);audit_show_clock_selection(audit,forged,config,1,date,False,[],None,'bad')
        self.assertEqual(audit.checks[-1]['status'],'failed')

    def repair_pair(self):
        show=deal_show(self.show,[],2,TAGS)
        original=dict(country='GER',message='我先等一等')  # Truly missing mandatory deals.
        revised=dict(country='GER',message='这次先不报价。',deals=[])
        error='Invalid diplomacy identity or schema'
        label='diplomacy_GER_deal_repair1'
        from show_context import deal_repair_messages
        messages=deal_repair_messages(original,error,show['public_deals'],TAGS)
        source={'country':'GER','phase':'diplomacy','response':original,'normalized_response':revised,'request_config':{'model':'same'},
                'deal_repair':{'model_call':label,'error':error,'method':'undelivered_public_deal_reanswer.v1'}}
        repaired={'country':'GER','phase':'public_deal_repair','response':revised,'messages':messages,'request_config':{'model':'same'}}
        return show,source,{label:repaired}

    def test_true_reanswer_can_change_speech_but_not_forge_error_or_context(self):
        show,source,calls=self.repair_pair()
        audit=Audit(self.root);audit_deal_repair(audit,source,calls,show,[],2,TAGS,'good');self.passed(audit)
        for change in ('error','summary','model','raw','response','schema','participants'):
            forged_source,forged_calls=copy.deepcopy(source),copy.deepcopy(calls)
            repaired=next(iter(forged_calls.values()))
            payload=json.loads(repaired['messages'][1]['content'])
            if change=='error':payload['validation_error']='made up'
            elif change=='summary':payload['public_deals']['current']=[]
            elif change=='model':repaired['request_config']['model']='other'
            elif change=='raw':forged_source['response']['message']='different raw'
            elif change=='schema':payload['deal_schema']='invented'
            elif change=='participants':payload['participants']=['GER','POL']
            else:forged_source['normalized_response']['message']='not model output'
            repaired['messages'][1]['content']=json.dumps(payload,ensure_ascii=False)
            audit=Audit(self.root);audit_deal_repair(audit,forged_source,forged_calls,show,[],2,TAGS,'bad')
            self.assertTrue(any(r['status']=='failed' for r in audit.checks),change)


if __name__=='__main__':unittest.main()
