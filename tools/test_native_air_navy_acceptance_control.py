import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
from test_native_army_ef_acceptance import Game
from native_air_navy_acceptance import run_fixture
import native_proposal_audit  # Import the real builder before this test patches it.


class AirNavyFixtureControlTests(unittest.TestCase):
    def test_noninitial_target_build_is_selected_then_failure_restores_without_retry(self):
        game=Game()
        capture={'observations':{'GER':{}},'snapshots':{'GER':{}},'map_context':{},'manifest':{'restored_country':'ITA'}}
        def build(*args,**kwargs):
            self.assertEqual(game.current,'GER')
            raise RuntimeError('stop after one build, before execution')
        with tempfile.TemporaryDirectory()as directory, patch('native_capture.capture',return_value=capture), patch('native_proposals.build_player_proposals',side_effect=build)as builder:
            with self.assertRaisesRegex(RuntimeError,'before execution'):
                run_fixture(game,Path(directory)/'new',['GER','ITA'],{'country':'GER','type':'air.period.set','args':{}},None,None)
        self.assertEqual(builder.call_count,1)
        self.assertEqual(game.current,'ITA')
        self.assertEqual([c for c in game.calls if c[0]=='control'],[('control','ITA','GER'),('control','GER','ITA')])


if __name__=='__main__':unittest.main()
