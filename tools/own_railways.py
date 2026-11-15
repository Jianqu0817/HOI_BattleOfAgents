"""Decode own-source saved railway levels using an engine-witnessed neighbor order."""
import copy


def own_railways(parsed, country, native_neighbors, expected_date_raw, *, native_world=None):
    if type(expected_date_raw) is not int:
        raise ValueError('Railway geometry requires an explicit matching native date_raw')
    if native_world is not None and (not isinstance(native_world,dict)
            or native_world.get('date_raw') != expected_date_raw
            or native_world.get('source',{}).get('kind') != 'native_read_only_memory'
            or not isinstance(native_world.get('provinces'),dict)):
        raise ValueError('Railway ownership requires matching explicit native world')
    results = []
    seen = set()
    railways = parsed.get('rail_way', {}).get('rail_way', {})
    for snapshot in native_neighbors:
        if (not isinstance(snapshot,dict) or snapshot.get('ok') is not True
                or snapshot.get('schema') != 'iron.native-province-neighbors.v1'
                or snapshot.get('date_raw') != expected_date_raw or type(snapshot.get('province_id')) is not int
                or not isinstance(snapshot.get('neighbor_ids'),list) or len(snapshot['neighbor_ids']) > 64
                or any(type(i) is not int or i <= 0 for i in snapshot['neighbor_ids'])
                or len(set(snapshot['neighbor_ids'])) != len(snapshot['neighbor_ids'])
                or snapshot['province_id'] in seen):
            raise ValueError('Invalid, duplicate or stale native railway neighbor order')
        province = snapshot['province_id'];seen.add(province)
        # Normal saves may omit default controllers. A same-date native province
        # controller is authoritative when supplied; state owner is never used.
        controller = (native_world['provinces'].get(str(province),{}).get('controller') if native_world is not None
                      else parsed.get('provinces',{}).get(str(province),{}).get('controller'))
        if controller != country:
            continue
        source_control = 'explicit_own_native_controller' if native_world is not None else 'explicit_own_saved_controller'
        values = railways.get(str(province),{}).get('rail_way',{}).get('__items__')
        neighbors = snapshot['neighbor_ids']
        known = (isinstance(values,list) and len(values)==len(neighbors)
                 and all(type(v) is int and v >= 0 for v in values))
        results.append({'id':province,'country':country,'province_id':province,
                        'source_control':source_control,
                        'availability':'decoded' if known else 'unknown_saved_level_vector_missing_or_mismatched',
                        'edges':[{'neighbor_id':target,'level':level} for target,level in zip(neighbors,values) if level > 0] if known else None,
                        'zero_level_neighbor_count':sum(v==0 for v in values) if known else None,
                        'capacity':None,'flow':None,'bottleneck':None,
                        'source':'same_date_native_static_neighbor_order_and_own_saved_railway_levels'})
    return copy.deepcopy(results)
