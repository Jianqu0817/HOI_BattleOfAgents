"""Default-off formal basic recruitment domain; pure frozen contracts and effects.

Create uses the GUI's third constructor argument 0 and creates one training line.
It makes no promise about series length. Normal Remove stops a selected conveyor.
"""
from __future__ import annotations
import copy
from decimal import Decimal
import native_recruitment as sdk
from native_division_template import _saved_identity
from army_actions import many

MODULE = 'recruitment'
FLAG = 'native_recruitment'
BLOCK = 'recruitment_native'
OPERATION = 'native_recruitment_v3'
SCHEMA = 'iron.native-recruitment.v3'
CREATE = 'recruitment.create'
LOCATION = 'recruitment.location.set'
REMOVE = 'recruitment.remove'
DEPLOY = 'recruitment.deploy'
ACTIONS = {CREATE: 'create', LOCATION: 'location', REMOVE: 'remove', DEPLOY: 'deploy'}
PROPOSALS = {CREATE: {'template_handle'}, LOCATION: {'conveyor_handle', 'province_id'},
             REMOVE: {'conveyor_handle'}, DEPLOY: {'conveyor_handle'}}
FIELDS = {kind: fields | {'expected_date', 'before', 'quote'} for kind, fields in PROPOSALS.items()}


def domain(kind):
    if kind not in FIELDS: raise ValueError('Unknown recruitment action')
    return {'flag': FLAG, 'block': BLOCK, 'operation': OPERATION}


def ready(status):
    return (isinstance(status, dict) and status.get('operation') == OPERATION
            and status.get('experimental') is False
            and all(status.get(k) is True for k in ('ready', 'abi_ready', 'live_validated',
                    'normal_command_queue', 'create', 'set_location', 'remove', 'deploy')))


def enabled(block):
    return isinstance(block, dict) and block.get('enabled') is True and ready(block.get('capabilities'))


def _native(raw, tag, date_raw):
    if (not isinstance(raw, dict) or raw.get('operation') != OPERATION or raw.get('schema') != SCHEMA
            or raw.get('experimental') is not False or not isinstance(raw.get('unit_templates'), dict)):
        raise ValueError('Requires formal recruitment3 and complete controlled unit/template inventory')
    checked = sdk.state(raw, tag, date_raw)
    if set(raw['unit_templates']) != set(raw['units']): raise ValueError('Unit/template inventory is incomplete')
    templates = {t['template_handle'] for t in raw['templates']}
    if any(t is not None and t not in templates for t in raw['unit_templates'].values()):
        raise ValueError('Known native unit template is outside the advertised own pool')
    return checked


def _key(identity): return f'{identity[0]}:{identity[1]}'


def _records(rows):
    result = {}
    for row in many(rows):
        if not isinstance(row, dict): raise ValueError('Invalid complete saved inventory')
        key = _key(_saved_identity(row.get('id')))
        if key in result: raise ValueError('Duplicate saved identity')
        result[key] = copy.deepcopy(row)
    return result


def saved_ledger(parsed, tag):
    """One complete parse retains raw values; absent containers remain unknown."""
    parsed = parsed.get('parsed', parsed)
    own = parsed['countries'][tag]
    if ('division_templates' not in parsed or 'division' not in own.get('units', {})
            or not isinstance(own.get('deployment'), dict) or not isinstance(own.get('production'), dict)
            or not isinstance(own.get('experience_status'), dict) or 'manpower' not in own):
        raise ValueError('Requires complete own country_systems/logistics save parse')
    return {'date': parsed['date'], 'country': tag,
            'templates': _records([t for t in many(parsed['division_templates'].get('division_template')) if t.get('country') == tag]),
            'units': _records(own['units']['division']),
            **{key: copy.deepcopy(own[key]) for key in ('deployment', 'production', 'manpower', 'experience_status')}}


def _native_key(handle):
    value = int(sdk._handle(handle), 16)
    return _key((value >> 32, value & 0xffffffff))


def _unit_key(handle):
    # Complete observed high/low pair; this build has both saved kind 51 and 4713.
    return _native_key(handle)


def bind_saved(native, saved, tag, date_raw, saved_date_raw):
    if (not isinstance(saved, dict) or saved.get('country') != tag or saved_date_raw != date_raw
            or any(not isinstance(saved.get(k), dict) for k in ('templates', 'units', 'deployment', 'production', 'experience_status'))
            or saved.get('manpower') is None):
        raise ValueError('Requires complete matching recruitment save ledger')
    if set(saved['templates']) != {_native_key(t['template_handle']) for t in native['templates']}:
        raise ValueError('Saved/native complete template identities differ')
    if set(saved['units']) != {_unit_key(h) for h in native['units']}:
        raise ValueError('Saved/native complete division identities differ')
    external_links = {}
    for handle, template in native['unit_templates'].items():
        saved_primary = _key(_saved_identity(saved['units'][_unit_key(handle)].get('division_template_id')))
        if template is None:
            if saved_primary in saved['templates']:
                raise ValueError('Missing native primary witness for a template in the own pool')
            external_links[handle] = {'saved_primary_template_identity': saved_primary,
                'native_primary_template_handle': None, 'native_primary_template_witness': 'unknown_outside_own_template_pool'}
        elif saved_primary != _native_key(template):
            raise ValueError('Saved/native division template links differ')
    parsed = {'date': saved['date'], 'countries': {tag: {'deployment': saved['deployment']}}}
    logistics = sdk.with_saved_logistics(native, tag, date_raw, parsed, saved['date'])
    conveyors = {_native_key(r['conveyor_handle']): r for r in native['conveyors']}
    for row in many(saved['deployment'].get('military_deployment_conveyor')):
        key = _key(_saved_identity(row['id'])); current = conveyors[key]
        if _key(_saved_identity(row.get('division_template_id'))) != _native_key(current['template_handle']):
            raise ValueError('Saved/native conveyor template differs')
    return {'native': copy.deepcopy(native), 'saved': copy.deepcopy(saved), 'logistics': logistics,
            'external_unit_template_links': external_links,
            'saved_identities': {'templates': {t['template_handle']: _native_key(t['template_handle']) for t in native['templates']},
                                 'conveyors': {h: _native_key(h) for h in (r['conveyor_handle'] for r in native['conveyors'])},
                                 'units': {h: _unit_key(h) for h in native['units']}}}


def state(block, tag, date_raw=None):
    raw = block.get('state', {})
    date_raw = raw.get('date_raw') if date_raw is None else date_raw
    native = _native(raw, tag, date_raw)
    return bind_saved(native, block.get('saved'), tag, date_raw, block.get('saved_date_raw'))


def collect(call, tag, date_raw, parsed):
    return {'state': call(OPERATION, f'list {tag} {date_raw}'),
            'saved': saved_ledger(parsed, tag), 'saved_date_raw': date_raw}


def _target(kind, args): return args['template_handle'] if kind == CREATE else args['conveyor_handle']


def quote_payload(tag, kind, target, block, date_raw):
    if kind not in PROPOSALS or set(target) != PROPOSALS[kind] or not enabled(block):
        raise ValueError('Recruitment requires separate explicit opt-in and exact player target')
    raw = state(block, tag, date_raw)['native']
    return sdk.payload(raw, tag, date_raw, ACTIONS[kind], _target(kind, target),
                       location=target.get('province_id'))


def receipt_ready(receipt, kind, args=None, *, posted, quote=None):
    if (kind not in FIELDS or not isinstance(receipt, dict) or receipt.get('ok') is not True
            or receipt.get('operation') != OPERATION or receipt.get('experimental') is not False
            or receipt.get('posted') is not posted or receipt.get('action') != ACTIONS[kind]
            or any(receipt.get(k) is not True for k in ('normal_constructor_verified', 'probe_snapshot_unchanged', 'can_execute'))):
        return False
    if args is not None:
        if (receipt.get('target_handle') != _target(kind, args) or receipt.get('date_raw') != args['expected_date']
                or receipt.get('country') != args['before']['native']['country']
                or receipt.get('location') != args.get('province_id', 0)
                or receipt.get('conveyor_count_before') != len(args['before']['native']['conveyors'])):
            return False
    if quote is not None and any(receipt.get(k) != quote.get(k) for k in
            ('action', 'country', 'date_raw', 'conveyor_count_before', 'target_handle', 'location')):
        return False
    return True


def bind(kind, target, block, tag, date_raw, quote):
    quote_payload(tag, kind, target, block, date_raw)
    args = {'expected_date': date_raw, **copy.deepcopy(target), 'before': state(block, tag, date_raw), 'quote': copy.deepcopy(quote)}
    if not receipt_ready(quote, kind, args, posted=False): raise ValueError('Normal exact recruitment build was not verified')
    payload(tag, kind, args, build=True)
    return args


def payload(tag, kind, args, *, build=False):
    if kind not in FIELDS or set(args) != FIELDS[kind]: raise ValueError('Wrong recruitment action fields')
    raw = _native(args['before']['native'], tag, args['expected_date'])
    if not receipt_ready(args['quote'], kind, args, posted=False): raise ValueError('Frozen exact recruitment build changed')
    return sdk.payload(raw, tag, args['expected_date'], ACTIONS[kind], _target(kind, args),
                       location=args.get('province_id'), post=not build, quote=args['quote'])


def baseline(kind, args, current):
    payload(current['native']['country'], kind, {k: args[k] for k in FIELDS[kind]}, build=True)
    if current != args['before']: raise ValueError('Complete native and independent saved recruitment baseline changed')


def resources(kind, args):
    if kind not in FIELDS: raise ValueError('Unknown recruitment action')
    # Creation, cancellation and deployment can allocate or return actual equipment.
    return [('recruitment', None), ('equipment_inventory', None), ('army.organization', None), ('division_templates', None)]


def build_ready(receipt, kind, args): return receipt_ready(receipt, kind, args, posted=False, quote=args['quote'])


def created_identities(args, current):
    old, new = args['before']['native'], current['native']
    old_convs = {r['conveyor_handle'] for r in old['conveyors']}
    rows = [r for r in new['conveyors'] if r['conveyor_handle'] not in old_convs]
    return {'conveyor_handles': [r['conveyor_handle'] for r in rows],
            'line_handles': [line['line_handle'] for r in rows for line in r['lines']],
            'unit_handles': sorted(set(new['units']) - set(old['units']))}


def _equipment(container):
    if not isinstance(container, dict): return None
    result = {}
    for row in many(container.get('equipment')):
        if not isinstance(row, dict) or 'amount' not in row: return None
        key = _key(_saved_identity(row.get('id')))
        result[key] = result.get(key, Decimal(0)) + Decimal(str(row['amount']))
    return result


def equipment_totals(saved):
    containers = [saved['production'].get('equipments')]
    containers += [r.get('equipment') for r in saved['units'].values()]
    containers += [line.get('military_deployment', {}).get('equipment')
                   for row in many(saved['deployment'].get('military_deployment_conveyor'))
                   for line in many(row.get('military_deployment_line'))]
    total = {}
    for container in containers:
        values = _equipment(container)
        if values is None: return None
        for key, value in values.items(): total[key] = total.get(key, Decimal(0)) + value
    return {key: str(value.normalize()) for key, value in total.items() if value != 0}


def _conveyors(saved):
    return _records(saved['deployment'].get('military_deployment_conveyor'))


def _without_line_equipment(conveyor):
    result = copy.deepcopy(conveyor)
    for line in many(result.get('military_deployment_line')):
        progress = line.get('military_deployment')
        if isinstance(progress, dict): progress.pop('equipment', None)
    return result


def training_equipment_reallocation(old, new, preserved_keys):
    """Only actual line equipment may change; every other saved field is exact."""
    preserved = True
    ledger = []
    for key in sorted(preserved_keys):
        if key not in old or key not in new:
            preserved = False
            continue
        if _without_line_equipment(old[key]) != _without_line_equipment(new[key]):
            preserved = False
        old_lines = _records(old[key].get('military_deployment_line'))
        new_lines = _records(new[key].get('military_deployment_line'))
        for line_key in sorted(set(old_lines) & set(new_lines)):
            before = old_lines[line_key].get('military_deployment', {}).get('equipment')
            after = new_lines[line_key].get('military_deployment', {}).get('equipment')
            if before == after: continue
            a, b = _equipment(before), _equipment(after)
            changes = None if a is None or b is None else [
                {'equipment_saved_identity': model, 'before': str(a.get(model, Decimal(0))),
                 'after': str(b.get(model, Decimal(0))), 'delta': str(b.get(model, Decimal(0)) - a.get(model, Decimal(0)))}
                for model in sorted(set(a) | set(b)) if a.get(model, Decimal(0)) != b.get(model, Decimal(0))]
            ledger.append({'conveyor_saved_identity': key, 'line_saved_identity': line_key,
                           'equipment_before': copy.deepcopy(before), 'equipment_after': copy.deepcopy(after),
                           'model_amount_changes': changes})
    return preserved, ledger


def _deployment_other(saved):
    return {k: v for k, v in saved['deployment'].items() if k != 'military_deployment_conveyor'}


def impact(kind, args, before, current, *, after_clock=False, created_handle=None):
    if kind not in FIELDS: return {'verified': False, 'checks': {'known_action': False}}
    a, b = before['native'], current['native']
    checks = {}
    identities = created_identities(args, current) if not after_clock else created_handle
    if after_clock:
        checks['same_backend_country_and_paused'] = (a['operation'] == b['operation'] and a['country'] == b['country'] and b['paused'] is True)
        convs = {r['conveyor_handle']: r for r in b['conveyors']}
        if kind == CREATE:
            checks['created_instance_witness_required'] = isinstance(identities, dict) and len(identities.get('conveyor_handles', [])) == 1
            if checks['created_instance_witness_required']:
                row = convs.get(identities['conveyor_handles'][0], {})
                checks['same_created_line_instance_and_template'] = (row.get('template_handle') == args['template_handle']
                    and set(identities['line_handles']) <= {line['line_handle'] for line in row.get('lines', [])})
        elif kind == LOCATION:
            checks['same_conveyor_and_location'] = convs.get(args['conveyor_handle'], {}).get('location') == args['province_id']
        elif kind == REMOVE:
            checks['removed_conveyor_stays_absent'] = args['conveyor_handle'] not in convs
        elif kind == DEPLOY:
            checks['created_instance_witness_required'] = isinstance(identities, dict) and bool(identities.get('unit_handles'))
            if checks['created_instance_witness_required']:
                template = next(r['template_handle'] for r in a['conveyors'] if r['conveyor_handle'] == args['conveyor_handle'])
                checks['same_generated_division_instances_and_template'] = all(h in b['units'] and b['unit_templates'].get(h) == template for h in identities['unit_handles'])
        return {'verified': all(checks.values()), 'checks': checks, 'created_recruitment': identities,
                'scope': 'same_instances_and_requested_location_not_hourly_training_or_resources'}
    try:
        sdk.effect(a, b, a['country'], a['date_raw'], ACTIONS[kind], _target(kind, args), location=args.get('province_id'))
        checks['native_exact_action_delta'] = True
    except (ValueError, KeyError, TypeError): checks['native_exact_action_delta'] = False
    sa, sb = before['saved'], current['saved']
    checks['same_save_date'] = sa['date'] == sb['date']
    checks['complete_templates_preserved'] = sa['templates'] == sb['templates']
    checks['experience_preserved'] = sa['experience_status'] == sb['experience_status']
    checks['manpower_state_preserved'] = sa['manpower'] == sb['manpower']
    checks['other_deployment_preserved'] = _deployment_other(sa) == _deployment_other(sb)
    production_a, production_b = copy.deepcopy(sa['production']), copy.deepcopy(sb['production'])
    production_a.pop('equipments', None); production_b.pop('equipments', None)
    checks['non_stock_production_preserved'] = production_a == production_b
    totals_a, totals_b = equipment_totals(sa), equipment_totals(sb)
    equipment_known = totals_a is not None and totals_b is not None
    if equipment_known: checks['equipment_accounting'] = totals_a == totals_b
    ca, cb = _conveyors(sa), _conveyors(sb)
    target_key = _native_key(_target(kind, args))
    preserved_keys = set(ca) if kind == CREATE else set(ca) - {target_key} if kind in (REMOVE, DEPLOY) else set()
    non_equipment_preserved, reallocations = training_equipment_reallocation(ca, cb, preserved_keys)
    if kind in (CREATE, REMOVE, DEPLOY):
        checks['other_training_non_equipment_preserved'] = non_equipment_preserved
        checks['training_reallocation_exactly_accounted'] = not reallocations or (equipment_known and totals_a == totals_b)
    if kind == CREATE:
        added = set(cb) - set(ca)
        checks['saved_exact_created_conveyor'] = (len(added) == 1 and not set(ca) - set(cb)
            and non_equipment_preserved
            and added == {_native_key(h) for h in identities['conveyor_handles']})
        checks['existing_units_preserved'] = sa['units'] == sb['units']
    elif kind == REMOVE:
        checks['saved_exact_removed_conveyor'] = set(cb) == set(ca) - {target_key} and non_equipment_preserved
        checks['existing_units_preserved'] = sa['units'] == sb['units']
    elif kind == LOCATION:
        expected = copy.deepcopy(ca)
        expected[target_key]['location'] = args['province_id']
        checks['saved_exact_location'] = expected == cb
        checks['existing_units_preserved'] = sa['units'] == sb['units']
        checks['stock_preserved_for_location'] = sa['production'].get('equipments') == sb['production'].get('equipments')
    elif kind == DEPLOY:
        added = set(sb['units']) - set(sa['units'])
        checks['saved_exact_new_division_instances'] = added == {_unit_key(h) for h in identities['unit_handles']} and bool(added)
        checks['existing_units_preserved'] = all(sb['units'].get(k) == row for k, row in sa['units'].items())
        template = next(r['template_handle'] for r in a['conveyors'] if r['conveyor_handle'] == args['conveyor_handle'])
        location = ca[target_key]['location']
        checks['generated_templates_and_location'] = all(_key(_saved_identity(sb['units'][k].get('division_template_id'))) == _native_key(template)
                and sb['units'][k].get('location') == location for k in added)
        checks['unselected_saved_conveyors_preserved'] = non_equipment_preserved
        checks['selected_saved_conveyor_matches_native'] = (target_key in cb) == any(r['conveyor_handle'] == args['conveyor_handle'] for r in b['conveyors'])
    return {'verified': all(checks.values()), 'checks': checks, 'created_recruitment': identities,
            'equipment_accounting_status': 'verified_whole_stock_training_and_divisions' if equipment_known and checks.get('equipment_accounting') is True else 'unknown' if not equipment_known else 'failed',
            'equipment_conservation_verified': equipment_known and checks.get('equipment_accounting') is True,
            'equipment_before': totals_a, 'equipment_after': totals_b,
            'training_equipment_reallocation': reallocations,
            'free_manpower_total': None, 'free_manpower_status': 'unknown_saved_manpower_state_and_line_allocations_only'}


def effect(kind, args, current, *, before=None, after_clock=False, created_handle=None):
    return impact(kind, args, before or args['before'], current, after_clock=after_clock, created_handle=created_handle)['verified']


def collections(block, tag, date_raw):
    current = state(block, tag, date_raw)
    queues, lines = [], []
    for conveyor in current['logistics']['conveyors']:
        summary = {k: copy.deepcopy(v) for k, v in conveyor.items() if k != 'lines'}
        summary.update(id=conveyor['conveyor_handle'], country=tag, date_raw=date_raw,
            series_semantics='raw_amount_not_interpreted', line_count=len(conveyor['lines']),
            lines_collection='native_recruitment_lines', lines_offset=len(lines),
            normal_deploy_eligible=bool(conveyor['lines']) and all(line['normal_deploy_gate'] for line in conveyor['lines']))
        queues.append(summary)
        for line in conveyor['lines']:
            # Keep detailed allocations on demand, without repeating equipment
            # and manpower a second time under saved_progress.
            detail = {k: copy.deepcopy(v) for k, v in line.items() if k != 'saved_progress'}
            detail.update(id=line['line_handle'], conveyor_handle=conveyor['conveyor_handle'],
                          country=tag, date_raw=date_raw)
            lines.append(detail)
    return {'native_recruitment_templates': [dict(copy.deepcopy(t), id=t['template_handle'], country=tag, date_raw=date_raw,
            action=CREATE, semantics='create_one_training_line_not_a_one_division_series_promise') for t in current['native']['templates']],
            'native_recruitment': queues, 'native_recruitment_lines': lines}
