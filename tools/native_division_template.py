"""Pure SDK for the experimental native template Duplicate/Delete closed loop.

No process, RPC, injection or clock operations live here. The owner of the live
clone supplies native records and independently captured matching parsed saves.
"""
from __future__ import annotations

import copy
from decimal import Decimal
import re

from army_actions import many

OPERATION = 'native_division_template_v2'
SCHEMA = 'iron.native-division-template.v2'


def saved_xp_q15(value):
    """Recover the exact engine integer from the save's five decimal places."""
    return int((Decimal(str(value)) * 32768).to_integral_value())


def native_xp_q15(raw):
    """Invert the witnessed Q15-to-1e5 serialization without changing its raw value."""
    if type(raw) is not int:
        raise ValueError('Native XP must retain its integer 1e5 representation')
    return int((Decimal(raw) * 32768 / 100000).to_integral_value())


def quoted_cost_q15(raw):
    """Create Exec negates the 1e5 price then converts toward zero to Q15."""
    if type(raw) is not int or raw < 0:
        raise ValueError('Invalid exact native XP quote')
    return raw * 32768 // 100000


def _handle(value):
    if (not isinstance(value, str) or not re.fullmatch(r'0x[0-9a-fA-F]{1,16}', value)
            or int(value, 16) >> 32 == 0):
        raise ValueError('Expected a generation-bearing native template handle')
    return value


def state(raw, country, date_raw):
    if (not isinstance(raw, dict) or raw.get('ok') is not True or raw.get('schema') != SCHEMA
            or raw.get('country') != country or type(date_raw) is not int or date_raw <= 0
            or raw.get('date_raw') != date_raw or type(raw.get('date_raw')) is not int
            or type(raw.get('unit_count')) is not int or raw['unit_count'] < 0
            or type(raw.get('army_xp_raw')) is not int or raw.get('fixed_point_scale') != 100000
            or not isinstance(raw.get('templates'), list)):
        raise ValueError('Native template country/date/schema or inventory mismatch')
    seen = set()
    for row in raw['templates']:
        if not isinstance(row, dict):
            raise ValueError('Invalid native template row')
        identity = int(_handle(row.get('template_handle')), 16)
        if identity in seen:
            raise ValueError('Duplicate native template identity')
        seen.add(identity)
        if (not isinstance(row.get('name'), str) or type(row.get('owner_index')) is not int
                or row['owner_index'] <= 0 or type(row.get('delete_eligible')) is not bool
                or any(type(row.get(k)) is not int or row[k] < 0
                       for k in ('unit_primary_references', 'unit_secondary_references'))):
            raise ValueError('Invalid native template identity or eligibility')
    return copy.deepcopy(raw)


def payload(raw, country, date_raw, kind, template_handle, *, post=False, quote=None):
    """A Post duplicate must carry the actual native build receipt, including 0 cost."""
    current = state(raw, country, date_raw)
    _handle(template_handle)
    target = next((r for r in current['templates']
                   if int(r['template_handle'], 16) == int(template_handle, 16)), None)
    if target is None:
        raise ValueError('Target is not in the own native template inventory')
    if kind not in ('duplicate', 'delete'):
        raise ValueError('Only duplicate and delete are implemented')
    if kind == 'delete' and target['delete_eligible'] is not True:
        raise ValueError('Normal engine delete eligibility rejected')
    text = f'{"post" if post else "build"}_{kind} {country} {date_raw} {len(current["templates"])} {template_handle}'
    if post and kind == 'duplicate':
        if (not isinstance(quote, dict) or quote.get('ok') is not True
                or quote.get('posted') is not False or quote.get('can_execute') is not True
                or quote.get('normal_constructor_verified') is not True
                or quote.get('probe_snapshot_unchanged') is not True
                or int(_handle(quote.get('template_handle')), 16) != int(template_handle, 16)
                or quote.get('fixed_point_scale') != 100000
                or type(quote.get('army_xp_cost_raw')) is not int or quote['army_xp_cost_raw'] < 0
                or quote.get('army_xp_before_raw') != current['army_xp_raw']):
            raise ValueError('Post requires the current successful exact native quote')
        text += ' ' + str(quote['army_xp_cost_raw'])
    return OPERATION, text


def new_template(before, after, country, before_date, after_date):
    """Locate the actual new handle by inventory difference, never by predicted ID."""
    old = state(before, country, before_date)
    new = state(after, country, after_date)
    old_ids = {int(row['template_handle'], 16) for row in old['templates']}
    new_ids = {int(row['template_handle'], 16) for row in new['templates']}
    added = [row for row in new['templates'] if int(row['template_handle'], 16) not in old_ids]
    if not old_ids < new_ids or len(added) != 1 or len(new_ids) != len(old_ids) + 1:
        raise ValueError('Expected exactly one added native template and no removal')
    row = added[0]
    if row['unit_primary_references'] or row['unit_secondary_references']:
        raise ValueError('The new template unexpectedly has unit references')
    return copy.deepcopy(row)


def _saved_identity(value):
    rows = many(value)
    if (not rows or any(not isinstance(row, dict) or type(row.get('id')) is not int
                        or type(row.get('type')) is not int for row in rows)):
        raise ValueError('Saved identity is unavailable')
    identities = {(row['id'], row['type']) for row in rows}
    if len(identities) != 1:
        raise ValueError('Saved identity aliases conflict')
    return next(iter(identities))


def _saved(parsed, country):
    parsed = parsed.get('parsed', parsed)
    own = parsed['countries'][country]
    if 'division_templates' not in parsed or 'division' not in own.get('units', {}):
        raise ValueError('Complete saved template and unit inventories are required')
    templates = {}
    for row in many(parsed['division_templates'].get('division_template')):
        if row.get('country') == country:
            identity = _saved_identity(row.get('id'))
            if identity in templates:
                raise ValueError('Duplicate saved template identity')
            templates[identity] = copy.deepcopy(row)
    units = {}
    raw_units = many(own['units']['division'])
    for row in raw_units:
        identity = _saved_identity(row.get('id'))
        if identity in units:
            raise ValueError('Duplicate saved unit identity')
        # Preserve every saved template link plus the real equipment and MP state.
        units[identity] = {k: copy.deepcopy(v) for k, v in row.items()
                           if 'template' in k or k in ('equipment', 'army_manpower')}
    stockpile = own.get('production', {}).get('equipments')
    manpower = own.get('manpower')
    experience = own.get('experience_status')
    if stockpile is None or manpower is None or not isinstance(experience, dict) or 'army_experience' not in experience:
        raise ValueError('Stockpile, saved manpower state or army XP is unknown')
    return {'date': parsed['date'], 'templates': templates, 'units': units,
            'stockpile': copy.deepcopy(stockpile), 'manpower': copy.deepcopy(manpower),
            'deployment': copy.deepcopy(own.get('deployment')),
            'experience': copy.deepcopy(experience)}


def saved_effect(before, after, country, kind, source_id, *, created_id=None, xp_cost_raw=0):
    """Independent same-date save acceptance; unknown data cannot count as empty.

    IDs are the save's (id, type) pair, not the native handle bits. Root associates
    the single new save record with the independently discovered native row.
    `manpower` is the exact saved state, not a claim about a live UI total.
    """
    if kind not in ('duplicate', 'delete') or type(xp_cost_raw) is not int or xp_cost_raw < 0:
        raise ValueError('Invalid lifecycle action or exact XP cost')
    if kind == 'delete' and xp_cost_raw:
        raise ValueError('Delete does not refund previously spent duplicate XP')
    old, new = _saved(before, country), _saved(after, country)
    source_id = tuple(source_id)
    checks = {'same_date': old['date'] == new['date'],
              'all_unit_template_links_equipment_manpower_preserved': old['units'] == new['units'],
              'stockpile_preserved': old['stockpile'] == new['stockpile'],
              'saved_manpower_state_preserved': old['manpower'] == new['manpower'],
              'recruitment_preserved': old['deployment'] == new['deployment']}
    desired = copy.deepcopy(old['templates'])
    if source_id not in desired:
        raise ValueError('Source saved template identity is missing')
    if kind == 'duplicate':
        if created_id is None:
            added = set(new['templates']) - set(desired)
            if len(added) != 1:
                raise ValueError('Expected exactly one new saved template')
            created_id = next(iter(added))
        created_id = tuple(created_id)
        if created_id in desired or created_id not in new['templates']:
            raise ValueError('Created saved template identity is invalid')
        created = new['templates'][created_id]
        composition = ('regiments', 'support', 'priority', 'allow_new_equipment', 'allow_foreign_equipment', 'equipment')
        checks['copied_composition_and_equipment_policy'] = all(created.get(k) == desired[source_id].get(k) for k in composition)
        desired[created_id] = created
    else:
        del desired[source_id]
    checks['exact_template_delta_originals_preserved'] = desired == new['templates']
    old_xp = copy.deepcopy(old['experience']); new_xp = copy.deepcopy(new['experience'])
    a = old_xp.pop('army_experience'); b = new_xp.pop('army_experience')
    a_q15, b_q15 = saved_xp_q15(a), saved_xp_q15(b)
    debit_q15 = quoted_cost_q15(xp_cost_raw)
    checks['normal_quoted_army_xp_debit'] = b_q15 == max(0, a_q15 - debit_q15)
    checks['other_experience_state_preserved'] = old_xp == new_xp
    return {'accepted': all(checks.values()), 'checks': checks,
            'created_saved_identity': list(created_id) if created_id is not None else None,
            'army_xp_cost_raw': xp_cost_raw,
            'army_xp_before_saved': a, 'army_xp_after_saved': b,
            'army_xp_before_q15': a_q15, 'army_xp_after_q15': b_q15,
            'army_xp_debit_q15': debit_q15,
            'manpower_evidence': 'saved_state_and_all_units_not_live_available_total'}
