"""Independent read-only own production model and MIO inventories (v12)."""
from native_production_lifecycle import _tag, _handle, _request_id

OPERATION = "native_production_discovery_exp_v12"

class NativeProductionDiscovery:
    def __init__(self, game): self.game = game
    def _call(self, payload, request_id):
        return self.game.call(OPERATION, payload, request_id=_request_id(request_id))
    def status(self, *, request_id): return self._call("status", request_id)
    def models(self, country, *, request_id):
        return self._call("models " + _tag(country), request_id)
    def mios(self, country, variant, *, request_id):
        return self._call(f"mios {_tag(country)} {_handle(variant,70,'variant')}", request_id)
