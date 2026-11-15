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


def restored_checks(before, after, country):
    x,y=material(before,country),material(after,country)
    checks={'same_date':x['date']==y['date'], 'exact_own_air_restored':x['air']==y['air'],
            'exact_stock_restored':x['stock']==y['stock']}
    return {'verified':all(checks.values()),'checks':checks,
            'meaning':'own air and complete equipment stock restored; global ID counters are not rolled back'}
