#include "command_progression.hpp"

#include <charconv>
#include <iomanip>
#include <sstream>
#include <vector>

#ifndef IRON_PROGRESSION_VERSION
#define IRON_PROGRESSION_VERSION 2
#endif

namespace iron {
namespace {

#if IRON_PROGRESSION_VERSION == 2
constexpr const char* kOperation = "native_progression_exp_v2";
#elif IRON_PROGRESSION_VERSION == 3
constexpr const char* kOperation = "native_progression_v3";
#elif IRON_PROGRESSION_VERSION == 4
constexpr const char* kOperation = "native_progression_v4";
#else
#error IRON_PROGRESSION_VERSION must be 2, 3 or 4
#endif

#if IRON_PROGRESSION_VERSION == 4
constexpr const char* kReadyJson = "true";
constexpr const char* kExperimentalJson = "false";
#else
constexpr const char* kReadyJson = "false";
constexpr const char* kExperimentalJson = "true";
#endif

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

bool country_tag(std::string_view value) {
    if (value.size() != 3) return false;
    for (const char c : value) if (c < 'A' || c > 'Z') return false;
    return true;
}

bool engine_id(std::string_view value, bool empty_sentinel = false) {
    if (empty_sentinel && value == "-") return true;
    if (value.empty() || value.size() > 200) return false;
    for (const char c : value) {
        if (!((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
              (c >= '0' && c <= '9') || c == '_' || c == '.' || c == '-')) return false;
    }
    return true;
}

std::string json_escape(std::string_view value) {
    std::ostringstream out;
    for (const unsigned char c : value) {
        switch (c) {
        case '"': out << "\\\""; break;
        case '\\': out << "\\\\"; break;
        case '\b': out << "\\b"; break;
        case '\f': out << "\\f"; break;
        case '\n': out << "\\n"; break;
        case '\r': out << "\\r"; break;
        case '\t': out << "\\t"; break;
        default:
            if (c < 0x20) out << "\\u00" << std::hex << std::setw(2) << std::setfill('0')
                              << static_cast<unsigned>(c) << std::dec;
            else out << static_cast<char>(c);
        }
    }
    return out.str();
}

std::string error(const char* message) {
    return std::string("{\"ok\":false,\"operation\":\"") + kOperation +
           "\",\"ready\":" + kReadyJson + ",\"experimental\":" + kExperimentalJson +
           ",\"posted\":false,\"effect_verified\":false,\"error\":\"" + message + "\"}";
}

const char* focus_id(bool present, const std::string& id) {
    return present ? id.c_str() : "-";
}

void write_focus(std::ostream& out, bool present, const std::string& id) {
    if (!present) out << "null";
    else out << '"' << json_escape(id) << '"';
}

void write_candidate(std::ostream& out, const ContinuousFocus& focus) {
    out << "{\"id\":\"" << json_escape(focus.id) << "\",\"name\":\""
        << json_escape(focus.name) << "\",\"palette_matches\":"
        << (focus.palette_matches ? "true" : "false");
#if IRON_PROGRESSION_VERSION >= 3
    out << ",\"daily_cost_raw\":";
    if (focus.daily_cost_known) out << focus.daily_cost_raw;
    else out << "null";
    out << ",\"daily_cost_scale\":100000,\"available\":";
    if (focus.available_known) out << (focus.available ? "true" : "false");
    else out << "null";
    out << ",\"enabled\":";
    if (focus.enabled_known) out << (focus.enabled ? "true" : "false");
    else out << "null";
    out << ",\"can_execute\":";
    if (focus.can_execute_known) out << (focus.can_execute ? "true" : "false");
    else out << "null";
#endif
    out << '}';
}

void write_snapshot(std::ostream& out, std::string_view tag, const ProgressionSnapshot& state) {
    out << "{\"country\":\"" << tag << "\",\"country_index\":" << state.country
        << ",\"played\":" << (state.country == state.played ? "true" : "false")
        << ",\"date_raw\":" << state.date_raw << ",\"paused\":" << (state.paused ? "true" : "false")
        << ",\"regular_focus_id\":";
    write_focus(out, state.has_regular_focus, state.regular_focus_id);
    out << ",\"continuous_focus_id\":";
    write_focus(out, state.has_continuous_focus, state.continuous_focus_id);
    out << ",\"political_power_raw\":" << state.political_power_raw
        << ",\"political_power_scale\":100000,\"continuous_focus_database_complete\":"
        << (state.continuous_focus_database_complete ? "true" : "false")
        << ",\"continuous_focus_count\":" << state.continuous_focuses.size()
        << ",\"continuous_focuses\":[";
    for (std::size_t i = 0; i < state.continuous_focuses.size(); ++i) {
        if (i) out << ',';
        const auto& focus = state.continuous_focuses[i];
        write_candidate(out, focus);
    }
    out << "]}";
}

bool snapshot_matches(const ProgressionSnapshot& state) {
    return state.country > 0 && state.country == state.played && state.date_raw > 0 &&
           state.continuous_focus_database_complete;
}

std::string receipt(std::string_view action, std::string_view tag,
                    const ProgressionSnapshot& before, const ContinuousFocus* target,
                    const ProgressionCommandResult& result, bool post) {
    const bool ok = result.constructed_verified && result.can_execute &&
                    (!post || (result.posted && result.queue_accepted));
    std::ostringstream out;
    out << "{\"ok\":" << (ok ? "true" : "false")
        << ",\"operation\":\"" << kOperation << "\",\"action\":\"" << action
        << "\",\"country\":\"" << tag << "\",\"ready\":" << kReadyJson
        << ",\"experimental\":" << kExperimentalJson
        << ",\"constructed_verified\":" << (result.constructed_verified ? "true" : "false")
        << ",\"can_execute\":" << (result.can_execute ? "true" : "false")
        << ",\"posted\":" << (result.posted ? "true" : "false")
        << ",\"queue_accepted\":" << (result.queue_accepted ? "true" : "false")
        << ",\"effect_verified\":false,\"readback_required\":true"
        << ",\"cost_raw\":null,\"cost_status\":\"unknown\",\"before\":";
    write_snapshot(out, tag, before);
    out << ",\"target\":";
    if (!target) out << "null";
    else write_candidate(out, *target);
    if (!result.constructed_verified) out << ",\"error\":\"native constructor or field verification failed\"";
    else if (!result.can_execute) out << ",\"error\":\"engine CanExecute rejected the command\"";
    else if (post && !result.queue_accepted) out << ",\"error\":\"normal command queue rejected the command\"";
    out << '}';
    return out.str();
}

}  // namespace

std::string progression_command(const ProgressionApi& api, std::string_view payload) {
    const auto args = split(payload);
    if (args.empty()) return error("expected status, inspect TAG, set_build/post DATE TAG EXPECTED_NF EXPECTED_CF EXPECTED_PP TARGET_CF_ID or drop_build/post DATE TAG EXPECTED_NF EXPECTED_CF EXPECTED_PP");
    if (args[0] == "status" && args.size() == 1) {
#if IRON_PROGRESSION_VERSION >= 3
#if IRON_PROGRESSION_VERSION == 4
        return std::string("{\"ok\":true,\"operation\":\"") + kOperation +
            "\",\"status\":\"continuous_focus_commands\",\"ready\":true,\"experimental\":false,\"abi_ready\":true,\"live_validated\":true,"
            "\"normal_command_queue\":true,\"continuous_focus_set\":true,\"continuous_focus_drop\":true,"
            "\"daily_cost_field\":\"native_object_plus_0x358\",\"daily_cost_scale\":100000,"
            "\"daily_cost_semantics\":\"native_definition_base_daily_fee\","
            "\"available_enable_native_evaluation\":true,\"per_focus_can_execute\":true,"
            "\"effect_verified\":false}";
#else
        return std::string("{\"ok\":true,\"operation\":\"") + kOperation +
            "\",\"status\":\"continuous_focus_commands\",\"ready\":false,\"experimental\":true,\"abi_ready\":true,\"live_validated\":false,"
            "\"normal_command_queue\":true,\"continuous_focus_set\":true,\"continuous_focus_drop\":true,"
            "\"daily_cost_field\":\"native_object_plus_0x358\",\"daily_cost_scale\":100000,"
            "\"available_enable_native_evaluation\":true,\"per_focus_can_execute\":true,"
            "\"effect_verified\":false}";
#endif
#else
        return std::string("{\"ok\":true,\"operation\":\"") + kOperation +
            "\",\"status\":\"continuous_focus_commands\",\"ready\":false,\"experimental\":true,\"abi_ready\":true,\"live_validated\":false,"
            "\"normal_command_queue\":true,\"continuous_focus_set\":true,\"continuous_focus_drop\":true,\"continuous_focus_cost_known\":false,\"effect_verified\":false}";
#endif
    }
    if (args[0] == "inspect") {
        if (args.size() != 2 || !country_tag(args[1])) return error("inspect requires one three-letter country tag");
        ProgressionSnapshot state;
        if (!api.read || !api.read(api.context, args[1], state) || !snapshot_matches(state))
            return error("complete current-country continuous focus snapshot unavailable");
#if IRON_PROGRESSION_VERSION >= 3
        if (api.diagnose && !api.diagnose(api.context, state))
            return error("native continuous-focus diagnostics could not be evaluated");
#endif
        std::ostringstream out;
        out << "{\"ok\":true,\"operation\":\"progression_snapshot\",\"ready\":" << kReadyJson
            << ",\"experimental\":" << kExperimentalJson << ",\"country\":\""
            << args[1] << "\",\"state\":";
        write_snapshot(out, args[1], state);
#if IRON_PROGRESSION_VERSION >= 3
        out << ",\"continuous_focus_daily_cost_scale\":100000,"
            "\"continuous_focus_daily_cost_status\":\"native_raw_per_focus\","
            "\"set_clears_regular_focus\":true,\"effect_verified\":false}";
#else
        out << ",\"continuous_focus_cost_raw\":null,\"continuous_focus_cost_status\":\"unknown\","
            "\"set_clears_regular_focus\":true,\"effect_verified\":false}";
#endif
        return out.str();
    }

    const bool set = args[0] == "set_build" || args[0] == "set_post";
    const bool drop = args[0] == "drop_build" || args[0] == "drop_post";
    const bool post = args[0] == "set_post" || args[0] == "drop_post";
    if ((!set && !drop) || args.size() != (set ? 7u : 6u)) return error("invalid continuous focus payload shape");
    if (!country_tag(args[2])) return error("country tag must be three uppercase letters");
    int expected_date{};
    std::int64_t expected_pp{};
    if (!number(args[1], expected_date) || expected_date <= 0 ||
        !engine_id(args[3], true) || !engine_id(args[4], true) ||
        !number(args[5], expected_pp) ||
        (set && !engine_id(args[6]))) return error("invalid date, identity guard, PP baseline or target ID");

    ProgressionSnapshot before;
    if (!api.read || !api.read(api.context, args[2], before) || !snapshot_matches(before))
        return error("complete current-country continuous focus snapshot unavailable");
    if (!before.paused) return error("continuous focus commands require a paused game");
    if (before.date_raw != expected_date) return error("date changed since progression snapshot");
    if (std::string_view(focus_id(before.has_regular_focus, before.regular_focus_id)) != args[3])
        return error("regular national focus changed since progression snapshot");
    if (std::string_view(focus_id(before.has_continuous_focus, before.continuous_focus_id)) != args[4])
        return error("continuous focus changed since progression snapshot");
    if (before.political_power_raw != expected_pp) return error("political power changed since progression snapshot");
    if (set && before.has_continuous_focus && before.continuous_focus_id == args[6])
        return error("target continuous focus is already active");
    if (drop && !before.has_continuous_focus) return error("no continuous focus is active");

    ContinuousFocus target;
    const ContinuousFocus* target_ptr = nullptr;
    if (set) {
        if (!api.lookup_focus || !api.lookup_focus(api.context, before, args[6], target) ||
            !target.pointer || target.id != args[6]) return error("target continuous focus is absent from the native database");
        target_ptr = &target;
    }
    ProgressionCommandResult result;
    if (!api.command || !api.command(api.context, before, target_ptr,
                                     set ? ContinuousFocusAction::set : ContinuousFocusAction::drop,
                                     post, result)) return error("native continuous focus command construction failed");
    return receipt(set ? (post ? "set_post" : "set_build") : (post ? "drop_post" : "drop_build"),
                   args[2], before, target_ptr, result, post);
}

}  // namespace iron

