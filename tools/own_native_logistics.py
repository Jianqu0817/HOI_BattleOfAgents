"""Frozen own-country read models for witnessed native logistics getters."""
import copy
import re


def _bound(raw, schema, country, date_raw):
    if (not isinstance(raw,dict) or raw.get('ok') is not True or raw.get('schema') != schema
            or raw.get('country') != country or type(date_raw) is not int or date_raw <= 0
            or type(raw.get('date_raw')) is not int or raw.get('date_raw') != date_raw):
        raise ValueError('Native logistics record country/date/schema mismatch')


def native_logistics_collections(country, date_raw, *, supply_flows=None, equipment_needs=None, model_labels=None):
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
