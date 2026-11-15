"""Project trade records involving one country from an already parsed save.

The save stores trade agreements below the exporting country's
``resources.export`` collection. This module projects the requested country's
own exports and only matching incoming records from country records that the
caller already supplied. It does not expand the save, inspect unrelated
foreign resource data, infer missing partners, or turn raw fields into
unverified units.
"""
from __future__ import annotations

import copy


SCHEMA = "iron.resource_trade_read_model.v1"
TRADE_FIELDS = (
    "id", "country", "receiver", "resource", "request", "delivered",
    "efficiency", "efficiency_due_to_lost_convoys", "convoys_subscriber",
    "required_cic", "lended_cic", "start_date", "last_recalc_date",
)


def _mapping(value):
    return value if isinstance(value, dict) else {}


def _rows(value):
    """Normalize the parser's repeated-key / anonymous-block shapes."""
    if value is None:
        return None
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        if "__items__" in value:
            items = value["__items__"]
            return items if isinstance(items, list) else [items]
        # An empty block is an observed empty collection. A singleton trade
        # record is also a dict, but has the fields that identify that record.
        if any(field in value for field in TRADE_FIELDS):
            return [value]
        return []
    return [value]


def _trade_row(record, exporting_country, direction):
    raw = copy.deepcopy(record)
    record = _mapping(record)
    receiver = record.get("receiver")
    partner_field = record.get("country")
    partner_candidates = [v for v in (receiver, partner_field)
                          if isinstance(v, str) and v]
    partner = receiver if isinstance(receiver, str) and receiver else (
        partner_field if isinstance(partner_field, str) and partner_field else None)
    partner_status = "observed_receiver_field" if isinstance(receiver, str) and receiver else (
        "partner_field_only" if isinstance(partner_field, str) and partner_field else "unknown")
    if len(set(partner_candidates)) > 1:
        partner = None
        partner_status = "conflicting_partner_fields"
    return {
        "exporting_country": exporting_country,
        "relationship_to_requested_country": direction,
        "partner_country_candidate": partner,
        "partner_country_status": partner_status,
        "direction_source": "country.resources.export",
        "record_id_raw": copy.deepcopy(record.get("id")),
        "resource_raw": copy.deepcopy(record.get("resource")),
        "request_raw": copy.deepcopy(record.get("request")),
        "delivered_raw": copy.deepcopy(record.get("delivered")),
        "efficiency_raw": copy.deepcopy(record.get("efficiency")),
        "efficiency_due_to_lost_convoys_raw": copy.deepcopy(record.get("efficiency_due_to_lost_convoys")),
        "convoys_subscriber_raw": copy.deepcopy(record.get("convoys_subscriber")),
        "required_cic_raw": copy.deepcopy(record.get("required_cic")),
        "lended_cic_raw": copy.deepcopy(record.get("lended_cic")),
        "start_date_raw": copy.deepcopy(record.get("start_date")),
        "last_recalc_date_raw": copy.deepcopy(record.get("last_recalc_date")),
        "raw": raw,
    }


def build_resource_trade_read_model(parsed, country):
    """Build an own-country view without returning unrelated countries' data.

    Incoming agreements can only be matched against exporting-country records
    already present in ``parsed['countries']``. The parser's usual selected-tag
    saves therefore produce a partial incoming list; the ``imported`` totals
    remain available from the requested country's own resources block.
    """
    countries = _mapping(parsed.get("countries"))
    if country not in countries:
        raise ValueError("Requested own country is absent")

    own = _mapping(countries[country])
    own_resources = _mapping(own.get("resources"))
    if "export" in own_resources and own_resources["export"] is not None:
        own_export_rows = _rows(own_resources["export"])
        outgoing_status = "observed"
        outgoing = [
            _trade_row(row, country, "outgoing")
            for row in own_export_rows
            if isinstance(row, dict)
        ]
    else:
        outgoing_status = "unknown"
        outgoing = None

    incoming = []
    for exporting_country, candidate in countries.items():
        if exporting_country == country:
            continue
        resources = _mapping(_mapping(candidate).get("resources"))
        if "export" not in resources or resources["export"] is None:
            continue
        for row in _rows(resources["export"]):
            if not isinstance(row, dict):
                continue
            # Prefer the explicit receiver. The older/secondary `country`
            # field is retained as raw evidence but never overrides a
            # conflicting receiver.
            receiver = row.get("receiver")
            if receiver == country:
                incoming.append(_trade_row(row, exporting_country, "incoming"))

    imported = copy.deepcopy(own_resources.get("imported"))
    imported_status = "observed_raw" if "imported" in own_resources else "unknown"
    return {
        "schema": SCHEMA,
        "country": country,
        "date": copy.deepcopy(parsed.get("date")),
        "source": {
            "kind": "matching_parsed_text_save",
            "scope": "requested_country_plus_only_matching_incoming_contract_rows",
        },
        "outgoing_contracts": {
            "status": outgoing_status,
            "rows": outgoing,
        },
        "incoming_contracts": {
            "status": "partial_from_supplied_export_records",
            "rows": incoming,
            "coverage": "only_export_records_already_present_in_parsed_input",
        },
        "own_resource_totals": {
            "imported_raw": imported,
            "imported_status": imported_status,
            "produced_raw": copy.deepcopy(own_resources.get("produced")),
            "exported_raw": copy.deepcopy(own_resources.get("exported")),
            "to_export_raw": copy.deepcopy(own_resources.get("to_export")),
            "base_export_raw": copy.deepcopy(own_resources.get("base_export")),
            "auto_import_enabled_raw": copy.deepcopy(own_resources.get("auto_import_enabled")),
            "max_factories_for_auto_import_raw": copy.deepcopy(own_resources.get("max_factories_for_auto_import")),
        },
        "field_semantics": {
            "resource_raw": "save resource key; unit/name mapping not applied",
            "request_raw": "save field retained; semantics unresolved",
            "delivered_raw": "save field named delivered; unit and time basis unresolved",
            "convoys_subscriber_raw": "save structure retained; allocation semantics unresolved",
            "required_cic_raw": "save field retained; settlement/unit semantics unresolved",
            "lended_cic_raw": "save field retained; settlement/unit semantics unresolved",
        },
    }
