"""Same-date native tactic ID mapping never uses static definition order."""
import copy
import json
from pathlib import Path
import unittest
from own_tactics import tactic_catalog,resolve_own_battle_tactics
from native_information import information_from_parsed
from test_native_information import state

class OwnTacticsTests(unittest.TestCase):
    def catalog(self):
        return {'ok':True,'schema':'iron.native-tactics.v1','date_raw':123,'rows':[{'id':7,'key':'tactic_cc_storm','is_null':False}]}

    def test_real_native_catalog_maps_six_own_battles(self):
        f=json.loads((Path(__file__).parent/'fixtures/own_tactics_19391207.json').read_text(encoding='utf-8'))
        rows=resolve_own_battle_tactics(f['own_battles'],f['catalog'],f['date_raw'])
        self.assertEqual({r['battle_id']:r['tactic']['key'] for r in rows},
                         {3551:'tactic_basic_defend',3569:'tactic_basic_defend',3541:'tactic_basic_defend',
                          3564:'tactic_urban_defense',3436:'tactic_basic_attack',3562:'tactic_basic_defend'})

    def test_exact_engine_mapping_and_unknown_id(self):
        source=[{'battle_id':8,'tactic_id_raw':7},{'battle_id':9,'tactic_id_raw':999}]
        out=resolve_own_battle_tactics(source,self.catalog(),123,names={'tactic_cc_storm':'强攻'})
        self.assertEqual(out[0]['tactic']['key'],'tactic_cc_storm');self.assertEqual(out[0]['tactic']['name'],'强攻')
        self.assertIsNone(out[1]['tactic']);self.assertNotIn('tactic',source[0])

    def test_date_missing_or_changed_rejected(self):
        for expected in (None,124,True):
            with self.assertRaises(ValueError):tactic_catalog(self.catalog(),expected)

    def test_duplicate_or_invalid_identity_rejected(self):
        for mutation in ('duplicate','key','id'):
            raw=self.catalog()
            if mutation=='duplicate':raw['rows'].append(copy.deepcopy(raw['rows'][0]))
            elif mutation=='key':raw['rows'][0]['key']='bad"key'
            else:raw['rows'][0]['id']=True
            with self.assertRaises(ValueError):tactic_catalog(raw,123)

    def test_native_snapshot_required_and_own_battles_only(self):
        p=state()
        with self.assertRaises(ValueError):information_from_parsed(p,'ITA',tactics_native=self.catalog())
        out=information_from_parsed(p,'ITA',tactics_native=self.catalog(),native_snapshot={'date':p['date'],'date_raw':123})
        self.assertEqual(len(out['battles']),1);self.assertEqual(out['battles'][0]['tactic']['id'],7)
        self.assertNotIn('ENEMY',str(out))

if __name__=='__main__':unittest.main()
