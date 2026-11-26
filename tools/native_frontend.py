"""Manage a private session through the native single-player frontend."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import time
import uuid

from native_capture import BUILD, GAME_SHA256
from native_checkpoint import binary_checkpoint_identity, checkpoint_date, save_checkpoint
from native_game import NativeGame
from show_context import native_date_hours

OPERATION = "native_frontend_v1"
EXIT_OPERATION = "native_session_exit_v1"
ROOT = Path(__file__).resolve().parents[1]
_BASENAME = re.compile(r"[A-Za-z0-9_-]{1,91}\.hoi4")
_TAG = re.compile(r"[A-Z0-9]{3}")
_BOOKMARK = re.compile(r"[A-Za-z0-9_-]{1,96}")
DIFFICULTIES = ("civilian", "recruit", "regular", "veteran", "elite")


class NativeFrontend:
    """One owned process lifetime, one explicit user directory, one durable journal."""

    def __init__(self, game, userdir, creation_time, *, workspace=ROOT):
        self.game = game
        self.userdir = Path(userdir).resolve()
        private_runs = (Path(workspace) / "runs").resolve()
        if (self.userdir == private_runs or not self.userdir.is_relative_to(private_runs)
                or not (self.userdir / "save games").is_dir()):
            raise ValueError("frontend requires a private userdir under the workspace runs directory")
        if type(creation_time) is not int or game.creation_time != creation_time:
            raise ValueError("PID creation time does not match the owned launch binding")

    def _call(self, verb, request_id, *, post=False):
        return self.game.call(OPERATION, verb, request_id=request_id, allow_pending_replay=not post)

    def _main(self, request_id):
        main = self.game.status(request_id=request_id)
        if (main.get("synthetic") is not False or main.get("build") != BUILD or main.get("sha256") != GAME_SHA256
                or main.get("dispatch_source") not in ("frontend", "gameplay")):
            raise RuntimeError("frontend requires the pinned opt-in bridge")
        return main

    def status(self, *, request_id):
        state = self._call("status", request_id)
        actual = state.get("userdir")
        if (state.get("operation") != OPERATION or not isinstance(actual, str)
                or Path(actual).resolve() != self.userdir):
            raise RuntimeError("active game userdir does not match the owned launch binding")
        return state

    def _local_save_path(self, filename, tag):
        if not isinstance(filename, str) or not _BASENAME.fullmatch(filename):
            raise ValueError("save name must be an exact local .hoi4 basename")
        if not isinstance(tag, str) or not _TAG.fullmatch(tag):
            raise ValueError("an exact save player tag is required")
        save_dir = self.userdir / "save games"
        path = save_dir / filename
        if not path.is_file() or path.resolve().parent != save_dir:
            raise ValueError("exact save is missing from the private userdir")
        return path

    def _checkpoint(self, filename, tag, expected_date):
        path = self._local_save_path(filename, tag)
        if checkpoint_date(path) != expected_date:
            raise ValueError("text save date does not match the requested checkpoint")
        with path.open("rb") as stream:
            header = stream.read(4096)
        if not re.search(rb'(?m)^player\s*=\s*"' + tag.encode("ascii") + rb'"\s*$', header):
            raise ValueError("text save player does not match the requested checkpoint")
        return native_date_hours(expected_date)

    @staticmethod
    def _wait(read, ready, *, timeout, error):
        deadline = time.monotonic() + timeout
        for attempt in range(1000):
            try:
                value = read(attempt)
            except RuntimeError as error:
                # The original scene can stop pumping frames during a
                # transition. Only a cancelled read is observed again.
                try:
                    cancelled = json.loads(str(error)).get("kind") == "not_dispatched"
                except (json.JSONDecodeError, AttributeError):
                    cancelled = False
                if not cancelled:
                    raise
            else:
                if ready(value):
                    return value
            if time.monotonic() >= deadline:
                break
            time.sleep(0.15)
        raise RuntimeError(error)

    def verify_started(self, tag, expected_date, expected_index, *, request_id, timeout=60):
        """Read only: independently verify gameplay after a submitted start."""
        self._wait(lambda i: self._main(f"{request_id}.mode{i}"),
                   lambda main: main["dispatch_source"] == "gameplay", timeout=timeout,
                   error="start was submitted but gameplay was not observed; keep the original request")
        state = self.game.country_status(tag, request_id=request_id + ".country")["state"]
        if (state.get("tag") != tag or state.get("country_index") != expected_index
                or state.get("played_index") != expected_index or state.get("paused") is not True
                or state.get("date_raw") != native_date_hours(expected_date)):
            raise RuntimeError("actual gameplay does not match the selected paused checkpoint")
        return state

    def load_and_start(self, filename, tag, expected_date, *, request_id, timeout=60, save_format="text"):
        """From main menu, select the exact private save and start it once."""
        if save_format == "text":
            expected_raw = self._checkpoint(filename, tag, expected_date)
        elif save_format == "binary":
            path = self._local_save_path(filename, tag)
            expected_raw = native_date_hours(expected_date)
            if binary_checkpoint_identity(path) != {"tag": tag, "date_raw": expected_raw}:
                raise ValueError("binary save player or date does not match the requested checkpoint")
        else:
            raise ValueError("save format must be text or binary")
        if (self._main(request_id + ".main")["dispatch_source"] != "frontend"
                or self.status(request_id=request_id + ".before")["scene"] != "main"):
            raise RuntimeError("load and start requires the active main menu; inspect existing receipts")
        single = self._call("open-singleplayer", request_id + ".single", post=True)
        if self.status(request_id=request_id + ".single-seen")["scene"] != "singleplayer":
            raise RuntimeError("single-player menu was not observed")
        opened = self._call("open-load", request_id + ".open", post=True)
        self._wait(lambda i: self.status(request_id=f"{request_id}.browser{i}"),
                   lambda state: state["scene"] == "load_browser", timeout=timeout,
                   error="local save browser was not observed")
        rows = [r for r in self._call("local-saves", request_id + ".list")["saves"] if r["filename"] == filename]
        if len(rows) != 1 or type(rows[0]["country_index"]) is not int or rows[0]["country_index"] <= 0:
            raise RuntimeError("exact compatible local save is not present in the native browser")
        index = rows[0]["country_index"]
        selected = self._call("load-local " + filename, request_id + ".select", post=True)
        setup = self._wait(lambda i: self.status(request_id=f"{request_id}.loaded{i}"),
                           lambda state: state["scene"] == "setup" and state.get("loaded_setup") is not None,
                           timeout=timeout, error="no loaded setup was observed; do not repost the selection")
        expected = {"filename": filename, "date_raw": expected_raw, "country_index": index}
        if setup["loaded_setup"] != expected:
            raise RuntimeError("loaded setup does not match the requested filename, date and player; no start submitted")
        start_verb = "start-loaded"
        if save_format == "binary":
            loaded = self._call("loaded-save-identity", request_id + ".identity")
            if {key: loaded.get(key) for key in (*expected, "tag")} != {**expected, "tag": tag}:
                raise RuntimeError("native binary save player or checkpoint changed; no start submitted")
            start_verb = f"start-loaded-as {tag}"
        start = self._call(f"{start_verb} {filename} {expected_raw} {index}", request_id + ".start", post=True)
        actual = self.verify_started(tag, expected_date, index, request_id=request_id + ".verify", timeout=timeout)
        return {"filename": filename, "before": "main", "open_singleplayer": single,
                "open_browser": opened, "selected": selected, "loaded_setup": setup["loaded_setup"],
                "start": start, "gameplay": actual, "effect_verified": True}


    def custom_rules(self, key=None, *, request_id):
        if key is not None and (not isinstance(key, str) or not _BOOKMARK.fullmatch(key)):
            raise ValueError("an exact native rule key is required")
        return self._call("custom-rules" + (" " + key if key else ""), request_id)["rules"]

    def _rule(self, key, request_id):
        rows = self.custom_rules(key, request_id=request_id)
        if len(rows) != 1 or rows[0].get("key") != key or not rows[0].get("current"):
            raise RuntimeError("exact current native rule is unavailable: " + key)
        return rows[0]

    def new_and_start(self, bookmark, tag, expected_date, *, request_id, timeout=60,
                      historical_ai=None, difficulty=None, custom_rules=None, from_picker=False, map_country=False):
        """Select a current native bookmark and an exact country in its picker or map."""
        if not isinstance(bookmark, str) or not _BOOKMARK.fullmatch(bookmark):
            raise ValueError("an exact native bookmark key is required")
        if not isinstance(tag, str) or not _TAG.fullmatch(tag):
            raise ValueError("an exact country tag is required")
        if historical_ai is not None and type(historical_ai) is not bool:
            raise ValueError("historical_ai must be boolean")
        if difficulty is not None and difficulty not in DIFFICULTIES:
            raise ValueError("unknown game difficulty")
        if custom_rules is not None and (not isinstance(custom_rules, dict) or any(
                not isinstance(v, str) or not _BOOKMARK.fullmatch(v)
                for pair in custom_rules.items() for v in pair)):
            raise ValueError("custom rules require exact native rule and option keys")
        raw = native_date_hours(expected_date)
        if self._main(request_id + ".main")["dispatch_source"] != "frontend":
            raise RuntimeError("new game requires the native frontend")
        first = self.status(request_id=request_id + ".before")
        if from_picker:
            if first["scene"] != "country_picker" and not (map_country and first["scene"] == "setup"):
                raise RuntimeError("continuation requires the existing native country picker or unassigned map")
            picker, mark = first, {"key": bookmark, "date_raw": raw, "already_selected": True}
        else:
            if first["scene"] != "main":
                raise RuntimeError("new game requires the active main menu; inspect existing receipts")
            self._call("open-singleplayer", request_id + ".single", post=True)
            if self.status(request_id=request_id + ".single-seen")["scene"] != "singleplayer":
                raise RuntimeError("single-player menu was not observed")
            self._call("open-new", request_id + ".open", post=True)
            self._wait(lambda i: self.status(request_id=f"{request_id}.scenario{i}"),
                       lambda state: state["scene"] == "scenario", timeout=timeout,
                       error="native scenario picker was not observed")
            rows = self._call("bookmarks", request_id + ".bookmarks")["bookmarks"]
            if rows.count({"key": bookmark, "date_raw": raw}) != 1:
                raise RuntimeError("exact bookmark and date are not offered by the native picker")
            mark = self._call(f"select-bookmark {bookmark} {raw}", request_id + ".bookmark", post=True)
            picker = self._wait(lambda i: self.status(request_id=f"{request_id}.picker{i}"),
                                lambda state: state["scene"] == "country_picker" and state.get("new_setup") is not None,
                                timeout=timeout, error="bookmark selection did not reach the native country picker")
        if picker["new_setup"] != {"bookmark": bookmark, "date_raw": raw, "country_index": 0}:
            raise RuntimeError("native new-game bookmark, date or pending player does not match the selection")
        if map_country:
            candidate = self._call(f"map-country {tag} {raw}", request_id + ".map-candidate")
            index, province = candidate.get("country_index"), candidate.get("province_id")
            if candidate.get("tag") != tag or any(type(x) is not int or x <= 0 for x in (index, province)):
                raise RuntimeError("native map did not return the exact country and land province")
            if picker["scene"] == "country_picker":
                self._call(f"open-country-map {raw}", request_id + ".open-map", post=True)
                unassigned = self._wait(lambda i: self.status(request_id=f"{request_id}.map{i}"),
                                        lambda state: state["scene"] == "setup"
                                        and state.get("new_setup") is not None,
                                        timeout=timeout, error="Other countries did not open the native map")
                if unassigned["new_setup"] != picker["new_setup"]:
                    raise RuntimeError("map opened at a different bookmark or country; no selection submitted")
            country = self._call(f"select-map-country {tag} {raw} {index} {province}",
                                 request_id + ".country", post=True)
        else:
            matches = [row for row in self._call("countries", request_id + ".countries")["countries"] if row["tag"] == tag]
            if len(matches) != 1 or type(matches[0]["country_index"]) is not int or matches[0]["country_index"] <= 0:
                raise RuntimeError("exact country is not offered by the native picker; use --map-country")
            index = matches[0]["country_index"]
            country = self._call(f"select-country {tag} {raw}", request_id + ".country", post=True)
        setup = self._wait(lambda i: self.status(request_id=f"{request_id}.setup{i}"),
                           lambda state: state["scene"] == "setup" and state.get("new_setup") is not None
                           and state["new_setup"]["country_index"] > 0,
                           timeout=timeout, error="country selection did not reach the native setup")
        if setup["new_setup"] != {"bookmark": bookmark, "date_raw": raw, "country_index": index}:
            raise RuntimeError("actual new-game setup has a different bookmark, date or country; no start submitted")
        rules = None
        if historical_ai is not None or difficulty is not None:
            desired = {}
            if historical_ai is not None:
                desired["historical_ai"] = historical_ai
            if difficulty is not None:
                desired["difficulty"] = DIFFICULTIES.index(difficulty)
            before = self._call("setup-rules", request_id + ".rules")["rules"]
            expected_rules = dict(before)
            changes = {}
            for name, value in desired.items():
                old = expected_rules[name]
                if old == value:
                    continue
                changes[name] = self._call(f"set-setup-rule {name} {int(old)} {int(value)} {raw} {index}",
                                           request_id + ".rule-" + name, post=True)
                expected_rules[name] = value
                if self._call("setup-rules", request_id + ".read-" + name)["rules"] != expected_rules:
                    raise RuntimeError("native setup rule readback did not match; no start submitted")
            rules = {"before": before, "changes": changes, "setup": expected_rules}
        custom = {}
        for i, (key, target) in enumerate((custom_rules or {}).items()):
            before_custom = self._rule(key, f"{request_id}.custom{i}")
            if before_custom["options"].count(target) != 1:
                raise RuntimeError("requested option is not offered by the native rule: " + key)
            old = before_custom["current"]
            receipt = None
            if old != target:
                receipt = self._call(f"set-custom-rule {key} {old} {target} {raw} {index}",
                                     f"{request_id}.custom-set{i}", post=True)
                self._wait(lambda j: self._rule(key, f"{request_id}.custom{i}-seen{j}"),
                           lambda row: row["current"] == target, timeout=timeout,
                           error="actual setup custom rule did not change: " + key)
            custom[key] = {"before": old, "setup": target, "receipt": receipt}
        start = self._call(f"start-new {bookmark} {raw} {index}", request_id + ".start", post=True)
        actual = self.verify_started(tag, expected_date, index, request_id=request_id + ".verify", timeout=timeout)
        if rules is not None:
            rules["gameplay"] = self._call("gameplay-rules", request_id + ".applied-rules")["rules"]
            if rules["gameplay"] != rules["setup"]:
                raise RuntimeError("actual gameplay rules do not match the verified new-game setup")
        for i, (key, row) in enumerate(custom.items()):
            row["gameplay"] = self._rule(key, f"{request_id}.custom-playing{i}")["current"]
            if row["gameplay"] != row["setup"]:
                raise RuntimeError("actual gameplay custom rule differs from setup: " + key)
        return {"bookmark": mark, "country": country, "new_setup": setup["new_setup"],
                "start": start, "gameplay": actual, "rules": rules, "custom_rules": custom, "effect_verified": True}

    def save_and_exit(self, tag, expected_date, *, request_id, timeout=60, save_format="text"):
        """Save paused gameplay in its own userdir, then return to the original menu."""
        if save_format not in ("text", "binary"):
            raise ValueError("save format must be text or binary")
        if not isinstance(tag, str) or not _TAG.fullmatch(tag):
            raise ValueError("an exact played country is required")
        raw = native_date_hours(expected_date)
        if self._main(request_id + ".main")["dispatch_source"] != "gameplay":
            raise RuntimeError("return to menu requires actual gameplay")
        self.status(request_id=request_id + ".bound")
        control = self.game.country_status(tag, request_id=request_id + ".country")["state"]
        player = control.get("played_index")
        if (control.get("tag") != tag or type(player) is not int or player <= 0
                or control.get("country_index") != player or control.get("paused") is not True
                or control.get("date_raw") != raw):
            raise RuntimeError("current country or paused date does not match the requested checkpoint")
        availability = self.game.call(EXIT_OPERATION, "status", request_id=request_id + ".exit-status")
        if (availability.get("ready") is not True or availability.get("return_to_menu") is not True
                or availability.get("date_raw") != raw or availability.get("country_index") != player):
            raise RuntimeError("normal return-to-menu action is not ready for the checkpoint")
        checkpoint = save_checkpoint(self.game, self.game.journal / (request_id + ".exit-checkpoint"),
                                     self.userdir / "save games", expected_date,
                                     expected_binary={"tag": tag, "date_raw": raw} if save_format == "binary" else None)
        saved_path = Path(checkpoint["path"])
        if save_format == "text":
            self._checkpoint(saved_path.name, tag, expected_date)
        else:
            self._local_save_path(saved_path.name, tag)
        receipt = self.game.call(EXIT_OPERATION, f"leave {raw} {player}", request_id=request_id + ".leave",
                                 allow_pending_replay=False)
        if receipt.get("submitted") is not True:
            raise RuntimeError("normal return-to-menu action was not acknowledged")
        self._wait(lambda i: self._main(f"{request_id}.menu-mode{i}"),
                   lambda main: main["dispatch_source"] == "frontend", timeout=timeout,
                   error="exit was submitted but no frontend was observed; retain the original request")
        menu = self._wait(lambda i: self.status(request_id=f"{request_id}.menu{i}"),
                          lambda state: state["scene"] == "main", timeout=timeout,
                          error="frontend is active but main menu was not observed; retain the original request")
        return {"checkpoint": checkpoint, "exit": receipt, "scene": menu["scene"], "effect_verified": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binding", type=Path, required=True, help="owned launch JSON: Id, CreationTime, Userdir")
    parser.add_argument("--journal", type=Path, required=True)
    sub = parser.add_subparsers(dest="mode", required=True)
    sub.add_parser("status")
    rules_status = sub.add_parser("custom-rules")
    rules_status.add_argument("--key")
    load = sub.add_parser("load-and-start")
    load.add_argument("filename")
    load.add_argument("--country", required=True)
    load.add_argument("--date", required=True, help="one-based save date, e.g. 1939.12.21.3")
    load.add_argument("--save-format", choices=("text", "binary"), default="text")
    new = sub.add_parser("new-and-start")
    new.add_argument("bookmark", help="native key, e.g. BLITZKRIEG_NAME")
    new.add_argument("--country", required=True)
    new.add_argument("--date", required=True, help="one-based bookmark date")
    new.add_argument("--historical-ai", choices=("on", "off"))
    new.add_argument("--difficulty", choices=DIFFICULTIES)
    new.add_argument("--rule", action="append", metavar="RULE_KEY=OPTION_KEY")
    new.add_argument("--from-picker", action="store_true", help="use the exact already selected bookmark")
    new.add_argument("--map-country", action="store_true", help="select the country from the stock map, not the roster")
    leave = sub.add_parser("save-and-exit")
    leave.add_argument("--country", required=True)
    leave.add_argument("--date", required=True, help="one-based save date, e.g. 1939.12.21.3")
    leave.add_argument("--save-format", choices=("text", "binary"), default="text")
    args = parser.parse_args()
    binding = json.loads(args.binding.read_text(encoding="utf-8-sig"))
    api = NativeFrontend(NativeGame(binding["Id"], args.journal), binding["Userdir"], binding["CreationTime"])
    stamp = "frontend-" + uuid.uuid4().hex[:16]
    if args.mode == "status":
        data = api.status(request_id=stamp)
    elif args.mode == "load-and-start":
        data = api.load_and_start(args.filename, args.country, args.date, request_id=stamp,
                                  save_format=args.save_format)
    elif args.mode == "custom-rules":
        api.status(request_id=stamp + ".bound")
        data = api.custom_rules(args.key, request_id=stamp)
    elif args.mode == "new-and-start":
        requested = {}
        for pair in args.rule or ():
            key, sep, option = pair.partition("=")
            if not sep or key in requested:
                parser.error("--rule requires one unique RULE_KEY=OPTION_KEY per change")
            requested[key] = option
        data = api.new_and_start(args.bookmark, args.country, args.date, request_id=stamp,
                                 historical_ai=None if args.historical_ai is None else args.historical_ai == "on",
                                 difficulty=args.difficulty, custom_rules=requested,
                                 from_picker=args.from_picker, map_country=args.map_country)
    else:
        data = api.save_and_exit(args.country, args.date, request_id=stamp, save_format=args.save_format)
    print(json.dumps(data, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
