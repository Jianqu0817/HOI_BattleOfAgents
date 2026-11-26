"""Prepare an explicitly authorized player roster after loading a native game."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import uuid

from native_capture import _save_date
from native_game import NativeGame


def prepare_players(game, countries, *, expected_date, observer_countries=()):
    """Restore player-only AI overrides; they do not survive a game restart.

    The game must already be paused at the intended checkpoint. No country is
    switched, no orders are issued, and non-player AI settings are only read.
    """
    countries = list(countries)
    if len(set(countries)) != len(countries) or not 2 <= len(countries) <= 5:
        raise ValueError('prepare requires 2..5 distinct player countries')
    if not isinstance(expected_date, str) or not expected_date:
        raise ValueError('prepare requires the intended checkpoint date')
    tags = list(dict.fromkeys(countries + list(observer_countries)))
    stamp = 'prepare-' + uuid.uuid4().hex[:16]
    before = {tag: game.country_status(tag, request_id=f'{stamp}-before-{tag}')['state'] for tag in tags}
    players = [before[tag] for tag in countries]
    if (any(not state['paused'] or _save_date(state) != expected_date for state in players)
            or len({state['date_raw'] for state in before.values()}) != 1
            or players[0]['played_index'] not in {state['country_index'] for state in players}):
        raise ValueError('paused date or played country does not match the intended player checkpoint')
    if any(state['global_ai'] is not True for state in before.values()):
        raise ValueError('global AI must be enabled for the non-player countries')
    changes = {}
    for tag in countries:
        if before[tag]['ai_enabled']:
            changes[tag] = game.set_ai(tag, True, False, request_id=f'{stamp}-ai-off-{tag}')
    after = {tag: game.country_status(tag, request_id=f'{stamp}-after-{tag}')['state'] for tag in tags}
    for tag, state in after.items():
        if (not state['paused'] or state['date_raw'] != before[tag]['date_raw']
                or state['played_index'] != before[tag]['played_index']):
            raise RuntimeError('world changed during native player preparation; inspect the existing receipts')
        if tag in countries:
            if state['ai_enabled']:
                raise RuntimeError('player AI override was not observed; no campaign should start')
        elif (state['ai_enabled'], state['global_ai']) != (before[tag]['ai_enabled'], before[tag]['global_ai']):
            raise RuntimeError('non-player AI changed during preparation')
    return {'schema': 'iron.native-session-preparation.v1', 'expected_date': expected_date,
            'players': countries, 'before': before, 'changes': changes, 'after': after,
            'date_raw': players[0]['date_raw'], 'effect_verified': True}


def campaign_process_epochs(manifest):
    """Index committed process changes without replacing the opening identity."""
    rows = manifest.get('game_process_epochs', [])
    if not isinstance(rows, list):
        raise ValueError('invalid campaign game process ledger')
    identity = manifest.get('game_identity')
    seen = [identity]
    last_turn = 1
    entries = manifest['turns']
    result = {}
    for row in rows:
        index, current = row['before_turn'], row['new_process']
        if (type(index) is not int or not last_turn < index <= len(entries) + 1
                or not isinstance(current, dict) or set(current) != {'pid', 'creation_time'}
                or any(type(value) is not int or value <= 0 for value in current.values())
                or row['old_process'] != identity or current in seen):
            raise ValueError('invalid campaign game process transition')
        previous = entries[index - 2]
        if (previous['index'] != index - 1 or previous['status'] != 'completed'
                or type(row['date_raw']) is not int or previous['final_date_raw'] != row['date_raw']):
            raise ValueError('game process transition has no committed turn boundary')
        result[index] = row
        seen.append(current)
        last_turn, identity = index, current
    return result


def campaign_epoch_path(directory, index):
    return directory / 'session_epochs' / f'before_{index:03d}'


def completed_turn_checkpoint(execution, *, private_segment=False):
    """Read the old, fully settled turn ledger without reconnecting to its game."""
    import native_production_backend as production
    import native_trade_backend as trade
    from native_turn import SCHEMA, terminal_save_basename, validate_plan
    from verify_campaign import Audit
    from verify_native_campaign import audit_native_posts

    execution = Path(execution).resolve()
    plan = validate_plan(json.loads((execution / 'plan.json').read_bytes()))
    result = json.loads((execution / 'result.json').read_bytes())
    elapsed = result.get('step_hours')
    if (result.get('schema') != SCHEMA or result.get('status') != 'completed'
            or type(elapsed) is not int or not 0 < elapsed <= plan['step_hours']
            or result.get('remaining_budget_hours') != plan['step_hours'] - elapsed
            or result.get('requested_step_hours') != plan['step_hours']):
        raise ValueError('reattachment requires a fully completed native turn, not an interrupted transaction')
    from private_review_clock import PLAN, PUBLIC
    if private_segment != (PLAN in plan):
        raise ValueError('a private-review segment requires its completed campaign timeline')
    early = result.get('early_end')
    if elapsed != plan['step_hours'] and (
            not private_segment or not isinstance(early, dict)
            or early.get('reason') != result.get('boundary_reason')
            or early.get('reason') not in {*PUBLIC, 'player_change_review'}
            or early.get('remaining_budget_hours') != result['remaining_budget_hours']
            or early.get('clock', {}).get('paused') is not True
            or early['clock'].get('remaining_hours') != 0):
        raise ValueError('reattachment requires a fully completed native turn, not an interrupted transaction')

    facts = [json.loads(line) for line in (execution / 'audience_facts.jsonl').read_bytes().splitlines()]
    sessions = [row for row in facts if row['event'] == 'session']
    clocks = [row for row in facts if row['event'] == 'clock_effect']
    saves = [row for row in facts if row['event'] == 'save_observation']
    identity = {key: result[key] for key in ('pid', 'creation_time')}
    if (len(sessions) != 1 or len(clocks) != 1 or len(saves) != 1
            or any(sessions[0].get(key) != result[key] for key in (*identity, 'run_id'))
            or any(row['event'] == 'stopped' and row.get('unknown_outcome') for row in facts)):
        raise ValueError('turn has ambiguous history or unknown mutation outcome; do not reattach')

    clock = clocks[0]
    controller = result['initial_country_restored']
    state = clock['state']
    if (state.get('tag') != controller or state.get('paused') is not True
            or state.get('played_index') != state.get('country_index')
            or state.get('date_raw') != result['date_raw']
            or clock.get('observed_hour_delta') != elapsed
            or (elapsed != plan['step_hours'] and (clock.get('early_end') != early or early.get('state') != state))
            or (private_segment and result['date_raw'] != plan[PLAN]['start_raw'] + elapsed)):
        raise ValueError('terminal settled clock does not match turn result')

    basename = terminal_save_basename(plan, result['run_id'])
    save = result['save']
    saved = {key: value for key, value in saves[0].items() if key not in {'event', 'utc'}}
    if (saved != save or save.get('basename') != basename or save.get('file_verified') is not True
            or facts.index(saves[0]) <= facts.index(clock) or save.get('handler_ack', {}).get('ok') is not True):
        raise ValueError('original terminal save does not match the verified completion')

    intents, receipts, terminal_save_id = {}, {}, None
    for row in facts:
        if row['event'] == 'intent':
            if row['request_id'] in intents:
                raise ValueError('duplicate native request identity')
            intents[row['request_id']] = row
            if row.get('mutation') and row['operation'] == 'native_control_v1' and row['payload'] == 'save ' + basename:
                if terminal_save_id is not None:
                    raise ValueError('terminal save was requested more than once')
                terminal_save_id = row['request_id']
        elif row['event'] == 'receipt':
            request_id = row['request_id']
            if request_id in receipts or request_id not in intents or row['operation'] != intents[request_id]['operation']:
                raise ValueError('native receipt has no unique matching request')
            receipts[request_id] = row['result']
    if receipts.get(terminal_save_id) != save['handler_ack']:
        raise ValueError('terminal save lacks its original receipt')
    if any(not isinstance(receipts.get(rid), dict) or receipts[rid].get('ok') is False
           for rid, row in intents.items() if row.get('mutation')):
        raise ValueError('mutation has no acknowledged outcome; do not reattach')

    orders = [(country['tag'], action) for country in plan['countries'] for action in country['actions']]
    audit = Audit(execution)
    audit_native_posts(audit, list(intents.values()), {rid: {'result': value} for rid, value in receipts.items()},
                       orders, facts, 'old_turn', trade_adapter=trade.for_plan(plan),
                       production_adapter=production.for_plan(plan))
    if any(check['status'] != 'passed' for check in audit.checks):
        raise ValueError('original native Posts do not match the sealed orders and receipts')
    planned = {(tag, action['id'], action['kind']) for tag, action in orders}
    after_clock = [{k: v for k, v in row.items() if k not in {'event', 'utc'}}
                   for row in facts if row['event'] == 'after_clock_effect']
    if (after_clock != result['effects'] or len(after_clock) != len(planned)
            or {(row['country'], row['action_id'], row['kind']) for row in after_clock} != planned):
        raise ValueError('terminal action observations do not match the original sealed orders')

    return {'execution': str(execution), 'old_process': identity, 'run_id': result['run_id'],
            'country': controller, 'date': _save_date(state), 'date_raw': result['date_raw'],
            'countries': [country['tag'] for country in plan['countries']], 'save': save,
            'orders': [{key: row[key] for key in ('country', 'action_id', 'kind', 'effect_observed_after_clock')}
                       for row in after_clock]}


def completed_campaign_checkpoint(execution):
    """Bind a public turn to its terminal save, including a settled private-review schedule."""
    import private_review_clock as review

    execution = Path(execution).resolve()
    summary_path = execution / 'campaign_result.json'
    if not summary_path.is_file():
        if (execution / 'private_review_timeline.json').exists():
            raise ValueError('private review turn has no committed aggregate result')
        return completed_turn_checkpoint(execution)

    trial = execution.parents[1] / 'trials' / execution.name
    summary = review.read(summary_path)
    timeline = review.read(execution / 'private_review_timeline.json')
    if not isinstance(timeline, list) or not timeline:
        raise ValueError('missing committed private review timeline')
    batches, due, paths, orders = {}, {}, [], []
    for idx, row in enumerate(timeline):
        path, decisions = review.segment_paths(execution, trial, idx)
        paths.append(path)
        checkpoint = completed_turn_checkpoint(path, private_segment=True)
        native = review.read(path / 'result.json')
        plan = review.read(path / 'plan.json')
        window = plan[review.PLAN]
        if idx == 0:
            original = start = window['start_raw']
            end = window['end_raw']
            tags, identity, controller = checkpoint['countries'], checkpoint['old_process'], checkpoint['country']
            pending = tags
            first = native
        else:
            pending = list(due)
            if not pending:
                raise ValueError('no player was due for the recorded private review')
        if (window['start_raw'] != start or window['end_raw'] != end or not start < native['date_raw'] <= end
                or (checkpoint['countries'], checkpoint['old_process'], checkpoint['country']) != (tags, identity, controller)):
            raise ValueError('private review segments do not share one contiguous game session')
        if row != {'number': idx, 'start_raw': start, 'end_raw': native['date_raw'], 'players_called': pending,
                   'wake': due, 'boundary_reason': native.get('boundary_reason'), 'native_run_id': native['run_id']}:
            raise ValueError('private review timeline differs from the settled native segment')
        if idx:
            facts = review.facts(path)
            for tag in pending:
                request = review.read(decisions / 'requests' / (tag + '.json'))
                if request['country'] != tag:
                    raise ValueError('private review contains a decision for another country')
                batches.setdefault(tag, []).append({
                    'start_raw': start, 'end_raw': native['date_raw'], 'reason': request['reason'],
                    'decision': request, 'actions': review.dispatches(facts, native, tag, request),
                    'segment': idx, 'wake': due[tag],
                })
        due = review.wake(window, native)
        start = native['date_raw']
        orders.extend(checkpoint['orders'])
    if (set(paths[1:]) != set((execution / 'private_reviews').glob('review_*'))
            or due or (start != end and native.get('boundary_reason') not in review.PUBLIC)):
        raise ValueError('private review schedule still has work or unexplained segments')
    rebuilt = review.completed_summary(first, native, original, end)
    rebuilt.update(opening_effects_date_raw=first['date_raw'], private_review_batches=batches)
    if rebuilt != summary:
        raise ValueError('private review aggregate differs from the verified terminal result')
    return {**checkpoint, 'execution': str(execution), 'terminal_segment': str(paths[-1]),
            'private_review_segments': len(paths), 'orders': orders}


def reattach_completed_turn(frontend, execution):
    """Load an exact, already-settled checkpoint in a different owned main-menu process."""
    return reattach_verified_checkpoint(frontend, completed_campaign_checkpoint(execution))


def reattach_verified_checkpoint(frontend, previous):
    """Load the return value of completed_campaign_checkpoint, without re-auditing it during dispatch."""
    from army_actions import army_observation
    from native_checkpoint import checkpoint_date
    from parse_save import load_save

    game = frontend.game
    identity = {'pid': game.pid, 'creation_time': game.creation_time}
    if identity == previous['old_process']:
        raise ValueError('reattachment requires a different game process lifetime')
    saved = previous['save']
    filename, country, date = saved['basename'] + '.hoi4', previous['country'], previous['date']
    path = (frontend.userdir / 'save games' / filename).resolve()
    if (path.parent != frontend.userdir / 'save games' or not path.is_file()
            or path.stat().st_size != saved['bytes'] or checkpoint_date(path) != date):
        raise ValueError('place an unchanged copy of the exact completed text save in the private userdir')
    # The filename and paused hour are not sufficient to identify the same
    # checkpoint. Check the content identity recorded when the old turn saved.
    with path.open('rb') as stream:
        if hashlib.file_digest(stream, 'sha256').hexdigest() != saved.get('sha256'):
            raise ValueError('private save is not the exact original terminal checkpoint')
    parsed = load_save(path, [country])
    if parsed.get('date') != date or parsed.get('player') != country:
        raise ValueError('terminal text save belongs to another country or hour')
    roster = {unit['id']: (unit['location'], unit['path'])
              for unit in army_observation(parsed, country)['divisions']}

    journal = Path(game.journal)
    journal.mkdir(parents=True, exist_ok=True)
    report = journal / 'reattachment.json'
    request = 'reattach-' + uuid.uuid4().hex
    record = {'schema': 'iron.native-turn-reattachment.v1', 'status': 'loading',
              'previous_turn': previous, 'new_process': identity, 'checkpoint_copy': str(path),
              'request_id': request, 'old_orders_replayed': False}
    with report.open('x', encoding='utf-8') as stream:
        json.dump(record, stream, ensure_ascii=False, indent=2)
        stream.flush()
        os.fsync(stream.fileno())

    loaded = frontend.load_and_start(filename, country, date, request_id=request)
    inventory = game.call('native_move', 'units ' + country, request_id=request + '.owned-units')
    actual = {unit['unit_id']: (unit['province'], unit['path']) for unit in inventory['units']}
    clock = game.clock(request_id=request + '.clock')['state']
    control = game.country_status(country, request_id=request + '.control')['state']
    if (loaded.get('effect_verified') is not True or inventory.get('country') != country
            or inventory.get('ok') is not True or len(actual) != len(inventory['units']) or actual != roster
            or clock.get('paused') is not True or clock.get('remaining_hours') != 0
            or control.get('paused') is not True or control.get('date_raw') != previous['date_raw']
            or control.get('played_index') != loaded['loaded_setup']['country_index']):
        raise RuntimeError('loaded checkpoint does not match the saved own divisions or settled clock; do not load again')

    record.update(status='verified', frontend=loaded, clock=clock, control=control,
                  fresh_divisions=[{key: row[key] for key in ('unit_id', 'handle', 'province', 'path')}
                                   for row in inventory['units']])
    temporary = report.with_suffix('.tmp')
    with temporary.open('x', encoding='utf-8') as stream:
        json.dump(record, stream, ensure_ascii=False, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(report)
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pid', type=int, required=True)
    parser.add_argument('--journal', type=Path, required=True)
    parser.add_argument('--countries', nargs='+')
    parser.add_argument('--expected-date')
    parser.add_argument('--observers', nargs='*', default=[])
    parser.add_argument('--reattach-completed-turn', type=Path, metavar='OLD_EXECUTION')
    parser.add_argument('--userdir', type=Path)
    parser.add_argument('--creation-time', type=int)
    args = parser.parse_args()
    if args.reattach_completed_turn:
        from native_frontend import NativeFrontend
        if (args.userdir is None or args.creation_time is None
                or args.countries is not None or args.expected_date is not None or args.observers):
            parser.error('reattachment requires --userdir and --creation-time; the completed turn supplies the country and date')
        game = NativeGame(args.pid, args.journal)
        result = reattach_completed_turn(NativeFrontend(game, args.userdir, args.creation_time),
                                         args.reattach_completed_turn)
    else:
        if not args.countries or not args.expected_date or args.userdir is not None or args.creation_time is not None:
            parser.error('--countries and --expected-date are required for player preparation')
        result = prepare_players(NativeGame(args.pid, args.journal), args.countries,
                                 expected_date=args.expected_date, observer_countries=args.observers)
        args.journal.mkdir(parents=True, exist_ok=True)
        (args.journal / 'preparation.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
