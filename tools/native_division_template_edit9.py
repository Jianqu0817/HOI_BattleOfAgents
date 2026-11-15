"""File-only consumer for edit9's normal country/slot catalog and Update.

No RPC, process, memory, save, or clock access. Previous edit4/edit5 callers and
loaded DLLs keep their original contracts.
"""
import copy
import re
from collections import Counter
from decimal import Decimal, InvalidOperation

import native_division_template as base
import native_division_template_edit as prior

OPERATION = 'native_division_template_edit_v9'
SCHEMA = 'iron.native-template-edit.v9'
GRIDS = ('regiments', 'support', 'regimental_support')


def state(raw, country, date):
    if (not isinstance(raw, dict) or raw.get('ok') is not True or raw.get('operation') != OPERATION
            or raw.get('schema') != SCHEMA or raw.get('country') != country or raw.get('date_raw') != date
            or raw.get('paused') is not True or raw.get('fixed_point_scale') != 100000
            or type(raw.get('army_xp_raw')) is not int or raw['army_xp_raw'] < 0
            or not isinstance(raw.get('templates'), list) or not isinstance(raw.get('units'), list)
            or type(raw.get('unit_count')) is not int or raw['unit_count'] != len(raw['units'])
            or not isinstance(raw.get('snapshot_guard'), str) or not raw['snapshot_guard'] or any(c.isspace() for c in raw['snapshot_guard'])):
        raise ValueError('Requires complete paused edit9 inventory and exact guard')
    identities = set()
    for row in raw['templates']:
        identity = base._handle(row.get('template_handle'))
        if identity in identities or not isinstance(row.get('name'), str) or type(row.get('owner_index')) is not int or row['owner_index'] <= 0:
            raise ValueError('Invalid own template identity')
        identities.add(identity)
        if any(type(row.get(k)) is not bool for k in ('normal_editable','normal_delete_eligible','local_edit9_scope_eligible')) or row['local_edit9_scope_eligible'] is not row['normal_editable']:
            raise ValueError('Edit9 follows normal editable, not delete eligibility')
        for g in GRIDS: prior._cells(row.get(g))
    unit_ids = set(); primary = Counter(); secondary = Counter()
    for unit in raw['units']:
        identity = base._handle(unit.get('unit_handle'))
        if identity in unit_ids: raise ValueError('Duplicate own unit identity')
        unit_ids.add(identity)
        for name, counts in (('primary_template_handle',primary),('secondary_template_handle',secondary)):
            value = unit.get(name)
            if value != '0x0': base._handle(value)
            counts[value] += 1
    for row in raw['templates']:
        h = row['template_handle']
        if row.get('unit_primary_references') != primary[h] or row.get('unit_secondary_references') != secondary[h]:
            raise ValueError('Template reference counts contradict full own unit links')
    return copy.deepcopy(raw)


def _source(raw, country, date, handle, kind, x, y):
    current = state(raw, country, date)
    base._handle(handle)
    if any(type(v) is not int for v in (kind, x, y)) or kind not in (0, 1) or not 0 <= x <= 100 or not 0 <= y <= 100:
        raise ValueError('Exact integer grid kind and cell required')
    rows = [r for r in current['templates'] if r['template_handle'] == handle]
    if len(rows) != 1 or not rows[0]['local_edit9_scope_eligible']:
        raise ValueError('Edit9 requires a normally editable own source')
    source = next((c for c in rows[0][GRIDS[kind]] if (c['x'], c['y']) == (x, y)), None)
    words = f'{country} {date} {len(current["templates"])} {handle} {current["army_xp_raw"]} {kind} {x} {y} {source["key"] if source else "-"}'
    return current, rows[0], source, words


def catalog_payload(raw, country, date, handle, kind, x, y):
    return OPERATION, 'catalog ' + _source(raw, country, date, handle, kind, x, y)[3] + ' ' + raw['snapshot_guard']


def catalog(raw, country, date, handle, kind, x, y, response):
    current, _, source, _ = _source(raw, country, date, handle, kind, x, y)
    expected = dict(ok=True, operation=OPERATION, country=country, date_raw=date,
                    template_handle=handle, army_xp_raw=current['army_xp_raw'], kind=kind, x=x, y=y,
                    source_key=source['key'] if source else '-', normal_slot_state=0 if source else 1,
                    probe_snapshot_unchanged=True, snapshot_guard=current['snapshot_guard'])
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
                or quote.get('snapshot_guard') != current['snapshot_guard'] or quote.get('template_handle') != handle or quote.get('name') != row['name'] or quote.get('edit') != edit
                or quote.get('army_xp_before_raw') != current['army_xp_raw'] or quote.get('fixed_point_scale') != 100000
                or type(quote.get('army_xp_cost_raw')) is not int or quote['army_xp_cost_raw'] < 0):
            raise ValueError('Post requires this exact draft/source/slot/XP and normal affordable Update quote')
        _draft(row, edit, quote)
        text += ' ' + str(quote['army_xp_cost_raw'])
    return OPERATION, text + ' ' + current['snapshot_guard']


def rollback_budget(raw, country, date, quote):
    current = state(raw, country, date)
    if (not isinstance(quote,dict) or quote.get('operation') != OPERATION or quote.get('ok') is not True
            or quote.get('snapshot_guard') != current['snapshot_guard'] or quote.get('reverse_quote_is_price_only') is not True
            or quote.get('army_xp_before_raw') != current['army_xp_raw']
            or any(type(quote.get(k)) is not int or quote[k] < 0 for k in ('army_xp_cost_raw','army_xp_reverse_cost_raw'))):
        raise ValueError('Verified normal forward/reverse quote for this snapshot required')
    available = base.native_xp_q15(current['army_xp_raw'])
    needed = sum(base.quoted_cost_q15(quote[k]) for k in ('army_xp_cost_raw','army_xp_reverse_cost_raw'))
    return dict(available_q15=available, roundtrip_price_q15=needed, sufficient=available >= needed,
                future_can_must_be_rechecked=True)


def native_effect(before, after, country, date, handle, quote, *, offered=None):
    edit = quote['edit']
    definition = next((r for r in (offered or {}).get('offered', []) if r['definition_id'] == edit['definition_id'] and r['key'] == edit['key']), None)
    payload(before, country, date, handle, edit['kind'], edit['x'], edit['y'], edit['action'], definition, offered=offered, post=True, quote=quote)
    a, b = state(before, country, date), state(after, country, date)
    old = {r['template_handle']: r for r in a['templates']}; new = {r['template_handle']: r for r in b['templates']}
    expected = copy.deepcopy(old)
    expected[handle].update(_draft(old[handle], edit, quote))
    return (old.keys() == new.keys() and expected == new and a['unit_count'] == b['unit_count'] and a['units'] == b['units']
        and base.native_xp_q15(b['army_xp_raw']) == max(0, base.native_xp_q15(a['army_xp_raw']) - base.quoted_cost_q15(quote['army_xp_cost_raw'])))


def _quantity(value):
    if isinstance(value, bool) or not isinstance(value, (int, float, str, Decimal)):
        raise ValueError('Exact saved quantity is unavailable')
    try: amount = Decimal(str(value))
    except InvalidOperation as error: raise ValueError('Invalid saved quantity') from error
    if not amount.is_finite() or amount < 0: raise ValueError('Invalid saved quantity')
    return amount


def _display_quantity(value):
    value = Decimal(value)
    return int(value) if value == value.to_integral_value() else str(value)


def _equipment_counts(inventory):
    if not isinstance(inventory, dict): raise ValueError('Complete saved equipment inventory required')
    result = Counter()
    for row in base.many(inventory.get('equipment')):
        if not isinstance(row, dict) or 'amount' not in row: raise ValueError('Saved equipment amount unavailable')
        result[base._saved_identity(row.get('id'))] += _quantity(row['amount'])
    return result


def equipment_ledger(before, after):
    """Exact model-level totals of every own saved division plus stockpile.

    Recruitment is a separate inventory. The caller reports deployment changes;
    this ledger does not pretend to cover an unobserved transfer into that scope.
    """
    def counts(state):
        units = Counter()
        for row in state['units'].values(): units.update(_equipment_counts(row.get('equipment')))
        return units, _equipment_counts(state['stockpile'])
    ua, sa = counts(before); ub, sb = counts(after)
    rows = []; checks = {}
    for identity in sorted(set(ua) | set(sa) | set(ub) | set(sb)):
        key = ':'.join(map(str,identity)); total_a = ua[identity] + sa[identity]; total_b = ub[identity] + sb[identity]
        checks[key] = total_a == total_b
        rows.append(dict(model_identity=list(identity), units_before=_display_quantity(ua[identity]),
            units_after=_display_quantity(ub[identity]), stockpile_before=_display_quantity(sa[identity]),
            stockpile_after=_display_quantity(sb[identity]), total_before=_display_quantity(total_a),
            total_after=_display_quantity(total_b), exact_delta=_display_quantity(total_b-total_a), conserved=checks[key]))
    return dict(scope='all_saved_own_divisions_plus_country_stockpile', unit_count_before=len(before['units']),
                unit_count_after=len(after['units']), exact_by_model_checks=checks, exact_conservation=all(checks.values()), models=rows)


def _mp_counts(value):
    if not isinstance(value, dict) or 'value' not in value: raise ValueError('Saved manpower amount unavailable')
    result = Counter()
    for row in base.many(value['value']):
        if not isinstance(row,dict) or not isinstance(row.get('tag'),str) or 'value' not in row:
            raise ValueError('Saved manpower tag/amount unavailable')
        result[row['tag']] += _quantity(row['value'])
    return result


def _actual_allocation(state):
    # Need is a requirement, not the number of people/equipment actually held.
    def deployment_allocations(value):
        if isinstance(value,dict):
            return {k:(copy.deepcopy(v) if k in ('equipment','army_manpower_value') else deployment_allocations(v))
                    for k,v in value.items() if k not in ('army_manpower_need','max_manpower','training','max_training')}
        if isinstance(value,list): return [deployment_allocations(v) for v in value]
        return value
    return dict(units={i:dict(equipment=u['equipment'],army_manpower_value=u['army_manpower']['army_manpower_value']) for i,u in state['units'].items()},
                stockpile=state['stockpile'],deployment=deployment_allocations(state['deployment']))


def manpower_ledger(before, after, affected):
    def counts(state, field):
        result = Counter()
        for row in state['units'].values():
            mp = row.get('army_manpower')
            if not isinstance(mp,dict): raise ValueError('Complete saved unit manpower required')
            result.update(_mp_counts(mp.get(field)))
        return result
    actual_a = counts(before,'army_manpower_value'); actual_b = counts(after,'army_manpower_value')
    need_a = counts(before,'army_manpower_need'); need_b = counts(after,'army_manpower_need')
    tags = sorted(set(actual_a) | set(actual_b) | set(need_a) | set(need_b))
    rows = []
    for identity in sorted(affected):
        a = before['units'][identity]['army_manpower']; b = after['units'].get(identity,{}).get('army_manpower')
        rows.append(dict(unit_identity=list(identity), before=copy.deepcopy(a), after=copy.deepcopy(b)))
    return dict(scope='all_saved_own_divisions_actual_and_need', by_tag=[dict(tag=t,
        actual_before=_display_quantity(actual_a[t]),actual_after=_display_quantity(actual_b[t]),
        actual_delta=_display_quantity(actual_b[t]-actual_a[t]),need_before=_display_quantity(need_a[t]),
        need_after=_display_quantity(need_b[t]),need_delta=_display_quantity(need_b[t]-need_a[t])) for t in tags],
        affected_units=rows, free_manpower_pool_before=None, free_manpower_pool_after=None,
        full_manpower_balance='unknown', full_manpower_balance_verified=False,
        saved_country_manpower_state_preserved=before['manpower']==after['manpower'],
        saved_country_manpower_is_free_pool=False)


def saved_effect(before, after, country, saved_identity, quote):
    a, b = base._saved(before, country), base._saved(after, country)
    identity = tuple(saved_identity); target = int(base._handle(quote.get('template_handle')), 16)
    if identity != (target >> 32, target & 0xffffffff) or identity not in a['templates'] or identity not in b['templates']:
        raise ValueError('Same saved target identity must survive normal Update')
    if quote.get('operation') != OPERATION or quote.get('ok') is not True or type(quote.get('army_xp_cost_raw')) is not int or quote['army_xp_cost_raw'] < 0:
        raise ValueError('Actual edit9 quote required')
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
    checks['same_unit_inventory'] = a['units'].keys() == b['units'].keys()
    links = lambda row: {k:v for k,v in row.items() if 'template' in k}
    checks['all_unit_template_links_preserved'] = checks['same_unit_inventory'] and all(links(a['units'][i]) == links(b['units'][i]) for i in a['units'])
    def uses_target(row):
        return any(isinstance(v,dict) and base._saved_identity(v) == identity for k,v in row.items() if 'template' in k)
    affected = {i for i,row in a['units'].items() if uses_target(row)}
    checks['unrelated_units_equipment_manpower_preserved'] = checks['same_unit_inventory'] and all(a['units'][i] == b['units'][i] for i in a['units'] if i not in affected)
    def unrelated_deployment(value):
        if value is None: return None
        result = copy.deepcopy(value)
        conveyors = base.many(result.get('military_deployment_conveyor'))
        result['military_deployment_conveyor'] = [r for r in conveyors if not uses_target(r)]
        return result
    checks['unrelated_deployment_preserved'] = unrelated_deployment(a['deployment']) == unrelated_deployment(b['deployment'])
    # Template identity/composition/price and allocation are different results.
    # Preserve raw exact changes instead of calling normal refresh a failed edit
    # or accepting unexplained equipment/manpower movement as verified.
    resource_checks = {field + '_preserved': a[field] == b[field] for field in ('units','stockpile','manpower','deployment')}
    changes = {field: dict(before=a[field], after=b[field]) for field in ('stockpile','manpower','deployment') if a[field] != b[field]}
    changes['units'] = {str(i): dict(before=a['units'].get(i),after=b['units'].get(i)) for i in set(a['units']) | set(b['units']) if a['units'].get(i) != b['units'].get(i)}
    ea, eb = copy.deepcopy(a['experience']), copy.deepcopy(b['experience'])
    xa, xb = ea.pop('army_experience'), eb.pop('army_experience')
    qa, qb = base.saved_xp_q15(xa), base.saved_xp_q15(xb)
    debit = base.quoted_cost_q15(quote['army_xp_cost_raw'])
    checks['native_before_matches_saved_q15'] = base.native_xp_q15(quote['army_xp_before_raw']) == qa
    checks['exact_q15_quoted_debit'] = qb == max(0, qa - debit)
    checks['other_xp_preserved'] = ea == eb
    equipment = equipment_ledger(a,b)
    manpower = manpower_ledger(a,b,affected)
    return dict(accepted=all(checks.values()), checks=checks, allocation_unchanged=all(resource_checks.values()), actual_allocation_changed=_actual_allocation(a)!=_actual_allocation(b), demand_state_changed=any(a['units'][i]['army_manpower']['army_manpower_need']!=b['units'].get(i,{}).get('army_manpower',{}).get('army_manpower_need') for i in a['units']), equipment_ledger=equipment, manpower_ledger=manpower, resource_checks=resource_checks, resource_changes=changes, affected_saved_units=[list(i) for i in sorted(affected)], resource_effects_verified=False, resource_verification_limits=['free_manpower_pool_not_in_saved_evidence'] + ([] if equipment['exact_conservation'] else ['division_plus_stockpile_equipment_totals_changed']), army_xp_before_saved=xa, army_xp_after_saved=xb,
                army_xp_before_q15=qa, army_xp_after_q15=qb, army_xp_debit_q15=debit, saved_identity=list(identity))


def roundtrip_effect(before, changed, restored, country, saved_identity, forward_quote, reverse_quote):
    """Separate restored composition/demand from the actual post-edit allocation."""
    forward = saved_effect(before,changed,country,saved_identity,forward_quote)
    reverse = saved_effect(changed,restored,country,saved_identity,reverse_quote)
    a = base._saved(before,country); b = base._saved(restored,country)
    links = lambda units: {i:{k:v for k,v in row.items() if 'template' in k} for i,row in units.items()}
    field = lambda state,name: {i:row['army_manpower'][name] for i,row in state['units'].items()}
    checks = dict(template_inventory_and_all_compositions_restored=a['templates']==b['templates'],
        all_unit_links_restored=links(a['units'])==links(b['units']),
        all_unit_manpower_need_restored=field(a,'army_manpower_need')==field(b,'army_manpower_need'),
        deployment_restored=a['deployment']==b['deployment'])
    allocation = dict(unit_equipment_restored={i:u['equipment'] for i,u in a['units'].items()}=={i:u['equipment'] for i,u in b['units'].items()},
        stockpile_restored=a['stockpile']==b['stockpile'],
        all_unit_actual_manpower_restored=field(a,'army_manpower_value')==field(b,'army_manpower_value'),
        saved_country_manpower_state_restored=a['manpower']==b['manpower'])
    affected = {tuple(i) for i in forward['affected_saved_units']}
    return dict(accepted=forward['accepted'] and reverse['accepted'] and all(checks.values()),
        restoration_checks=checks, actual_allocation_restoration=allocation,
        forward_template_update_accepted=forward['accepted'], reverse_template_update_accepted=reverse['accepted'],
        xp_cost_forward_raw=forward_quote['army_xp_cost_raw'],xp_cost_reverse_raw=reverse_quote['army_xp_cost_raw'],
        equipment_ledger=equipment_ledger(a,b),manpower_ledger=manpower_ledger(a,b,affected),
        resource_effects_verified=False, resource_verification_limits=['free_manpower_pool_not_in_saved_evidence'], actual_allocation_changed=_actual_allocation(a)!=_actual_allocation(b))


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
    c=sub.add_parser('verify-roundtrip')
    for name in ('before-cache','changed-cache','restored-cache','forward-quote','reverse-quote'):c.add_argument('--'+name,type=Path,required=True)
    c.add_argument('--country',required=True);c.add_argument('--saved-id',type=int,required=True);c.add_argument('--saved-type',type=int,default=52)
    args=p.parse_args();load=lambda f: json.loads(f.read_text(encoding='utf-8-sig'))
    if args.command == 'verify-roundtrip':
        result=roundtrip_effect(load(args.before_cache),load(args.changed_cache),load(args.restored_cache),args.country,(args.saved_id,args.saved_type),load(args.forward_quote),load(args.reverse_quote))
    elif args.command == 'verify':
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
