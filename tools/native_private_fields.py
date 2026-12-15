"""Seal an explicit set of country/date-bound matching-save fields for a native action."""
import hashlib
import json
from pathlib import Path


def seal(schema, country, date, date_raw, settings, path, source_save=None):
    value = {'schema': schema, 'country': country, 'date': date, 'date_raw': date_raw, 'settings': settings}
    if source_save is not None:
        value['source_save_path'] = str(Path(source_save).resolve())
    content = json.dumps(value, sort_keys=True, separators=(',', ':')).encode('utf-8')
    path = Path(path).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_bytes() != content:
        raise ValueError('Sealed matching-save fields differ')
    if not path.exists():
        path.write_bytes(content)
    return {'schema': schema, 'country': country, 'date_raw': date_raw, 'path': str(path),
            'sha256': hashlib.sha256(content).hexdigest()}


def read(ref, schema, country, date_raw):
    expected = (schema, country, date_raw)
    identity = ('schema', 'country', 'date_raw')
    if (not isinstance(ref, dict) or set(ref) != {*identity, 'path', 'sha256'}
            or tuple(ref[k] for k in identity) != expected):
        raise ValueError('Wrong private matching-save reference')
    content = Path(ref['path']).read_bytes()
    if hashlib.sha256(content).hexdigest() != ref['sha256']:
        raise ValueError('Sealed matching-save fields changed')
    value = json.loads(content)
    if tuple(value[k] for k in identity) != expected:
        raise ValueError('Wrong private matching-save identity')
    return value
