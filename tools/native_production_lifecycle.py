"""Strict caller for the experimental native military production lifecycle API.

This wrapper only assembles typed requests and delegates through NativeGame's
durable journal. Build commands are the default; posting is an explicit option.
The operation remains experimental until the separate live post/readback review.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re


OPERATION_V1 = "native_production_lifecycle_exp_v1"
OPERATION_V2 = "native_production_lifecycle_exp_v2"
OPERATION_V3 = "native_production_lifecycle_exp_v3"
OPERATION_V4 = "native_production_lifecycle_exp_v4"
OPERATION_V5 = "native_production_lifecycle_exp_v5"
OPERATION_V6 = "native_production_lifecycle_exp_v6"
OPERATION_V7 = "native_production_lifecycle_exp_v7"
OPERATION_V8 = "native_production_lifecycle_v8"
OPERATION = OPERATION_V1  # Preserve the original default wrapper contract.
_OPERATIONS = {"v1": OPERATION_V1, "v2": OPERATION_V2, "v3": OPERATION_V3,
               "v4": OPERATION_V4, "v5": OPERATION_V5, "v6": OPERATION_V6, "v7": OPERATION_V7, "v8": OPERATION_V8}
_TAG = re.compile(r"[A-Z]{3}\Z")
_HANDLE = re.compile(r"0x[0-9A-Fa-f]{1,16}\Z")
_REQUEST_ID = re.compile(r"[A-Za-z0-9_.-]{1,64}\Z")


def _tag(value):
    if not isinstance(value, str) or not _TAG.fullmatch(value):
        raise ValueError("country must be a three-letter uppercase tag")
    return value


def _date(value):
    if type(value) is not int or not 0 < value <= 0x7FFFFFFF:
        raise ValueError("date_raw must be a positive 32-bit integer")
    return value


def _count(value):
    if type(value) is not int or not 0 <= value <= 4096:
        raise ValueError("expected_queue_count must be an integer in 0..4096")
    return value


def _nonnegative(value, name):
    if type(value) is not int or not 0 <= value <= 0x7FFFFFFF:
        raise ValueError(f"{name} must be a nonnegative 32-bit integer")
    return value


def _handle(value, expected_type, name):
    if not isinstance(value, str) or not _HANDLE.fullmatch(value):
        raise ValueError(f"{name} must be a full hexadecimal typed handle")
    handle = int(value[2:], 16)
    if handle == 0 or (handle & 0xFFFFFFFF) != expected_type or (handle >> 32) == 0:
        raise ValueError(f"{name} must have native type {expected_type} and a nonzero id")
    return f"0x{handle:x}"


def _request_id(value):
    if not isinstance(value, str) or not _REQUEST_ID.fullmatch(value):
        raise ValueError("request_id must contain 1..64 safe characters")
    return value


class NativeProductionLifecycle:
    """Typed, journaled calls over the existing NativeGame transport."""

    def __init__(self, game, *, operation=OPERATION):
        if operation not in {OPERATION_V1, OPERATION_V2, OPERATION_V3, OPERATION_V4, OPERATION_V5, OPERATION_V6, OPERATION_V7, OPERATION_V8}:
            raise ValueError("unsupported native production lifecycle operation")
        self.game = game
        self.operation = operation

    def _call(self, payload, request_id):
        return self.game.call(self.operation, payload, request_id=_request_id(request_id))

    def status(self, *, request_id):
        return self._call("status", request_id)

    def inspect(self, country, *, request_id):
        """Read the current production snapshot; v4 adds native line efficiency raws."""
        return self._call("list " + _tag(country), request_id)

    def observed_models(self, country, *, request_id):
        return self._call("models " + _tag(country), request_id)

    def add_line(self, country, date_raw, expected_queue_count, target_variant_handle,
                 *, request_id, post=False, manufacturer_selection=None):
        if type(post) is not bool:
            raise ValueError("post must be boolean")
        verb = "line_add_post" if post else "line_add_build"
        payload = f"{verb} {_tag(country)} {_date(date_raw)} {_count(expected_queue_count)} " \
                  f"{_handle(target_variant_handle, 70, 'target_variant_handle')}"
        if self.operation in {OPERATION_V7, OPERATION_V8}:
            if manufacturer_selection != "none":
                raise ValueError("v7 Add requires explicit manufacturer_selection='none'; MIO selection is not implemented")
            payload += " none"
        elif manufacturer_selection is not None:
            raise ValueError("manufacturer_selection is supported only by v7")
        return self._call(payload, request_id)

    def set_model(self, country, date_raw, line_handle, expected_priority,
                  expected_requested_factories, expected_variant_handle, target_variant_handle,
                  *, request_id, post=False):
        if type(post) is not bool:
            raise ValueError("post must be boolean")
        verb = "line_model_post" if post else "line_model_build"
        payload = f"{verb} {_tag(country)} {_date(date_raw)} " \
                  f"{_handle(line_handle, 56, 'line_handle')} " \
                  f"{_nonnegative(expected_priority, 'expected_priority')} " \
                  f"{_nonnegative(expected_requested_factories, 'expected_requested_factories')} " \
                  f"{_handle(expected_variant_handle, 70, 'expected_variant_handle')} " \
                  f"{_handle(target_variant_handle, 70, 'target_variant_handle')}"
        return self._call(payload, request_id)

    def remove_line(self, country, date_raw, line_handle, expected_priority,
                    expected_requested_factories, expected_variant_handle,
                    *, request_id, post=False):
        if type(post) is not bool:
            raise ValueError("post must be boolean")
        verb = "line_remove_post" if post else "line_remove_build"
        payload = f"{verb} {_tag(country)} {_date(date_raw)} " \
                  f"{_handle(line_handle, 56, 'line_handle')} " \
                  f"{_nonnegative(expected_priority, 'expected_priority')} " \
                  f"{_nonnegative(expected_requested_factories, 'expected_requested_factories')} " \
                  f"{_handle(expected_variant_handle, 70, 'expected_variant_handle')}"
        return self._call(payload, request_id)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--journal", type=Path, required=True)
    parser.add_argument("--request-id", required=True)
    parser.add_argument("--variant", choices=tuple(_OPERATIONS), default="v1")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status")
    for name in ("inspect", "models"):
        command_parser = sub.add_parser(name)
        command_parser.add_argument("country")
    add = sub.add_parser("add")
    add.add_argument("country"); add.add_argument("date_raw", type=int)
    add.add_argument("expected_queue_count", type=int); add.add_argument("target_variant_handle")
    add.add_argument("--manufacturer-selection", choices=("none",))
    add.add_argument("--post", action="store_true", help="post instead of build-only")
    set_model = sub.add_parser("set-model")
    set_model.add_argument("country"); set_model.add_argument("date_raw", type=int)
    set_model.add_argument("line_handle"); set_model.add_argument("expected_priority", type=int)
    set_model.add_argument("expected_requested_factories", type=int)
    set_model.add_argument("expected_variant_handle"); set_model.add_argument("target_variant_handle")
    set_model.add_argument("--post", action="store_true", help="post instead of build-only")
    remove = sub.add_parser("remove")
    remove.add_argument("country"); remove.add_argument("date_raw", type=int)
    remove.add_argument("line_handle"); remove.add_argument("expected_priority", type=int)
    remove.add_argument("expected_requested_factories", type=int); remove.add_argument("expected_variant_handle")
    remove.add_argument("--post", action="store_true", help="post instead of build-only")
    args = parser.parse_args(argv)

    from native_game import NativeGame
    game = NativeGame(args.pid, args.journal)
    api = NativeProductionLifecycle(game, operation=_OPERATIONS[args.variant])
    if args.command == "status":
        value = api.status(request_id=args.request_id)
    elif args.command == "inspect":
        value = api.inspect(args.country, request_id=args.request_id)
    elif args.command == "models":
        value = api.observed_models(args.country, request_id=args.request_id)
    elif args.command == "add":
        value = api.add_line(args.country, args.date_raw, args.expected_queue_count,
                             args.target_variant_handle, request_id=args.request_id, post=args.post,
                             manufacturer_selection=args.manufacturer_selection)
    elif args.command == "set-model":
        value = api.set_model(args.country, args.date_raw, args.line_handle, args.expected_priority,
                              args.expected_requested_factories, args.expected_variant_handle,
                              args.target_variant_handle, request_id=args.request_id, post=args.post)
    else:
        value = api.remove_line(args.country, args.date_raw, args.line_handle, args.expected_priority,
                                args.expected_requested_factories, args.expected_variant_handle,
                                request_id=args.request_id, post=args.post)
    print(json.dumps(value, ensure_ascii=False))


if __name__ == "__main__":
    main()
