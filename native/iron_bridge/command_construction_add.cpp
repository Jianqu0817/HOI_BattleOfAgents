#include "command_construction_add.hpp"

#include <charconv>
#include <algorithm>
#include <climits>
#include <sstream>

#ifndef IRON_CONSTRUCTION_ADD_VERSION
#define IRON_CONSTRUCTION_ADD_VERSION 4
#endif
#if IRON_CONSTRUCTION_ADD_VERSION == 4
#define IRON_CONSTRUCTION_ADD_OPERATION "native_construction_add_exp_v4"
#define IRON_CONSTRUCTION_ADD_READY "false"
#define IRON_CONSTRUCTION_ADD_EXPERIMENTAL "true"
#define IRON_CONSTRUCTION_ADD_SCOPE_METADATA ""
#elif IRON_CONSTRUCTION_ADD_VERSION == 5
#define IRON_CONSTRUCTION_ADD_OPERATION "native_construction_add_v5"
#define IRON_CONSTRUCTION_ADD_READY "true"
#define IRON_CONSTRUCTION_ADD_EXPERIMENTAL "false"
#define IRON_CONSTRUCTION_ADD_SCOPE_METADATA "\"state_enqueue_amount\":1,\"province_enqueue\":false,\"railway_enqueue\":false,\"multi_level_enqueue\":false,\"save_reload_persistence_validated\":false,"
#else
#error Frozen construction-add v1/v2/v3 operations must not be rebuilt; use version 4 or 5
#endif

namespace iron {
namespace {

std::string error(const char* message) {
    return std::string("{\"ok\":false,\"ready\":" IRON_CONSTRUCTION_ADD_READY ",\"error\":\"") +
           message + "\",\"posted\":false,\"effect_verified\":false}";
}

std::vector<std::string_view> split(std::string_view input) {
    std::vector<std::string_view> parts;
    while (!input.empty()) {
        const auto first = input.find_first_not_of(" \t\r\n");
        if (first == input.npos) break;
        input.remove_prefix(first);
        const auto end = input.find_first_of(" \t\r\n");
        parts.push_back(input.substr(0, end));
        if (end == input.npos) break;
        input.remove_prefix(end);
    }
    return parts;
}

template <class T>
bool number(std::string_view text, T& value) {
    if (text.empty()) return false;
    const auto parsed = std::from_chars(text.data(), text.data() + text.size(), value);
    return parsed.ec == std::errc{} && parsed.ptr == text.data() + text.size();
}

bool country_tag(std::string_view tag) {
    if (tag.size() != 3) return false;
    for (const char c : tag) if (c < 'A' || c > 'Z') return false;
    return true;
}

void write_json_string(std::ostream& out, std::string_view value) {
    out << '"';
    for (const unsigned char ch : value) {
        switch (ch) {
            case '"': out << "\\\""; break;
            case '\\': out << "\\\\"; break;
            case '\b': out << "\\b"; break;
            case '\f': out << "\\f"; break;
            case '\n': out << "\\n"; break;
            case '\r': out << "\\r"; break;
            case '\t': out << "\\t"; break;
            default:
                if (ch < 0x20) {
                    static constexpr char hex[] = "0123456789abcdef";
                    out << "\\u00" << hex[ch >> 4] << hex[ch & 0x0f];
                } else {
                    out << static_cast<char>(ch);
                }
        }
    }
    out << '"';
}

void write_applicability(std::ostream& out, const std::optional<bool>& value) {
    if (!value) out << "null";
    else out << (*value ? "true" : "false");
}

}  // namespace

std::int64_t construction_target_amount(const std::vector<ConstructionLineTarget>& targets, int state_id, int building_type_id) {
    std::int64_t total{};
    for (const auto& target : targets) {
        if (target.location_kind == "state" && target.location_id == state_id &&
            target.building_type_id == building_type_id && target.slot_id == 0) total += target.amount_raw;
    }
    return total;
}

std::string construction_add_command(const ConstructionAddApi& api, std::string_view payload) {
    const auto args = split(payload);
    if (args.empty()) return error("expected status, list, or construction_enqueue_state_build/post");
    if (args[0] == "status" && args.size() == 1) {
        return "{\"ok\":true,\"operation\":\"" IRON_CONSTRUCTION_ADD_OPERATION "\",\"ready\":" IRON_CONSTRUCTION_ADD_READY ",\"experimental\":" IRON_CONSTRUCTION_ADD_EXPERIMENTAL ",\"abi_ready\":true,\"live_validated\":" IRON_CONSTRUCTION_ADD_READY "," IRON_CONSTRUCTION_ADD_SCOPE_METADATA "\"normal_command_queue\":true,\"building_catalog\":true,\"line_target_getter\":true,\"expected_target_amount_required\":true,\"construction_enqueue_build_only\":true,\"construction_enqueue_post_enabled\":true,\"construction_enqueue\":" IRON_CONSTRUCTION_ADD_READY ",\"effect_verified\":false}";
    }

    if (args[0] == "building_catalog" && args.size() == 1) {
        std::vector<ConstructionBuildingCatalogItem> items;
        std::string catalog_error;
        if (!api.catalog || !api.catalog(api.queue.context, items, catalog_error)) {
            return error(catalog_error.empty() ? "runtime building catalog unavailable" : catalog_error.c_str());
        }
        std::ostringstream out;
        out << "{\"ok\":true,\"ready\":" IRON_CONSTRUCTION_ADD_READY ",\"kind\":\"building_catalog\","
               "\"source\":\"current_runtime_CBuildingDatabase\",\"count\":" << items.size()
            << ",\"buildings\":[";
        for (std::size_t i = 0; i < items.size(); ++i) {
            if (i) out << ',';
            const auto& item = items[i];
            out << "{\"building_type_id\":" << item.building_type_id << ",\"localized_name\":";
            write_json_string(out, item.localized_name);
            out << ",\"localized_plural\":";
            write_json_string(out, item.localized_plural);
            out << ",\"state_applicable\":";
            write_applicability(out, item.state_applicable);
            out << ",\"province_applicable\":";
            write_applicability(out, item.province_applicable);
            if (!item.applicability_evidence.empty()) {
                out << ",\"applicability_evidence\":";
                write_json_string(out, item.applicability_evidence);
            }
            out << '}';
        }
        out << "]}";
        return out.str();
    }

    const bool list = args[0] == "list";
    const bool targets_query = args[0] == "line_targets";
    const bool build = args[0] == "construction_enqueue_state_build";
    const bool post = args[0] == "construction_enqueue_state_post";
    if ((!list && !targets_query && !build && !post) || args.size() != ((list || targets_query) ? 2 : 8)) return error("invalid construction-add payload");
    if (!country_tag(args[1])) return error("country tag must be three uppercase letters");

    ConstructionSnapshot snapshot;
    if (!api.queue.read || !api.queue.read(api.queue.context, args[1], snapshot)) {
        return error("complete owned construction queue unavailable");
    }
    if (snapshot.country != snapshot.played) return error("requires the current played country");
    if (list) return construction_command(api.queue, payload);
    std::vector<ConstructionLineTarget> targets;
    std::string target_error;
    if (!api.targets || !api.targets(api.queue.context, snapshot, targets, target_error))
        return error(target_error.empty() ? "complete building line targets unavailable" : target_error.c_str());
    if (targets_query) {
        std::ostringstream out;
        out << "{\"ok\":true,\"operation\":\"line_targets\",\"snapshot\":{\"country\":\"" << args[1]
            << "\",\"country_index\":" << snapshot.country << ",\"played\":" << (snapshot.country == snapshot.played ? "true" : "false")
            << ",\"date_raw\":" << snapshot.date_raw << ",\"paused\":" << (snapshot.paused ? "true" : "false")
            << ",\"queue_count\":" << snapshot.lines.size() << ",\"lines\":[";
        for (std::size_t i = 0; i < snapshot.lines.size(); ++i) {
            if (i) out << ',';
            const auto& line = snapshot.lines[i];
            const auto kind = line.kind == GeneralLineKind::building ? "building_construction" :
                line.kind == GeneralLineKind::ship_refit ? "ship_refit" : "railway_construction";
            out << "{\"handle\":\"0x" << std::hex << line.handle << std::dec << "\",\"id\":" << (line.handle >> 32)
                << ",\"type\":" << static_cast<std::uint32_t>(line.handle) << ",\"kind\":\"" << kind << "\",\"priority\":" << line.priority
                << ",\"amount_raw\":";
            if (line.amount_known) out << line.amount_raw; else out << "null";
            out << ",\"reference\":";
            if (line.kind != GeneralLineKind::building) out << "null";
            else {
                const auto found = std::find_if(targets.begin(), targets.end(), [&](const auto& target) { return target.handle == line.handle; });
                if (found == targets.end()) return error("building line target snapshot is incomplete");
                out << "{\"location_id\":" << found->location_id << ",\"building_type_id\":" << found->building_type_id
                    << ",\"slot_id\":" << found->slot_id << ",\"location_kind\":\"" << found->location_kind << "\"}";
            }
            out << '}';
        }
        out << "]},\"targets_complete\":true,\"getter_source\":\"normal_CBuilding_11632b0\"}";
        return out.str();
    }

    int date_raw{}, expected_count{};
    ConstructionAddRequest request;
    if (!number(args[2], date_raw) || !number(args[3], expected_count) ||
        !number(args[4], request.expected_target_amount_raw) || !number(args[5], request.state_id) || !number(args[6], request.building_type_id) ||
        !number(args[7], request.amount)) {
        return error("invalid date, queue count, state id, building type id or amount");
    }
    request.expected_queue_count = expected_count;
    if (!snapshot.paused) return error("requires a paused game");
    if (snapshot.date_raw != date_raw) return error("date changed since snapshot");
    if (expected_count < 0 || expected_count > INT_MAX ||
        static_cast<std::size_t>(expected_count) != snapshot.lines.size()) {
        return error("construction queue count changed since snapshot");
    }
    if (request.state_id <= 0 || request.building_type_id <= 0 || request.amount != 1) {
        return error("state construction currently requires positive ids and exactly one level");
    }

    if (request.expected_target_amount_raw < 0 ||
        construction_target_amount(targets, request.state_id, request.building_type_id) != request.expected_target_amount_raw)
        return error("target construction amount changed since snapshot");

    ConstructionAddResult result;
    if (!api.add || !api.add(api.queue.context, snapshot, request, post, result)) {
        return error(result.error.empty() ? "state, building template or native command identity could not be resolved" : result.error.c_str());
    }

    std::ostringstream out;
    const bool ok = result.reference_verified && result.target_identity_verified &&
                    result.constructed_verified && result.can_execute &&
                    (!post || (result.posted && result.queue_accepted));
    out << "{\"ok\":" << (ok ? "true" : "false")
        << ",\"ready\":" IRON_CONSTRUCTION_ADD_READY ",\"reference_verified\":" << (result.reference_verified ? "true" : "false")
        << ",\"reference\":{\"state_id\":" << result.reference_state
        << ",\"building_type_id\":" << result.reference_building
        << ",\"slot_id\":" << result.reference_slot << "}"
        << ",\"context_province_id\":" << result.context_province_id
        << ",\"target_identity_verified\":" << (result.target_identity_verified ? "true" : "false")
        << ",\"constructed_verified\":" << (result.constructed_verified ? "true" : "false")
        << ",\"can_execute\":" << (result.can_execute ? "true" : "false")
        << ",\"posted\":" << (result.posted ? "true" : "false")
        << ",\"queue_accepted\":" << (result.queue_accepted ? "true" : "false")
        << ",\"effect_verified\":false,\"readback_required\":" << (post ? "true" : "false")
        << ",\"before_target_amount_raw\":" << result.before_target_amount_raw
        << ",\"expected_target_amount_raw\":" << request.expected_target_amount_raw
        << ",\"before_queue_count\":" << snapshot.lines.size()
        << ",\"state_id\":" << request.state_id
        << ",\"building_type_id\":" << request.building_type_id
        << ",\"amount\":" << request.amount << ",\"kind\":1";
    if (!result.error.empty()) out << ",\"error\":\"" << result.error << "\"";
    out << '}';
    return out.str();
}

}  // namespace iron
