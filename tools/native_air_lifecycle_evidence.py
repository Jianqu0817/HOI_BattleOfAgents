"""Exact matching-save acceptance for split/merge; never parses or mutates a save."""
from __future__ import annotations
from collections import Counter
from copy import deepcopy
from naval_air_actions import air_wings, many, ident


def _equipment(wing):
    rows = wing.get('equipment', {}).get('equipment')
    if rows is None:
        raise ValueError('wing equipment inventory is absent')
    total = Counter()
    for row in many(rows):
        key = ident(row.get('id'))
        amount = row.get('amount')
        if type(key) is not int or type(amount) is not int or amount < 0:
            raise ValueError('invalid saved equipment identity or amount')
        total[key] += amount
    return total


def material(parsed, country):
    own = parsed['countries'][country]
    stock = own.get('production', {}).get('equipments')
    if stock is None or country not in parsed.get('strategic_air', {}):
        raise ValueError('matching save lacks complete own air or stock inventory')
    return {'date': parsed['date'], 'air': deepcopy(parsed['strategic_air'][country]),
            'stock': deepcopy(stock), 'wings': air_wings(parsed, country)}


def split_checks(before, after, country, source_id):
    x, y = material(before, country), material(after, country)
    if source_id not in x['wings'] or source_id not in y['wings']:
        raise ValueError('source wing absent')
    new = set(y['wings']) - set(x['wings'])
    checks = {'same_date': x['date'] == y['date'], 'stock_unchanged': x['stock'] == y['stock'],
              'exactly_one_new_wing': len(new) == 1,
              'original_wings_retained': set(x['wings']) <= set(y['wings']),
              'unselected_wings_unchanged': all(x['wings'][i] == y['wings'].get(i) for i in x['wings'] if i != source_id)}
    if len(new) != 1:
        return {'verified': False, 'checks': checks, 'new_wing_ids': sorted(new)}
    new_id = next(iter(new));old=x['wings'][source_id];left=y['wings'][source_id];right=y['wings'][new_id]
    original=old['wing'];a=left['wing'];b=right['wing'];expected=original['count']//2
    checks.update(same_pool=old['pool_id']==left['pool_id']==right['pool_id'],
                  same_base=old['base_id']==left['base_id']==right['base_id'],
                  exact_counts=a['count']==original['count']-expected and b['count']==expected,
                  equipment_conserved=_equipment(a)+_equipment(b)==_equipment(original),
                  manpower_conserved=a.get('manpower',0)+b.get('manpower',0)==original.get('manpower',0),
                  experience_retained=a.get('experience')==b.get('experience')==original.get('experience'))
    stripped = lambda w: {k:v for k,v in w.items() if k not in {'count','equipment','manpower'}}
    checks['source_other_fields_unchanged']=stripped(a)==stripped(original)
    return {'verified': all(checks.values()), 'checks': checks, 'new_wing_ids': [new_id],
            'equipment_before': dict(_equipment(original)),
            'equipment_after': dict(_equipment(a)+_equipment(b))}


def _wing_settings(row):
    """Save reload may clear the engine's current sortie marker, not the assigned mission."""
    wing = row['wing']
    mission = wing.get('mission')
    if not isinstance(mission, dict) or 'executing_mission' not in mission:
        return row
    return {**row, 'wing': {**wing, 'mission': {key: value for key, value in mission.items()
                                                 if key != 'executing_mission'}}}


def deploy_checks(before, after, country, state_id, wing_definition):
    original, current = material(before, country), material(after, country)
    added = set(current['wings']) - set(original['wings'])
    checks = {
        'same_date': original['date'] == current['date'],
        'exactly_one_new_wing': len(added) == 1,
        'original_wings_unchanged': all(i in current['wings'] and _wing_settings(current['wings'][i]) == _wing_settings(v)
                                        for i, v in original['wings'].items()),
        'stock_policy_unchanged': original['stock'].get('allow_zero_entries') == current['stock'].get('allow_zero_entries'),
    }
    if len(added) != 1:
        return {'verified': False, 'checks': checks, 'created_wing_ids': sorted(added)}
    new_id, = added
    row = current['wings'][new_id]
    consumed = _equipment(row['wing'])
    old_stock = _equipment({'equipment': original['stock']})
    new_stock = _equipment({'equipment': current['stock']})
    checks.update(
        target_base=row['base_state'] == state_id,
        target_wing_definition=row['definition'] == wing_definition,
        nonempty_aircraft_count=sum(consumed.values()) == row['wing']['count'] > 0,
        selected_equipment_taken_from_stock=old_stock == new_stock + consumed,
    )
    return {'verified': all(checks.values()), 'checks': checks,
            'created_wing_ids': [new_id], 'consumed_equipment': dict(consumed)}


def disband_checks(before, after, country, source_id):
    original, current = material(before, country), material(after, country)
    source = original['wings'].get(source_id)
    if source is None:
        raise ValueError('disbanded wing was not in original inventory')
    returned = _equipment(source['wing'])
    old_stock = _equipment({'equipment': original['stock']})
    new_stock = _equipment({'equipment': current['stock']})
    remaining = {wing_id: row for wing_id, row in original['wings'].items() if wing_id != source_id}
    checks = {
        'same_date': original['date'] == current['date'],
        'exact_wing_removed': (set(current['wings']) == set(remaining)
                               and all(_wing_settings(current['wings'][i]) == _wing_settings(v)
                                       for i, v in remaining.items())),
        'selected_equipment_returned_to_stock': new_stock == old_stock + returned,
        'stock_policy_unchanged': original['stock'].get('allow_zero_entries') == current['stock'].get('allow_zero_entries'),
    }
    return {'verified': all(checks.values()), 'checks': checks,
            'disbanded_wing_id': source_id, 'returned_equipment': dict(returned)}


def restored_checks(before, after, country):
    x,y=material(before,country),material(after,country)
    checks={'same_date':x['date']==y['date'], 'exact_own_air_restored':x['air']==y['air'],
            'exact_stock_restored':x['stock']==y['stock']}
    return {'verified':all(checks.values()),'checks':checks,
            'meaning':'own air and complete equipment stock restored; global ID counters are not rolled back'}
