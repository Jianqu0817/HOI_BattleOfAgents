import copy
import json
import unittest
from pathlib import Path
import native_production_actions_v17 as a
from native_production_efficiency import project

ROOT=Path(__file__).parent/'fixtures/production_v17'
def fixture(name):return json.loads((ROOT/name).read_text(encoding='utf-8'))['data']

class LiveFixtureTest(unittest.TestCase):
    def test_real_efficiency_units_and_refit_inventory(self):
        eff=project(fixture('efficiency_ITA.json'));known=[x for x in eff['lines'] if x['known']]
        self.assertEqual(len(known),6);self.assertTrue(all(x['cap_percentage_points']==85 for x in known))
        state=fixture('refit_ENG.json')['snapshot'];refits=[x for x in state['lines'] if x['native_type']==71]
        self.assertEqual(state['queue_count'],30);self.assertEqual(len(refits),4)
        self.assertTrue(all(int(x['refit_source_ship_handle'],16)&0xffffffff==51 for x in refits))
    def test_real_complete_models_and_honest_empty_mio(self):
        models=fixture('models_ENG.json');mios=fixture('mios_ENG.json')
        self.assertEqual(len(models['models']),76);self.assertTrue(models['complete_for_native_pool'])
        self.assertEqual(mios['organisations'],[]);self.assertTrue(mios['line_inventory_known'])
        self.assertFalse(mios['line_assignments_complete']);self.assertEqual(len(mios['line_assignments']),30)
    def test_real_naval_add_set_remove_effects(self):
        raw=fixture('naval_inventory.json');states={k:copy.deepcopy(raw[k]['snapshot']) for k in ['before','added','changed','restored']}
        states['before']['models']=raw['models']['models']
        # The real native v14 build explicitly validated source line+90==none.
        # Keep the real line fields (including requested=1), never edit the fixture.
        self.assertTrue(raw['model_build']['ok'] and raw['model_build']['source_identity_verified'])
        self.assertTrue(raw['remove_build']['ok'] and raw['remove_build']['source_identity_verified'])
        for phase in ('added','changed'):
            states[phase]['models']=raw['models']['models']
            states[phase]['line_assignments']=[{'line_handle':'0x3b100000039','manufacturer_known':True,'manufacturer_handle':None}]
        args=a.bind(a.ADD,{'target_variant_handle':'0x6b000000046','manufacturer_selection':'none'},states['before'])
        self.assertEqual(a.payload('ITA',a.ADD,args,build=True)[1],'line_add_build ITA 60793823 8 0x6b000000046 none')
        self.assertTrue(a.effect(a.ADD,args,states['added'],before=states['before']))
        args=a.bind(a.MODEL,{'line_handle':'0x3b100000039','target_variant_handle':'0x6b200000046'},states['added'])
        self.assertEqual(args['expected_requested'],1)
        self.assertEqual(a.payload('ITA',a.MODEL,args,build=True)[1],'line_model_build ITA 60793823 0x3b100000039 8 1 0x6b000000046 0x6b200000046')
        a.baseline(a.MODEL,args,states['added'])
        stale={**args,'expected_requested':0}
        with self.assertRaises(ValueError):a.baseline(a.MODEL,stale,states['added'])
        self.assertTrue(a.effect(a.MODEL,args,states['changed'],before=states['added']))
        args=a.bind(a.REMOVE,{'line_handle':'0x3b100000039'},states['changed'])
        self.assertEqual(args['expected_requested'],1)
        self.assertEqual(a.payload('ITA',a.REMOVE,args,build=True)[1],'line_remove_build ITA 60793823 0x3b100000039 8 1 0x6b200000046')
        self.assertTrue(a.effect(a.REMOVE,args,states['restored'],before=states['changed']))
        self.assertEqual(states['restored'],raw['before']['snapshot'])
    def test_save_evidence_preserves_resources(self):
        self.assertTrue(all(phase['verified'] and all(phase['checks'].values()) for phase in fixture('naval_lifecycle_save_acceptance.json')))

if __name__=='__main__':unittest.main()
