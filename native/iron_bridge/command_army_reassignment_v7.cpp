#include "command_army_reassignment_v7.hpp"

#include <algorithm>
#include <charconv>
#include <sstream>
#include <unordered_map>
#include <unordered_set>

namespace iron {
namespace {

constexpr std::string_view kOperation = "native_army_reassignment_v7";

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

bool same_theatres(const ArmyOrganizationSnapshot& left, const ArmyOrganizationSnapshot& right) {
    if (left.theatres.size() != right.theatres.size()) return false;
    for (std::size_t i = 0; i < left.theatres.size(); ++i)
        if (left.theatres[i].handle != right.theatres[i].handle) return false;
    return true;
}

bool effect_matches_reassignment(const ArmyOrganizationSnapshot& before,
                                 const ArmyOrganizationSnapshot& after,
                                 const ArmyOrganizationArmy& target,
                                 const std::vector<const ArmyOrganizationUnit*>& selected,
                                 const std::unordered_map<std::uint64_t, std::uint64_t>& expected_parents) {
    if (after.country != before.country || after.played != before.played ||
        after.date_raw != before.date_raw || after.units.size() != before.units.size() ||
        !same_theatres(before, after)) return false;

    std::unordered_map<std::uint64_t, std::vector<std::uint64_t>> expected_members;
    std::unordered_map<std::uint64_t, std::uint64_t> expected_theatres;
    for (const auto& army : before.armies) {
        expected_members.emplace(army.handle, army.member_handles);
        expected_theatres.emplace(army.handle, army.theatre_handle);
    }
    if (!expected_members.contains(target.handle)) return false;
    std::unordered_set<std::uint64_t> selected_handles;
    for (const auto* unit : selected) {
        if (!unit || !selected_handles.insert(unit->handle).second) return false;
        const auto parent = expected_parents.find(unit->handle);
        if (parent == expected_parents.end()) return false;
        if (parent->second) {
            auto source = expected_members.find(parent->second);
            if (source == expected_members.end()) return false;
            auto& old_members = source->second;
            const auto member = std::find(old_members.begin(), old_members.end(), unit->handle);
            if (member == old_members.end()) return false;
            old_members.erase(member);
        }
        expected_members[target.handle].push_back(unit->handle);
    }

    std::size_t nonempty_expected{};
    for (auto& [handle, members] : expected_members) {
        std::sort(members.begin(), members.end());
        if (!members.empty()) ++nonempty_expected;
        const auto found = std::find_if(after.armies.begin(), after.armies.end(), [&](const auto& row) {
            return row.handle == handle;
        });
        if (members.empty()) {
            if (found != after.armies.end()) return false;
        } else if (found == after.armies.end() || found->theatre_handle != expected_theatres.at(handle) ||
                   found->member_handles != members) return false;
    }
    if (after.armies.size() != nonempty_expected) return false;
    for (const auto& army : after.armies)
        if (!expected_members.contains(army.handle)) return false;

    for (const auto& old_unit : before.units) {
        const auto current = std::find_if(after.units.begin(), after.units.end(), [&](const auto& row) {
            return row.handle == old_unit.handle;
        });
        if (current == after.units.end() || current->theatre_handle != old_unit.theatre_handle) return false;
        if (selected_handles.contains(old_unit.handle)) {
            if (current->army_handle != target.handle) return false;
        } else if (current->army_handle != old_unit.army_handle) return false;
    }
    return true;
}

bool effect_matches_delete(const ArmyOrganizationSnapshot& before,
                           const ArmyOrganizationSnapshot& after,
                           const ArmyOrganizationArmy& target) {
    if (after.country != before.country || after.played != before.played ||
        after.date_raw != before.date_raw || after.units.size() != before.units.size() ||
        !same_theatres(before, after) || after.armies.size() + 1 != before.armies.size()) return false;
    for (const auto& army : before.armies) {
        const auto found = std::find_if(after.armies.begin(), after.armies.end(), [&](const auto& row) {
            return row.handle == army.handle;
        });
        if (army.handle == target.handle) {
            if (found != after.armies.end()) return false;
        } else if (found == after.armies.end() || found->theatre_handle != army.theatre_handle ||
                   found->member_handles != army.member_handles) return false;
    }
    std::unordered_set<std::uint64_t> deleted_members(target.member_handles.begin(), target.member_handles.end());
    for (const auto& old_unit : before.units) {
        const auto current = std::find_if(after.units.begin(), after.units.end(), [&](const auto& row) {
            return row.handle == old_unit.handle;
        });
        if (current == after.units.end() || current->theatre_handle != old_unit.theatre_handle) return false;
        if (deleted_members.contains(old_unit.handle)) {
            if (old_unit.army_handle != target.handle || current->army_handle != 0) return false;
        } else if (current->army_handle != old_unit.army_handle) return false;
    }
    return true;
}

}  // namespace

std::string army_reassignment_v7_command(const ArmyOrganizationExpApi& api,
                                         std::string_view payload, bool roster_only) {
    const auto args = split(payload);
    if (args.empty()) return error("expected status, list, build_reassign_members, post_reassign_members, build_delete_army or post_delete_army");
    if (args[0] == "status" && args.size() == 1) {
        if (roster_only) {
            return "{\"ok\":true,\"operation\":\"native_army_reassignment_v7\",\"ready\":true,"
                   "\"abi_ready\":true,\"normal_command_queue\":false,\"experimental\":false,"
                   "\"read_only\":true,\"own_membership_readback\":true,\"reassign_existing_army_members\":false}";
        }
        return "{\"ok\":true,\"operation\":\"native_army_reassignment_v7\",\"ready\":true,\"abi_ready\":true,\"abi_confirmed\":true,\"live_validated\":true,\"normal_command_queue\":true,\"experimental\":false,\"own_membership_readback\":true,\"reassign_existing_army_members\":true,\"delete_army\":false,\"delete_effect_unverified_for_nonempty_groups\":true,\"empty_army_discovery\":false,\"create_army_from_unassigned_divisions\":false,\"army_group_membership\":false,\"commander_assignment\":false}";
    }

    const bool list = args[0] == "list";
    if (roster_only && !list) return error("this game build exposes only the own army roster");
    const bool reassign = args[0] == "build_reassign_members" || args[0] == "post_reassign_members";
    const bool deletion = args[0] == "build_delete_army" || args[0] == "post_delete_army";
    const bool post = args[0] == "post_reassign_members" || args[0] == "post_delete_army";
    if (deletion) return error("v7 enables only validated COrderAssign membership; delete lifecycle remains unvalidated");
    if ((!list && !reassign && !deletion) || args.size() < (list ? 2u : 7u))
        return error("invalid army-organization payload");
    const auto tag_index = list ? 1u : 2u;
    if (!country_tag(args[tag_index])) return error("country tag must be three uppercase letters");

    ArmyOrganizationSnapshot before;
    if (!api.read || !api.read(api.context, args[tag_index], before))
        return error("complete own army-organization snapshot unavailable");
    if (before.country != before.played) return error("requires the current played country");
    if (list) {
        if (args.size() != 2) return error("list accepts only a country tag");
        std::ostringstream out;
        if (roster_only) {
            out << "{\"ok\":true,\"operation\":\"native_army_organization_snapshot\",\"ready\":true,"
                   "\"abi_ready\":true,\"normal_command_queue\":false,\"experimental\":false,\"read_only\":true,\"snapshot\":";
        } else {
            out << "{\"ok\":true,\"operation\":\"native_army_organization_snapshot\",\"ready\":true,\"abi_ready\":true,\"abi_confirmed\":true,\"live_validated\":true,\"normal_command_queue\":true,\"experimental\":false,\"snapshot\":";
        }
        snapshot_json(out, args[tag_index], before);
        out << ",\"membership_source\":\"native_CArmy+0xc0_and_COrdersGroup+0x50\",\"native_handles\":true,\"saved_ids_used_as_handles\":false}";
        return out.str();
    }

    int date_raw{}, expected_unit_count{}, expected_army_count{}, target_member_count{};
    std::uint64_t target_handle{};
    if (!number(args[1], date_raw) || !number(args[3], expected_unit_count) ||
        !number(args[4], expected_army_count) || !number(args[5], target_handle, 16) ||
        !number(args[6], target_member_count)) return error("invalid date, counts or native army handle");
    if (!target_handle || expected_unit_count < 0 || expected_army_count < 0 ||
        target_member_count < 1 || target_member_count > expected_unit_count ||
        static_cast<std::size_t>(expected_unit_count) != before.units.size() ||
        static_cast<std::size_t>(expected_army_count) != before.armies.size())
        return error("own unit/army inventory or target member count changed since list");
    if (!before.paused || before.date_raw != date_raw) return error("expected paused date changed or unavailable");

    const auto target = std::find_if(before.armies.begin(), before.armies.end(), [&](const auto& army) {
        return army.handle == target_handle;
    });
    if (target == before.armies.end()) return error("target army handle is not in the current own snapshot");
    if (target->member_handles.size() != static_cast<std::size_t>(target_member_count))
        return error("target army membership changed since list");

    std::size_t target_list_end = 7u + static_cast<std::size_t>(target_member_count);
    if (args.size() < target_list_end) return error("truncated expected target member list");
    std::vector<std::uint64_t> expected_target_members;
    expected_target_members.reserve(static_cast<std::size_t>(target_member_count));
    for (int i = 0; i < target_member_count; ++i) {
        std::uint64_t member{};
        if (!number(args[7u + static_cast<std::size_t>(i)], member, 16) || !member)
            return error("invalid expected target member handle");
        expected_target_members.push_back(member);
    }
    std::sort(expected_target_members.begin(), expected_target_members.end());
    if (std::adjacent_find(expected_target_members.begin(), expected_target_members.end()) != expected_target_members.end() ||
        expected_target_members != target->member_handles)
        return error("expected target member list does not match the current native group");

    ArmyOrganizationExpActionResult result;
    bool effect_verified{};
    bool have_after{};
    std::string readback_error;
    ArmyOrganizationSnapshot after;

    if (reassign) {
        const std::size_t selected_count_index = target_list_end;
        int selected_count{};
        if (args.size() <= selected_count_index || !number(args[selected_count_index], selected_count) ||
            selected_count < 1 || selected_count > expected_unit_count ||
            args.size() != selected_count_index + 1u + static_cast<std::size_t>(selected_count) * 3u)
            return error("invalid selected member count or wire length");

        std::vector<const ArmyOrganizationUnit*> selected;
        selected.reserve(static_cast<std::size_t>(selected_count));
        std::unordered_map<std::uint64_t, std::uint64_t> expected_parents;
        std::unordered_set<std::uint64_t> seen;
        for (int i = 0; i < selected_count; ++i) {
            const auto index = selected_count_index + 1u + static_cast<std::size_t>(i) * 3u;
            int unit_id{};
            std::uint64_t unit_handle{}, expected_parent{};
            if (!number(args[index], unit_id) || unit_id <= 0 ||
                !number(args[index + 1], unit_handle, 16) || !unit_handle ||
                !number(args[index + 2], expected_parent, 16))
                return error("invalid selected division identity or expected parent");
            if (static_cast<std::uint32_t>(unit_handle >> 32) != static_cast<std::uint32_t>(unit_id) ||
                !seen.insert(unit_handle).second) return error("division id/handle mismatch or duplicate division");
            const auto unit = std::find_if(before.units.begin(), before.units.end(), [&](const auto& row) {
                return row.handle == unit_handle;
            });
            if (unit == before.units.end() || unit->handle != unit_handle)
                return error("division handle is not owned by the current played country");
            if (unit->army_handle != expected_parent)
                return error("division current parent changed since list");
            if (expected_parent == target->handle)
                return error("selected division already belongs to the target army");
            if (unit->theatre_handle != target->theatre_handle)
                return error("selected division and target army are not in the same theatre");
            if (expected_parent && std::none_of(before.armies.begin(), before.armies.end(), [&](const auto& army) {
                    return army.handle == expected_parent &&
                        std::find(army.member_handles.begin(), army.member_handles.end(), unit_handle) != army.member_handles.end();
                })) return error("expected source army does not contain the selected division");
            selected.push_back(&*unit);
            expected_parents.emplace(unit_handle, expected_parent);
        }

        if (!api.reassign_members ||
            !api.reassign_members(api.context, before, *target, selected, post, result))
            return error(result.error.empty() ? "normal COrderAssignCommand reassignment failed" : result.error.c_str());
        if (post && result.queue_accepted) {
            have_after = api.read(api.context, args[tag_index], after);
            if (!have_after) readback_error = "post accepted; complete immediate membership readback unavailable";
            else effect_verified = effect_matches_reassignment(before, after, *target, selected, expected_parents);
        }
    } else {
        if (args.size() != target_list_end) return error("delete accepts only the expected complete target member list");
        if (!api.delete_army || !api.delete_army(api.context, before, *target, post, result))
            return error(result.error.empty() ? "normal CDeleteOrderGroupCommand failed" : result.error.c_str());
        if (post && result.queue_accepted) {
            have_after = api.read(api.context, args[tag_index], after);
            if (!have_after) readback_error = "post accepted; complete own snapshot unavailable after deletion";
            else effect_verified = effect_matches_delete(before, after, *target);
            if (!effect_verified && readback_error.empty())
                readback_error = "delete Post accepted, but expected detach-and-unassign effect was not verified";
        }
    }

    const bool command_ok = result.constructed_verified && result.can_execute &&
        (!post || (result.posted && result.queue_accepted));
    std::ostringstream out;
    out << "{\"ok\":" << (command_ok ? "true" : "false")
        << ",\"operation\":\"" << kOperation
        << "\",\"ready\":true,\"abi_ready\":true,\"abi_confirmed\":true,\"live_validated\":true,\"normal_command_queue\":true,\"experimental\":false"
        << ",\"kind\":\"" << (reassign ? "reassign_existing_army_members" : "delete_order_group") << "\""
        << ",\"constructed_verified\":" << (result.constructed_verified ? "true" : "false")
        << ",\"can_execute\":" << (result.can_execute ? "true" : "false")
        << ",\"posted\":" << (result.posted ? "true" : "false")
        << ",\"queue_accepted\":" << (result.queue_accepted ? "true" : "false")
        << ",\"effect_verified\":" << (effect_verified ? "true" : "false")
        << ",\"readback_required\":" << (post ? "true" : "false")
        << ",\"target_army_handle\":";
    handle_json(out, target->handle);
    out << ",\"target_member_count\":" << target->member_handles.size()
        << ",\"before\":";
    snapshot_json(out, args[tag_index], before);
    if (have_after) {
        out << ",\"after\":";
        snapshot_json(out, args[tag_index], after);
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
