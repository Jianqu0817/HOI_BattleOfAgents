"""大狐狸开课精剪片头：从已审 v3.4 开场按台词 cue 边界重剪，人声与 BGM 分轨重混。

只复用已有画面（字幕已烧入）、已审人声母带与已混 BGM 分轨，不重新合成配音。
剪点全部落在 TTS 字级时间戳生成的 cue 边界上，因此烧入字幕不会跨剪点闪现。

    python tools/tyrol/opening/trim_lecture.py [--dry-run]
"""
import argparse
import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
FF = os.environ.get('FFMPEG', 'ffmpeg')
FPS = 25
SR = 48000
SPF = SR // FPS  # samples per frame

RUN = ROOT / 'runs/tyrol_new_table_20261110'
SRC_VIDEO = ROOT / 'exports/tyrol_new_table_20261110/正片/v3.4配乐版/开场与六人入场·配乐版.mp4'
SRC_SRT = SRC_VIDEO.with_suffix('.srt')
VOICE = RUN / 'v3_3_signal_break/opening.normalized.wav'   # 已审人声母带（无BGM）
BGM = RUN / 'v3_4_bgm/bgm_stem.wav'                         # 原混音 BGM 分轨，自 25.16s 起
BEEP = RUN / 'v3_4_bgm/tv_beep.wav'                         # 无信号转场短哔，原位 24.84s
WORK = RUN / 'cold_open_trim_v1'
OUT = ROOT / 'exports/tyrol_new_table_20261110/片头/大狐狸开课·精剪片头v1'
NAME = '大狐狸开课·精剪片头'

# 全局帧区间 [start, end)，均为原开场时间轴上的 cue 边界。
SEGMENTS = [
    (0, 716,    'A01 假宣传片口播 → 无信号 → 这稿就念到这儿'),
    (716, 1103, 'A02 大家没想到吧 → P社战犯（含梗图停留）'),
    (1369, 1500, 'A02 小时候在地图上画的箭头'),
    (1657, 1968, 'A03 换新步枪 → 零支 → 论文 → 开生产线'),
    (2018, 2878, 'A03/A04 枪有了 → 箭头不走 → 卡车呢 → 把将军叫来'),
    (3439, 4125, 'A06/A07 没人陪我玩 → 删掉 → 改成合照邀请 → 一人发一个国家'),
    (4299, 4470, 'A08 调查表上总算能填她们的名字了'),
]
# 连读句的字头比字幕 cue 早几十毫秒。这些剪点人声提前起（采样），并从上一段尾部的静音里扣同样长度，
# 总长和后续音画同步不变；画面仍在 cue 边界切，避免上一句烧入字幕闪一帧。值按母带能量谷底测得。
AUDIO_PRE = {1369: 2160, 2018: 2640}
TAIL = 50         # 结尾定格帧数（2.0s），只留 BGM 收尾
BEEP_AT = 621      # 无信号短哔在 A01 内的帧位（未剪动）
MUSIC_AT = 629     # 25.16s，BGM 入点（未剪动）
EDGE_FADE = 0.008  # 每个剪点人声 8ms 淡入淡出，防爆音


def srt_time(t):
    ms = round(t * 1000)
    return f'{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}'


def parse_srt(path):
    cues = []
    for block in path.read_text('utf-8-sig').replace('\r', '').strip().split('\n\n'):
        lines = block.split('\n')
        a, b = lines[1].split(' --> ')
        sec = lambda s: int(s[:2]) * 3600 + int(s[3:5]) * 60 + int(s[6:8]) + int(s[9:]) / 1000
        cues.append((round(sec(a) * FPS), round(sec(b) * FPS), '\n'.join(lines[2:])))
    return cues


def remap(cues):
    """把原字幕映射到新时间轴；只保留完整落在保留区间内的 cue。"""
    out, offset = [], 0
    for s, e, _ in SEGMENTS:
        for a, b, text in cues:
            if a >= s and b <= e:
                out.append((a - s + offset, b - s + offset, text))
        offset += e - s
    if out:  # 最后一句延续到定格结束前
        a, b, text = out[-1]
        out[-1] = (a, b + TAIL - 12, text)
    return out


def build(dry):
    WORK.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    body = sum(e - s for s, e, _ in SEGMENTS)
    total = body + TAIL
    total_s = total / FPS
    last_voice_s = body / FPS

    v, a = [], []
    for i, (s, e, _) in enumerate(SEGMENTS):
        v.append(f'[0:v]trim=start_frame={s}:end_frame={e},setpts=PTS-STARTPTS[v{i}]')
        nxt = SEGMENTS[i + 1][0] if i + 1 < len(SEGMENTS) else None
        a0 = s * SPF - AUDIO_PRE.get(s, 0)
        a1 = e * SPF - AUDIO_PRE.get(nxt, 0)
        dur = (a1 - a0) / SR
        a.append(f'[1:a]atrim=start_sample={a0}:end_sample={a1},asetpts=PTS-STARTPTS,'
                 f'afade=t=in:d={EDGE_FADE},afade=t=out:st={dur - EDGE_FADE:.4f}:d={EDGE_FADE}[a{i}]')
    n = len(SEGMENTS)
    graph = v + a + [
        ''.join(f'[v{i}]' for i in range(n)) + f'concat=n={n}:v=1:a=0,settb=1/{FPS},setpts=N,fps={FPS},tpad=stop_mode=clone:stop={TAIL},'
        'fade=t=out:st={:.3f}:d=0.6[vout]'.format(total_s - 0.6),
        ''.join(f'[a{i}]' for i in range(n)) + f'concat=n={n}:v=0:a=1,apad=whole_dur={total_s:.3f}[voice]',
        # BGM：原分轨连续使用（不随剪点切断），定格段抬高 7dB 收尾，最后 1.6s 淡出。
        f'[2:a]atrim=0:{total_s - MUSIC_AT / FPS:.3f},asetpts=PTS-STARTPTS,'
        f"volume='if(lt(t,{last_voice_s - MUSIC_AT / FPS:.3f}),1,"
        f"1+1.24*min(1,(t-{last_voice_s - MUSIC_AT / FPS:.3f})/0.45))':eval=frame,"
        f'afade=t=out:st={total_s - MUSIC_AT / FPS - 1.6:.3f}:d=1.6,'
        f'adelay={MUSIC_AT * 1000 // FPS}|{MUSIC_AT * 1000 // FPS}[music]',
        f'[3:a]adelay={BEEP_AT * 1000 // FPS}|{BEEP_AT * 1000 // FPS}[beep]',
        '[voice][music][beep]amix=inputs=3:normalize=0:duration=first,alimiter=limit=0.89:level=false[aout]',
    ]
    (WORK / 'filter.txt').write_text(';\n'.join(graph), 'utf8')

    movie = OUT / f'{NAME}.mp4'
    cmd = [FF, '-hide_banner', '-v', 'error', '-nostdin', '-y',
           '-i', str(SRC_VIDEO), '-i', str(VOICE), '-i', str(BGM), '-i', str(BEEP),
           '-filter_complex_script', str(WORK / 'filter.txt'),
           '-map', '[vout]', '-map', '[aout]', '-map_metadata', '-1', '-map_chapters', '-1', '-dn', '-t', f'{total_s:.3f}',
           '-c:v', 'libx264', '-preset', 'slow', '-crf', '17', '-pix_fmt', 'yuv420p', '-r', str(FPS),
           '-c:a', 'aac', '-b:a', '192k', '-ar', str(SR), '-metadata:s:a:0', 'language=zho',
           '-movflags', '+faststart', str(movie)]

    cues = remap(parse_srt(SRC_SRT))
    srt = '\n'.join(f'{i}\n{srt_time(a / FPS)} --> {srt_time(b / FPS)}\n{t}\n'
                    for i, (a, b, t) in enumerate(cues, 1))
    timeline = {
        'fps': FPS, 'frames': total, 'seconds': total_s,
        'source_video': str(SRC_VIDEO), 'source_voice': str(VOICE), 'source_bgm': str(BGM),
        'segments': [], 'tail_freeze_frames': TAIL,
        'note': '画面字幕为原片烧入；本SRT仅供平台外挂/检索，与烧入字幕同时码。未新增或改写任何台词。',
    }
    off = 0
    for s, e, label in SEGMENTS:
        timeline['segments'].append({'label': label, 'source_frames': [s, e], 'output_frames': [off, off + e - s]})
        off += e - s
    print(f'{n} 段，正文 {body / FPS:.2f}s + 定格 {TAIL / FPS:.2f}s = {total_s:.2f}s（原段 181.16s）')
    if dry:
        print(';\n'.join(graph))
        return
    subprocess.run(cmd, check=True)
    (OUT / f'{NAME}.srt').write_text(srt, 'utf-8-sig')
    (OUT / f'{NAME}.timeline.json').write_text(json.dumps(timeline, ensure_ascii=False, indent=2), 'utf8')
    print(movie)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description='从已审开场重剪大狐狸开课精剪片头（不重新配音）。')
    p.add_argument('--dry-run', action='store_true')
    build(p.parse_args().dry_run)
