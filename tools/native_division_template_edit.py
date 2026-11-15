"""Pure consumer for experimental edit4 normal support removal and Update.

This first slice operates on the explicitly advertised normally-deletable unused
subset. Engine source/slot/Save/Can qualifications remain independent gates.
No process, game, RPC, save or clock access lives in this module.
"""
import copy
import re

import native_division_template as base

OPERATION = 'native_division_template_edit_v4'
SCHEMA = 'iron.native-template-edit.v4'


def _cells(values):
    if not isinstance(values, list):
        raise ValueError('Active slot inventory is unknown')
    seen = set()
    for row in values:
        if (not isinstance(row, dict) or any(type(row.get(k)) is not int or row[k] < 0 for k in ('x', 'y', 'definition_id'))
                or not isinstance(row.get('key'), str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,128}', row['key'])
                or (row['x'], row['y']) in seen):
            raise ValueError('Invalid or duplicate exact active slot/definition')
        seen.add((row['x'], row['y']))
    return copy.deepcopy(values)


def state(raw, country, date_raw):
    if (not isinstance(raw, dict) or raw.get('ok') is not True or raw.get('operation') != OPERATION
            or raw.get('schema') != SCHEMA or raw.get('country') != country or raw.get('paused') is not True
            or type(date_raw) is not int or raw.get('date_raw') != date_raw or raw.get('fixed_point_scale') != 100000
            or type(raw.get('army_xp_raw')) is not int or raw['army_xp_raw'] < 0
            or type(raw.get('unit_count')) is not int or raw['unit_count'] < 0 or not isinstance(raw.get('templates'), list)):
        raise ValueError('Requires matching paused own edit4 snapshot')
    seen = set()
    for row in raw['templates']:
        identity = int(base._handle(row.get('template_handle')), 16)
        if (identity in seen or not isinstance(row.get('name'), str) or type(row.get('owner_index')) is not int
                or row['owner_index'] <= 0 or any(type(row.get(k)) is not bool for k in
                    ('normal_editable', 'normal_delete_eligible', 'local_edit4_scope_eligible'))
                or any(type(row.get(k)) is not int or row[k] < 0 for k in ('unit_primary_references', 'unit_secondary_references'))):
            raise ValueError('Invalid own template identity or qualification')
        _cells(row.get('regiments')); _cells(row.get('support')); seen.add(identity)
        expected_scope = row['normal_editable'] and row['normal_delete_eligible'] and not row['unit_primary_references'] and not row['unit_secondary_references']
        if row['local_edit4_scope_eligible'] is not expected_scope:
            raise ValueError('Local first-slice scope contradicts its separate engine witnesses')
    return copy.deepcopy(raw)


def remove_support_payload(raw, country, date_raw, template_handle, x, y, *, post=False, quote=None):
    current = state(raw, country, date_raw)
    base._handle(template_handle)
    targets = [r for r in current['templates'] if int(r['template_handle'], 16) == int(template_handle, 16)]
    if len(targets) != 1 or targets[0]['local_edit4_scope_eligible'] is not True:
        raise ValueError('First slice requires the advertised normally-deletable unused target')
    if type(x) is not int or type(y) is not int:
        raise ValueError('Slot coordinates must be integers from this inventory')
    row = targets[0]; selected = [s for s in row['support'] if s['x'] == x and s['y'] == y]
    if len(selected) != 1:
        raise ValueError('Exact active support slot is absent')
    selected = selected[0]
    text = f'{"post" if post else "build"}_remove_support {country} {date_raw} {len(current["templates"])} {template_handle} {current["army_xp_raw"]} {x} {y} {selected["key"]}'
    if post:
        if (not isinstance(quote, dict) or quote.get('ok') is not True or quote.get('operation') != OPERATION
                or quote.get('posted') is not False or any(quote.get(k) is not True for k in
                    ('normal_constructor_verified', 'normal_save_gate', 'probe_snapshot_unchanged', 'can_execute'))
                or quote.get('normal_slot_state') != 0 or quote.get('template_handle') != template_handle
                or quote.get('name') != row['name'] or quote.get('army_xp_before_raw') != current['army_xp_raw']
                or quote.get('fixed_point_scale') != 100000 or type(quote.get('army_xp_cost_raw')) is not int
                or quote['army_xp_cost_raw'] < 0 or quote.get('removed_support') != {k: selected[k] for k in ('x', 'y', 'key')}):
            raise ValueError('Post requires this source/slot/XP and its verified normal Update quote')
        remaining = _cells(quote.get('draft_support'))
        expected = [s for s in row['support'] if s != selected]
        if [(s['key'], s['definition_id']) for s in remaining] != [(s['key'], s['definition_id']) for s in expected]:
            raise ValueError('Quoted normal draft is not exactly this support removal')
        text += ' ' + str(quote['army_xp_cost_raw'])
    return OPERATION, text


def _support_mapping(cells):
    grouped = {}
    for row in _cells(cells):
        grouped.setdefault(row['key'], []).append({'x': row['x'], 'y': row['y']})
    return {key: rows[0] if len(rows) == 1 else rows for key, rows in grouped.items()}


def saved_effect(before, after, country, saved_identity, quote):
    """Same template identity, only advertised support delta, exact real XP debit.

    All other original templates, unit links/equipment/manpower, stock, saved MP
    and recruitment must remain exactly unchanged for this unused-template slice.
    """
    return saved_ledger_effect(base._saved(before, country), base._saved(after, country), saved_identity, quote)


def saved_ledger_effect(a, b, saved_identity, quote, *, operation=OPERATION):
    """Reuse the same verified field contract from an already parsed ledger."""
    if (not isinstance(quote, dict) or quote.get('ok') is not True or quote.get('operation') != operation
            or type(quote.get('army_xp_cost_raw')) is not int or quote['army_xp_cost_raw'] < 0):
        raise ValueError('Exact native edit quote required')
    identity = tuple(saved_identity)
    target = int(base._handle(quote.get('template_handle')), 16)
    if identity != (target >> 32, target & 0xffffffff):
        raise ValueError('Quoted fixed-build template reference differs from the saved identity')
    if identity not in a['templates'] or identity not in b['templates']:
        raise ValueError('Same existing saved template identity must survive Update')
    old, new = a['templates'][identity], b['templates'][identity]
    removed = quote['removed_support']
    expected = copy.deepcopy(old)
    original_support = expected.get('support', {})
    locations = [(key, p.get('x'), p.get('y')) for key, values in original_support.items() for p in base.many(values)]
    if (removed['key'], removed['x'], removed['y']) not in locations:
        raise ValueError('Quoted source slot is absent from independent before save')
    expected_support = _support_mapping(quote['draft_support'])
    expected.pop('support', None)
    new_without_support = copy.deepcopy(new); new_without_support.pop('support', None)
    checks = {'same_date': a['date'] == b['date'], 'same_template_identity_and_all_other_fields': expected == new_without_support,
              'exact_normal_draft_support': new.get('support', {}) == expected_support,
              'same_template_inventory_no_create_or_delete': set(a['templates']) == set(b['templates']),
              'all_other_templates_preserved': all(b['templates'].get(i) == row for i, row in a['templates'].items() if i != identity),
              'all_unit_template_links_equipment_manpower_preserved': a['units'] == b['units'],
              'stockpile_preserved': a['stockpile'] == b['stockpile'], 'saved_manpower_state_preserved': a['manpower'] == b['manpower'],
              'recruitment_preserved': a['deployment'] == b['deployment']}
    ea, eb = copy.deepcopy(a['experience']), copy.deepcopy(b['experience'])
    xa, xb = ea.pop('army_experience'), eb.pop('army_experience')
    qa, qb = base.saved_xp_q15(xa), base.saved_xp_q15(xb)
    debit = base.quoted_cost_q15(quote['army_xp_cost_raw'])
    checks['native_quote_matches_exact_before_xp'] = base.native_xp_q15(quote['army_xp_before_raw']) == qa
    checks['exact_normal_xp_debit'] = qb == max(0, qa - debit)
    checks['other_xp_state_preserved'] = ea == eb
    return {'accepted': all(checks.values()), 'checks': checks, 'saved_identity': list(identity),
            'army_xp_cost_raw': quote['army_xp_cost_raw'], 'army_xp_before_saved': xa, 'army_xp_after_saved': xb,
            'army_xp_before_q15': qa, 'army_xp_after_q15': qb, 'army_xp_debit_q15': debit,
            'manpower_evidence': 'all_saved_units_and_saved_state_not_live_available_total'}


def native_effect(before, after, country, date_raw, template_handle, quote):
    removed = quote['removed_support']
    remove_support_payload(before, country, date_raw, template_handle, removed['x'], removed['y'], post=True, quote=quote)
    old, new = state(before, country, date_raw), state(after, country, date_raw)
    original = {r['template_handle']: r for r in old['templates']}; current = {r['template_handle']: r for r in new['templates']}
    if template_handle not in original or template_handle not in current:
        return False
    expected = copy.deepcopy(original[template_handle]); expected['support'] = copy.deepcopy(quote['draft_support'])
    return (set(original) == set(current) and old['unit_count'] == new['unit_count']
        and all(current.get(i) == (expected if i == template_handle else row) for i, row in original.items())
        and base.native_xp_q15(new['army_xp_raw']) == max(0, base.native_xp_q15(old['army_xp_raw']) - base.quoted_cost_q15(quote['army_xp_cost_raw'])))


def main():
    """File-only payload/effect consumer. It never sends its printed payload."""
    import argparse
    import json
    from pathlib import Path
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    wire = commands.add_parser('payload')
    wire.add_argument('--native', type=Path, required=True)
    wire.add_argument('--country', required=True); wire.add_argument('--date', type=int, required=True)
    wire.add_argument('--template', required=True); wire.add_argument('--x', type=int, required=True); wire.add_argument('--y', type=int, required=True)
    wire.add_argument('--post', action='store_true'); wire.add_argument('--quote', type=Path)
    effect = commands.add_parser('verify')
    for name in ('before-cache', 'after-cache', 'quote'):
        effect.add_argument('--' + name, type=Path, required=True)
    effect.add_argument('--country', required=True); effect.add_argument('--saved-id', type=int, required=True)
    effect.add_argument('--saved-type', type=int, default=52)
    args = parser.parse_args()
    load = lambda path: json.loads(path.read_text(encoding='utf-8-sig'))
    if args.command == 'payload':
        operation, payload = remove_support_payload(load(args.native), args.country, args.date, args.template, args.x, args.y,
                                                     post=args.post, quote=load(args.quote) if args.quote else None)
        result = {'operation': operation, 'payload': payload, 'sent': False}
    else:
        result = saved_effect(load(args.before_cache), load(args.after_cache), args.country,
                              (args.saved_id, args.saved_type), load(args.quote))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__': main()
