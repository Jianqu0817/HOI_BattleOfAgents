"""Real non-CanExecute army receipts bind construction, not reachability/effects."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

from native_army_receipts import build_ready
from native_observation import merge_proposal_candidates
from native_proposals import build_player_proposals
from test_native_proposals import ProposalGame, proposal_observation

FIXTURE = json.loads((Path(__file__).parent / 'fixtures/native_army_replace_build.json').read_text(encoding='utf-8'))


class ArmyBuildReceiptTests(unittest.TestCase):
    def test_actual_ita_nonposted_build_without_can_execute(self):
        self.assertNotIn('can_execute', FIXTURE['receipt'])
        self.assertTrue(build_ready(FIXTURE['receipt'], FIXTURE['candidate']['type'],
                                   FIXTURE['candidate']['args'], units=FIXTURE['native_units']))
        self.assertFalse(FIXTURE['receipt']['effect_verified'])
        self.assertFalse(FIXTURE['receipt']['queue_accepted'])

    def test_reject_wrong_date_unit_source_path_kind_or_any_post_effect_claim(self):
        changes = [('date_raw', 60791052), ('date_raw', True), ('kind', 'native_army_transport'),
                   ('posted', True), ('posted', 0), ('queue_accepted', True), ('effect_verified', True),
                   ('constructed_verified', 1), ('ok', False)]
        for field, value in changes:
            with self.subTest(field=field, value=value):
                receipt = copy.deepcopy(FIXTURE['receipt']);receipt[field] = value
                self.assertFalse(build_ready(receipt, 'division.replace', FIXTURE['candidate']['args']))
        for field, value in [('handle', '0x66b00000033'), ('province', 771), ('path', [1]),
                             ('handle', '0x66a00000000')]:
            with self.subTest(before_field=field):
                receipt = copy.deepcopy(FIXTURE['receipt']);receipt['before'][0][field] = value
                self.assertFalse(build_ready(receipt, 'division.replace', FIXTURE['candidate']['args']))
        receipt = copy.deepcopy(FIXTURE['receipt']);receipt['can_execute'] = True
        self.assertFalse(build_ready(receipt, 'division.replace', FIXTURE['candidate']['args']))

    def test_frozen_full_handle_binds_dynamic_registry_not_only_unit_id(self):
        receipt = copy.deepcopy(FIXTURE['receipt'])
        receipt['before'][0]['handle'] = '0x66a00001269'
        self.assertFalse(build_ready(receipt, 'division.replace', FIXTURE['candidate']['args'],
                                    units=FIXTURE['native_units']))
        dynamic = copy.deepcopy(FIXTURE['native_units']);dynamic[0]['handle'] = '0x66a00001269'
        self.assertTrue(build_ready(receipt, 'division.replace', FIXTURE['candidate']['args'], units=dynamic))
        self.assertFalse(build_ready(receipt, 'division.replace', FIXTURE['candidate']['args'], units=[]))

    def test_stop_transport_and_legacy_move_use_their_actual_distinct_contracts(self):
        receipt = copy.deepcopy(FIXTURE['receipt']);args = copy.deepcopy(FIXTURE['candidate']['args'])
        for kind in ('division.stop', 'division.transport'):
            receipt['kind'] = 'native_army_' + kind.split('.')[1]
            candidate = {k: v for k, v in args.items() if kind != 'division.stop' or k != 'target'}
            self.assertTrue(build_ready(receipt, kind, candidate))
        legacy = {'ok': True, 'kind': 'native_move', 'constructed_verified': True, 'posted': False,
                  'queue_accepted': False, 'division': '0x100000000', 'queue': '0x200000000',
                  'target': 611, 'before': FIXTURE['receipt']['before'][0]}
        args = {k: args[k] for k in ('unit_id', 'source', 'target')}
        self.assertTrue(build_ready(legacy, 'division.move', args))
        legacy['target'] = 612
        self.assertFalse(build_ready(legacy, 'division.move', args))
        self.assertFalse(build_ready(FIXTURE['receipt'], 'research.select', {}))

    def test_build_and_revision_accept_real_shapes_and_reject_mutated_receipts(self):
        own, raw = proposal_observation()
        target = [{'type': 'division.move', 'args': {'unit_id': 7, 'target': 11}}]
        with tempfile.TemporaryDirectory() as folder:
            game = ProposalGame(Path(folder) / 'journal')
            record = build_player_proposals(game, folder, 'AUS', target, own, request_prefix='army-test',
                audit_context={'base_observation': own, 'native_snapshot': raw})
            self.assertEqual(record['status'], 'built')
            self.assertNotIn('can_execute', record['results'][0]['build_receipt'])
            revised = merge_proposal_candidates(own, record)
            self.assertTrue(revised['proposal_revision']['added_candidate_ids'])
            for mutation in ('date', 'identity', 'posted'):
                with self.subTest(mutation=mutation):
                    bad = copy.deepcopy(record);receipt = bad['results'][0]['build_receipt']
                    if mutation == 'date':receipt['date_raw'] += 1
                    elif mutation == 'identity':receipt['before'][0]['handle'] = '0x800000033'
                    else:receipt['posted'] = True
                    with self.assertRaisesRegex(ValueError, 'non-posted receipt'):
                        merge_proposal_candidates(own, bad)
            self.assertEqual(game.posts, [])


if __name__ == '__main__':
    unittest.main()
