"""Offline silent animatic. No model, TTS, game, OBS or network dependencies.

python tools/war_animatic.py --plan PLAN.json --work WORK --out FILM.mp4 --preview-frames
All subtitle times are estimates, never native voice timestamps. Asset paths
are relative to the plan file; plan.assets accepts background, font, portraits.
Each row preserves its ID/text, map provenance and estimated cue boundaries.
"""
from __future__ import annotations
import argparse
from functools import lru_cache
import json
import math
import os
from pathlib import Path
import re
import subprocess
from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageEnhance

ROOT = Path(__file__).resolve().parents[1]
FF = os.environ.get('FFMPEG', 'D:/Shotcut/ffmpeg.exe')
FP = os.environ.get('FFPROBE', 'D:/Shotcut/ffprobe.exe')
FPS = 25
VERSION = 1
NAMES = {'glm':'智谱娘','gpt':'白龙酱','claude':'克莱德','narr':'旁白'}
PORTRAITS = {'glm':'glm/book_explain/neutral.png','gpt':'gpt/cloud_present/skeptical.png',
             'claude':'claude/book_hold/questioning.png'}
PUNCT = '，、；：。！？!?…,. ;:\n\r\t'


def read(path):
    return json.loads(Path(path).read_text('utf-8-sig'))


def write(path, value):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2)+'\n', 'utf8')


def ff(args):
    subprocess.run([FF,'-hide_banner','-nostdin','-v','error','-y',*map(str,args)],check=True)


def probe(path):
    return json.loads(subprocess.check_output([FP,'-v','error','-show_streams','-show_format','-of','json',str(path)]))


def resolve(value, base):
    path=Path(value)
    return path.resolve() if path.is_absolute() else (base/path).resolve()


@lru_cache(32)
def font(size, path=None):
    return ImageFont.truetype(path or 'C:/Windows/Fonts/msyhbd.ttc', size)


def caption_parts(text, font_path=None):
    """Prefer 18–42-character semantic beats; preserve the exact source text."""
    face=font(31,font_path)
    token=re.compile(r'[A-Za-z0-9_./+\-]')

    def safe_boundary(value, position):
        return not (0<position<len(value) and token.fullmatch(value[position-1])
                    and token.fullmatch(value[position]))

    def display_lines(raw):
        # Keep explicit source line breaks, but prefer spaces over splitting words.
        result=[]
        for paragraph in raw.split('\n'):
            while paragraph and face.getlength(paragraph)>1190:
                end=1
                while end<len(paragraph) and face.getlength(paragraph[:end+1])<=1190:
                    end+=1
                safe=[n for n in range(1,end+1) if safe_boundary(paragraph,n)]
                cut=safe[-1] if safe else end
                result.append(paragraph[:cut]);paragraph=paragraph[cut:]
            result.append(paragraph)
        # A cue-ending original newline remains in text, not an empty display row.
        if result and result[-1]=='' and raw.endswith('\n'): result.pop()
        return result or ['']

    result=[]; rest=text
    while rest:
        limit=min(42,len(rest))
        candidates=[]
        for end in range(1,limit+1):
            if not safe_boundary(rest,end): continue
            raw=rest[:end]; wrapped=display_lines(raw)
            if len(wrapped)>2: continue
            if end<18 and end!=len(rest): continue
            # Closing quotes belong to the punctuation they close.
            if end<len(rest) and rest[end] in '”’」』）》】)]': continue
            last=raw.rstrip('”’」』）》】)]')[-1:]
            semantic=20 if last in '。！？!?…\n' else 12 if last in '，、；：,;:' else 3 if last.isspace() else 0
            score=semantic-abs(end-30)*.55
            if end==len(rest): score+=15
            elif len(rest)-end<10: score-=20
            candidates.append((score,end,wrapped))
        if candidates:
            _,end,wrapped=max(candidates,key=lambda x:(x[0],x[1]))
        else:
            # An indivisible long English token may exceed 42 characters. Split
            # it only if necessary to meet the physical two-line screen limit.
            end=limit
            while end<len(rest) and not safe_boundary(rest,end): end+=1
            while len(display_lines(rest[:end]))>2 and end>1: end-=1
            wrapped=display_lines(rest[:end])
        result.append({'text':rest[:end],'display':'\n'.join(wrapped)})
        rest=rest[end:]
    return result


def estimate_seconds(text, cps=4):
    body=sum(not ch.isspace() and ch not in PUNCT for ch in text)
    punctuation=sum(.22 if ch in '，、；：,;:' else .45 if ch in '。！？!?…\n' else 0 for ch in text)
    return max(1.6, body/cps+punctuation)


def prepare(plan, base):
    if plan.get('fps',25)!=25: raise ValueError('Animatic contract requires 25 fps')
    cps=float(plan.get('cps',4))
    if cps<=0: raise ValueError('cps must be positive')
    assets=dict(plan.get('assets',{})); assets['background']=str(resolve(assets.get('background',ROOT/'assets/stage/academy/backdrops/map_focus.png'),base))
    assets['portraits']={r:str(resolve(p,base)) for r,p in assets.get('portraits',{}).items()}
    if assets.get('font'): assets['font']=str(resolve(assets['font'],base))
    rows=[]; seen=set(); cursor=0; prev=None
    for item in plan['rows']:
        row=dict(item); ident=row['id']; text=row['selected_text']
        if not re.fullmatch(r'[A-Za-z0-9_-]+',ident) or ident in seen: raise ValueError(f'Invalid or duplicate ID: {ident}')
        seen.add(ident)
        if not isinstance(text,str) or not text: raise ValueError(f'{ident}: empty selected_text')
        role=row.get('role','narr')
        if role not in NAMES: raise ValueError(f'{ident}: unsupported role {role}')
        layout=row.get('layout','intro' if row.get('kind')=='intro' else 'confession' if row.get('kind')=='confession' else 'map')
        if layout not in ('intro','confession','title','map'): raise ValueError(f'Unknown layout {layout}')
        row.update(role=role,layout=layout)
        if layout=='map':
            shot=dict(row.get('map',{}))
            if not shot.get('image') and not shot.get('video_path'): raise ValueError(f'{ident}: map source required')
            for key in ('image','video_path'):
                if shot.get(key):
                    shot[key]=str(resolve(shot[key],base))
                    if not Path(shot[key]).is_file(): raise ValueError(f'Missing {key}: {shot[key]}')
            if shot.get('video_path'):
                if 'start_seconds' not in shot: raise ValueError('Explicit video start_seconds required')
                length=float(probe(shot['video_path'])['format']['duration']); start=float(shot['start_seconds'])
                duration=float(shot.get('duration',length-start))
                if start<0 or duration<=0 or start+duration>length+.04: raise ValueError('Video source range exceeds recording')
                shot.update(start_seconds=start,duration=min(duration,length-start))
            row['map']=shot
        parts=caption_parts(text,assets.get('font'))
        durations=[math.ceil(estimate_seconds(p['text'],cps)*FPS) for p in parts]
        gap=math.ceil((1.2 if len(text)<=10 or text.rstrip().endswith(('？','?','！','!')) else .8)*FPS)
        if prev is not None and prev!=role: gap+=5
        natural=sum(durations)+gap
        if row.get('seconds') is not None:
            wanted=math.ceil(float(row['seconds'])*FPS)
            if wanted<natural: raise ValueError(f'{ident}: seconds shorter than readable estimate ({natural/FPS:.2f}s)')
            gap+=wanted-natural
        local=0; cues=[]
        for part,n in zip(parts,durations):
            cues.append({**part,'start_frame':cursor+local,'end_frame':cursor+local+n,'local_start_frame':local,'frames':n})
            local+=n
        frames=local+gap
        row.update(cues=cues,frames=frames,start_frame=cursor,end_frame=cursor+frames,gap_frames=gap,timing_mode='estimated_no_tts')
        rows.append(row); cursor+=frames; prev=role
    if not rows: raise ValueError('No rows')
    return {'title':plan.get('title','无配音节奏版'),'source_script':plan.get('source_script'), 'fps':FPS,'cps':cps,'assets':assets,'rows':rows,'frames':cursor,'duration':cursor/FPS,'timing_mode':'estimated_no_tts','tts_calls':0}


def portrait_path(role,assets):
    return Path(assets['portraits'].get(role, ROOT/'assets/characters/poses'/PORTRAITS[role]))


def sprite(role,height,assets):
    im=Image.open(portrait_path(role,assets)).convert('RGBA')
    im=im.crop((0,0,im.width,min(1080,im.height)))
    box=im.getchannel('A').point(lambda a:255 if a>25 else 0).getbbox()
    if box: im=im.crop(box)
    return im.resize((round(im.width*height/im.height),height),Image.Resampling.LANCZOS)


def lines(draw,text,xy,size,width,color,assets,spacing=8,max_lines=None):
    f=font(size,assets.get('font')); result=[]; line=''
    for ch in text:
        if ch=='\n' or (line and f.getlength(line+ch)>width):
            result.append(line);line='' if ch=='\n' else ch
        else: line+=ch
    if line: result.append(line)
    if max_lines and len(result)>max_lines: raise ValueError(f'Text exceeds {max_lines} lines: {text}')
    for i,line in enumerate(result): draw.text((xy[0],xy[1]+i*(size+spacing)),line,font=f,fill=color)


def frame_image(row,caption,assets,transparent_map=False):
    layout=row['layout']; white='#f3f0e7'; gold='#e5c681'
    im=Image.new('RGBA',(1280,720),'#111b25')
    if layout=='map':
        if transparent_map: im.paste((0,0,0,0),(0,0,1056,594))
        else:
            shot=row['map']; plate=Image.open(shot['image']).convert('RGBA')
            plate=ImageOps.contain(plate,(1056,594),Image.Resampling.LANCZOS)
            im.alpha_composite(plate,((1056-plate.width)//2,(594-plate.height)//2))
        d=ImageDraw.Draw(im)
        d.rectangle((1056,0,1279,614),fill='#172633')
        if row['role']!='narr':
            art=sprite(row['role'],360,assets); sidebar=Image.new('RGBA',(224,615)); sidebar.alpha_composite(art,(112-art.width//2,259)); im.alpha_composite(sidebar,(1056,0))
        # Full-width opaque foreground covers every half-body sprite cut.
        d=ImageDraw.Draw(im);d.rectangle((1056,584,1279,614),fill='#172633')
        lines(d,NAMES[row['role']],(1074,24),25,188,gold,assets)
        label=row.get('badge') or ('史实叙述' if row.get('kind')=='history' else '本局实录')
        lines(d,label,(1074,105),20,186,white,assets)
        lines(d,row.get('topic') or row.get('section',''),(1074,153),20,186,'#adc0cc',assets)
        shot=row['map']; info=' · '.join(str(x) for x in (shot.get('date'),shot.get('label')) if x)
        lines(d,info,(16,594),15,1016,'#b3c5ce',assets,max_lines=1)
    else:
        bg=Image.open(assets['background']).convert('RGBA').resize((1280,720),Image.Resampling.LANCZOS)
        im=ImageEnhance.Brightness(bg).enhance(.45 if layout=='confession' else .68)
        if layout!='title' and row['role']!='narr':
            art=sprite(row['role'],490,assets); im.alpha_composite(art,(640-art.width//2,145))
        d=ImageDraw.Draw(im);d.rectangle((0,594,1279,719),fill='#111b25')
        lines(d,row.get('section','') or ('内心独白' if layout=='confession' else '钢铁雄心 IV · 无配音节奏版'),(30,26),25,1200,gold,assets)
        if layout=='title': lines(d,row.get('topic') or row.get('section',''),(85,260),49,1100,white,assets)
    d=ImageDraw.Draw(im);d.rectangle((0,615,1279,719),fill='#101923');d.line((0,615,1279,615),fill='#8d7c53',width=2)
    if caption: lines(d,caption,(35,625),31,1210,white,assets,spacing=10,max_lines=2)
    # Estimate marker is outside the game image and never masks its native HUD.
    d.text((1258,594),'静音估时',font=font(14,assets.get('font')),fill='#a7bac7',anchor='rt')
    return im


def file_state(path):
    path=Path(path); stat=path.stat()
    return {'path':str(path.resolve()),'size':stat.st_size,'mtime_ns':stat.st_mtime_ns}


def candidate(row,assets):
    paths=[Path(__file__),Path(assets['background']),Path(assets.get('font') or 'C:/Windows/Fonts/msyhbd.ttc')]
    if row['layout']!='title' and row['role']!='narr': paths.append(portrait_path(row['role'],assets))
    paths.extend(Path(row['map'][key]) for key in ('image','video_path') if row.get('map',{}).get(key))
    local={k:v for k,v in row.items() if k not in ('start_frame','end_frame','cues')}
    local['cues']=[{k:v for k,v in c.items() if k not in ('start_frame','end_frame')} for c in row['cues']]
    return {'version':VERSION,'row':local,'assets':assets,'files':[file_state(p) for p in paths]}


def concat_quote(path):
    return "file '"+str(Path(path).resolve()).replace('\\','/').replace("'","'\\''")+"'"


def render_clip(row,assets,work):
    folder=work/'clips'/row['id']; folder.mkdir(parents=True,exist_ok=True)
    clip=folder/'clip.mp4'; receipt=folder/'cache.json'; expected=candidate(row,assets)
    if clip.is_file() and receipt.is_file():
        cached=read(receipt)
        if cached.get('candidate')==expected and cached.get('clip_state')==file_state(clip): return clip,True
    moving=row['layout']=='map' and row['map'].get('video_path')
    entries=[]
    for i,cue in enumerate(row['cues']):
        path=folder/f'{i:03}.png'; frame_image(row,cue['display'],assets,bool(moving)).save(path)
        entries.extend([concat_quote(path),f"duration {cue['frames']/FPS:.8f}"])
    gap=folder/'gap.png'; frame_image(row,'',assets,bool(moving)).save(gap)
    entries.extend([concat_quote(gap),f"duration {row['gap_frames']/FPS:.8f}",concat_quote(gap)])
    listing=folder/'frames.txt'; listing.write_text('\n'.join(entries)+'\n','utf8')
    args=[]
    if moving:
        shot=row['map']; args+=['-ss',shot['start_seconds'],'-t',shot['duration'],'-i',shot['video_path']]
    args+=['-f','concat','-safe','0','-i',listing]
    if moving:
        filt=f'[0:v]setpts=PTS-STARTPTS,scale=1056:594:force_original_aspect_ratio=decrease,pad=1056:594:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=25,tpad=stop_mode=clone:stop_duration={row["frames"]/FPS}[map];[map]pad=1280:720:0:0[base];[1:v]fps=25,format=rgba[plate];[base][plate]overlay=0:0:shortest=1,format=yuv420p[v]'
        args+=['-filter_complex',filt,'-map','[v]']
    else: args+=['-vf','fps=25,format=yuv420p']
    args+=['-an','-frames:v',row['frames'],'-r',25,'-c:v','libx264','-threads',4,'-preset','veryfast','-crf',21,'-pix_fmt','yuv420p',clip]
    ff(args)
    info=probe(clip); video=next(s for s in info['streams'] if s['codec_type']=='video')
    if int(video.get('nb_frames',0))!=row['frames']: raise ValueError(f"Clip frame mismatch: {row['id']}")
    write(receipt,{'candidate':expected,'clip_state':file_state(clip),'frames':row['frames'],'tts_calls':0})
    return clip,False


def srt_time(seconds):
    ms=round(seconds*1000);s,ms=divmod(ms,1000);m,s=divmod(s,60);h,m=divmod(m,60)
    return f'{h:02}:{m:02}:{s:02},{ms:03}'


def render(plan_path,work,out,preview_frames=False):
    plan_path=Path(plan_path).resolve();work=Path(work).resolve();out=Path(out).resolve()
    timeline=prepare(read(plan_path),plan_path.parent);work.mkdir(parents=True,exist_ok=True);out.parent.mkdir(parents=True,exist_ok=True)
    write(work/'prepared.json',timeline)
    clips=[]; reused=0
    for row in timeline['rows']:
        clip,hit=render_clip(row,timeline['assets'],work);clips.append(clip);reused+=hit
        print(f"{row['id']}: {row['frames']/FPS:.2f}s {'cached' if hit else 'rendered'}",flush=True)
    listing=work/'clips.txt';listing.write_text('\n'.join(concat_quote(p) for p in clips)+'\n','utf8')
    ff(['-f','concat','-safe','0','-i',listing,'-f','lavfi','-i','anullsrc=r=48000:cl=stereo','-map','0:v:0','-map','1:a:0','-c:v','copy','-c:a','aac','-b:a','96k','-t',timeline['duration'],'-movflags','+faststart',out])
    cues=[c for r in timeline['rows'] for c in r['cues']]
    out.with_suffix('.srt').write_text('\n\n'.join(f"{i}\n{srt_time(c['start_frame']/FPS)} --> {srt_time(c['end_frame']/FPS)}\n{c['display']}" for i,c in enumerate(cues,1))+'\n','utf-8-sig')
    write(out.with_suffix('.timeline.json'),timeline)
    actual=probe(out);video=next(s for s in actual['streams'] if s['codec_type']=='video')
    if int(video['nb_frames'])!=timeline['frames']: raise ValueError('Final frame count differs')
    ff(['-i',out,'-f','null','-'])
    previews=[]
    if preview_frames:
        # Include each distinct layout, plus the final line and a blank pause.
        picks={};
        for r in timeline['rows']: picks.setdefault(r['layout'],r)
        for label,r in list(picks.items())+[('ending',timeline['rows'][-1])]:
            path=work/f'preview_{label}.png';ff(['-ss',(r['start_frame']+min(10,r['cues'][0]['frames']-1))/FPS,'-i',out,'-frames:v',1,path]);previews.append(str(path))
        r=timeline['rows'][0]; path=work/'preview_pause.png';ff(['-ss',(r['end_frame']-3)/FPS,'-i',out,'-frames:v',1,path]);previews.append(str(path))
    report={'output':str(out),'plan':str(plan_path),'source_script':timeline['source_script'],'timing_mode':'estimated_no_tts','tts_calls':0,'audio':'generated silence only; no voice or BGM','duration':timeline['duration'],'actual_duration':float(actual['format']['duration']),'frames':timeline['frames'],'row_count':len(timeline['rows']),'ids':[r['id'] for r in timeline['rows']],'reused_clips':reused,'full_decode':True,'previews':previews}
    write(out.with_suffix('.validation.json'),report);write(out.parent/(out.stem+'.交付.json'),report)
    print(json.dumps(report,ensure_ascii=False,indent=2));return report


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--plan',type=Path,required=True);p.add_argument('--work',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--preview-frames',action='store_true');a=p.parse_args()
    render(a.plan,a.work,a.out,a.preview_frames)


if __name__=='__main__': main()
