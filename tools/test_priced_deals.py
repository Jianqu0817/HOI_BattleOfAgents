"""Opt-in double-leg prices are spoken, numeric and independently executable."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from negotiation_state import check_deals, rebuild_state, export_summary
from showrunner import settings, check_message, micro_diplomacy_task
from show_context import deal_show, with_show_events, project_show_event, deal_repair_messages
from verify_campaign import Audit
from verify_native_campaign import audit_show_ledgers, audit_deal_repair
from test_negotiation_state import offer, response, record, TAGS


def priced_offer():
    row=offer()
    row['message']='我提供东线100架空援，要价5万燃油。'
    event=row['deals'][0];event['quote']='我提供东线100架空援，要价5万燃油'
    event['terms'].update(exchange='要价5万燃油',exchange_quantity=5,exchange_unit='万燃油',exchange_capability='fuel_transfer')
    return row


class PricedDealTests(unittest.TestCase):
    def test_explicit_flag_preserves_v1_settings_and_prompts(self):
        base={'deal_gavel':True,'micro_diplomacy':True}
        self.assertNotIn('priced_deals',settings(base,TAGS))
        self.assertEqual(micro_diplomacy_task(1,base),micro_diplomacy_task(1,dict(base,priced_deals=False)))
        with self.assertRaisesRegex(ValueError,'priced_deals must be boolean'):
            settings(dict(base,priced_deals=1),TAGS)
        with self.assertRaisesRegex(ValueError,'requires deal_gavel'):
            settings({'priced_deals':True,'micro_diplomacy':True},TAGS)
        self.assertIn('exchange_quantity',micro_diplomacy_task(1,dict(base,priced_deals=True)))
        check_deals(offer(),TAGS)
        self.assertEqual(rebuild_state([record(1,offer())],TAGS)['schema'],'iron.public-deals.v1')

    def test_service_window_without_counterparty_price_is_not_a_priced_offer(self):
        row=offer();event=row['deals'][0]
        row['message']='我卖1个巡逻窗口，德国提供橡胶和铬，数量由德国报价。'
        event['quote']=row['message'];event['terms'].update(quantity=1,unit='巡逻窗口',exchange='德国提供橡胶和铬，数量由德国报价')
        check_deals(row,TAGS)  # Historical v1 data keeps its original contract.
        with self.assertRaisesRegex(ValueError,'exchange_quantity'):
            check_message(row,'GER',TAGS,1,deal_gavel=True,priced_deals=True)
        with self.assertRaises(ValueError):rebuild_state([record(1,row)],TAGS,priced_deals=True)
        check_message({'country':'GER','message':'还没定价，先讨论','deals':[]},'GER',TAGS,1,deal_gavel=True,priced_deals=True)

    def test_price_metadata_must_match_verbatim_spoken_arabic_amount_and_unit(self):
        good=priced_offer();check_deals(good,TAGS,priced_deals=True)
        for change in ('silent_price','wrong_amount','wrong_unit','chinese_only','service_number','missing','zero','bool','nan'):
            row=copy.deepcopy(good);terms=row['deals'][0]['terms']
            if change=='silent_price':terms['exchange']='要价6万燃油';terms['exchange_quantity']=6
            elif change=='wrong_amount':terms['exchange_quantity']=50
            elif change=='wrong_unit':terms['exchange_unit']='吨燃油'
            elif change=='chinese_only':
                row['message']=row['message'].replace('5万','五万');row['deals'][0]['quote']=row['message'];terms['exchange']='要价五万燃油'
            elif change=='service_number':
                row['message']='我提供东线100架空援，要价由对方另报。';row['deals'][0]['quote']=row['message'];terms['exchange']='要价由对方另报';terms['exchange_quantity']=100
            elif change=='missing':terms.pop('exchange_unit')
            elif change=='zero':terms['exchange_quantity']=0
            elif change=='bool':terms['exchange_quantity']=True
            else:terms['exchange_quantity']=float('nan')
            with self.subTest(change=change),self.assertRaises(ValueError):check_deals(row,TAGS,priced_deals=True)
        row=priced_offer();row['message']=row['message'].replace('5万','15万');row['deals'][0]['quote']=row['message'];row['deals'][0]['terms']['exchange']='要价15万燃油'
        with self.assertRaises(ValueError):check_deals(row,TAGS,priced_deals=True)

    def test_both_legs_are_independently_confirmed_and_preserved_in_public_projection(self):
        proof={'status':'confirmed','evidence':'接口能力已验'}
        state=rebuild_state([record(1,priced_offer())],TAGS,{'air_support':proof},priced_deals=True)
        row=state['offers'][0]
        self.assertEqual(state['schema'],'iron.public-deals.v2')
        self.assertEqual(row['capability'],proof)
        self.assertEqual(row['exchange_capability'],{'status':'unconfirmed'})
        summary=export_summary(state)
        show={'deal_gavel':True,'priced_deals':True,'profiles':{t:{}for t in TAGS}}
        derived=deal_show(show,[priced_offer()],1,TAGS)
        self.assertEqual(derived['public_deals']['current'][0]['exchange_capability']['status'],'unconfirmed')
        own={'country':'GER','match_id':'price','turn_id':1,'date':'1939.8.14.12','date_raw':60791051}
        event=with_show_events(own,dict(show,public_deals=summary),[dict(priced_offer(),round=1)])['public_board'][-1]
        projected=project_show_event(event)
        self.assertEqual(projected['facts']['schema'],'iron.public-deals.v2')
        self.assertEqual(projected['facts']['current'][0]['exchange_capability']['status'],'unconfirmed')

    def test_even_empty_v2_summary_exposes_only_public_capability_catalog(self):
        caps={'naval_support':{'status':'confirmed','evidence':'海军任务接口已验','SECRET_OBJECT':88},
              'fuel_transfer':{'status':'unconfirmed','evidence':'本场未开放','private_inventory':999}}
        state=rebuild_state([],TAGS,caps,priced_deals=True)
        summary=export_summary(state)
        self.assertEqual(summary['capability_catalog'],[
            {'key':'fuel_transfer','status':'unconfirmed','evidence':'本场未开放'},
            {'key':'naval_support','status':'confirmed','evidence':'海军任务接口已验'}])
        self.assertNotIn('SECRET',json.dumps(summary));self.assertNotIn('private_inventory',json.dumps(summary))
        self.assertNotIn('capability_catalog',export_summary(rebuild_state([],TAGS,caps)))
        show={'deal_gavel':True,'priced_deals':True,'profiles':{t:{}for t in TAGS},'deal_capabilities':caps}
        derived=deal_show(show,[],1,TAGS)
        self.assertEqual(derived['public_deals']['capability_catalog'],summary['capability_catalog'])
        own={'country':'GER','match_id':'price','turn_id':1,'date':'1939.8.14.12','date_raw':60791051}
        event=with_show_events(own,derived)['public_board'][-1]
        self.assertEqual(project_show_event(event)['facts']['capability_catalog'],summary['capability_catalog'])
        repair=deal_repair_messages({'country':'GER','message':'待定'},'missing',summary,TAGS,priced_deals=True)
        self.assertEqual(json.loads(repair[1]['content'])['public_deals']['capability_catalog'],summary['capability_catalog'])

    def test_reopen_and_reiteration_keep_price_and_refusal_contract(self):
        rows=[record(1,priced_offer(),response()),record(2,priced_offer(),response())]
        state=rebuild_state(rows,TAGS,priced_deals=True)
        self.assertEqual(state['offers'][0]['status'],'archived')
        revised=priced_offer();event=revised['deals'][0]
        revised['message']='现在要价6万燃油，付款从5改为6万。';event.update(action='reopen',offer_id='GER-3-air',supersedes='GER-1-air',change_reason='付款从5改为6万',quote=revised['message'])
        event['terms'].update(exchange='要价6万燃油',exchange_quantity=6)
        state=rebuild_state(rows+[record(3,revised)],TAGS,priced_deals=True)
        self.assertEqual(state['offers'][-1]['terms']['exchange_quantity'],6)
        revised['deals'][0]['terms']['exchange_quantity']=5
        with self.assertRaises(ValueError):rebuild_state(rows+[record(3,revised)],TAGS,priced_deals=True)

    def test_real_prompt_reanswer_requires_price_and_audit_rebuilds_v2(self):
        from model_trial import call_country
        from test_native_proposals import proposal_observation
        from test_showrunner import CONFIG
        own=proposal_observation()[0];tags=['AUS','ITA']
        show=settings({'deal_gavel':True,'micro_diplomacy':True,'priced_deals':True},tags)
        invalid=offer();invalid['country']='AUS'
        valid=priced_offer();valid['country']='AUS'
        responses=[]
        def complete(config,messages):
            payload=json.loads(messages[1]['content']);responses.append(payload)
            if 'validation_error'in payload:
                self.assertIn('exchange_quantity',payload['deal_schema']);self.assertEqual(payload['participants'],tags)
                return valid,{'requested_model':CONFIG['model']}
            return invalid,{'requested_model':CONFIG['model']}
        with tempfile.TemporaryDirectory()as folder,patch('model_trial.complete',side_effect=complete):
            root=Path(folder)
            value=call_country(root,CONFIG,own,'diplomacy',[],tags=tags,show_config=show)
            self.assertEqual(value,valid);self.assertEqual(len(responses),2)
            calls={p.stem:json.loads(p.read_text('utf-8'))for p in(root/'model_calls').glob('*.json')}
            derived=deal_show(show,[],own['turn_id'],tags)
            audit=Audit(root)
            audit_deal_repair(audit,calls['diplomacy_AUS'],calls,derived,[],own['turn_id'],tags,'repair')
            self.assertTrue(all(r['status']=='passed'for r in audit.checks),audit.checks)
            public=[dict(value,round=1)]
            for n in range(1,4):
                visible=[r for r in public if r['round']<n]
                p=root/'public_deal_rounds'/f'r{n-1}.json';p.parent.mkdir(exist_ok=True)
                p.write_text(json.dumps(deal_show(show,visible,own['turn_id'],tags)['public_deals']),encoding='utf-8')
            state=rebuild_state([record(own['turn_id'],*public)],tags,priced_deals=True)
            for name,data in [('negotiation_state.json',state),('public_deals.json',export_summary(state))]:
                (root/name).write_text(json.dumps(data),encoding='utf-8')
            audit=Audit(root)
            # Exact call-summary checks above; here independently rebuild files.
            audit_show_ledgers(audit,root,show,{t:dict(own,country=t)for t in tags},public,{},tags,'v2')
            self.assertTrue(all(r['status']=='passed'for r in audit.checks),audit.checks)
            corrupt=copy.deepcopy(state);corrupt['offers'][0]['exchange_capability']={'status':'confirmed'}
            (root/'negotiation_state.json').write_text(json.dumps(corrupt),encoding='utf-8')
            audit=Audit(root);audit_show_ledgers(audit,root,show,{t:dict(own,country=t)for t in tags},public,{},tags,'bad')
            self.assertTrue(any(r['status']=='failed'for r in audit.checks))
            corrupt=copy.deepcopy(state);corrupt['capability_catalog']=[{'key':'fuel_transfer','status':'confirmed'}]
            (root/'negotiation_state.json').write_text(json.dumps(corrupt),encoding='utf-8')
            audit=Audit(root);audit_show_ledgers(audit,root,show,{t:dict(own,country=t)for t in tags},public,{},tags,'bad_catalog')
            self.assertTrue(any(r['status']=='failed'for r in audit.checks))


if __name__=='__main__':unittest.main()
