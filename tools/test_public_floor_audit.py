"""Optional public-floor audits reject missing replies and fabricated silence."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

from public_floor_audit import audit_public_floor, public_label
from verify_campaign import Audit


class PublicFloorAuditTests(unittest.TestCase):
    tags = ['GER', 'ITA']

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.show = {'optional_public_speech': True}
        self.decisions = {'show': self.show, 'communication_rounds': 3}
        self.public = [{'country': 'ITA', 'message': '具体条件', 'round': 1}]
        self.floor = {'rounds': [
            {'round': 1, 'speakers': ['ITA'], 'passed': ['GER']},
            {'round': 2, 'speakers': [], 'passed': self.tags}]}
        self.calls = {}
        for number in (1, 2):
            for tag in self.tags:
                value = {'country': tag, 'pass': True}
                if number == 1 and tag == 'ITA':
                    value = {'country': tag, 'message': '具体条件'}
                self.calls[public_label(number, tag)] = {'country': tag, 'phase': 'diplomacy', 'response': value}

    def check(self, expected=True, limit=3):
        (self.root / 'public_floor.json').write_text(json.dumps(self.floor), encoding='utf-8')
        audit = Audit(self.root)
        held = audit_public_floor(audit, self.root, self.show, self.decisions, self.public, self.calls, self.tags, limit, 'floor')
        self.assertEqual(all(row['status'] == 'passed' for row in audit.checks), expected, audit.checks)
        return held

    def test_sparse_round_and_explicit_all_pass_early_stop(self):
        self.assertEqual(self.check(), [1, 2])

    def test_tampered_floor_receipt_and_order_are_rejected(self):
        for kind in ('missing_receipt', 'blank_is_not_pass', 'normalized_pass', 'extra_round', 'false_seal', 'invented_speech', 'wrong_round'):
            with self.subTest(kind=kind):
                original = copy.deepcopy((self.calls, self.public, self.floor, self.decisions))
                if kind == 'missing_receipt': self.calls.pop('diplomacy_2_GER')
                elif kind == 'blank_is_not_pass': self.calls['diplomacy_GER']['response'] = {'country': 'GER', 'message': ''}
                elif kind == 'normalized_pass': self.calls['diplomacy_GER']['normalized_response'] = {'country': 'GER', 'message': '伪造'}
                elif kind == 'extra_round': self.calls['diplomacy_3_GER'] = self.calls['diplomacy_2_GER']
                elif kind == 'false_seal': self.decisions = {'show': {}}
                elif kind == 'invented_speech': self.public.append({'country': 'GER', 'message': '跳过', 'round': 1})
                else: self.floor['rounds'][1]['round'] = 3
                self.check(False)
                self.calls, self.public, self.floor, self.decisions = original

    def test_cannot_stop_while_someone_still_speaks(self):
        self.floor['rounds'].pop()
        self.calls = {k: v for k, v in self.calls.items() if not k.startswith('diplomacy_2_')}
        self.check(False)

    def test_native_audit_uses_opted_in_configured_round_limit(self):
        from unittest.mock import patch
        from verify_native_campaign import audit_players
        from test_showrunner import intent
        class FloorReached(Exception):
            pass
        for optional, configured, expected in ((True, 1, 1), (True, 3, 3), (False, 1, 2)):
            with self.subTest(optional=optional, configured=configured):
                def stop_at_floor(*args):
                    self.assertEqual(args[-2], expected)
                    raise FloorReached()
                config = {'countries': ['GER'], 'communication_rounds': configured,
                          'show': {'optional_public_speech': optional}}
                def read(path):
                    return [] if path.name == 'public_diplomacy.json' else intent('GER')
                with patch('verify_native_campaign.read', side_effect=read), \
                     patch('public_floor_audit.audit_public_floor', side_effect=stop_at_floor):
                    with self.assertRaises(FloorReached):
                        audit_players(Audit(self.root), self.root, config, {'GER': {'turn_id': 1}}, {}, 'limit')

    def test_tactical_zero_round_and_old_record(self):
        self.floor = {'rounds': []}; self.calls = {}; self.public = []
        self.decisions['communication_rounds'] = 0
        self.assertEqual(self.check(limit=0), [])
        (self.root / 'public_floor.json').unlink()
        self.show = {}; self.decisions = {'show': {}}
        audit = Audit(self.root)
        self.assertEqual(audit_public_floor(audit, self.root, self.show, self.decisions, [], {}, self.tags, 2, 'old'), [1, 2])
        self.assertTrue(all(r['status'] == 'passed' for r in audit.checks))


if __name__ == '__main__': unittest.main()
