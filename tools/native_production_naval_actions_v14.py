"""Experimental v14 naval lifecycle binding; independent inventory effects only."""
from __future__ import annotations

import copy
import re

MODULE = 'production_lifecycle'
OPERATION = 'native_production_lifecycle_exp_v14'
ADD, MODEL, REMOVE = 'production.line.add', 'production.line.model', 'production.line.remove'
PROPOSALS = {ADD: {'target_variant_handle', 'manufacturer_selection'}, MODEL: {'line_handle','target_variant_handle'}, REMOVE: {'line_handle'}}
_SOURCE = {'line_handle', 'expected_priority', 'expected_requested', 'expected_variant_handle'}
FIELDS = {ADD: {'expected_date', 'expected_queue_count', *PROPOSALS[ADD]},
          MODEL: {'expected_date', 'expected_queue_count', *_SOURCE, 'target_variant_handle'},
          REMOVE: {'expected_date', 'expected_queue_count', *_SOURCE}}
FEATURES = {ADD: 'naval_line_add', MODEL:'naval_model_set', REMOVE: 'naval_line_remove'}


def _int(value, minimum=0):
    if type(value) is not int or not minimum <= value <= 0x7fffffff:
        raise ValueError('production guard must be a bounded native integer')
    return value


def handle(value, native_type):
    if (not isinstance(value, str) or not re.fullmatch(r'0x[0-9a-fA-F]{1,16}', value)
            or int(value, 16) & 0xffffffff != native_type or not int(value, 16) >> 32):
        raise ValueError('production requires a complete native typed handle')
    return hex(int(value, 16))


def snapshot(raw):
    state = copy.deepcopy(raw.get('snapshot', {}))
    catalog = raw.get('catalog')
    if catalog is not None:
        if (catalog.get('ok') is not True or catalog.get('country') != state.get('country')
                or catalog.get('date_raw') != state.get('date_raw') or catalog.get('paused') is not True
                or catalog.get('complete_for_native_pool') is not True
                or not isinstance(catalog.get('models'), list)):
            raise ValueError('production catalog does not match its frozen native snapshot')
        state['models'] = copy.deepcopy(catalog['models'])
    assignments = raw.get('mios')
    if assignments is not None:
        if (assignments.get('ok') is not True or assignments.get('country') != state.get('country')
                or assignments.get('date_raw') != state.get('date_raw') or assignments.get('paused') is not True
                or assignments.get('line_inventory_known') is not True):
            raise ValueError('MIO assignment read does not match frozen production snapshot')
        state['line_assignments'] = copy.deepcopy(assignments.get('line_assignments', []))
    return state


def _one(rows, key, value):
    matches = [row for row in rows if row.get(key) == value]
    if len(matches) != 1: raise ValueError('production object is absent or ambiguous')
    return matches[0]


def bind(kind, target, state):
    if kind not in PROPOSALS or set(target) != PROPOSALS[kind]:
        raise ValueError('wrong production lifecycle proposal fields')
    if state.get('paused') is not True or state.get('played') is not True:
        raise ValueError('production lifecycle requires the current paused country')
    lines = state.get('lines', [])
    if state.get('queue_count') != len(lines): raise ValueError('incomplete production queue')
    args = {'expected_date': _int(state.get('date_raw'), 1), 'expected_queue_count': len(lines)}
    if kind != ADD:
        line_handle = handle(target['line_handle'], 57)
        line = _one(lines, 'handle', line_handle)
        if kind == MODEL:
            assignment = _one(state.get('line_assignments', []),'line_handle',line_handle)
            if assignment.get('manufacturer_known') is not True or assignment.get('manufacturer_handle') is not None:
                raise ValueError('naval model change requires a verified current no-MIO assignment')
        args.update(line_handle=line_handle, expected_priority=line['priority'],
                    expected_requested=line['requested_factories'],
                    expected_variant_handle=handle((line.get('equipment_variant') or {}).get('handle'), 70))
    if kind != REMOVE:
        variant = handle(target['target_variant_handle'], 70)
        model = _one(state.get('models', []), 'handle', variant)
        if model.get('factory_category_known') is not True or model.get('factory_category') != 'naval':
            raise ValueError('target is not a confirmed normal naval model')
        args['target_variant_handle'] = variant
        if kind == ADD:
            if target['manufacturer_selection'] != 'none': raise ValueError('only explicit no-MIO selection is supported')
            args['manufacturer_selection'] = 'none'
        elif args['expected_variant_handle'] == variant:
            raise ValueError('production model is already selected')
    payload(state['country'], kind, args, build=True)
    return args


def payload(country, kind, args, *, build=False):
    if kind not in PROPOSALS or set(args) != FIELDS[kind]: raise ValueError('wrong production lifecycle action fields')
    if not isinstance(country, str) or not re.fullmatch(r'[A-Z]{3}', country): raise ValueError('invalid country')
    date, count = _int(args['expected_date'], 1), _int(args['expected_queue_count'])
    stage = 'build' if build else 'post'
    if kind == ADD:
        target = handle(args['target_variant_handle'], 70)
        if args['manufacturer_selection'] != 'none': raise ValueError('MIO selection must explicitly be none')
        return OPERATION, f'line_add_{stage} {country} {date} {count} {target} none'
    line = handle(args['line_handle'], 57)
    old = handle(args['expected_variant_handle'], 70)
    priority, requested = _int(args['expected_priority']), _int(args['expected_requested'])
    verb = 'line_model' if kind == MODEL else 'line_remove'
    wire = f'{verb}_{stage} {country} {date} {line} {priority} {requested} {old}'
    if kind == MODEL:
        target = handle(args['target_variant_handle'], 70)
        if target == old: raise ValueError('production model is unchanged')
        wire += ' ' + target
    return OPERATION, wire


def baseline(kind, args, state):
    supplied = {key: args[key] for key in PROPOSALS[kind]}
    canonical = copy.deepcopy(args)
    for field in ('line_handle', 'expected_variant_handle', 'target_variant_handle'):
        if field in canonical: canonical[field] = handle(canonical[field], 57 if field == 'line_handle' else 70)
    if bind(kind, supplied, state) != canonical:
        raise ValueError('production lifecycle baseline changed')


def _inventory(state):
    rows = state.get('lines', [])
    result = {row['handle']: {'priority': row['priority'], 'requested': row['requested_factories'],
                             'variant': (row.get('equipment_variant') or {}).get('handle')}
              for row in rows}
    return result if len(rows) == len(result) == state.get('queue_count') else None


def created_line(args, before, after):
    if before is None: return None
    old, new = _inventory(before), _inventory(after)
    if old is None or new is None: return None
    added = set(new) - set(old)
    if len(added) != 1 or not set(old) <= set(new): return None
    identity = next(iter(added)); row = new[identity]
    if row['variant'] != args['target_variant_handle'] or int(identity, 16) & 0xffffffff != 57:
        return None
    if any(old[key] != new[key] for key in old): return None
    return identity


def effect(kind, args, state, *, before=None, after_clock=False, created_handle=None):
    current = _inventory(state)
    if current is None: return False
    if kind == ADD:
        if after_clock:
            return created_handle in current and current[created_handle]['variant'] == args['target_variant_handle']
        return len(current) == args['expected_queue_count'] + 1 and created_line(args, before, state) is not None
    line = args['line_handle']
    if after_clock:
        return line not in current if kind == REMOVE else line in current and current[line]['variant'] == args['target_variant_handle']
    old = _inventory(before) if before is not None else None
    if old is None or line not in old: return False
    if kind == MODEL:
        wanted = {**old[line], 'variant': args['target_variant_handle']}
        return current.get(line) == wanted and set(old) == set(current) and all(current[k] == old[k] for k in old if k != line)
    expected = {key: {**row, 'priority': row['priority'] - (row['priority'] > args['expected_priority'])}
                for key, row in old.items() if key != line}
    return current == expected


def model_labels(parsed, state, names):
    """Join labels only AFTER native own-GUI qualification; labels grant no permission."""
    from country_management import many, handle_key
    handles = {int(row['handle'], 16) for row in state.get('models', [])}
    labels = []
    for equipment_type, variants in parsed.get('equipments', {}).items():
        for row in many(variants):
            if not isinstance(row, dict): continue
            native_type, identity = handle_key(row.get('id'))
            if type(native_type) is int and type(identity) is int and (identity << 32 | native_type) in handles:
                labels.append({'id': hex(identity << 32 | native_type), 'type_id': equipment_type,
                               'name': row.get('name') or names.get(equipment_type)})
    return labels
