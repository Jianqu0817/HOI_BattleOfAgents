"""Experimental own-country advisor commands; build-only by default.

v1/v2 preserve the army-chief appointment interface. v3 accepts a runtime role,
guards its full active set, and quotes old removal plus new appointment costs.
Use inspect and quote first; post/readback remain separate from queue acceptance.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re

OPERATION = "native_advisors_exp_v1"
OPERATION_V2 = "native_advisors_exp_v2"
OPERATION_V3 = "native_advisors_exp_v3"
OPERATION_V4 = "native_advisors_exp_v4"
OPERATION_V5 = "native_advisors_exp_v5"
OPERATION_V6 = "native_advisors_exp_v6"
OPERATION_V7 = "native_advisors_v7"
OPERATION_V9 = "native_advisors_v9"


def _country(value):
    if value not in ("GER", "ITA"):
        raise ValueError("experimental country scope is GER or ITA")
    return value


def _tag(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Z]{3}", value):
        raise ValueError("expected a three-letter uppercase country tag")
    return value


def _active_set(value):
    if value == "-": return value
    if not isinstance(value, str): raise ValueError("invalid active_set")
    ids = value.split(",")
    for item in ids: _id(item)
    if ids != sorted(set(ids)):
        raise ValueError("active_set must use the exact sorted unique IDs returned by quote")
    return value


def _id(value, *, empty=False):
    if empty and value == "-":
        return value
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_]{1,127}", value):
        raise ValueError("expected a runtime character id; '-' denotes an empty old slot")
    return value


def _integer(value, name, *, date=False):
    if type(value) is not int or not (1 if date else 0) <= value <= (0x7fffffff if date else 0x7fffffffffffffff):
        raise ValueError(f"invalid {name}")
    return value


def saved_roles(save_path, country):
    """Reuse the existing own-country saved roles reader; never command handles."""
    from parse_save import load_save
    from country_systems import build_country_systems
    country = _tag(country)
    parsed = load_save(save_path, [country], country_systems=True)
    result = build_country_systems(parsed, country)
    return {"country": country, "date": parsed.get("date"),
            "character_roles": result["query_collections"]["character_roles"],
            "availability": "saved_records_not_native_candidates"}


class NativeAdvisors:
    def __init__(self, game, *, operation=OPERATION):
        if operation not in (OPERATION, OPERATION_V2, OPERATION_V3, OPERATION_V4, OPERATION_V5, OPERATION_V6, OPERATION_V7, OPERATION_V9):
            raise ValueError("unsupported advisor operation")
        self.game = game
        self.operation = operation

    def _call(self, payload, request_id):
        if not isinstance(request_id, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", request_id):
            raise ValueError("request_id must contain 1..64 safe characters")
        return self.game.call(self.operation, payload, request_id=request_id)

    def status(self, *, request_id):
        return self._call("status", request_id)

    def inspect(self, country, *, request_id, role="army_chief"):
        if self.operation in (OPERATION_V3, OPERATION_V4, OPERATION_V5, OPERATION_V6, OPERATION_V7, OPERATION_V9):
            return self._call(f"list {_tag(country)} {_id(role)}", request_id)
        if role != "army_chief": raise ValueError("v1/v2 only support army_chief")
        return self._call("list " + _country(country), request_id)

    def quote(self, country, expected_old, target, *, request_id, role="army_chief"):
        if self.operation in (OPERATION_V3, OPERATION_V4, OPERATION_V5, OPERATION_V6, OPERATION_V7, OPERATION_V9):
            old, new = _id(expected_old, empty=True), _id(target, empty=True)
            if old == new == "-": raise ValueError("old and new cannot both be empty")
            return self._call(f"quote {_tag(country)} {_id(role)} {old} {new}", request_id)
        if role != "army_chief": raise ValueError("v1/v2 only support army_chief")
        return self._call(f"quote {_country(country)} {_id(expected_old, empty=True)} {_id(target)}", request_id)

    def appoint(self, country, date_raw, expected_old, target, political_power_raw,
                command_power_raw, pp_cost_raw, command_power_cost_raw, *, request_id, post=False):
        if self.operation in (OPERATION_V3, OPERATION_V4, OPERATION_V5, OPERATION_V6, OPERATION_V7, OPERATION_V9):
            raise ValueError("v3+ require change() with the complete active_set and total PP quote")
        if type(post) is not bool:
            raise ValueError("post must be boolean")
        verb = "appoint_post" if post else "appoint_build"
        args = [_country(country), _integer(date_raw, "date_raw", date=True),
                _id(expected_old, empty=True), _id(target),
                _integer(political_power_raw, "political_power_raw"),
                _integer(command_power_raw, "command_power_raw"),
                _integer(pp_cost_raw, "pp_cost_raw"),
                _integer(command_power_cost_raw, "command_power_cost_raw")]
        return self._call(verb + " " + " ".join(map(str, args)), request_id)

    def change(self, country, role, date_raw, expected_active_set, expected_old, target,
               political_power_raw, command_power_raw, total_pp_cost_raw, command_power_cost_raw,
               *, request_id, post=False, cp_context=None):
        """v3 add, replace or remove, binding every currently selected role instance."""
        if self.operation not in (OPERATION_V3, OPERATION_V4, OPERATION_V5, OPERATION_V6, OPERATION_V7, OPERATION_V9):
            raise ValueError("change requires the v3+ advisor operation")
        if type(post) is not bool: raise ValueError("post must be boolean")
        old, new = _id(expected_old, empty=True), _id(target, empty=True)
        if old == new == "-": raise ValueError("old and new cannot both be empty")
        args = [_tag(country), _id(role), _integer(date_raw, "date_raw", date=True),
                _active_set(expected_active_set), old, new,
                _integer(political_power_raw, "political_power_raw"),
                _integer(command_power_raw, "command_power_raw"),
                _integer(total_pp_cost_raw, "total_pp_cost_raw"),
                _integer(command_power_cost_raw, "command_power_cost_raw")]
        if self.operation in (OPERATION_V4, OPERATION_V5, OPERATION_V6, OPERATION_V7, OPERATION_V9):
            pattern = r"-?[0-9]+(?:,-?[0-9]+){8}" if self.operation in (OPERATION_V5, OPERATION_V6, OPERATION_V7, OPERATION_V9) else r"[0-9]+(?:,[0-9]+){8}"
            if not isinstance(cp_context, str) or not re.fullmatch(pattern, cp_context):
                raise ValueError("v4+ requires the exact nine-field cp_context returned by quote")
            values = [int(value) for value in cp_context.split(",")]
            for index, value in enumerate(values):
                if self.operation in (OPERATION_V5, OPERATION_V6, OPERATION_V7, OPERATION_V9) and index in (1, 4, 6, 8):
                    if not -0x7fffffffffffffff <= value <= 0x7fffffffffffffff: raise ValueError("invalid signed cp_context")
                else: _integer(value, "cp_context")
            if any(values[index] not in (0, 1) for index in (2, 3, 5)):
                raise ValueError("invalid cp_context boolean")
            args.append(cp_context)
        elif cp_context is not None:
            raise ValueError("cp_context belongs only to v4+")
        return self._call(("change_post" if post else "change_build") + " " + " ".join(map(str, args)), request_id)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pid", type=int)
    parser.add_argument("--journal", type=Path)
    parser.add_argument("--request-id")
    parser.add_argument("--variant", choices=("v1", "v2", "v3", "v4", "v5", "v6", "v7", "v9"), default="v1")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status")
    inspect = sub.add_parser("inspect"); inspect.add_argument("country"); inspect.add_argument("--role", default="army_chief")
    roles = sub.add_parser("saved-roles"); roles.add_argument("save", type=Path); roles.add_argument("country")
    quote = sub.add_parser("quote")
    quote.add_argument("country"); quote.add_argument("expected_old"); quote.add_argument("target")
    quote.add_argument("--role", default="army_chief")
    appoint = sub.add_parser("appoint")
    appoint.add_argument("country"); appoint.add_argument("date_raw", type=int)
    appoint.add_argument("expected_old"); appoint.add_argument("target")
    for name in ("political_power_raw", "command_power_raw", "pp_cost_raw", "command_power_cost_raw"):
        appoint.add_argument(name, type=int)
    appoint.add_argument("--post", action="store_true")
    change = sub.add_parser("change")
    change.add_argument("country"); change.add_argument("role"); change.add_argument("date_raw", type=int)
    change.add_argument("expected_active_set"); change.add_argument("expected_old"); change.add_argument("target")
    for name in ("political_power_raw", "command_power_raw", "total_pp_cost_raw", "command_power_cost_raw"):
        change.add_argument(name, type=int)
    change.add_argument("--post", action="store_true")
    change.add_argument("--cp-context")
    args = parser.parse_args(argv)
    if args.command == "saved-roles":
        value = saved_roles(args.save, args.country)
    else:
        if args.pid is None or args.journal is None or args.request_id is None:
            parser.error("native calls require --pid, --journal and --request-id")
        from native_game import NativeGame
        api = NativeAdvisors(NativeGame(args.pid, args.journal),
                             operation={"v1": OPERATION, "v2": OPERATION_V2, "v3": OPERATION_V3, "v4": OPERATION_V4, "v5": OPERATION_V5, "v6": OPERATION_V6, "v7": OPERATION_V7, "v9": OPERATION_V9}[args.variant])
        if args.command == "status":
            value = api.status(request_id=args.request_id)
        elif args.command == "inspect":
            value = api.inspect(args.country, request_id=args.request_id, role=args.role)
        elif args.command == "quote":
            value = api.quote(args.country, args.expected_old, args.target, request_id=args.request_id, role=args.role)
        elif args.command == "change":
            value = api.change(args.country, args.role, args.date_raw, args.expected_active_set,
                               args.expected_old, args.target, args.political_power_raw, args.command_power_raw,
                               args.total_pp_cost_raw, args.command_power_cost_raw,
                               request_id=args.request_id, post=args.post, cp_context=args.cp_context)
        else:
            value = api.appoint(args.country, args.date_raw, args.expected_old, args.target,
                                args.political_power_raw, args.command_power_raw,
                                args.pp_cost_raw, args.command_power_cost_raw,
                                request_id=args.request_id, post=args.post)
    print(json.dumps(value, ensure_ascii=False))


if __name__ == "__main__":
    main()

