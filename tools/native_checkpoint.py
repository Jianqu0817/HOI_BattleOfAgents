"""Normal native saves with a stable request identity and a checked text-save date."""
from __future__ import annotations
import json
import os
from pathlib import Path
import re
import time
import uuid


def checkpoint_date(path):
    with Path(path).open('rb') as stream:
        header = stream.read(65536)
    if not header.startswith(b'HOI4txt'):
        raise ValueError('a normal text checkpoint is required')
    match = re.search(rb'(?m)^\s*date\s*=\s*"?([0-9]+\.[0-9]+\.[0-9]+\.[0-9]+)', header)
    if not match:
        raise ValueError('checkpoint header date unavailable')
    return match.group(1).decode('ascii')


def _write(path, value, exclusive=False):
    target = path if exclusive else path.with_suffix('.tmp')
    with target.open('x' if exclusive else 'w', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    if not exclusive:
        target.replace(path)


def save_checkpoint(game, directory, save_dir, expected_date, *, timeout=15):
    """A recovery uses the same request ID, never another save mutation identity."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    record_path = directory / 'checkpoint.json'
    identity = dict(pid=game.pid, creation_time=game.creation_time, expected_date=expected_date,
                    save_dir=str(Path(save_dir).resolve()))
    if record_path.exists():
        record = json.loads(record_path.read_text(encoding='utf-8'))
        if any(record.get(key) != value for key, value in identity.items()):
            raise ValueError('checkpoint recovery process, date or directory changed')
    else:
        token = uuid.uuid4().hex
        record = dict(identity, basename='iron_event_' + token, request_id='event-save-' + token)
        _write(record_path, record, exclusive=True)
    if 'receipt' not in record:
        record['receipt'] = game.save(record['basename'], request_id=record['request_id'])
        _write(record_path, record)
    if record['receipt'].get('ok') is not True:
        raise RuntimeError('normal checkpoint save was not acknowledged')
    path = Path(save_dir) / (record['basename'] + '.hoi4')
    deadline, prior = time.monotonic() + timeout, None
    while time.monotonic() < deadline:
        stat = path.stat() if path.is_file() else None
        current = (stat.st_size, stat.st_mtime_ns) if stat else None
        if current and current[0] > 0 and current == prior:
            if checkpoint_date(path) != expected_date:
                raise ValueError('normal checkpoint belongs to another paused date')
            record.update(path=str(path.resolve()), file_verified=True, bytes=current[0])
            _write(record_path, record)
            return record
        prior = current
        time.sleep(0.1)
    raise RuntimeError('save acknowledged but matching checkpoint file unavailable; retain original request ID')
