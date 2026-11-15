"""Prepare an explicitly authorized player roster after loading a native game."""
from __future__ import annotations

import argparse
import json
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pid', type=int, required=True)
    parser.add_argument('--journal', type=Path, required=True)
    parser.add_argument('--countries', nargs='+', required=True)
    parser.add_argument('--expected-date', required=True)
    parser.add_argument('--observers', nargs='*', default=[])
    args = parser.parse_args()
    result = prepare_players(NativeGame(args.pid, args.journal), args.countries,
                             expected_date=args.expected_date, observer_countries=args.observers)
    args.journal.mkdir(parents=True, exist_ok=True)
    (args.journal / 'preparation.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
