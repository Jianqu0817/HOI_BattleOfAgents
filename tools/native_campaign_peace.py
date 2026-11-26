"""Private player decisions while the queue-head peace conference holds the game clock."""
from __future__ import annotations

import json
from pathlib import Path
import uuid

from native_event_review import _write
import native_peace_round as peace
from native_peace_conference import read_active_ids

FLAG = "native_peace_review"
SCHEMA = "iron.native-campaign-peace.v1"
MAX_CHOICES = 64
MUTATIONS = frozenset(peace.ACTIONS)


def _read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _key(label):
    return "peace-" + label + "-" + uuid.uuid4().hex[:18]


def _same_head(head, conference):
    return head is not None and {k: head[k] for k in ("id", "type")} == conference


def _controls(game, tags):
    known = {tag: game.country_status(tag, request_id=_key("control"))["state"] for tag in tags}
    values = list(known.values())
    if (any(row["paused"] is not True for row in values)
            or len({row["date_raw"] for row in values}) != 1
            or len({row["played_index"] for row in values}) != 1
            or len({row["country_index"] for row in values}) != len(values)):
        raise RuntimeError("Peace agenda requires an unchanged paused roster")
    current = [tag for tag, row in known.items() if row["country_index"] == row["played_index"]]
    if len(current) != 1:
        raise RuntimeError("Peace agenda controller is outside the campaign roster")
    return known, current[0]


def _select(game, tags, tag, date):
    controls, current = _controls(game, tags)
    if controls[tag]["date_raw"] != date:
        raise RuntimeError("Peace agenda date changed")
    if current != tag:
        response = game.call("native_control_v1", f"tag {current} {tag}", request_id=_key("tag"),
                             allow_pending_replay=False)
        if response.get("ok") is not True:
            raise RuntimeError("Peace agenda control switch was not acknowledged")
        controls, current = _controls(game, tags)
        if current != tag or controls[tag]["date_raw"] != date:
            raise RuntimeError("Peace agenda control switch was not observed")
    return controls[tag]


def _schedule(game, main, tags, date):
    controls, current = _controls(game, tags)
    if controls[current]["date_raw"] != date:
        raise RuntimeError("Peace schedule is outside the paused date")
    by_index = {row["country_index"]: tag for tag, row in controls.items()}
    status = read_active_ids(game, main, date, include_head=True, schedule_indices=tuple(by_index))
    return current, status["queue_head"], {by_index[i] for i in status["waiting_indices"]}


def boundary(game, main, control):
    head = peace.head_status(game, main, control, while_running=control.get("paused") is False)
    return head if head is not None and head["completed"] is False else None


def resolution(game, tags, phase):
    """Name only war edges these observed winners and losers could end."""
    view = phase["completion"]
    snapshot = view["snapshot"]
    conference = phase["conference"]
    if (phase["status"] != "completed" or conference not in snapshot["witness"]["live_manager"]["completed"]
            or snapshot["date_raw"] != phase["date_raw"]):
        raise RuntimeError("Peace clock resolution requires observed completion")
    row = next((row for row in snapshot["conferences"] if row["id"] == conference), None)
    pairs, external = [], {}
    if row:
        for tag in (set(row["winners"]) | set(row["losers"])) - set(tags):
            control = game.country_status(tag, request_id=_key("settled-roster"))["state"]
            if (control["paused"] is not True or control["date_raw"] != phase["date_raw"]
                    or control["played_index"] != snapshot["witness"]["control"]["played_index"]):
                raise RuntimeError("Peace ending roster is outside the paused completion")
            external[tag] = f"IDX_{control['country_index']}"
        pairs = [sorted((winner, loser)) for winner in row["winners"] for loser in row["losers"]]
    return {"conference": conference, "date_raw": phase["date_raw"], "public_pairs": sorted(pairs),
            "war_pairs": sorted(sorted(external.get(tag, tag) for tag in p) for p in pairs)}


def demanded_states(choices):
    states = set()
    for tx in choices:
        choice = tx["response"]
        args = choice["args"]
        if choice["action"] in peace.BUNDLED_BIDS:
            states.update(row["state_id"] for row in args["demands"])
        elif choice["action"] in peace.SINGLE_BIDS | {"forfeit_state"} and "state_id" in args:
            states.add(args["state_id"])
    return sorted(states)


def demanded_subjects(choices):
    subjects = set()
    for tx in choices:
        choice = tx["response"]
        action, args = choice["action"], choice["args"]
        if action == "bid_puppet_state":
            subjects.add(args["giver"])
        if action == "bid_liberate_state":
            subjects.add(args["recipient"])
        if action == "bid_demands":
            subjects.update(d["giver"] if d["kind"] == "puppet" else d["recipient"]
                            for d in args["demands"] if d["kind"] in {"puppet", "liberate"})
    return sorted(subjects)


def saved_subject_parents(parsed, subjects):
    if not subjects:
        return {}
    if parsed.get("public_subjects") is None:
        raise RuntimeError("Completed peace save lacks unambiguous bilateral subject records")
    parents = {row["subject"]: row["overlord"] for row in parsed["public_subjects"]}
    return {tag: parents.get(tag) for tag in subjects}


def demanded_governments(choices):
    result = []
    for tx in choices:
        action, args = tx["response"]["action"], tx["response"]["args"]
        targets = ([args] if action == "bid_government" else
                   [d for d in args["demands"] if d["kind"] == "government"] if action == "bid_demands" else [])
        result.extend({"bidder": tx["actor"], "state_id": row["state_id"], "giver": row["giver"]} for row in targets)
    return result


def saved_government_results(path, parsed, demands):
    """Read only the final state owner, the defeated country and the bidder's political identifiers."""
    from parse_save import load_save

    owners = {row["state_id"]: parsed["states"].get(str(row["state_id"]), {}).get("owner") for row in demands}
    tags = sorted({tag for row in demands for tag in (row["bidder"], row["giver"], owners[row["state_id"]]) if tag})
    governments = load_save(Path(path), tags)
    if governments["date"] != parsed["date"]:
        raise RuntimeError("Government witness differs from the completed peace save")
    countries = governments["countries"]

    def ruling(tag):
        return countries.get(tag, {}).get("politics", {}).get("ruling_party")

    result = []
    for row in demands:
        giver, owner = row["giver"], owners[row["state_id"]]
        original = countries.get(owner, {}).get("original_tag") or owner
        party, expected = ruling(owner), ruling(row["bidder"])
        result.append({**row, "owner": owner, "owner_original_tag": original, "ruling_party": party,
                       "bidder_ruling_party": expected, "giver_ruling_party": ruling(giver),
                       "disposition_matches_demand": bool(party and party == expected and original == giver)})
    return result


def settlement(game, main, tags, completion, states, subjects=(), governments=()):
    """Report actual territorial and diplomatic results after Done."""
    from native_capture import DYNAMIC_COUNTRY, read_world
    from parse_save import load_save

    snapshot = completion["snapshot"]
    ck = snapshot["witness"]["checkpoint"]
    parsed = load_save(Path(ck["path"]), subjects, country_systems=bool(subjects))
    if parsed["date"] != snapshot["date"]:
        raise RuntimeError("Peace settlement save date changed")
    saved_owners = {sid: parsed["states"].get(str(sid), {}).get("owner") for sid in states}
    saved_parents = saved_subject_parents(parsed, subjects)
    dynamic = sorted({tag for tag in saved_owners.values() if tag and DYNAMIC_COUNTRY.fullmatch(tag)})
    reporters = list(dict.fromkeys([*tags, *subjects, *(tag for tag in saved_owners.values() if tag and tag not in dynamic),
                                   *(tag for tag in saved_parents.values() if tag)]))
    controls, _ = _controls(game, reporters)
    if next(iter(controls.values()))["date_raw"] != snapshot["date_raw"]:
        raise RuntimeError("Peace settlement moved past the current game date")
    world = read_world(game, main, controls, subjects=subjects, dynamic_owners=dynamic)
    parents = world.get("subject_overlords", {})
    if parents != saved_parents:
        raise RuntimeError("Ended conference does not have matching live and saved subject relationships")
    result = {}
    for sid in states:
        observed = world["states"].get(str(sid))
        if not observed or not saved_owners[sid] or observed["owner"] != saved_owners[sid]:
            raise RuntimeError("Ended conference does not have matching live and saved ownership for state " + str(sid))
        result[str(sid)] = {"owner": observed["owner"], "controller": observed["controller"],
                            "saved_owner": saved_owners[sid]}
    return {"date_raw": snapshot["date_raw"], "states": result, "source": ck["path"],
            **({"subject_overlords": parents} if subjects else {}),
            **({"governments": saved_government_results(ck["path"], parsed, governments)} if governments else {})}


def expected_war_end(event, closed):
    return event.get("kind") == "war_ended" and sorted(event.get("countries", [])) in closed["public_pairs"]


def decision_messages(tag, view):
    own = peace.private_player_view(view)
    row = own["conference"]
    ordinal = row["own_bidding_records"]
    actions = ["pass", "done"]
    if any(row["loser_owned_state_ids"].values()):
        actions.append("bid_state")
    if any(item.get("native_status") == 3 for item in row["own_recorded_state_demands"] or []):
        actions.append("forfeit_state")
    bundle = view.get("bundle_supported") and sum(map(len, row["loser_owned_state_ids"].values())) >= 2
    if bundle:
        actions.append("bid_states")
    puppet = view.get("puppet_supported") is True and any(row["loser_owned_state_ids"].values())
    if puppet:
        actions.append("bid_puppet_state")
    government = view.get("government_supported") is True and any(row["loser_owned_state_ids"].values())
    if government:
        actions.append("bid_government")
    liberation = view.get("liberation_evidence", {}).get("targets", [])
    if liberation:
        actions.append("bid_liberate_state")
    mixed = view.get("mixed_supported") is True and bool(bundle)
    if mixed:
        actions.append("bid_demands")
    return [
        {"role": "system", "content": "你只代表自己的国家处理《钢铁雄心 IV》和会。只输出 JSON，不决定其他国家的动作。"},
        {"role": "user", "content": json.dumps({
            "country": tag, "ordinal": ordinal, "own_peace": own, "actions": actions,
            **({"liberation_targets": liberation} if liberation else {}),
            "format": {"country": tag, "ordinal": ordinal, "action": "动作键", "args": {}},
            "rules": ["pass 提交空轮、done 结束本人参与，两者 args 均为空对象。",
                      "bid_state、forfeit_state 的 args 为 {giver:战败国标签,state_id:州整数ID}。",
                      "州目录是战败国当前所有权，不等于引擎允许或可承受，实际价格和合法性由引擎核准。",
                      "只撤回自己的争议诉求；提交竞价不是取得领土。",
                      *(["bid_states 的 args 为 {demands:[{giver,state_id},...]}，2 至 24 个不同州作为同一轮竞价提交。"] if bundle else []),
                      *(["bid_puppet_state 的 args 为 {giver,state_id}；竞标让州留给该战败国、由我方使其成为附庸。"] if puppet else []),
                      *(["bid_government 的 args 为 {giver,state_id}；竞标为该州建立同一政治阵营的政府，归属与实际执政党以结算为准。"]
                        if government else []),
                      *(["bid_liberate_state 从 liberation_targets 选择 {giver,state_id,recipient}，竞标恢复领土核心国的独立。"]
                        if liberation else []),
                      *(["bid_demands 同轮提交 2 至 24 个不同州：{demands:[{kind,giver,state_id},...]}。",
                         "kind 为 take、puppet 或 liberate；liberate 还需 recipient 并从 liberation_targets 选择。"]
                        if mixed else []),
                      *(["启用强制政府后，bid_demands 也可使用 kind:government，仅填 giver 和 state_id。"]
                        if mixed and government else [])]
        }, ensure_ascii=False)},
    ]


def _settled(tx):
    return tx.get("result", {}).get("stage") in {"waiting", "archived", "forfeited", "player_done", "conference_completed"}


def _complete_tx(game, tx, path, directory, save_dir):
    result = peace.submit(game, tx["quote"], directory, save_dir, request_id=tx["request_id"])
    tx["result"] = result
    _write(path, tx)
    if not _settled(tx):
        raise RuntimeError("Peace submission effect is unknown; preserve its original receipt")


def process(game, tags, directory, save_dir, config, model_complete, *, conference, date_raw):
    """Choose and execute in engine rounds; recover by original quote and request ID only."""
    tags = list(tags)
    directory = Path(directory)
    phase = directory / "phase.json"
    if config.get(FLAG) is not True or save_dir is None:
        raise ValueError("Peace agenda needs explicit opt-in and a normal save directory")
    controls, controller = _controls(game, tags)
    if controls[controller]["date_raw"] != date_raw:
        raise RuntimeError("Peace agenda belongs to a different paused date")
    identity = {"schema": SCHEMA, "pid": game.pid, "creation_time": game.creation_time,
                "date_raw": date_raw, "countries": tags, "conference": conference}
    if phase.exists():
        info = _read(phase)
        if any(info.get(k) != v for k, v in identity.items()) or info.get("original_controller") not in tags:
            raise RuntimeError("Peace recovery session, conference or roster changed")
    else:
        info = {**identity, "original_controller": controller}
        _write(phase, info, exclusive=True)
    initial = info["original_controller"]
    if (capability := game.call(peace.OPERATION, "status", request_id=_key("capability"))).get("player_round_guard") is not True:
        raise RuntimeError("Load the PlayerRounds native peace module before a campaign agenda")
    main = game.status(request_id=_key("main"))
    choice_dir = directory / "choices"
    paths = sorted(choice_dir.glob("*.json"))
    saved = [_read(path) for path in paths]
    if any(tx.get("sequence") != i or tx.get("actor") not in tags for i, tx in enumerate(saved, 1)):
        raise RuntimeError("Peace agenda decision journal is not consecutive or is outside the roster")
    results = directory / "result.json"
    try:
        # On a restart between the RPC and the evidence write, reconciling the
        # original intent precedes discovering new rounds or model calls.
        for path, tx in zip(paths, saved):
            if _settled(tx):
                continue
            if path != paths[-1] or "quote" not in tx:
                raise RuntimeError("Prior peace decision has no sealed executable quote")
            if original := tx.get("result"):
                reconstructed = peace.classify(tx["quote"], original["after"])
                if reconstructed != "unknown":
                    original["stage"] = reconstructed
                    _write(path, tx)
                    continue
            current, _, waiting = _schedule(game, main, tags, date_raw)
            if tx["actor"] in waiting and tx["actor"] != current:
                raise RuntimeError("Cannot switch back to reconcile a live pending peace bid")
            _select(game, tags, tx["actor"], date_raw)
            _complete_tx(game, tx, path, directory / "snapshots", save_dir)
        latest = None
        while True:
            _, head, _ = _schedule(game, main, tags, date_raw)
            if not _same_head(head, conference) or head["completed"]:
                _select(game, tags, initial, date_raw)
                witness = peace.observe(game, initial, directory / "snapshots", save_dir)
                completed = witness["snapshot"]["witness"]["live_manager"]["completed"]
                if conference not in completed:
                    raise RuntimeError("Peace head changed without an independently observed completion")
                close = {**identity, "choices": len(saved), "before_controller": initial,
                         "completion": witness, "status": "completed"}
                if states := demanded_states(saved):
                    close["settlement"] = settlement(game, main, tags, witness, states, demanded_subjects(saved),
                                                     demanded_governments(saved))
                _write(results, close)
                return close
            progressed = False
            for tag in tags:
                _, head, waiting = _schedule(game, main, tags, date_raw)
                if not _same_head(head, conference) or head["completed"]:
                    progressed = True
                    break
                if tag in waiting:
                    # Changing back to the submitting actor can discard the
                    # game's pending turn. This presence is not a player input.
                    latest = "waiting"
                    continue
                _select(game, tags, tag, date_raw)
                view = peace.observe(game, tag, directory / "snapshots", save_dir)
                if capability.get("bundled_state_demand") is True:
                    view["bundle_supported"] = True
                if capability.get("puppet_state_demand") is True:
                    view["puppet_supported"] = True
                if capability.get("mixed_state_demands") is True:
                    view["mixed_supported"] = True
                if capability.get("force_government_demand") is True:
                    view["government_supported"] = True
                if view["state"] != "available":
                    latest = view["state"]
                    continue
                if capability.get("liberate_state_demand") is True:
                    view["liberation_evidence"] = peace.discover_liberation(game, view)
                active_ordinal = view["round"]["archived_turns"]
                if any(tx["actor"] == tag and tx["result"]["stage"] == "waiting"
                       and tx["response"]["ordinal"] == active_ordinal for tx in saved):
                    raise RuntimeError("A verified waiting bid disappeared before archive; do not offer a replacement")
                if len(saved) >= MAX_CHOICES:
                    raise RuntimeError("Peace agenda reached its choice limit while the conference remains open")
                seq = len(saved) + 1
                path = choice_dir / f"{seq:04d}.json"
                messages = decision_messages(tag, view)
                model = {**config["model"], **config.get("show", {}).get("models", {}).get(tag, {})}
                tx = {"sequence": seq, "actor": tag, "before": view, "request_id": _key("order"),
                      "request": {"model": model, "messages": messages}}
                _write(path, tx, exclusive=True)
                try:
                    decision, meta = model_complete(model, messages, attempts=1)
                except Exception as error:
                    tx["error"] = {"type": type(error).__name__, "message": str(error)}
                    if isinstance(getattr(error, "metadata", None), dict):
                        tx["error"]["metadata"] = error.metadata
                    _write(path, tx)
                    raise
                tx.update(response=decision, metadata=meta)
                _write(path, tx)
                if (not isinstance(decision, dict) or set(decision) != {"country", "ordinal", "action", "args"}
                        or decision["country"] != tag or type(decision["ordinal"]) is not int
                        or decision["ordinal"] != view["round"]["archived_turns"]):
                    raise ValueError("Peace choice does not identify its player and round")
                tx["quote"] = peace.quote(game, view, decision["action"], decision["args"])
                _write(path, tx)
                _complete_tx(game, tx, path, directory / "snapshots", save_dir)
                saved.append(tx)
                progressed = True
                if tx["result"]["stage"] == "conference_completed":
                    break
            if not progressed:
                _write(results, {**identity, "status": "waiting", "choices": len(saved), "last_actor_phase": latest})
                return _read(results)
    finally:
        current, _, waiting = _schedule(game, main, tags, date_raw)
        if current != initial and initial not in waiting:
            _select(game, tags, initial, date_raw)
