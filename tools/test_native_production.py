"""Offline production command guards against an owned synthetic engine adapter.
No game process is contacted. Build native/iron_bridge/build-production.ps1 first.
"""
import json
import os
from pathlib import Path
import subprocess
import unittest

HOST = Path(os.environ['IRON_PRODUCTION_TEST_HOST']) if 'IRON_PRODUCTION_TEST_HOST' in os.environ else Path(__file__).resolve().parents[1] / 'runs/native-production-v1/production_synthetic_host.exe'

class ProductionNativeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not HOST.is_file():
            if 'IRON_PRODUCTION_TEST_HOST' in os.environ:
                raise AssertionError('Explicit IRON_PRODUCTION_TEST_HOST host does not exist: ' + str(HOST))
            raise unittest.SkipTest('Native synthetic host not built; run the dedicated Windows native job')

    def run_host(self, *commands):
        self.assertTrue(HOST.is_file(), 'build-production.ps1 must be run first')
        result = subprocess.run([str(HOST)], input='\n'.join(commands)+'\n', text=True, capture_output=True, check=True)
        return [json.loads(line) for line in result.stdout.splitlines()]

    def test_snapshot_full_typed_handles_and_reallocation_capability(self):
        status, listed = self.run_host('status', 'list GER')
        self.assertTrue(status['auto_reallocate_other_lines'])
        self.assertEqual(status['delta_field'], 'requested_factories')
        s = listed['snapshot']
        self.assertEqual([x['handle'] for x in s['lines']], ['0x100000038', '0x200000039'])
        self.assertEqual(s['requested_factories_sum'], 7)
        self.assertEqual(s['active_factories_sum'], 5)
        self.assertIsNone(s['factory_supply'])

    def test_build_is_read_only_and_engine_max_rejects(self):
        built, rejected, listed, counts = self.run_host('factories_build GER 1234 0x100000038 3 -1', 'factories_post GER 1234 0x100000038 3 13', 'list GER', 'host_counts')
        self.assertTrue(built['constructed_verified']); self.assertTrue(built['can_execute']); self.assertFalse(built['posted'])
        self.assertFalse(rejected['ok']); self.assertFalse(rejected['can_execute']); self.assertFalse(rejected['posted'])
        self.assertEqual(listed['snapshot']['lines'][0]['requested_factories'], 3)
        self.assertEqual(counts, {'builds': 2, 'posts': 0})

    def test_zero_allocation_and_restore(self):
        posted, zero, restore, final = self.run_host('factories_post GER 1234 0x100000038 3 -3', 'list GER', 'factories_post GER 1234 0x100000038 0 3', 'list GER')
        self.assertTrue(posted['queue_accepted']); self.assertFalse(posted['effect_verified'])
        self.assertEqual(zero['snapshot']['lines'][0]['active_factories'], 0)
        self.assertEqual(zero['snapshot']['lines'][1]['active_factories'], 4)
        self.assertTrue(restore['queue_accepted'])
        self.assertEqual(final['snapshot']['lines'][0]['requested_factories'], 3)

    def test_scarce_supply_changes_other_line_and_requires_readback(self):
        posted, reduced, restored, listed = self.run_host('factories_post GER 1234 0x100000038 3 -1', 'list GER', 'factories_post GER 1234 0x100000038 2 1', 'list GER')
        self.assertTrue(posted['readback_required'])
        self.assertEqual([x['active_factories'] for x in reduced['snapshot']['lines']], [2, 3])
        self.assertTrue(restored['queue_accepted'])
        self.assertEqual([x['active_factories'] for x in listed['snapshot']['lines']], [2, 3])
        self.assertEqual([x['requested_factories'] for x in listed['snapshot']['lines']], [3, 4])

    def test_stale_wrong_owner_handle_and_negative_bound_do_not_construct(self):
        rows = self.run_host('factories_post ITA 1234 0x100000038 3 -1', 'factories_post GER 1235 0x100000038 3 -1', 'factories_post GER 1234 0x100000038 2 -1', 'factories_post GER 1234 0x900000038 3 -1', 'factories_post GER 1234 0x10000003b 3 -1', 'factories_post GER 1234 0x100000038 3 -4', 'host_counts')
        self.assertTrue(all(not r['ok'] for r in rows[:-1]))
        self.assertEqual(rows[-1], {'builds': 0, 'posts': 0})

    def test_pause_and_date_guards(self):
        row, counts = self.run_host('host_unpause', 'factories_post GER 1234 0x100000038 3 -1', 'host_counts')
        self.assertFalse(row['ok']); self.assertEqual(counts['posts'], 0)

    def test_priority_reorders_by_handle_not_gui_index(self):
        build, posted, listed = self.run_host('priority_build GER 1234 0x200000039 1 0', 'priority_post GER 1234 0x200000039 1 0', 'list GER')
        self.assertFalse(build['posted']); self.assertTrue(posted['queue_accepted'])
        self.assertEqual([r['handle'] for r in listed['snapshot']['lines']], ['0x200000039', '0x100000038'])
        self.assertEqual([r['priority'] for r in listed['snapshot']['lines']], [0, 1])

if __name__ == '__main__':
    unittest.main()

