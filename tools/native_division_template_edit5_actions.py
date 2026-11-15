"""Formal5 support removal with the already witnessed normal Update and XP path."""
import copy

import native_division_template_edit as sdk
import native_division_template_actions as lifecycle

MODULE = 'division_template_edit'
FLAG = 'native_division_template_edit'
BLOCK = 'division_template_edit_native'
OPERATION = 'native_division_template_edit_v5'
SCHEMA = 'iron.native-template-edit.v5'
REMOVE = 'division_template.support.remove'
PROPOSALS = {REMOVE: {'template_handle', 'x', 'y'}}
FIELDS = {REMOVE: PROPOSALS[REMOVE] | {'expected_date', 'before', 'quote'}}


def domain(kind):
    if kind not in FIELDS: raise ValueError('Unknown template edit action')
    return {'flag': FLAG, 'block': BLOCK, 'operation': OPERATION}


def ready(status):
    return (isinstance(status, dict) and status.get('operation') == OPERATION
        and status.get('experimental') is False
        and status.get('scope') == 'normally_deletable_unused_templates_first_slice'
        and all(status.get(k) is True for k in ('ready', 'abi_ready', 'live_validated', 'normal_command_queue',
            'normal_independent_designer_model', 'normal_support_remove', 'normal_update_same_template',
            'normal_xp_quote', 'exact_q15_xp', 'scope_gate_is_not_engine_save_gate')))


def enabled(block):
    return isinstance(block, dict) and block.get('enabled') is True and ready(block.get('capabilities'))


def _legacy(raw):
    raw = copy.deepcopy(raw); raw.update(operation=sdk.OPERATION, schema=sdk.SCHEMA)
    return raw


def _native(raw, tag, date_raw):
    if not isinstance(raw, dict) or raw.get('operation') != OPERATION or raw.get('schema') != SCHEMA:
        raise ValueError('Explicit formal5 own template edit state required')
    result = sdk.state(_legacy(raw), tag, date_raw)
    result.update(operation=OPERATION, schema=SCHEMA)
    return result


def collect(call, tag, date_raw, parsed):
    return {'state': call(OPERATION, f'list {tag} {date_raw}'),
            'saved': lifecycle.saved_ledger(parsed, tag), 'saved_date_raw': date_raw}


def state(block, tag, date_raw=None):
    raw = block.get('state', {}); date_raw = raw.get('date_raw') if date_raw is None else date_raw
    return lifecycle.bind_saved(_native(raw, tag, date_raw), block.get('saved'), tag, date_raw, block.get('saved_date_raw'))


def quote_payload(tag, kind, target, block, date_raw):
    if kind not in FIELDS or set(target) != PROPOSALS[kind] or not enabled(block):
        raise ValueError('Template edit requires its independent explicit opt-in')
    current = state(block, tag, date_raw)
    _, text = sdk.remove_support_payload(_legacy(current['native']), tag, date_raw,
                                        target['template_handle'], target['x'], target['y'])
    return OPERATION, text


def _legacy_quote(quote):
    result = copy.deepcopy(quote); result['operation'] = sdk.OPERATION
    return result


def receipt_ready(receipt, kind, *, posted, template_handle=None, quote=None):
    if (kind != REMOVE or not isinstance(receipt, dict) or receipt.get('operation') != OPERATION
            or receipt.get('ok') is not True or receipt.get('experimental') is not False
            or receipt.get('posted') is not posted or receipt.get('normal_slot_state') != 0
            or any(receipt.get(k) is not True for k in ('normal_constructor_verified', 'normal_save_gate', 'probe_snapshot_unchanged', 'can_execute'))
            or receipt.get('fixed_point_scale') != 100000 or type(receipt.get('army_xp_before_raw')) is not int
            or type(receipt.get('army_xp_cost_raw')) is not int or receipt['army_xp_cost_raw'] < 0
            or not isinstance(receipt.get('removed_support'), dict)):
        return False
    if template_handle is not None and receipt.get('template_handle') != template_handle: return False
    if quote is not None and any(receipt.get(k) != quote.get(k) for k in
            ('template_handle', 'name', 'army_xp_before_raw', 'army_xp_cost_raw', 'removed_support', 'draft_support')):
        return False
    return True


def bind(kind, target, block, tag, date_raw, quote):
    quote_payload(tag, kind, target, block, date_raw)
    if not receipt_ready(quote, kind, posted=False, template_handle=target['template_handle']):
        raise ValueError('Current verified normal Update quote required')
    args = dict(expected_date=date_raw, **copy.deepcopy(target), before=state(block, tag, date_raw), quote=copy.deepcopy(quote))
    payload(tag, kind, args, build=True)
    return args


def payload(tag, kind, args, *, build=False):
    if kind not in FIELDS or set(args) != FIELDS[kind]: raise ValueError('Wrong template edit fields')
    native = _native(args['before']['native'], tag, args['expected_date'])
    if not receipt_ready(args['quote'], kind, posted=False, template_handle=args['template_handle']):
        raise ValueError('Frozen template edit quote invalid')
    # Validate the quote even on build-only calls, not just at the eventual Post.
    _, post = sdk.remove_support_payload(_legacy(native), tag, args['expected_date'], args['template_handle'], args['x'], args['y'],
                                        post=True, quote=_legacy_quote(args['quote']))
    return OPERATION, post.replace('post_remove_support ', 'build_remove_support ', 1).rsplit(' ', 1)[0] if build else post


def baseline(kind, args, current):
    payload(current['native']['country'], kind, {k: args[k] for k in FIELDS[kind]}, build=True)
    if current != args['before']: raise ValueError('Complete template edit baseline changed')


def resources(kind, args):
    return lifecycle.resources(kind, args)


def _unfrozen_saved(value):
    result = copy.deepcopy(value)
    for key in ('templates', 'units'):
        result[key] = {tuple(map(int, identity.split(':'))): row for identity, row in result[key].items()}
    return result


def impact(kind, args, before, current, *, after_clock=False):
    if kind != REMOVE: return {'verified': False, 'checks': {'known_action': False}}
    old = {r['template_handle']: r for r in before['native']['templates']}
    new = {r['template_handle']: r for r in current['native']['templates']}; target = args['template_handle']
    if after_clock:
        expected = copy.deepcopy(old.get(target, {})); expected['support'] = args['quote']['draft_support']
        checks = {'same_template_inventory': set(old) == set(new), 'same_updated_template_configuration': target in new
            and all(new[target].get(k) == expected.get(k) for k in ('name', 'owner_index', 'regiments', 'support')),
            'all_original_template_configurations': all(i in new and all(new[i].get(k) == row.get(k)
                for k in ('name', 'owner_index', 'regiments', 'support')) for i, row in old.items() if i != target)}
        return {'verified': all(checks.values()), 'checks': checks, 'updated_template_handle': target}
    native_ok = sdk.native_effect(_legacy(before['native']), _legacy(current['native']), before['native']['country'],
                                 args['expected_date'], target, _legacy_quote(args['quote']))
    pair = tuple(map(int, before['saved_identities'][target].split(':')))
    saved = sdk.saved_ledger_effect(_unfrozen_saved(before['saved']), _unfrozen_saved(current['saved']), pair, args['quote'], operation=OPERATION)
    checks = {'complete_native_update_and_q15': native_ok, **saved['checks']}
    return {'verified': all(checks.values()), 'checks': checks, 'saved_effect': saved, 'updated_template_handle': target}


def effect(kind, args, current, *, before=None, after_clock=False, created_handle=None):
    return impact(kind, args, before or args['before'], current, after_clock=after_clock)['verified']


def collections(block, tag, date_raw):
    current = state(block, tag, date_raw)
    return {'native_division_template_edit': [dict(copy.deepcopy(row), id=row['template_handle'], country=tag, date_raw=date_raw,
                source='own_native_active_slots_and_matching_save', remove_support_xp_cost_raw=None,
                quote='normal_engine_per_selected_active_slot', scope='normally_deletable_unused_subset')
            for row in current['native']['templates']]}


def build_ready(receipt, kind, args):
    return receipt_ready(receipt, kind, posted=False, template_handle=args['template_handle'], quote=args['quote'])
