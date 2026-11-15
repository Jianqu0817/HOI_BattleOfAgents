"""File-only consumer for edit6's normal country/slot catalog and Update.

No RPC, process, memory, save, or clock access. Previous edit4/edit5 callers and
loaded DLLs keep their original contracts.
"""
import copy
import re
from collections import Counter

import native_division_template as base
import native_division_template_edit as prior

OPERATION = 'native_division_template_edit_v6'
SCHEMA = 'iron.native-template-edit.v6'
GRIDS = ('regiments', 'support', 'regimental_support')


def state(raw, country, date):
    value = copy.deepcopy(raw)
    if not isinstance(value, dict) or value.get('operation') != OPERATION or value.get('schema') != SCHEMA:
        raise ValueError('Requires edit6 inventory, not an earlier loaded module')
    for row in value.get('templates', []):
        prior._cells(row.get('regimental_support'))
        row['local_edit4_scope_eligible'] = row.pop('local_edit6_scope_eligible', None)
    value['operation'], value['schema'] = prior.OPERATION, prior.SCHEMA
    prior.state(value, country, date)
    return copy.deepcopy(raw)


def _source(raw, country, date, handle, kind, x, y):
    current = state(raw, country, date)
    base._handle(handle)
    if any(type(v) is not int for v in (kind, x, y)) or kind not in (0, 1) or not 0 <= x <= 100 or not 0 <= y <= 100:
        raise ValueError('Exact integer grid kind and cell required')
    rows = [r for r in current['templates'] if r['template_handle'] == handle]
    if len(rows) != 1 or not rows[0]['local_edit6_scope_eligible']:
        raise ValueError('Local edit6 slice requires normally deletable unused source')
    source = next((c for c in rows[0][GRIDS[kind]] if (c['x'], c['y']) == (x, y)), None)
    words = f'{country} {date} {len(current["templates"])} {handle} {current["army_xp_raw"]} {kind} {x} {y} {source["key"] if source else "-"}'
    return current, rows[0], source, words


def catalog_payload(raw, country, date, handle, kind, x, y):
    return OPERATION, 'catalog ' + _source(raw, country, date, handle, kind, x, y)[3]


def catalog(raw, country, date, handle, kind, x, y, response):
    current, _, source, _ = _source(raw, country, date, handle, kind, x, y)
    expected = dict(ok=True, operation=OPERATION, country=country, date_raw=date,
                    template_handle=handle, army_xp_raw=current['army_xp_raw'], kind=kind, x=x, y=y,
                    source_key=source['key'] if source else '-', normal_slot_state=0 if source else 1,
                    probe_snapshot_unchanged=True)
    if not isinstance(response, dict) or any(response.get(k) != v or type(response.get(k)) is not type(v) for k, v in expected.items()) or not isinstance(response.get('offered'), list):
        raise ValueError('Catalog is not this country/source/slot/XP selector probe')
    seen = set()
    for r in response['offered']:
        if (not isinstance(r, dict) or type(r.get('definition_id')) is not int or r['definition_id'] < 0
                or type(r.get('group_id')) is not int or not isinstance(r.get('key'), str)
                or not re.fullmatch(r'[A-Za-z0-9_.-]{1,128}', r['key']) or r['definition_id'] in seen):
            raise ValueError('Catalog definition identity/group is unknown or duplicated')
        seen.add(r['definition_id'])
    return copy.deepcopy(response)


def _signature(cells):
    return Counter((c['definition_id'], c['key']) for c in prior._cells(cells))


def _draft(row, edit, quote):
    kind, x, y = edit['kind'], edit['x'], edit['y']
    draft = {g: prior._cells(quote.get('draft_' + g)) for g in GRIDS}
    expected = [c for c in row[GRIDS[kind]] if (c['x'], c['y']) != (x, y)]
    if edit['action'] != 'remove':
        expected.append(dict(x=x, y=y, definition_id=edit['definition_id'], key=edit['key']))
    if _signature(draft[GRIDS[kind]]) != _signature(expected) or draft[GRIDS[1-kind]] != row[GRIDS[1-kind]]:
        raise ValueError('Quoted draft is not the exact single normal cell delta')
    third = row['regimental_support']
    if kind == 0 and edit['action'] == 'remove' and sum(c['x'] == x for c in row['regiments']) == 1:
        third = [c for c in third if c['x'] != x]
    if _signature(draft['regimental_support']) != _signature(third):
        raise ValueError('Unexpected regimental-support change beyond normal last-battalion removal')
    if kind == 1 or edit['action'] != 'remove':
        if draft['regimental_support'] != row['regimental_support']:
            raise ValueError('Unrelated third-grid coordinates changed')
    return draft


def payload(raw, country, date, handle, kind, x, y, action, definition=None, *, offered=None, post=False, quote=None):
    current, row, source, text = _source(raw, country, date, handle, kind, x, y)
    if action not in ('add', 'replace', 'remove') or ((action == 'add') == bool(source)):
        raise ValueError('Action contradicts exact known occupancy')
    if action == 'remove':
        if definition is not None:
            raise ValueError('Remove target must be empty')
        selected = dict(definition_id=0, key='-')
    else:
        choices = catalog(raw, country, date, handle, kind, x, y, offered)['offered']
        if not isinstance(definition, dict) or definition not in choices:
            raise ValueError('Definition must be an actual row offered for this country/slot')
        selected = definition
    edit = dict(kind=kind, x=x, y=y, source_key=source['key'] if source else '-', action=action,
                definition_id=selected['definition_id'], key=selected['key'])
    text = ('post ' if post else 'build ') + text + f' {action} {selected["definition_id"]} {selected["key"]}'
    if post:
        witnesses = ('normal_constructor_verified', 'normal_save_gate', 'probe_snapshot_unchanged', 'can_execute')
        if (not isinstance(quote, dict) or quote.get('ok') is not True or quote.get('operation') != OPERATION or quote.get('posted') is not False
                or any(quote.get(k) is not True for k in witnesses) or quote.get('normal_slot_state') != (0 if source else 1)
                or quote.get('template_handle') != handle or quote.get('name') != row['name'] or quote.get('edit') != edit
                or quote.get('army_xp_before_raw') != current['army_xp_raw'] or quote.get('fixed_point_scale') != 100000
                or type(quote.get('army_xp_cost_raw')) is not int or quote['army_xp_cost_raw'] < 0):
            raise ValueError('Post requires this exact draft/source/slot/XP and normal affordable Update quote')
        _draft(row, edit, quote)
        text += ' ' + str(quote['army_xp_cost_raw'])
    return OPERATION, text


def native_effect(before, after, country, date, handle, quote, *, offered=None):
    edit = quote['edit']
    definition = next((r for r in (offered or {}).get('offered', []) if r['definition_id'] == edit['definition_id'] and r['key'] == edit['key']), None)
    payload(before, country, date, handle, edit['kind'], edit['x'], edit['y'], edit['action'], definition, offered=offered, post=True, quote=quote)
    a, b = state(before, country, date), state(after, country, date)
    old = {r['template_handle']: r for r in a['templates']}; new = {r['template_handle']: r for r in b['templates']}
    expected = copy.deepcopy(old)
    expected[handle].update(_draft(old[handle], edit, quote))
    return (old.keys() == new.keys() and expected == new and a['unit_count'] == b['unit_count']
        and base.native_xp_q15(b['army_xp_raw']) == max(0, base.native_xp_q15(a['army_xp_raw']) - base.quoted_cost_q15(quote['army_xp_cost_raw'])))


def saved_effect(before, after, country, saved_identity, quote):
    a, b = base._saved(before, country), base._saved(after, country)
    identity = tuple(saved_identity); target = int(base._handle(quote.get('template_handle')), 16)
    if identity != (target >> 32, target & 0xffffffff) or identity not in a['templates'] or identity not in b['templates']:
        raise ValueError('Same saved target identity must survive normal Update')
    if quote.get('operation') != OPERATION or quote.get('ok') is not True or type(quote.get('army_xp_cost_raw')) is not int or quote['army_xp_cost_raw'] < 0:
        raise ValueError('Actual edit6 quote required')
    old = a['templates'][identity]; expected = copy.deepcopy(old); edit = quote['edit']; group = GRIDS[edit['kind']]
    def saved_cells(g):
        return [dict(x=p['x'], y=p['y'], key=k) for k, values in old.get(g, {}).items() for p in base.many(values)]
    source = [p for p in saved_cells(group) if p['x'] == edit['x'] and p['y'] == edit['y']]
    if (bool(source) != (edit['action'] != 'add') or (source and source[0]['key'] != edit['source_key'])):
        raise ValueError('Quoted exact source cell differs from independent before save')
    expected_keys = [p['key'] for p in saved_cells(group) if (p['x'],p['y']) != (edit['x'],edit['y'])]
    if edit['action'] != 'remove': expected_keys.append(edit['key'])
    if Counter(expected_keys) != Counter(c['key'] for c in prior._cells(quote.get('draft_'+group))):
        raise ValueError('Quoted draft is not the saved source single-cell delta')
    other=GRIDS[1-edit['kind']]
    if prior._support_mapping(quote.get('draft_'+other)) != old.get(other,{}):
        raise ValueError('Quoted unrelated grid differs from independent before save')
    third=saved_cells('regimental_support')
    if edit['kind']==0 and edit['action']=='remove' and sum(p['x']==edit['x'] for p in saved_cells('regiments'))==1:
        third=[p for p in third if p['x'] != edit['x']]
    if Counter(p['key'] for p in third) != Counter(c['key'] for c in prior._cells(quote.get('draft_regimental_support'))):
        raise ValueError('Quoted third-grid delta exceeds normal coupled removal')
    new_fields=copy.deepcopy(b['templates'][identity])
    grid_checks={}
    for g in GRIDS:
        expected.pop(g,None)
        actual=new_fields.pop(g,{})
        grid_checks['exact_draft_'+g] = actual == prior._support_mapping(prior._cells(quote.get('draft_'+g)))
    checks = dict(same_date=a['date'] == b['date'], same_existing_template_all_other_fields=expected == new_fields,
        same_template_inventory=set(a['templates']) == set(b['templates']), all_other_templates_preserved=all(b['templates'].get(i) == r for i,r in a['templates'].items() if i != identity), **grid_checks)
    for field in ('units','stockpile','manpower','deployment'):
        checks[field + '_preserved'] = a[field] == b[field]
    ea, eb = copy.deepcopy(a['experience']), copy.deepcopy(b['experience'])
    xa, xb = ea.pop('army_experience'), eb.pop('army_experience')
    qa, qb = base.saved_xp_q15(xa), base.saved_xp_q15(xb)
    debit = base.quoted_cost_q15(quote['army_xp_cost_raw'])
    checks['native_before_matches_saved_q15'] = base.native_xp_q15(quote['army_xp_before_raw']) == qa
    checks['exact_q15_quoted_debit'] = qb == max(0, qa - debit)
    checks['other_xp_preserved'] = ea == eb
    return dict(accepted=all(checks.values()), checks=checks, army_xp_before_saved=xa, army_xp_after_saved=xb,
                army_xp_before_q15=qa, army_xp_after_q15=qb, army_xp_debit_q15=debit, saved_identity=list(identity))


def main():
    import argparse
    import json
    from pathlib import Path
    p = argparse.ArgumentParser(description=__doc__); sub = p.add_subparsers(dest='command',required=True)
    for command in ('catalog','payload'):
        c = sub.add_parser(command); c.add_argument('--native',type=Path,required=True); c.add_argument('--country',required=True)
        c.add_argument('--date',type=int,required=True); c.add_argument('--template',required=True); c.add_argument('--kind',type=int,choices=(0,1),required=True)
        c.add_argument('--x',type=int,required=True); c.add_argument('--y',type=int,required=True)
        if command == 'payload':
            c.add_argument('--action',choices=('add','replace','remove'),required=True); c.add_argument('--catalog',type=Path)
            c.add_argument('--definition-id',type=int); c.add_argument('--key'); c.add_argument('--quote',type=Path); c.add_argument('--post',action='store_true')
    c=sub.add_parser('verify')
    for name in ('before-cache','after-cache','quote'): c.add_argument('--'+name,type=Path,required=True)
    c.add_argument('--country',required=True);c.add_argument('--saved-id',type=int,required=True);c.add_argument('--saved-type',type=int,default=52)
    args=p.parse_args();load=lambda f: json.loads(f.read_text(encoding='utf-8-sig'))
    if args.command == 'verify':
        result=saved_effect(load(args.before_cache),load(args.after_cache),args.country,(args.saved_id,args.saved_type),load(args.quote))
    else:
        values=(load(args.native),args.country,args.date,args.template,args.kind,args.x,args.y)
        if args.command == 'catalog': op,text=catalog_payload(*values)
        else:
            choices=load(args.catalog) if args.catalog else None
            selected=next((r for r in (choices or {}).get('offered',[]) if r['definition_id']==args.definition_id and r['key']==args.key),None)
            if args.action != 'remove' and selected is None: raise ValueError('Exact offered definition ID/key required')
            op,text=payload(*values,args.action,selected,offered=choices,post=args.post,quote=load(args.quote) if args.quote else None)
        result=dict(operation=op,payload=text,sent=False)
    print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__ == '__main__': main()
