"""Explicit experimental v14 normal naval lifecycle, build-only by default.

Uses an injected NativeGame-compatible caller. No process access or hidden Post.
The current military v8 binding is deliberately unchanged.
"""
from native_production_lifecycle import NativeProductionLifecycle, _tag, _date, _count, _handle, _nonnegative, _request_id

OPERATION = "native_production_lifecycle_exp_v14"

class NativeProductionNavalV14:
    def __init__(self, game): self.game = game

    def _call(self, payload, request_id):
        return self.game.call(OPERATION, payload, request_id=_request_id(request_id))

    def status(self, *, request_id): return self._call("status", request_id)
    def inspect(self, country, *, request_id): return self._call("list " + _tag(country), request_id)
    def models(self, country, *, request_id): return self._call("models " + _tag(country), request_id)

    def add(self, country, date_raw, queue_count, variant, *, request_id, manufacturer_selection, post=False):
        if type(post) is not bool: raise ValueError("post must be boolean")
        if manufacturer_selection != "none": raise ValueError("explicit normal nullable manufacturer selection none is required")
        stage = "post" if post else "build"
        return self._call(f"line_add_{stage} {_tag(country)} {_date(date_raw)} {_count(queue_count)} {_handle(variant, 70, 'variant')} none", request_id)

    def remove(self, country, date_raw, line, priority, requested, variant, *, request_id, post=False):
        if type(post) is not bool: raise ValueError("post must be boolean")
        stage = "post" if post else "build"
        wire = f"line_remove_{stage} {_tag(country)} {_date(date_raw)} {_handle(line, 57, 'naval line')} {_nonnegative(priority, 'priority')} {_nonnegative(requested, 'requested')} {_handle(variant, 70, 'variant')}"
        return self._call(wire, request_id)

    def set_model(self, country, date_raw, line, priority, requested, old_variant, target_variant, *, request_id, post=False):
        if type(post) is not bool: raise ValueError("post must be boolean")
        stage = "post" if post else "build"
        old, target = _handle(old_variant,70,'old_variant'), _handle(target_variant,70,'target_variant')
        if old == target: raise ValueError("model is unchanged")
        wire = f"line_model_{stage} {_tag(country)} {_date(date_raw)} {_handle(line,57,'naval line')} {_nonnegative(priority,'priority')} {_nonnegative(requested,'requested')} {old} {target}"
        return self._call(wire, request_id)
