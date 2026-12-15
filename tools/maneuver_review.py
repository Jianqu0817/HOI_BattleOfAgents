"""Own-country maneuver notes beside (never inside) executable game orders."""
from copy import deepcopy

from command_review import selected_stop_receipt
from native_turn import ARMY_KINDS, STOP_KIND, action_units


def capture_places(army, menu, units, history, state, context):
    """Freeze named places only for own units, offered routes and prior objectives."""
    from army_actions import _controller
    provinces = {row['location'] for row in units}
    for choices in menu.values():
        for action in choices:
            if action['type'] in ARMY_KINDS and 'target' in action['args']:
                provinces.add(action['args']['target'])
    for record in history:
        for order in (record.get('maneuver_anchor') or {}).get('orders', []):
            if order.get('target') is not None:
                provinces.add(order['target'])
    index = context['map']
    places = {}
    for pid in sorted(provinces):
        sid = index.get('provinces', {}).get(str(pid), {}).get('state')
        places[str(pid)] = {'province': pid, 'state_id': sid,
            'state_name': context.get('state_names', {}).get('STATE_' + str(sid)),
            'controller': _controller(state, pid, index)}
    army['maneuver_places'] = places


def current_places(observed):
    army = observed['army']
    places = dict(army.get('maneuver_places', {}))
    for route in army.get('move_context', []):
        for end in ('source', 'target'):
            place = route.get(end, {})
            if 'province' in place:
                key = str(place['province'])
                places[key] = {**places.get(key, {}), **{k: v for k, v in place.items() if v is not None}}
    return places


def route_notes(observed, actions):
    army = observed['army']
    notes = {r['action_id']: r for r in army.get('move_context', [])}
    places = current_places(observed)
    def place(pid):
        return {key: places.get(str(pid), {}).get(key) for key in ('state_name', 'controller')} | {'province': pid}

    enemies = {row['enemy'] for row in army.get('wars', [])}
    rows = []
    for action in actions:
        if action['type'] not in ARMY_KINDS:
            continue
        args, kind = action['args'], action['type']
        members = action_units({'kind': kind, **args})
        note = notes.get(action['id'], {})
        origins = list(dict.fromkeys(row['source'] for row in members))
        target = place(args['target']) if 'target' in args else None
        purpose = note.get('purpose')
        if not purpose:
            if kind in ('division.stop', STOP_KIND):
                purpose = 'stop_current_order'
            elif kind == 'division.transport':
                purpose = 'port_to_port_transport'
            elif target['controller'] in enemies:
                purpose = 'attack_confirmed_enemy'
            elif target['controller'] == observed['country']:
                origin_steps = places.get(str(origins[0]), {}).get('own_land_steps_to_enemy')
                target_steps = places.get(str(target['province']), {}).get('own_land_steps_to_enemy')
                purpose = ('approach_enemy_front' if len(origins) == 1 and isinstance(origin_steps, int) and isinstance(target_steps, int)
                           and target_steps < origin_steps else 'own_land_redeployment')
            else:
                purpose = 'move_to_target'
        rows.append({'action_id': action['id'], 'unit_ids': [r['unit_id'] for r in members],
                     'source': place(origins[0]) if len(origins) == 1 else None, 'target': target, 'purpose': purpose,
                     **({'member_sources': [{'unit_id': r['unit_id'], 'source': place(r['source'])} for r in members]}
                        if len(origins) > 1 else {})})
    return rows


def sealed_anchor(record, actions):
    """Store the player's last maneuver and the actual execution report, if any."""
    decision = record['private_decision']
    receipts = {e['action']['id']: e for e in actions}
    orders = []
    for action in decision.get('actions', []):
        if action['type'] not in ARMY_KINDS:
            continue
        members = action_units({'kind': action['type'], **action['args']})
        receipt = receipts.get(action['id'])
        if receipt and receipt['action'] != action:
            raise ValueError('Maneuver receipt differs from sealed action')
        reported = None
        if action['type'] == STOP_KIND:
            reported = {k: (receipt or {}).get(k) for k in ('status', 'effect_status')}
            reported.update(selected_stop_receipt(action, receipt or {}))
        elif receipt:
            reported = {k: receipt.get(k) for k in ('status', 'effect_status')}
            dispatch = receipt.get('dispatch', receipt.get('verification', {}).get('observations', {}))
            if 'units' in dispatch:
                selected = {r['unit_id'] for r in members}
                reported['readback'] = [{k: deepcopy(r[k]) for k in ('unit_id', 'province', 'path') if k in r}
                                         for r in dispatch['units'] if r.get('unit_id') in selected]
            elif 'province' in dispatch:
                reported['readback'] = [{k: deepcopy(dispatch[k]) for k in ('province', 'path') if k in dispatch}
                                         | {'unit_id': members[0]['unit_id']}]
        orders.append({'action_id': action['id'], 'type': action['type'],
                       'unit_ids': [r['unit_id'] for r in members],
                       'source': members[0]['source'] if len({r['source'] for r in members}) == 1 else None,
                       **({'member_sources': [{'unit_id': r['unit_id'], 'source': r['source']} for r in members]}
                          if len({r['source'] for r in members}) > 1 else {}),
                       'target': action['args'].get('target'),
                       'receipt': reported})
    if not orders:
        return None
    return {'country': decision['country'], 'turn_id': record['turn_id'], 'reason': decision.get('reason'),
            'orders': orders}


def last_anchor(history, country):
    for record in reversed(history):
        anchor = record.get('maneuver_anchor') or sealed_anchor(record, record.get('execution', []))
        if anchor:
            if anchor['country'] != country:
                raise ValueError('Maneuver history belongs to another country')
            return deepcopy(anchor)
    return None


def unit_states(units, ids):
    by_id = {row['id']: row for row in units}
    return [{'id': uid, **{k: deepcopy(by_id[uid].get(k)) for k in ('location', 'path', 'combat_status',
             'battle_ids', 'battle_ended_since_previous')}} if uid in by_id else {'id': uid, 'observed': False}
            for uid in dict.fromkeys(ids)]


def add_route_notes(result, observed, actions, units):
    notes = route_notes(observed, actions)
    result['move_context'] = notes
    result['move_units'] = unit_states(units, (uid for note in notes for uid in note['unit_ids']))


def previous_review(observed, units):
    from showrunner import check_history
    history, tag = observed.get('recent_history', []), observed['country']
    if not history:
        return None
    check_history(history, tag)
    previous = history[-1]
    intent = previous.get('private_intent') or {}
    review = {'last_decision_turn': previous['turn_id'],
              'previous_policy': {key: intent[key] for key in ('goal', 'plan') if key in intent},
              'last_sealed_reason': previous['private_decision'].get('reason')}
    anchor = last_anchor(history, tag)
    if anchor:
        places = current_places(observed)
        for order in anchor['orders']:
            if order['type'] == STOP_KIND:
                from battle_review_brief import add_selected_stop_combat
                add_selected_stop_combat(order['receipt'], observed)
            place = places.get(str(order['target']))
            if place:
                order['target_now'] = {k: place.get(k) for k in ('province', 'state_name', 'controller')}
        review['last_maneuver'] = anchor
        review['units_now'] = unit_states(units, (uid for order in anchor['orders'] for uid in order['unit_ids']))
    return review
