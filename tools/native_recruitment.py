"""Pure recruitment v1 consumer; no process, RPC, save-file IO or clock access."""
from __future__ import annotations
import copy
import re
from decimal import Decimal

OPERATION = 'native_recruitment_v2'
LEGACY_OPERATION = 'native_recruitment_v1'
SCHEMA = 'iron.native-recruitment.v2'
SCHEMAS = {OPERATION: SCHEMA, LEGACY_OPERATION: 'iron.native-recruitment.v1',
           'native_recruitment_v3': 'iron.native-recruitment.v3'}


def _handle(value):
    if not isinstance(value, str) or not re.fullmatch(r'0x[0-9a-fA-F]{1,16}', value) or not int(value, 16) >> 32:
        raise ValueError('Requires an observed complete native handle')
    return value


def state(raw, country, date_raw):
    if (not isinstance(raw, dict) or raw.get('ok') is not True or raw.get('operation') not in SCHEMAS
            or raw.get('schema') != SCHEMAS.get(raw.get('operation')) or raw.get('country') != country
            or not re.fullmatch('[A-Z]{3}', country) or type(date_raw) is not int
            or raw.get('date_raw') != date_raw or raw.get('paused') is not True
            or raw.get('training_scale') != 100000
            or any(not isinstance(raw.get(k), list) for k in ('templates', 'conveyors', 'units'))):
        raise ValueError('Requires matching paused own native recruitment snapshot')
    seen = set()
    for key, field in [('templates', 'template_handle'), ('conveyors', 'conveyor_handle')]:
        for row in raw[key]:
            identity = int(_handle(row.get(field)), 16)
            if identity in seen: raise ValueError('Duplicate native inventory identity')
            seen.add(identity)
    templates = {int(t['template_handle'], 16) for t in raw['templates']}
    for row in raw['conveyors']:
        if int(_handle(row.get('template_handle')), 16) not in templates or type(row.get('location')) is not int or not isinstance(row.get('lines'), list):
            raise ValueError('Invalid own conveyor template, location or lines')
        for line in row['lines']:
            identity = int(_handle(line.get('line_handle')), 16)
            if identity in seen or type(line.get('normal_deploy_gate')) is not bool:
                raise ValueError('Invalid or duplicate native line identity/gate')
            seen.add(identity)
            for field in ('training_raw', 'max_training_raw'):
                if line.get(field) is not None and type(line[field]) is not int:
                    raise ValueError('Training retains the native fixed-point integer')
    unit_ids = [int(_handle(u), 16) for u in raw['units']]
    if len(set(unit_ids)) != len(unit_ids): raise ValueError('Duplicate unit identity')
    return copy.deepcopy(raw)


def payload(raw, country, date_raw, action, target_handle, *, location=None, post=False, quote=None):
    current = state(raw, country, date_raw)
    if action not in ('create', 'location', 'remove', 'deploy'): raise ValueError('Unknown recruitment action')
    _handle(target_handle)
    key, field = ('templates', 'template_handle') if action == 'create' else ('conveyors', 'conveyor_handle')
    matches = [r for r in current[key] if int(r[field], 16) == int(target_handle, 16)]
    if len(matches) != 1: raise ValueError('Target not in observed own inventory')
    if action == 'location':
        if type(location) is not int or location <= 0: raise ValueError('Requires a positive province; normal native gate determines legality')
    elif location is not None: raise ValueError('Location belongs only to location action')
    if action == 'deploy' and (not matches[0]['lines'] or any(not r['normal_deploy_gate'] for r in matches[0]['lines'])):
        raise ValueError('Normal deployment gate rejects at least one line')
    if post:
        expected = {'ok': True, 'operation': current['operation'], 'posted': False, 'can_execute': True,
                    'normal_constructor_verified': True, 'probe_snapshot_unchanged': True,
                    'target_handle': target_handle, 'location': location or 0,
                    'action': action, 'country': country, 'date_raw': date_raw,
                    'conveyor_count_before': len(current['conveyors'])}
        if not isinstance(quote, dict) or any(quote.get(k) != v for k, v in expected.items()):
            raise ValueError('Post requires the exact successful build for this action and snapshot')
    text = f'{"post" if post else "build"}_{action} {country} {date_raw} {len(current["conveyors"])} {target_handle}'
    if action == 'location': text += f' {location}'
    return current['operation'], text


def _many(value):
    if value is None: return []
    if isinstance(value, dict) and set(value) == {'__items__'}: return _many(value['__items__'])
    return value if isinstance(value, list) else [value]


def _saved_identity(native, saved):
    """Match an observed handle to both saved components; never mint a handle."""
    number = int(_handle(native), 16)
    return isinstance(saved, dict) and saved == {'id': number >> 32, 'type': number & 0xffffffff}


def with_saved_logistics(raw, country, date_raw, parsed, save_date):
    """Attach actual same-date saved training, manpower and equipment, preserving unknowns.

    `parsed` is the complete already-parsed save, not the cache wrapper. Root owns
    obtaining a fresh paused save. Both saved ID components must match observed
    conveyor and line handles; this function cannot produce command handles.
    """
    current = state(raw, country, date_raw)
    if not isinstance(parsed, dict) or parsed.get('date') != save_date:
        raise ValueError('Requires matching save date')
    # Engine epoch is year -5000; save calendar helper uses year 0.
    # Checked against 1939.12.13.20 -> engine raw 60793963.
    from m0_probe import save_game_hours
    if save_game_hours(save_date) + 5000 * 365 * 24 != date_raw: raise ValueError('Save date does not match native date')
    countries = parsed.get('countries', {})
    own = countries.get(country) if isinstance(countries, dict) else None
    if not isinstance(own, dict): raise ValueError('Own saved country is missing')
    deployment = own.get('deployment', {})
    saved = _many(deployment.get('military_deployment_conveyor')) if isinstance(deployment, dict) else []
    if len(saved) != len(current['conveyors']): raise ValueError('Saved/native complete conveyor inventory differs')
    for conveyor in current['conveyors']:
        matches = [s for s in saved if isinstance(s, dict) and _saved_identity(conveyor['conveyor_handle'], s.get('id'))]
        if len(matches) != 1: raise ValueError('Saved conveyor identity does not match observed native inventory')
        source = matches[0]
        if source.get('location') != conveyor['location']: raise ValueError('Saved/native deployment location differs')
        saved_lines = _many(source.get('military_deployment_line'))
        if len(saved_lines) != len(conveyor['lines']): raise ValueError('Saved/native line inventory differs')
        for line in conveyor['lines']:
            matches = [s for s in saved_lines if isinstance(s, dict) and _saved_identity(line['line_handle'], s.get('id'))]
            if len(matches) != 1: raise ValueError('Saved line identity does not match observed native inventory')
            progress = matches[0].get('military_deployment', {})
            if not isinstance(progress, dict): raise ValueError('Invalid saved deployment')
            for native, saved_key in [('training_raw', 'training'), ('max_training_raw', 'max_training')]:
                if native in line and line[native] is not None and saved_key in progress:
                    if abs(Decimal(str(progress[saved_key])) * 100000 - line[native]) > 1:
                        raise ValueError('Native/saved training mismatch')
            line['saved_progress'] = {key: copy.deepcopy(progress.get(key)) for key in
                                     ('training', 'max_training', 'army_manpower_value', 'army_manpower_need', 'max_manpower', 'equipment')}
            line['manpower'] = {key: copy.deepcopy(progress.get(key)) for key in ('army_manpower_value', 'army_manpower_need', 'max_manpower')}
            line['equipment'] = copy.deepcopy(progress.get('equipment'))
            line['logistics_source'] = 'matching_complete_save'
    return current


def effect(before, after, country, date_raw, action, target_handle, *, location=None):
    a, b = state(before, country, date_raw), state(after, country, date_raw)
    if a['templates'] != b['templates']: raise ValueError('Template inventory changed')
    old = {r['conveyor_handle']: r for r in a['conveyors']}
    new = {r['conveyor_handle']: r for r in b['conveyors']}
    added, removed = set(new) - set(old), set(old) - set(new)
    created_units = set(b['units']) - set(a['units'])
    if set(a['units']) - set(b['units']): raise ValueError('Existing divisions disappeared')
    if action == 'create':
        if len(added) != 1 or removed or created_units: raise ValueError('Expected one new conveyor and no new divisions')
        row = new[next(iter(added))]
        if row['template_handle'] != target_handle or len(row['lines']) != 1: raise ValueError('New conveyor is not one line of selected template')
        if any(new[h] != old[h] for h in old): raise ValueError('Existing recruitment changed')
        return {'effect_verified': True, 'created_conveyor_handle': row['conveyor_handle'], 'created_line_handle': row['lines'][0]['line_handle']}
    if target_handle not in old: raise ValueError('Original conveyor missing')
    if action == 'remove':
        if added or removed != {target_handle} or created_units or any(new[h] != old[h] for h in new):
            raise ValueError('Removal changed something other than selected conveyor')
    elif action == 'location':
        expected = copy.deepcopy(old); expected[target_handle]['location'] = location
        actual = copy.deepcopy(new)
        # Normal location validity can change derived deployment eligibility.
        if target_handle in actual:
            for previous, observed in zip(expected[target_handle]['lines'], actual[target_handle]['lines']):
                observed['normal_deploy_gate'] = previous['normal_deploy_gate']
        if added or removed or created_units or actual != expected: raise ValueError('Location result differs from selected change')
    elif action == 'deploy':
        if added or removed - {target_handle} or not created_units: raise ValueError('Normal deployment did not produce observed new divisions')
        if any(new[h] != old[h] for h in old if h != target_handle and h in new): raise ValueError('Unselected recruitment changed')
        template = old[target_handle]['template_handle']
        links = b.get('unit_templates')
        if not isinstance(links, dict) or any(links.get(h) != template for h in created_units):
            raise ValueError('New divisions do not match the selected conveyor template')
        if len(created_units) != len(old[target_handle]['lines']):
            raise ValueError('Expected one generated division per eligible selected line')
    else: raise ValueError('Unknown recruitment action')
    return {'effect_verified': True, 'created_unit_handles': sorted(created_units)}
