"""Enable or suppress ordinary hover tooltips through the native main-thread API."""
import argparse
import json
from pathlib import Path

from native_game import NativeGame


def make_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", choices=("v1", "v2"), default="v1",
                        help="v1: enabled flag only; v2: also hide existing tooltip window")
    parser.add_argument("--pid", required=True, type=int)
    parser.add_argument("--journal", required=True, type=Path)
    parser.add_argument("--request-id", required=True)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("status")
    setting = commands.add_parser("set")
    setting.add_argument("expected_enabled", choices=("0", "1"))
    setting.add_argument("desired_enabled", choices=("0", "1"))
    return parser


def main(argv=None):
    args = make_parser().parse_args(argv)
    payload = args.command
    if args.command == "set":
        payload += f" {args.expected_enabled} {args.desired_enabled}"
    game = NativeGame(args.pid, args.journal)
    result = game.call(f"native_tooltip_{args.version}", payload, request_id=args.request_id)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
