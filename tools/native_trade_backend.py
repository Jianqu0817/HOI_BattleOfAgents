"""Select resource-trade ABI from trusted configuration or frozen capture only."""
import native_trade_actions as legacy
import native_trade_actions_v7 as all_resources

FLAG = 'native_resource_trade_all_resources'


def validate_flags(value):
    if type(value.get(FLAG, False)) is not bool:
        raise ValueError(FLAG + ' must be boolean')
    # v7 is an independent opt-in, not an upgrade of legacy v4/v5 flags.
    if value.get(FLAG) and (value.get('native_resource_trade') or value.get('native_resource_trade_lifecycle')):
        raise ValueError('all-resource trade cannot be combined with legacy trade flags')


def for_plan(plan):
    validate_flags(plan)
    return all_resources if plan.get(FLAG) is True else legacy


def for_block(block):
    backend = block.get('backend')
    if backend is None:
        return legacy
    if backend != all_resources.OPERATION or block.get('capabilities', {}).get('operation') != backend:
        raise ValueError('unknown or mismatched frozen trade backend')
    return all_resources


def plan_flags(block, kinds):
    adapter = for_block(block)
    if adapter is all_resources:
        return {FLAG: True}
    return {'native_resource_trade': True, **({'native_resource_trade_lifecycle': True}
            if any(kind in legacy.LIFECYCLE_KINDS for kind in kinds) else {})}
