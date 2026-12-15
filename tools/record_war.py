"""Record a native campaign with dated, full-screen battlefield coverage."""
import argparse
import base64
from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import time
import uuid

from native_game import NativeGame
from record_session import OBS, record


ROOT = Path(__file__).resolve().parents[1]


def utc():
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def suppress_recording_tooltips(game, *, enabled=False, request_prefix=None):
    """Opt in before OBS starts; restore the original enabled flag after OBS stops."""
    if not enabled:
        yield
        return
    prefix = request_prefix or ('tooltip-' + uuid.uuid4().hex)

    def call(payload, phase):
        try:
            receipt = game.call('native_tooltip_v2', payload, request_id=f'{prefix}-{phase}')
        except Exception as error:
            raise RuntimeError(f'Native tooltip {phase} failed (native_tooltip_v2 required): {error}') from error
        if not isinstance(receipt, dict) or receipt.get('ok') is not True:
            raise RuntimeError(f'Native tooltip {phase} failed: {receipt}')
        state = receipt.get('state', {})
        if not isinstance(state, dict) or any(type(state.get(key)) is not bool for key in
                                             ('paused', 'hud_hidden', 'tooltip_enabled', 'tooltip_window_visible')):
            raise RuntimeError(f'Native tooltip {phase} returned an incomplete v2 state')
        if not state['paused']:
            raise RuntimeError(f'Native tooltip {phase} requires a paused game')
        return state

    before = call('status', 'preflight')
    if before['hud_hidden']:
        raise RuntimeError('Tooltip suppression requires the full HUD to remain visible')
    original = before['tooltip_enabled']
    body_error = None
    try:
        # Enter the recovery scope before submitting: a failed reply may follow a
        # successful toggle. Cleanup reconciles fresh state, never repeats toggle.
        disabled = call(f'set {int(original)} 0', 'disable')
        if disabled['tooltip_enabled'] or disabled['tooltip_window_visible'] or disabled['hud_hidden']:
            raise RuntimeError('Native tooltip suppression was not observed with the full HUD preserved')
        yield
    except BaseException as error:
        body_error = error
        raise
    finally:
        try:
            current = call('status', 'restore-status')
            restored = call(f"set {int(current['tooltip_enabled'])} {int(original)}", 'restore')
            if restored['tooltip_enabled'] != original:
                raise RuntimeError('Original tooltip enabled state was not restored')
            if restored['hud_hidden']:
                raise RuntimeError('HUD became hidden during recording; tooltip enabled state was restored')
        except Exception as restore_error:
            if body_error is not None:
                # The recording failure stays primary; the restore failure rides with it.
                raise body_error from restore_error
            raise RuntimeError(
                f'Could not finish native tooltip restoration; treat enabled={original} as unknown and '
                f'reconcile native_tooltip_v2 status before continuing: {restore_error}') from restore_error


def battlefield_plan(observations, world=None, map_context=None):
    """Cover each player's known battles, not only the last ordered province."""
    plan = [{'label': '欧洲全局', 'province': 671, 'height': 560, 'battles': []}]
    occupied = set()
    for tag, fallback in (('GER', 549), ('ITA', 9909)):
        own = observations.get(tag, {})
        battles = own.get('army', {}).get('active_battles') or []
        battles = sorted(battles, key=lambda row: (row.get('role') != 'attacker',
                                                  -(row.get('duration_raw') or 0), row['province_id']))
        chosen = 0
        for battle in battles:
            province = battle['province_id']
            if province in occupied:
                continue
            occupied.add(province)
            related = [row for row in battles if row['province_id'] == province]
            province_context = None
            if world is not None and map_context is not None:
                from army_actions import _controller
                sid = map_context['map']['provinces'].get(str(province), {}).get('state')
                province_context = {'state_name': map_context.get('state_names', {}).get('STATE_' + str(sid)),
                                    'controller': _controller(world, province, map_context['map'])}
            ids = {uid for row in related for uid in row.get('own_division_ids', [])}
            units = [{key: unit.get(key) for key in ('id', 'organisation', 'strength_raw', 'supply_ratio_raw', 'combat_status')}
                     for unit in own.get('divisions', []) if unit['id'] in ids]
            plan.append({'label': f'{tag}实际交战·{province}', 'province': province, 'height': 120,
                         'country': tag, 'battles': related, 'own_units': units,
                         **({'province_context': province_context} if province_context else {})})
            chosen += 1
            if chosen == 2:
                break
        if chosen == 0:
            plan.append({'label': f'{tag}战区概览（非战斗确认）', 'province': fallback,
                         'height': 140, 'country': tag, 'battles': []})
    # Retain geographic context for the Italian overseas front.
    if 1130 not in occupied:
        plan.append({'label': '意大利北非战区', 'province': 1130, 'height': 140, 'battles': []})
    return plan


def deployment_shots(observations, objectives, *, turn=1):
    """A dated camera target is an actual assigned division, never its destination."""
    from deployment_objectives import build_deployment_objectives
    choices = []
    for tag in objectives or {}:
        own = observations.get(tag)
        if own is None:
            continue
        for goal in build_deployment_objectives(own, objectives):
            if goal['status'] == 'completed':
                continue
            for unit in goal['assignments']:
                if unit['status'] not in ('in_transit', 'pending', 'arrived'):
                    continue
                choices.append(dict(label=f"{tag}指定师{unit['division_id']}实际部署位置",
                    country=tag, province=unit['location'], height=180, battles=[],
                    deployment_evidence=dict(division_id=unit['division_id'], location=unit['location'],
                        path=unit['path'], target_provinces=unit['target_provinces'],
                        status=unit['status'], date=own['date'], date_raw=own['date_raw'],
                        military_source=own['army']['military_source'])))
    # One focus per pause; rotate actual IDs without adding high-frequency reads.
    return [choices[(turn - 1) % len(choices)]] if choices else []


def recording_plan(observations, world=None, map_context=None, *, follow_deployments=False,
                   objectives=None, turn=1):
    plan = battlefield_plan(observations, world, map_context)
    if follow_deployments:
        following = deployment_shots(observations, objectives, turn=turn)
        # Existing confirmed combat has priority; deployment supplements the plates.
        first_battle = next((i for i, shot in enumerate(plan) if shot['battles']), None)
        insert = first_battle + 1 if first_battle is not None else 1
        plan[insert:insert] = following
    return plan


class BattlefieldShots:
    def __init__(self, name, pid, obs_config, *, follow_deployments=False, objectives=None):
        from campaign import name_ok
        self.name = name_ok(name)
        self.directory = ROOT / 'runs' / self.name
        self.directory.mkdir(parents=True, exist_ok=True)
        self.game = NativeGame(pid, self.directory / 'view_requests')
        self.obs_config = obs_config
        self.follow_deployments = follow_deployments
        self.objectives = objectives
        self.last_follow_date = None
        self.follow_failed = False
        self.follow_sequence = 0
        self.seen_battle_handles = set()
        self.battle_observation_initialized = False

    def __call__(self, turn):
        self.capture(turn)

    def clock_boundary(self, index, runner, controls):
        """One camera sample per six game hours; reuse logged native reads first."""
        if not self.follow_deployments or self.follow_failed:
            return
        date_raw = runner.date_raw
        entry = dict(turn=index, date_raw=date_raw, utc_start=utc(), phase='clock_boundary')
        original = runner.current
        record_entry = True
        try:
            if not controls or any(c.get('paused') is not True or c.get('date_raw') != date_raw for c in controls.values()):
                raise RuntimeError('Deployment camera requires matching paused boundary controls')
            from native_capture import _save_date
            entry['date'] = _save_date(next(iter(controls.values())))
            from own_battle_information import OPERATION, battle_information_rows
            battles = []
            seen = set()
            for fact in reversed(runner.events):
                raw = fact.get('result', {})
                if (fact.get('event') != 'receipt' or fact.get('operation') != OPERATION
                        or raw.get('date_raw') != date_raw or raw.get('country') not in controls
                        or raw['country'] in seen):
                    continue
                seen.add(raw['country'])
                battles.extend(battle_information_rows(raw, raw['country'], date_raw))
            first_observed = [b for b in battles if b['battle_handle'] not in self.seen_battle_handles]
            initial_baseline = not self.battle_observation_initialized
            if seen:
                self.battle_observation_initialized = True
            self.seen_battle_handles.update(b['battle_handle'] for b in battles)
            if not first_observed and self.last_follow_date is not None and date_raw - self.last_follow_date < 6:
                record_entry = False
                return
            self.last_follow_date = date_raw
            entry.update(new_battle_observed=bool(first_observed),
                         first_observed_battle_handles=[b['battle_handle'] for b in first_observed],
                         battle_initial_baseline=initial_baseline)
            if battles:
                candidates = first_observed or battles
                battle = candidates[(index - 1) % len(candidates)]
                entry.update(country=battle['country'], province=battle['province_id'],
                             label='真实交战首次观测' if first_observed else '真实交战优先', battle_evidence=battle)
            else:
                assignments = [(tag, a) for tag, goals in (self.objectives or {}).items() if tag in controls
                               for goal in goals for a in goal['assignments']]
                if not assignments:
                    entry.update(status='unavailable', reason='No assigned division in boundary countries')
                    return
                tag, assignment = assignments[self.follow_sequence % len(assignments)]
                self.follow_sequence += 1
                uid = assignment['division_id']
                current = None
                for fact in reversed(runner.events):
                    if fact.get('event') != 'trajectory_observation' or fact.get('date_raw') != date_raw:
                        continue
                    for row in fact.get('actions', {}).values():
                        if row.get('country') != tag or row.get('available') is not True:
                            continue
                        observed = row.get('observed') or {}
                        for unit in observed.get('units', []):
                            if unit.get('unit_id') == uid:
                                current = unit
                        if 'units' not in observed:
                            action = next((a for c in runner.plan['countries'] if c['tag'] == tag
                                           for a in c['actions'] if a['id'] == row.get('action_id')), {})
                            if action.get('unit_id') == uid:
                                current = observed
                    break
                if current is None:
                    runner.control(tag)
                    runner.country(tag, ai_off=True)
                    current = runner.call('native_move', f'inspect_unit {tag} {uid}', purpose='camera_unit')
                province, path = current.get('province'), current.get('path')
                if type(province) is not int or province <= 0 or not isinstance(path, list) or any(type(p) is not int for p in path):
                    raise RuntimeError('Assigned division position/path is unavailable')
                entry.update(country=tag, province=province, label=f'{tag}指定师{uid}实际部署位置',
                             deployment_evidence=dict(division_id=uid, location=province, path=path,
                                 target_provinces=assignment['target_provinces'], date_raw=date_raw),
                             combat_status='not_observed' if not seen else 'no_battle_in_observed_countries')
            key = f'follow-{time.time_ns()}'
            entry.update(camera_request_id=key,
                         camera_request_journal=str((self.game.journal / (key+'.json')).resolve()),
                         camera_settled_journal=str((self.game.journal / (key+'-settled.json')).resolve()))
            ack = self.game.call('native_view_v3', f"frame_province {entry['province']} 180", request_id=key)
            if ack.get('camera_request_accepted') is not True:
                raise RuntimeError('Native camera rejected deployment/battle target')
            time.sleep(1)
            state = self.game.call('native_view_v3', 'status', request_id=key+'-settled')['state']
            if (state.get('date_raw') != date_raw or state.get('paused') is not True
                    or state.get('hud_hidden') is not False
                    or any(abs(a-b)>3 for a,b in zip(state['camera_position'], state['camera_target']))):
                raise RuntimeError('Native camera did not settle with full HUD at the boundary date')
            obs = OBS(self.obs_config)
            try:
                recording = obs.call('GetRecordStatus')
                if not recording.get('outputActive') or recording.get('outputPaused'):
                    raise RuntimeError('Deployment shot requires active OBS recording')
                entry.update(recording_timecode=recording['outputTimecode'], camera_state=state,
                             camera_request_id=key, status='captured')
            finally:
                obs.close()
        except Exception as error:
            self.follow_failed = True
            entry.update(status='failed', reason=str(error), subsequent_clock_follow='disabled')
        finally:
            if record_entry:
                try:
                    if runner.current != original:
                        runner.control(original)
                    runner.country(original, ai_off=True)
                except Exception as error:
                    entry.update(status='control_restore_failed', reason=str(error))
                    raise RuntimeError('Deployment camera could not restore original control; remain paused') from error
                finally:
                    entry['utc_end'] = utc()
                    with (self.directory / 'deployment_camera.jsonl').open('a', encoding='utf-8') as stream:
                        stream.write(json.dumps(entry, ensure_ascii=False)+'\n')

    def capture(self, turn, *, final=False):
        obs = OBS(self.obs_config)
        stamp = time.time_ns()
        try:
            status = self.game.country_status('ITA', request_id=f'view-{stamp}-date')['state']
            if not status['paused']:
                raise RuntimeError('Battlefield plates require a paused, dated world')
            iso = status['date']
            year, month, day = map(int, iso.split('T')[0].split('-'))
            date = f"{year}.{month}.{day}.{int(iso.split('T')[1][:2]) + 1}"
            scene = obs.call('GetSceneList')['currentProgramSceneName']
            captured = ROOT / 'runs' / 'campaigns' / self.name
            captured /= f'captures/after_{turn:03d}' if final else ('initial_capture' if turn == 1 else f'captures/after_{turn - 1:03d}')
            observations = json.loads((captured / 'observations.json').read_text(encoding='utf-8'))
            if any(row['date_raw'] != status['date_raw'] for row in observations.values()):
                raise RuntimeError('Battlefield observation date differs from the paused game; stop before filming')
            from native_capture import static_context
            world = json.loads((captured / 'world.json').read_text(encoding='utf-8'))
            plan = recording_plan(observations, world, static_context(),
                                  follow_deployments=self.follow_deployments, objectives=self.objectives, turn=turn)
            for index, shot in enumerate(plan):
                label, province, height = shot['label'], shot['province'], shot['height']
                key = f'view-{stamp}-{index}'
                ack = self.game.call('native_view_v3', f'frame_province {province} {height}', request_id=key)
                if not ack.get('camera_request_accepted'):
                    raise RuntimeError('Native camera did not accept the battlefield target')
                time.sleep(1)
                current = self.game.call('native_view_v3', 'status', request_id=key + '-settled')
                state = current['state']
                if self.follow_deployments and (state.get('hud_hidden') is not False or state.get('paused') is not True or state.get('date_raw') != status['date_raw']):
                    raise RuntimeError('Deployment plates require full HUD and matching paused camera date')
                target = state['camera_target']
                position = state['camera_position']
                if any(abs(a - b) > 3 for a, b in zip(position, target)):
                    raise RuntimeError('Camera has not reached its accepted target; preserve receipt')
                start = obs.call('GetRecordStatus')
                begin = utc()
                image = obs.call('GetSourceScreenshot', {'sourceName': scene, 'imageFormat': 'png',
                                                       'imageWidth': 1280, 'imageHeight': 720})
                folder = self.directory / 'map_shots'
                folder.mkdir(exist_ok=True)
                path = folder / f'{turn:03d}_{"final" if final else "before"}_{index}_{stamp}.png'
                path.write_bytes(base64.b64decode(image['imageData'].split(',', 1)[1]))
                time.sleep(2)
                end = obs.call('GetRecordStatus')
                row = {'turn': turn, 'phase': 'after' if final else 'before', 'date': date,
                       'date_raw': status['date_raw'], 'label': label, 'province': province,
                       'height': height, 'image': str(path.resolve()), 'utc_start': begin,
                       'camera_request_group': f'view-{stamp}',
                       'utc_end': utc(), 'recording_timecode_start': start['outputTimecode'],
                       'recording_timecode_end': end['outputTimecode'], 'camera_state': state}
                if 'deployment_evidence' in shot:
                    row['deployment_evidence'] = shot['deployment_evidence']
                row['battle_evidence'] = {key: shot[key] for key in ('country', 'battles', 'own_units', 'province_context') if key in shot}
                with (self.directory / 'map_shots.jsonl').open('a', encoding='utf-8') as out:
                    out.write(json.dumps(row, ensure_ascii=False) + '\n')
            # Keep real clock footage on a confirmed battle whenever one exists.
            active = [shot for shot in plan if shot['battles']]
            following = [shot for shot in plan if 'deployment_evidence' in shot]
            province = active[(turn - 1) % len(active)]['province'] if active else following[0]['province'] if following else (549 if turn % 2 else 9909)
            self.game.call('native_view_v3', f'frame_province {province} 120',
                           request_id=f'view-{stamp}-action-camera')
        finally:
            obs.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--name', required=True)
    parser.add_argument('--config', required=True)
    parser.add_argument('--pid', required=True, type=int)
    parser.add_argument('--save-dir', required=True, type=Path)
    parser.add_argument('--obs-config', required=True, type=Path)
    parser.add_argument('--turns', type=int, default=1)
    parser.add_argument('--resume', action='store_true')
    parser.add_argument('--follow-deployments', action='store_true',
                        help='Film actual assigned division positions at paused recording callbacks; combat remains first priority')
    parser.add_argument('--suppress-tooltips', action='store_true',
                        help='Require loaded native_tooltip_v2; hide tooltips while keeping the full HUD, then restore the original enabled state')
    parser.add_argument('--switch-model', type=Path, help='Existing non-secret resume-time country/model switch specification')
    parser.add_argument('--switch-reason', help='Reason recorded with the resume-time switch')
    args = parser.parse_args(argv)
    objectives = None
    if args.follow_deployments:
        from campaign import load_config, effective_resumed_config
        if args.resume:
            manifest = json.loads((ROOT / 'runs/campaigns' / args.name / 'manifest.json').read_text(encoding='utf-8'))
            config = effective_resumed_config(manifest)
        else:
            config = load_config(args.config)
        from deployment_objectives import validate_deployment_objectives
        objectives = validate_deployment_objectives(config.get('show', {}).get('deployment_objectives'))
        if not objectives:
            raise ValueError('--follow-deployments requires configured deployment_objectives')
    shots = BattlefieldShots(args.name, args.pid, args.obs_config,
                             follow_deployments=args.follow_deployments, objectives=objectives)
    with suppress_recording_tooltips(shots.game, enabled=args.suppress_tooltips):
        result = record(args.name, args.config, args.pid, args.save_dir, args.obs_config,
                        through_turn=args.turns, resume=args.resume, before_turn=shots,
                        after_campaign=lambda result: shots.capture(len(result['turns']), final=True),
                        switch_model=json.loads(args.switch_model.read_text(encoding='utf-8-sig')) if args.switch_model else None,
                        switch_reason=args.switch_reason,
                        **({'on_clock_boundary': shots.clock_boundary} if args.follow_deployments else {}))
    summary = {'status': result['status'], 'turns': len(result['turns'])}
    if args.follow_deployments:
        summary['deployment_camera_status'] = 'failed' if shots.follow_failed else 'completed'
        summary['deployment_camera_log'] = str(shots.directory / 'deployment_camera.jsonl')
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == '__main__':
    main()
