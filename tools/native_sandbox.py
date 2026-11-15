"""Prepare a separate HOI4 user directory from an explicit save; never touch a game.

Launch separately with ``hoi4.exe -userdir=ABSOLUTE_USERDIR -continuelastsave``.
Native module registration, directory-probe save and paused-date checks must still
be observed before any test orders. A copied directory is not proof of isolation.
"""
from __future__ import annotations

import argparse
from datetime import datetime
import json
from pathlib import Path
import re
import shutil

ROOT = Path(__file__).resolve().parents[1]


def prepare_sandbox(destination, source_userdir, source_save, *, workspace=ROOT):
    destination = Path(destination).resolve()
    source_userdir, source_save = Path(source_userdir).resolve(), Path(source_save).resolve()
    runs = (Path(workspace).resolve() / 'runs').resolve()
    if not destination.is_relative_to(runs) or destination == runs:
        raise ValueError('sandbox must be a new directory under this workspace runs/')
    if destination == source_userdir or destination.is_relative_to(source_userdir):
        raise ValueError('sandbox cannot be inside the original user directory')
    if destination.exists():
        raise FileExistsError('preserve existing sandbox and choose a fresh destination')
    if not source_save.is_file() or not source_userdir.is_dir():
        raise ValueError('an existing source save and user directory are required')
    # Require a readable matching-save route; no binary-to-text conversion is attempted.
    with source_save.open('rb') as stream:
        if stream.read(7) != b'HOI4txt':
            raise ValueError('sandbox source must be an explicit HOI4 text save')
    load_path = source_userdir / 'dlc_load.json'
    load = json.loads(load_path.read_text(encoding='utf-8-sig'))
    if not isinstance(load, dict) or not isinstance(load.get('enabled_mods', []), list):
        raise ValueError('invalid source playset')
    descriptors = []
    for i, value in enumerate(load.get('enabled_mods', [])):
        if not isinstance(value, str):
            raise ValueError('mod descriptor path must be text')
        source = (source_userdir / value).resolve()
        text = source.read_text(encoding='utf-8-sig')
        locations = list(re.finditer(r'(?m)^([ \t]*(?:path|archive)[ \t]*=[ \t]*)"([^"\r\n]+)"[ \t]*\r?$', text))
        if not locations:
            raise ValueError('enabled mod has no explicit path/archive: ' + str(source))
        # Paths belong to the original playset, not the new private userdir.
        for match in reversed(locations):
            target = (source_userdir / match.group(2)).resolve()
            if not target.exists():
                raise ValueError('mod content path is missing: ' + str(target))
            replacement = match.group(1) + '"' + target.as_posix() + '"'
            text = text[:match.start()] + replacement + text[match.end():]
        descriptors.append((f'mod/{i:03d}_{source.name}', text))
    destination.mkdir(parents=True, exist_ok=False)
    saves, mods = destination / 'save games', destination / 'mod'
    saves.mkdir(); mods.mkdir()
    for name in ('settings.txt', 'pdx_settings.txt', 'pdx_settings.json'):
        source = source_userdir / name
        if source.is_file():
            shutil.copy2(source, destination / name)
    for relative, text in descriptors:
        (destination / relative).write_text(text, encoding='utf-8')
    private_load = {**load, 'enabled_mods': [p for p, _ in descriptors]}
    (destination / 'dlc_load.json').write_text(json.dumps(private_load, ensure_ascii=False, indent=2), encoding='utf-8')
    # DLC signatures are runtime/Steam-owned. Do not copy account signatures or credentials.
    target_save = saves / 'IRON_sandbox_start.hoi4'
    shutil.copy2(source_save, target_save)
    continuation = source_userdir / 'continue_game.json'
    prior = json.loads(continuation.read_text(encoding='utf-8-sig')) if continuation.is_file() else {}
    (destination / 'continue_game.json').write_text(json.dumps({
        'title': 'IRON isolated interface validation', 'desc': '',
        'date': prior.get('date') or datetime.now().ctime() + '\n',
        'filename': target_save.name, 'is_remote': False}, ensure_ascii=False, indent=2), encoding='utf-8')
    record = {'schema': 'iron.native-sandbox.v1', 'source_userdir': str(source_userdir),
              'source_save': str(source_save), 'userdir': str(destination),
              'save': str(target_save), 'source_bytes': source_save.stat().st_size,
              'enabled_mods': private_load['enabled_mods'], 'launched': False,
              'isolation_verified': False,
              'required_before_writes': ['explicit_owned_pid_and_creation_time', 'native_registration',
                                         'paused_checkpoint_date', 'save_created_only_in_private_userdir']}
    (destination.parent / (destination.name + '.sandbox.json')).write_text(
        json.dumps(record, ensure_ascii=False, indent=2), encoding='utf-8')
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--destination', type=Path, required=True)
    parser.add_argument('--source-userdir', type=Path, required=True)
    parser.add_argument('--source-save', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(prepare_sandbox(args.destination, args.source_userdir, args.source_save), ensure_ascii=False))


if __name__ == '__main__':
    main()
