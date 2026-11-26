"""Audit native peace phase transactions using original requests and normal saves."""
from __future__ import annotations

import json
from pathlib import Path

import native_campaign_peace as agenda
import native_peace_round as peace
from native_peace_conference import read_conferences
from show_context import native_date_hours


def _read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _require(cond, reason):
    if not cond:
        raise ValueError(reason)


def _transport(journals, request_id, identity, operation, payload, observed):
    row = journals[request_id]
    expected = {**identity, "operation": operation, "payload": payload, "request_id": request_id}
    return (row["status"] == "received" and row["intent"] == expected
            and row["receipt"]["result"] == observed)


def _present(journals, identity, operation, payload, observed):
    return any(
        row.get("intent", {}).get("operation") == operation and row["intent"]["payload"] == payload
        and _transport(journals, request_id, identity, operation, payload, observed)
        for request_id, row in journals.items() if row.get("status") == "received"
    )


def _view(view, tag, date, identity, journals):
    snapshot = view["snapshot"]
    witness = snapshot["witness"]
    ck, control, manager = (witness[key] for key in ("checkpoint", "control", "live_manager"))
    path = Path(ck["path"])
    _require(all(ck[key] == value for key, value in identity.items())
             and ck["file_verified"] is True and path.stat().st_size == ck["bytes"]
             and path.parent == Path(ck["save_dir"]) and path.name == ck["basename"] + ".hoi4"
             and ck["expected_date"] == snapshot["date"] and native_date_hours(snapshot["date"]) == date
             and snapshot["date_raw"] == manager["date_raw"] == control["date_raw"] == date
             and snapshot["country"] == tag and control["tag"] == tag
             and control["paused"] is True and control["country_index"] == control["played_index"]
             and _transport(journals, ck["request_id"], identity, "native_control_v1", "save " + ck["basename"], ck["receipt"]),
             "Peace normal save receipt, file or session does not match")
    independent = read_conferences(path, tag, expected_date=ck["expected_date"], round_evidence=True)
    _require(independent["status"] == snapshot["status"] and
             independent["conferences"] == [{k: v for k, v in row.items() if k != "own_pending_bidding"}
                                             for row in snapshot["conferences"]],
             "Peace recorded archive differs from the original normal save")
    pending = {(row["id"]["id"], row["id"]["type"]): row
               for row in manager.get("own_pending_biddings", [])}
    _require(all(row["own_pending_bidding"] == pending.pop((row["id"]["id"], row["id"]["type"]), None)
                 for row in snapshot["conferences"]) and not pending,
             "Private pending-bid view is inconsistent")
    native, selected = view["round"], view["own"]
    ids = peace._ids(snapshot)
    if ids is None:
        _require(native is None and selected is None and view["state"] == "no_conference",
                 "Empty peace queue view contains an unrelated round")
        return
    _require(peace._matches(native, ids) and native["kind"] == "peace_round" and
             _present(journals, identity, peace.OPERATION, "round_view " + peace._wire(ids), native),
             "Peace round state lacks original native evidence")
    expected = next((row for row in snapshot["conferences"] if row["id"] == peace._for(ids)), None)
    _require(selected == expected and native["winner"] is bool(expected and expected["role"] == "winner")
             and native["completed"] is manager["queue_head"]["completed"], "Queue head or player's role changed")
    state = "completed" if native["completed"] else "not_negotiating" if not native["winner"] else (
        "done" if native["done"] else "waiting" if native["pending"] else "available")
    _require(view["state"] == state, "Peace model phase differs from the independently observed phase")
    if state in {"done", "waiting", "available"}:
        _require(native["archived_turns"] == selected["own_bidding_records"]
                 and native["score"] == selected["own_score"]["recorded_score"]
                 and native["done"] is selected["own_done"]
                 and native["pending"] is (selected["own_pending_bidding"] is not None),
                 "Native and saved peace round evidence disagree")


def audit_turn(audit, trial, execution, entry, config, journals, identity, prefix, start_raw):
    root = trial / "native_peace_reviews"
    phases = sorted(root.glob("*/phase.json"))
    if not config.get(agenda.FLAG):
        if phases or entry.get("peace_baseline_capture"):
            audit.add(prefix + ":peace_agenda_opt_in", False)
        return [], []
    expected_clock = set()
    for route in [execution, *execution.glob("private_reviews/review_*")]:
        path = route / "audience_facts.jsonl"
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                item = json.loads(line)
                if item.get("event") == "peace_conference_boundary":
                    conf = item["conference"]
                    expected_clock.add(f"clock_{item['date_raw']}_{conf['id']}_{conf['type']}")
    orders, calls, referenced_clocks = [], [], set()
    starts = [path for path in phases if path.parent.name.startswith("before_")]
    audit.add(prefix + ":peace_opening_recapture", bool(starts) == bool(entry.get("peace_baseline_capture")))
    for path in phases:
        phase = _read(path)
        phase_root = path.parent
        label = prefix + ":peace:" + phase_root.name
        try:
            conf, date = phase["conference"], phase["date_raw"]
            mode = phase_root.name.split("_")[0]
            _require(phase_root.name == f"{mode}_{date}_{conf['id']}_{conf['type']}"
                     and (mode == "before" and date == start_raw or
                          mode == "clock" and phase_root.name in expected_clock)
                     and phase["schema"] == agenda.SCHEMA and phase["countries"] == config["countries"]
                     and phase["original_controller"] in phase["countries"]
                     and all(phase[k] == value for k, value in identity.items()), "Unexpected peace session or boundary")
            if mode == "clock":
                referenced_clocks.add(phase_root.name)
            final = _read(phase_root / "result.json")
            _require(final["status"] == "completed"
                     and all(final[k] == phase[k] for k in phase if k != "original_controller")
                     and final["before_controller"] == phase["original_controller"], "Peace agenda lacks a completed result")
            completion = final["completion"]
            _view(completion, phase["original_controller"], date, identity, journals)
            _require(conf in completion["snapshot"]["witness"]["live_manager"]["completed"],
                     "Original peace conference did not complete")
            files = sorted((phase_root / "choices").glob("*.json"))
            _require(len(files) == final["choices"], "Peace choice inventory differs from the phase")
            round_orders = set()
            transactions = []
            for seq, record in enumerate(files, 1):
                tx = _read(record)
                transactions.append(tx)
                tag, before, quote = tx["actor"], tx["before"], tx["quote"]
                _require(tag in phase["countries"] and tx["sequence"] == seq and record.stem == f"{seq:04d}",
                         "Unbound peace player or choice sequence")
                _view(before, tag, date, identity, journals)
                if (candidates := before.get("liberation_evidence")) is not None:
                    _require(peace.valid_liberation_targets(before, candidates) and
                             _present(journals, identity, peace.OPERATION, peace.liberation_wire(before), candidates),
                             "Liberation candidates lack the original game's scoped catalogue")
                if quote["action"] in peace.BUNDLED_BIDS:
                    draft = [{key: value for key, value in part.items()
                              if key in ("giver", "state_id", "kind") or
                              key == "recipient" and part.get("kind") == "liberate"}
                             for part in quote["demands"]]
                    _require(draft == quote["args"]["demands"], "Native bundle differs from the actor's requested demands")
                _require(not agenda.demanded_governments([tx]) or
                         (before.get("government_supported") is True and any(
                             row.get("intent", {}).get("payload") == "status"
                             and (raw := row.get("receipt", {}).get("result", {})).get("force_government_demand") is True
                             and _transport(journals, key, identity, peace.OPERATION, "status", raw)
                             for key, row in journals.items())),
                         "Government demand lacks the original engine capability")
                releases = ([quote["args"]] if quote["action"] == "bid_liberate_state" else
                    [{k: p[k] for k in ("giver", "state_id", "recipient")} for p in quote["args"]["demands"]
                     if p["kind"] == "liberate"] if quote["action"] == "bid_demands" else [])
                _require(not releases or candidates and all(p in candidates["targets"] for p in releases),
                         "Liberation bid was not among the actor's original candidates")
                after = tx["result"]["after"]
                _view(after, tag, date, identity, journals)
                bound = tx["response"]
                _require(before["state"] == "available" and quote["country"] == tag and quote["conference"] == conf
                         and all(quote[k] == value for k, value in identity.items())
                         and quote["identity"] == peace._ids(before["snapshot"])
                         and quote["archived_before"] == before["round"]["archived_turns"]
                         and quote["score"] == before["round"]["score"] and quote["schema"] == peace.SCHEMA
                         and bound == dict(country=tag, ordinal=quote["archived_before"], action=quote["action"], args=quote["args"])
                         and tx["request"]["messages"] == agenda.decision_messages(tag, before)
                         and tx.get("metadata", {}).get("requested_model") == tx["request"]["model"]["model"],
                         "Peace prompt or choice is not bound to the player's own view")
                round_key = (tag, quote["archived_before"])
                if quote["action"] != "forfeit_state":
                    _require(round_key not in round_orders, "Peace action was submitted twice in one native round")
                    round_orders.add(round_key)
                rid, result = tx["request_id"], tx["result"]
                _require(peace._receipt(quote, quote["build_receipt"], dispatched=False)
                         and _present(journals, identity, peace.OPERATION, peace.quote_wire(quote), quote["build_receipt"])
                         and peace._receipt(quote, result["receipt"], dispatched=True)
                         and rid == result["request_id"]
                         and _transport(journals, rid, identity, peace.OPERATION, peace.mutation_wire(quote), result["receipt"])
                         and result["stage"] != "unknown" and result["stage"] == peace.classify(quote, after),
                         "Peace choice lacks its original native receipt or independent effect")
                orders.append(rid)
                calls.append(tx)
            subjects = agenda.demanded_subjects(transactions)
            governments = agenda.demanded_governments(transactions)
            _require(not (subjects or governments) or final.get("settlement"),
                     "Peace country demand lacks a final disposition witness")
            if dispositions := final.get("settlement"):
                from parse_save import load_save
                snapshot = completion["snapshot"]
                saved = snapshot["witness"]["checkpoint"]["path"]
                parsed = load_save(Path(saved), subjects, country_systems=bool(subjects))
                states = parsed["states"]
                _require(dispositions.get("subject_overlords", {}) == agenda.saved_subject_parents(parsed, subjects),
                         "Peace subject result does not match the normal completed save")
                _require(dispositions.get("governments", []) ==
                         (agenda.saved_government_results(saved, parsed, governments) if governments else []),
                         "Peace government result does not match the normal completed save")
                _require(dispositions["date_raw"] == date and dispositions["source"] == saved and
                         set(dispositions["states"]) == {str(sid) for sid in agenda.demanded_states(transactions)}
                         and all(value["owner"] == value["saved_owner"] == states.get(sid, {}).get("owner")
                                 and isinstance(value["controller"], str) and bool(value["controller"])
                                 for sid, value in dispositions["states"].items()),
                         "Peace territorial result does not match the normal completed save")
        except (KeyError, TypeError, ValueError, OSError, RuntimeError) as exc:
            audit.add(label, False, detail=str(exc))
        else:
            audit.add(label, True)
    audit.add(prefix + ":peace_clock_boundaries_resolved", expected_clock == referenced_clocks)
    return orders, calls
