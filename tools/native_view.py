"""Read and set the recording view through the native main-thread API."""
import argparse
import json
from pathlib import Path
import re
from uuid import uuid4

from native_game import NativeGame


MAP_OPERATION = "native_map_view_v1"
PROVINCE_PANEL_OPERATION = "native_map_view_v2"
MAP_MODES = ("default", "air", "naval", "supply", "resistance", "compliance",
             "resources", "factions", "terrain", "infrastructure")


def map_status(game, *, request_id):
    return game.call(MAP_OPERATION, "status", request_id=request_id)["state"]


def set_map_mode(game, expected, desired, date_raw, country_index, *, request_id):
    if expected not in MAP_MODES or desired not in MAP_MODES:
        raise ValueError("unsupported recording map mode")
    if any(type(x) is not int or x <= 0 for x in (date_raw, country_index)):
        raise ValueError("date_raw and country_index must be positive integers")
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,48}", request_id):
        raise ValueError("map mode request ID must be 1–48 letters, digits, dots, dashes or underscores")
    result = game.call(MAP_OPERATION, f"map_mode {expected} {desired} {date_raw} {country_index}",
                       request_id=request_id, allow_pending_replay=False)
    # A fresh read also makes a same-ID resume check the actual current view,
    # rather than accepting a successful but obsolete past receipt.
    state = map_status(game, request_id=f"{request_id}.verify.{uuid4().hex[:8]}")
    if (state.get("map_mode"), state.get("date_raw"), state.get("country_index"), state.get("paused")) != (
            desired, date_raw, country_index, True):
        raise RuntimeError(f"map mode effect not observed in the matching paused scene: {state}")
    return {**result, "effect_verified": True, "state": state}


def show_province(game, expected, province, date_raw, country_index, *, request_id):
    """Open or update the normal own-province details pane, then read the actual pane."""
    if expected is not None and (type(expected) is not int or expected <= 0):
        raise ValueError("expected province must be a positive ID or None for a closed pane")
    if any(type(number) is not int or number <= 0 for number in (province, date_raw, country_index)):
        raise ValueError("province, date_raw and country_index must be positive integers")
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,48}", request_id):
        raise ValueError("province view request ID must be 1–48 letters, digits, dots, dashes or underscores")
    old_province = "-" if expected is None else str(expected)
    payload = f"show_province {old_province} {province} {date_raw} {country_index}"
    result = game.call(PROVINCE_PANEL_OPERATION, payload, request_id=request_id,
                       allow_pending_replay=False)
    observed = game.call(PROVINCE_PANEL_OPERATION, "province_panel_status",
                         request_id=f"{request_id}.verify.{uuid4().hex[:8]}")["state"]
    if (observed.get("province_id"), observed.get("date_raw"), observed.get("country_index"),
            observed.get("panel_open")) != (province, date_raw, country_index, True):
        raise RuntimeError(f"requested province details pane was not observed: {observed}")
    return {**result, "effect_verified": True, "state": observed}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pid", required=True, type=int)
    parser.add_argument("--journal", required=True, type=Path)
    parser.add_argument("--request-id", required=True)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("status")
    hud = commands.add_parser("hud")
    hud.add_argument("expected_hidden", choices=("0", "1"))
    hud.add_argument("desired_hidden", choices=("0", "1"))
    lock = commands.add_parser("lock_camera")
    lock.add_argument("expected", choices=("0", "1"))
    lock.add_argument("desired", choices=("0", "1"))
    center = commands.add_parser("center_province")
    center.add_argument("province", type=int)
    frame = commands.add_parser("frame_province")
    frame.add_argument("province", type=int)
    frame.add_argument("height", type=int)
    commands.add_parser("map_status")
    mode = commands.add_parser("map_mode")
    mode.add_argument("expected", choices=MAP_MODES)
    mode.add_argument("desired", choices=MAP_MODES)
    mode.add_argument("date_raw", type=int)
    mode.add_argument("country_index", type=int)
    commands.add_parser("province_panel_status")
    province = commands.add_parser("show_province")
    province.add_argument("expected_province", help="Existing panel province ID, or '-' for none")
    province.add_argument("province", type=int)
    province.add_argument("date_raw", type=int)
    province.add_argument("country_index", type=int)
    args = parser.parse_args()
    game = NativeGame(args.pid, args.journal)
    if args.command == "province_panel_status":
        result = game.call(PROVINCE_PANEL_OPERATION, args.command, request_id=args.request_id)["state"]
        print(json.dumps(result, ensure_ascii=False))
        return
    if args.command == "show_province":
        expected = None if args.expected_province == "-" else int(args.expected_province)
        result = show_province(game, expected, args.province, args.date_raw,
                               args.country_index, request_id=args.request_id)
        print(json.dumps(result, ensure_ascii=False))
        return
    if args.command in ("map_status", "map_mode"):
        if args.command == "map_status":
            result = map_status(game, request_id=args.request_id)
        else:
            result = set_map_mode(game, args.expected, args.desired, args.date_raw,
                                  args.country_index, request_id=args.request_id)
        print(json.dumps(result, ensure_ascii=False))
        return
    payload = args.command
    if args.command == "hud":
        payload += f" {args.expected_hidden} {args.desired_hidden}"
    elif args.command == "lock_camera":
        payload += f" {args.expected} {args.desired}"
    elif args.command == "center_province":
        payload += f" {args.province}"
    elif args.command == "frame_province":
        payload += f" {args.province} {args.height}"
    print(json.dumps(game.call("native_view_v3", payload, request_id=args.request_id), ensure_ascii=False))


if __name__ == "__main__":
    main()
