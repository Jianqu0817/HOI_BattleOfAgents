"""Ordinary ground wing creation from the frozen reserve-aircraft catalogue."""
from native_air_operations import _handle, _int
from native_air_transfer import own_ground_bases
from naval_air_actions import ident, many

KIND = 'air.wing.deploy'
FEATURE = 'air_ground_wing_deploy'
PROPOSAL = {'target_state_id', 'equipment_variant_handle'}


def project(parsed, tag, date_raw, call):
    """Buy no equipment and issue no command: qualify matching own stock in the live game."""
    saved = {
        ident(row['id']): row['amount']
        for row in many(parsed['countries'][tag]['production']['equipments'].get('equipment'))
        if row.get('amount', 0) > 0 and isinstance(ident(row.get('id')), int) and row['id'].get('type') == 70
    }
    handles = {hex((stock_id << 32) | 70): stock_id for stock_id in saved}
    catalogue = call('native_air_lifecycle_v2', 'deploy_stock ' + tag + ' ' + (','.join(handles) or '-'))
    labels = {
        ident(model.get('id')): (definition, model.get('name'))
        for definition, models in parsed.get('equipments', {}).items()
        for model in many(models)
        if isinstance(model, dict)
    }
    choices = []
    for row in catalogue['aircraft']:
        handle = _handle(row['handle'], 'aircraft variant')
        stock_id = handles[handle]
        raw = _int(row['quantity_raw'], 'native stock', (1 << 63) - 1)
        definition, name = labels.get(stock_id, (None, None))
        choices.append(dict(id=handle, equipment_variant_handle=handle, definition=definition,
                            name=name, wing_definition=row['wing_definition'], quantity=saved[stock_id], quantity_raw=raw))
    airports = own_ground_bases(parsed, call('native_air_lifecycle_v2', 'bases ' + tag), tag, date_raw)
    return {'bases': airports, 'aircraft': choices}


def bind(target, block):
    state_id = _int(target['target_state_id'], 'state id', 0xffffffff)
    model = _handle(target['equipment_variant_handle'], 'aircraft variant')
    choices = block.get('deployment', {})
    bases = [b for b in choices.get('bases', []) if b['state_id'] == state_id]
    aircraft = [r for r in choices.get('aircraft', []) if r['equipment_variant_handle'] == model]
    if len(bases) != 1 or len(aircraft) != 1:
        raise ValueError('deployment requires a known own ground airport and a frozen reserve aircraft type')
    return {'base_handle': bases[0]['base_handle'], 'expected_stock_raw': aircraft[0]['quantity_raw'],
            'wing_definition': aircraft[0]['wing_definition']}


def payload(tag, args, *, build):
    base = _handle(args['base_handle'], 'base')
    model = _handle(args['equipment_variant_handle'], 'aircraft variant')
    stock = _int(args['expected_stock_raw'], 'reserve stock', (1 << 63) - 1)
    if int(base, 16) & 0xffffffff != 65 or int(model, 16) & 0xffffffff != 70 or not stock:
        raise ValueError('invalid deployment airport or reserve aircraft')
    inventory = ','.join(row['handle'] for row in args['native_state']['wings']) or '-'
    command = 'build_deploy' if build else 'post_deploy'
    return f"{command} {tag} {args['expected_date']} {inventory} {base} {model} {stock}"
