"""Normal native saves with a stable request identity and a checked checkpoint."""
from __future__ import annotations
import json
import os
from pathlib import Path
import re
import struct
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


def binary_checkpoint_identity(path):
    """Read the player and raw date prefix of this build's ordinary HOI4 binary save."""
    with Path(path).open("rb") as stream:
        header = stream.read(1024)
    if not header.startswith(b"HOI4bin"):
        raise ValueError("a normal local HOI4 binary save is required")
    offset = 7

    def take(fmt):
        nonlocal offset
        try:
            value, = struct.unpack_from(fmt, header, offset)
        except struct.error as error:
            raise ValueError("truncated normal binary save header") from error
        offset += struct.calcsize(fmt)
        return value

    def key(expected):
        if take("<H") != expected or take("<H") != 1:
            raise ValueError("unsupported normal binary save header layout")

    def string():
        nonlocal offset
        if take("<H") not in (0x000F, 0x0017):
            raise ValueError("unsupported normal binary save string type")
        size = take("<H")
        if offset + size > len(header):
            raise ValueError("truncated normal binary save string")
        result = header[offset:offset + size]
        offset += size
        return result

    # Actual top-level serialization order: player, ideology, date.
    key(0x2A35)
    player = string()
    key(0x2E3E)
    string()
    key(0x284A)
    if take("<H") != 0x000C:
        raise ValueError("unsupported normal binary save date type")
    date_raw = take("<i")
    if not re.fullmatch(rb"[A-Z0-9]{3}", player) or date_raw <= 0:
        raise ValueError("normal binary save player or date is unavailable")
    return {"tag": player.decode("ascii"), "date_raw": date_raw}


def _write(path, value, exclusive=False):
    target = path if exclusive else path.with_suffix('.tmp')
    with target.open('x' if exclusive else 'w', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    if not exclusive:
        target.replace(path)


def save_checkpoint(game, directory, save_dir, expected_date, *, timeout=15, expected_binary=None):
    """A recovery uses the same request ID, never another save mutation identity."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    record_path = directory / 'checkpoint.json'
    identity = dict(pid=game.pid, creation_time=game.creation_time, expected_date=expected_date,
                    save_dir=str(Path(save_dir).resolve()))
    if expected_binary is not None:
        identity["expected_binary"] = expected_binary
    if record_path.exists():
        record = json.loads(record_path.read_text(encoding='utf-8'))
        if (any(record.get(key) != value for key, value in identity.items())
                or record.get("expected_binary") != expected_binary):
            raise ValueError('checkpoint recovery process, date, directory or format changed')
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
            if expected_binary is not None:
                if binary_checkpoint_identity(path) != expected_binary:
                    raise ValueError('normal binary checkpoint has another player or paused date')
            elif checkpoint_date(path) != expected_date:
                raise ValueError('normal checkpoint belongs to another paused date')
            record.update(path=str(path.resolve()), file_verified=True, bytes=current[0])
            _write(record_path, record)
            return record
        prior = current
        time.sleep(0.1)
    raise RuntimeError('save acknowledged but matching checkpoint file unavailable; retain original request ID')
