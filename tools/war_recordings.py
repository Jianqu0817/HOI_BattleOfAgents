"""Bind dated native map plates to finalized OBS segments and clock footage."""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import re
import subprocess

from m0_probe import game_datetime, game_hours



def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def instant(value):
    return datetime.fromisoformat(value)


def timecode(value):
    hour, minute, second = value.split(':')
    return int(hour) * 3600 + int(minute) * 60 + float(second)


def clock_camera(rows, raw_shots, turn, begin):
    """Bind the actual native camera request, not a historical alternating preset."""
    before = [r for r in rows if r['turn'] == turn and r.get('phase') == 'before'
              and instant(r['utc_end']) <= begin]
    if not before:
        raise ValueError('Clock footage has no preceding same-turn dated plate')
    plate = max(before, key=lambda r: instant(r['utc_end']))
    group = plate.get('camera_request_group')
    if group is None:
        stamp = Path(plate['image']).stem.rsplit('_', 1)[-1]
        group = 'view-' + stamp if re.fullmatch(r'\d{19}', stamp) else None
    explicit = plate.get('camera_request')
    path = Path(explicit) if explicit else raw_shots.parent / 'view_requests' / (group + '-action-camera.json') if group else None
    if explicit and not path.is_file():
        raise ValueError('Explicit action camera receipt is missing')
    if path and path.is_file():
        record = read(path); intent = record['intent']; receipt = record.get('receipt', {})
        result = receipt.get('result', {}); parts = intent['payload'].split()
        if (intent['operation'] != 'native_view_v3' or len(parts) != 3 or parts[0] != 'frame_province'
                or not receipt.get('ok') or not result.get('camera_request_accepted')
                or result.get('center_requested_province') != int(parts[1])
                or result.get('state', {}).get('date_raw') != plate['date_raw']):
            raise ValueError('Action camera receipt does not match the dated native plate')
        province, height = int(parts[1]), float(parts[2])
        match = next((r for r in before if r.get('camera_request_group', group) == group and r.get('province') == province), None)
        return plate, {'province': province, 'height': height,
                       'label': (match['label'] if match else f'战场镜头·省{province}') + ' · 原速推进实录',
                       'camera_binding': 'native_request_receipt', 'camera_request': str(path.resolve())}
    return plate, {'province': None, 'height': None, 'label': '原速推进实录 · 镜头位置未绑定',
                   'camera_binding': 'unavailable'}


def clock_recording_parts(events, segment_for):
    """Pair actual clock chunks, splitting a resumed turn at OBS boundaries."""
    parts, step = [], None
    for event in events:
        if (event.get('event') == 'intent' and event.get('operation') == 'native_clock_v1'
                and event.get('payload', '').startswith('step ')):
            if step is not None:
                raise ValueError('clock step has no completed chunk')
            step = event
        elif event.get('event') == 'clock_chunk':
            if step is None:
                raise ValueError('clock chunk has no original step')
            begin, end = instant(step['utc']), instant(event['utc'])
            segment = segment_for(begin, end)
            hours = event['observed_hour_delta']
            state = event['state']
            end_date = datetime.fromisoformat(state['date'])
            # HOI4 skips leap days; derive the start through no-leap hour arithmetic.
            start_date = game_datetime(game_hours(
                f"{end_date.year}.{end_date.month}.{end_date.day}.{end_date.hour}") - hours)
            if parts and parts[-1]['segment']['output_path'] == segment['output_path']:
                parts[-1].update(end=end, end_date=end_date, end_date_raw=state['date_raw'])
                parts[-1]['game_hours'] += hours
            else:
                parts.append({'segment': segment, 'begin': begin, 'end': end,
                    'start_date': start_date, 'end_date': end_date,
                    'date_raw': state['date_raw'] - hours, 'end_date_raw': state['date_raw'],
                    'game_hours': hours})
            step = None
    if step is not None:
        raise ValueError('final clock step has no completed chunk')
    return parts


def game_date(value):
    return f'{value.year}.{value.month}.{value.day}.{value.hour + 1}'


def validate_camera_sample(row, identity):
    """Bind a captured sample to both real NativeGame journals, offline only."""
    if row.get('status') != 'captured':
        raise ValueError('Only captured camera samples can bind a position')
    if (not isinstance(identity, dict) or type(identity.get('pid')) is not int
            or type(identity.get('creation_time')) is not int):
        raise ValueError('Camera track requires manifest game_identity')
    key = row['camera_request_id']
    journals = [Path(row['camera_request_journal']), Path(row['camera_settled_journal'])]
    results = []
    for path, request_id, payload in zip(journals, (key, key+'-settled'),
                                       (f"frame_province {row['province']} 180", 'status')):
        record = read(path); intent = record['intent']; receipt = record['receipt']
        if (record.get('status') != 'received' or intent.get('operation') != 'native_view_v3'
                or intent.get('payload') != payload or intent.get('request_id') != request_id
                or path.stem != request_id or any(intent.get(k) != identity[k] for k in ('pid','creation_time'))
                or receipt.get('id') != request_id or receipt.get('ok') is not True):
            raise ValueError('Camera track journal operation/target/process/receipt mismatch')
        result = receipt.get('result', {}); state = result.get('state', {})
        if (state.get('date_raw') != row['date_raw'] or state.get('paused') is not True
                or state.get('hud_hidden') is not False or result.get('ok') is False):
            raise ValueError('Camera track journal date/pause/HUD mismatch')
        results.append(result)
    if (results[0].get('camera_request_accepted') is not True
            or results[0].get('center_requested_province') != row['province']
            or results[1]['state'] != row.get('camera_state')
            or len(results[1]['state'].get('camera_position', [])) != 3
            or len(results[1]['state'].get('camera_target', [])) != 3
            or any(abs(a-b)>3 for a,b in zip(results[1]['state']['camera_position'],results[1]['state']['camera_target']))):
        raise ValueError('Camera track target/settled camera state mismatch')
    if instant(row['utc_end']) < instant(row['utc_start']) or timecode(row['recording_timecode']) < 0:
        raise ValueError('Camera track has invalid time range')
    return dict(row, camera_request_journal=str(journals[0].resolve()),
                camera_settled_journal=str(journals[1].resolve()))


def load_camera_track(path, identity):
    rows = [json.loads(line) for line in Path(path).read_text(encoding='utf-8').splitlines() if line]
    previous = None
    for row in rows:
        at = instant(row['utc_end'])
        if previous is not None and (at < previous[0] or row['date_raw'] < previous[1]):
            raise ValueError('Camera track samples are not in chronological game/UTC order')
        previous = (at, row['date_raw'])
        if row.get('status') == 'captured':
            validate_camera_sample(row, identity)
    return rows


def camera_track_binding(track, track_path, part, segment_for):
    """Keep original-speed footage, with changing camera provenance instead of a fixed province."""
    begin, end = part['begin'], part['end']
    matching = []
    for row in track:
        at = instant(row['utc_end'])
        if at > end:
            continue
        segment = segment_for(instant(row['utc_start']), at)
        if segment['output_path'] != part['segment']['output_path']:
            continue
        if begin <= at and not part['date_raw'] <= row['date_raw'] <= part['end_date_raw']:
            raise ValueError('Camera track sample game date falls outside clock recording range')
        if at < begin and row['date_raw'] > part['date_raw']:
            raise ValueError('Preceding camera sample has a future game date')
        matching.append(row)
    prior = [r for r in matching if instant(r['utc_end']) <= begin]
    # A failed request is a real uncertainty boundary, not an excuse to reuse an old target.
    captured_prior = [i for i,r in enumerate(prior) if r.get('status') == 'captured']
    preceding = prior[captured_prior[-1]:] if captured_prior else prior[-1:]
    chosen = preceding + [r for r in matching if begin < instant(r['utc_end']) <= end]
    samples = []
    for row in chosen:
        sample = dict(row, track_source=str(Path(track_path).resolve()))
        if row.get('status') != 'captured':
            sample.update(province=None, camera_binding='unknown',
                          unknown_reason=row.get('reason') or 'Camera sample was not captured')
        samples.append(sample)
    return dict(province=None, height=None, label='原速推进实录 · 真实原生镜头轨迹',
                camera_binding='native_camera_track', camera_track_source=str(Path(track_path).resolve()),
                camera_track=samples,
                camera_track_coverage='observed_samples' if samples and all(r.get('status') == 'captured' for r in samples) else 'partial_or_unknown',
                camera_binding_note='镜头位置按各样本日期和录制时间码追溯；本区间不绑定单一固定省份。')


def turn_clock_parts(directory, segment_for, *, private_reviews, final_date_raw):
    def from_journal(journal):
        events = [json.loads(line) for line in journal.read_text(encoding='utf-8').splitlines()]
        has_step = any(row.get('event') == 'intent' and row.get('operation') == 'native_clock_v1'
                       and row.get('payload', '').startswith('step ') for row in events)
        has_chunk = any(row.get('event') == 'clock_chunk' for row in events)
        parts = clock_recording_parts(events, segment_for) if has_chunk and has_step else []
        return [dict(part, source=str(journal.resolve())) for part in parts]

    opening = directory / 'audience_facts.jsonl'
    if not private_reviews:
        return from_journal(opening)

    from private_review_clock import segment_paths
    parts = []
    previous_end = None
    for number, row in enumerate(read(directory / 'private_review_timeline.json')):
        journal = segment_paths(directory, directory, number)[0] / opening.name
        segment = from_journal(journal)
        if (row['number'] != number or not segment or
                segment[0]['date_raw'] != row['start_raw'] or segment[-1]['end_date_raw'] != row['end_raw']
                or sum(part['game_hours'] for part in segment) != row['end_raw'] - row['start_raw']
                or (previous_end is not None and previous_end != row['start_raw'])):
            raise ValueError(f'Private review clock footage does not match its settled segment: {journal}')
        previous_end = row['end_raw']
        # A private deliberation may take minutes of wall time with the map
        # paused. Never join footage across that gap, even in one OBS file.
        parts.extend(dict(part, private_review_segment=number) for part in segment)
    if not parts or previous_end != final_date_raw:
        raise ValueError(f'Private review clock footage does not end at the completed turn: {directory}')
    return parts


def build_index(campaign, raw_shots, output, *, camera_track=None):
    manifest = read(campaign / 'manifest.json')
    track = load_camera_track(camera_track, manifest.get('game_identity')) if camera_track is not None else None
    receipts = [read(p) for p in campaign.glob('recording.segment.*.json')]
    receipts.append(read(campaign / 'recording.json'))
    segments = [r for r in receipts if r.get('output_path') and r.get('ended_at') and not r.get('active')]
    rows = [json.loads(line) for line in raw_shots.read_text(encoding='utf-8').splitlines() if line]

    def segment_for(begin, end):
        matches = [r for r in segments if instant(r['started_at']) <= begin <= end <= instant(r['ended_at'])]
        if len(matches) != 1:
            raise ValueError('A map shot does not belong to exactly one finalized recording')
        if not Path(matches[0]['output_path']).is_file():
            raise ValueError('Finalized OBS output is missing')
        return matches[0]

    result = []
    for row in rows:
        segment = segment_for(instant(row['utc_start']), instant(row['utc_end']))
        start = timecode(row['recording_timecode_start'])
        duration = timecode(row['recording_timecode_end']) - start
        # OBS output timecode can trail the live source during a camera cut.
        # The dated screenshot is the authoritative plate; retain the raw range
        # as provenance, not as an independently calibrated moving map.
        indexed = {**row, 'video_path': segment['output_path'], 'start_seconds': start, 'duration': duration,
                   'prefer_still_plate': True}
        result.append(indexed)
        if row.get('phase') == 'before' and row['turn'] > 1:
            result.append({**indexed, 'turn': row['turn'] - 1, 'phase': 'after',
                           'shared_plate_with_next_turn': row['turn']})

    # Engine steps can be much shorter than spoken explanation. Keep the real
    # speed and interval; the editor may hold the last frame, never loop combat.
    folder = output.parent / 'battlefield_frames'
    folder.mkdir(parents=True, exist_ok=True)
    # Default is the ffmpeg bundled with the Shotcut install on the recording rig; IRON_FFMPEG relocates it.
    ffmpeg = Path(os.environ.get('IRON_FFMPEG', 'D:/Shotcut/ffmpeg.exe'))
    private_reviews = manifest.get('config', {}).get('show', {}).get('private_player_reviews', False)
    for entry in manifest['turns']:
        if entry['status'] != 'completed':
            continue
        turn = entry['index']
        parts = turn_clock_parts(campaign / 'native_turns' / f'turn_{turn:03d}', segment_for,
                                 private_reviews=private_reviews, final_date_raw=entry.get('final_date_raw'))
        for part_index, part in enumerate(parts, 1):
            begin, end, segment = part['begin'], part['end'], part['segment']
            start = max(0, (begin - instant(segment['started_at'])).total_seconds() - .3)
            duration = (end - begin).total_seconds() + .6
            suffix = f'_part{part_index:02d}' if len(parts) > 1 else ''
            image = folder / f'turn_{turn:03d}{suffix}.png'
            subprocess.run([str(ffmpeg), '-v', 'error', '-y', '-ss', str(start), '-i', segment['output_path'],
                            '-frames:v', '1', str(image)], check=True)
            if track is None:
                before, camera = clock_camera(rows, raw_shots, turn, begin)
                plate_date = before['date_raw']
            else:
                camera = camera_track_binding(track, camera_track, part, segment_for)
                plate_date = None
            result.append({'turn': turn, 'phase': 'battlefield',
                           'date': game_date(part['start_date']) + ' → ' + game_date(part['end_date']),
                           'date_raw': part['date_raw'], 'end_date_raw': part['end_date_raw'],
                           **camera, 'camera_plate_date_raw': plate_date,
                           'image': str(image.resolve()), 'video_path': segment['output_path'],
                           'start_seconds': start, 'duration': duration,
                           'source': part['source'], 'game_hours': part['game_hours'],
                           **({'private_review_segment': part['private_review_segment']} if private_reviews else {}),
                           **({'part_index': part_index, 'part_count': len(parts)} if len(parts) > 1 else {})})
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in result), encoding='utf-8')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--campaign', type=Path, required=True)
    parser.add_argument('--shots', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--camera-track', type=Path, help='Explicit finalized deployment_camera.jsonl; bind changing native camera samples instead of one static province')
    args = parser.parse_args()
    result = build_index(args.campaign, args.shots, args.out, camera_track=args.camera_track)
    print(json.dumps({'shots': len(result), 'output': str(args.out.resolve())}, ensure_ascii=False))


if __name__ == '__main__':
    main()
