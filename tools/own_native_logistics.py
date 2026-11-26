"""Frozen own-country read models for witnessed native logistics getters."""
import copy
import re


def _bound(raw, schema, country, date_raw):
    if (not isinstance(raw,dict) or raw.get('ok') is not True or raw.get('schema') != schema
            or raw.get('country') != country or type(date_raw) is not int or date_raw <= 0
            or type(raw.get('date_raw')) is not int or raw.get('date_raw') != date_raw):
        raise ValueError('Native logistics record country/date/schema mismatch')


HUB_OPERATION = 'native_supply_hub_v1'
HUB_TARGETS = 'supply_hubs'
HUB_INPUT = 'native_supply_hubs'
HUB_COLLECTION = 'logistics_native_supply_hubs'
AVAILABILITY_OPERATION = 'native_supply_availability_v1'
AVAILABILITY_TARGETS = 'supply_availability'
AVAILABILITY_INPUT = 'native_supply_availability'
AVAILABILITY_COLLECTION = 'logistics_native_supply_availability'
SUPPLY_SCALE = 100_000


def supply_hub_rows(records, country, date_raw, *, expected_provinces=None):
    """Keep the engine's capital-connection value distinct from local supply."""
    if not isinstance(records, list) or len(records) > 16:
        raise ValueError('Expected bounded own supply hub records')
    rows = []
    seen = set()
    for raw in records:
        _bound(raw, 'iron.native-own-supply-hub.v1', country, date_raw)
        province = raw.get('province_id')
        if (type(province) is not int or province <= 0 or province in seen or 'hub' not in raw
                or raw.get('source') != 'normal_supply_hub_tooltip_0x16d6050'):
            raise ValueError('Invalid or duplicate native hub province')
        seen.add(province)
        hub = raw['hub']
        row = {'id': province, 'province_id': province, 'country': country, 'date_raw': date_raw,
               'source': raw['source'], 'hub': None}
        if hub is not None:
            if not isinstance(hub, dict):
                raise ValueError('Invalid native hub')
            kind, status = hub.get('kind'), hub.get('connection')
            capital_id, capital = hub.get('capital_province_id'), hub.get('capital_capacity_raw')
            connection, edges = hub.get('connection_supply_raw'), hub.get('bottlenecks')
            if (kind not in ('rail_hub', 'naval_base') or status not in ('capital', 'connected', 'disconnected')
                    or type(capital_id) is not int or capital_id <= 0 or type(capital) is not int or capital < 0
                    or (status == 'capital') != (province == capital_id)):
                raise ValueError('Invalid native hub or capital identity')
            if status == 'disconnected':
                if connection is not None or edges is not None:
                    raise ValueError('Disconnected native hub has route values')
            elif (type(connection) is not int or connection < 0 or not isinstance(edges, list)
                  or len(edges) > 300 or (status == 'capital' and (connection != capital or edges))):
                raise ValueError('Invalid native hub connection')
            details = []
            for edge in edges or ():
                if not isinstance(edge, dict) or edge.get('kind') not in ('railway', 'river', 'naval'):
                    raise ValueError('Invalid native hub bottleneck category')
                src, dst, cap = (edge.get(k) for k in ('from_province_id', 'to_province_id', 'capacity_raw'))
                if (any(type(p) is not int or not 0 < p <= 65535 for p in (src, dst))
                        or type(cap) is not int or cap < 0 or cap > capital
                        or (details and cap != details[0]['capacity_raw'])):
                    raise ValueError('Invalid native hub bottleneck edge')
                details.append({'kind': edge['kind'], 'from_province_id': src, 'to_province_id': dst,
                                'capacity_raw': cap, 'capacity': cap / SUPPLY_SCALE})
            row['hub'] = {'kind': kind, 'connection': status, 'capital_province_id': capital_id,
                          'capital_capacity_raw': capital, 'capital_capacity': capital / SUPPLY_SCALE,
                          'connection_supply_raw': connection,
                          'connection_supply': None if connection is None else connection / SUPPLY_SCALE,
                          'bottlenecks': details if edges is not None else None}
        rows.append(row)
    if expected_provinces is not None and [row['province_id'] for row in rows] != expected_provinces:
        raise ValueError('Native hub receipt differs from its requested provinces')
    return rows


def supply_availability_rows(records, country, date_raw, *, expected_provinces=None):
    if not isinstance(records, list) or len(records) > 16:
        raise ValueError('Expected bounded own province supply availability records')
    rows, seen = [], set()
    raw_fields = ('state_local_raw', 'province_local_node_raw', 'eligible_hub_flow_raw',
                  'hub_flow_deduction_raw', 'remaining_raw')
    for raw in records:
        _bound(raw, 'iron.native-own-supply-availability.v1', country, date_raw)
        province = raw.get('province_id')
        if (type(province) is not int or province <= 0 or province in seen
                or raw.get('source') != 'normal_supply_province_tooltip_0x16d4a60'
                or any(type(raw.get(key)) is not int for key in raw_fields)):
            raise ValueError('Invalid or duplicate native province supply availability')
        state, local, flow, deducted, remaining = (raw[key] for key in raw_fields)
        if remaining != state + local + max(flow - deducted, 0):
            raise ValueError('Province supply availability does not reconcile to its inputs')
        seen.add(province)
        rows.append({'id': province, 'province_id': province, 'country': country, 'date_raw': date_raw,
                     'source': raw['source'], 'scope': 'own_controlled_province_played_viewer_eligible_sources',
                     **{key: raw[key] for key in raw_fields}, 'remaining': remaining / SUPPLY_SCALE})
    if expected_provinces is not None and [row['province_id'] for row in rows] != expected_provinces:
        raise ValueError('Native supply availability differs from its requested provinces')
    return rows


def native_logistics_collections(country, date_raw, *, supply_flows=None, supply_hubs=None,
                                 supply_availability=None, equipment_needs=None, model_labels=None):
    result = {}
    if supply_flows is not None:
        rows=[];seen=set()
        for raw in supply_flows:
            _bound(raw,'iron.native-own-supply-flow.v1',country,date_raw)
            province=raw.get('province_id');sources=raw.get('sources')
            if (type(province) is not int or province<=0 or province in seen or not isinstance(sources,list)
                    or len(sources)>256 or raw.get('scope')!='own_controlled_province_own_country_sources_only'):
                raise ValueError('Invalid or duplicate own supply province')
            seen.add(province);node_ids=set()
            for source in sources:
                key=source.get('saved_node_key') if isinstance(source,dict) else None
                if (not isinstance(source,dict) or type(source.get('node_index')) is not int or source['node_index']<0
                        or source['node_index'] in node_ids or not isinstance(key,list) or len(key)!=2
                        or any(type(x) is not int or x<0 for x in key)
                        or type(source.get('normal_tooltip_contribution_raw')) is not int):
                    raise ValueError('Invalid own supply contribution')
                node_ids.add(source['node_index'])
            rows.append({'id':province,'country':country,'province_id':province,'date_raw':date_raw,
                         'own_sources':copy.deepcopy(sources),
                         'own_source_contribution_total_raw':sum(s['normal_tooltip_contribution_raw'] for s in sources),
                         'metric_unit':'engine_fixed_point_raw', 'allied_sources_included':False,
                         'source':raw.get('source'),'route_capacity':None,'route_bottleneck':None})
        result['native_supply_flows']=rows
    if supply_hubs is not None:
        result[HUB_INPUT] = supply_hub_rows(supply_hubs, country, date_raw)
    if supply_availability is not None:
        result[AVAILABILITY_INPUT] = supply_availability_rows(supply_availability, country, date_raw)
    if equipment_needs is not None:
        rows=[];seen=set()
        for raw in equipment_needs:
            _bound(raw,'iron.native-equipment-need.v1',country,date_raw)
            handle=raw.get('model_handle');key=raw.get('archetype_key')
            if (not isinstance(handle,str) or not re.fullmatch(r'0x[0-9a-fA-F]{1,16}',handle)
                    or int(handle,16)&0xffffffff != 70 or int(handle,16)>>32==0 or int(handle,16) in seen
                    or (key is not None and (not isinstance(key,str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,128}',key)))
                    or type(raw.get('normal_production_total_need_raw')) is not int):
                raise ValueError('Invalid or duplicate own normal equipment need')
            seen.add(int(handle,16))
            rows.append({'id':handle,'country':country,'date_raw':date_raw,'model_handle':handle,
                         'model_label':copy.deepcopy((model_labels or {}).get(handle)), 'archetype_key':key,
                         'normal_production_total_need_raw':raw['normal_production_total_need_raw'],
                         'metric_unit':'engine_fixed_point_raw','source':raw.get('source'),
                         'scope':'normal_production_archetype_total_not_template_deficit',
                         'aggregation':'shared_archetype_result_do_not_sum_model_rows',
                         'model_handle_semantics':'own_model_query_witness_not_model_specific_need',
                         'template_breakdown':None,'upgrade_need':None})
        result['native_equipment_needs']=rows
    return result
