import unittest
from native_army_ef_acceptance import _build_player_target
class Game:
    def __init__(self):self.current='ITA';self.calls=[]
    def country_status(self,tag,*,request_id):
        self.calls.append(('status',tag,request_id));return {'state':dict(paused=True,country_index={'ITA':3,'GER':1}[tag],played_index={'ITA':3,'GER':1}[self.current])}
    def control(self,expected,target,*,request_id):
        assert self.current==expected;self.calls.append(('control',expected,target));self.current=target;return {'ok':True}
class AcceptanceControlTests(unittest.TestCase):
    def test_noninitial_target_builds_selected_then_restores(self):
        game=Game();count=[]
        def build():
            self.assertEqual(game.current,'GER');count.append(1);return {'accepted_candidates':[1]}
        result=_build_player_target(game,'ITA','GER',build,request_prefix='fixture.control')
        self.assertEqual(result['accepted_candidates'],[1]);self.assertEqual(count,[1]);self.assertEqual(game.current,'ITA')
        self.assertEqual([x for x in game.calls if x[0]=='control'],[('control','ITA','GER'),('control','GER','ITA')])
    def test_build_failure_restores_without_retry(self):
        game=Game();count=[]
        def build():
            count.append(1);self.assertEqual(game.current,'GER');raise RuntimeError('pipe closed before build receipt')
        with self.assertRaisesRegex(RuntimeError,'pipe closed'):_build_player_target(game,'ITA','GER',build,request_prefix='fixture.control')
        self.assertEqual(count,[1]);self.assertEqual(game.current,'ITA')
    def test_initial_target_has_no_switch(self):
        game=Game();self.assertEqual(_build_player_target(game,'ITA','ITA',lambda:42,request_prefix='fixture.control'),42)
        self.assertFalse(any(c[0]=='control'for c in game.calls))
if __name__=='__main__':unittest.main()
