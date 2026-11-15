"""Prepare a frozen recording checkout and two private userdirs; never launch a game.

Copies the working tree, including uncommitted sources, rather than checking out
HEAD. Runtime credentials, old campaign journals and historical run scripts are
not copied. Existing destinations are never reused or overwritten.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
from datetime import datetime, timezone

from native_sandbox import prepare_sandbox

SOURCE_DIRS = ("tools", "native", "docs", "configs", "mod", "assets", "third_party")
ROOT_FILES = ("AGENTS.md", "README.md", "NOTICE.md", "requirements.txt",
              "Start-IRON.cmd", ".gitignore", ".gitattributes")
SKIP_DIRS = {".git", "__pycache__", ".venv", "credentials", "secrets", "models"}
RECENT_FLAGS = ("native_army_plan_chain_assignment", "native_air_transfer",
                "native_navy_home", "native_supply_motorization",
                "native_logistics_construction", "native_division_template_in_use",
                "native_recruitment")


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def excluded(path):
    path = Path(path)
    return (bool(set(path.parts) & SKIP_DIRS) or path.name.startswith(".env")
            or path.name.endswith((".local.json", ".pyc", ".key", ".pem", ".zip"))
            or path.name == "tts.minimax.cast.json")


def copy_tree(source, destination, inventory, *, prefix):
    for directory, dirs, names in os.walk(source, followlinks=False):
        dirs[:] = [name for name in dirs
                   if not excluded(Path(directory) / name)
                   and not (Path(directory) / name).is_symlink()]
        for name in names:
            src = Path(directory) / name
            if excluded(src) or src.is_symlink():
                continue
            relative = src.relative_to(source)
            dst = destination / relative
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            inventory.append({"path": (Path(prefix) / relative).as_posix(),
                              "bytes": src.stat().st_size})


def save_date(path):
    with Path(path).open("rb") as stream:
        header = stream.read(65536)
    if not header.startswith(b"HOI4txt"):
        raise ValueError("explicit text saves required")
    match = re.search(rb'(?m)^\s*date\s*=\s*"?([0-9]+\.[0-9]+\.[0-9]+\.[0-9]+)', header)
    if not match:
        raise ValueError("text save has no header date")
    return match.group(1).decode("ascii")


def prepare(source, recording, *, recording_userdir, recording_save,
            development_userdir, development_save, game_dir, python, name,
            approved_modules=(), evidence_files=()):
    source, recording = Path(source).resolve(), Path(recording).resolve()
    if (recording == source or recording.is_relative_to(source)
            or source.is_relative_to(recording)):
        raise ValueError("recording checkout must be outside the development checkout")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
        raise ValueError("invalid preparation name")
    dev_state, rec_state = source / "runs" / name, recording / "runs" / name
    if recording.exists() or dev_state.exists():
        raise FileExistsError("choose new recording checkout and preparation name")
    dates = {"recording": save_date(recording_save), "development": save_date(development_save)}
    # All required inputs are checked before writing a checkout or private userdir.
    required = [source / relative for relative in (*approved_modules, *evidence_files)]
    required += [source / "configs/campaign.native.example.json", Path(python),
                 Path(game_dir) / "hoi4.exe", Path(recording_userdir) / "dlc_load.json",
                 Path(development_userdir) / "dlc_load.json"]
    for path in required:
        if not path.is_file():
            raise FileNotFoundError(path)
    for relative in (*approved_modules, *evidence_files):
        path = Path(relative)
        if path.is_absolute() or ".." in path.parts:
            raise ValueError("bundle paths must be relative to the source checkout")
    recording.mkdir(parents=True)
    inventory = []
    for relative in ROOT_FILES:
        src = source / relative
        if src.is_file():
            shutil.copy2(src, recording / relative)
            inventory.append({"path": relative, "bytes": src.stat().st_size})
    for relative in SOURCE_DIRS:
        src = source / relative
        if src.is_dir():
            copy_tree(src, recording / relative, inventory, prefix=relative)
    # This dependency supplies static map/script readers, not gameplay control.
    dependency = source / ".deps/hoi4-live-tools"
    if dependency.is_dir():
        copy_tree(dependency / "hoi4_live", recording / ".deps/hoi4-live-tools/hoi4_live",
                  inventory, prefix=".deps/hoi4-live-tools/hoi4_live")
    # Freeze existing native binaries at their original relative paths. This is
    # an archive, NOT an instruction to load every historical operation/version.
    binary_count = 0
    for directory, dirs, names in os.walk(source / "runs", followlinks=False):
        dirs[:] = [part for part in dirs if part not in SKIP_DIRS
                   and not (Path(directory) / part).is_symlink()]
        for filename in names:
            src = Path(directory) / filename
            if src.suffix.lower() not in {".dll", ".exe"} or src.is_symlink():
                continue
            relative = src.relative_to(source)
            dst = recording / relative
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            inventory.append({"path": relative.as_posix(), "bytes": src.stat().st_size})
            binary_count += 1
    for relative in evidence_files:
        dst = recording / relative
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source / relative, dst)
    agents = recording / "AGENTS.md"
    if agents.is_file():
        prior = agents.read_text(encoding="utf-8-sig")
        agents.write_text("# 当前工作区：冻结录制线\n\n"
                          "本工作区只负责游戏录制；业务源码与原生 DLL 保持冻结。"
                          "本线运行记录、录制素材和 session 绑定写入本目录；"
                          "开发修改交给 `" + str(source) + "` 的开发分支。"
                          "先读 `docs/双线开工接续.md`。\n\n" + prior, encoding="utf-8")
    base_config = json.loads((source / "configs/campaign.native.example.json").read_text(encoding="utf-8-sig"))
    tracks = {}
    for role, root, state, userdir, save in (
        ("recording", recording, rec_state, recording_userdir, recording_save),
        ("development", source, dev_state, development_userdir, development_save),
    ):
        private = prepare_sandbox(state / "userdata", userdir, save, workspace=root)
        # Repository-local MOD content must follow the frozen checkout too.
        # Steam/workshop dependencies outside the checkout remain read-only.
        if role == "recording":
            for descriptor in (Path(private["userdir"]) / "mod").glob("*.mod"):
                text = descriptor.read_text(encoding="utf-8-sig")
                def rebase(match):
                    old = Path(match.group(2)).resolve()
                    if not old.is_relative_to(source):
                        return match.group(0)
                    target = root / old.relative_to(source)
                    if not target.exists():
                        raise FileNotFoundError("local MOD content absent from snapshot: " + str(target))
                    return match.group(1) + '"' + target.as_posix() + '"'
                text = re.sub(r'(?m)^([ \t]*(?:path|archive)[ \t]*=[ \t]*)"([^"\r\n]+)"', rebase, text)
                descriptor.write_text(text, encoding="utf-8")
        live_config = {"game_dir": str(Path(game_dir).resolve()), "user_dir": private["userdir"],
                       "artifacts_dir": str(state / "static_artifacts"),
                       "mode": "campaign", "play_mode": "fair",
                       "lock": {"path": str(state / "static_reader.lock")}}
        write_json(state / "live_config.json", live_config)
        config = json.loads(json.dumps(base_config))
        config.update({flag: True for flag in RECENT_FLAGS})
        config.update({"countries": ["GER", "ITA"], "step_hours": 24, "turn_limit": 3,
                       "initial_military_save": private["save"], "prepare_players": True,
                       "native_country_systems": True, "native_army_orders": True,
                       "model_config": "configs/model.cast.glm.json",
                       "player_model_configs": {"GER": "configs/model.cast.gpt.json",
                                                "ITA": "configs/model.cast.gemini.json"}})
        config["show"]["profiles"] = {"GER": {}, "ITA": {}}
        config["show"]["native_projection_version"] = "iron.native-brief.v6"
        config["production"]["assignments"] = {"GER": "gpt", "ITA": "gemini", "host": "glm"}
        config_path = state / "campaign.opt-in.json"
        write_json(config_path, config)
        environment = {"HOI4_LIVE_CONFIG": str(state / "live_config.json"),
                       "HOI4_LIVE_GAME_DIR": live_config["game_dir"],
                       "HOI4_LIVE_USER_DIR": private["userdir"],
                       "HOI4_LIVE_ARTIFACTS": live_config["artifacts_dir"],
                       "HOI4_LIVE_CALL_LOG": str(state / "static_reader_calls.jsonl"),
                       "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"}
        quote = lambda value: "'" + str(value).replace("'", "''") + "'"
        lines = ["# Dot-source this script in this track's terminal. It does not launch anything.",
                 "Set-Location -LiteralPath " + quote(root)]
        lines += ["$env:" + key + " = " + quote(value) for key, value in environment.items()]
        lines += ["$env:PYTHONPATH = " + quote(root / "tools")]
        (state / "Enter-Track.ps1").write_text("\n".join(lines) + "\n", encoding="utf-8-sig")
        track = {"role": role, "root": str(root), "state": str(state),
                 "userdir": private["userdir"], "save_dir": str(Path(private["save"]).parent),
                 "initial_save": private["save"], "expected_save_date": dates[role],
                 "campaign_candidate": str(config_path), "candidate_is_not_a_resumed_campaign": True,
                 "campaign_name": name + "_" + role,
                 "pid": None, "creation_time": None, "native_ready": False,
                 "isolation_verified_live": False, "obs_verified": False,
                 "environment": environment, "python": str(Path(python).resolve()),
                 "launch_argv": [str(Path(game_dir) / "hoi4.exe"),
                                 "-userdir=" + private["userdir"], "-continuelastsave"],
                 "approved_recent_module_paths": list(approved_modules)}
        write_json(state / "session.json", track)
        tracks[role] = track
    manifest = {"schema": "iron.dual-track-preparation.v1", "prepared_at": datetime.now(timezone.utc).isoformat(),
                "status": "offline_prepared_not_launched", "source_root": str(source),
                "recording_root": str(recording), "tracks": tracks,
                "source_inventory": inventory, "archived_native_binary_count": binary_count,
                "all_archived_binaries_are_not_an_autoload_list": True,
                "source_copy_includes_uncommitted_files": True,
                "recording_agents_role_header_added": True,
                "excluded": [".git", "old run journals/scripts", "local configs", "credentials",
                             "voice models", "prior recordings/exports"],
                "known_gaps": ["event choices are explicit, campaign still stops for pending events",
                               "construction completion after queue disappearance is not recognized",
                               "peace conferences are not automated"],
                "required_on_start": ["distinct PID and creation time", "native readiness on each new process",
                                      "paused matching date and private save-path proof",
                                      "runtime player AI overrides", "OBS captures recording process only",
                                      "measure simultaneous recording/development resource use"]}
    for state in (dev_state, rec_state):
        write_json(state / "PREPARATION.json", manifest)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("source", "recording", "recording-userdir", "recording-save", "development-userdir",
                "development-save", "game-dir", "python", "bundle"):
        parser.add_argument("--" + arg, type=Path, required=True)
    parser.add_argument("--name", default="dual_track_20261113")
    args = vars(parser.parse_args())
    bundle = json.loads(args.pop("bundle").read_text(encoding="utf-8-sig"))
    result = prepare(**args, approved_modules=bundle["approved_modules"],
                     evidence_files=bundle["evidence_files"])
    print(json.dumps({"status": result["status"], "source_root": result["source_root"],
                      "recording_root": result["recording_root"],
                      "copied_files": len(result["source_inventory"]),
                      "archived_native_binaries": result["archived_native_binary_count"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
