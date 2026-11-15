"""New-war offline postproduction: prepare -> voices -> render.

Example (prepare is free; voices incurs MiniMax usage):
 python tools/war_episode.py prepare --campaign runs/campaigns/NAME --shots runs/NAME/map_shots.jsonl --work runs/NAME/edit
 python tools/war_episode.py voices --work runs/NAME/edit --calibration runs/NAME/production_sample/selected_audio_validation.json
 python tools/war_episode.py render --work runs/NAME/edit --out exports/NAME/episode.mp4

Reviewed --script JSON uses {rows:[{id, source_ids, role, turn, kind,
selected_text, spoken_text, editor_notes, map_index?, mentions?}]}.
Opt-in subtitle_mode:'expressive' compares display/spoken lexical content
before payment and aligns display parts to actual MiniMax word text/times.
Numbers may use Chinese spellings; supported performance/pause tokens are
never displayed. The default equal-length offset contract is unchanged.
voice_setting accepts validated emotion/speed/pitch/vol overrides; fluent/auto
omit emotion, whisper uses auditioned calm. Explicit speed disables retakes.
layout:'table_three' seats GPT/GLM/Claude left/center/right using static assets.
direction accepts title(24 chars), badge(12), stamp(10), countdown_hours>=0,
proposal:{id?,service?,exchange?,window?,status?} (each <=32 chars). It never
enters TTS. narration may use table_three; map_narration remains GLM-only.
Successful per-clip JSON candidates enable resume without re-encoding clips.
Kinds: public, host, narration, inner, map/battlefield. Map-only rows use
seconds:2..4 and map_index; no role/text/source_ids/TTS are needed.
A shot (or row.map override) may specify video_path, start_seconds, duration
(seconds of real source footage). A video requires an explicit start_seconds.
Without duration, a shot UTC interval bounds the source (otherwise recording end).
Source footage is never looped/speed-altered; longer rows hold its last frame.
Inner requires audience_only:true and
explicit evidence references {id, file, pointer}; it is never sent to players.
Narration layout:'map_narration' removes portraits and uses a 100px subtitle
band below y620; pauses show the full map. Header retains date/source label.
Initial role speed: prepared.role_speeds overrides --calibration measurements,
then cast audition measurements. Calibration uses measured speed * 4 / cps.
A narration must cite source_ids from source_index.json. Non-public evidence
is indexed by path only, not exported as dialogue. All output stays offline.
"""
from __future__ import annotations
import argparse
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from datetime import datetime
import json
import math
from pathlib import Path
import re
import shutil
import statistics
import subprocess
import sys
import wave

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageOps
import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'tools/tyrol'))
import session_edit as edit
import integrate_v3_opening as opening
from minimax_audio import load_key, synthesize
from add_episode_bgm import playlist
from add_opening_bgm import mix, write_wave
from war_expressive import validate_text, expressive_bounds, voice_settings, direction_settings

FPS, SR, SPF = 25, 48000, 1920
read, write = edit.read, edit.write


def sources(campaign):
    """Only explicit public artifacts become dialogue; other artifacts are citations."""
    manifest = read(campaign/'manifest.json')
    assignments = manifest['config']['production']['assignments']
    index, rows = {}, []
    for folder in sorted((campaign/'trials').glob('turn_*')):
        turn = int(folder.name.split('_')[-1]); speeches = []
        hosts = []
        for name, kind, target in [('public_diplomacy.json','public',speeches), ('table_host.json','host',hosts)]:
            path = folder/name
            if not path.exists(): continue
            for i, item in enumerate(read(path)):
                if item.get('visibility') != 'public': continue
                ident = f'T{turn:03d}-{kind}-{i:03d}'
                if kind != 'host' and item.get('country') not in assignments: continue
                role = 'glm' if kind == 'host' else assignments[item['country']]
                row = dict(id=ident, source_ids=[ident], role=role, country=item.get('country'),
                           turn=turn, round=item.get('round'), kind=kind,
                           source_text=item['message'], selected_text=item['message'],
                           spoken_text=item['message'], editor_notes='同轮公开选编，不表示逐句即时回应' if kind=='public' else '',
                           source_file=str(path.resolve()), pointer=f'/{i}/message', original_id=item.get('id'))
                index[ident] = row.copy(); target.append(row)
        for name, suffix, pointer in [('show_profiles.json','opening','/public_opening'), ('public_deals.json','deals','')]:
            path=folder/name
            if path.exists() and (suffix!='opening' or read(path).get('public_opening')):
                ident=f'T{turn:03d}-evidence-{suffix}'
                index[ident]=dict(id=ident,turn=turn,kind='evidence',source_file=str(path.resolve()),pointer=pointer)
        # A host comment is placed only after all speeches it actually references.
        unplaced = hosts.copy(); seen = set()
        for row in speeches:
            rows.append(row); seen.add(row.get('original_id'))
            for host in unplaced[:]:
                raw = read(folder/'table_host.json')[int(host['pointer'].split('/')[1])]
                refs = set(raw.get('refs', []))
                if refs and refs <= seen:
                    rows.append(host); unplaced.remove(host)
        rows.extend(unplaced)
    for folder in sorted((campaign/'turns').glob('turn_*')):
        turn = int(folder.name.split('_')[-1])
        for name in ('public_events.json','result.json'):
            path = folder/name
            if path.exists():
                ident = f'T{turn:03d}-evidence-{path.stem}'
                index[ident] = dict(id=ident, turn=turn, kind='evidence', source_file=str(path.resolve()), pointer='')
                if name == 'result.json' and read(path).get('military_report'):
                    ident = f'T{turn:03d}-evidence-military'
                    index[ident] = dict(id=ident, turn=turn, kind='evidence', visibility='audience_only',
                                        source_file=str(path.resolve()), pointer='/military_report',
                                        editor_notes='赛后本国战斗读回，可供GLM战报引用，不是现场玩家公开发言')
        for path in sorted((folder/'captures').glob('*')):
            ident=f'T{turn:03d}-capture-{path.name}'
            index[ident]=dict(id=ident,turn=turn,kind='evidence',source_file=str(path.resolve()),pointer='')
    return assignments, index, rows


def load_shots(path):
    if path.is_dir(): path=path/'map_shots.jsonl'
    result=[]
    for line in path.read_text('utf-8-sig').splitlines():
        if not line.strip(): continue
        shot=json.loads(line)
        for key in ('turn','date','image'):
            if key not in shot: raise ValueError(f'Map shot missing {key}')
        image=Path(shot['image'])
        if not image.is_absolute(): image=path.parent/image
        if not image.is_file(): raise ValueError(f'Missing real map image: {image}')
        shot={**shot,'image':str(image.resolve())}
        if shot.get('prefer_still_plate') and shot.get('video_path'):
            shot['source_recording']={key:shot.pop(key) for key in ('video_path','start_seconds','duration') if key in shot}
        if shot.get('video_path'): shot=video_map(shot,path.parent)
        result.append(shot)
    if not result: raise ValueError('No map shots')
    return result



def video_map(shot,base):
    shot=dict(shot);path=Path(shot['video_path'])
    if not path.is_absolute():path=base/path
    if not path.is_file():raise ValueError(f'Missing source video: {path}')
    if 'start_seconds' not in shot:raise ValueError('Video map requires explicit start_seconds; unknown OBS offset is not guessed')
    start=float(shot['start_seconds'])
    info=edit.probe(path);length=float(info['format']['duration'])
    duration=shot.get('duration')
    if duration is None and shot.get('utc_start') and shot.get('utc_end'):
        duration=(datetime.fromisoformat(shot['utc_end'])-datetime.fromisoformat(shot['utc_start'])).total_seconds()
    duration=float(length-start if duration is None else duration)
    if start<0 or duration<=0 or start+duration>length+.04:raise ValueError('Map video range exceeds actual source recording')
    shot.update(video_path=str(path.resolve()),start_seconds=start,duration=min(duration,length-start))
    return shot


def transition_title(row):
    title=row.get('transition_title',f'第 {row["turn"]} 回合结束')
    if not isinstance(title,str) or not title.strip() or len(title)>20 or '\n' in title or '\r' in title:
        raise ValueError('transition_title must be nonempty single-line text <= 20 characters')
    return title


def prepare(campaign, shots_path, work, script=None):
    assignments,index,rows=sources(campaign)
    shots=load_shots(shots_path)
    spec={}
    if script:
        spec=read(script); rows=spec['rows']
        for evidence in spec.get('audience_evidence',[]):
            path=Path(evidence['file'])
            if not path.is_absolute(): path=campaign/path
            if not path.is_file(): raise ValueError(f'Missing audience evidence {path}')
            if not evidence.get('pointer'): raise ValueError('Audience evidence requires exact JSON pointer')
            # Confirm the citation resolves without copying private payloads to the public index.
            value=read(path)
            for token in evidence['pointer'].lstrip('/').split('/'):
                token=token.replace('~1','/').replace('~0','~')
                value=value[int(token)] if isinstance(value,list) else value[token]
            if not value: raise ValueError('Audience evidence pointer resolves to empty content')
            index[evidence['id']]={**evidence,'kind':'audience_evidence','source_file':str(path.resolve())}
    seen=set(); prepared=[]
    for item in rows:
        if item.get('deleted'): continue
        row=dict(item); ident=row['id']
        if not re.fullmatch(r'[A-Za-z0-9_-]+',ident) or ident in seen: raise ValueError(f'Invalid/duplicate id {ident}')
        seen.add(ident)
        map_only=row['kind'] in ('map','battlefield')
        if row.get('layout')=='map_narration' and (row['kind']!='narration' or row.get('role')!='glm'):
            raise ValueError('map_narration layout requires GLM narration')
        if row.get('layout')=='table_three' and (row.get('role') not in ('gpt','glm','claude') or map_only):
            raise ValueError('table_three requires GPT/GLM/Claude speech')
        if 'direction' in row: direction_settings(row['direction'])
        if 'transition_title' in row: transition_title(row)
        if 'voice_setting' in row: voice_settings(row['voice_setting'])
        if row.get('subtitle_mode','offset') not in ('offset','expressive'):
            raise ValueError('Unknown subtitle_mode')
        if not map_only and row['role'] not in set(assignments.values()) | {'glm'}: raise ValueError(f'Role is not participating: {row["role"]}')
        refs=row.get('source_ids',[])
        if (not refs and not map_only) or any(ref not in index for ref in refs): raise ValueError(f'Missing source for {ident}')
        if row['kind'] not in ('public','host','narration','inner','map','battlefield'): raise ValueError(f'Unknown kind {row["kind"]}')
        if row['kind']=='inner':
            if row.get('audience_only') is not True: raise ValueError('Inner monologues must be audience_only')
        elif any(index[ref]['kind']=='audience_evidence' for ref in refs):
            raise ValueError('Audience-only evidence cannot become public dialogue/narration')
        if row['kind'] in ('public','host'):
            origin=index[refs[0]]
            if origin['kind'] not in ('public','host') or row['role']!=origin['role']:
                raise ValueError('Public dialogue must retain original speaker')
            row.setdefault('source_text',origin['source_text'])
            row.setdefault('country',origin.get('country'))
        elif row['kind']=='narration' and row['role']!='glm': raise ValueError('Narration uses GLM')
        text=row.get('selected_text',row.get('source_text','')).strip()
        spoken=row.get('spoken_text',text).strip()
        if map_only:
            if text or spoken:raise ValueError('Map-only rows cannot contain spoken text')
            row['seconds']=float(row.get('seconds',3))
            if not 2<=row['seconds']<=4:raise ValueError('Map-only duration must be 2..4 seconds')
        elif not text or not spoken: raise ValueError(f'Empty spoken text: {ident}')
        if row.get('subtitle_mode')=='expressive' and not map_only:
            try: validate_text(text,spoken)
            except ValueError as exc: raise ValueError(f'{ident}: {exc}') from exc
        elif len(text)!=len(spoken): raise ValueError(f'{ident}: display/spoken text must retain character offsets for native subtitles')
        row.update(selected_text=text,spoken_text=spoken,editor_notes=row.get('editor_notes',''))
        candidates=[i for i,s in enumerate(shots) if int(s['turn'])==int(row['turn'])]
        if not candidates: raise ValueError(f'No matching dated map for turn {row["turn"]}')
        idx=row.get('map_index',candidates[0])
        if idx not in candidates: raise ValueError(f'{ident}: map turn mismatch')
        selected_map=dict(shots[idx])
        overrides=row.get('map',{})
        # map_index owns map identity/date; overrides select only an exact recording range.
        for key in ('video_path','start_seconds','duration'):
            if key in overrides:selected_map[key]=overrides[key]
        if selected_map.get('video_path'):selected_map=video_map(selected_map,Path(shots_path).parent if Path(shots_path).is_file() else Path(shots_path))
        row.update(map_index=idx,map=selected_map,gap=0 if map_only else float(row.get('gap',.8)))
        if row['gap']<0: raise ValueError('Negative pause')
        if 'mentions' not in row:
            row['mentions']=[role for role,name in edit.NAMES.items() if role!=row.get('role') and role in assignments.values() and (name in text or role=='gpt' and '白龙' in text)][:1]
        if any(role not in assignments.values() or role==row.get('role') for role in row['mentions']): raise ValueError('Invalid mention role')
        prepared.append(row)
    if not prepared: raise ValueError('No public recorded dialogue or reviewed script')
    estimate=sum((r['seconds'] if r['kind'] in ('map','battlefield') else len(re.findall(r'[\u4e00-\u9fff]',r['spoken_text']))/4+r['gap']) for r in prepared)+len({r['turn'] for r in prepared})*1.6
    if estimate>=3600: raise ValueError(f'Prepared script exceeds 1 hour estimate ({estimate:.0f}s); select fewer lines')
    result=dict(campaign=str(campaign.resolve()),assignments=assignments,rows=prepared,shots=shots,estimated_seconds=estimate,role_speeds=spec.get('role_speeds',{}))
    write(work/'source_index.json',index);write(work/'prepared.json',result)
    (work/'spoken_script.txt').write_text('\n\n'.join(r['spoken_text'] for r in prepared),'utf-8')
    return result


def tts_request(row,speed,cast):
    setting=dict(voice_id=cast['roles'][row['role']]['voice_id'],speed=speed,vol=1,pitch=0)
    setting.update(voice_settings(row.get('voice_setting',{})))
    return dict(model='speech-2.8-turbo',text=row['spoken_text'],stream=False,language_boost='Chinese',output_format='hex',
              voice_setting=setting,
              audio_setting=dict(sample_rate=32000,bitrate=128000,format='mp3',channel=1),subtitle_enable=True,subtitle_type='word')


def take(key,row,speed,directory,cast):
    audio=directory/(row['id']+'.mp3')
    body=tts_request(row,speed,cast)
    receipt=synthesize(key,body,audio,cast.get('site','io'))
    subtitle=audio.with_suffix('.subtitles.json')
    if not subtitle.exists():
        url=receipt.get('response',{}).get('data',{}).get('subtitle_file','')
        if not url.startswith('https://'): raise RuntimeError(f'{row["id"]}: missing native word subtitles')
        response=requests.get(url,timeout=(15,45));response.raise_for_status();write(subtitle,response.json())
    native=read(subtitle)
    if not native or not native[0].get('timestamped_words'): raise RuntimeError('Native word timestamps missing')
    duration=len(opening.pcm_read(audio))/opening.SR
    hanzi=len(re.findall(r'[\u4e00-\u9fff]',row['spoken_text']))
    return dict(id=row['id'],spoken_text=row['spoken_text'],role=row['role'],selected_audio=str(audio.resolve()),
                native_subtitles=str(subtitle.resolve()),duration_seconds=duration,hanzi=hanzi,
                hanzi_per_second=hanzi/duration,speed=body['voice_setting']['speed'],request=body,site=cast.get('site','io'),
                usage_characters=receipt.get('response',{}).get('extra_info',{}).get('usage_characters'))



def initial_speeds(cast,prepared,calibration=None):
    speeds={role:round(min(2,max(.5,4/info.get('hanzi_per_second',4))),2) for role,info in cast['roles'].items()}
    if calibration:
        measured={}
        for item in read(calibration)['segments']:
            role=item['role'];rate=float(item['hanzi_per_second']);speed=float(item['speed'])
            if rate<=0 or not .5<=speed<=2:raise ValueError('Invalid calibration measurement')
            measured.setdefault(role,[]).append(speed*4/rate)
        for role,values in measured.items():speeds[role]=round(min(2,max(.5,statistics.median(values))),2)
    for role,speed in prepared.get('role_speeds',{}).items():
        if role not in cast['roles'] or not .5<=float(speed)<=2:raise ValueError('Invalid prepared role_speeds')
        speeds[role]=float(speed)
    return speeds

def voices(work,cast_path,calibration=None):
    prepared=read(work/'prepared.json')
    rows=[r for r in prepared['rows'] if r.get('spoken_text')]
    if not rows:
        write(work/'selected_audio_validation.json',{'segments':[]});return {'segments':[]}
    cast=read(cast_path)
    previous=read(work/'selected_audio_validation.json') if (work/'selected_audio_validation.json').exists() else {'segments':[]}
    results={r['id']:r for r in previous['segments']}; pending=[]
    speeds=initial_speeds(cast,prepared,calibration)
    for row in rows:
        old=results.get(row['id'])
        expected=tts_request(row,speeds[row['role']],cast)
        if old:
            requested=old.get('requested_request',old.get('request'))
            if requested is None:
                receipt=Path(old['selected_audio']).with_suffix('.json')
                if receipt.exists():requested=read(receipt).get('request')
            if (requested==expected and old.get('site',cast.get('site','io'))==cast.get('site','io')
                    and Path(old['selected_audio']).is_file()): continue
            raise RuntimeError(f'{row["id"]}: changed/incomplete paid request; use a new --work version')
        pending.append(row)
    needs_calibration=any('speed' not in row.get('voice_setting',{}) and not results.get(row['id'],{}).get('calibration_completed')
                          and results.get(row['id'],{}).get('hanzi',0)>=25
                          and not 3.4<=results[row['id']]['hanzi_per_second']<=4.6 for row in rows)
    key=load_key() if pending or needs_calibration else None
    if (pending or needs_calibration) and not key: raise RuntimeError('MINIMAX_API_KEY missing')
    def run(row):
        result=take(key,row,speeds[row['role']],work/'takes',cast)
        result['requested_request']=tts_request(row,speeds[row['role']],cast)
        result['site']=cast.get('site','io')
        return result
    def save(): write(work/'selected_audio_validation.json',dict(model='speech-2.8-turbo',initial_role_speeds=speeds,calibration_source=str(calibration) if calibration else None,segments=list(results.values())))
    # One pilot proves route before dispatching the bounded batch.
    if pending:
        first=run(pending.pop(0));results[first['id']]=first;save()
    with ThreadPoolExecutor(max_workers=3) as pool:
        for start in range(0,len(pending),3):
            for result in pool.map(run,pending[start:start+3]): results[result['id']]=result;save()
    # One measured correction, immutable original receipts.
    for row in rows:
        old=results[row['id']]
        if 'speed' not in row.get('voice_setting',{}) and not old.get('calibration_completed') and old['hanzi']>=25 and not 3.4<=old['hanzi_per_second']<=4.6:
            speed=round(min(2,max(.5,old['speed']*4/old['hanzi_per_second'])),2)
            new=take(key,row,speed,work/'retake1',cast)
            new['requested_request']=old['requested_request'];new['site']=cast.get('site','io')
            if abs(new['hanzi_per_second']-4)<abs(old['hanzi_per_second']-4): results[row['id']]=new
            results[row['id']]['calibration_completed']=True;save()
    return {'segments':[results[r['id']] for r in rows]}


@lru_cache(32)
def map_plate(path):
    return ImageOps.fit(Image.open(path).convert('RGBA'),(1280,720),method=Image.Resampling.LANCZOS)



def role_label(row):
    role=row['role'];name=edit.NAMES[role]
    if row['kind']=='inner':return name+'｜内心独白·观众专属'
    if row['kind']=='host':return name+'｜桌边主持'
    if row['kind']=='narration':return name+'｜战场解说'
    country={'GER':'德国','ITA':'意大利'}.get(row.get('country'),row.get('country') or '')
    brand={'gpt':'GPT','claude':'Claude','glm':'GLM','gemini':'Gemini','deepseek':'DeepSeek','qwen':'Qwen'}[role]
    return name+'｜'+country+' · '+brand

def map_source_label(row):
    label=row['map'].get('label','战场实录')
    if row.get('map_caption_note'):label+=' · '+row['map_caption_note']
    if row.get('layout')!='map_narration':return label
    if row['map'].get('source_kind')=='reconstructed_native_control_map':
        return label if '原生' in label else label+' · 原生控制权数据图'
    return label if '实录' in label else label+' · 游戏实录'


def battle_card_lines(shot):
    evidence = shot.get('battle_evidence', {})
    battles = evidence.get('battles') or []
    if not battles:
        return []
    tag = evidence.get('country', '')
    name = {'GER': '德国', 'ITA': '意大利'}.get(tag, tag)
    ids = {uid for battle in battles for uid in battle.get('own_division_ids', [])}
    roles = {'attacker': '进攻', 'defender': '防守'}
    role = '／'.join(dict.fromkeys(roles.get(battle.get('role'), '参战') for battle in battles))
    org = [u['organisation'] for u in evidence.get('own_units', []) if u.get('id') in ids and type(u.get('organisation')) in (int, float)]
    place = evidence.get('province_context') or {}
    controller = {'GER':'德控', 'ITA':'意控', 'FRA':'法控', 'ENG':'英控'}.get(place.get('controller'))
    location = (f'{controller}{place["state_name"]} · {battles[0]["province_id"]}省'
                if controller and place.get('state_name') else None)
    return [f'{name}{role} · 本国{len(ids)}师' if location else f'交战确认 · {name}',
            location or f'{battles[0]["province_id"]}省 · {role} · 本国{len(ids)}师',
            f'最低组织度 {min(org):.1f}（原始值）' if org else '组织度：未知']


def table_three_image(row,caption,talking):
    """Three static seats, not fabricated reactions or unprovided gesture animation."""
    im=edit.background('table').copy().convert('RGBA')
    im=Image.alpha_composite(im,Image.new('RGBA',im.size,(5,16,35,95)))
    d=ImageDraw.Draw(im);gold='#c7a66d';ink='#101e32';white='#fff4df'
    direction=row.get('direction',{})
    d.rectangle((0,0,1279,74),fill=ink)
    d.line((0,73,1280,73),fill=gold,width=2)
    broadcast=f'  ·  公开广播第 {row["round"]} 轮 · 并行选编' if row.get('round') is not None else ''
    d.text((32,17),f'第 {row["turn"]} 回合  ·  {row["map"]["date"]}{broadcast}',font=edit.font(22,True),fill=white)
    d.text((1248,46),'节目演绎 / 润色台词 · 静态立绘',font=edit.font(17),fill='#c1c8d1',anchor='rm')
    d.text((40,88),direction.get('title','德意双人展演'),font=edit.font(29,True),fill='#f4dfad')
    if 'countdown_hours' in direction:
        d.text((1240,90),f'评估倒计时  {direction["countdown_hours"]:g} h',font=edit.font(24,True),fill='#edcf8c',anchor='rt')
    proposal=direction.get('proposal',{})
    if proposal:
        d.rounded_rectangle((38,136,1242,246),radius=8,fill=ink,outline=gold,width=2)
        head='报价台账  '+proposal.get('id','')
        if proposal.get('status'):head+='  ·  '+proposal['status']
        d.text((56,142),head,font=edit.font(23,True),fill='#f4dfad')
        for x,key,label in [(56,'service','支援'),(450,'exchange','交换'),(844,'window','时间窗')]:
            value=proposal.get(key)
            if value:
                for j,line in enumerate(edit.wrap(label+'  '+value,20,365)):
                    if j>=2:raise ValueError('Proposal card field exceeds two lines: '+key)
                    d.text((x,179+j*27),line,font=edit.font(20),fill=white)
    elif direction.get('badge'):
        d.text((42,145),direction['badge'],font=edit.font(31,True),fill='#edcf8c')
    for role,center in [('gpt',218),('glm',640),('claude',1062)]:
        active=role==row['role']
        art=edit.portrait(role,talking and active,315)
        if not active:art=ImageEnhance.Brightness(art).enhance(.58)
        im.alpha_composite(art,(round(center-art.width/2),558-art.height))
        d=ImageDraw.Draw(im)
        d.rounded_rectangle((center-156,492,center+156,533),radius=7,fill=ink,outline=gold if active else '#526175',width=2 if active else 1)
        brand={'gpt':'GPT · 德国','glm':'GLM · 主持','claude':'Claude · 意大利'}[role]
        d.text((center,512),('● ' if active else '')+edit.NAMES[role]+'  '+brand,font=edit.font(19,True),fill=white if active else '#abb5c3',anchor='mm')
    # Continuous opaque rail conceals all three portrait cuts even during silence.
    d=ImageDraw.Draw(im);d.rectangle((0,540,1279,719),fill=ink)
    d.line((0,540,1280,540),fill=gold,width=4)
    d.text((34,551),'正在发言  '+role_label(row),font=edit.font(22,True),fill=edit.COLORS[row['role']])
    if direction.get('badge'):
        d.text((1240,553),direction['badge'],font=edit.font(22,True),fill='#edcf8c',anchor='rt')
    lines=edit.wrap(caption,33,1200)
    if len(lines)>2:raise ValueError('Subtitle too long: '+caption)
    for i,line in enumerate(lines):d.text((34,599+i*43),line,font=edit.font(33,True),fill=white)
    if direction.get('stamp'):
        text=direction['stamp'];width=max(110,int(d.textlength(text,font=edit.font(28,True)))+28)
        x=1216-width
        d.rectangle((x,126,1216,172),fill=ink,outline='#d06566',width=3)
        d.text((x+width/2,149),text,font=edit.font(28,True),fill='#ef9290',anchor='mm')
    return im.convert('RGB')


def frame_image(row,caption,talking,transition=False,layer=False,map_only=False):
    if row.get('layout')=='table_three' and not transition and not map_only:
        return table_three_image(row,caption,talking)
    im=Image.new('RGBA',(1280,720),(0,0,0,0)) if layer else map_plate(row['map']['image']).copy()
    map_only=map_only or row['kind'] in ('map','battlefield')
    inner=row['kind']=='inner'
    if inner or transition:
        if layer:im=Image.alpha_composite(im,Image.new('RGBA',im.size,(0,0,0,89 if transition else 56)))
        else:im=ImageEnhance.Brightness(im).enhance(.65 if transition else .78)
    if transition:
        d=ImageDraw.Draw(im);d.text((640,310),transition_title(row),font=edit.font(52,True),fill='#f4dfad',anchor='mm')
    elif not map_only and row.get('layout')=='map_narration':
        if caption:
            band=Image.new('RGBA',im.size,(0,0,0,0));d=ImageDraw.Draw(band)
            d.rectangle((0,620,1279,719),fill=(10,28,38,255))
            d.text((32,623),role_label(row),font=edit.font(19,True),fill=edit.COLORS['glm'])
            detail='  ·  '.join(row.get('direction',{}).get(k,'') for k in ('title','badge') if row.get('direction',{}).get(k))
            if detail:d.text((1248,623),detail,font=edit.font(18),fill='#f1dfb9',anchor='rt')
            lines=edit.wrap(caption,31,1216)
            if len(lines)>2:raise ValueError('Map narration subtitle too long: '+caption)
            for i,line in enumerate(lines):d.text((32,648+i*35),line,font=edit.font(31,True),fill='#fff7e5')
            im=Image.alpha_composite(im,band)
    elif not map_only:
        role=row['role'];height=440 if inner else 245
        art=edit.portrait(role,talking,height)
        center=640 if inner else 1150
        im.alpha_composite(art,(round(center-art.width/2),556-art.height))
        if not inner and row.get('mentions'):
            other=row['mentions'][0];art=edit.portrait(other,False,245)
            art=ImageEnhance.Brightness(art).enhance(.38)
            im.alpha_composite(art,(round(140-art.width/2),556-art.height))
            d=ImageDraw.Draw(im);d.rectangle((20,276,300,310),fill='#12222e')
            d.text((32,278),'提及·'+edit.NAMES[other],font=edit.font(18,True),fill='#d7dedb')
        # Full opaque edge covers every half-body crop, including the pause frame.
        d=ImageDraw.Draw(im);d.rectangle((0,540,1279,719),fill='#102530');d.line((0,540,1280,540),fill='#bca26d',width=3)
        d.text((32,553),role_label(row),font=edit.font(22,True),fill=edit.COLORS[role])
        lines=edit.wrap(caption,33,1200)
        if len(lines)>2: raise ValueError('Subtitle too long: '+caption)
        for i,line in enumerate(lines): d.text((32,602+i*43),line,font=edit.font(33,True),fill='#fff7e5')
    d=ImageDraw.Draw(im)
    source_label=map_source_label(row)
    round_label=f' · 公开广播第 {row["round"]} 轮 · 并行' if row.get('round') is not None else ''
    clean_map=(map_only and not transition) or row.get('layout')=='map_narration'
    if clean_map:
        # Keep the actual game's resource/date HUD at y0..80 completely intact.
        y=582 if caption and row.get('layout')=='map_narration' else 682
        d.rectangle((0,y,1279,619 if y==582 else 719),fill='#102530')
        direction=row.get('direction',{})
        meta=f'第 {row["turn"]} 回合 · {row["map"]["date"]} · {source_label}'
        available=1000 if 'countdown_hours' in direction else 1220
        while d.textlength(meta,font=edit.font(18))>available:
            source_label=source_label[:-2]
            meta=f'第 {row["turn"]} 回合 · {row["map"]["date"]} · {source_label}…'
        d.text((24,y+8),meta,font=edit.font(18),fill='#f1dfb9')
        if 'countdown_hours' in direction:
            d.text((1246,y+8),f'评估倒计时 {direction["countdown_hours"]:g} h',font=edit.font(18,True),fill='#f1dfb9',anchor='rt')
    else:
        d.rectangle((20,18,1000,65),fill='#102530')
        d.text((34,25),f'第 {row["turn"]} 回合  ·  {row["map"]["date"]}  ·  {source_label}{round_label}',font=edit.font(24,True),fill='#f1dfb9')
    palette=row['map'].get('control_palette',{})
    if row.get('layout')=='map_narration' and palette:
        legend_y=554 if caption else 654
        d.rectangle((690,legend_y,1260,legend_y+22),fill='#102530')
        for i,tag in enumerate(('ITA','FRA','ENG')):
            item=palette[tag];x=704+i*180
            d.rectangle((x,legend_y+4,x+12,legend_y+16),fill=tuple(item['rgb']))
            d.text((x+20,legend_y),item['name'],font=edit.font(18,True),fill='#f1dfb9')
    lines = battle_card_lines(row['map']) if not transition and (map_only or row.get('layout') == 'map_narration') else []
    if lines:
        d.rounded_rectangle((880,108,1260,218), radius=10, fill='#102530', outline='#bca26d', width=2)
        for i, line in enumerate(lines):
            d.text((897,118+i*30),line,font=edit.font(22,True),fill='#f4dfad' if i==0 else '#fff7e5')
    return im if layer else im.convert('RGB')


def render(work,out,music=()):
    prepared=read(work/'prepared.json');rows=prepared['rows']
    takes={r['id']:r for r in read(work/'selected_audio_validation.json')['segments']} if any(r.get('spoken_text') for r in rows) else {}
    seconds=sum(r['seconds'] if r['kind'] in ('map','battlefield') else float(takes[r['id']].get('duration_seconds',0))+r['gap'] for r in rows)+1.6*len({r['turn'] for r in rows})
    if seconds>=3600: raise ValueError('Selected audio exceeds 1 hour; shorten reviewed script')
    clips=[];timeline=[];cues=[];position=0
    def clip(row,transition=False):
        nonlocal position
        ident=row['id']+('-transition' if transition else '')
        folder=work/'layers'/ident;folder.mkdir(parents=True,exist_ok=True)
        target=folder/'clip.mkv'
        if transition:
            frames=40;local=[];n=0;pcm=None
        elif row['kind'] in ('map','battlefield'):
            frames=round(row['seconds']*FPS);local=[];n=0;pcm=None
        else:
            selected=takes[row['id']]
            if selected.get('spoken_text')!=row['spoken_text']: raise ValueError('Selected voice is not current text')
            pcm=opening.pcm_read(selected['selected_audio']);n=math.ceil(len(pcm)/opening.SPF)
            pcm=np.pad(pcm,(0,n*opening.SPF-len(pcm)))
            frames=n+round(row['gap']*FPS)
            parts=edit.caption_parts(row['selected_text'])
            # Very long unpunctuated fragments are split without losing offsets.
            if row.get('subtitle_mode')=='expressive':
                from war_expressive import NUMBERS
                split=[]
                for part in parts:
                    while len(part)>32:
                        cut=32
                        # Do not cut inside a many-to-one numeral spelling.
                        for match in NUMBERS.finditer(part):
                            if match.start()<cut<match.end():
                                cut=match.start() or match.end();break
                        split.append(part[:cut]);part=part[cut:]
                    if part:split.append(part)
                parts=split
            else:parts=[p[i:i+32] for p in parts for i in range(0,len(p),32)]
            native=read(selected['native_subtitles'])
            bounds=(expressive_bounds(parts,row['spoken_text'],native,n) if row.get('subtitle_mode')=='expressive'
                    else opening.native_bounds(parts,native,n))
            local=list(zip(bounds,bounds[1:],parts))
        dynamic=bool(row['map'].get('video_path')) and not transition and row.get('layout')!='table_three'
        visual_keys=('id','role','kind','country','turn','round','layout','direction','map','selected_text','spoken_text','gap','mentions','map_caption_note','seconds','subtitle_mode')
        if transition:visual_keys=('turn','round','map','layout','map_caption_note','transition_title')
        candidate=dict(renderer='expressive-table-three-bottom-map-meta-v3',row={k:row[k] for k in visual_keys if k in row},transition=transition,frames=frames,audio_frames=n,cues=local)
        if transition and row.get('layout')=='map_narration':
            candidate['transition_map_meta']='bottom-v1'
            candidate['row']['direction']=row.get('direction',{})
        inputs=[row['map']['image']]
        if dynamic:inputs.append(row['map']['video_path'])
        if not transition and row.get('spoken_text'):
            inputs.extend([selected['selected_audio'],selected['native_subtitles']])
        if row.get('layout')=='table_three' and not transition:
            inputs.append(ROOT/'assets/stage/academy/backdrops/map_focus.png')
            for role,pose,face in [('gpt','cloud_present','skeptical'),('glm','book_explain','neutral'),('claude','book_hold','questioning')]:
                inputs.extend(ROOT/f'assets/characters/poses/{role}/{pose}/{face}{suffix}.png' for suffix in ('','_talk'))
        elif not transition and row['kind'] not in ('map','battlefield') and row.get('layout')!='map_narration':
            from cast_scene import roles
            for role in {row['role'],*row.get('mentions',[])}:
                cast=roles[role];face='neutral' if role in ('glm','gemini') else cast[3]
                inputs.extend(ROOT/f'assets/characters/poses/{cast[2]}/{face}{suffix}.png' for suffix in ('','_talk'))
        candidate['inputs']=[dict(path=str(Path(p).resolve()),bytes=Path(p).stat().st_size,modified_ns=Path(p).stat().st_mtime_ns) for p in inputs]
        cache_path=folder/'render_candidate.json'
        # Commit only after the mux succeeded. A partial render is never reusable.
        reusable=target.is_file() and cache_path.is_file() and read(cache_path)==json.loads(json.dumps(candidate))
        if not reusable:
            pieces=[]
            def add(name,count):
                if count<=0:return
                if pieces and pieces[-1][0]==name: pieces[-1]=(name,pieces[-1][1]+count)
                else: pieces.append((name,count))
            dynamic=bool(row['map'].get('video_path')) and not transition and row.get('layout')!='table_three'
            frame_image(row,'',False,transition,layer=dynamic,map_only=not transition and row.get('layout')!='table_three').save(folder/'idle.png',compress_level=2)
            if pcm is not None:
                energy=np.sqrt((pcm.reshape(-1,opening.SPF).astype(float)**2).mean(axis=1))
                for j,(a,b,text) in enumerate(local):
                    for mouth in (False,True): frame_image(row,text,mouth,layer=dynamic).save(folder/f'{j}-{int(mouth)}.png',compress_level=2)
                    for f in range(a,b,4): add(f'{j}-{int(energy[f]>250 and (f//4)%3!=2)}.png',min(4,b-f))
            add('idle.png',frames-n)
            listing='ffconcat version 1.0\n'+''.join(f"file '{name}'\nduration {count/FPS:.2f}\n" for name,count in pieces)+f"file '{pieces[-1][0]}'\n"
            (folder/'frames.ffconcat').write_text(listing,'ascii')
            if dynamic:
                shot=row['map'];source_seconds=min(float(shot['duration']),frames/FPS)
                # Overlay only graphics. Real video stays at native speed; exhausted footage freezes.
                edit.ff(['-ss',shot['start_seconds'],'-t',source_seconds,'-i',shot['video_path'],
                         '-f','concat','-safe','0','-i',folder/'frames.ffconcat',
                         '-filter_complex',f'[0:v]scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720,setsar=1,fps=25,tpad=stop_mode=clone:stop_duration={frames/FPS}[map];[1:v]fps=25,format=rgba[graphics];[map][graphics]overlay=0:0:format=auto,format=yuv420p[v]',
                         '-map','[v]','-an','-frames:v',frames,'-c:v','libx264','-threads','4','-preset','veryfast','-crf','20',folder/'video.mkv'])
            else:
                edit.ff(['-f','concat','-safe','0','-i',folder/'frames.ffconcat','-vf','fps=25,format=yuv420p,setsar=1','-an','-frames:v',frames,
                         '-c:v','libx264','-threads','4','-preset','veryfast','-crf','20',folder/'video.mkv'])
            source=None
            if pcm is not None: source=folder/'voice.wav';opening.save_wav(source,pcm)
            edit.complete_audio(source,folder/'audio.wav',frames)
            edit.ff(['-i',folder/'video.mkv','-i',folder/'audio.wav','-map','0:v:0','-map','1:a:0','-c','copy',target])
            write(cache_path,candidate)
        clips.append(target)
        timeline.append({**row,'id':ident,'kind':'transition' if transition else row['kind'],'clip':str(target.resolve()),'start_frame':position,'end_frame':position+frames,'audio_frames':n,'cue_local':local,'map_motion':('real_source_then_last_frame_hold' if dynamic and row['map']['duration']<frames/FPS else 'real_source' if dynamic else 'static_capture')})
        cues.extend([position+a,position+b,text] for a,b,text in local);position+=frames
        write(work/'timeline.checkpoint.json',dict(fps=FPS,frames=position,rows=timeline,cues=cues))
        print('REUSED' if reusable else 'RENDERED',ident,round(position/FPS,2),flush=True)
    for i,row in enumerate(rows):
        clip(row)
        if i==len(rows)-1 or rows[i+1]['turn']!=row['turn']: clip(row,True)
    if position>=3600*FPS: raise ValueError('Actual episode exceeds 1 hour; shorten reviewed script')
    out.parent.mkdir(parents=True,exist_ok=True)
    listing=work/'clips.ffconcat'
    listing.write_text('ffconcat version 1.0\n'+''.join("file '"+str(p.resolve()).replace('\\','/')+"'\n" for p in clips),'utf-8')
    edit.ff(['-f','concat','-safe','0','-i',listing,'-map','0:v:0','-map','0:a:0','-c','copy',work/'assembled.mkv'])
    edit.ff(['-i',work/'assembled.mkv','-vn','-c:a','pcm_s16le',work/'dialogue.wav'])
    audio=work/'dialogue.wav'
    if music:
        bed,entries=playlist([Path(p) for p in music],position*SPF)
        write_wave(work/'music_stem.wav',bed);write(work/'music_playlist.json',entries)
        mix(audio,work/'mixed.wav',bed,0,np.zeros((0,2),dtype='float32'),0);audio=work/'mixed.wav'
    edit.ff(['-i',work/'assembled.mkv','-i',audio,'-map','0:v:0','-map','1:a:0','-c:v','copy','-c:a','aac','-b:a','192k','-movflags','+faststart',out])
    result=dict(fps=FPS,frames=position,seconds=position/FPS,rows=timeline,cues=cues,assignments=prepared['assignments'])
    write(out.with_suffix('.timeline.json'),result)
    out.with_suffix('.srt').write_text('\n\n'.join(f'{i}\n{edit.srt_time(a)} --> {edit.srt_time(b)}\n{text}' for i,(a,b,text) in enumerate(cues,1))+'\n','utf-8-sig')
    edit.ff(['-i',out,'-f','null','-'])
    streams=edit.probe(out)['streams'];video=next(s for s in streams if s['codec_type']=='video')
    if int(video['nb_frames'])!=position: raise RuntimeError('Encoded video frame count mismatch')
    write(out.parent/'交付.json',dict(episode=str(out.resolve()),seconds=position/FPS,frames=position,work=str(work.resolve()),
                                    prepared=str((work/'prepared.json').resolve()),decode='passed',subtitle_alignment='native MiniMax word timestamps'))
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('action',choices=['prepare','voices','render']);p.add_argument('--work',type=Path,required=True)
    p.add_argument('--campaign',type=Path);p.add_argument('--shots',type=Path);p.add_argument('--script',type=Path)
    p.add_argument('--cast',type=Path,default=ROOT/'configs/tts.minimax.cast.json');p.add_argument('--out',type=Path)
    p.add_argument('--music',type=Path,nargs='+');p.add_argument('--calibration',type=Path);a=p.parse_args();a.work.mkdir(parents=True,exist_ok=True)
    if a.action=='prepare':
        if not a.campaign or not a.shots:p.error('prepare requires --campaign and --shots')
        result=prepare(a.campaign,a.shots,a.work,a.script);print(json.dumps(dict(lines=len(result['rows']),estimated_seconds=result['estimated_seconds']),ensure_ascii=False))
    elif a.action=='voices': voices(a.work,a.cast,a.calibration)
    else:
        if not a.out:p.error('render requires --out')
        render(a.work,a.out,a.music or [])

if __name__=='__main__': main()
