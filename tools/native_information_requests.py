"""Bounded explicit own-information targets; caller owns RPC journals and capture.

No save parsing, tag switching, clock advancement or background polling lives here.
Returned keyword inputs are consumed by information_from_parsed at the same date.
"""
from __future__ import annotations

from copy import deepcopy
import re

import native_visible_contacts as contacts
import native_air_telemetry as air_telemetry
import native_air_combat_report as air_combat
import native_air_region_coverage as air_coverage
import own_railway_topology as railway
from own_native_logistics import (HUB_INPUT, HUB_OPERATION, HUB_TARGETS, supply_hub_rows,
                                  AVAILABILITY_INPUT, AVAILABILITY_OPERATION, AVAILABILITY_TARGETS,
                                  supply_availability_rows)

GEOMETRY_OPERATION = 'native_information_read_v2'
SUPPLY_OPERATION = 'native_supply_flow_v1'
NEED_OPERATION = 'native_equipment_need_v2'
FIELDS = {'tactics', 'railway_provinces', 'supply_provinces', 'equipment_model_handles', 'battle_widths', 'battle_modifiers', 'country_intelligence_targets','division_template_slots','air_regions','equipment_divisions',air_telemetry.TARGETS,air_coverage.TARGETS,air_combat.TARGETS,HUB_TARGETS,AVAILABILITY_TARGETS,contacts.TARGETS,railway.TARGETS}
MAX_TARGETS = 16


def validate_queries(value, countries):
    """Validate the complete selection before the first RPC, not halfway through."""
    if value is None:
        return {}
    if not isinstance(value, dict) or set(value) - set(countries):
        raise ValueError('native information targets must belong to captured countries')
    result = {}
    for tag, targets in value.items():
        if not isinstance(targets, dict) or set(targets) - FIELDS:
            raise ValueError('unknown native information target field')
        for field in ('tactics', 'battle_widths', 'battle_modifiers', railway.TARGETS):
            if field in targets and type(targets[field]) is not bool:
                raise ValueError(field + ' must be boolean')
        for field in ('railway_provinces', 'supply_provinces', 'equipment_model_handles', 'country_intelligence_targets', 'air_regions', 'equipment_divisions', air_telemetry.TARGETS, air_coverage.TARGETS, air_combat.TARGETS, HUB_TARGETS, AVAILABILITY_TARGETS, contacts.TARGETS):
            if field not in targets:
                continue
            rows = targets[field]
            if not isinstance(rows, list) or len(rows) > MAX_TARGETS:
                raise ValueError('native information uses at most 16 explicit targets per collection')
            if field == 'country_intelligence_targets':
                if any(not isinstance(target, str) or not re.fullmatch(r'[A-Z]{3}', target) for target in rows):
                    raise ValueError('country intelligence targets require uppercase native TAGs')
                identities = rows
            elif field == 'equipment_model_handles':
                if any(not isinstance(h, str) or not re.fullmatch(r'0x[0-9a-fA-F]{1,16}', h)
                       or int(h, 16) & 0xffffffff != 70 or int(h, 16) >> 32 == 0 for h in rows):
                    raise ValueError('equipment targets require complete native variant handles')
                identities = [int(h, 16) for h in rows]
            else:
                if any(type(p) is not int or p <= 0 or p > 0x7fffffff for p in rows):
                    raise ValueError(field + ' targets require positive native IDs')
                identities = rows
            if len(identities) != len(set(identities)):
                raise ValueError('duplicate native information target')
        if 'division_template_slots' in targets:
            slots=targets['division_template_slots']
            if not isinstance(slots,list) or len(slots)>MAX_TARGETS:raise ValueError('At most 16 explicit template slots')
            identities=[]
            for slot in slots:
                if not isinstance(slot,dict) or set(slot)!={'template_handle','kind','x','y'}:raise ValueError('Exact template slot fields required')
                if not isinstance(slot['template_handle'],str) or not re.fullmatch(r'0x[0-9a-fA-F]{1,16}',slot['template_handle']) or int(slot['template_handle'],16)>>32==0:raise ValueError('Native template handle required')
                if any(type(slot[k]) is not int for k in ('kind','x','y')) or slot['kind'] not in (0,1) or not 0<=slot['x']<=100 or not 0<=slot['y']<=100:raise ValueError('Invalid template slot')
                identities.append((int(slot['template_handle'],16),slot['kind'],slot['x'],slot['y']))
            if len(identities)!=len(set(identities)):raise ValueError('Duplicate template slot')
        result[tag] = deepcopy(targets)
    return result


def collect_country(call, country, date_raw, targets, *, tactics_native=None):
    """Call only the supplied targets while this country is already played/paused.

    `call(operation, payload)` must use the capture's durable NativeGame transport.
    A shared tactics record can be reused for other countries at this frozen date.
    Native supply/need modules independently enforce actual own-country identity.
    """
    if not isinstance(country, str) or not re.fullmatch(r'[A-Z]{3}', country):
        raise ValueError('unsupported native country tag')
    if type(date_raw) is not int or not 0 < date_raw <= 0x7fffffff:
        raise ValueError('positive frozen native date required')
    targets = validate_queries({country: targets}, [country])[country]
    inputs = {}
    if air_combat.TARGETS in targets:
        regions = targets[air_combat.TARGETS]
        raw = call(air_combat.OPERATION, air_combat.payload(country, date_raw, regions))
        air_combat.chart_rows(raw, country, date_raw, expected_regions=regions)
        inputs[air_combat.INPUT] = deepcopy(raw)
    if air_telemetry.TARGETS in targets:
        wings = targets[air_telemetry.TARGETS]
        raw = call(air_telemetry.OPERATION, air_telemetry.payload(country, date_raw, wings))
        air_telemetry.project(raw, country, date_raw, expected_wings=wings)
        inputs[air_telemetry.INPUT] = deepcopy(raw)
    if air_coverage.TARGETS in targets:
        wings = targets[air_coverage.TARGETS]
        records = [call(air_coverage.OPERATION, air_coverage.payload(country, date_raw, wing)) for wing in wings]
        air_coverage.project(records, country, date_raw, expected_wings=wings)
        inputs[air_coverage.INPUT] = deepcopy(records)
    if contacts.TARGETS in targets:
        selected = targets[contacts.TARGETS]
        records = [call(contacts.OPERATION, f'province {country} {date_raw} {p}') for p in selected]
        contacts.project(records, country, date_raw, expected_provinces=selected)
        inputs[contacts.INPUT] = deepcopy(records)
    if 'country_intelligence_targets' in targets:
        from country_intelligence import OPERATION, read_payload, intelligence_rows
        records = [call(OPERATION, read_payload(country, target, date_raw))
                   for target in targets['country_intelligence_targets']]
        if [row.get('target') for row in records] != targets['country_intelligence_targets']:
            raise ValueError('native intelligence differs from its explicitly requested target')
        intelligence_rows(records, country, date_raw)
        inputs['country_intelligence_native'] = deepcopy(records)
    if targets.get('battle_modifiers'):
        from own_battle_unit_modifiers import OPERATION, list_payload, modifier_rows
        raw = call(OPERATION, list_payload(country, date_raw))
        modifier_rows(raw, country, date_raw)
        inputs['battle_unit_modifiers_native'] = deepcopy(raw)
    if targets.get('battle_widths'):
        from own_battle_information import OPERATION, list_payload, battle_information_rows
        raw = call(OPERATION, list_payload(country, date_raw))
        battle_information_rows(raw, country, date_raw)
        inputs['battle_information_native'] = deepcopy(raw)
    if targets.get('tactics'):
        from own_tactics import tactic_catalog
        raw = tactics_native if tactics_native is not None else call(GEOMETRY_OPERATION, f'tactics {date_raw}')
        tactic_catalog(raw, date_raw)
        inputs['tactics_native'] = deepcopy(raw)
    if targets.get(railway.TARGETS):
        raw = call(railway.OPERATION, railway.list_payload(country, date_raw))
        railway.native_inventory(raw, country, date_raw)
        inputs[railway.INPUT] = deepcopy(raw)
    if 'railway_provinces' in targets:
        rows = []
        for province in targets['railway_provinces']:
            raw = call(GEOMETRY_OPERATION, f'neighbors {date_raw} {province}')
            if (not isinstance(raw, dict) or raw.get('ok') is not True
                    or raw.get('schema') != 'iron.native-province-neighbors.v1'
                    or raw.get('province_id') != province or raw.get('date_raw') != date_raw):
                raise ValueError('native railway receipt differs from its frozen target')
            rows.append(deepcopy(raw))
        inputs['railway_neighbors_native'] = rows
    if 'supply_provinces' in targets:
        rows = [call(SUPPLY_OPERATION, f'province {country} {date_raw} {p}') for p in targets['supply_provinces']]
        if [r.get('province_id') for r in rows] != targets['supply_provinces']:
            raise ValueError('native supply receipt differs from its requested province')
        inputs['native_supply_flows'] = deepcopy(rows)
    if HUB_TARGETS in targets:
        selected = targets[HUB_TARGETS]
        records = [call(HUB_OPERATION, f'hub {country} {date_raw} {p}') for p in selected]
        supply_hub_rows(records, country, date_raw, expected_provinces=selected)
        inputs[HUB_INPUT] = deepcopy(records)
    if AVAILABILITY_TARGETS in targets:
        selected = targets[AVAILABILITY_TARGETS]
        records = [call(AVAILABILITY_OPERATION, f'remaining {country} {date_raw} {p}') for p in selected]
        supply_availability_rows(records, country, date_raw, expected_provinces=selected)
        inputs[AVAILABILITY_INPUT] = deepcopy(records)
    if 'equipment_model_handles' in targets:
        rows = [call(NEED_OPERATION, f'need {country} {date_raw} {h}') for h in targets['equipment_model_handles']]
        if [int(r.get('model_handle', '0x0'), 16) for r in rows] != [int(h, 16) for h in targets['equipment_model_handles']]:
            raise ValueError('native need receipt differs from its requested model')
        inputs['native_equipment_needs'] = deepcopy(rows)
    if 'native_supply_flows' in inputs or 'native_equipment_needs' in inputs:
        from own_native_logistics import native_logistics_collections
        native_logistics_collections(country, date_raw,
            supply_flows=inputs.get('native_supply_flows'), equipment_needs=inputs.get('native_equipment_needs'))
    return inputs
