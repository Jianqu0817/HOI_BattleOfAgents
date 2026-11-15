import copy,unittest
from native_air_lifecycle_evidence import split_checks,restored_checks

class EvidenceTests(unittest.TestCase):
    def setUp(self):
        w={'id':{'id':1},'count':80,'manpower':1600,'experience':0,'name':'one','equipment':{'equipment':{'id':{'id':99},'amount':80}},'mission':{'type':0}}
        self.before={'date':'1939.12.7.21','countries':{'ITA':{'production':{'equipments':{'equipment':[]}}}},'strategic_air':{'ITA':{'air_wing_pool':{'id':{'id':10},'definition':'fighter','air_base':{'id':2},'air_wings':w}}}}
        self.after=copy.deepcopy(self.before);p=self.after['strategic_air']['ITA']['air_wing_pool'];a=copy.deepcopy(w);b=copy.deepcopy(w)
        for x in (a,b):x['count']=40;x['manpower']=800;x['equipment']['equipment']['amount']=40
        b['id']['id']=2;b['name']='two';p['air_wings']=[a,b]
    def test_conservation_and_identity(self):self.assertTrue(split_checks(self.before,self.after,'ITA',1)['verified'])
    def test_loss_is_not_success(self):
        self.after['strategic_air']['ITA']['air_wing_pool']['air_wings'][1]['equipment']['equipment']['amount']=39
        self.assertFalse(split_checks(self.before,self.after,'ITA',1)['verified'])
    def test_restore_exact_air_and_stock(self):
        self.assertTrue(restored_checks(self.before,self.before,'ITA')['verified'])
        self.assertFalse(restored_checks(self.before,self.after,'ITA')['verified'])

if __name__=='__main__':unittest.main()
