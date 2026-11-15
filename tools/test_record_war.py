"""Battle cameras follow same-date own combat rather than static front markers."""
import unittest

from record_war import battlefield_plan


class BattlefieldPlanTests(unittest.TestCase):
    def test_continuing_italian_attack_at_778_is_shown(self):
        battle = {'battle_id': 3436, 'province_id': 778, 'role': 'attacker',
                  'own_division_ids': [1098], 'duration_raw': 138}
        own = {'ITA': {'army': {'active_battles': [battle]}, 'divisions': [
            {'id': 1098, 'organisation': 12.4848, 'combat_status': 'attacking'}]}}
        plan = battlefield_plan(own)
        shot = next(row for row in plan if row['province'] == 778)
        self.assertEqual(shot['battles'], [battle])
        self.assertEqual(shot['own_units'][0]['organisation'], 12.4848)
        self.assertEqual(shot['country'], 'ITA')
        self.assertFalse(any(row['province'] == 9909 for row in plan))

    def test_no_combat_is_not_fabricated_and_enemy_data_is_not_used(self):
        plan = battlefield_plan({'ITA': {'army': {'active_battles': None}},
                                 'FRA': {'army': {'active_battles': [{'province_id': 999}]}}})
        self.assertFalse(any(row['battles'] for row in plan))
        self.assertFalse(any(row['province'] == 999 for row in plan))
        self.assertTrue(any('非战斗确认' in row['label'] for row in plan))

    def test_two_battle_locations_per_player_maximum(self):
        battles = [{'battle_id': p, 'province_id': p, 'role': 'attacker', 'duration_raw': p} for p in range(1, 8)]
        plan = battlefield_plan({'GER': {'army': {'active_battles': battles}}})
        self.assertEqual(len([row for row in plan if row['battles']]), 2)


class DeploymentCameraTests(unittest.TestCase):
    def test_real_id_and_position_not_destination_or_invented_armor(self):
        from record_war import recording_plan
        from test_deployment_objectives import frozen, goals
        own = frozen(); own['divisions'][0]['path'] = [9252]
        shots = recording_plan({'GER':own}, follow_deployments=True, objectives=goals())
        shot = next(r for r in shots if 'deployment_evidence' in r)
        self.assertEqual(shot['province'], 6521)
        self.assertEqual(shot['deployment_evidence']['path'], [9252])
        self.assertEqual(shot['deployment_evidence']['division_id'], 4)
        self.assertNotIn('装甲', shot['label'])
        self.assertNotIn('侦察', shot['label'])
        self.assertEqual(recording_plan({'GER':own}), battlefield_plan({'GER':own}))

    def test_combat_precedes_deployment_and_stale_units_rejected(self):
        from record_war import recording_plan
        from test_deployment_objectives import frozen, goals
        own = frozen(); own['divisions'][0]['path'] = [9252]
        own['army']['active_battles'] = [{'province_id':778, 'own_division_ids':[4]}]
        plan = recording_plan({'GER':own}, follow_deployments=True, objectives=goals())
        self.assertLess(next(i for i,r in enumerate(plan) if r['battles']),
                        next(i for i,r in enumerate(plan) if 'deployment_evidence' in r))
        own['army']['military_source']['date'] = '1939.8.13.12'
        with self.assertRaises(ValueError):
            recording_plan({'GER':own}, follow_deployments=True, objectives=goals())

    def test_completed_or_unavailable_units_are_not_followed(self):
        from record_war import deployment_shots
        from test_deployment_objectives import frozen, goals
        own = frozen()
        own['army']['military_availability'] = 'unavailable'
        self.assertEqual(deployment_shots({'GER':own}, goals()), [])
        own['army']['military_availability'] = 'available'
        for unit, target in zip(own['divisions'], (9252,479)):
            unit.update(location=target, path=[])
        self.assertEqual(deployment_shots({'GER':own}, goals()), [])


class ClockCameraTests(unittest.TestCase):
    def make_shots(self, folder):
        from record_war import BattlefieldShots
        from test_deployment_objectives import goals
        from unittest.mock import Mock
        shots = BattlefieldShots.__new__(BattlefieldShots)
        from pathlib import Path
        shots.directory = Path(folder)
        shots.follow_deployments = True; shots.follow_failed = False
        shots.last_follow_date = None; shots.follow_sequence = 0
        shots.seen_battle_handles = set()
        shots.battle_observation_initialized = False
        shots.objectives = goals(); shots.obs_config = 'unused'
        shots.game = Mock()
        shots.game.journal = Path(folder) / "view_requests"
        shots.game.call.side_effect = [dict(camera_request_accepted=True), dict(state={
            'date_raw':100, 'paused':True, 'hud_hidden':False,
            'camera_position':[1,180,2], 'camera_target':[1,180,2]})]
        return shots

    def test_reuses_trajectory_and_throttles_without_controller_switch(self):
        import tempfile, json
        from types import SimpleNamespace
        from unittest.mock import Mock, patch
        controls = {'GER': {'paused':True, 'date_raw':100, 'date':'1939-08-14T11:00:00'}}
        with tempfile.TemporaryDirectory() as tmp:
            shots = self.make_shots(tmp)
            runner = SimpleNamespace(date_raw=100, current='GER', events=[{
                'event':'trajectory_observation', 'date_raw':100, 'actions':{'move':{
                    'country':'GER', 'action_id':'move', 'available':True,
                    'observed':{'province':6521, 'path':[9252]}}}}],
                plan={'countries':[{'tag':'GER', 'actions':[{'id':'move','unit_id':4}]}]},
                country=Mock(), control=Mock(), call=Mock())
            obs = Mock(); obs.call.return_value = {'outputActive':True,'outputTimecode':'00:01:00.000'}
            with patch('record_war.OBS', return_value=obs), patch('record_war.time.sleep'):
                shots.clock_boundary(1, runner, controls)
                runner.date_raw = 105
                controls["GER"]["date_raw"] = 105
                shots.clock_boundary(1, runner, controls)
            runner.call.assert_not_called(); runner.control.assert_not_called()
            rows = [json.loads(x) for x in (shots.directory/'deployment_camera.jsonl').read_text(encoding='utf-8').splitlines()]
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]['status'], 'captured')
            self.assertEqual(rows[0]['province'], 6521)
            self.assertEqual(rows[0]['deployment_evidence']['division_id'], 4)

    def test_camera_failure_is_durable_and_does_not_replay_game_orders(self):
        import tempfile, json
        from types import SimpleNamespace
        from unittest.mock import Mock
        controls = {'GER': {'paused':True, 'date_raw':100, 'date':'1939-08-14T11:00:00'}}
        with tempfile.TemporaryDirectory() as tmp:
            shots = self.make_shots(tmp)
            shots.game.call.side_effect = RuntimeError('camera unavailable')
            runner = SimpleNamespace(date_raw=100, current='GER', events=[],
                country=Mock(), control=Mock(), call=Mock(return_value={'province':6521,'path':[9252]}))
            shots.clock_boundary(1,runner,controls)
            self.assertTrue(shots.follow_failed)
            row = json.loads((shots.directory/'deployment_camera.jsonl').read_text(encoding='utf-8'))
            self.assertEqual(row['status'],'failed')
            self.assertEqual(runner.call.call_args.args[0],'native_move')
            self.assertTrue(runner.call.call_args.args[1].startswith('inspect_unit'))

    def test_current_native_battle_wins_without_unit_read(self):
        import tempfile, json
        from types import SimpleNamespace
        from unittest.mock import Mock, patch
        import own_battle_information as battle
        controls = {'GER': {'paused':True, 'date_raw':100, 'date':'1939-08-14T11:00:00'}}
        raw = dict(ok=True, schema=battle.SCHEMA, country='GER', date_raw=100, paused=True,
                   source=battle.SOURCE, scope=battle.SCOPE, fixed_point_scale=100000,
                   battles=[dict(battle_handle='0x100000001',province_id=778,actual_combat_width_raw=8000000)])
        with tempfile.TemporaryDirectory() as tmp:
            shots = self.make_shots(tmp)
            runner = SimpleNamespace(date_raw=100,current='GER',events=[dict(event='receipt',
                operation=battle.OPERATION,result=raw)], country=Mock(),control=Mock(),call=Mock())
            obs = Mock(); obs.call.return_value = {'outputActive':True,'outputTimecode':'00:01:00.000'}
            with patch('record_war.OBS', return_value=obs), patch('record_war.time.sleep'):
                shots.clock_boundary(1,runner,controls)
            runner.call.assert_not_called()
            row=json.loads((shots.directory/'deployment_camera.jsonl').read_text(encoding='utf-8'))
            self.assertEqual(row['province'],778)
            self.assertEqual(row['battle_evidence']['battle_handle'],'0x100000001')
            self.assertTrue(row['new_battle_observed'])
            self.assertTrue(row['battle_initial_baseline'])
            self.assertEqual(row['label'],'真实交战首次观测')
            self.assertNotIn('combat_started',row)

    def test_unit_inspection_restores_original_country(self):
        import tempfile
        from types import SimpleNamespace
        from unittest.mock import Mock, patch
        controls = {'GER': {'paused':True, 'date_raw':100, 'date':'1939-08-14T11:00:00'}}
        with tempfile.TemporaryDirectory() as tmp:
            shots=self.make_shots(tmp)
            runner=SimpleNamespace(date_raw=100,current='ITA',events=[],country=Mock(),
                                   call=Mock(return_value={'province':6521,'path':[9252]}))
            switches=[]
            def control(tag): switches.append(tag); runner.current=tag
            runner.control=control
            obs=Mock();obs.call.return_value={'outputActive':True,'outputTimecode':'00:01:00.000'}
            with patch('record_war.OBS',return_value=obs),patch('record_war.time.sleep'):
                shots.clock_boundary(1,runner,controls)
            self.assertEqual(switches,['GER','ITA'])
            self.assertEqual(runner.current,'ITA')

    def test_first_observed_battle_bypasses_six_hours_and_is_not_realerted(self):
        import tempfile, json
        from types import SimpleNamespace
        from unittest.mock import Mock, patch
        import own_battle_information as battle
        controls={'GER':dict(paused=True,date_raw=100,date='1939-08-14T11:00:00')}
        def raw(date, rows):
            return dict(ok=True,schema=battle.SCHEMA,country='GER',date_raw=date,paused=True,
                        source=battle.SOURCE,scope=battle.SCOPE,fixed_point_scale=100000,battles=rows)
        with tempfile.TemporaryDirectory() as tmp:
            shots=self.make_shots(tmp)
            runner=SimpleNamespace(date_raw=100,current='GER',events=[dict(event='receipt',
                operation=battle.OPERATION,result=raw(100,[]))],country=Mock(),control=Mock(),
                call=Mock(return_value={'province':6521,'path':[9252]}))
            state=dict(paused=True,hud_hidden=False,camera_position=[1,180,2],camera_target=[1,180,2])
            shots.game.call.side_effect=lambda op,payload,**kw: (dict(camera_request_accepted=True)
                if payload.startswith('frame_province') else dict(state=dict(state,date_raw=runner.date_raw)))
            obs=Mock();obs.call.return_value={'outputActive':True,'outputTimecode':'00:01:00.000'}
            rows=[dict(battle_handle='0x100000001',province_id=778,actual_combat_width_raw=8000000)]
            with patch('record_war.OBS',return_value=obs),patch('record_war.time.sleep'):
                shots.clock_boundary(1,runner,controls)
                for date in (101,102,107):
                    runner.date_raw=date;controls['GER']['date_raw']=date
                    runner.events.append(dict(event='receipt',operation=battle.OPERATION,result=raw(date,rows)))
                    shots.clock_boundary(1,runner,controls)
            recorded=[json.loads(r) for r in (shots.directory/'deployment_camera.jsonl').read_text(encoding='utf-8').splitlines()]
            self.assertEqual([r['date_raw'] for r in recorded],[100,101,107])
            self.assertTrue(recorded[1]['new_battle_observed'])
            self.assertFalse(recorded[1]['battle_initial_baseline'])
            self.assertFalse(recorded[2]['new_battle_observed'])
            self.assertEqual(recorded[1]['label'],'真实交战首次观测')
            self.assertEqual(recorded[1]['battle_evidence']['province_id'],778)
            self.assertTrue(recorded[1]['camera_request_journal'].endswith(recorded[1]['camera_request_id']+'.json'))
            runner.call.assert_called_once()


if __name__ == '__main__':
    unittest.main()
