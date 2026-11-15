"""Read existing native own-battle IDs at paused clock boundaries only."""
from own_battle_information import collect_country, battle_information_rows, OPERATION, list_payload


class CombatBoundary:
    def __init__(self, tags):
        self.tags = tuple(tags)
        self.previous = None

    def __call__(self, runner, controls):
        date = runner.date_raw
        if any(c.get("date_raw") != date or c.get("paused") is not True for c in controls.values()):
            raise ValueError("combat boundary requires the same paused native date")
        if self.previous is None:
            for fact in reversed(getattr(runner, 'events', ())):
                if fact.get('event') != 'public_boundary_observation':
                    continue
                prior = fact.get('observation', {}).get('combat_observation')
                if prior is None:
                    continue
                handles = prior.get('battle_handles')
                if (prior.get('schema') != 'iron.native-combat-boundary.v1'
                        or prior.get('visibility') != 'clock_private'
                        or type(prior.get('date_raw')) is not int or prior['date_raw'] > date
                        or not isinstance(handles, dict) or set(handles) != set(self.tags)
                        or any(not isinstance(v, list) or any(not isinstance(h, str) for h in v)
                               or len(v) != len(set(v)) for v in handles.values())):
                    raise ValueError('saved combat boundary cannot be restored for this turn/date')
                self.previous = {tag: list(handles[tag]) for tag in self.tags}
                break
        current, sources = {}, []
        try:
            for tag in self.tags:
                runner.control(tag)
                state = runner.country(tag, ai_off=True)
                if state.get("date_raw") != date:
                    raise RuntimeError("combat observation changed native date")
                def read(operation, payload):
                    raw = runner.call(operation, payload, purpose="combat")
                    sources.append({"country": tag, "date_raw": date,
                                    "request_id": f"{runner.run_id}.{runner.sequence:05d}.combat"})
                    return raw
                rows = collect_country(read, tag, date)
                current[tag] = sorted(row["battle_handle"] for row in rows)
        finally:
            runner.control(runner.initial)
        initial = self.previous is None
        changes = {tag: [] if initial else sorted(set(current[tag]) - set(self.previous[tag])) for tag in self.tags}
        self.previous = current
        return {"combat_started": any(changes.values()), "combat_observation": {
            "schema": "iron.native-combat-boundary.v1", "visibility": "clock_private",
            "date_raw": date, "initial_baseline": initial, "battle_handles": current,
            "new_battle_handles": changes, "sources": sources}}


def audit_combat_boundaries(audit, facts, plan, prefix):
    """Rebuild every edge from real per-country native list receipts, offline."""
    enabled = plan.get("clock_policy", {}).get("combat_start_interrupt") is True
    previous = None
    intents = {r["request_id"]: r for r in facts if r.get("event") == "intent"}
    receipts = {r["request_id"]: r for r in facts if r.get("event") == "receipt"}
    tags = [c["tag"] for c in plan["countries"]]
    for index, fact in enumerate(r for r in facts if r.get("event") == "public_boundary_observation"):
        boundary = fact.get("observation", {})
        observed = boundary.get("combat_observation")
        if observed is None:
            if boundary.get("combat_started") is True:
                audit.add(prefix + f":combat_boundary:{index}", False, detail="combat edge has no own native evidence")
            continue
        good = enabled and observed.get("visibility") == "clock_private" and observed.get("schema") == "iron.native-combat-boundary.v1"
        try:
            current = {}
            if sorted(s["country"] for s in observed["sources"]) != sorted(tags):
                raise ValueError("combat source countries differ")
            for source in observed["sources"]:
                tag, date, rid = source["country"], source["date_raw"], source["request_id"]
                intent, receipt = intents[rid], receipts[rid]
                if date != observed["date_raw"] or intent["operation"] != OPERATION or intent["payload"] != list_payload(tag, date) or receipt["operation"] != OPERATION:
                    raise ValueError("combat native source binding differs")
                rows = battle_information_rows(receipt["result"], tag, date)
                current[tag] = sorted(row["battle_handle"] for row in rows)
            changes = {tag: [] if previous is None else sorted(set(current[tag]) - set(previous[tag])) for tag in tags}
            good = (good and observed["initial_baseline"] == (previous is None)
                    and observed["battle_handles"] == current and observed["new_battle_handles"] == changes
                    and boundary.get("combat_started") is any(changes.values()))
            previous = current
        except (KeyError, TypeError, ValueError) as error:
            audit.add(prefix + f":combat_boundary:{index}", False, detail=str(error))
            continue
        audit.add(prefix + f":combat_boundary:{index}", good)
