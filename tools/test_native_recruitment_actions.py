import copy
import json
from pathlib import Path
import unittest
import native_recruitment_actions as a

DATE = 60793965
T, C, L, U = '0x100000034', '0x200000040', '0x30000003f', '0x900001269'


def equipment(amount):
    return {'equipment': {'id': {'id': 7, 'type': 70}, 'amount': amount}, 'allow_zero_entries': False}


def raw(conveyor=True):
    return {'ok': True, 'operation': a.OPERATION, 'schema': a.SCHEMA, 'country': 'ITA',
            'experimental': False, 'live_validated': True, 'date_raw': DATE, 'paused': True,
            'training_scale': 100000, 'templates': [{'template_handle': T, 'name': '步兵'}],
            'units': [], 'unit_templates': {}, 'conveyors': [{'conveyor_handle': C,
                'template_handle': T, 'name': '步兵', 'amount': 0, 'location': 2, 'lines': [
                    {'line_handle': L, 'amount': 1, 'normal_deploy_gate': True,
                     'training_raw': 97680, 'max_training_raw': 97530,
                     'manpower': None, 'equipment': None, 'logistics_source': 'matching_save_required'}]}] if conveyor else []}


def parsed(conveyor=True):
    template = {'id': {'id': 1, 'type': 52}, 'country': 'ITA', 'name': '步兵', 'regiments': {}}
    line = {'id': {'id': 3, 'type': 63}, 'amount': 1, 'military_deployment': {
        'training': .9768, 'max_training': .9753, 'equipment': equipment(10),
        'army_manpower_value': {'value': {'tag': 'ITA', 'value': 6600}},
        'army_manpower_need': {'value': {'tag': 'ITA', 'value': 6600}}, 'max_manpower': 6600}}
    deployment = {'id': {'id': 2, 'type': 64}, 'division_template_id': {'id': 1, 'type': 52},
                  'amount': 0, 'location': 2, 'military_deployment_line': line}
    return {'date': '1939.12.13.22', 'division_templates': {'division_template': template},
            'countries': {'ITA': {'units': {'division': []},
                'deployment': {'military_deployment_conveyor': deployment} if conveyor else {},
                'production': {'equipments': equipment(90 if conveyor else 100), 'military_lines': []},
                'manpower': {'ratio': 250000}, 'experience_status': {'army_experience': 10}}}}


def status():
    return dict(operation=a.OPERATION, experimental=False, **{k: True for k in
        ('ready', 'abi_ready', 'live_validated', 'normal_command_queue', 'create', 'set_location', 'remove', 'deploy')})


def block(conveyor=True):
    return {'enabled': True, 'capabilities': status(), 'state': raw(conveyor),
            'saved': a.saved_ledger(parsed(conveyor), 'ITA'), 'saved_date_raw': DATE}


def quote(kind, target, current):
    return {'ok': True, 'operation': a.OPERATION, 'experimental': False,
        'posted': False, 'can_execute': True, 'normal_constructor_verified': True,
        'probe_snapshot_unchanged': True, 'target_handle': a._target(kind, target),
        'action': a.ACTIONS[kind], 'country': 'ITA', 'date_raw': DATE,
        'conveyor_count_before': len(current['state']['conveyors']), 'location': target.get('province_id', 0)}


def args(kind, target, current): return a.bind(kind, target, current, 'ITA', DATE, quote(kind, target, current))


FOREIGN_FIXTURE = Path(__file__).parent / 'fixtures/recruitment_foreign_controlled_units.json'


def add_foreign_controlled_units(current):
    for row in json.loads(FOREIGN_FIXTURE.read_text(encoding='utf-8'))['units']:
        handle=row['unit_handle']
        current['state']['units'].append(handle)
        current['state']['unit_templates'][handle]=row['native_primary_template_handle']
        current['saved']['units'][a._unit_key(handle)]=copy.deepcopy(row['saved_division'])
    return current


class RecruitmentDomainTests(unittest.TestCase):
    def test_actual_two_foreign_controlled_units_keep_unknown_native_witness(self):
        current=add_foreign_controlled_units(block(False))
        checked=a.state(current,'ITA',DATE)
        self.assertEqual(set(checked['external_unit_template_links']),{'0xbda00000033','0xbd800000033'})
        for handle,link in checked['external_unit_template_links'].items():
            self.assertEqual(link['saved_primary_template_identity'],'822:52')
            self.assertIsNone(link['native_primary_template_handle'])
            self.assertEqual(link['native_primary_template_witness'],'unknown_outside_own_template_pool')
            self.assertIsNone(checked['native']['unit_templates'][handle])
        self.assertEqual([r['template_handle'] for r in a.collections(current,'ITA',DATE)['native_recruitment_templates']],[T])
        wrong=copy.deepcopy(current)
        wrong['saved']['units']['3034:51']['division_template_id']={'id':1,'type':52}
        with self.assertRaisesRegex(ValueError,'Missing native primary witness'):a.state(wrong,'ITA',DATE)
        missing=copy.deepcopy(current);del missing['saved']['units']['3034:51']['division_template_id']
        with self.assertRaises(ValueError):a.state(missing,'ITA',DATE)
        falsely_known=copy.deepcopy(current);falsely_known['state']['unit_templates']['0xbda00000033']=T
        with self.assertRaisesRegex(ValueError,'Saved/native division template links differ'):a.state(falsely_known,'ITA',DATE)

    def test_actual_normal_create_ten_model_reallocations_are_narrow(self):
        fixture=json.loads((Path(__file__).parent/'fixtures/recruitment_create_equipment_reallocation.json').read_text(encoding='utf-8'))
        old,new=fixture['existing_conveyors_before'],fixture['existing_conveyors_after']
        good,ledger=a.training_equipment_reallocation(old,new,set(old))
        self.assertTrue(good);self.assertEqual(len(ledger),5)
        self.assertEqual(sum(len(row['model_amount_changes']) for row in ledger),10)
        self.assertEqual(fixture['equipment_totals_before'],fixture['equipment_totals_after'])
        for field,value in [('training',0),('max_training',0),('army_manpower_value',{}),('max_manpower',0)]:
            wrong=copy.deepcopy(new)
            row=next(iter(wrong.values()))
            line=row['military_deployment_line'][0] if isinstance(row['military_deployment_line'],list) else row['military_deployment_line']
            line['military_deployment'][field]=value
            self.assertFalse(a.training_equipment_reallocation(old,wrong,set(old))[0])
        wrong=copy.deepcopy(new);next(iter(wrong.values()))['location']=1
        self.assertFalse(a.training_equipment_reallocation(old,wrong,set(old))[0])

    def test_refresh_create_remove_deploy_requires_known_whole_model_balance(self):
        initial=block()
        refreshed=copy.deepcopy(initial)
        second=copy.deepcopy(refreshed['state']['conveyors'][0]);second['conveyor_handle']='0x400000040'
        second['lines'][0]['line_handle']='0x50000003f';refreshed['state']['conveyors'].append(second)
        deployment=refreshed['saved']['deployment']['military_deployment_conveyor']
        second_saved=copy.deepcopy(deployment);second_saved['id']={'id':4,'type':64}
        second_saved['military_deployment_line']['id']={'id':5,'type':63}
        deployment['military_deployment_line']['military_deployment']['equipment']=equipment(9)
        refreshed['saved']['deployment']['military_deployment_conveyor']=[deployment,second_saved]
        refreshed['saved']['production']['equipments']=equipment(81)
        create=args(a.CREATE,{'template_handle':T},initial)
        observed=a.state(refreshed,'ITA',DATE)
        result=a.impact(a.CREATE,create,create['before'],observed)
        self.assertTrue(result['verified']);self.assertEqual(len(result['training_equipment_reallocation']),1)
        remove=args(a.REMOVE,{'conveyor_handle':'0x400000040'},refreshed)
        self.assertTrue(a.impact(a.REMOVE,remove,remove['before'],a.state(initial,'ITA',DATE))['verified'])
        deployed=copy.deepcopy(initial)
        deployed['state']['units']=[U];deployed['state']['unit_templates']={U:T}
        deployed['saved']['production']['equipments']=equipment(82)
        deployed['saved']['deployment']['military_deployment_conveyor']['military_deployment_line']['military_deployment']['equipment']=equipment(8)
        deployed['saved']['units']={'9:4713':{'id':{'id':9,'type':4713},'division_template_id':{'id':1,'type':52},'location':2,'equipment':equipment(10)}}
        deploy=args(a.DEPLOY,{'conveyor_handle':'0x400000040'},refreshed)
        self.assertTrue(a.impact(a.DEPLOY,deploy,deploy['before'],a.state(deployed,'ITA',DATE))['verified'])
        for stock in (None,equipment(80)):
            bad=copy.deepcopy(observed);bad['saved']['production']['equipments']=stock
            self.assertFalse(a.impact(a.CREATE,create,create['before'],bad)['verified'])
        bad=copy.deepcopy(observed)
        bad['saved']['deployment']['military_deployment_conveyor'][0]['military_deployment_line']['military_deployment']['army_manpower_value']={}
        self.assertFalse(a.impact(a.CREATE,create,create['before'],bad)['verified'])

    def test_flag_and_exact_player_targets(self):
        current = block(False)
        self.assertEqual(a.quote_payload('ITA', a.CREATE, {'template_handle': T}, current, DATE)[1], f'build_create ITA {DATE} 0 {T}')
        current['enabled'] = False
        with self.assertRaises(ValueError): a.quote_payload('ITA', a.CREATE, {'template_handle': T}, current, DATE)
        with self.assertRaises(ValueError): a.bind(a.CREATE, {'template_handle': T, 'expected_date': DATE}, block(False), 'ITA', DATE, {})

    def test_state_complete_ids_and_real_training_above_max(self):
        current = a.state(block(), 'ITA', DATE)
        line = current['logistics']['conveyors'][0]['lines'][0]
        self.assertEqual(line['training_raw'], 97680)
        self.assertEqual(line['max_training_raw'], 97530)
        self.assertEqual(line['manpower']['max_manpower'], 6600)
        wrong = block(); wrong['saved']['templates'] = {}
        with self.assertRaises(ValueError): a.state(wrong, 'ITA', DATE)

    def test_post_binds_quote_and_before(self):
        current = block(False); bound = args(a.CREATE, {'template_handle': T}, current)
        self.assertIn('post_create', a.payload('ITA', a.CREATE, bound)[1])
        for key, value in [('action', 'remove'), ('country', 'GER'), ('location', 3), ('conveyor_count_before', 1)]:
            bad = copy.deepcopy(bound); bad['quote'][key] = value
            with self.assertRaises(ValueError): a.payload('ITA', a.CREATE, bad)
        altered = a.state(block(False), 'ITA', DATE); altered['saved']['manpower']['ratio'] = 1
        with self.assertRaises(ValueError): a.baseline(a.CREATE, bound, altered)

    def test_create_remove_equipment_allocation_and_return(self):
        before, sample = a.state(block(False), 'ITA', DATE), a.state(block(), 'ITA', DATE)
        create = args(a.CREATE, {'template_handle': T}, block(False))
        impact = a.impact(a.CREATE, create, before, sample)
        self.assertTrue(impact['verified']); self.assertTrue(impact['equipment_conservation_verified'])
        self.assertEqual(impact['created_recruitment']['conveyor_handles'], [C])
        remove = args(a.REMOVE, {'conveyor_handle': C}, block())
        self.assertTrue(a.impact(a.REMOVE, remove, sample, before)['verified'])
        bad = copy.deepcopy(sample); bad['saved']['production']['equipments'] = equipment(89)
        self.assertFalse(a.impact(a.CREATE, create, before, bad)['verified'])

    def test_unknown_equipment_is_not_zero_or_verified(self):
        before, sample = a.state(block(False), 'ITA', DATE), a.state(block(), 'ITA', DATE)
        sample['saved']['production']['equipments'] = None
        result = a.impact(a.CREATE, args(a.CREATE, {'template_handle': T}, block(False)), before, sample)
        self.assertEqual(result['equipment_accounting_status'], 'unknown')
        self.assertIsNone(result['equipment_after']); self.assertFalse(result['equipment_conservation_verified'])

    def test_location(self):
        current = block(); bound = args(a.LOCATION, {'conveyor_handle': C, 'province_id': 3}, current)
        after = copy.deepcopy(current); after['state']['conveyors'][0]['location'] = 3
        after['saved']['deployment']['military_deployment_conveyor']['location'] = 3
        self.assertTrue(a.effect(a.LOCATION, bound, a.state(after, 'ITA', DATE)))
        bad = copy.deepcopy(bound); bad['province_id'] = 0
        with self.assertRaises(ValueError): a.payload('ITA', a.LOCATION, bad)

    def test_deploy_full_ids_template_location_equipment(self):
        current = block(); bound = args(a.DEPLOY, {'conveyor_handle': C}, current)
        after = block(False); after['state']['units'] = [U]; after['state']['unit_templates'] = {U: T}
        after['saved']['production']['equipments'] = equipment(90)
        after['saved']['units'] = {'9:4713': {'id': {'id': 9, 'type': 4713},
            'division_template_id': {'id': 1, 'type': 52}, 'location': 2, 'equipment': equipment(10)}}
        observed = a.state(after, 'ITA', DATE); result = a.impact(a.DEPLOY, bound, bound['before'], observed)
        self.assertTrue(result['verified']); self.assertEqual(result['created_recruitment']['unit_handles'], [U])
        observed['saved']['units']['9:4713']['location'] = 4
        self.assertFalse(a.impact(a.DEPLOY, bound, bound['before'], observed)['verified'])
        current['state']['conveyors'][0]['lines'][0]['normal_deploy_gate'] = False
        with self.assertRaises(ValueError): a.quote_payload('ITA', a.DEPLOY, {'conveyor_handle': C}, current, DATE)

    def test_instance_retention_not_resource_freeze(self):
        before = block(False); bound = args(a.CREATE, {'template_handle': T}, before)
        immediate = a.state(block(), 'ITA', DATE); identities = a.created_identities(bound, immediate)
        later = {'native': copy.deepcopy(immediate['native']), 'saved': None}
        later['native']['date_raw'] += 1; later['native']['conveyors'][0]['lines'][0]['training_raw'] += 100
        self.assertTrue(a.effect(a.CREATE, bound, later, after_clock=True, created_handle=identities))
        self.assertFalse(a.effect(a.CREATE, bound, later, after_clock=True))
        later['native']['conveyors'][0]['lines'][0]['line_handle'] = '0x40000003f'
        self.assertFalse(a.effect(a.CREATE, bound, later, after_clock=True, created_handle=identities))

    def test_queries_are_own_full_paged_rows_not_saved_command_handles(self):
        collections = a.collections(block(), 'ITA', DATE)
        row = collections['native_recruitment'][0]
        self.assertEqual(row['id'], C); self.assertEqual(row['series_semantics'], 'raw_amount_not_interpreted')
        self.assertEqual(collections['native_recruitment_templates'][0]['action'], a.CREATE)
        self.assertNotIn('lines', row)
        self.assertEqual((row['lines_collection'], row['lines_offset'], row['line_count']),
                         ('native_recruitment_lines', 0, 1))
        detail = collections['native_recruitment_lines'][0]
        self.assertEqual((detail['id'], detail['conveyor_handle']), (L, C))
        self.assertIn('equipment', detail)
        self.assertNotIn('saved_progress', detail)


if __name__ == '__main__': unittest.main()
