import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import native_military_access_revoke_acceptance as fixture

class Game:
    pid=5;creation_time=6
    def __init__(self):self.ai={'SWI':True,'ITA':False,'GER':False};self.played=16;self.date=123;self.calls=[]
    def country_status(self,tag,*,request_id):
        self.calls.append(('read',tag));return {'state':dict(paused=True,date_raw=self.date,played_index=self.played,country_index={'SWI':7,'ITA':16,'GER':1}[tag],ai_enabled=self.ai[tag])}
    def set_ai(self,tag,expected,enabled,*,request_id):
        assert self.ai[tag]is expected;self.ai[tag]=enabled;self.calls.append(('ai',tag,expected,enabled));return {'ok':True}

class Tests(unittest.TestCase):
    def test_prepare_before_runner_restore_only_changed_actor(self):
        with tempfile.TemporaryDirectory()as folder:
            game=Game();out=Path(folder)/'fixture'
            def run(*args,**kwargs):
                self.assertFalse(game.ai['SWI']);self.assertEqual(kwargs['domain_module'],fixture.domain)
                out.mkdir();game.date+=1;return {'accepted':True}
            with patch.object(fixture,'base_run',side_effect=run):
                result=fixture.run_fixture(game,out,['SWI','ITA'],dict(country='SWI',type=fixture.domain.KIND,args={'recipient':'ITA'}),'save','dir',prepare_country='SWI')
            self.assertTrue(result['accepted']);self.assertTrue(game.ai['SWI']);self.assertFalse(game.ai['ITA']);self.assertFalse(game.ai['GER'])
            self.assertEqual([r for r in game.calls if r[0]=='ai'],[('ai','SWI',True,False),('ai','SWI',False,True)])
    def test_unknown_stops_then_explicit_restore_no_reprepare(self):
        with tempfile.TemporaryDirectory()as folder:
            game=Game();out=Path(folder)/'fixture';ledger=out.with_name(out.name+'.ai_control.json')
            with patch.object(fixture,'base_run',side_effect=RuntimeError('unknown order')):
                with self.assertRaises(RuntimeError):fixture.run_fixture(game,out,['SWI','ITA'],dict(country='SWI',type=fixture.domain.KIND,args={'recipient':'ITA'}),'save','dir',prepare_country='SWI')
            self.assertFalse(game.ai['SWI'])
            with self.assertRaises(ValueError):fixture.prepare_ai(game,'SWI',ledger)
            fixture.restore_ai(game,ledger);self.assertTrue(game.ai['SWI'])
            count=len(game.calls);fixture.restore_ai(game,ledger);self.assertEqual(count,len(game.calls))
    def test_already_off_is_not_changed_to_on(self):
        with tempfile.TemporaryDirectory()as folder:
            game=Game();game.ai['SWI']=False;p=Path(folder)/'ledger.json'
            fixture.prepare_ai(game,'SWI',p);fixture.restore_ai(game,p)
            self.assertFalse(game.ai['SWI']);self.assertFalse(any(r[0]=='ai'for r in game.calls))

if __name__=='__main__':unittest.main()
