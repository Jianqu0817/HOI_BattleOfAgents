import json
from datetime import datetime, timezone
from pathlib import Path
import tempfile
import unittest

from war_recordings import clock_camera, clock_recording_parts


class ClockCameraTests(unittest.TestCase):
    def test_resumed_turn_is_split_by_recording_without_losing_or_repeating_hours(self):
        a = {'output_path': 'a.mkv'}; b = {'output_path': 'b.mkv'}
        def segment(begin, end):
            self.assertLessEqual(begin, end)
            self.assertEqual(begin.hour, end.hour)
            return a if begin.hour == 0 else b
        events=[]
        for hour, minute, raw in [(0, 1, 106), (0, 2, 112), (1, 1, 118)]:
            start=f'2026-11-14T{hour:02d}:{minute:02d}:00+00:00'
            end=f'2026-11-14T{hour:02d}:{minute:02d}:10+00:00'
            events += [{'event':'intent','operation':'native_clock_v1','payload':'step 6','utc':start},
                       {'event':'clock_chunk','utc':end,'observed_hour_delta':6,
                        'state':{'date_raw':raw,'date':'1939-09-21T05:00:00'}}]
        parts=clock_recording_parts(events,segment)
        self.assertEqual([p['game_hours'] for p in parts],[12,6])
        self.assertEqual([p['segment']['output_path'] for p in parts],['a.mkv','b.mkv'])
        self.assertEqual((parts[0]['date_raw'],parts[0]['end_date_raw'],parts[1]['date_raw'],parts[1]['end_date_raw']), (100,112,112,118))
        with self.assertRaises(ValueError):clock_recording_parts(events[:-1],segment)

    def test_clock_chunk_crossing_feb_28_keeps_the_no_leap_calendar(self):
        a = {'output_path': 'a.mkv'}
        events = [{'event': 'intent', 'operation': 'native_clock_v1', 'payload': 'step 6', 'utc': '2026-11-14T00:01:00+00:00'},
                  {'event': 'clock_chunk', 'utc': '2026-11-14T00:01:10+00:00', 'observed_hour_delta': 6,
                   'state': {'date_raw': 100, 'date': '1936-03-01T05:00:00'}}]
        parts = clock_recording_parts(events, lambda begin, end: a)
        # 1936-02-29 does not exist in the game calendar: 6 hours before 1936-03-01T05 is 1936-02-28T23.
        self.assertEqual((parts[0]['start_date'].year, parts[0]['start_date'].month,
                          parts[0]['start_date'].day, parts[0]['start_date'].hour), (1936, 2, 28, 23))
        self.assertEqual(parts[0]['date_raw'], 94)

    def test_follows_778_receipt_not_legacy_german_odd_turn_preset(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'view_requests').mkdir()
            nonce='1762920000000000000';group='view-'+nonce
            record={'intent':{'operation':'native_view_v3','payload':'frame_province 778 120'},
                    'receipt':{'ok':True,'result':{'camera_request_accepted':True,'center_requested_province':778,'state':{'date_raw':100}}}}
            path=root/'view_requests'/(group+'-action-camera.json');path.write_text(json.dumps(record),encoding='utf-8')
            row={'turn':1,'phase':'before','utc_end':'2026-11-12T00:00:00+00:00','date_raw':100,
                 'image':str(root/('001_before_2_'+nonce+'.png')),'province':778,'label':'意大利真实交战'}
            _, bound=clock_camera([row],root/'map_shots.jsonl',1,datetime(2026,11,12,0,0,1,tzinfo=timezone.utc))
            self.assertEqual(bound['province'],778);self.assertIn('意大利',bound['label'])
            record['receipt']['result']['state']['date_raw']=99;path.write_text(json.dumps(record),encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'does not match'):
                clock_camera([row],root/'map_shots.jsonl',1,datetime(2026,11,12,0,0,1,tzinfo=timezone.utc))

    def test_explicit_deployment_camera_uses_actual_journal(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);path=root/'real-camera-request.json'
            record={'intent':{'operation':'native_view_v3','payload':'frame_province 611 180'},
                    'receipt':{'ok':True,'result':{'camera_request_accepted':True,'center_requested_province':611,'state':{'date_raw':100}}}}
            path.write_text(json.dumps(record),encoding='utf-8')
            row={'turn':2,'phase':'before','utc_end':'2026-11-12T00:00:00+00:00','date_raw':100,
                 'image':'deployment.png','province':611,'label':'实际部署','camera_request':str(path)}
            at=datetime(2026,11,12,0,0,1,tzinfo=timezone.utc)
            _,bound=clock_camera([row],root/'map_shots.jsonl',2,at)
            self.assertEqual(bound['province'],611)
            self.assertEqual(bound['camera_request'],str(path.resolve()))
            record['receipt']['result']['state']['date_raw']=99;path.write_text(json.dumps(record),encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'does not match'):
                clock_camera([row],root/'map_shots.jsonl',2,at)
            path.unlink()
            with self.assertRaisesRegex(ValueError,'receipt is missing'):
                clock_camera([row],root/'map_shots.jsonl',2,at)

    def test_missing_receipt_does_not_invent_a_camera_location(self):
        row={'turn':1,'phase':'before','utc_end':'2026-11-12T00:00:00+00:00','date_raw':100,'image':'legacy.png'}
        _,bound=clock_camera([row],Path('unused/map_shots.jsonl'),1,datetime(2026,11,12,0,0,1,tzinfo=timezone.utc))
        self.assertIsNone(bound['province']);self.assertEqual(bound['camera_binding'],'unavailable')


class NativeCameraTrackTests(unittest.TestCase):
    identity = {'pid':123, 'creation_time':456}

    def sample(self, root, key, province, raw, second):
        state=dict(date_raw=raw,paused=True,hud_hidden=False,
                   camera_position=[1,180,2],camera_target=[1,180,2])
        row=dict(status='captured',turn=1,province=province,date_raw=raw,
                 utc_start=f'2026-11-14T00:00:{second:02d}+00:00',
                 utc_end=f'2026-11-14T00:00:{second+1:02d}+00:00',
                 recording_timecode=f'00:00:{second+1:02d}.000',camera_state=state,
                 camera_request_id=key,camera_request_journal=str(root/(key+'.json')),
                 camera_settled_journal=str(root/(key+'-settled.json')))
        for name,payload in [(key,f'frame_province {province} 180'),(key+'-settled','status')]:
            result=dict(state=state)
            if name==key:result.update(camera_request_accepted=True,center_requested_province=province)
            record=dict(status='received',intent=dict(self.identity,operation='native_view_v3',payload=payload,request_id=name),
                        receipt=dict(ok=True,id=name,result=result))
            (root/(name+'.json')).write_text(json.dumps(record),encoding='utf-8')
        return row

    def part(self):
        return dict(begin=datetime(2026,11,14,0,0,10,tzinfo=timezone.utc),
                    end=datetime(2026,11,14,0,0,40,tzinfo=timezone.utc),date_raw=100,end_date_raw=112,
                    segment={'output_path':'real.mkv'})

    def test_changing_provinces_and_preceding_sample_keep_original_timecodes(self):
        from war_recordings import load_camera_track,camera_track_binding
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);a=self.sample(root,'one',6521,100,5);b=self.sample(root,'two',778,106,20)
            b.update(new_battle_observed=True,first_observed_battle_handles=['0x100000001'])
            track=root/'deployment_camera.jsonl';track.write_text('\n'.join(map(json.dumps,[a,b])),encoding='utf-8')
            rows=load_camera_track(track,self.identity)
            camera=camera_track_binding(rows,track,self.part(),lambda begin,end:{'output_path':'real.mkv'})
            self.assertIsNone(camera['province'])
            self.assertEqual(camera['camera_binding'],'native_camera_track')
            self.assertEqual([r['province']for r in camera['camera_track']],[6521,778])
            self.assertEqual(camera['camera_track'][0]['recording_timecode'],'00:00:06.000')
            self.assertEqual(camera['camera_track'][1]['first_observed_battle_handles'],['0x100000001'])

    def test_wrong_date_forged_target_and_process_are_rejected(self):
        from war_recordings import validate_camera_sample,camera_track_binding
        import copy
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);row=self.sample(root,'one',778,106,20)
            for field,value in [('date_raw',105),('province',611)]:
                wrong=copy.deepcopy(row);wrong[field]=value
                with self.assertRaises(ValueError):validate_camera_sample(wrong,self.identity)
            for field in ('pid','creation_time'):
                identity=dict(self.identity);identity[field]+=1
                with self.assertRaises(ValueError):validate_camera_sample(row,identity)
            path=Path(row['camera_request_journal']);record=json.loads(path.read_text(encoding='utf-8'))
            record['receipt']['id']='invented';path.write_text(json.dumps(record),encoding='utf-8')
            with self.assertRaises(ValueError):validate_camera_sample(row,self.identity)
            row['date_raw']=120
            with self.assertRaisesRegex(ValueError,'outside clock'):
                camera_track_binding([row],root/'track',self.part(),lambda a,b:{'output_path':'real.mkv'})

    def test_failed_sample_remains_unknown_without_old_province_fallback(self):
        from war_recordings import camera_track_binding,load_camera_track
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);row=self.sample(root,'one',6521,100,3)
            failed=dict(status='failed',date_raw=100,province=9252,
                        utc_start='2026-11-14T00:00:07+00:00',utc_end='2026-11-14T00:00:08+00:00',reason='camera unavailable')
            path=root/'track';path.write_text('\n'.join(map(json.dumps,[row,failed])),encoding='utf-8')
            camera=camera_track_binding(load_camera_track(path,self.identity),path,self.part(),lambda a,b:{'output_path':'real.mkv'})
            self.assertEqual(camera['camera_track_coverage'],'partial_or_unknown')
            self.assertEqual(len(camera['camera_track']),2)
            self.assertIsNone(camera['camera_track'][1]['province'])
            self.assertEqual(camera['camera_track'][1]['unknown_reason'],'camera unavailable')
            path.write_text('\n'.join(map(json.dumps,[failed,row])),encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'chronological'):load_camera_track(path,self.identity)

    def test_build_index_keeps_private_clock_segments_separate_in_one_obs_file(self):
        from war_recordings import build_index
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            video = root / 'real.mkv'
            video.touch()
            manifest = {'config': {'show': {'private_player_reviews': True}},
                        'turns': [{'index': 1, 'status': 'completed', 'final_date_raw': 112}]}
            (root / 'manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
            recording = {'output_path': str(video), 'active': False,
                         'started_at': '2026-11-14T00:00:00+00:00', 'ended_at': '2026-11-14T00:05:00+00:00'}
            (root / 'recording.json').write_text(json.dumps(recording), encoding='utf-8')
            shots = root / 'map_shots.jsonl'
            shot = {'turn': 1, 'phase': 'before', 'date_raw': 100, 'image': 'plate.png',
                    'utc_start': '2026-11-14T00:00:01+00:00', 'utc_end': '2026-11-14T00:00:02+00:00',
                    'recording_timecode_start': '00:00:01.000', 'recording_timecode_end': '00:00:02.000'}
            shots.write_text(json.dumps(shot), encoding='utf-8')
            turn = root / 'native_turns' / 'turn_001'
            private = turn / 'private_reviews' / 'review_001'
            private.mkdir(parents=True)
            timeline = [{'number': 0, 'start_raw': 100, 'end_raw': 104},
                        {'number': 1, 'start_raw': 104, 'end_raw': 112}]
            (turn / 'private_review_timeline.json').write_text(json.dumps(timeline), encoding='utf-8')
            for directory, minute, start_raw, end_raw in [(turn, 0, 100, 104), (private, 4, 104, 112)]:
                start = f'2026-11-14T00:{minute:02d}:10+00:00'
                end = f'2026-11-14T00:{minute:02d}:20+00:00'
                hours = end_raw - start_raw
                events = [dict(event='intent', operation='native_clock_v1', payload=f'step {hours}', utc=start),
                          dict(event='clock_chunk', utc=end, observed_hour_delta=hours,
                               state=dict(date_raw=end_raw, date=f'1939-09-21T{end_raw - 100:02d}:00:00'))]
                (directory / 'audience_facts.jsonl').write_text('\n'.join(map(json.dumps, events)), encoding='utf-8')
            with patch('war_recordings.subprocess.run') as render:
                rows = build_index(root, shots, root / 'index.jsonl')
                self.assertEqual(render.call_count, 2)
                moving = [row for row in rows if row['phase'] == 'battlefield']
                self.assertEqual([(row['private_review_segment'], row['game_hours']) for row in moving], [(0, 4), (1, 8)])
                self.assertLess(moving[0]['start_seconds'] + moving[0]['duration'], moving[1]['start_seconds'])
                self.assertEqual(Path(moving[1]['source']).parent, private.resolve())
                (private / 'audience_facts.jsonl').unlink()
                with self.assertRaises(FileNotFoundError):
                    build_index(root, shots, root / 'missing.jsonl')

    def test_build_index_explicit_track_does_not_use_static_action_camera(self):
        from war_recordings import build_index
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);video=root/'real.mkv';video.write_bytes(b'fixture')
            manifest=dict(game_identity=self.identity,turns=[dict(index=1,status='completed')])
            (root/'manifest.json').write_text(json.dumps(manifest),encoding='utf-8')
            (root/'recording.json').write_text(json.dumps(dict(output_path=str(video),active=False,
                started_at='2026-11-14T00:00:00+00:00',ended_at='2026-11-14T00:01:00+00:00')),encoding='utf-8')
            shots=root/'map_shots.jsonl';shots.write_text(json.dumps(dict(turn=1,phase='before',date_raw=100,
                utc_start='2026-11-14T00:00:01+00:00',utc_end='2026-11-14T00:00:02+00:00',
                recording_timecode_start='00:00:01.000',recording_timecode_end='00:00:02.000',
                image='plate.png',province=549,label='before')),encoding='utf-8')
            journal=root/'native_turns/turn_001';journal.mkdir(parents=True)
            events=[dict(event='intent',operation='native_clock_v1',payload='step 12',utc='2026-11-14T00:00:10+00:00'),
                    dict(event='clock_chunk',utc='2026-11-14T00:00:40+00:00',observed_hour_delta=12,
                         state=dict(date_raw=112,date='1939-09-21T12:00:00'))]
            (journal/'audience_facts.jsonl').write_text('\n'.join(map(json.dumps,events)),encoding='utf-8')
            track=root/'track';track.write_text('\n'.join(map(json.dumps,[self.sample(root,'one',6521,100,5),
                            self.sample(root,'two',778,106,20)])),encoding='utf-8')
            with patch('war_recordings.subprocess.run') as render,patch('war_recordings.clock_camera') as static:
                result=build_index(root,shots,root/'index.jsonl',camera_track=track)
            static.assert_not_called()
            self.assertEqual(render.call_count,1)  # Mocked only: no ffmpeg/video rendering.
            moving=next(r for r in result if r['phase']=='battlefield')
            self.assertIsNone(moving['province'])
            self.assertEqual(moving['camera_binding'],'native_camera_track')
            self.assertEqual([r['province'] for r in moving['camera_track']],[6521,778])
            self.assertEqual(moving['game_hours'],12)

    def test_iron_ffmpeg_env_overrides_the_default_shotcut_path(self):
        import os
        from war_recordings import build_index
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);video=root/'real.mkv';video.touch()
            manifest=dict(turns=[dict(index=1,status='completed')])
            (root/'manifest.json').write_text(json.dumps(manifest),encoding='utf-8')
            (root/'recording.json').write_text(json.dumps(dict(output_path=str(video),active=False,
                started_at='2026-11-14T00:00:00+00:00',ended_at='2026-11-14T00:01:00+00:00')),encoding='utf-8')
            shots=root/'map_shots.jsonl';shots.write_text(json.dumps(dict(turn=1,phase='before',date_raw=100,
                utc_start='2026-11-14T00:00:01+00:00',utc_end='2026-11-14T00:00:02+00:00',
                recording_timecode_start='00:00:01.000',recording_timecode_end='00:00:02.000',
                image='plate.png')),encoding='utf-8')
            journal=root/'native_turns/turn_001';journal.mkdir(parents=True)
            events=[dict(event='intent',operation='native_clock_v1',payload='step 12',utc='2026-11-14T00:00:10+00:00'),
                    dict(event='clock_chunk',utc='2026-11-14T00:00:40+00:00',observed_hour_delta=12,
                         state=dict(date_raw=112,date='1939-09-21T12:00:00'))]
            (journal/'audience_facts.jsonl').write_text('\n'.join(map(json.dumps,events)),encoding='utf-8')
            custom=root/'portable-ffmpeg.exe'
            with patch('war_recordings.subprocess.run') as render,patch.dict(os.environ,{'IRON_FFMPEG':str(custom)}):
                build_index(root,shots,root/'index.jsonl')
            self.assertEqual(render.call_args.args[0][0],str(custom))


if __name__=='__main__':unittest.main()
