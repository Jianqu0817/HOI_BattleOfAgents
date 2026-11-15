"""Offline expressive TTS, timestamp alignment, table layout and render resume tests."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import wave

import numpy as np
from PIL import Image, ImageEnhance
import war_episode as war
from war_expressive import canonical, strip_tags, validate_text, expressive_bounds, voice_settings, native_source_words


class ExpressiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='iron-expressive-')
        self.root=Path(self.tmp.name);self.work=self.root/'edit';self.campaign=self.root/'campaign'
        self.cast={'roles':{r:{'voice_id':r,'hanzi_per_second':4} for r in ('gpt','glm','claude')}}
        war.write(self.root/'cast.json',self.cast)
        war.write(self.campaign/'manifest.json',{'config':{'production':{'assignments':{'GER':'gpt','ITA':'claude'}}}})
        trial=self.campaign/'trials/turn_001'
        war.write(trial/'public_diplomacy.json',[{'id':'x','visibility':'public','country':'GER','round':1,'message':'还有205小时。继续准备。'}])
        war.write(trial/'show_profiles.json',{'public_opening':'正式开桌。','private_data':'do not copy'})
        war.write(trial/'public_deals.json',{'proposals':[]})
        Image.new('RGB',(1280,720),'#507080').save(self.root/'map.png')
        self.shots=self.root/'shots.jsonl'
        self.shots.write_text(json.dumps({'turn':1,'date':'1939.8.23.12','image':'map.png'})+'\n','utf8')
        self.row=dict(id='TEST01',role='gpt',turn=1,round=1,kind='public',source_ids=['T001-public-000'],
                      selected_text='还有205小时。继续准备。',spoken_text='(emm) 还有二百零五小时。<#0.5#> (breath)继续准备。',
                      subtitle_mode='expressive',layout='table_three',gap=.4,
                      voice_setting={'emotion':'whisper','speed':.95,'pitch':1,'vol':1.2},
                      direction={'title':'同盟的价码','badge':'同轮并行选编','stamp':'拒绝','countdown_hours':205,
                                 'proposal':{'id':'GER-3-1','service':'一支战斗机联队','exchange':'对等支援','window':'9月1日—9月3日','status':'待核实 → 拒绝'}})

    def tearDown(self):self.tmp.cleanup()

    def prepare(self):
        war.write(self.root/'script.json',{'rows':[self.row]})
        return war.prepare(self.campaign,self.shots,self.work,self.root/'script.json')

    def test_prepare_checks_text_before_paid_calls_and_indexes_public_evidence(self):
        prepared=self.prepare()
        self.assertEqual(prepared['rows'][0]['spoken_text'],self.row['spoken_text'])
        index=war.read(self.work/'source_index.json')
        self.assertEqual(index['T001-evidence-opening']['pointer'],'/public_opening')
        self.assertEqual(index['T001-evidence-deals']['pointer'],'')
        self.assertNotIn('private_data',json.dumps(index))
        self.row['selected_text']='还剩206小时。继续准备。'
        with self.assertRaisesRegex(ValueError,'TEST01.*coverage failed'):self.prepare()

    def test_legacy_offset_contract_not_weakened(self):
        del self.row['subtitle_mode']
        with self.assertRaisesRegex(ValueError,'retain character offsets'):self.prepare()

    def test_numerals_tags_and_timestamp_coverage(self):
        display='1939年8月14日，还有205小时。继续。'
        spoken='一九三九年八月十四日，(chuckle) 还有二百零五小时。<#0.5#> (breath)继续。'
        validate_text(display,spoken)
        self.assertEqual(canonical('1939年205小时')[0],canonical('一九三九年二百零五小时')[0])
        self.assertEqual(strip_tags('(emm) 你好<#0.5#>！(chuckle)'),'你好！')
        native=strip_tags(spoken)
        words=[dict(word=ch,time_begin=i*100,time_end=(i+1)*100) for i,ch in enumerate(native)]
        continued=native.index('继')*100
        bounds=expressive_bounds([display[:-3],display[-3:]],spoken,[{'timestamped_words':words}],100)
        self.assertEqual(bounds,[0,round(continued*25/1000),100])
        words=[w for w in words if w['word']!='继']
        with self.assertRaisesRegex(ValueError,'coverage failed'):
            expressive_bounds([display],spoken,[{'timestamped_words':words}],100)
        with self.assertRaisesRegex(ValueError,'Unsupported expressive'):
            validate_text('你好','(pretend-gesture)你好')

    def test_voice_overrides_validation_and_full_request_cache(self):
        self.prepare();seen=[]
        def take(key,row,speed,directory,cast):
            body=war.tts_request(row,speed,cast);seen.append(body)
            path=self.root/'test.mp3';path.write_bytes(b'offline fake audio')
            return dict(id=row['id'],role=row['role'],spoken_text=row['spoken_text'],selected_audio=str(path),
                        request=body,speed=body['voice_setting']['speed'],hanzi=40,hanzi_per_second=10)
        with patch.object(war,'load_key',return_value='OFFLINE'),patch.object(war,'take',side_effect=take):
            war.voices(self.work,self.root/'cast.json')
        self.assertEqual(len(seen),1) # Explicit speed must not trigger a second paid take.
        self.assertEqual(seen[0]['voice_setting'],dict(voice_id='gpt',speed=.95,pitch=1,vol=1.2,emotion='calm'))
        with patch.object(war,'load_key',side_effect=AssertionError('Cached audio needs no key')):
            war.voices(self.work,self.root/'cast.json')
            data=war.read(self.work/'prepared.json');data['rows'][0]['voice_setting']['pitch']=2;war.write(self.work/'prepared.json',data)
            with self.assertRaisesRegex(RuntimeError,'changed/incomplete paid request'):
                war.voices(self.work,self.root/'cast.json')
        self.assertEqual(voice_settings({'emotion':'fluent'}),{})
        for raw in [{'speed':float('nan')},{'speed':True},{'pitch':1.5},{'vol':11},{'voice_id':'override'}]:
            with self.assertRaises(ValueError):voice_settings(raw)

    def test_native_phonetic_slices_merge_only_same_segment_source_span(self):
        text='GER-3-1，GER-3-1。继续。'
        words=[];time=0
        for offset,word in [(0,'GER-3-1'),(7,'，'),(8,'GER-3-1'),(15,'。'),(16,'继'),(17,'续'),(18,'。')]:
            for pronunciation in (('G','ER','三','一') if word=='GER-3-1' else (word,)):
                words.append(dict(word=word,word_begin=offset+101,word_end=offset+101+len(word),
                                  pronounce_word=pronunciation,time_begin=time,time_end=time+100))
                time+=100
        # text_begin can precede first word offset by a trimmed leading space.
        subtitle=[dict(text=text,text_begin=100,timestamped_words=words)]
        merged=native_source_words(subtitle)
        self.assertEqual([w['word'] for w in merged],['GER-3-1','，','GER-3-1','。','继','续','。'])
        self.assertEqual((merged[0]['time_begin'],merged[0]['time_end']),(0,400))
        self.assertEqual((merged[2]['time_begin'],merged[2]['time_end']),(500,900))
        self.assertEqual(expressive_bounds([text[:16],text[16:]],text,subtitle,50),[0,25,50])
        self.assertEqual(len(native_source_words(subtitle+subtitle)),14) # Never merge across segments.
        bad=json.loads(json.dumps(subtitle));bad[0]['timestamped_words'][1]['word_end']+=1
        with self.assertRaisesRegex(ValueError,'offset/source text mismatch'):native_source_words(bad)
        self.assertEqual(words[0]['time_end'],100) # Retained provider receipt not mutated.

    def test_transition_override_and_map_hud_metadata(self):
        self.row['transition_title']='实录暂停 · 棋局未完'
        row=self.prepare()['rows'][0]
        self.assertEqual(war.transition_title(row),'实录暂停 · 棋局未完')
        self.assertEqual(war.transition_title({'turn':4}),'第 4 回合结束')
        for title in ('',' ', '不应换行\n暂停','字'*21,123):
            self.row['transition_title']=title
            with self.assertRaisesRegex(ValueError,'transition_title'):self.prepare()
        row.update(role='glm',kind='narration',layout='map_narration')
        actual=np.asarray(war.frame_image(row,'',False,transition=True))
        dimmed=np.asarray(ImageEnhance.Brightness(war.map_plate(row['map']['image'])).enhance(.65).convert('RGB'))
        np.testing.assert_array_equal(actual[:80],dimmed[:80])
        self.assertTrue(np.any(actual[682:]!=dimmed[682:]))
        normal=war.frame_image({k:v for k,v in row.items() if k!='transition_title'},'',False,transition=True)
        self.assertFalse(np.array_equal(actual[250:370],np.asarray(normal)[250:370]))

    def test_real_table_png_and_clip_resume(self):
        data=self.prepare();row=data['rows'][0]
        audio=self.root/'tone.wav'
        samples=(np.sin(np.arange(96000)*2*np.pi*220/48000)*700).astype('<i2')
        with wave.open(str(audio),'wb') as wav:
            wav.setparams((1,2,48000,0,'NONE','not compressed'));wav.writeframes(samples.tobytes())
        native='还有二百零五小时。继续准备。'
        subtitle=self.root/'native.json'
        war.write(subtitle,[{'timestamped_words':[dict(word=ch,time_begin=i*110,time_end=(i+1)*110) for i,ch in enumerate(native)]}])
        war.write(self.work/'selected_audio_validation.json',{'segments':[dict(id=row['id'],spoken_text=row['spoken_text'],selected_audio=str(audio),native_subtitles=str(subtitle),duration_seconds=2)]})
        destination=war.ROOT/'runs/war_episode_expressive_offline_test';destination.mkdir(parents=True,exist_ok=True)
        for name,caption,talk in [('table_three','还有205小时。继续准备。',True),('table_pause','',False)]:
            frame=war.frame_image(row,caption,talk)
            frame.save(destination/(name+'.png'))
            # Full-width opaque foreground, no exposed half-body bottom edge.
            pixels=np.asarray(frame)
            self.assertTrue(np.all(pixels[544]==pixels[544,0]))
        output=self.root/'output/fixture.mp4'
        real_ff=war.edit.ff
        with patch.object(war.edit,'ff',wraps=real_ff) as ff:
            result=war.render(self.work,output)
            self.assertEqual(result['frames'],100)
            self.assertTrue(any('libx264' in args[0] for args,_ in ff.call_args_list))
        with patch.object(war.edit,'ff',wraps=real_ff) as ff:
            war.render(self.work,output)
            self.assertFalse(any('libx264' in args[0] for args,_ in ff.call_args_list))
        data['rows'][0]['direction']['badge']='新台账';war.write(self.work/'prepared.json',data)
        with patch.object(war.edit,'ff',wraps=real_ff) as ff:
            war.render(self.work,output)
            self.assertEqual(sum('libx264' in args[0] for args,_ in ff.call_args_list),1)
        data['rows'][0]['transition_title']='实录暂停 · 棋局未完';war.write(self.work/'prepared.json',data)
        with patch.object(war.edit,'ff',wraps=real_ff) as ff:
            war.render(self.work,output)
            self.assertEqual(sum('libx264' in args[0] for args,_ in ff.call_args_list),1)
            speech_cache=war.read(self.work/'layers/TEST01/render_candidate.json')
            transition_cache=war.read(self.work/'layers/TEST01-transition/render_candidate.json')
            self.assertNotIn('transition_title',speech_cache['row'])
            self.assertEqual(transition_cache['row']['transition_title'],'实录暂停 · 棋局未完')
        real_ff(['-ss','0.2','-i',output,'-frames:v',1,destination/'table_encoded.png'])


if __name__=='__main__':unittest.main()
