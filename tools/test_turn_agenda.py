import copy
import json
from pathlib import Path
import unittest

from turn_agenda import build_turn_agenda, decision_density_report, _at

FIXTURES = Path('D:/DS_workspace/IRON-recording/runs/campaigns/axis_fresh1939_20261113_take2/trials/turn_002/observations')


def observed():
    return {'country':'GER','date':'1939.8.17.12','date_raw':200,'turn_id':2,
            'management_native':{'research_focus':{'state':{'ok':True,'country':'GER','date_raw':200,
                'current_focus':'-','slots':[{'slot_id':0,'technology':'-'}]}}},
            'army':{'comparison_date_raw':100,'combat_observation_available':True,'active_battles':[]},
            'divisions':[], 'information_context':{'country':'GER','date':'1939.8.17.12'}}


class AgendaTests(unittest.TestCase):
    def test_native_idle_and_exact_evidence(self):
        source = observed(); before = copy.deepcopy(source)
        result = build_turn_agenda(source)
        self.assertEqual(source, before)
        self.assertEqual([a['id'] for a in result['alerts']], ['research.idle_slots','focus.idle'])
        self.assertEqual(len(result['priority_items']),2)
        for row in result['alerts'] + result['priority_items'] + [result['phase_review']]:
            for e in row['evidence']:
                self.assertEqual(_at(source,e['pointer']),e['value'])

    def test_missing_is_not_idle_or_zero(self):
        source = observed(); source.pop('management_native'); source['army'] = {}
        result = build_turn_agenda(source)
        self.assertEqual(result['alerts'],[])
        self.assertTrue(all(g['status']=='unknown' for g in result['information_gaps']))
        self.assertIn('military.combat_state',[g['id'] for g in result['information_gaps']])

    def test_scope_and_date_rejected(self):
        source=observed(); source['management_native']['research_focus']['state']['country']='ITA'
        with self.assertRaises(ValueError):build_turn_agenda(source)
        source=observed(); source['information_context']['date']='1939.8.14.12'
        with self.assertRaises(ValueError):build_turn_agenda(source)

    def test_raw_supply_not_percentage_and_org_delta_not_enemy(self):
        source=observed(); source['divisions']=[{'id':7,'organisation':5.3,'supply_ratio_raw':5.3,
            'changes_since_previous':{'organisation':-2.0}}, {'id':8,'country':'ITA',
            'organisation':1,'changes_since_previous':{'organisation':-4}}]
        result=build_turn_agenda(source)
        ids=[a['id'] for a in result['alerts']]
        self.assertIn('military.organisation_decline.7',ids)
        self.assertNotIn('military.organisation_decline.8',ids)
        self.assertFalse(any(a['domain']=='logistics' for a in result['alerts']))
        self.assertNotIn('5.3%',json.dumps(result))
        source['army'].pop('comparison_date_raw')
        self.assertFalse(any(a['id'].startswith('military.organisation') for a in build_turn_agenda(source)['alerts']))

    def test_shortage_and_battle_have_real_pointers(self):
        source=observed(); source['information_context']['country_management']={
            'country':'GER','date':source['date'],'resources':{'production_shortages_status':'partial_or_unknown',
                'production_shortages':[{'line_id':{'id':5,'type':56},'resources':[{'resource':'steel','need':2.0}]}]}}
        source['divisions']=[{'id':7}]; source['army']['active_battles']=[{'battle_id':9,'role':'attacker','own_division_ids':[7]}]
        result=build_turn_agenda(source)
        for key in ['production.resource_shortage.56:5','military.active_battle.9.attacker']:
            row=next(a for a in result['alerts'] if a['id']==key)
            for e in row['evidence']:self.assertEqual(_at(source,e['pointer']),e['value'])
        self.assertIn('production.shortages',[g['id'] for g in result['information_gaps']])

    def test_air_alert_uses_current_own_scope_and_real_denominator(self):
        source = observed()
        source['information_context']['native_air_superiority'] = [
            {'region_id': 21, 'country': 'GER', 'date_raw': 200, 'friendly_share_percent': 42.366},
            {'region_id': 1, 'country': 'GER', 'date_raw': 200, 'friendly_share_percent': None},
            {'region_id': 11, 'country': 'ITA', 'date_raw': 200, 'friendly_share_percent': 9.0}]
        agenda = build_turn_agenda(source)
        self.assertEqual([r['id'] for r in agenda['alerts'] if r['domain'] == 'air'], ['air.superiority.21'])
        self.assertNotIn('air.superiority_percent', {r['id'] for r in agenda['information_gaps']})

    def test_phases_not_completion(self):
        for turn,phase in [(1,'deployment_review'),(2,'deployment_review'),(3,'readiness_review'),(4,'readiness_review'),(5,'bottleneck_and_results_review')]:
            source=observed(); source['turn_id']=turn
            result=build_turn_agenda(source)
            self.assertEqual(result['phase'],phase)
            self.assertEqual(result['phase_review']['status'],'completion_unknown')

    def test_real_frozen_examples(self):
        if not FIXTURES.exists():self.skipTest('Frozen recording fixtures not present')
        for tag,count in [('GER',5),('ITA',4)]:
            source=json.loads((FIXTURES/(tag+'.json')).read_text(encoding='utf-8'))
            result=build_turn_agenda(source)
            idle=next(a for a in result['alerts'] if a['id']=='research.idle_slots')
            self.assertEqual(len(idle['evidence']),count)
            self.assertIn('focus.idle',[a['id'] for a in result['alerts']])
            self.assertFalse(any(a['domain'] in ('logistics','intelligence','air') for a in result['alerts']))
            for row in result['alerts']:
                for e in row['evidence']:self.assertEqual(_at(source,e['pointer']),e['value'])


class DensityTests(unittest.TestCase):
    def test_requests_not_approvals(self):
        agenda=build_turn_agenda(observed())
        for request,status in [({'actions':[]},'无说明'),({'actions':[],'reason':'继续已有部署，下一轮复核'},'有说明待审'),
                               ({'proposals':[{'type':'division.move'}],'approved':True},'无说明')]:
            report=decision_density_report(request,agenda)
            self.assertEqual(report['status'],status);self.assertEqual(report['action_count'],0)
        report=decision_density_report({'actions':[{'type':'army.redeploy'}, {'type':'research.start'}, {'type':'air.mission'}], 'reason':'填空槽并战备'},agenda)
        self.assertEqual(report['action_count'],3);self.assertEqual(report['military_order_count'],2)
        self.assertEqual(report['domains'],['air','military','research'])
        self.assertEqual(report['status'],'有新令');self.assertEqual(report['execution_status'],'not_evaluated')


if __name__ == '__main__':unittest.main()
