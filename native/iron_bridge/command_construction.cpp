#include "command_construction.hpp"

#include <charconv>
#include <climits>
#include <sstream>

#ifdef IRON_CONSTRUCTION_V2
#define IRON_CONSTRUCTION_OPERATION "native_construction_v2"
#define IRON_CONSTRUCTION_READY "true"
#define IRON_CONSTRUCTION_EXPERIMENTAL "false"
#define IRON_CONSTRUCTION_LIVE_VALIDATED "true"
#else
#define IRON_CONSTRUCTION_OPERATION "native_construction_exp_v1"
#define IRON_CONSTRUCTION_READY "false"
#define IRON_CONSTRUCTION_EXPERIMENTAL "true"
#define IRON_CONSTRUCTION_LIVE_VALIDATED "false"
#endif

namespace iron {
namespace {

std::string error(const char* message) {
    return std::string("{\"ok\":false,\"ready\":") + IRON_CONSTRUCTION_READY + ",\"error\":\"" +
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
bool number(std::string_view text, T& value, int base = 10) {
    if (base == 16 && text.starts_with("0x")) text.remove_prefix(2);
    if (text.empty()) return false;
    const auto parsed = std::from_chars(text.data(), text.data() + text.size(), value, base);
    return parsed.ec == std::errc{} && parsed.ptr == text.data() + text.size();
}

bool country_tag(std::string_view tag) {
    if (tag.size() != 3) return false;
    for (const char c : tag) if (c < 'A' || c > 'Z') return false;
    return true;
}

const char* kind_name(GeneralLineKind kind) {
    switch (kind) {
        case GeneralLineKind::building: return "building_construction";
        case GeneralLineKind::ship_refit: return "ship_refit";
        case GeneralLineKind::railway: return "railway_construction";
    }
    return "unknown";
}

void write_line(std::ostream& out, const ConstructionLine& line) {
    out << "{\"handle\":\"0x" << std::hex << line.handle << std::dec
        << "\",\"id\":" << (line.handle >> 32)
        << ",\"type\":" << static_cast<std::uint32_t>(line.handle)
        << ",\"kind\":\"" << kind_name(line.kind) << "\",\"priority\":" << line.priority
        << ",\"amount_raw\":";
    if (line.amount_known) out << line.amount_raw;
    else out << "null";
    out << '}';
}

void write_snapshot(std::ostream& out, std::string_view tag, const ConstructionSnapshot& snapshot) {
    out << "{\"country\":\"" << tag << "\",\"country_index\":" << snapshot.country
        << ",\"played\":" << (snapshot.country == snapshot.played ? "true" : "false")
        << ",\"date_raw\":" << snapshot.date_raw
        << ",\"paused\":" << (snapshot.paused ? "true" : "false")
        << ",\"lines\":[";
    for (std::size_t i = 0; i < snapshot.lines.size(); ++i) {
        if (i) out << ',';
        write_line(out, snapshot.lines[i]);
    }
    out << "]}";
}

const ConstructionLine* find_line(const ConstructionSnapshot& snapshot, std::uint64_t handle) {
    const ConstructionLine* found = nullptr;
    for (const auto& line : snapshot.lines) {
        if (line.handle != handle) continue;
        if (found) return nullptr;
        found = &line;
    }
    return found;
}

}  // namespace

std::string construction_command(const ConstructionApi& api, std::string_view payload) {
    const auto args = split(payload);
    if (args.empty()) return error("expected status, list, construction_priority_build/post or construction_remove_build/post");
    if (args[0] == "status" && args.size() == 1) {
        return "{\"ok\":true,\"operation\":\"" IRON_CONSTRUCTION_OPERATION "\",\"ready\":" IRON_CONSTRUCTION_READY
               ",\"experimental\":" IRON_CONSTRUCTION_EXPERIMENTAL ",\"abi_ready\":true,\"live_validated\":"
               IRON_CONSTRUCTION_LIVE_VALIDATED
               ",\"normal_command_queue\":true,\"queue_read\":true,\"construction_priority\":true,\"construction_remove\":true,\"construction_enqueue\":false,\"effect_verified\":false}";
    }

    const bool list = args[0] == "list";
    const bool priority = args[0] == "construction_priority_build" || args[0] == "construction_priority_post";
    const bool remove = args[0] == "construction_remove_build" || args[0] == "construction_remove_post";
    const bool post = args[0] == "construction_priority_post" || args[0] == "construction_remove_post";
    if ((!list && !priority && !remove) || args.size() != (list ? 2 : 6)) return error("invalid construction payload");
    if (!country_tag(args[1])) return error("country tag must be three uppercase letters");

    ConstructionSnapshot snapshot;
    if (!api.read || !api.read(api.context, args[1], snapshot)) return error("complete owned construction queue unavailable");
    if (snapshot.country != snapshot.played) return error("requires the current played country");
    if (list) {
        std::ostringstream out;
        out << "{\"ok\":true,\"ready\":" << IRON_CONSTRUCTION_READY
            << ",\"kind\":\"construction_snapshot\",\"snapshot\":";
        write_snapshot(out, args[1], snapshot);
        out << '}';
        return out.str();
    }

    int date_raw{}, expected{}, value{};
    std::uint64_t handle{};
    if (!number(args[2], date_raw) || !number(args[3], handle, 16) ||
        !number(args[4], expected) || !number(args[5], value)) {
        return error("invalid date, full typed line handle or integer");
    }
    if (!snapshot.paused) return error("requires a paused game");
    if (snapshot.date_raw != date_raw) return error("date changed since snapshot");
    if (snapshot.lines.size() > static_cast<std::size_t>(INT_MAX)) return error("construction queue count exceeds command range");

    const auto* target = find_line(snapshot, handle);
    if (!target) return error("line is not uniquely owned by the current played country");
    if (priority && target->priority != expected) return error("line priority changed since snapshot");
    if (remove) {
        if (target->kind != GeneralLineKind::building || !target->amount_known) return error("only building construction lines support removal");
        if (expected <= 0 || target->amount_raw != expected) return error("building amount changed since snapshot");
        if (value <= 0 || value > expected) return error("remove amount must be positive and no greater than the queued amount");
    }
    if (priority && (value < 0 || value >= static_cast<int>(snapshot.lines.size()))) {
        return error("priority outside the current general construction queue");
    }

    ConstructionCommandResult result;
    const auto action = priority ? ConstructionAction::reorder : ConstructionAction::remove;
    if (!api.command || !api.command(api.context, *target, action, value, post, result)) {
        return error("native command construction or field verification failed");
    }

    std::ostringstream out;
    const bool ok = result.constructed_verified && result.can_execute &&
                    (!post || (result.posted && result.queue_accepted));
    out << "{\"ok\":" << (ok ? "true" : "false")
        << ",\"ready\":" << IRON_CONSTRUCTION_READY
        << ",\"constructed_verified\":" << (result.constructed_verified ? "true" : "false")
        << ",\"can_execute\":" << (result.can_execute ? "true" : "false")
        << ",\"posted\":" << (result.posted ? "true" : "false")
        << ",\"queue_accepted\":" << (result.queue_accepted ? "true" : "false")
        << ",\"effect_verified\":false,\"readback_required\":true,\"before\":";
    write_snapshot(out, args[1], snapshot);
    out << ",\"target\":";
    write_line(out, *target);
    out << ",\"value\":" << value
        << ",\"value_field\":\"" << (priority ? "absolute_queue_priority" : "construction_amount_to_remove") << "\"}";
    return out.str();
}

}  // namespace iron
