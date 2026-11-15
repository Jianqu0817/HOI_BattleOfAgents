"""Typed, explicitly journaled CLI for versioned continuous-focus operations.

The wrapper never reads process memory or reconstructs command state. Supply the
exact guard values returned by `inspect`; build commands never post. V2 is the
default; choose the formal V4 operation with ``--variant v4`` explicitly.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re


OPERATION = "native_progression_exp_v2"
OPERATION_V3 = "native_progression_v3"
OPERATION_V4 = "native_progression_v4"
_OPERATIONS = {"v2": OPERATION, "v3": OPERATION_V3, "v4": OPERATION_V4}
_ENGINE_ID = re.compile(r"[A-Za-z0-9_.-]{1,200}\Z")
_TAG = re.compile(r"[A-Z]{3}\Z")


def _date(value):
    if type(value) is not int or not 0 < value <= 0x7fffffff:
        raise ValueError("date_raw must be a positive 32-bit integer")
    return value


def _pp(value):
    if type(value) is not int or not -(1 << 63) <= value < (1 << 63):
        raise ValueError("expected_pp_raw must be a signed 64-bit integer")
    return value


def _tag(value):
    if not isinstance(value, str) or not _TAG.fullmatch(value):
        raise ValueError("country must be a three-letter uppercase tag")
    return value


def _expected_id(value):
    if value != "-" and (not isinstance(value, str) or not _ENGINE_ID.fullmatch(value)):
        raise ValueError("expected focus IDs must be an engine ID or '-' when absent")
    return value


def _target_id(value):
    if not isinstance(value, str) or not _ENGINE_ID.fullmatch(value):
        raise ValueError("continuous focus target must be an engine ID")
    return value


class NativeProgression:
    """Small typed layer over the existing NativeGame journaled call interface."""

    def __init__(self, game, *, operation=OPERATION):
        if operation not in {OPERATION, OPERATION_V3, OPERATION_V4}:
            raise ValueError("unsupported native progression operation")
        self.game = game
        self.operation = operation

    def _call(self, payload, request_id):
        if not isinstance(request_id, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", request_id):
            raise ValueError("request_id must contain 1..64 safe characters")
        return self.game.call(self.operation, payload, request_id=request_id)

    def status(self, *, request_id):
        return self._call("status", request_id)

    def inspect(self, country, *, request_id):
        return self._call("inspect " + _tag(country), request_id)

    def set_continuous_focus(self, country, date_raw, expected_regular_focus,
                             expected_continuous_focus, expected_pp_raw, target_focus,
                             *, request_id, post=False):
        if type(post) is not bool:
            raise ValueError("post must be boolean")
        verb = "set_post" if post else "set_build"
        payload = f"{verb} {_date(date_raw)} {_tag(country)} {_expected_id(expected_regular_focus)} " \
                  f"{_expected_id(expected_continuous_focus)} {_pp(expected_pp_raw)} {_target_id(target_focus)}"
        return self._call(payload, request_id)

    def drop_continuous_focus(self, country, date_raw, expected_regular_focus,
                              expected_continuous_focus, expected_pp_raw,
                              *, request_id, post=False):
        if type(post) is not bool:
            raise ValueError("post must be boolean")
        verb = "drop_post" if post else "drop_build"
        payload = f"{verb} {_date(date_raw)} {_tag(country)} {_expected_id(expected_regular_focus)} " \
                  f"{_expected_id(expected_continuous_focus)} {_pp(expected_pp_raw)}"
        return self._call(payload, request_id)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--journal", type=Path, required=True)
    parser.add_argument("--request-id", required=True)
    parser.add_argument("--variant", choices=tuple(_OPERATIONS), default="v2")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status")
    inspect = sub.add_parser("inspect")
    inspect.add_argument("country")
    for name in ("set-build", "set-post"):
        action = sub.add_parser(name)
        action.add_argument("country")
        action.add_argument("date_raw", type=int)
        action.add_argument("expected_regular_focus")
        action.add_argument("expected_continuous_focus")
        action.add_argument("expected_pp_raw", type=int)
        action.add_argument("target_focus")
    for name in ("drop-build", "drop-post"):
        action = sub.add_parser(name)
        action.add_argument("country")
        action.add_argument("date_raw", type=int)
        action.add_argument("expected_regular_focus")
        action.add_argument("expected_continuous_focus")
        action.add_argument("expected_pp_raw", type=int)
    args = parser.parse_args(argv)

    # Keep process identification and durable request receipts on NativeGame.
    from native_game import NativeGame
    game = NativeGame(args.pid, args.journal)
    progression = NativeProgression(game, operation=_OPERATIONS[args.variant])
    if args.command == "status":
        value = progression.status(request_id=args.request_id)
    elif args.command == "inspect":
        value = progression.inspect(args.country, request_id=args.request_id)
    elif args.command.startswith("set-"):
        value = progression.set_continuous_focus(
            args.country, args.date_raw, args.expected_regular_focus,
            args.expected_continuous_focus, args.expected_pp_raw, args.target_focus,
            request_id=args.request_id, post=args.command == "set-post")
    else:
        value = progression.drop_continuous_focus(
            args.country, args.date_raw, args.expected_regular_focus,
            args.expected_continuous_focus, args.expected_pp_raw,
            request_id=args.request_id, post=args.command == "drop-post")
    print(json.dumps(value, ensure_ascii=False))


if __name__ == "__main__":
    main()

