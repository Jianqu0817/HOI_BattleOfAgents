#include "command_army_organization_readback_v2.hpp"

#include <sstream>

namespace iron {
namespace {

bool country_tag(std::string_view tag) {
    if (tag.size() != 3) return false;
    for (const char c : tag) if (c < 'A' || c > 'Z') return false;
    return true;
}

std::vector<std::string_view> split(std::string_view input) {
    std::vector<std::string_view> result;
    while (!input.empty()) {
        const auto first = input.find_first_not_of(" \t\r\n");
        if (first == input.npos) break;
        input.remove_prefix(first);
        const auto end = input.find_first_of(" \t\r\n");
        result.push_back(input.substr(0, end));
        if (end == input.npos) break;
        input.remove_prefix(end);
    }
    return result;
}

void json_string(std::ostream& out, std::string_view value) {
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
                } else out << static_cast<char>(ch);
        }
    }
    out << '"';
}

void handle_json(std::ostream& out, std::uint64_t handle) {
    if (!handle) out << "null";
    else out << '"' << "0x" << std::hex << handle << std::dec << '"';
}

void snapshot_json(std::ostream& out, std::string_view tag, const ArmyReadbackSnapshotV2& snapshot) {
    out << "{\"country\":";
    json_string(out, tag);
    out << ",\"country_index\":" << snapshot.country
        << ",\"played\":" << (snapshot.country == snapshot.played ? "true" : "false")
        << ",\"date_raw\":" << snapshot.date_raw
        << ",\"paused\":" << (snapshot.paused ? "true" : "false")
        << ",\"units\":[";
    for (std::size_t i = 0; i < snapshot.units.size(); ++i) {
        if (i) out << ',';
        const auto& unit = snapshot.units[i];
        out << "{\"unit_id\":" << static_cast<std::uint32_t>(unit.handle >> 32)
            << ",\"unit_handle\":";
        handle_json(out, unit.handle);
        out << ",\"army_handle\":";
        handle_json(out, unit.army_handle);
        out << ",\"theatre_handle\":";
        handle_json(out, unit.theatre_handle);
        out << '}';
    }
    out << "],\"armies\":[";
    for (std::size_t i = 0; i < snapshot.armies.size(); ++i) {
        if (i) out << ',';
        const auto& army = snapshot.armies[i];
        out << "{\"army_handle\":";
        handle_json(out, army.handle);
        out << ",\"theatre_handle\":";
        handle_json(out, army.theatre_handle);
        out << ",\"member_count\":" << army.member_handles.size() << ",\"member_handles\":[";
        for (std::size_t j = 0; j < army.member_handles.size(); ++j) {
            if (j) out << ',';
            handle_json(out, army.member_handles[j]);
        }
        out << "]}";
    }
    out << "],\"theatres\":[";
    for (std::size_t i = 0; i < snapshot.theatres.size(); ++i) {
        if (i) out << ',';
        out << "{\"theatre_handle\":";
        handle_json(out, snapshot.theatres[i].handle);
        out << '}';
    }
    out << "]}";
}

std::string error(std::string_view message) {
    std::ostringstream out;
    out << "{\"ok\":false,\"operation\":\"native_army_organization_exp_v2\",\"ready\":false,\"experimental\":true,\"readback_only\":true,\"error\":";
    json_string(out, message);
    out << ",\"posted\":false,\"effect_verified\":false}";
    return out.str();
}

}  // namespace

std::string army_organization_readback_v2_command(const ArmyReadbackApiV2& api, std::string_view payload) {
    const auto args = split(payload);
    if (args.size() == 1 && args[0] == "status") {
        return "{\"ok\":true,\"operation\":\"native_army_organization_exp_v2\",\"ready\":false,\"experimental\":true,\"readback_only\":true,\"post_enabled\":false,\"own_unit_handles\":true,\"army_member_subobject_layout\":\"CArmy+0xb8\",\"member_subobject_vtable_rva\":\"0x29d6fe8\",\"member_backlink\":\"member+0x8==parent_COrdersGroup\",\"effect_verified\":false}";
    }
    if (args.size() != 2 || args[0] != "list") return error("readback-only v2 accepts status or list TAG; mutation is disabled");
    if (!country_tag(args[1])) return error("country tag must be three uppercase letters");

    ArmyReadbackSnapshotV2 snapshot;
    std::string read_error;
    if (!api.read || !api.read(api.context, args[1], snapshot, read_error))
        return error(read_error.empty() ? "complete own army readback unavailable" : read_error);
    if (snapshot.country != snapshot.played) return error("snapshot is not for the current played country");

    std::ostringstream out;
    out << "{\"ok\":true,\"operation\":\"native_army_organization_snapshot_exp_v2\",\"ready\":false,\"experimental\":true,\"readback_only\":true,\"snapshot\":";
    snapshot_json(out, args[1], snapshot);
    out << ",\"member_representation\":\"CArmy+0xb8 subobject\",\"member_vtable_rva\":\"0x29d6fe8\",\"backlink_verified\":true,\"group_array_complete_for_owned_divisions\":true,\"empty_army_discovery\":false,\"native_handles\":true,\"saved_ids_used_as_handles\":false}";
    return out.str();
}

}  // namespace iron
