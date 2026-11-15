#include "command_decision_v4.hpp"

#include <algorithm>
#include <charconv>
#include <set>
#include <sstream>

namespace iron::decision_v4 { namespace {

std::string json_escape(std::string_view value) {
    std::string result;
    result.reserve(value.size());
    for (const unsigned char c : value) {
        switch (c) {
        case '"': result += "\\\""; break;
        case '\\': result += "\\\\"; break;
        case '\b': result += "\\b"; break;
        case '\f': result += "\\f"; break;
        case '\n': result += "\\n"; break;
        case '\r': result += "\\r"; break;
        case '\t': result += "\\t"; break;
        default:
            if (c < 0x20) return {};
            result.push_back(static_cast<char>(c));
        }
    }
    return result;
}

std::string error(std::string_view message) {
    return "{\"ok\":false,\"effect_observed\":false,\"cost_raw\":null,\"cost_known\":false,\"error\":\"" +
        json_escape(message) + "\"}";
}

std::vector<std::string_view> split(std::string_view text) {
    std::vector<std::string_view> tokens;
    while (!text.empty()) {
        const auto start = text.find_first_not_of(" \t\r\n");
        if (start == text.npos) break;
        text.remove_prefix(start);
        const auto end = text.find_first_of(" \t\r\n");
        tokens.push_back(text.substr(0, end));
        if (end == text.npos) break;
        text.remove_prefix(end);
    }
    return tokens;
}

template<class T> bool number(std::string_view value, T& result) {
    const auto parsed = std::from_chars(value.data(), value.data() + value.size(), result);
    return parsed.ec == std::errc{} && parsed.ptr == value.data() + value.size();
}

bool tag(std::string_view value) {
    return value.size() == 3 && std::all_of(value.begin(), value.end(), [](char c) {
        return c >= 'A' && c <= 'Z';
    });
}

bool identifier(std::string_view value) {
    return !value.empty() && value.size() <= 127 && std::all_of(value.begin(), value.end(), [](char c) {
        return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
               (c >= '0' && c <= '9') || c == '_' || c == '.';
    });
}

const Item* find_item(const Snapshot& snapshot, std::string_view id, bool& ambiguous) {
    const Item* found{};
    ambiguous = false;
    for (const auto& item : snapshot.decisions) {
        if (item.id != id) continue;
        if (found) { ambiguous = true; return nullptr; }
        found = &item;
    }
    return found;
}

bool read_snapshot(const Api& api, std::string_view country, Snapshot& snapshot) {
    if (!api.read || !api.read(api.context, country, snapshot)) return false;
    return snapshot.tag == country && snapshot.country_index > 0 &&
        snapshot.country_index == snapshot.played_index && snapshot.paused &&
        snapshot.database_count > 1 && snapshot.database_count <= 100000;
}

bool complete_snapshot(const Snapshot& snapshot) {
    if (snapshot.decisions.size() + 1 != snapshot.database_count) return false;
    std::set<std::string> ids;
    for (std::size_t i = 0; i < snapshot.decisions.size(); ++i) {
        const auto& item = snapshot.decisions[i];
        if (item.index != static_cast<int>(i + 1) || item.native_id != item.index ||
            item.pointer == 0 || !identifier(item.id) || !ids.insert(item.id).second) return false;
    }
    return true;
}

void item_json(std::ostream& out, const Item& item, bool can_execute,
               bool cost_known = false, std::int64_t cost_raw = 0) {
    out << "{\"id\":\"" << json_escape(item.id) << "\",\"index\":" << item.index
        << ",\"native_id\":" << item.native_id << ",\"mission\":false,\"visible\":true"
        << ",\"country_candidate\":" << (item.country_candidate ? "true" : "false")
        << ",\"targeted\":" << (item.targeted ? "true" : "false")
        << ",\"target_type\":\"" << (item.targeted ? "targeted" : "none") << "\""
        << ",\"taken\":" << (item.taken ? "true" : "false")
        << ",\"timed\":" << (item.timed ? "true" : "false")
        << ",\"can_execute\":" << (can_execute ? "true" : "false")
        << ",\"cost_raw\":";
    if (cost_known) out << cost_raw;
    else out << "null";
    out << ",\"cost_fixed_point_scale\":100000,\"cost_known\":"
        << (cost_known ? "true" : "false") << '}';
}

std::string snapshot_json(const Snapshot& snapshot) {
    std::ostringstream out;
    out << "{\"tag\":\"" << json_escape(snapshot.tag) << "\",\"country_index\":"
        << snapshot.country_index << ",\"date_raw\":" << snapshot.date_raw
        << ",\"paused\":true,\"political_power_raw\":" << snapshot.political_power_raw
        << ",\"ordinary_decision_selection\":true,\"normal_nonmission_database_complete\":true,\"native_database_count\":" << snapshot.database_count << '}';
    return out.str();
}

} // namespace

std::string command(const Api& api, std::string_view payload) {
    const auto args = split(payload);
    if (args.size() == 1 && args[0] == "status") {
        return "{\"ok\":true,\"operation\":\"native_decisions_v4\","
            "\"status\":\"normal_decisions\",\"ready\":false,\"abi_ready\":false,"
            "\"normal_decisions\":{\"availability\":\"experimental\",\"ready\":false,"
            "\"missions\":false,\"fee_known\":false},"
            "\"queueCompleteness\":{\"decision_database\":true,\"visible_normal_nonmission_only\":true},"
            "\"effect_readback_required\":true}";
    }
    if (args.empty()) return error("expected status, list TAG, inspect TAG ID, or build/post TAG DATE EXPECTED_PP EXPECTED_COST ID");
    const bool list = args[0] == "list";
    const bool inspect = args[0] == "inspect";
    const bool build = args[0] == "build";
    const bool post = args[0] == "post";
    if ((!list && !inspect && !build && !post) ||
        args.size() != (list ? 2U : inspect ? 3U : 6U)) {
        return error("expected status, list TAG, inspect TAG ID, or build/post TAG DATE EXPECTED_PP EXPECTED_COST ID");
    }
    if (!tag(args[1])) return error("TAG must be an uppercase three-letter country tag");

    Snapshot snapshot;
    if (!read_snapshot(api, args[1], snapshot))
        return error("paused current-country decision snapshot unavailable");
    if (!complete_snapshot(snapshot))
        return error("decision database snapshot is incomplete");
    if (list) {
        std::ostringstream out;
        out << "{\"ok\":true,\"operation\":\"list\",\"snapshot\":"
            << snapshot_json(snapshot) << ",\"cost_raw\":null,\"cost_known\":false,\"decisions\":[";
        std::size_t emitted{};
        for (const auto& item : snapshot.decisions) {
            if (!item.country_candidate || item.mission || !item.visible || item.taken || item.timed ||
                item.targeted) continue;
            NativeResult result{};
            if (!api.command || !api.command(api.context, snapshot, item, false, nullptr, result) ||
                !result.constructed_verified) return error("native decision probe failed");
            if (!result.can_execute) continue;
            if (emitted >= 512) return error("more than 512 normal decisions are executable; list needs a narrower scope");
            if (emitted++) out << ',';
            item_json(out, item, true, result.cost_known, result.cost_raw);
        }
        out << "],\"count\":" << emitted << ",\"missions_included\":false,\"list_scope\":\"visible_executable_untaken_untimed_normal_nonmission\"}";
        return out.str();
    }

    std::string_view id;
    int wanted_date{};
    std::int64_t expected_pp{}, expected_cost{};
    if (inspect) {
        id = args[2];
    } else {
        if (!number(args[2], wanted_date) || wanted_date <= 0 ||
            !number(args[3], expected_pp) || !number(args[4], expected_cost)) {
            return error("DATE must be positive and EXPECTED_PP and EXPECTED_COST must be integer native values");
        }
        id = args[5];
        if (wanted_date != snapshot.date_raw) return error("date changed since decision snapshot");
        if (expected_pp != snapshot.political_power_raw) return error("political power changed since decision snapshot");
    }
    if (!identifier(id)) return error("invalid decision ID");
    bool ambiguous{};
    const Item* item = find_item(snapshot, id, ambiguous);
    if (ambiguous) return error("decision ID is ambiguous in the native database");
    if (!item) return error("decision ID not in native database");
    if (item->index <= 0 || item->native_id != item->index || item->id != id)
        return error("decision database index and native ID disagree");
    if (item->mission) return error("mission decisions are outside this normal-decision interface");

    if ((build || post) && !item->targeted && !item->country_candidate)
        return error("decision is outside the native current-country normal candidate pool");

    if (!item->visible) {
        if (inspect) {
            std::ostringstream out;
            out << "{\"ok\":true,\"operation\":\"inspect\",\"snapshot\":" << snapshot_json(snapshot)
                << ",\"decision\":{\"id\":\"" << json_escape(item->id)
                << "\",\"native_id\":" << item->native_id << ",\"mission\":false,"
                << "\"country_candidate\":" << (item->country_candidate ? "true" : "false") << ",\"targeted\":" << (item->targeted ? "true" : "false") << ",\"target_type\":\"" << (item->targeted ? "targeted" : "none") << "\","
                << "\"visible\":false,\"taken\":" << (item->taken ? "true" : "false")
                << ",\"timed\":" << (item->timed ? "true" : "false")
                << ",\"can_execute\":false,\"cost_raw\":null,\"cost_known\":false}}";
            return out.str();
        }
        return error("decision is not visible to this country's native decision scope");
    }
    if ((build || post) && (item->taken || item->timed))
        return error("decision is already taken or timed");
    if (item->targeted || !item->country_candidate) {
        if (!inspect) return error("targeted decisions require the targeted command interface");
        std::ostringstream out;
        out << "{\"ok\":true,\"operation\":\"inspect\",\"snapshot\":" << snapshot_json(snapshot)
            << ",\"decision\":{\"id\":\"" << json_escape(item->id) << "\",\"native_id\":" << item->native_id
            << ",\"targeted\":" << (item->targeted ? "true" : "false")
            << ",\"target_type\":\"" << (item->targeted ? "targeted" : "none")
            << "\",\"visible\":true,\"can_execute\":null,\"cost_raw\":null,\"cost_known\":false,"
            << "\"normal_selection_supported\":false,\"country_candidate\":false},"
            << "\"constructed_verified\":false,\"posted\":false,\"effect_observed\":false}";
        return out.str();
    }

    NativeResult result{};
    if (!api.command || !api.command(api.context, snapshot, *item, post, inspect ? nullptr : &expected_cost, result) ||
        !result.constructed_verified) return error("native decision command construction or field verification failed");
    if (result.cost_changed) return error("decision cost changed since quote");
    if (result.duplicate_blocked) return error("duplicate decision post blocked until date or decision status changes");
    if (inspect) {
        std::ostringstream out;
        out << "{\"ok\":true,\"operation\":\"inspect\",\"snapshot\":" << snapshot_json(snapshot)
            << ",\"decision\":";
        item_json(out, *item, result.can_execute, result.cost_known, result.cost_raw);
        out << ",\"constructed_verified\":true,\"posted\":false,\"effect_observed\":false}";
        return out.str();
    }
    std::ostringstream out;
    const bool success = result.can_execute && (!post || (result.posted && result.queue_accepted));
    out << "{\"ok\":" << (success ? "true" : "false")
        << ",\"operation\":\"" << (post ? "post" : "build")
        << "\",\"snapshot\":" << snapshot_json(snapshot) << ",\"decision\":";
    item_json(out, *item, result.can_execute, result.cost_known, result.cost_raw);
    out << ",\"constructed_verified\":true,\"can_execute\":"
        << (result.can_execute ? "true" : "false")
        << ",\"cost_raw\":";
    if (result.cost_known) out << result.cost_raw;
    else out << "null";
    out << ",\"cost_fixed_point_scale\":100000,\"cost_known\":"
        << (result.cost_known ? "true" : "false")
        << ",\"posted\":" << (result.posted ? "true" : "false")
        << ",\"queue_accepted\":" << (result.queue_accepted ? "true" : "false")
        << ",\"effect_observed\":false,\"readback_required\":true}";
    return out.str();
}

} // namespace iron::decision_v4
