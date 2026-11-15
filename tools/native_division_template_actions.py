"""Default-off formal v3 template Duplicate/Delete contracts and frozen effects.

The v2 experimental SDK retains its original default operation and schema. This
adapter opts into v3 explicitly and contains no process or RPC calls.
"""
import copy

import native_division_template as sdk

MODULE = 'division_templates'
FLAG = 'native_division_templates'
BLOCK = 'division_templates_native'
OPERATION = 'native_division_template_v3'
SCHEMA = 'iron.native-division-template.v3'
DUPLICATE = 'division_template.duplicate'
DELETE = 'division_template.delete'
PROPOSALS = {DUPLICATE: {'template_handle'}, DELETE: {'template_handle'}}
FIELDS = {kind: fields | {'expected_date', 'before', 'quote'} for kind, fields in PROPOSALS.items()}


def domain(kind):
    if kind not in FIELDS:
        raise ValueError('Unknown template action')
    return {'flag': FLAG, 'block': BLOCK, 'operation': OPERATION}


def ready(status):
    return (isinstance(status, dict) and status.get('operation') == OPERATION
            and status.get('experimental') is False
            and all(status.get(k) is True for k in ('ready', 'abi_ready', 'live_validated',
                'normal_command_queue', 'duplicate', 'delete_unused', 'normal_engine_quote', 'exact_q15_xp')))


def enabled(block):
    return isinstance(block, dict) and block.get('enabled') is True and ready(block.get('capabilities'))


def _native(raw, tag, date_raw):
    if (not isinstance(raw, dict) or raw.get('schema') != SCHEMA
            or raw.get('operation') != OPERATION or raw.get('paused') is not True
            or raw.get('experimental') is not False):
        raise ValueError('Requires the explicit formal v3 own template state')
    legacy = copy.deepcopy(raw); legacy['schema'] = sdk.SCHEMA
    checked = sdk.state(legacy, tag, date_raw)
    checked['schema'] = SCHEMA
    return checked


def saved_ledger(parsed, tag):
    """JSON-safe complete own save invariants; labels and raw values are unchanged."""
    result = sdk._saved(parsed, tag)
    for key in ('templates', 'units'):
        result[key] = {f'{identity[0]}:{identity[1]}': row for identity, row in result[key].items()}
    return result


def collect(call, tag, date_raw, parsed):
    raw = call(OPERATION, f'list {tag} {date_raw}')
    return {'state': raw, 'saved': saved_ledger(parsed, tag), 'saved_date_raw': date_raw}


def state(block, tag, date_raw=None):
    raw = block.get('state', {})
    date_raw = raw.get('date_raw') if date_raw is None else date_raw
    native = _native(raw, tag, date_raw)
    return bind_saved(native, block.get('saved'), tag, date_raw, block.get('saved_date_raw'))


def bind_saved(native, saved, tag, date_raw, saved_date_raw):
    """Shared exact saved-ledger binding for native template lifecycle/edit."""
    if (not isinstance(saved, dict) or saved_date_raw != date_raw
            or not isinstance(saved.get('templates'), dict) or not isinstance(saved.get('units'), dict)
            or any(saved.get(key) is None for key in ('stockpile', 'manpower', 'deployment'))
            or not isinstance(saved.get('experience'), dict) or saved['experience'].get('army_experience') is None
            or len(saved['templates']) != len(native['templates'])
            or len(saved['units']) != native['unit_count']
            or sdk.saved_xp_q15(saved.get('experience', {}).get('army_experience')) != sdk.native_xp_q15(native['army_xp_raw'])):
        raise ValueError('Requires complete matching saved templates/units and exact current Q15 XP')
    # This fixed build's CReferencedDivisionTemplate reference stores the save's
    # (id,type) in high/low32. Validate the COMPLETE own pool against the independent
    # save and unit-reference ledger; never match a requested target by its name.
    identities = {}
    for row in native['templates']:
        h = int(row['template_handle'], 16); identity = (h >> 32, h & 0xffffffff)
        key = f'{identity[0]}:{identity[1]}'
        record = saved['templates'].get(key)
        references = sum(sdk._saved_identity(u.get('division_template_id')) == identity
                         for u in saved['units'].values())
        if (identity[1] != 52 or record is None or record.get('country') != tag
                or record.get('name') != row['name'] or references != row['unit_primary_references']):
            raise ValueError('Native template reference and independent saved identity/link ledger disagree')
        identities[row['template_handle']] = key
    return {'native': native, 'saved': copy.deepcopy(saved), 'saved_identities': identities}


def _legacy(raw):
    result = copy.deepcopy(raw); result['schema'] = sdk.SCHEMA
    return result


def quote_payload(tag, kind, target, block, date_raw):
    if kind not in PROPOSALS or set(target) != PROPOSALS[kind] or not enabled(block):
        raise ValueError('Template operation requires its separate explicit opt-in')
    current = state(block, tag, date_raw)
    _, text = sdk.payload(_legacy(current['native']), tag, date_raw,
                          'duplicate' if kind == DUPLICATE else 'delete', target['template_handle'])
    return OPERATION, text


def receipt_ready(receipt, kind, *, posted, template_handle=None, quote=None):
    if (kind not in FIELDS or not isinstance(receipt, dict) or receipt.get('ok') is not True
            or receipt.get('operation') != OPERATION or receipt.get('experimental') is not False
            or receipt.get('posted') is not posted
            or any(receipt.get(k) is not True for k in ('normal_constructor_verified', 'probe_snapshot_unchanged', 'can_execute'))
            or receipt.get('fixed_point_scale') != 100000
            or type(receipt.get('army_xp_cost_raw')) is not int or receipt['army_xp_cost_raw'] < 0
            or type(receipt.get('army_xp_before_raw')) is not int):
        return False
    if template_handle is not None and receipt.get('template_handle') != template_handle:
        return False
    if kind == DELETE and receipt['army_xp_cost_raw'] != 0:
        return False
    if kind == DUPLICATE and (not isinstance(receipt.get('default_duplicate_name'), str)
                              or not receipt['default_duplicate_name']):
        return False
    if quote is not None and any(receipt.get(k) != quote.get(k) for k in
            ('template_handle', 'army_xp_before_raw', 'army_xp_cost_raw', 'default_duplicate_name')):
        return False
    return True


def bind(kind, target, block, tag, date_raw, quote):
    quote_payload(tag, kind, target, block, date_raw)
    current = state(block, tag, date_raw)
    if (not receipt_ready(quote, kind, posted=False, template_handle=target['template_handle'])
            or quote['army_xp_before_raw'] != current['native']['army_xp_raw']):
        raise ValueError('Current exact template quote was not verified')
    args = {'expected_date': date_raw, **copy.deepcopy(target), 'before': current, 'quote': copy.deepcopy(quote)}
    payload(tag, kind, args, build=True)
    return args


def payload(tag, kind, args, *, build=False):
    if kind not in FIELDS or set(args) != FIELDS[kind]:
        raise ValueError('Wrong template action fields')
    raw = _native(args['before']['native'], tag, args['expected_date'])
    quote = args['quote']
    if (not receipt_ready(quote, kind, posted=False, template_handle=args['template_handle'])
            or quote['army_xp_before_raw'] != raw['army_xp_raw']):
        raise ValueError('Frozen template quote or XP changed')
    _, text = sdk.payload(_legacy(raw), tag, args['expected_date'],
                          'duplicate' if kind == DUPLICATE else 'delete', args['template_handle'],
                          post=not build, quote=quote)
    return OPERATION, text


def baseline(kind, args, current):
    payload(current['native']['country'], kind, {k: args[k] for k in FIELDS[kind]}, build=True)
    if current != args['before']:
        raise ValueError('Complete own template/XP/save baseline changed')


def resources(kind, args):
    return [('division_templates', None), ('army_experience', None)]


def _records(value):
    return {row['template_handle']: row for row in value['native']['templates']}


def created_template(args, current):
    old, new = set(_records(args['before'])), set(_records(current))
    added = new - old
    return next(iter(added)) if len(added) == 1 and old < new else None


def _immutable_native(row):
    # Delete eligibility is a derived gate (e.g. last usable template), not an
    # immutable template field. All actual names/ownership/unit links must hold.
    return {k: v for k, v in row.items() if k != 'delete_eligible'}


def impact(kind, args, before, current, *, after_clock=False, created_handle=None):
    a, b = before['native'], current['native']; old, new = _records(before), _records(current)
    target = args['template_handle']; checks = {}
    if kind == DUPLICATE:
        added = set(new) - set(old)
        actual_created = next(iter(added)) if len(added) == 1 else None
        checks['exact_native_template_delta'] = set(new) == set(old) | ({actual_created} if actual_created else set()) and actual_created is not None
        if created_handle is not None:
            checks['same_created_instance'] = actual_created == created_handle
        row = new.get(actual_created, {})
        checks['normal_default_name_owner_unused'] = (row.get('name') == args['quote']['default_duplicate_name']
            and row.get('owner_index') == old[target]['owner_index']
            and row.get('unit_primary_references') == 0 and row.get('unit_secondary_references') == 0)
        preserved = old
    elif kind == DELETE:
        actual_created = None
        checks['exact_native_template_delta'] = set(new) == set(old) - {target}
        preserved = {h: row for h, row in old.items() if h != target}
    else:
        return {'verified': False, 'checks': {'known_action': False}}
    checks['original_native_records_and_unit_count'] = (all(h in new and all(new[h].get(k) == row.get(k)
        for k in ('name', 'owner_index')) for h, row in preserved.items()) if after_clock else
        a['unit_count'] == b['unit_count'] and all(h in new and _immutable_native(row) == _immutable_native(new[h]) for h, row in preserved.items()))
    if not after_clock:
        checks['exact_q15_xp_charge'] = sdk.native_xp_q15(b['army_xp_raw']) == max(0, sdk.native_xp_q15(a['army_xp_raw']) - sdk.quoted_cost_q15(args['quote']['army_xp_cost_raw']))
        saved_a, saved_b = before['saved'], current['saved']
        checks['same_save_date'] = saved_a['date'] == saved_b['date']
        for key in ('units', 'stockpile', 'manpower', 'deployment'):
            checks['complete_saved_' + key + '_preserved'] = saved_a[key] == saved_b[key]
        ta, tb = saved_a['templates'], saved_b['templates']
        if kind == DUPLICATE:
            add = set(tb) - set(ta)
            checks['complete_saved_template_delta'] = len(add) == 1 and set(tb) == set(ta) | add and all(tb.get(i) == r for i, r in ta.items())
            if len(add) == 1:
                copied = tb[next(iter(add))]
                source = ta[before['saved_identities'][target]]
                checks['saved_source_composition'] = all(copied.get(k) == source.get(k) for k in ('regiments', 'support', 'priority', 'equipment', 'allow_new_equipment', 'allow_foreign_equipment'))
                checks['new_native_saved_identity_agree'] = current['saved_identities'].get(actual_created) == next(iter(add))
        else:
            removed = set(ta) - set(tb)
            checks['complete_saved_template_delta'] = len(removed) == 1 and set(tb) == set(ta) - removed and all(ta.get(i) == r for i, r in tb.items())
            checks['same_saved_deleted_target'] = len(removed) == 1 and next(iter(removed)) == before['saved_identities'][target]
        ea, eb = copy.deepcopy(saved_a['experience']), copy.deepcopy(saved_b['experience'])
        xa, xb = ea.pop('army_experience'), eb.pop('army_experience')
        checks['saved_exact_q15_xp'] = sdk.saved_xp_q15(xb) == max(0, sdk.saved_xp_q15(xa) - sdk.quoted_cost_q15(args['quote']['army_xp_cost_raw']))
        checks['other_xp_preserved'] = ea == eb
    else:
        checks['created_instance_witness_required'] = kind != DUPLICATE or created_handle is not None
    return {'verified': all(checks.values()), 'checks': checks, 'created_template_handle': actual_created}


def effect(kind, args, current, *, before=None, after_clock=False, created_handle=None):
    return impact(kind, args, before or args['before'], current,
                  after_clock=after_clock, created_handle=created_handle)['verified']


def collections(block, tag, date_raw):
    current = state(block, tag, date_raw)
    return {'native_division_templates': [dict(copy.deepcopy(row), id=row['template_handle'],
            country=tag, date_raw=date_raw, source='own_registered_native_template_pool',
            duplicate_xp_cost_raw=None, duplicate_quote='normal_engine_quote_at_build',
            priority_and_composition_source='matching_saved_division_templates')
            for row in current['native']['templates']]}


def build_ready(receipt, kind, args):
    return receipt_ready(receipt, kind, posted=False, template_handle=args['template_handle'], quote=args['quote'])
