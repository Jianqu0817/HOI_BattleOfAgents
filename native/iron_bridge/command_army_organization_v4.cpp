#include "command_army_organization_v4.hpp"

#include <algorithm>
#include <charconv>
#include <sstream>
#include <unordered_set>

namespace iron {
namespace {

constexpr std::string_view kOperation = "native_army_organization_v4";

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

template <class T>
bool number(std::string_view text, T& value, int base = 10) {
    if (base == 16 && text.size() > 2 && text.substr(0, 2) == "0x") text.remove_prefix(2);
    if (text.empty()) return false;
    const auto parsed = std::from_chars(text.data(), text.data() + text.size(), value, base);
    return parsed.ec == std::errc{} && parsed.ptr == text.data() + text.size();
}

bool country_tag(std::string_view tag) {
    if (tag.size() != 3) return false;
    for (const char c : tag) if (c < 'A' || c > 'Z') return false;
    return true;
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

void snapshot_json(std::ostream& out, std::string_view tag, const ArmyOrganizationSnapshot& snapshot) {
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

std::string error(const char* message) {
    std::ostringstream out;
    out << "{\"ok\":false,\"operation\":\"" << kOperation
        << "\",\"ready\":true,\"abi_ready\":true,\"abi_confirmed\":true,\"live_validated\":true,\"normal_command_queue\":true,\"experimental\":false,\"error\":";
    json_string(out, message);
    out << ",\"posted\":false,\"effect_verified\":false}";
    return out.str();
}

bool effect_matches(const ArmyOrganizationSnapshot& before, const ArmyOrganizationSnapshot& after,
                    const std::vector<const ArmyOrganizationUnit*>& selected,
                    std::uint64_t theatre_handle, std::uint64_t& new_army_handle) {
    if (after.country != before.country || after.played != before.played ||
        after.date_raw != before.date_raw || after.units.size() != before.units.size() ||
        after.armies.size() != before.armies.size() + 1) return false;

    std::unordered_set<std::uint64_t> selected_handles;
    for (const auto* unit : selected) selected_handles.insert(unit->handle);
    const ArmyOrganizationArmy* found{};
    for (const auto& candidate : after.armies) {
        const bool existed = std::any_of(before.armies.begin(), before.armies.end(), [&](const auto& old) {
            return old.handle == candidate.handle;
        });
        if (existed) continue;
        if (found) return false;
        found = &candidate;
    }
    if (!found || found->theatre_handle != theatre_handle || found->member_handles.size() != selected_handles.size()) return false;
    for (const auto member : found->member_handles) if (!selected_handles.contains(member)) return false;

    for (const auto& old : before.armies) {
        const auto current = std::find_if(after.armies.begin(), after.armies.end(), [&](const auto& row) {
            return row.handle == old.handle;
        });
        if (current == after.armies.end() || current->member_handles != old.member_handles) return false;
    }
    for (const auto& old : before.units) {
        const auto current = std::find_if(after.units.begin(), after.units.end(), [&](const auto& row) {
            return row.handle == old.handle;
        });
        if (current == after.units.end()) return false;
        if (selected_handles.contains(old.handle)) {
            if (current->army_handle != found->handle) return false;
        } else if (current->army_handle != old.army_handle) return false;
    }
    new_army_handle = found->handle;
    return true;
}

}  // namespace

std::string army_organization_v4_command(const ArmyOrganizationApi& api, std::string_view payload) {
    const auto args = split(payload);
    if (args.empty()) return error("expected status, list, build_create_army or post_create_army");
    if (args[0] == "status" && args.size() == 1) {
        return "{\"ok\":true,\"operation\":\"native_army_organization_v4\",\"ready\":true,\"abi_ready\":true,\"abi_confirmed\":true,\"live_validated\":true,\"normal_command_queue\":true,\"experimental\":false,\"own_membership_readback\":true,\"army_inventory_scope\":\"nonempty_own_armies_with_divisions\",\"empty_army_discovery\":false,\"create_army_from_unassigned_divisions\":true,\"reassign_existing_army_members\":false,\"army_group_membership\":false,\"delete_army\":false,\"commander_assignment\":false,\"effect_verified\":false}";
    }

    const bool list = args[0] == "list";
    const bool build = args[0] == "build_create_army";
    const bool post = args[0] == "post_create_army";
    if ((!list && !build && !post) || args.size() < (list ? 2u : 8u)) return error("invalid army-organization payload");
    const auto tag_index = list ? 1u : 2u;
    if (!country_tag(args[tag_index])) return error("country tag must be three uppercase letters");

    ArmyOrganizationSnapshot before;
    if (!api.read || !api.read(api.context, args[tag_index], before)) return error("complete own army-organization snapshot unavailable");
    if (before.country != before.played) return error("requires the current played country");
    if (list) {
        if (args.size() != 2) return error("list accepts only a country tag");
        std::ostringstream out;
        out << "{\"ok\":true,\"operation\":\"native_army_organization_snapshot\",\"ready\":true,\"abi_ready\":true,\"abi_confirmed\":true,\"live_validated\":true,\"normal_command_queue\":true,\"experimental\":false,\"snapshot\":";
        snapshot_json(out, args[tag_index], before);
        out << ",\"membership_source\":\"native_CArmy+0xc0_and_COrdersGroup+0x50\",\"native_handles\":true,\"saved_ids_used_as_handles\":false}";
        return out.str();
    }

    int date_raw{}, expected_unit_count{}, expected_army_count{}, member_count{};
    std::uint64_t theatre_handle{};
    if (!number(args[1], date_raw) || !number(args[3], theatre_handle, 16) ||
        !number(args[4], expected_unit_count) || !number(args[5], expected_army_count) ||
        !number(args[6], member_count)) return error("invalid date, theatre handle or expected counts");
    if (args.size() != 7u + static_cast<std::size_t>(member_count) * 2u || member_count < 1 ||
        member_count > static_cast<int>(before.units.size())) return error("invalid selected member count");
    if (!before.paused || before.date_raw != date_raw) return error("expected paused date changed or unavailable");
    if (static_cast<int>(before.units.size()) != expected_unit_count ||
        static_cast<int>(before.armies.size()) != expected_army_count) return error("own unit or army inventory changed since list");

    const auto theatre = std::find_if(before.theatres.begin(), before.theatres.end(), [&](const auto& item) {
        return item.handle == theatre_handle;
    });
    if (theatre == before.theatres.end()) return error("theatre handle is not in the current own snapshot");

    std::vector<const ArmyOrganizationUnit*> selected;
    selected.reserve(static_cast<std::size_t>(member_count));
    std::unordered_set<std::uint64_t> seen_ids;
    for (int i = 0; i < member_count; ++i) {
        int unit_id{};
        std::uint64_t unit_handle{};
        if (!number(args[7 + static_cast<std::size_t>(i) * 2], unit_id) || unit_id <= 0 ||
            !number(args[8 + static_cast<std::size_t>(i) * 2], unit_handle, 16) || !unit_handle)
            return error("invalid selected division identity");
        if (static_cast<std::uint32_t>(unit_handle >> 32) != static_cast<std::uint32_t>(unit_id))
            return error("division id does not match its native handle");
        if (!seen_ids.insert(unit_handle).second) return error("duplicate division");
        const auto unit = std::find_if(before.units.begin(), before.units.end(), [&](const auto& row) {
            return row.handle == unit_handle && static_cast<std::uint32_t>(row.handle >> 32) == static_cast<std::uint32_t>(unit_id);
        });
        if (unit == before.units.end()) return error("division handle is not owned by the current played country");
        if (unit->theatre_handle != theatre_handle) return error("selected divisions are not in the expected theatre");
        if (unit->army_handle) return error("create_army currently accepts unassigned divisions only");
        selected.push_back(&*unit);
    }

    ArmyOrganizationCreateResult result;
    if (!api.create_army || !api.create_army(api.context, before, selected, *theatre, post, result))
        return error(result.error.empty() ? "normal create-army constructor failed verification" : result.error.c_str());
    const bool command_ok = result.constructed_verified && result.can_execute &&
        (!post || (result.posted && result.queue_accepted));
    std::uint64_t created_army_handle{};
    bool effect_verified{};
    std::string readback_error;
    ArmyOrganizationSnapshot after;
    bool have_after{};
    if (post && result.queue_accepted) {
        have_after = api.read(api.context, args[tag_index], after);
        if (!have_after) readback_error = "post accepted; complete immediate membership readback unavailable";
        else effect_verified = effect_matches(before, after, selected, theatre_handle, created_army_handle);
    }

    std::ostringstream out;
    out << "{\"ok\":" << (command_ok ? "true" : "false")
        << ",\"operation\":\"native_army_organization_v4\",\"ready\":true,\"abi_ready\":true,\"abi_confirmed\":true,\"live_validated\":true,\"normal_command_queue\":true,\"experimental\":false"
        << ",\"kind\":\"create_army_from_unassigned_divisions\",\"constructed_verified\":" << (result.constructed_verified ? "true" : "false")
        << ",\"can_execute\":" << (result.can_execute ? "true" : "false")
        << ",\"posted\":" << (result.posted ? "true" : "false")
        << ",\"queue_accepted\":" << (result.queue_accepted ? "true" : "false")
        << ",\"effect_verified\":" << (effect_verified ? "true" : "false")
        << ",\"readback_required\":" << (post ? "true" : "false")
        << ",\"theatre_handle\":";
    handle_json(out, theatre_handle);
    out << ",\"member_count\":" << selected.size() << ",\"member_handles\":[";
    for (std::size_t i = 0; i < selected.size(); ++i) {
        if (i) out << ',';
        handle_json(out, selected[i]->handle);
    }
    out << "],\"before\":";
    snapshot_json(out, args[tag_index], before);
    if (have_after) {
        out << ",\"after\":";
        snapshot_json(out, args[tag_index], after);
    }
    if (effect_verified) {
        out << ",\"created_army_handle\":";
        handle_json(out, created_army_handle);
    }
    if (!result.error.empty()) {
        out << ",\"command_error\":";
        json_string(out, result.error);
    }
    if (!readback_error.empty()) {
        out << ",\"readback_error\":";
        json_string(out, readback_error);
    }
    out << '}';
    return out.str();
}

}  // namespace iron
