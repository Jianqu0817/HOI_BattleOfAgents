import copy
import unittest

from native_capabilities import capability_report
from test_native_observation import observe


class NativeCapabilitiesTests(unittest.TestCase):
    def test_combined_decision_and_continuous_wire_shapes_keep_frozen_query_binding(self):
        own=observe();tag=own['country'];date=own['date_raw']
        own['management_native']={
            'decisions':{'state':{'snapshot':{'tag':tag,'date_raw':date,'paused':True},
                                   'decisions':[{'id':'ordinary','country_candidate':True}]}},
            'progression':{'state':{'country':tag,'state':{'country':tag,'date_raw':date,'paused':True,
                'continuous_focuses':[{'id':'continuous_repair','daily_cost_raw':100000}]}}}}
        report=capability_report(own)
        self.assertEqual(report['read_collections']['native_decisions']['total'],1)
        self.assertEqual(report['read_collections']['native_continuous_focuses']['total'],1)
        own['management_native']['progression']['state']['state']['country']='ZZZ'
        with self.assertRaisesRegex(ValueError,'another country/date'):capability_report(own)

    def test_software_handlers_are_not_claimed_to_be_loaded_or_legal(self):
        own = observe()
        before = copy.deepcopy(own)
        report = capability_report(own)
        self.assertIn('research.select', report['software_action_types'])
        self.assertEqual(report['runtime_modules'], {})
        self.assertNotIn('research.select', report['published_candidates'])
        self.assertEqual(own, before)

    def test_current_backend_status_and_unknown_information_remain_separate(self):
        own = observe(); own['management_native'] = {'production': {
            'capabilities': {'operation': 'native_production_v1', 'ready': False, 'normal_command_queue': True},
            'coverage': {'mode': 'explicit_proposal_subset', 'exhaustive': False}}}
        report = capability_report(own)
        self.assertFalse(report['runtime_modules']['production']['runtime_ready'])
        self.assertFalse(report['runtime_modules']['production']['candidate_coverage']['exhaustive'])
        self.assertEqual(report['read_collections']['battles']['availability'], 'unknown')
        self.assertIsNone(report['read_collections']['battles']['total'])


if __name__ == '__main__': unittest.main()
