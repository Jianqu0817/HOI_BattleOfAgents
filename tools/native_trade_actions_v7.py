"""Formal all-resource trade adapter; reuses v6 rules with distinct opt-in ABI."""
from functools import partial
import native_trade_actions_v6 as implementation

OPERATION = 'native_resource_trade_v7'
MODULE = implementation.MODULE
ADJUST, CREATE, CANCEL = implementation.ADJUST, implementation.CREATE, implementation.CANCEL
PROPOSALS, FIELDS, RAW = implementation.PROPOSALS, implementation.FIELDS, implementation.RAW
bind, baseline = implementation.bind, implementation.baseline
resources, target_fields, persisted = implementation.resources, implementation.target_fields, implementation.persisted
operation = partial(implementation.operation, _operation=OPERATION)
ready = partial(implementation.ready, _operation=OPERATION)
enabled = partial(implementation.enabled, _operation=OPERATION)
snapshot = partial(implementation.snapshot, _operation=OPERATION)
state = partial(implementation.state, _operation=OPERATION)
collections = partial(implementation.collections, _operation=OPERATION)
payload = partial(implementation.payload, _operation=OPERATION)
build_ready = partial(implementation.build_ready, _operation=OPERATION)
effect = partial(implementation.effect, _operation=OPERATION)

# Shared player types remain identical to the legacy lifecycle.
LIFECYCLE_KINDS = {CREATE, CANCEL}
lifecycle_ready = ready
