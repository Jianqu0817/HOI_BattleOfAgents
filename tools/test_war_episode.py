"""Offline tests; no game/OBS/network/model requests."""
import json
import shutil
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import wave
import numpy as np
from PIL import Image
import war_episode as war


class WarEpisodeTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='iron-war-')
        self.root=Path(self.temp.name);self.campaign=self.root/'campaign';self.work=self.root/'edit'
        trial=self.campaign/'trials/turn_001';trial.mkdir(parents=True)
        war.write(self.campaign/'manifest.json',{'config':{'production':{'assignments':{'GER':'gpt','ITA':'claude','host':'glm'}}}})
        war.write(trial/'public_diplomacy.json',[
            {'id':'speech1','country':'GER','visibility':'public','round':1,'message':'克莱德，我们先守住战线。'},
            {'id':'private','country':'GER','visibility':'private','round':1,'message':'秘密不能公开。'},
            {'id':'speech2','country':'ITA','visibility':'public','round':1,'message':'我来掩护。'}])
        war.write(trial/'table_host.json',[{'visibility':'public','message':'先看双方如何配合。','refs':['speech1','speech2']}])
        turn=self.campaign/'turns/turn_001';turn.mkdir(parents=True)
        war.write(turn/'result.json',{'requests':{'GER':{'reason':'不公开的计划'}}})
        Image.new('RGB',(1280,720),'#587b72').save(self.root/'map.png')
        self.shots=self.root/'map_shots.jsonl';self.shots.write_text(json.dumps({'turn':1,'date':'1939.9.1.12','image':'map.png','label':'离线测试图'})+'\n','utf8')
    def tearDown(self): self.temp.cleanup()
    def test_dated_plate_uses_still_when_obs_timecode_is_not_calibrated(self):
        shot={'turn':1,'date':'1939.9.1.12','image':'map.png','prefer_still_plate':True,
              'video_path':'raw-recording.mp4','start_seconds':12.0,'duration':2.0}
        self.shots.write_text(json.dumps(shot)+'\n','utf8')
        with patch('war_episode.video_map',side_effect=AssertionError('uncalibrated moving plate')):
            value=war.load_shots(self.shots)[0]
        self.assertNotIn('video_path',value)
        self.assertEqual(value['source_recording'],{key:shot[key] for key in ('video_path','start_seconds','duration')})
        self.assertEqual(value['image'],str((self.root/'map.png').resolve()))

    def test_public_order_and_isolation(self):
        result=war.prepare(self.campaign,self.shots,self.work)
        self.assertEqual([r['role'] for r in result['rows']],['gpt','claude','glm'])
        self.assertNotIn('秘密', (self.work/'prepared.json').read_text('utf8'))
        self.assertNotIn('不公开的计划', (self.work/'source_index.json').read_text('utf8'))
        self.assertEqual(result['rows'][0]['mentions'],['claude'])
    def test_military_report_is_citable_without_inventing_public_speech(self):
        path=self.campaign/'turns/turn_001/result.json'
        war.write(path,{'military_report':{'visibility':'audience_only','countries':{'ITA':{'active_battles':[{'battle_id':3436}]}}}})
        _,index,rows=war.sources(self.campaign)
        self.assertEqual(index['T001-evidence-military']['pointer'],'/military_report')
        self.assertEqual(index['T001-evidence-military']['visibility'],'audience_only')
        self.assertFalse(any(row.get('kind')=='narration' for row in rows))
    def test_battle_card_uses_own_force_raw_values_and_no_invented_enemy_count(self):
        shot={'battle_evidence':{'country':'ITA','battles':[{'province_id':778,'role':'attacker','own_division_ids':[1098]}],
              'own_units':[{'id':1098,'organisation':12.4848},{'id':999,'organisation':0}]}}
        lines=war.battle_card_lines(shot)
        self.assertIn('本国1师',lines[1]); self.assertIn('12.5',lines[2]); self.assertIn('原始值',lines[2])
        self.assertEqual(war.battle_card_lines({}),[])
    def test_obs_footage_is_not_labeled_reconstructed_map(self):
        row={'layout':'map_narration','map':{'label':'欧洲全局'}}
        self.assertEqual(war.map_source_label(row),'欧洲全局 · 游戏实录')
        row['map']['source_kind']='reconstructed_native_control_map'
        self.assertEqual(war.map_source_label(row),'欧洲全局 · 原生控制权数据图')
    def test_short_white_dragon_alias_keeps_reference_portrait(self):
        path=self.campaign/'trials/turn_001/public_diplomacy.json'
        rows=war.read(path);rows[2]['message']='白龙，你先说具体地点。';war.write(path,rows)
        prepared=war.prepare(self.campaign,self.shots,self.work)
        self.assertEqual(prepared['rows'][1]['role'],'claude')
        self.assertEqual(prepared['rows'][1]['mentions'],['gpt'])
    def test_wrong_map_and_private_source_rejected(self):
        result=war.prepare(self.campaign,self.shots,self.work)
        row=result['rows'][0];row['turn']=2
        script=self.root/'script.json';war.write(script,{'rows':[row]})
        with self.assertRaisesRegex(ValueError,'No matching'): war.prepare(self.campaign,self.shots,self.work,script)
        row['turn']=1;row['kind']='inner'
        war.write(script,{'rows':[row]})
        with self.assertRaisesRegex(ValueError,'audience_only'): war.prepare(self.campaign,self.shots,self.work,script)
    def test_voices_resume_without_repeat_calls(self):
        data=war.prepare(self.campaign,self.shots,self.work)
        cast=self.root/'cast.json';war.write(cast,{'roles':{r:{'voice_id':r,'hanzi_per_second':4} for r in ('gpt','claude','glm')}})
        def fake_take(key,row,speed,directory,cast):
            audio=self.root/(row['id']+'.mp3');audio.write_bytes(b'fixture')
            return dict(id=row['id'],role=row['role'],spoken_text=row['spoken_text'],selected_audio=str(audio),hanzi=30,hanzi_per_second=4,speed=1)
        with patch.object(war,'load_key',return_value='fixture'),patch.object(war,'take',side_effect=fake_take) as take:
            war.voices(self.work,cast);self.assertEqual(take.call_count,3)
            war.voices(self.work,cast);self.assertEqual(take.call_count,3)
    def test_calibrated_initial_speeds_and_labels(self):
        data=war.prepare(self.campaign,self.shots,self.work)
        calibration=self.root/'selected_sample.json'
        war.write(calibration,{'segments':[{'role':'gpt','speed':1.06,'hanzi_per_second':4.6287837261709},
                                          {'role':'claude','speed':1.2,'hanzi_per_second':5.249108993572825}]})
        cast={'roles':{r:{'voice_id':r,'hanzi_per_second':4} for r in ('gpt','claude','glm')}}
        self.assertEqual(war.initial_speeds(cast,data,calibration),{'gpt':.92,'claude':.91,'glm':1})
        data['role_speeds']={'gpt':.9};war.write(self.work/'prepared.json',data)
        self.assertEqual(war.initial_speeds(cast,data,calibration)['gpt'],.9)
        cast_path=self.root/'cast.json';war.write(cast_path,cast);seen={}
        def fake_take(key,row,speed,directory,cast):
            seen[row['role']]=speed;audio=self.root/(row['id']+'.mp3');audio.write_bytes(b'fixture')
            return dict(id=row['id'],role=row['role'],spoken_text=row['spoken_text'],selected_audio=str(audio),hanzi=30,hanzi_per_second=4,speed=speed)
        with patch.object(war,'load_key',return_value='fixture'),patch.object(war,'take',side_effect=fake_take):war.voices(self.work,cast_path,calibration)
        self.assertEqual(seen,{'gpt':.9,'claude':.91,'glm':1})
        self.assertEqual(war.role_label(data['rows'][0]),'白龙酱｜德国 · GPT')
        self.assertEqual(war.role_label(data['rows'][1]),'克莱德｜意大利 · Claude')
        self.assertEqual(war.role_label(data['rows'][2]),'智谱娘｜桌边主持')
        self.assertEqual(war.role_label({**data['rows'][2],'kind':'narration'}),'智谱娘｜战场解说')
        self.assertEqual(war.role_label({**data['rows'][0],'kind':'inner'}),'白龙酱｜内心独白·观众专属')
    def test_map_narration_preserves_roi_and_pause(self):
        image=self.root/'control.png'
        # Same dimensions/map ROI as the delivered before/after control maps.
        from PIL import ImageDraw
        source=Image.new('RGB',(1600,990),'#123444');draw=ImageDraw.Draw(source)
        draw.rectangle((52,247,1546,788),fill='#5fb581');source.save(image)
        row={'id':'MAP-NARRATION','role':'glm','turn':12,'kind':'narration','layout':'map_narration',
             'map':{'image':str(image),'date':'1939.11.15.14','label':'利比亚前后对照'}}
        original=np.asarray(war.map_plate(str(image)).convert('RGB'))
        with patch.object(war.edit,'portrait',side_effect=AssertionError('No portrait in map narration')):
            spoken=war.frame_image(row,'控制权变化以原生快照为准。',True)
            idle=war.frame_image(row,'',False)
            layer=war.frame_image(row,'控制权变化以原生快照为准。',True,layer=True)
        np.testing.assert_array_equal(np.asarray(spoken)[162:580],original[162:580])
        np.testing.assert_array_equal(np.asarray(idle)[100:680],original[100:680])
        self.assertTrue(np.all(np.asarray(layer)[:80,:,3]==0))
        self.assertGreater(np.asarray(layer)[650,:,3].max(),0)
        np.testing.assert_array_equal(np.asarray(spoken)[:80],original[:80])
        np.testing.assert_array_equal(np.asarray(idle)[:80],original[:80])
    def test_inner_evidence_and_participating_cast(self):
        data=war.prepare(self.campaign,self.shots,self.work);row=data['rows'][0].copy()
        row.update(kind='inner',audience_only=True,source_ids=['intent'])
        script=self.root/'script.json'
        spec={'rows':[row],'audience_evidence':[{'id':'intent','file':'turns/turn_001/result.json','pointer':'/requests/GER/reason'}]}
        war.write(script,spec);result=war.prepare(self.campaign,self.shots,self.work,script)
        self.assertTrue(result['rows'][0]['audience_only'])
        row['role']='qwen';war.write(script,spec)
        with self.assertRaisesRegex(ValueError,'not participating'):war.prepare(self.campaign,self.shots,self.work,script)
    def test_dynamic_map_range_hold_and_no_tts(self):
        video=self.root/'real_source_fixture.mp4'
        war.edit.ff(['-f','lavfi','-i','testsrc2=size=320x180:rate=25:duration=3','-c:v','libx264','-pix_fmt','yuv420p',video])
        bounded=war.video_map({'video_path':str(video),'start_seconds':.4,'utc_start':'2026-11-12T00:00:00+00:00','utc_end':'2026-11-12T00:00:00.600000+00:00'},self.root)
        self.assertEqual(bounded['duration'],.6)
        script=self.root/'map_script.json'
        row={'id':'MAP01','turn':1,'kind':'battlefield','map_index':0,'seconds':3,
             'map':{'video_path':str(video),'start_seconds':.4,'duration':1.2}}
        war.write(script,{'rows':[row]})
        data=war.prepare(self.campaign,self.shots,self.work,script)
        self.assertEqual(data['estimated_seconds'],4.6)
        with patch.object(war,'load_key',side_effect=AssertionError('No TTS for maps')):
            self.assertEqual(war.voices(self.work,self.root/'unused_cast.json'),{'segments':[]})
        out=self.root/'dynamic/episode.mp4';result=war.render(self.work,out)
        self.assertEqual(result['frames'],115)
        self.assertEqual(result['rows'][0]['map_motion'],'real_source_then_last_frame_hold')
        self.assertEqual(result['cues'],[])
        pictures=[]
        for i,seconds in enumerate((.2,.8,1.7,2.5)):
            frame=self.root/f'dynamic{i}.png'
            war.edit.ff(['-ss',seconds,'-i',out,'-frames:v',1,frame])
            pictures.append(np.asarray(Image.open(frame)).astype(float)[100:680,200:1000])
        self.assertGreater(np.abs(pictures[0]-pictures[1]).mean(),3)
        self.assertLess(np.abs(pictures[2]-pictures[3]).mean(),1)
        destination=war.ROOT/'runs/war_episode_offline_test';destination.mkdir(exist_ok=True)
        shutil.copy2(out,destination/'dynamic_fixture.mp4')
        shutil.copy2(self.root/'dynamic1.png',destination/'dynamic_encoded.png')
        del row['map']['start_seconds'];war.write(script,{'rows':[row]})
        with self.assertRaisesRegex(ValueError,'explicit start_seconds'):
            war.prepare(self.campaign,self.shots,self.work,script)
    def test_offline_render(self):
        data=war.prepare(self.campaign,self.shots,self.work)
        # Generated tone fixture, never represented as a real player's recording.
        segments=[]
        for row in data['rows']:
            audio=self.root/(row['id']+'.wav');samples=(np.sin(np.arange(48000)*2*np.pi*220/48000)*700).astype('<i2')
            with wave.open(str(audio),'wb') as wav:
                wav.setparams((1,2,48000,0,'NONE','not compressed'));wav.writeframes(samples.tobytes())
            subtitle=audio.with_suffix('.subtitles.json')
            war.write(subtitle,[{'timestamped_words':[{'word':ch,'word_begin':i,'word_end':i+1,'time_begin':i*1000/len(row['spoken_text']),'time_end':(i+1)*1000/len(row['spoken_text'])} for i,ch in enumerate(row['spoken_text'])]}])
            segments.append({'id':row['id'],'spoken_text':row['spoken_text'],'selected_audio':str(audio),'native_subtitles':str(subtitle)})
        war.write(self.work/'selected_audio_validation.json',{'segments':segments})
        out=self.root/'delivery/episode.mp4';result=war.render(self.work,out)
        self.assertEqual(result['frames'],175)
        self.assertTrue(out.with_suffix('.srt').exists())
        self.assertEqual(war.read(out.parent/'交付.json')['decode'],'passed')
        # Keep representative actual rendered frames for human visual QA.
        destination=war.ROOT/'runs/war_episode_offline_test';destination.mkdir(exist_ok=True)
        war.frame_image(data['rows'][0],'克莱德，我们先守住战线。',False).save(destination/'mention.png')
        inner={**data['rows'][0],'kind':'inner'}
        war.frame_image(inner,'我们先守住战线。',True).save(destination/'inner.png')
        war.frame_image(data['rows'][0],'',False).save(destination/'pause.png')
        shutil.copy2(out,destination/'synthetic_fixture.mp4')
        war.edit.ff(['-ss','0.2','-i',out,'-frames:v',1,destination/'encoded.png'])

if __name__=='__main__': unittest.main()
