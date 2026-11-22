"""Frozen native observations and bounded read-only ownership capture for HOI4."""
from __future__ import annotations
import native_military_access_revoke_actions as access_revoke
import native_justification_actions as justification
import native_division_template_actions as templates
import native_recruitment_actions as recruitment
import native_logistics_construction_actions as logistics
import native_division_template_edit_actions as template_edit

import ctypes
from ctypes import wintypes as wt
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re
import struct
import sys
from types import SimpleNamespace
import uuid

from native_rpc import process_creation_time

BUILD = "6ae9f874_35ea878"
GAME_SHA256 = "bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037"
ROOT = Path(__file__).resolve().parents[1]


class ReadProcess:
    """Attach with VM_READ and QUERY_INFORMATION only; never request write access."""
    def __init__(self, pid):
        self.api = ctypes.WinDLL("kernel32", use_last_error=True)
        self.api.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
        self.api.OpenProcess.restype = wt.HANDLE
        self.api.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p,
                                              ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
        self.api.ReadProcessMemory.restype = wt.BOOL
        self.api.CloseHandle.argtypes = [wt.HANDLE]
        self.api.CloseHandle.restype = wt.BOOL
        self.handle = self.api.OpenProcess(0x10 | 0x400, False, pid)
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())

    def read(self, address, size):
        if not 0 < address < 0x7fffffffffff or not 0 < size <= 2_000_000:
            raise ValueError("invalid bounded memory read")
        buffer, got = ctypes.create_string_buffer(size), ctypes.c_size_t()
        if not self.api.ReadProcessMemory(self.handle, address, buffer, size, ctypes.byref(got)) or got.value != size:
            raise OSError(f"incomplete read at {address:#x}: {got.value}/{size}")
        return buffer.raw

    def close(self):
        if self.handle:
            self.api.CloseHandle(self.handle)
            self.handle = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


def _number(reader, address, fmt="Q"):
    return struct.unpack("<" + fmt, reader.read(address, struct.calcsize(fmt)))[0]


def _array(reader, address, *, maximum):
    # CPdxArray: pointer +0, capacity +8, count +0xC. The CState
    # province array starts at +0x18, hence its count is exactly +0x24.
    data, capacity, count = struct.unpack("<Qii", reader.read(address, 16))
    if not 0 <= count <= capacity <= maximum or (count and not data):
        raise RuntimeError(f"invalid native array at {address:#x}")
    return struct.unpack("<" + "Q" * count, reader.read(data, count * 8)) if count else ()


def _frozen(control, *, date_raw=None):
    if control.get("paused") is not True or type(control.get("date_raw")) is not int:
        raise RuntimeError("capture requires the paused native clock")
    if date_raw is not None and control["date_raw"] != date_raw:
        raise RuntimeError("native date changed during capture")


def read_trajectories(game, main_status, controls, countries, *, reader_factory=ReadProcess):
    """Snapshot planned division paths for every country without tag switching.

    Uses the same pinned country/army layouts as command_move.cpp. A missing
    division is an observation, not proof that a movement order failed.
    """
    if (main_status.get("synthetic") is not False or main_status.get("build") != BUILD
            or main_status.get("sha256") != GAME_SHA256):
        raise RuntimeError("trajectory reader requires the pinned native game build")
    date_raw = next(iter(controls.values()))["date_raw"]
    for control in controls.values():
        _frozen(control, date_raw=date_raw)
    if process_creation_time(game.pid) != game.creation_time:
        raise RuntimeError("game process restarted before trajectory capture")
    base = int(main_status["image_base"], 16)
    result, wars = {}, set()
    with reader_factory(game.pid) as reader:
        state = _number(reader, base + 0x33DD6B0)
        idler = _number(reader, base + 0x33DDB10)

        def witness():
            if (_number(reader, state + 0x468, "i") != date_raw
                    or reader.read(idler + 0x6C1, 1) != b"\x01"
                    or _number(reader, base + 0x33DD6B0) != state):
                raise RuntimeError("native world changed during trajectory capture")

        witness()
        table = _array(reader, state + 0x310, maximum=4096)
        relations = {}

        def active_relations(index):
            if index not in relations:
                if not 0 < index < len(table) or not table[index]:
                    raise RuntimeError("war relation country identity is absent")
                owner = table[index]
                if (_number(reader, owner) != base + 0x2864730
                        or _number(reader, owner + 8, "i") != index):
                    raise RuntimeError("war relation country identity mismatch")
                diplomacy = _number(reader, owner + 0xF88)
                if not diplomacy or _number(reader, diplomacy) != base + 0x29DE5E8:
                    raise RuntimeError("war relation diplomacy identity mismatch")
                relations[index] = set(_array(reader, diplomacy + 0x20, maximum=20000))
            return relations[index]

        from native_turn import action_units, ARMY_KINDS, ROSTER_KINDS
        for country_plan in countries:
            tag = country_plan["tag"]
            army_actions = [a for a in country_plan["actions"] if a["kind"] in ARMY_KINDS]
            wanted = {unit["unit_id"] for action in army_actions for unit in action_units(action)}
            index = controls[tag]["country_index"]
            if not 0 < index < len(table) or not table[index]:
                raise RuntimeError("trajectory country identity is absent")
            country = table[index]
            if (_number(reader, country) != base + 0x2864730
                    or _number(reader, country + 8, "i") != index):
                raise RuntimeError("trajectory country identity mismatch")
            for relation in active_relations(index):
                if _number(reader, relation) != base + 0x29DCC08:
                    continue
                first, second = struct.unpack("<ii", reader.read(relation + 0x10, 8))
                if first == second or index not in (first, second):
                    raise RuntimeError("war relation owner mismatch")
                if relation not in active_relations(first) or relation not in active_relations(second):
                    raise RuntimeError("war relation shared membership mismatch")
                wars.add(tuple(sorted((first, second))))
            if not wanted:
                continue
            found = {}
            for army in _array(reader, country + 0x290, maximum=200000):
                if _number(reader, army) != base + 0x29D6D98:
                    raise RuntimeError("trajectory division identity mismatch")
                handle = _number(reader, army + 0x18)
                uid = handle >> 32
                if uid not in wanted:
                    continue
                if uid in found:
                    raise RuntimeError("trajectory division identity is ambiguous")
                province = _number(reader, army + 0x1F0)
                if not province or _number(reader, province) != base + 0x29EE358:
                    raise RuntimeError("trajectory province identity mismatch")
                path, capacity, count = struct.unpack("<Qii", reader.read(army + 0x200, 16))
                if not 0 <= count <= capacity <= 8192 or (count and not path):
                    raise RuntimeError("trajectory path is invalid")
                found[uid] = {"province": _number(reader, province + 0xA4, "i"),
                              "path": list(struct.unpack("<" + "i" * count, reader.read(path, count * 4))) if count else [],
                              "handle": hex(handle)}
            for action in army_actions:
                members = action_units(action)
                if action["kind"] in ROSTER_KINDS:
                    observed = {"units": [{"unit_id": unit["unit_id"], **found.get(unit["unit_id"], {"available":False})} for unit in members]}
                    available = all(unit["unit_id"] in found for unit in members)
                else:
                    uid=members[0]["unit_id"]; observed=found.get(uid); available=uid in found
                result[action["id"]] = {"country": tag, "action_id": action["id"], "available":available,"observed":observed}
        witness()
    if process_creation_time(game.pid) != game.creation_time:
        raise RuntimeError("game process restarted during trajectory capture")
    labels = {control["country_index"]: tag for tag, control in controls.items()}
    return {"date_raw": date_raw, "source": "native_read_only_memory", "actions": result,
            "public_wars": [{"first": labels.get(a, f"IDX_{a}"), "second": labels.get(b, f"IDX_{b}")}
                            for a, b in sorted(wars)], "war_scope": "involving_planned_countries"}


def read_world(game, main_status, controls, *, reader_factory=ReadProcess):
    """Read province controllers without parsing a save or changing player control.

    Layout is pinned to the bridge's verified executable. Unknown country indices
    retain IDX_n labels; only native diplomacy supplies the selected-country wars.
    """
    if (main_status.get("synthetic") is not False or main_status.get("build") != BUILD
            or main_status.get("sha256") != GAME_SHA256):
        raise RuntimeError("ownership reader requires the pinned native game build")
    base = int(main_status["image_base"], 16)
    if not controls:
        raise ValueError("country control witnesses are required")
    date_raw = next(iter(controls.values()))["date_raw"]
    by_index = {}
    for tag, control in controls.items():
        _frozen(control, date_raw=date_raw)
        index = control["country_index"]
        if index in by_index:
            raise ValueError("country indices must be distinct")
        by_index[index] = tag
    if process_creation_time(game.pid) != game.creation_time:
        raise RuntimeError("game process restarted before ownership capture")
    label = lambda index: by_index.get(index, f"IDX_{index}")
    states, provinces = {}, {}
    with reader_factory(game.pid) as reader:
        state = _number(reader, base + 0x33DD6B0)
        idler = _number(reader, base + 0x33DDB10)

        def witness():
            if (_number(reader, state + 0x468, "i") != date_raw
                    or reader.read(idler + 0x6C1, 1) != b"\x01"
                    or _number(reader, base + 0x33DD6B0) != state):
                raise RuntimeError("native world changed or unpaused during capture")

        witness()
        countries = _array(reader, state + 0x310, maximum=4096)
        seen_states = set()
        for index, country in enumerate(countries):
            if not country:
                continue
            header = reader.read(country, 16)
            if (struct.unpack_from("<Q", header)[0] != base + 0x2864730
                    or struct.unpack_from("<i", header, 8)[0] != index):
                raise RuntimeError("country table identity mismatch")
            for address in _array(reader, country + 0x460, maximum=4096):
                if address in seen_states:
                    continue
                seen_states.add(address)
                block = reader.read(address, 0xD0)
                if struct.unpack_from("<Q", block)[0] != base + 0x29B4D58:
                    raise RuntimeError("state object identity mismatch")
                sid = struct.unpack_from("<i", block, 0x58)[0]
                owner, controller = struct.unpack_from("<ii", block, 0xC8)
                # This country list also includes occupied states. Read the
                # actual owner/controller fields rather than infer from index.
                if sid <= 0 or str(sid) in states or not 0 <= owner < len(countries) or not 0 <= controller < len(countries):
                    raise RuntimeError("state identity/index mismatch")
                states[str(sid)] = {"owner": label(owner), "controller": label(controller)}
                for province in _array(reader, address + 0x18, maximum=20000):
                    block = reader.read(province, 0x190)
                    if (struct.unpack_from("<Q", block)[0] != base + 0x29EE358
                            or struct.unpack_from("<Q", block, 0xC0)[0] != address):
                        raise RuntimeError("province object identity mismatch")
                    pid = struct.unpack_from("<i", block, 0xA4)[0]
                    controller = struct.unpack_from("<i", block, 0x188)[0]
                    if pid <= 0 or str(pid) in provinces:
                        raise RuntimeError("duplicate or invalid province ID")
                    if not 0 <= controller < len(countries):
                        # Same range rule as the state layer above; a corrupt read
                        # must not become an IDX_<negative> label in world.json.
                        raise RuntimeError("province controller index mismatch")
                    provinces[str(pid)] = {"controller": label(controller)}
        witness()
    if process_creation_time(game.pid) != game.creation_time:
        raise RuntimeError("game process restarted during ownership capture")
    return {"date_raw": date_raw, "states": states, "provinces": provinces,
            "countries": {tag: {} for tag in controls}, "public_wars": [],
            "source": {"kind": "native_read_only_memory", "pid": game.pid,
                       "creation_time": game.creation_time, "build": BUILD,
                       "sha256": GAME_SHA256, "unknown_country_labels": "IDX_<index>"}}


def read_campaign_world(game, main_status, controls, observer_tags=()):
    """Label public countries without controlling their AI or reading their units."""
    witnesses = dict(controls)
    prefix = "world-" + uuid.uuid4().hex[:16]
    for tag in observer_tags:
        if not isinstance(tag, str) or not re.fullmatch(r"[A-Z]{3}", tag):
            raise ValueError("observer countries require three-letter tags")
        if tag not in witnesses:
            witnesses[tag] = game.country_status(tag, request_id=prefix + "-" + tag)["state"]
    world = read_world(game, main_status, witnesses)
    relations = read_trajectories(game, main_status, witnesses,
                                 [{"tag": tag, "actions": []} for tag in controls])
    world["public_wars"] = relations["public_wars"]
    world["source"]["observer_countries"] = list(observer_tags)
    return world


@lru_cache(maxsize=1)
def static_context():
    """Reuse static map/adjacency/passability caches without a GUI session."""
    dependency = str(ROOT / ".deps" / "hoi4-live-tools")
    if dependency not in sys.path:
        sys.path.insert(0, dependency)
    from hoi4_live.config import load
    from hoi4_live.gamedata import mapdata, scriptdb
    from army_actions import land_graph, static_passability
    session = SimpleNamespace(cfg=load())
    mods = scriptdb.mods_for(session)
    replaced = [path for path in scriptdb.effective_files("map", session.cfg.game_dir, mods, ext=(".bmp", ".csv"))
                if Path(path).name.lower() in ("provinces.bmp", "definition.csv")
                and Path(path).resolve().parent != (Path(session.cfg.game_dir) / "map").resolve()]
    if replaced:
        raise RuntimeError("loaded map replacement needs separate native map acceptance")
    from hoi4_live.gamedata.loc import Localisation
    map_info = mapdata.for_session(session)
    localisation = Localisation(session.cfg.game_dir, [mod["path"] for mod in mods], language="simp_chinese")
    names = localisation.get_many(["STATE_" + str(sid) for sid in map_info["states"]])
    region_names = localisation.get_many([row.get("name_key") for row in map_info.get("regions", {}).values()])
    return {"map": map_info, "graph": land_graph(session),
            "passability": static_passability(session), "state_names": names, "region_names": region_names}


def _save_date(control):
    # Native control emits ISO time with zero-based hour. Existing save-backed
    # agent observations use the save's one-based hour (00:00 -> .1).
    date, clock = control["date"].split("T")
    year, month, day = map(int, date.split("-"))
    hour = int(clock.split(":")[0]) + 1
    return f"{year}.{month}.{day}.{hour}"


@lru_cache(maxsize=1)
def country_management_static_index():
    from country_management_static import load_static_index
    return load_static_index()


def read_matching_military(save_path, snapshots, *, previous_observations=None, map_context=None,
                           country_management_information=False, management_static_index=None,
                           country_systems_information=False, air_lifecycle_evidence_dir=None, parsed_save=None, parsed_save_output=None, native_world=None, navy_home_evidence_dir=None, supply_motorization_evidence_dir=None):
    """Project only same-date own forces from an explicitly supplied text save.

    The caller supplies the already verified save; this function never saves or
    chooses a file by recency. Missing data stays unknown, not zero.
    """
    if type(country_management_information) is not bool:
        raise ValueError("country_management_information must be boolean")
    if type(country_systems_information) is not bool:
        raise ValueError("country_systems_information must be boolean")
    from army_actions import army_observation
    from native_force_context import force_context_from_parsed
    from parse_save import load_save
    tags = list(snapshots)
    dates = {row["date"] for row in snapshots.values()}
    raw_dates = {row["control"]["date_raw"] for row in snapshots.values()}
    if len(dates) != 1 or len(raw_dates) != 1:
        raise ValueError("Military snapshots require one frozen date")
    date, date_raw = next(iter(dates)), next(iter(raw_dates))
    if previous_observations:
        kept = {}
        for prev_tag, prev_row in previous_observations.items():
            if prev_row.get("date_raw") == date_raw:
                # Same-hour re-capture (war milestone preset / event review at a turn
                # boundary): the baseline has no earlier hour to diff against, so a
                # missing delta is a fact, not a contract error. Later or malformed
                # baselines still fail their per-consumer checks downstream.
                continue
            kept[prev_tag] = prev_row
        previous_observations = kept or None
    parsed = None
    if(parsed_save is not None or parsed_save_output is not None)and save_path is None:raise ValueError('parsed cache requires its explicit matching save path')
    if save_path is not None:
        if parsed_save is not None:
            if (not isinstance(parsed_save,dict)or set(parsed_save)!={'source_path','parsed'}
                or Path(parsed_save['source_path']).resolve()!=Path(save_path).resolve()or not Path(save_path).is_file()or not isinstance(parsed_save['parsed'],dict)):
                raise ValueError('parsed matching-save cache must name this explicit source file')
            parsed=parsed_save['parsed']
        else:
            parsed = load_save(Path(save_path), tags,
                               **({'country_systems': True, 'logistics': True} if country_systems_information else {'logistics':True} if supply_motorization_evidence_dir is not None else {}))
        if parsed.get("date") != date:
            raise ValueError("Military save date does not match frozen native date")
        if parsed_save_output is not None:
            cache_path=Path(parsed_save_output);cache_path.parent.mkdir(parents=True,exist_ok=True)
            content=json.dumps({'source_path':str(Path(save_path).resolve()),'parsed':parsed},ensure_ascii=False,separators=(',',':')).encode('utf-8')
            if cache_path.exists()and cache_path.read_bytes()!=content:raise ValueError('matching-save cache output already has different content')
            if not cache_path.exists():cache_path.write_bytes(content)

    if parsed is not None and country_management_information and management_static_index is None:
        management_static_index = country_management_static_index()
    result = {}
    for tag, snapshot in snapshots.items():
        military = {"schema": "iron.own-military.v1", "country": tag,
                    "date": date, "date_raw": date_raw, "availability": "unknown",
                    "divisions": [], "active_battles": None,
                    "combat_observation_available": False,
                    "reason": "No explicit same-date verified save supplied"}
        if parsed is not None:
            if tag not in parsed.get("countries", {}):
                raise ValueError("Military save lacks selected country: " + tag)
            own = army_observation(parsed, tag)
            # Match both own unit identity and location. Do not append hidden or
            # disappeared save-only divisions to the native force inventory.
            saved = {row["id"]: row for row in own["divisions"]}
            native = snapshot["divisions"]["units"]
            matched = {row["unit_id"] for row in native if row["unit_id"] in saved
                       and saved[row["unit_id"]]["location"] == row["province"]
                       and saved[row["unit_id"]]["path"] == row.get("path", [])}
            military.update(availability="available", reason=None,
                            source={"kind": "matching_text_save", "path": str(Path(save_path).resolve()), "date": date},
                            divisions=[saved[row["unit_id"]] for row in native if row["unit_id"] in matched],
                            unmatched_native_unit_ids=[row["unit_id"] for row in native if row["unit_id"] not in matched],
                            combat_observation_available=own["combat_observation_available"],
                            active_battles=[{**row, "own_division_ids": [uid for uid in row["own_division_ids"] if uid in matched]}
                                            for row in own["active_battles"] if set(row["own_division_ids"]) & matched]
                                           if own["combat_observation_available"] else None)
        if parsed is not None:
            from native_information import information_from_parsed
            military["information_context"] = information_from_parsed(parsed, tag, matched_ids=matched, native_snapshot=snapshot,
                previous=(previous_observations or {}).get(tag, {}).get("information_context"),
                **snapshot.get("information_native_inputs",{}),
                **({"native_world":native_world} if snapshot.get("information_native_inputs",{}).get("railway_neighbors_native") is not None else {}))
            if country_management_information:
                from country_management import build_country_management
                prior = (previous_observations or {}).get(tag, {}).get("information_context", {}).get("country_management")
                military["information_context"]["country_management"] = build_country_management(
                    parsed, tag, previous=prior, static_index=management_static_index)
            if any(name in snapshot.get('management_native',{})for name in ('production_lifecycle','production_active_naval')):
                from native_game import management_snapshot
                from native_production_actions import model_labels
                module='production_lifecycle'if 'production_lifecycle'in snapshot['management_native']else'production_active_naval'
                native = management_snapshot(module, snapshot['management_native'][module]['state'])
                military['information_context']['production_model_labels'] = {
                    'country': tag, 'date': date,
                    'rows': model_labels(parsed, native, (management_static_index or {}).get('names', {}))}
            if 'production_active_naval' in snapshot.get('management_native',{}):
                from native_game import management_snapshot
                from native_production_active_naval_v19 import save_work_checks
                native=management_snapshot('production_active_naval',snapshot['management_native']['production_active_naval']['state'])
                checked=save_work_checks(parsed,native,snapshot['control'])
                if not checked['verified']:raise ValueError('matching save differs from frozen active naval work inventory')
                military['information_context']['active_naval_save_checks']=checked
            if 'supply_motorization_native' in snapshot:
                import native_supply_motorization_actions as supply
                block=snapshot[supply.BLOCK]
                supply.project(parsed,block['state'],tag)
                block['private_evidence']=supply.write_evidence(parsed,tag,date_raw,Path(supply_motorization_evidence_dir)/(tag+'.json'),save_path)
            if 'navy_home_native' in snapshot:
                import native_navy_home as navy_home
                block=snapshot['navy_home_native']
                block['ports']=navy_home.project(parsed,block['state'],native_world,tag)
                block['port_discovery']={'availability':'known','qualification':'controlled_structures_not_fleet_Can','complete_accessible_ports':False}
                block['private_evidence']=navy_home.write_evidence(parsed,tag,date_raw,Path(navy_home_evidence_dir)/(tag+'.json'),save_path)
            if 'air_transfer_native' in snapshot:
                import native_air_transfer as air_transfer
                block=snapshot['air_transfer_native']
                block['bases'],block['wing_labels']=air_transfer.project(parsed,block['state'],block.pop('base_catalog_private'),tag)
            template_domains = [d for d in (templates, *template_edit.DOMAINS) if d.BLOCK in snapshot]
            if template_domains:
                ledger = templates.saved_ledger(parsed, tag)
                for d in template_domains:
                    block = snapshot[d.BLOCK]
                    block.update(saved=ledger, saved_date_raw=date_raw)
                    d.state(block, tag, date_raw)
            if recruitment.BLOCK in snapshot:
                block=snapshot[recruitment.BLOCK]
                block.update(saved=recruitment.saved_ledger(parsed,tag),saved_date_raw=date_raw)
                recruitment.state(block,tag,date_raw)
            if logistics.BLOCK in snapshot:
                block=snapshot[logistics.BLOCK]
                block.update(saved=logistics.saved_ledger(parsed,tag,world=native_world,native_state=block['state']),saved_date_raw=date_raw)
                logistics.state(block,tag,date_raw)
            if country_systems_information:
                from country_systems import build_country_systems
                military["information_context"]["country_systems"] = build_country_systems(
                    parsed, tag, matched_unit_ids=matched, information=military["information_context"],
                    previous_information=(previous_observations or {}).get(tag, {}).get("information_context"))
            if 'air_lifecycle_native'in snapshot:
                import native_air_navy_actions as sea_air
                if air_lifecycle_evidence_dir is None:raise ValueError('private lifecycle evidence destination required')
                ref=sea_air.write_private_evidence(parsed,tag,date_raw,Path(air_lifecycle_evidence_dir)/(tag+'.json'),source_save=save_path)
                snapshot['air_lifecycle_native']['private_evidence']=ref
            military["force_context"] = force_context_from_parsed(parsed, tag, map_context, snapshot)
            military["force_context"]["source"]["path"] = str(Path(save_path).resolve())
        previous = (previous_observations or {}).get(tag)
        if previous is not None:
            if previous.get("country") != tag or previous.get("date_raw", date_raw) >= date_raw:
                raise ValueError("Military baseline must be earlier and belong to the same country")
            military["previous"] = {"country": tag, "date_raw": previous["date_raw"],
                                    "divisions": previous.get("divisions", []),
                                    "active_battles": previous.get("army", {}).get("active_battles"),
                                    "combat_observation_available": previous.get("army", {}).get("combat_observation_available", False)}
        if parsed is not None:
            from army_actions import many, items
            faction = next((row for row in many(parsed.get("public_factions", parsed.get("faction")))
                            if isinstance(row, dict) and tag in items(row.get("members"))), None)
            military["supply_route_context"] = {"country": tag, "date_raw": date_raw,
                "military_access_countries": sorted(set(items(faction.get("members"))) - {tag}) if faction else [],
                "source": "same_date_public_faction_membership"}
            if map_context:
                from army_actions import _controller
                military["supply_route_context"]["own_ports"] = [
                    {"province": int(pid), "level": province["buildings"]["naval_base"]["level"]}
                    for pid, province in parsed.get("provinces", {}).items()
                    if isinstance(province, dict) and isinstance(province.get("buildings", {}).get("naval_base"), dict)
                    and province["buildings"]["naval_base"].get("level", 0) > 0
                    and _controller(parsed, int(pid), map_context["map"]) == tag]
        result[tag] = military
    return result


def capture(game, tags, outputdir, matchid, turnid, history=None, *, map_context=None, observer_tags=(), war_target_tags=(),
            matching_save_path=None, previous_observations=None, native_army_orders=False, native_army_groups=False,
            native_country_management=False, enable_management_actions=False, management_proposals=None,
            native_country_systems=False, native_recruitment=False, native_logistics_construction=False, native_division_templates=False, native_division_template_edit=False, native_division_template_in_use=False, native_construction=False, native_decisions=False, native_progression=False, native_construction_enqueue=False, native_research_replace=False, native_army_organization=False, native_army_reassignment=False, native_army_tree=False, native_army_commanders=False, native_army_tree_extension=False, native_army_plan_execution=False, native_army_plan_lifecycle=False, native_army_offensive=False, native_army_plan_management=False, native_army_plan_chain_assignment=False, native_army_hierarchy=False, native_army_lifecycle=False, native_diplomacy_requests=False, native_diplomacy_send=False, native_diplomacy_reply=False, native_military_access_revoke=False, native_justification=False, native_production_lifecycle=False, native_production_extended=False, native_production_active_naval=False, native_resource_trade=False, native_advisors=False, native_resource_trade_lifecycle=False, native_resource_trade_all_resources=False, native_air_operations=False, native_air_transfer=False, native_navy_home=False, native_supply_motorization=False, native_air_lifecycle=False, native_navy_operations=False, native_information_queries=None, matching_parsed_save=None, parsed_save_output=None):
    """Capture selected countries at one date, restoring original player in finally.

    NativeGame owns durable call intents/receipts. This collector changes only the
    selected player temporarily; it does not toggle AI, advance time, or save.
    war_target_tags opts into extra bilateral relations and own legal war goals,
    without adding those targets to player-control or unit captures.
    """
    from native_observation import build_observation
    tags = list(tags)
    if not isinstance(war_target_tags, (list, tuple)) or any(
            not isinstance(tag, str) or not re.fullmatch(r"[A-Z]{3}", tag) for tag in war_target_tags):
        raise ValueError("war_target_tags must be a list or tuple of three-letter uppercase country tags")
    war_target_tags = list(dict.fromkeys(war_target_tags))
    from native_information_requests import validate_queries as validate_information_queries,collect_country
    information_queries=validate_information_queries(native_information_queries,tags)
    if any(target.get('division_template_slots') for target in information_queries.values()) and native_division_template_in_use is not True:raise ValueError('Template slot queries require explicit in-use domain opt-in')
    if information_queries and(not native_country_systems or matching_save_path is None):raise ValueError('native information targets require native_country_systems and an explicit matching save')
    if native_supply_motorization and matching_save_path is None:raise ValueError('supply motorization requires explicit matching own save')
    if native_navy_home and matching_save_path is None:raise ValueError('navy home requires explicit matching own save')
    if native_air_transfer and matching_save_path is None:raise ValueError('air transfer requires an explicit matching own save for base discovery')
    if type(native_division_template_edit) is not bool:raise ValueError("native_division_template_edit must be boolean")
    if native_division_template_edit and matching_save_path is None:raise ValueError("template edit requires explicit matching save baseline")
    if type(native_division_templates) is not bool: raise ValueError("native_division_templates must be boolean")
    if native_division_templates and matching_save_path is None: raise ValueError("template lifecycle requires an explicit matching save baseline")
    if type(native_recruitment) is not bool:raise ValueError("native_recruitment must be boolean")
    if native_recruitment and matching_save_path is None:raise ValueError("recruitment requires matching full save")
    if type(native_logistics_construction)is not bool:raise ValueError("logistics construction flag must be boolean")
    if native_logistics_construction and matching_save_path is None:raise ValueError("logistics construction requires matching complete save")
    information_tactics_cache=None
    from management_candidates import validate_proposals
    if type(native_country_management) is not bool: raise ValueError("native_country_management must be boolean")
    if type(native_country_systems) is not bool: raise ValueError("native_country_systems must be boolean")
    army_flags=dict(native_army_reassignment=native_army_reassignment,native_army_hierarchy=native_army_hierarchy,native_army_lifecycle=native_army_lifecycle)
    if any(type(v) is not bool for v in army_flags.values()): raise ValueError('registered army flags must be boolean')
    if type(native_army_organization) is not bool: raise ValueError('native_army_organization must be boolean')
    if type(native_diplomacy_requests) is not bool: raise ValueError('native_diplomacy_requests must be boolean')
    if type(native_advisors) is not bool: raise ValueError('native_advisors must be boolean')
    if type(native_resource_trade) is not bool: raise ValueError('native_resource_trade must be boolean')
    if type(native_resource_trade_lifecycle) is not bool: raise ValueError('native_resource_trade_lifecycle must be boolean')
    if native_resource_trade_lifecycle and not native_resource_trade:
        raise ValueError('trade lifecycle requires native_resource_trade')
    if type(native_production_active_naval)is not bool:raise ValueError('native_production_active_naval must be boolean')
    if native_production_active_naval and not enable_management_actions:raise ValueError('active naval production requires enable_management_actions')
    if type(native_production_extended)is not bool:raise ValueError('native_production_extended must be boolean')
    if native_production_extended and not enable_management_actions:raise ValueError('native_production_extended requires enable_management_actions')
    if type(native_production_lifecycle) is not bool: raise ValueError('native_production_lifecycle must be boolean')
    if native_production_lifecycle and not enable_management_actions: raise ValueError('native_production_lifecycle requires enable_management_actions')
    if type(native_construction) is not bool: raise ValueError("native_construction must be boolean")
    if type(native_decisions) is not bool: raise ValueError('native_decisions must be boolean')
    if type(native_progression) is not bool: raise ValueError('native_progression must be boolean')
    if type(native_research_replace) is not bool: raise ValueError('native_research_replace must be boolean')
    if native_research_replace and not enable_management_actions: raise ValueError('native_research_replace requires enable_management_actions')
    if type(native_construction_enqueue) is not bool: raise ValueError('native_construction_enqueue must be boolean')
    if native_construction_enqueue and not enable_management_actions: raise ValueError('native_construction_enqueue requires enable_management_actions')
    if type(enable_management_actions) is not bool: raise ValueError("enable_management_actions must be boolean")
    if native_construction and not enable_management_actions:
        raise ValueError("native_construction requires enable_management_actions")
    if native_decisions and not enable_management_actions:
        raise ValueError('native_decisions requires enable_management_actions')
    if native_progression and not enable_management_actions:
        raise ValueError('native_progression requires enable_management_actions')
    proposals = validate_proposals(management_proposals, tags)
    if proposals and not enable_management_actions: raise ValueError("management_proposals requires enable_management_actions")
    if not tags or len(set(tags)) != len(tags) or any(not re.fullmatch(r"[A-Z]{3}", tag) for tag in tags):
        raise ValueError("distinct three-letter country tags are required")
    output = Path(outputdir)
    output.mkdir(parents=True, exist_ok=True)
    prefix, sequence, calls = "capture-" + uuid.uuid4().hex[:16], 0, []

    def call(method, *args, **kwargs):
        nonlocal sequence
        sequence += 1
        request_id = f"{prefix}.{sequence:04d}.{method}"
        result = getattr(game, method)(*args, request_id=request_id, **kwargs)
        calls.append({"request_id": request_id, "method": method, "args": args, **({"kwargs": kwargs} if kwargs else {})})
        return result

    if native_army_groups and not native_army_orders:
        raise ValueError("native_army_groups requires explicit native_army_orders")
    main = call("status")
    import native_diplomacy_actions as diplomacy_actions
    diplomacy_flags = {diplomacy_actions.FLAGS[diplomacy_actions.SEND]:native_diplomacy_send, diplomacy_actions.FLAGS[diplomacy_actions.REPLY]:native_diplomacy_reply}
    if any(type(v) is not bool for v in diplomacy_flags.values()): raise ValueError('diplomacy write flags must be boolean')
    diplomacy_target_records = diplomacy_actions.read_target_journals(game.journal) if native_diplomacy_send else None
    diplomacy_action_capabilities = call('call', diplomacy_actions.OPERATION, 'status') if any(diplomacy_flags.values()) else None
    if diplomacy_action_capabilities is not None and not diplomacy_actions.ready(diplomacy_action_capabilities): raise RuntimeError('native diplomacy action backend unavailable')
    diplomacy_capabilities = None
    if native_diplomacy_requests:
        from native_diplomacy_context import OPERATION, ready
        diplomacy_capabilities = call('call', OPERATION, 'status')
        if not ready(diplomacy_capabilities):
            raise RuntimeError('native diplomatic request backend is not ready')
    if type(native_military_access_revoke) is not bool: raise ValueError("access revoke flag must be boolean")
    if type(native_justification)is not bool:raise ValueError("native_justification must be boolean")
    justification_records=justification.read_target_journals(game.journal)if native_justification else None
    justification_capabilities=call("call",justification.OPERATION,"status")if native_justification else None
    if justification_capabilities is not None and not justification.ready(justification_capabilities):raise RuntimeError("formal justification backend unavailable")
    access_revoke_records = access_revoke.read_target_journals(game.journal) if native_military_access_revoke else None
    access_revoke_capabilities = call("call", access_revoke.OPERATION, "status") if native_military_access_revoke else None
    if access_revoke_capabilities is not None and not access_revoke.ready(access_revoke_capabilities): raise RuntimeError("formal access revoke backend unavailable")
    in_use=template_edit.in_use
    if type(native_division_template_in_use) is not bool:raise ValueError('native_division_template_in_use must be boolean')
    if native_division_template_in_use and matching_save_path is None:raise ValueError('in-use template requires matching full save')
    in_use_capabilities=call('call',in_use.OPERATION,'status') if native_division_template_in_use else None
    if in_use_capabilities is not None and not in_use.ready(in_use_capabilities):raise RuntimeError('formal in-use template backend unavailable')
    template_edit_capabilities=call("call",template_edit.OPERATION,"status") if native_division_template_edit else None
    if template_edit_capabilities is not None and not template_edit.ready(template_edit_capabilities):raise RuntimeError("formal template edit backend unavailable")
    logistics_capabilities=call("call",logistics.OPERATION,"status") if native_logistics_construction else None
    if logistics_capabilities is not None and not logistics.ready(logistics_capabilities):raise RuntimeError("formal logistics backend unavailable")
    recruitment_capabilities=call("call",recruitment.OPERATION,"status") if native_recruitment else None
    if recruitment_capabilities is not None and not recruitment.ready(recruitment_capabilities):raise RuntimeError("formal recruitment backend unavailable")
    template_capabilities = call("call", templates.OPERATION, "status") if native_division_templates else None
    if template_capabilities is not None and not templates.ready(template_capabilities): raise RuntimeError("formal template backend unavailable")
    advisor_capabilities = call('advisor_status') if native_advisors else None
    if native_advisors:
        from native_advisor_actions import ready
        if not ready(advisor_capabilities): raise RuntimeError('formal advisor backend is not ready')
    import native_trade_backend as trade_backend
    trade_flags = {'native_resource_trade': native_resource_trade,
                   'native_resource_trade_lifecycle': native_resource_trade_lifecycle,
                   trade_backend.FLAG: native_resource_trade_all_resources}
    trade_backend.validate_flags(trade_flags)
    trade_adapter = trade_backend.for_plan(trade_flags)
    trade_capabilities = (call('trade_status', all_resources=True) if native_resource_trade_all_resources else
                          call('trade_status') if native_resource_trade else None)
    if trade_capabilities is not None:
        if not trade_adapter.ready(trade_capabilities): raise RuntimeError('native resource trade backend is not ready')
    trade_lifecycle_capabilities = None
    if native_resource_trade_lifecycle:
        from native_trade_actions import LIFECYCLE_OPERATION, lifecycle_ready
        trade_lifecycle_capabilities = call('call', LIFECYCLE_OPERATION, 'status')
        if not lifecycle_ready(trade_lifecycle_capabilities): raise RuntimeError('native trade lifecycle backend is not ready')
    import native_air_navy_actions as sea_air
    sea_air_flags={'native_supply_motorization':native_supply_motorization,'native_navy_home':native_navy_home,'native_air_transfer':native_air_transfer,'native_air_operations':native_air_operations,'native_air_lifecycle':native_air_lifecycle,'native_navy_operations':native_navy_operations}
    if any(type(v)is not bool for v in sea_air_flags.values()):raise ValueError('sea/air flags must be boolean')
    if native_air_lifecycle and matching_save_path is None:raise ValueError('air lifecycle requires an explicit matching save baseline')
    sea_air_capabilities={}
    for domain_name,d in sea_air.DOMAINS.items():
        if sea_air_flags[d['flag']]:
            status=call('call',d['operation'],'status')
            if not sea_air.ready(status):raise RuntimeError('formal sea/air backend unavailable')
            sea_air_capabilities[domain_name]=status
    import native_army_ef_actions as army_ef
    ef_flags=dict(native_army_commanders=native_army_commanders,native_army_tree_extension=native_army_tree_extension,native_army_plan_execution=native_army_plan_execution,native_army_plan_lifecycle=native_army_plan_lifecycle,native_army_offensive=native_army_offensive,native_army_plan_management=native_army_plan_management,native_army_plan_chain_assignment=native_army_plan_chain_assignment)
    if any(type(v)is not bool for v in ef_flags.values()):raise ValueError('army E/F flags must be boolean')
    ef_capabilities={}
    for name,d in army_ef.DOMAINS.items():
        if ef_flags[d['flag']]:
            status=call('call',d['operation'],'status')
            if not d['module'].ready(status):raise RuntimeError('formal army E/F backend unavailable: '+name)
            ef_capabilities[name]=status
    tree_capabilities=None
    if type(native_army_tree) is not bool:raise ValueError('native_army_tree must be boolean')
    if native_army_tree:
        from native_army_tree_actions import OPERATION,ready
        tree_capabilities=call('call',OPERATION,'status')
        if not ready(tree_capabilities):raise RuntimeError('formal ArmyGroup backend unavailable')
    army_capabilities=None
    if any(army_flags.values()):
        from native_army_organization import OPERATION_V7,HIERARCHY_OPERATION,LIFECYCLE_OPERATION
        from native_army_actions import enabled,REASSIGN,DETACH
        ops=[OPERATION_V7,HIERARCHY_OPERATION]+([LIFECYCLE_OPERATION] if native_army_lifecycle else [])
        army_capabilities={op:call('call',op,'status') for op in ops}
        block={'enabled':army_flags,'capabilities':army_capabilities}
        for kind,flag in ((REASSIGN,native_army_reassignment),(DETACH,native_army_lifecycle)):
            if flag and not enabled(block,kind): raise RuntimeError('registered army backend unavailable')
    organization_capabilities=call('organization_status') if native_army_organization else None
    if native_army_organization:
        from native_organization_actions import ready
        if not ready(organization_capabilities):raise RuntimeError('native army organization backend is not live ready')
    order_capabilities = call("call", "native_army_v1", "status") if native_army_orders else None
    if native_army_groups:
        from native_game import NativeGame
        order_capabilities = {**order_capabilities, "army_redeploy": NativeGame.group_capabilities(order_capabilities)}
    controls = {tag: call("country_status", tag)["state"] for tag in tags}
    date_raw = controls[tags[0]]["date_raw"]
    for control in controls.values():
        _frozen(control, date_raw=date_raw)
        if control.get("ai_enabled") is not False:
            raise RuntimeError("disable native country AI before observation capture")
    played = {control["played_index"] for control in controls.values()}
    if len(played) != 1:
        raise RuntimeError("played country changed during initial capture")
    original = next((tag for tag, control in controls.items() if control["country_index"] in played), None)
    if original is None:
        raise RuntimeError("include the original played country in capture tags")
    world = (read_campaign_world(game, main, controls, observer_tags) if observer_tags
             else read_world(game, main, controls))
    from native_events import read_pending
    world["pending_events"] = read_pending(game, main, controls)
    current, snapshots = original, {}
    try:
        for tag in tags:
            if current != tag:
                call("control", current, tag)
                current = tag
            control = call("country_status", tag)["state"]
            _frozen(control, date_raw=date_raw)
            if control["country_index"] != control["played_index"]:
                raise RuntimeError("capture player switch was not observed")
            snapshots[tag] = {"control": control, "divisions": call("units", tag),
                              "air": call("air", tag), "navy": call("navy", tag),
                              "goals": call("war_goals", tag), "diplomacy": {},
                              "state_date_raw": date_raw, "date": _save_date(control)}
            if advisor_capabilities is not None:
                import native_advisor_actions as advisor
                block = {'capabilities': advisor_capabilities, 'state': call('advisor_state', tag, 'army_chief'),
                         'coverage': {'mode': 'explicit_runtime_role_subset', 'roles': ['army_chief'], 'exhaustive': False}}
                advisor.state(block, tag, date_raw, control['country_index'])
                snapshots[tag]['advisor_native'] = block
            if trade_capabilities is not None:
                block = {'capabilities': trade_capabilities, 'state': (
                    call('trade_state', tag, control['country_index'], all_resources=True)
                    if native_resource_trade_all_resources else call('trade_state', tag, control['country_index']))}
                if native_resource_trade_all_resources: block['backend'] = trade_adapter.OPERATION
                if trade_lifecycle_capabilities is not None:
                    block['lifecycle_capabilities'] = trade_lifecycle_capabilities
                trade_adapter.state(block, tag, date_raw, control['country_index'])
                snapshots[tag]['trade_native'] = block
            if army_capabilities is not None:
                from native_army_actions import state
                raw=call('registered_army_state',tag)
                state(raw,tag,date_raw)
                snapshots[tag]['registered_army_native']={'enabled':army_flags,'capabilities':army_capabilities,'state':raw}
            if in_use_capabilities is not None:
                snapshots[tag][in_use.BLOCK]=dict(enabled=True,capabilities=in_use_capabilities,state=call('call',in_use.OPERATION,f'list {tag} {date_raw}'))
                slots=information_queries.get(tag,{}).get('division_template_slots',[])
                catalogs=[]
                for slot in slots:
                    _,wire=in_use.sdk.catalog_payload(in_use._legacy(snapshots[tag][in_use.BLOCK]['state']),tag,date_raw,slot['template_handle'],slot['kind'],slot['x'],slot['y'])
                    catalogs.append(call('call',in_use.OPERATION,wire))
                snapshots[tag][in_use.BLOCK]['catalogs']=catalogs
            if template_edit_capabilities is not None:
                snapshots[tag][template_edit.BLOCK]={"enabled":True,"capabilities":template_edit_capabilities,"state":call("call",template_edit.OPERATION,f"list {tag} {date_raw}")}
            if recruitment_capabilities is not None:
                snapshots[tag][recruitment.BLOCK]={"enabled":True,"capabilities":recruitment_capabilities,"state":call("call",recruitment.OPERATION,f"list {tag} {date_raw}")}
            if logistics_capabilities is not None:
                snapshots[tag][logistics.BLOCK]={"enabled":True,"capabilities":logistics_capabilities,"state":call("call",logistics.OPERATION,f"list {tag} {date_raw}")}
            if template_capabilities is not None:
                snapshots[tag][templates.BLOCK] = {"enabled": True, "capabilities": template_capabilities, "state": call("call", templates.OPERATION, f"list {tag} {date_raw}")}
            if tag in information_queries:
                inputs=collect_country(lambda op,wire:call('call',op,wire),tag,date_raw,{k:v for k,v in information_queries[tag].items() if k!='division_template_slots'},tactics_native=information_tactics_cache)
                if 'tactics_native'in inputs:information_tactics_cache=inputs['tactics_native']
                snapshots[tag]['information_native_inputs']=inputs
            for domain_name,status in sea_air_capabilities.items():
                d=sea_air.DOMAINS[domain_name];raw=call('call',d['operation'],'list '+tag)
                if domain_name=='air_lifecycle':raw['mission_inventory']=snapshots[tag]['air']['units']
                sea_air.state(raw,tag,date_raw)
                snapshots[tag][d['block']]={'capabilities':status,'state':raw}
                if domain_name=='air_transfer':snapshots[tag][d['block']]['base_catalog_private']=call('call',d['operation'],'bases '+tag)
            for name,status in ef_capabilities.items():
                d=army_ef.DOMAINS[name];kind=next(iter(d['module'].FIELDS))
                block=army_ef.collect(kind,lambda op,wire:call('call',op,wire),tag,status,units=snapshots[tag]['divisions'])
                value=army_ef.state(kind,block,tag,date_raw);registered=value.get('army',value)
                if {(u['unit_id'],int(u['unit_handle'],16))for u in registered['membership']['units']}!={(u['unit_id'],int(u['handle'],16))for u in snapshots[tag]['divisions']['units']}:raise RuntimeError('army E/F membership differs from native divisions')
                snapshots[tag][d['block']]=block
            if tree_capabilities is not None:
                from native_army_actions import state
                raw=snapshots[tag]['registered_army_native']['state'] if 'registered_army_native' in snapshots[tag] else call('registered_army_state',tag)
                state(raw,tag,date_raw)
                snapshots[tag]['army_tree_native']={'capabilities':tree_capabilities,'state':raw}
            if organization_capabilities is not None:
                from native_organization_actions import state
                raw=call('organization_state',tag)
                state(raw,tag,date_raw)
                snapshots[tag]['organization_native']={'capabilities':organization_capabilities,'state':raw}
            if native_justification:
                snapshots[tag][justification.BLOCK]=justification.collect(call,tag,date_raw,control["country_index"],tags,justification_capabilities,{justification.FLAG:True},process_identity={"pid":game.pid,"creation_time":game.creation_time},target_index=justification.target_index_from_records(justification_records,tag))
            if native_military_access_revoke:
                snapshots[tag][access_revoke.BLOCK] = access_revoke.collect(call,tag,date_raw,control["country_index"],tags,access_revoke_capabilities,{access_revoke.FLAG:True},process_identity={"pid":game.pid,"creation_time":game.creation_time},target_index=access_revoke.target_index_from_records(access_revoke_records,tag))
            if diplomacy_action_capabilities is not None:
                snapshots[tag]['diplomacy_actions_native'] = diplomacy_actions.collect(call,tag,date_raw,control['country_index'],tags,diplomacy_action_capabilities,diplomacy_flags,
                    target_index=diplomacy_actions.target_index_from_records(diplomacy_target_records,tag) if native_diplomacy_send else None)
                snapshots[tag]['diplomacy_actions_native']['process_identity']={'pid':game.pid,'creation_time':game.creation_time}
            if diplomacy_capabilities is not None:
                from native_diplomacy_context import OPERATION, inbox
                block = {'country': tag, 'country_index': control['country_index'],
                         'capabilities': diplomacy_capabilities,
                         'inbox': call('call', OPERATION, f'inbox {date_raw} {tag}')}
                inbox(block, tag, date_raw, control['country_index'])
                snapshots[tag]['diplomacy_native'] = block
            if enable_management_actions:
                from management_candidates import capture_management
                extra = tuple(name for name, enabled in (('construction', native_construction), ('decisions', native_decisions), ('progression', native_progression), ('construction_add', native_construction_enqueue), ('research_replace', native_research_replace), ('production_lifecycle', native_production_lifecycle or native_production_extended), ('production_active_naval',native_production_active_naval)) if enabled)
                snapshots[tag]['management_native'] = capture_management(call, tag, date_raw, proposals.get(tag, []), turnid,
                    **({'extra_modules': extra} if extra else {}), **({'native_production_extended':True} if native_production_extended else {}), **({'native_production_active_naval':True}if native_production_active_naval else {}))
            if order_capabilities is not None:
                snapshots[tag]["native_order_capabilities"] = order_capabilities
            # Extra targets expose only the selected player's bilateral legal
            # relation/own war goals; never switch to or inventory the target.
            for other in tags + [target for target in war_target_tags if target not in tags]:
                if other == tag:
                    continue
                relation = call("war_status", tag, other)
                snapshots[tag]["diplomacy"][other] = relation
                if relation.get("at_war"):
                    pair = sorted((tag, other))
                    row = {"first": pair[0], "second": pair[1]}
                    if row not in world["public_wars"]:
                        world["public_wars"].append(row)
    finally:
        if current != original:
            call("control", current, original)
    final = call("country_status", original)["state"]
    _frozen(final, date_raw=date_raw)
    if final["played_index"] != controls[original]["country_index"]:
        raise RuntimeError("original played country was not restored")
    world["date"] = snapshots[original]["date"]
    context = static_context() if map_context is None else map_context
    military = read_matching_military(matching_save_path, snapshots, previous_observations=previous_observations,
                                      parsed_save=matching_parsed_save,parsed_save_output=parsed_save_output,
                                      air_lifecycle_evidence_dir=output/"air_lifecycle_private" if native_air_lifecycle else None,
                                      map_context=context,native_world=world,navy_home_evidence_dir=output/"navy_home_private" if native_navy_home else None,
                                      supply_motorization_evidence_dir=output/"supply_motorization_private" if native_supply_motorization else None,
                                      **({'country_management_information': True} if native_country_management or enable_management_actions else {}),
                                      **({'country_systems_information': True} if native_country_systems or native_recruitment or native_logistics_construction or native_division_templates or native_division_template_edit or native_division_template_in_use else {}))
    for tag in tags:
        snapshots[tag]["military"] = military[tag]
    source = {"kind": "native_capture", "pid": game.pid, "creation_time": game.creation_time,
              "capture_id": prefix, "world": world["source"]}
    observations = {tag: build_observation(tag, snapshots[tag], matchid, turnid, source,
                                          state=world, map_context=context,
                                          **({"enable_management_actions": True} if enable_management_actions else {}),
                                          history=(history or {}).get(tag, []) if isinstance(history, dict) else history)
                    for tag in tags}
    manifest = {"schema": "iron.native-capture.v1", **source, "date_raw": date_raw,
                "restored_country": original, "calls": calls, "files": {}}
    if war_target_tags:
        manifest["war_target_tags"] = war_target_tags
    for name, value in (("snapshots.json", snapshots), ("world.json", world), ("observations.json", observations)):
        content = json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8")
        (output / name).write_bytes(content)
        manifest["files"][name] = {"bytes": len(content), "sha256": hashlib.sha256(content).hexdigest()}
    (output / "capture.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"snapshots": snapshots, "state": world, "observations": observations,
            "map_context": context, "manifest": manifest}
