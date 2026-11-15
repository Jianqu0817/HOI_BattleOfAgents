import unittest
from native_production_efficiency import project

class EfficiencyTest(unittest.TestCase):
    def sample(self):
        return {'ok':True,'country':'ITA','date_raw':60793823,'paused':True,'complete_for_military_lines':True,
                'lines':[{'line_handle':'0xa100000038','native_type':56,'military_efficiency_applicable':True,'known':True,
                          'current_raw':557005,'current_percentage_points_divisor':32768,'cap_raw':8500000,
                          'cap_percentage_points_divisor':100000,'cap_converted_raw':2785280,'cap_converted_percentage_points_divisor':32768},
                         {'line_handle':'0x8200000039','native_type':57,'military_efficiency_applicable':False,'known':False}]}
    def test_actual_units_and_naval_unknown(self):
        rows=project(self.sample())['lines']
        self.assertEqual(rows[0]['cap_percentage_points'],85)
        self.assertAlmostEqual(rows[0]['current_percentage_points'],16.998443603515625)
        self.assertEqual(rows[0]['cap_fraction'],.85)
        self.assertIsNone(rows[1]['cap_fraction'])
    def test_bad_known_units_fail(self):
        raw=self.sample();raw['lines'][0]['cap_percentage_points_divisor']=32768
        with self.assertRaises(ValueError):project(raw)

if __name__=='__main__':unittest.main()
