"""Explicitly published counts, never sealed order contents or locations."""
import copy


COUNT_FIELDS = ("confirmed_new_actions", "attempted_new_actions", "unconfirmed_new_actions", "interface_issue_count")


ADJUDICATION_FIELDS = ("legal_rejection_count", "proposal_conflict_count", "transport_failure_count", "runtime_failure_count", "unclassified_issue_count")


def public_activity_event(result, tags, issue_counts=None, *, mode="legacy", issues=None):
    from story_channels import _id
    if mode not in ("legacy", "adjudication_v1"):
        raise ValueError("unknown activity publication mode")
    if mode == "adjudication_v1":
        if issue_counts is not None or issues is None:
            raise ValueError("adjudication publication requires issue records, not legacy counts")
        from host_evidence import issue_summary
        classified = {r["country"]: r for r in issue_summary(issues)["countries"]}
    counts = issue_counts or {}
    rows = []
    for tag in tags:
        actions = [a for a in result.get("actions", []) if a.get("country") == tag]
        confirmed = sum(a.get("status") == "applied" and a.get("verification", {}).get("verified") is True for a in actions)
        issue_count = counts.get(tag, 0)
        if type(issue_count) is not int or issue_count < 0:
            raise ValueError("public activity issue counts must be nonnegative integers")
        rows.append({"country": tag, "confirmed_new_actions": confirmed,
                     "attempted_new_actions": len(actions), "unconfirmed_new_actions": len(actions) - confirmed,
                     "interface_issue_count": issue_count})
        if mode == "adjudication_v1":
            classes = classified.get(tag, {})
            rows[-1].update({field: classes.get(category, 0) for field, category in zip(
                ADJUDICATION_FIELDS, ("legal_rejection", "proposal_conflict", "transport_failure", "runtime_failure", "unclassified"))})
            rows[-1]["interface_issue_count"] = rows[-1]["transport_failure_count"] + rows[-1]["runtime_failure_count"]
    row = {"visibility": "public", "kind": "activity_summary",
           "observed_date": result["final_save"]["parsed_date"],
           "facts": {"turn_id": result["turn_id"], "countries": rows},
           "source": {"kind": "native_confirmed_activity_counts", **({"mode": mode} if mode != "legacy" else {})}}
    row["id"] = _id("event", {"match_id": result["match_id"], "event": row})
    return row


def project_activity_event(row):
    """Reject malformed counts and drop any extra field before public routing."""
    if (row.get("visibility") != "public" or row.get("kind") != "activity_summary"
            or row.get("source", {}).get("kind") != "native_confirmed_activity_counts"
            or not isinstance(row.get("id"), str) or not row["id"]):
        raise ValueError("invalid published activity source")
    mode = row.get("source", {}).get("mode", "legacy")
    if mode not in ("legacy", "adjudication_v1"):
        raise ValueError("unknown activity publication mode")
    fields = COUNT_FIELDS + (ADJUDICATION_FIELDS if mode == "adjudication_v1" else ())
    facts = row.get("facts", {})
    if type(facts.get("turn_id")) is not int or facts["turn_id"] < 1 or not isinstance(facts.get("countries"), list):
        raise ValueError("invalid public activity facts")
    rows, seen = [], set()
    for item in facts["countries"]:
        tag = item.get("country")
        required = ("confirmed_new_actions", "interface_issue_count") + (ADJUDICATION_FIELDS if mode == "adjudication_v1" else ())
        if (not isinstance(tag, str) or tag in seen
                or any(type(item.get(k)) is not int or item[k] < 0 for k in required)
                or any(k in item and (type(item[k]) is not int or item[k] < 0) for k in fields)):
            raise ValueError("invalid public activity counts")
        if all(k in item for k in COUNT_FIELDS[:3]) and item["confirmed_new_actions"] + item["unconfirmed_new_actions"] != item["attempted_new_actions"]:
            raise ValueError("public activity counts do not reconcile")
        if mode == "adjudication_v1" and item["interface_issue_count"] != item["transport_failure_count"] + item["runtime_failure_count"]:
            raise ValueError("public failure counts do not reconcile")
        seen.add(tag)
        rows.append({"country": tag, **{key: item[key] for key in fields if key in item}})
    return {"id": row["id"], "visibility": "public", "kind": "activity_summary",
            "observed_date": copy.deepcopy(row.get("observed_date")),
            "facts": {"turn_id": facts["turn_id"], "countries": rows},
            "source": {"kind": "native_confirmed_activity_counts", **({"mode": mode} if mode != "legacy" else {})}}
