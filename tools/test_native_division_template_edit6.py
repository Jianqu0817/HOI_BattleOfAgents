import copy
import json
from pathlib import Path
import unittest
import native_division_template_edit6 as a

FIXTURE=Path(__file__).parent/'fixtures/native_division_template_edit_v5.json'

class TemplateEdit6Tests(unittest.TestCase):
    def f(self):
        f=json.loads(FIXTURE.read_text(encoding='utf-8'))
        for phase in ('before','after'):
            s=f[phase]['state'];s.update(operation=a.OPERATION,schema=a.SCHEMA)
            for r in s['templates']:
                r['local_edit6_scope_eligible']=r.pop('local_edit4_scope_eligible');r['regimental_support']=[]
        q=f['quote'];q.update(operation=a.OPERATION,edit=dict(kind=1,x=0,y=1,source_key='artillery',action='remove',definition_id=0,key='-'),draft_regimental_support=[])
        q['draft_regiments']=copy.deepcopy(f['before']['state']['templates'][-1]['regiments'])
        return f
    def parsed(self, saved):
        return dict(date=saved['date'],division_templates=dict(division_template=list(saved['templates'].values())),countries=dict(ITA=dict(units=dict(division=[dict(r,id=dict(zip(('id','type'),map(int,k.split(':'))))) for k,r in saved['units'].items()]),production=dict(equipments=saved['stockpile']),manpower=saved['manpower'],deployment=saved['deployment'],experience_status=saved['experience'])))
    def quote(self,f):return a.payload(f['before']['state'],'ITA',60793855,f['target']['template_handle'],1,0,1,'remove',post=True,quote=f['quote'])
    def cat(self,f,x=0,y=2):
        return dict(ok=True,operation=a.OPERATION,country='ITA',date_raw=60793855,template_handle=f['target']['template_handle'],army_xp_raw=4735068,kind=1,x=x,y=y,source_key='-',normal_slot_state=1,probe_snapshot_unchanged=True,offered=[dict(definition_id=99999,key='medic',group_id=17)])
    def test_actual_prior_10xp_remove_projection_full_native_and_saved_ledger(self):
        f=self.f();op,p=self.quote(f);self.assertEqual(op,a.OPERATION);self.assertTrue(p.endswith(' remove 0 - 1000000'))
        self.assertTrue(a.native_effect(f['before']['state'],f['after']['state'],'ITA',60793855,f['target']['template_handle'],f['quote']))
        r=a.saved_effect(self.parsed(f['before']['saved']),self.parsed(f['after']['saved']),'ITA',(1107,52),f['quote'])
        self.assertTrue(r['accepted'],r['checks']);self.assertEqual(r['army_xp_debit_q15'],327680)
    def test_catalog_binds_country_source_slot_exact_xp_and_known_empty(self):
        f=self.f();c=self.cat(f);self.assertEqual(len(a.catalog(f['before']['state'],'ITA',60793855,f['target']['template_handle'],1,0,2,c)['offered']),1)
        for key,value in [('army_xp_raw',4735067),('country','GER'),('x',1),('source_key','artillery'),('probe_snapshot_unchanged',False)]:
            with self.assertRaises(ValueError):a.catalog(f['before']['state'],'ITA',60793855,f['target']['template_handle'],1,0,2,dict(c,**{key:value}))
        with self.assertRaises(ValueError):a.catalog(f['before']['state'],'ITA',60793855,f['target']['template_handle'],1,0,2,dict(c,offered=None))
        self.assertIn(' -',a.catalog_payload(f['before']['state'],'ITA',60793855,f['target']['template_handle'],1,0,2)[1])
    def test_add_needs_actual_selector_row_not_definition_database_presence(self):
        f=self.f();c=self.cat(f);row=c['offered'][0]
        r=a.payload(f['before']['state'],'ITA',60793855,f['target']['template_handle'],1,0,2,'add',row,offered=c)
        self.assertTrue(r[1].endswith(' - add 99999 medic'))
        with self.assertRaises(ValueError):a.payload(f['before']['state'],'ITA',60793855,f['target']['template_handle'],1,0,2,'add',dict(row,key='static_db_only'),offered=c)
        with self.assertRaises(ValueError):a.payload(f['before']['state'],'ITA',60793855,f['target']['template_handle'],1,0,1,'add',row,offered=c)
    def test_replace_exact_offered_identity_and_quoted_draft_delta(self):
        f=self.f();c=self.cat(f,y=1);c.update(source_key='artillery',normal_slot_state=0);row=c['offered'][0]
        q=f['quote'];q['edit'].update(action='replace',definition_id=99999,key='medic');q['draft_support'].append(dict(x=0,y=1,definition_id=99999,key='medic'))
        kw=dict(offered=c,post=True,quote=q)
        self.assertTrue(a.payload(f['before']['state'],'ITA',60793855,f['target']['template_handle'],1,0,1,'replace',row,**kw)[1].endswith('1000000'))
        q['draft_support'][0]['key']='unexpected'
        with self.assertRaises(ValueError):a.payload(f['before']['state'],'ITA',60793855,f['target']['template_handle'],1,0,1,'replace',row,**kw)
    def test_gui_affordability_identity_and_exact_fee_guards(self):
        f=self.f()
        for key,value in [('can_execute',False),('normal_save_gate',False),('army_xp_before_raw',4735067),('name','rename'),('army_xp_cost_raw',-1)]:
            bad=copy.deepcopy(f);bad['quote'][key]=value
            with self.assertRaises(ValueError):self.quote(bad)
    def test_one_q15_xp_drift_and_real_inventory_effects_reject(self):
        f=self.f();b=f['after']['state'];b['army_xp_raw']-=3
        self.assertFalse(a.native_effect(f['before']['state'],b,'ITA',60793855,f['target']['template_handle'],f['quote']))
        f=self.f();before=self.parsed(f['before']['saved']);after=self.parsed(f['after']['saved']);after['countries']['ITA']['manpower']={'changed':True}
        self.assertFalse(a.saved_effect(before,after,'ITA',(1107,52),f['quote'])['accepted'])
    def test_used_original_and_unknown_third_grid_are_not_local_slice(self):
        f=self.f()
        with self.assertRaises(ValueError):a.catalog_payload(f['before']['state'],'ITA',60793855,'0x3c00000034',1,0,2)
        del f['before']['state']['templates'][-1]['regimental_support']
        with self.assertRaises(ValueError):self.quote(f)
    def test_regiment_removal_keeps_actual_compacted_coordinates(self):
        f=self.f();raw=f['before']['state'];row=raw['templates'][-1];source=row['regiments'][0]
        q=f['quote'];q['edit']=dict(kind=0,x=source['x'],y=source['y'],source_key=source['key'],action='remove',definition_id=0,key='-');q['draft_support']=copy.deepcopy(row['support'])
        q['draft_regiments']=copy.deepcopy(row['regiments'][1:])
        for r in q['draft_regiments']:
            if r['x']==source['x']:r['y']-=1
        self.assertIn(' remove 0 - ',a.payload(raw,'ITA',60793855,f['target']['template_handle'],0,source['x'],source['y'],'remove',post=True,quote=q)[1])
    def test_old_operation_contract_not_promoted(self):
        import native_division_template_edit as old
        import native_division_template_edit_actions as formal
        self.assertEqual(old.OPERATION,'native_division_template_edit_v4');self.assertEqual(formal.OPERATION,'native_division_template_edit_v5')

if __name__=='__main__':unittest.main()
