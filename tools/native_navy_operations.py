"""Pure fleet/task-force intents and journaled normal-command wrapper."""
from __future__ import annotations
from copy import deepcopy
from native_air_operations import _handle, _int, _TAG, _ID, adapt_result

OPERATION = "native_navy_operations_v2"
OPERATION_V3 = "native_navy_operations_v3"
OPERATION_V6B = "native_navy_operations_v6b"


def prepare(country, date_raw, fleet, action, target, *, task_handle=None, post=False, operation=OPERATION):
    if operation not in (OPERATION, OPERATION_V3, OPERATION_V6B, "native_navy_home_v1"):
        raise ValueError("unsupported navy operation")
    if not isinstance(country, str) or not _TAG.fullmatch(country):
        raise ValueError("country must be three uppercase ASCII letters")
    date = _int(date_raw, "date_raw", 0x7fffffff)
    if not date or type(post) is not bool:
        raise ValueError("positive date and boolean post required")
    fh = _handle(fleet.get("handle"), "fleet handle")
    tasks = [_handle(t.get("handle"), "task handle") for t in fleet["task_forces"]]
    if len(set(tasks)) != len(tasks):
        raise ValueError("duplicate task force handles")
    membership = ",".join(tasks) or "-"
    parts = [("post_" if post else "build_") + action, country, str(date), fh, membership]
    if action == "home":
        before = _int(fleet.get("home_province"), "home province", 0xffffffff)
        selected = _int(target, "target province", 0xffffffff)
        if not selected:
            raise ValueError("target port must be positive")
        parts.extend([str(before), str(selected)])
        affected = {"scope": "fleet", "fleet_handle": fh, "task_force_handles": tasks,
                    "source_port": before, "target_port": selected}
    elif action == "reinforce":
        th = _handle(task_handle, "selected task handle")
        rows = [t for t in fleet["task_forces"] if _handle(t.get("handle"), "task handle") == th]
        if len(rows) != 1:
            raise ValueError("selected task not in fleet")
        before = _int(rows[0].get("auto_reinforce"), "expected reinforce", 1)
        selected = _int(target, "target reinforce", 1)
        parts.extend([th, str(before), str(selected)])
        affected = {"scope": "task_force", "fleet_handle": fh, "task_force_handles": [th]}
    elif action in ("repair_mode", "split_repair"):
        if operation not in (OPERATION_V3, OPERATION_V6B):
            raise ValueError("repair rules require navy v3")
        th = _handle(task_handle, "selected task handle")
        rows = [t for t in fleet["task_forces"] if _handle(t.get("handle"), "task handle") == th]
        if len(rows) != 1:
            raise ValueError("selected task not in fleet")
        mode = _int(rows[0].get("repair_mode"), "expected repair mode", 0xffffffff)
        split = _int(rows[0].get("split_repair"), "expected split repair", 1)
        selected = _int(target, "target repair setting", 3 if action == "repair_mode" else 1)
        parts = [("post_" if post else "build_") + action, country, str(date), fh,
                 th, str(mode), str(split), str(selected), "normal"]
        affected = {"scope": "task_force", "fleet_handle": fh, "task_force_handles": [th],
                    "immediate_repair_requested": False}
    elif action == "move":
        th = _handle(task_handle, "selected task handle")
        rows = [t for t in fleet["task_forces"] if _handle(t.get("handle"), "task handle") == th]
        if len(rows) != 1:
            raise ValueError("selected task not in fleet")
        row = rows[0]
        location = _int(row.get("location_province"), "location", 0xffffffff)
        mission = _int(row.get("mission_type"), "mission", 0xffffffff)
        path = row.get("path")
        if not isinstance(path, list) or len(path) > 8192 or any(type(x) is not int or not 1 <= x <= 0xffffffff for x in path):
            raise ValueError("path must be a complete province ID list")
        selected = _int(target, "target province", 0xffffffff)
        if not selected:
            raise ValueError("target province must be positive")
        parts = [("post_" if post else "build_") + action, country, str(date), fh,
                 th, str(location), str(mission), ",".join(map(str, path)) or "-", str(selected), "0"]
        affected = {"scope": "task_force", "fleet_handle": fh, "task_force_handles": [th],
                    "source_province": location, "target_province": selected, "expected_path": deepcopy(path)}
    else:
        raise ValueError("unsupported navy action")
    return {"schema": "iron.navy-operation-intent.v1", "operation": operation,
            "payload": " ".join(parts), "country": country, "date_raw": date,
            "action": action, "post": post, "before": deepcopy(fleet), "target": selected,
            "affected": affected, "cost": {"status": "unknown"}}


class NativeNavyOperations:
    def __init__(self, game, *, operation=OPERATION):
        if operation not in (OPERATION, OPERATION_V3, OPERATION_V6B, "native_navy_home_v1"):
            raise ValueError("unsupported navy operation")
        self.game = game
        self.operation = operation

    def _call(self, payload, request_id):
        if not isinstance(request_id, str) or not _ID.fullmatch(request_id):
            raise ValueError("request_id must contain 1..64 safe characters")
        return self.game.call(self.operation, payload, request_id=request_id)

    def inspect(self, country, *, request_id):
        if not isinstance(country, str) or not _TAG.fullmatch(country):
            raise ValueError("country must be three uppercase ASCII letters")
        return self._call("list " + country, request_id)

    def ports(self, country, fleet_handle, *, request_id):
        if not isinstance(country, str) or not _TAG.fullmatch(country):
            raise ValueError("country must be three uppercase ASCII letters")
        return self._call("ports " + country + " " + _handle(fleet_handle, "fleet handle"), request_id)

    def apply(self, country, date_raw, fleet, action, target, *, request_id, task_handle=None, post=False):
        intent = prepare(country, date_raw, fleet, action, target, task_handle=task_handle, post=post, operation=self.operation)
        return adapt_result(intent, self._call(intent["payload"], request_id))
