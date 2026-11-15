"""Offline unit/renderer checks for the no-TTS animatic entry point."""
import tempfile
from pathlib import Path
import unittest
from PIL import Image, ImageDraw
import war_animatic as anim


class AnimaticTests(unittest.TestCase):
    def test_exact_text_and_order(self):
        text='还有205小时。\n先别急，等他们答复！'+ '地图上的部队还没有抵达。'*12
        parts=anim.caption_parts(text)
        self.assertEqual(''.join(p['text'] for p in parts),text)
        self.assertTrue(all(len(p['display'].splitlines())<=2 for p in parts))
        plan={'rows':[{'id':'A','role':'glm','layout':'intro','selected_text':text},
                      {'id':'B','role':'gpt','layout':'confession','selected_text':'好。'}]}
        result=anim.prepare(plan,Path.cwd())
        self.assertEqual([r['id'] for r in result['rows']],['A','B'])
        self.assertEqual(result['rows'][0]['selected_text'],text)
        self.assertGreaterEqual(result['rows'][1]['frames']/25,2.8)
        self.assertEqual(result['timing_mode'],'estimated_no_tts')
        self.assertEqual(result['tts_calls'],0)
        self.assertEqual(result['rows'][0]['end_frame'],result['rows'][1]['start_frame'])

    def test_semantic_short_cues(self):
        text=('地图上的部队还没有抵达，我们先等他们给出明确答复。'
              '北边的防线需要继续保持，南边的主力也不能随意撤退。')*4
        parts=anim.caption_parts(text)
        self.assertEqual(''.join(p['text'] for p in parts),text)
        self.assertTrue(all(18<=len(p['text'])<=42 for p in parts))
        self.assertTrue(all(p['text'][-1] in '，。' for p in parts))
        self.assertGreater(len(parts),6)
        for part in parts:
            display=part['display'].split('\n')
            self.assertLessEqual(len(display),2)
            self.assertTrue(all(anim.font(31).getlength(line)<=1190 for line in display))

    def test_english_words_and_newlines(self):
        text=('请核对 Operation Barbarossa 的进军路线，随后再讨论 Army Group North 的任务。\n'
              '地图上的部队还没有抵达，先等他们给出答复。')*3
        parts=anim.caption_parts(text)
        self.assertEqual(''.join(p['text'] for p in parts),text)
        self.assertTrue(all(len(p['display'].split('\n'))<=2 for p in parts))
        cursor=0
        for part in parts[:-1]:
            cursor+=len(part['text'])
            self.assertFalse(text[cursor-1].isascii() and text[cursor-1].isalnum()
                             and text[cursor].isascii() and text[cursor].isalnum())
        token='Supercalifragilisticexpialidocious'*3
        parts=anim.caption_parts(token)
        self.assertEqual(''.join(p['text'] for p in parts),token)
        self.assertTrue(all(len(p['display'].split('\n'))<=2 for p in parts))

    def test_invalid_override_and_ids(self):
        row={'id':'A','role':'glm','layout':'intro','selected_text':'这里有很长的一句话。','seconds':.1}
        with self.assertRaisesRegex(ValueError,'shorter'): anim.prepare({'rows':[row]},Path.cwd())
        row.pop('seconds')
        with self.assertRaisesRegex(ValueError,'duplicate'):anim.prepare({'rows':[row,row]},Path.cwd())

    def test_map_not_cropped_or_covered(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'map.png';im=Image.new('RGB',(1280,720),'#507080');d=ImageDraw.Draw(im)
            d.rectangle((0,0,1279,25),fill='red');d.rectangle((0,694,1279,719),fill='lime');im.save(path)
            row={'id':'M','role':'gpt','selected_text':'地图还在。','map':{'image':str(path),'date':'1939.8.23.12','label':'本局实录'}}
            data=anim.prepare({'rows':[row]},Path(folder));frame=anim.frame_image(data['rows'][0],'地图还在。',data['assets'])
            self.assertEqual(frame.getpixel((1045,4))[:3],(255,0,0))
            self.assertEqual(frame.getpixel((1045,588))[:3],(0,255,0))
            self.assertEqual(frame.getpixel((30,670))[:3],(16,25,35))


if __name__=='__main__':unittest.main()
