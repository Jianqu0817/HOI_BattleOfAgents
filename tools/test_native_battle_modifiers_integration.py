import copy,json,unittest
from pathlib import Path
from native_information_requests import collect_country,validate_queries
from native_information import information_from_parsed,frozen_query,information_brief,IDENTITY
from own_battle_unit_modifiers import OPERATION
from test_native_information import observed


class BattleModifiersIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.raw=json.loads((Path(__file__).parent/'fixtures/own_battle_unit_modifiers_60793850.json').read_text(encoding='utf-8'))['native']
        self.calls=[]

    def inputs(self,tag='ITA',targets=None):
        def call(op,wire):self.calls.append((op,wire));return copy.deepcopy(self.raw[tag])
        return collect_country(call,tag,60793850,targets or {})

    def own(self,tag='ITA',inputs=None):
        parsed={'date':'1939.12.9.3','countries':{tag:{'units':{'division':[]}}},'combat':{'land_combat':[]}}
        info=information_from_parsed(parsed,tag,native_snapshot={'date':parsed['date'],'date_raw':60793850},**(inputs or {}))
        own=observed();own.update(country=tag,date=parsed['date'],date_raw=60793850,divisions=[],information_context=info);return own

    def query(self,own,**kwargs):return frozen_query(own,{k:own[k]for k in IDENTITY},{'collection':'native_battle_unit_modifiers',**kwargs})

    def test_default_false_does_not_add_rpc_or_default_context(self):
        self.assertEqual(self.inputs(),{});self.assertEqual(self.inputs(targets={'battle_modifiers':False}),{});self.assertEqual(self.calls,[])
        self.assertNotIn('native_battle_unit_modifiers',information_brief(self.own())['query_index'])

    def test_actual_rows_paginate_and_preserve_independent_unknowns_and_time(self):
        own=self.own(inputs=self.inputs(targets={'battle_modifiers':True}));self.assertEqual(self.calls,[(OPERATION,'list ITA 60793850')])
        page=self.query(own,limit=10);self.assertEqual((page['total'],page['next_offset']),(29,10))
        rows=own['information_context']['native_battle_unit_modifiers']
        self.assertEqual(sum(r['modifiers']['terrain']is not None for r in rows),12)
        self.assertEqual(sum(r['modifiers']['supply']is not None for r in rows),24)
        self.assertTrue(all(r['modifiers']['weather']is None and r['computed_date_raw']is None for r in rows))
        self.assertTrue(all(r['observed_date_raw']==60793850 for r in rows))
        self.assertNotIn('native_battle_widths',own['information_context'])
        brief=information_brief(own);self.assertEqual(brief['query_index']['native_battle_unit_modifiers']['total'],29)
        self.assertNotIn('attack_delta_raw',json.dumps(brief))

    def test_available_empty_and_foreign_scope_before_pagination(self):
        ger=self.own('GER',self.inputs('GER',{'battle_modifiers':True}));self.assertEqual((self.query(ger)['availability'],self.query(ger)['total']),('available',0))
        ita=self.own(inputs=self.inputs(targets={'battle_modifiers':True}));ita['information_context']['native_battle_unit_modifiers'].insert(0,{'country':'ENG','id':'secret'})
        page=self.query(ita,limit=1);self.assertEqual(page['total'],29);self.assertNotIn('secret',json.dumps(page))

    def test_stale_foreign_and_malformed_request_refuse_before_freeze(self):
        with self.assertRaises(ValueError):validate_queries({'ITA':{'battle_modifiers':1}},['ITA'])
        for change in ({'country':'ENG'},{'date_raw':60793849},{'scope':'all_units'}):
            with self.subTest(change=change),self.assertRaises(ValueError):collect_country(lambda *_:dict(self.raw['ITA'],**change),'ITA',60793850,{'battle_modifiers':True})
        own=self.own(inputs=self.inputs(targets={'battle_modifiers':True}));own['information_context']['native_battle_unit_modifiers'][0]['date_raw']-=1
        with self.assertRaises(ValueError):self.query(own)


if __name__=='__main__':unittest.main()
