"""Pure, public-only quotation ledger. No game commands or private-channel inference."""
import copy
from decimal import Decimal
import math
import re

TERM_FIELDS = {"direction", "quantity", "unit", "time_window", "exchange", "capability"}
PRICE_FIELDS = {"exchange_quantity", "exchange_unit", "exchange_capability"}


def _text(value, label, maximum=300):
    if not isinstance(value, str) or not 0 < len(value.strip()) <= maximum:
        raise ValueError("Invalid deal " + label)


def _concrete_terms(terms):
    return {key: (value.strip() if isinstance(value, str) else value)
            for key, value in terms.items() if key not in {"capability", "exchange_capability"}}


def check_deals(message, tags, *, priced_deals=False):
    events = message.get("deals", [])
    if not isinstance(events, list) or len(events) > 3:
        raise ValueError("A public message permits at most three deal events")
    for event in events:
        if not isinstance(event, dict):
            raise ValueError("Invalid deal event")
        action = event.get("action")
        required = {"action", "offer_id", "quote"}
        if action in ("offer", "reopen"):
            required |= {"target", "terms"}
        if action == "reopen":
            required |= {"supersedes", "change_reason"}
        if action not in ("offer", "reopen", "refuse", "accept") or set(event) != required:
            raise ValueError("Invalid deal event schema")
        if not isinstance(event["offer_id"], str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,100}", event["offer_id"]):
            raise ValueError("Invalid offer_id")
        _text(event["quote"], "quote", 600)
        if event["quote"] not in message["message"]:
            raise ValueError("Deal quote must occur verbatim in this public message")
        if action in ("offer", "reopen"):
            if event["target"] not in tags or event["target"] == message["country"]:
                raise ValueError("Deal target must be another participant")
            terms = event["terms"]
            fields = TERM_FIELDS | PRICE_FIELDS if priced_deals else TERM_FIELDS
            if not isinstance(terms, dict) or set(terms) != fields:
                raise ValueError("Priced deals require exchange_quantity, exchange_unit and exchange_capability" if priced_deals else "Invalid deal terms")
            quantities = {"quantity", "exchange_quantity"} if priced_deals else {"quantity"}
            for key in fields - quantities:
                _text(terms[key], key)
            for key in quantities:
                quantity = terms[key]
                if type(quantity) not in (int, float) or not math.isfinite(quantity) or quantity <= 0:
                    raise ValueError("Deal " + key + " must be a positive finite number")
            if priced_deals:
                exchange = terms["exchange"]
                if exchange not in message["message"]:
                    raise ValueError("Priced exchange must occur verbatim in this public message")
                amounts = re.findall(r"(?<![\d.])([0-9]+(?:\.[0-9]+)?)\s*" + re.escape(terms["exchange_unit"]), exchange)
                if not any(Decimal(amount) == Decimal(str(terms["exchange_quantity"])) for amount in amounts):
                    raise ValueError("Priced exchange must state its exact Arabic-number amount and exchange_unit")
        if action == "reopen":
            _text(event["supersedes"], "supersedes", 100)
            _text(event["change_reason"], "change_reason")
            if event["change_reason"] not in message["message"]:
                raise ValueError("Reopen change_reason must occur in the public message")
    return events


def check_topic_refusals(message, tags):
    events = message.get("topic_refusals")
    if not isinstance(events, list) or len(events) > 3:
        raise ValueError("topic_refusals must be an array of at most three public topic events")
    for event in events:
        required = {"action", "topic_id", "target", "direction", "quote"}
        if isinstance(event, dict) and event.get("action") == "reopen":
            required |= {"supersedes", "changed_conditions"}
        if not isinstance(event, dict) or event.get("action") not in ("refuse", "reopen") or set(event) != required:
            raise ValueError("Invalid topic refusal schema")
        if not isinstance(event["topic_id"], str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,100}", event["topic_id"]):
            raise ValueError("Invalid stable topic_id")
        if event["target"] not in tags or event["target"] == message["country"]:
            raise ValueError("Topic event must address another participating country")
        _text(event["direction"], "topic direction")
        _text(event["quote"], "topic quote", 600)
        if event["quote"] not in message["message"] or event["direction"] not in event["quote"]:
            raise ValueError("Topic quote must occur verbatim in this public message and identify the direction")
        if event["action"] == "reopen":
            _text(event["supersedes"], "superseded topic", 100)
            change = event["changed_conditions"]
            if not isinstance(change, dict) or set(change) != {"before", "after"}:
                raise ValueError("Topic reopen requires concrete before/after conditions")
            for key in ("before", "after"):
                _text(change[key], "changed condition")
                if change[key] not in event["quote"]:
                    raise ValueError("Changed topic conditions must occur verbatim in the quote")
            if change["before"].strip() == change["after"].strip():
                raise ValueError("Topic reopen requires different conditions")
    return events


def _apply_topic_event(topics, event, actor, turn, source):
    topic_id, action = event["topic_id"], event["action"]
    topic = topics.get(topic_id)
    if action == "reopen":
        previous = topics.get(event["supersedes"])
        if topic or not previous or previous["proposer"] != actor or previous["refuser"] != event["target"]:
            raise ValueError("Only the original proposer can reopen this topic with a new topic_id")
        if previous.get("reopened_as"):
            raise ValueError("This topic was already reopened; use its current topic_id")
        if previous["status"] != "stopped":
            previous.update(status="stopped", stopped_turn=turn, stop_reason="提议者公开改变条件，以新议题接续；未宣称已有价格流拍。")
        previous["reopened_as"] = topic_id
        topics[topic_id] = {"topic_id": topic_id, "proposer": actor, "refuser": event["target"],
                            "direction": event["direction"], "status": "reopened", "created_turn": turn,
                            "refusal_turns": [], "sources": [source], "supersedes": event["supersedes"],
                            "changed_conditions": copy.deepcopy(event["changed_conditions"])}
        return
    if topic is None:
        same = [row for row in topics.values() if row["proposer"] == event["target"] and row["refuser"] == actor
                and row["direction"].strip() == event["direction"].strip()]
        if same:
            raise ValueError("Reuse the stable topic_id; changing IDs does not reset topic refusals")
        topic = {"topic_id": topic_id, "proposer": event["target"], "refuser": actor,
                 "direction": event["direction"], "status": "refused", "created_turn": turn,
                 "refusal_turns": [], "sources": []}
        topics[topic_id] = topic
    if (topic["proposer"] != event["target"] or topic["refuser"] != actor
            or topic["direction"].strip() != event["direction"].strip()):
        raise ValueError("Topic refusal must retain its original parties and direction")
    topic["sources"].append(source)
    if topic["status"] == "stopped":
        return
    topic["status"] = "refused"
    if turn not in topic["refusal_turns"]:
        topic["refusal_turns"].append(turn)
        if turn - 1 in topic["refusal_turns"]:
            topic.update(status="stopped", stopped_turn=turn,
                         stop_reason=f"对手在连续游戏回合 {turn - 1}、{turn} 明确拒绝该方向，停止追问；未报价议题关闭，不是假称实价流拍。")


def rebuild_state(records, tags, capabilities=None, current_turn=None, *, priced_deals=False, topic_refusals=False):
    """Replay [{turn_id, public_diplomacy}] in visible order; other fields are ignored.

    capabilities maps public capability keys to {status:'confirmed', evidence:'...'}.
    An offer is a statement, never evidence that an action is executable or fulfilled.
    """
    offers = {}
    topics = {}
    last_turn = 0
    for record in records:
        turn = record["turn_id"]
        if type(turn) is not int or turn < 1 or turn < last_turn:
            raise ValueError("Deal records require ordered positive game turn IDs")
        last_turn = turn
        for index, message in enumerate(record.get("public_diplomacy", [])):
            # Explicitly private rows cannot cross even if put in the wrong array.
            if message.get("visibility", "public") != "public" or "to" in message:
                continue
            if message.get("country") not in tags:
                raise ValueError("Unknown public deal speaker")
            if topic_refusals:
                for topic_index, event in enumerate(check_topic_refusals(message, tags)):
                    source = {"turn_id": turn, "message_index": index, "topic_event_index": topic_index,
                              "message_id": message.get("id"), "quote": event["quote"]}
                    _apply_topic_event(topics, event, message["country"], turn, source)
            for event_index, event in enumerate(check_deals(message, tags, priced_deals=priced_deals)):
                actor, offer_id = message["country"], event["offer_id"]
                action = event["action"]
                source = {"turn_id": turn, "message_index": index, "event_index": event_index,
                          "message_id": message.get("id"), "quote": event["quote"]}
                if action in ("offer", "reopen"):
                    if offer_id in offers:
                        original = offers[offer_id]
                        if (action == "offer" and original["country"] == actor
                                and original["target"] == event["target"]
                                and original["status"] in ("open", "refused")
                                and _concrete_terms(original["terms"]) == _concrete_terms(event["terms"])):
                            # Reiterating the same open negotiation preserves its
                            # original age, terms and distinct-turn refusals.
                            original["sources"].append(source)
                            continue
                        raise ValueError("Duplicate offer_id cannot change author, target, terms or reopen a closed offer: " + offer_id)
                    previous = None
                    if action == "reopen":
                        previous = offers.get(event["supersedes"])
                        if (not previous or previous["country"] != actor or previous["target"] != event["target"]
                                or previous["status"] == "agreed"):
                            raise ValueError("Reopen must reference own non-agreed offer to this target")
                        if _concrete_terms(previous["terms"]) == _concrete_terms(event["terms"]):
                            raise ValueError("Reopen requires changed concrete terms")
                    for old in offers.values():
                        if (old["country"] == actor and old["target"] == event["target"]
                                and _concrete_terms(old["terms"]) == _concrete_terms(event["terms"])):
                            raise ValueError("Unchanged terms must retain the original offer_id")
                    if previous:
                        if previous["status"] != "archived":
                            previous.update(status="archived", archive_reason="报价方公开修改条件，以新报价接续。", archived_turn=turn)
                        previous["reopened_as"] = offer_id
                    offers[offer_id] = {"offer_id": offer_id, "country": actor, "target": event["target"],
                                        "terms": copy.deepcopy(event["terms"]), "status": "open",
                                        "created_turn": turn, "refusal_turns": [], "sources": [source]}
                    if previous:
                        offers[offer_id].update(supersedes=event["supersedes"], change_reason=event["change_reason"])
                else:
                    offer = offers.get(offer_id)
                    if not offer or actor != offer["target"]:
                        raise ValueError("Only the named target may respond to a known offer")
                    if offer["status"] in ("archived", "agreed"):
                        # Repeated restatements do not revive archives or erase agreements.
                        if action == "accept" and offer["status"] == "agreed":
                            continue
                        if action == "refuse" and offer["status"] == "archived":
                            continue
                        raise ValueError("Closed offer requires changed terms and a new offer_id")
                    offer["sources"].append(source)
                    if action == "accept":
                        offer.update(status="agreed", agreed_turn=turn)
                    elif turn not in offer["refusal_turns"]:
                        offer["refusal_turns"].append(turn)
                        offer["status"] = "refused"
                        if turn - 1 in offer["refusal_turns"]:
                            offer.update(status="archived", archived_turn=turn,
                                         archive_reason=f"对象在连续游戏回合 {turn - 1}、{turn} 明确拒绝；本报价流拍，不再催价。")
    if current_turn is None:
        current_turn = last_turn
    if type(current_turn) is not int or current_turn < last_turn:
        raise ValueError("current_turn precedes public records")
    def capability_status(key):
        proof = (capabilities or {}).get(key, {})
        confirmed = isinstance(proof, dict) and proof.get("status") == "confirmed" and isinstance(proof.get("evidence"), str) and bool(proof["evidence"].strip())
        result = {"status": "confirmed" if confirmed else "unconfirmed"}
        if confirmed:
            result["evidence"] = proof["evidence"]
        return result
    for offer in offers.values():
        offer["capability"] = capability_status(offer["terms"]["capability"])
        if priced_deals:
            offer["exchange_capability"] = capability_status(offer["terms"]["exchange_capability"])
    state = {"schema": "iron.public-deals.v2" if priced_deals else "iron.public-deals.v1",
             "turn_id": current_turn, "offers": list(offers.values())}
    if priced_deals:
        state["capability_catalog"] = []
        for key, proof in sorted((capabilities or {}).items()):
            _text(key, "capability catalog key")
            row = {"key": key, **capability_status(key)}
            if isinstance(proof, dict) and isinstance(proof.get("evidence"), str) and proof["evidence"].strip():
                row["evidence"] = proof["evidence"]
            state["capability_catalog"].append(row)
    if topic_refusals:
        state.update(topic_schema="iron.public-topics.v1", topics=list(topics.values()))
    return state


def export_summary(state):
    """Small public projection; raw negotiation logs and promise ledgers stay intact."""
    fields = ("offer_id", "country", "target", "terms", "status", "capability", "exchange_capability", "refusal_turns",
              "archive_reason", "archived_turn", "supersedes", "change_reason", "reopened_as")
    rows = [{key: copy.deepcopy(row[key]) for key in fields if key in row} for row in state["offers"]]
    summary = {"schema": state["schema"], "turn_id": state["turn_id"],
               "current": [row for row in rows if row["status"] != "archived"],
               "archived": [row for row in rows if row["status"] == "archived"]}
    if state["schema"] == "iron.public-deals.v2":
        summary["capability_catalog"] = [{key: copy.deepcopy(row[key]) for key in ("key", "status", "evidence") if key in row}
                                         for row in state.get("capability_catalog", [])]
    if "topics" in state:
        fields = ("topic_id", "proposer", "refuser", "direction", "status", "refusal_turns", "stop_reason",
                  "stopped_turn", "supersedes", "changed_conditions", "reopened_as")
        topics = [{key: copy.deepcopy(row[key]) for key in fields if key in row} for row in state["topics"]]
        summary.update(topic_schema="iron.public-topics.v1",
                       active_topics=[row for row in topics if row["status"] != "stopped"],
                       stopped_topics=[row for row in topics if row["status"] == "stopped"])
    return summary
