"""Recent player discovery over frozen fixtures only; no RPC or model transport."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from model_trial import native_proposal_targets, call_country, NATIVE_BRIEF_V6
from native_information import frozen_query, information_brief, execution_summary, IDENTITY
from native_proposals import PLAYER_PROPOSAL_FIELDS
import native_recruitment_actions as recruitment
import native_division_template_in_use_actions as in_use
from test_native_recruitment_actions import block
from test_native_observation import observe, snapshot
from test_native_proposals import proposal_observation
from test_showrunner import CONFIG
from showrunner import settings


def observation(module, value):
    raw=snapshot('ITA',value['state']['date_raw'])
    raw['date']=value['saved']['date']
    raw[module.BLOCK]=copy.deepcopy(value)
    return observe('ITA',snapshots=raw)


class RecentPlayerInterfacesTests(unittest.TestCase):
    def test_logistics_summary_reports_verified_completion_without_private_evidence(self):
        entry = dict(action={'id': 'port', 'type': 'logistics.port.upgrade',
                             'args': {'province_id': 374, 'building_type_id': 12790, 'before': {'secret': True}}},
                     logistics_terminal={'status': 'completed', 'verified': True, 'completed': True,
                                         'target_level': 2, 'actual_level': 2},
                     logistics_terminal_evidence={'private_path': 'do not expose'})
        result = execution_summary(entry)
        self.assertTrue(result['completed'])
        self.assertEqual(result['construction_status'], 'completed')
        self.assertEqual(result['actual_level'], 2)
        self.assertNotIn('before', result['args'])
        self.assertNotIn('logistics_terminal_evidence', result)
        entry['logistics_terminal']['verified'] = False
        self.assertFalse(execution_summary(entry)['completed'])
        del entry['logistics_terminal']
        self.assertFalse(execution_summary(entry)['completed'])
        entry['logistics_impact'] = {'normal_cic_reallocation_verified': True,
            'allocation_ledger': {'total_active_factories_before': 29, 'total_active_factories_after': 29,
                'rows': [{'saved_identity': str(i), 'delta': {'active_factories': 1, 'speed': '15'}} for i in range(7)]}}
        result = execution_summary(entry)['factory_reallocation']
        self.assertEqual((result['active_before'], result['active_after']), (29, 29))
        self.assertEqual(result['changed_line_count'], 7)
        self.assertEqual(len(result['preview']), 4)

    def test_sea_air_recent_schema_and_arrival_notice(self):
        import native_air_navy_actions as a
        from test_native_air_navy_actions import capabilities
        from test_native_air_transfer import TransferGame
        from test_native_navy_home import HomeGame
        from test_native_supply_motorization_player import SupplyGame
        for kind,game in ((a.TRANSFER,TransferGame()),(a.HOME,HomeGame()),(a.SUPPLY,SupplyGame())):
            with self.subTest(kind=kind),tempfile.TemporaryDirectory() as folder:
                domain=a.domain(kind)
                raw=snapshot('AUS',100)
                raw[domain['block']]={'state':game.raw_policy('AUS',kind),'capabilities':capabilities(kind)}
                projection=game.projection() if kind==a.TRANSFER else game.projection(Path(folder))
                raw[domain['block']].update(projection)
                targets=native_proposal_targets(observe(snapshots=raw))
                target=targets[next(name for name,d in a.DOMAINS.items() if kind in d['features'])]
                self.assertEqual(set(target['proposal_fields'][kind]),PLAYER_PROPOSAL_FIELDS[kind])
                if kind==a.TRANSFER:self.assertIn('arrival_status',target['notice'])

    def test_chain_and_logistics_target_schema_is_discoverable(self):
        from test_plan_chain_assignment_execution import ChainGame,snapshot as chain_snapshot,a as chain
        from test_logistics_construction_execution import LogisticsGame,own_snapshot,a as logistics
        own=observe(snapshots=chain_snapshot(ChainGame(chain.ASSIGN),'AUS'))
        target=native_proposal_targets(own)['army_plan_chain_assignment']
        self.assertEqual(set(target['proposal_fields'][chain.ASSIGN]),PLAYER_PROPOSAL_FIELDS[chain.ASSIGN])
        with tempfile.TemporaryDirectory() as folder:
            game=LogisticsGame(logistics.PORT,Path(folder))
            own=observe('ITA',snapshots=own_snapshot(game))
            target=native_proposal_targets(own)[logistics.FLAG]
            self.assertIn('queued construction targets',target['railway_target_query'])
            self.assertNotIn('saved',target['collections']['native_logistics_queue']['preview'][0])
            for kind,fields in target['proposal_fields'].items():self.assertEqual(set(fields),PLAYER_PROPOSAL_FIELDS[kind])

    def test_recruitment_overview_discovers_detail_without_dumping_allocations(self):
        own=observation(recruitment,block())
        targets=native_proposal_targets(own)[recruitment.FLAG]
        self.assertEqual(targets['proposal_fields']['recruitment.create'],['template_handle'])
        self.assertIn('native_recruitment_lines',targets['queries'])
        self.assertNotIn('native_recruitment_lines',targets['collections'])
        summary=targets['collections']['native_recruitment']['preview'][0]
        self.assertNotIn('lines',summary)
        identity={k:own[k] for k in IDENTITY}
        page=frozen_query(own,identity,dict(collection='native_recruitment_lines',
            offset=summary['lines_offset'],limit=min(summary['line_count'],50)))
        self.assertEqual(page['rows'][0]['conveyor_handle'],summary['conveyor_handle'])
        self.assertNotIn('saved_progress',page['rows'][0])
        self.assertEqual(information_brief(own)['recruitment']['line_query'],'native_recruitment_lines')

    def test_in_use_slot_catalog_absence_is_not_reported_as_no_legal_choices(self):
        value=json.loads((Path(__file__).parent/'fixtures/native_division_template_in_use_v10.json').read_text(encoding='utf-8'))['before']
        value['catalogs']=[]
        own=observation(in_use,value)
        targets=native_proposal_targets(own,row_limit=1)[in_use.FLAG]
        self.assertIn('not no legal engine choices',targets['catalog_notice'])
        self.assertLessEqual(len(targets['collections']['native_division_template_in_use']['preview']),1)
        for kind,fields in targets['proposal_fields'].items():
            self.assertEqual(set(fields),PLAYER_PROPOSAL_FIELDS[kind])
            self.assertNotIn('before',fields)
        self.assertNotIn('native_division_template_in_use_units',targets['collections'])

    def test_disabled_blocks_are_not_advertised(self):
        own,_=proposal_observation()
        targets=native_proposal_targets(own)
        for name in (recruitment.FLAG,in_use.FLAG,'native_logistics_construction','air_transfer','navy_home','supply_motorization','army_plan_chain_assignment'):
            self.assertNotIn(name,targets)

    def test_v6_model_receives_recruitment_discovery_and_correct_pagination(self):
        own=observation(recruitment,block())
        show=settings({'native_projection_version':NATIVE_BRIEF_V6,'native_recruitment':True},['ITA','GER'])
        def complete(config,messages):
            payload=json.loads(messages[1]['content'])
            self.assertIn('native_recruitment_lines',payload['task'])
            self.assertIn('不是查询参数名',payload['task'])
            self.assertIn(recruitment.FLAG,payload['own_observation']['proposal_targets'])
            return {**{k:own[k] for k in IDENTITY},'actions':[],'reason':'保持'}, {'requested_model':CONFIG['model']}
        with tempfile.TemporaryDirectory() as folder, patch('model_trial.complete',side_effect=complete):
            call_country(Path(folder),CONFIG,own,'decision',[],tags=['ITA','GER'],show_config=show)


if __name__=='__main__':unittest.main()
