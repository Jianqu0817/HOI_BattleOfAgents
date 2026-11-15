#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>

#include <algorithm>
#include <array>
#include <cstring>
#include <unordered_map>
#include <unordered_set>
#include <vector>

#include "army_organization_native_reader.hpp"

namespace iron {
namespace {

constexpr std::uintptr_t kGameState = 0x33dd6b0;
constexpr std::uintptr_t kIdler = 0x33ddb10;
constexpr std::uintptr_t kArmyVtable = 0x29d6d98;
constexpr std::uintptr_t kArmyMemberVtable = 0x29d6fe8;
constexpr std::uintptr_t kOrderGroupVtable = 0x29cedc0;
constexpr std::uintptr_t kTheatreVtable = 0x29f22b8;
constexpr std::uintptr_t kCountryVtable = 0x2864730;
constexpr std::uintptr_t kIdlerVtable = 0x29e58d8;
constexpr std::uint32_t kOrderGroupHandleType = 53;
constexpr std::uint32_t kTheatreHandleType = 67;
constexpr std::uintptr_t kArmyMemberSubobject = 0xb8;

template <class T>
bool read(std::uintptr_t address, T& value) {
    SIZE_T received{};
    return ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(address),
                             &value, sizeof(value), &received) && received == sizeof(value);
}

template <class T>
bool read_array(std::uintptr_t address, T* values, std::size_t count) {
    if (!count) return true;
    if (count > SIZE_MAX / sizeof(T)) return false;
    SIZE_T received{};
    const auto bytes = count * sizeof(T);
    return ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(address),
                             values, bytes, &received) && received == bytes;
}

bool native_tag(std::uintptr_t base, std::string_view tag, int& index,
                std::array<unsigned char, 16>& tag_ref) {
    if (tag.size() != 3) return false;
    for (const char c : tag) if (c < 'A' || c > 'Z') return false;
    struct NativeString { char text[16]{}; std::uint64_t size{}, capacity{15}; } name;
    std::memcpy(name.text, tag.data(), tag.size());
    name.size = tag.size();
    tag_ref.fill(0);
    using ParseTag = void* (__fastcall*)(void*, const NativeString*);
    const auto parsed = reinterpret_cast<ParseTag>(base + 0x1168ae0)(tag_ref.data(), &name);
    std::memcpy(&index, tag_ref.data(), sizeof(index));
    return parsed == tag_ref.data() && index > 0;
}

bool current_country(std::uintptr_t base, std::string_view tag, int& country_index,
                     std::uintptr_t& country, std::string& error) {
    alignas(8) std::array<unsigned char, 16> tag_ref{};
    if (!native_tag(base, tag, country_index, tag_ref)) {
        error = "country_tag_parse_failed";
        return false;
    }
    std::uintptr_t state{}, table{}, vtable{};
    int count{}, played{}, owner_index{};
    if (!read(base + kGameState, state) || !state || !read(state + 0x310, table) || !table ||
        !read(state + 0x31c, count) || count < 0 || country_index >= count ||
        !read(state + 0x520, played) || played != country_index ||
        !read(table + static_cast<std::uintptr_t>(country_index) * sizeof(void*), country) || !country ||
        !read(country, vtable) || vtable != base + kCountryVtable ||
        !read(country + 8, owner_index) || owner_index != country_index) {
        error = "played_country_table_or_identity_mismatch";
        return false;
    }
    using CountryOf = void* (__fastcall*)(const void*);
    const auto resolved_country = reinterpret_cast<CountryOf>(base + 0xc07690)(tag_ref.data());
    if (resolved_country != reinterpret_cast<void*>(country)) {
        error = "native_country_lookup_mismatch";
        return false;
    }
    return true;
}

}  // namespace

bool read_native_army_snapshot(std::uintptr_t base, std::string_view tag,
                               NativeArmySnapshot& out, std::string& error) {
    int country_index{};
    std::uintptr_t country{};
    if (!current_country(base, tag, country_index, country, error)) return false;

    std::uintptr_t state{}, idler{}, idler_vtable{}, army_data{};
    int played{}, date_raw{}, country_capacity{}, army_count{};
    unsigned char paused{};
    if (!read(base + kGameState, state) || !state || !read(state + 0x520, played) ||
        !read(state + 0x468, date_raw) || !read(base + kIdler, idler) || !idler ||
        !read(idler, idler_vtable) || idler_vtable != base + kIdlerVtable ||
        !read(idler + 0x6c1, paused) || paused > 1 ||
        !read(country + 0x290, army_data) || !read(country + 0x298, country_capacity) ||
        !read(country + 0x29c, army_count) || army_count < 0 || army_count > 200000 ||
        country_capacity < army_count || (army_count && !army_data)) {
        error = "own_division_array_or_paused_control_unavailable";
        return false;
    }

    out = {};
    out.country = country_index;
    out.played = played;
    out.date_raw = date_raw;
    out.paused = paused == 1;

    std::vector<std::uintptr_t> army_pointers(static_cast<std::size_t>(army_count));
    if (!read_array(army_data, army_pointers.data(), army_pointers.size())) {
        error = "own_division_pointer_array_read_failed";
        return false;
    }

    using ResolveHandle = void* (__fastcall*)(const std::uint64_t*);
    using TheatreOf = void* (__fastcall*)(void*);
    const auto resolve = reinterpret_cast<ResolveHandle>(base + 0x2284870);
    const auto theatre_of = reinterpret_cast<TheatreOf>(base + 0xc4f0e0);
    std::unordered_set<std::uintptr_t> unique_units;
    std::unordered_map<std::uintptr_t, std::size_t> unit_index_by_pointer;
    std::unordered_map<std::uintptr_t, std::size_t> army_index_by_pointer;
    std::unordered_map<std::uintptr_t, std::size_t> theatre_index_by_pointer;
    out.units.reserve(army_pointers.size());

    for (const auto army : army_pointers) {
        std::uintptr_t unit_vtable{}, group{};
        std::uint64_t unit_handle{};
        if (!army || !unique_units.insert(army).second || !read(army, unit_vtable) ||
            unit_vtable != base + kArmyVtable || !read(army + 0x18, unit_handle) ||
            static_cast<std::uint32_t>(unit_handle >> 32) == 0 ||
            resolve(&unit_handle) != reinterpret_cast<void*>(army + 0x10) || !read(army + 0xc0, group)) {
            error = "own_CArmy_base_or_native_handle_mismatch";
            return false;
        }

        const auto theatre = reinterpret_cast<std::uintptr_t>(theatre_of(reinterpret_cast<void*>(army)));
        std::uintptr_t theatre_vtable{};
        std::uint64_t theatre_handle{};
        if (!theatre || !read(theatre, theatre_vtable) || theatre_vtable != base + kTheatreVtable ||
            !read(theatre + 8, theatre_handle) || static_cast<std::uint32_t>(theatre_handle) != kTheatreHandleType ||
            resolve(&theatre_handle) != reinterpret_cast<void*>(theatre)) {
            error = "CArmy_theatre_getter_or_typed_handle_mismatch";
            return false;
        }

        NativeArmyUnit unit_row;
        unit_row.pointer = army;
        unit_row.handle = unit_handle;
        unit_row.theatre_handle = theatre_handle;
        if (group) {
            std::uintptr_t group_vtable{}, group_theatre{};
            std::uint64_t group_handle{};
            unsigned char army_group_marker{};
            if (!read(group, group_vtable) || group_vtable != base + kOrderGroupVtable ||
                !read(group + 8, group_handle) || static_cast<std::uint32_t>(group_handle) != kOrderGroupHandleType ||
                resolve(&group_handle) != reinterpret_cast<void*>(group)) {
                error = "CArmy_parent_COrdersGroup_handle_mismatch";
                return false;
            }
            if (!read(group + 0x39, army_group_marker) || army_group_marker != 0) {
                error = "CArmy_parent_is_not_a_normal_army_group";
                return false;
            }
            if (!read(group + 0x40, group_theatre) || group_theatre != theatre) {
                error = "army_theatre_and_parent_group_theatre_mismatch";
                return false;
            }
            unit_row.army_handle = group_handle;
            auto [it, inserted] = army_index_by_pointer.emplace(group, out.armies.size());
            if (inserted) {
                NativeArmyGroup army_row;
                army_row.pointer = group;
                army_row.handle = group_handle;
                army_row.theatre_handle = theatre_handle;
                out.armies.push_back(std::move(army_row));
            } else if (out.armies[it->second].handle != group_handle) {
                error = "COrdersGroup_identity_changed_during_snapshot";
                return false;
            }
        }

        auto [theatre_it, theatre_inserted] = theatre_index_by_pointer.emplace(theatre, out.theatres.size());
        if (theatre_inserted) out.theatres.push_back({theatre, theatre_handle});
        else if (out.theatres[theatre_it->second].handle != theatre_handle) {
            error = "CTheatre_identity_changed_during_snapshot";
            return false;
        }
        unit_index_by_pointer.emplace(army, out.units.size());
        out.units.push_back(unit_row);
    }

    for (const auto& [group_pointer, group_index] : army_index_by_pointer) {
        std::uintptr_t member_data{}, allocator{};
        int capacity{}, count{};
        if (!read(group_pointer + 0x50, member_data) || !read(group_pointer + 0x58, capacity) ||
            !read(group_pointer + 0x5c, count) || !read(group_pointer + 0x60, allocator) ||
            count < 0 || count > army_count || capacity < count || (count && !member_data) || !allocator) {
            error = "COrdersGroup_member_array_header_invalid";
            return false;
        }
        std::vector<std::uintptr_t> member_subobjects(static_cast<std::size_t>(count));
        if (!read_array(member_data, member_subobjects.data(), member_subobjects.size())) {
            error = "COrdersGroup_member_array_read_failed";
            return false;
        }

        std::unordered_set<std::uintptr_t> unique_member_bases;
        auto& group_row = out.armies[group_index];
        for (const auto member_subobject : member_subobjects) {
            std::uintptr_t member_vtable{}, backlink{};
            if (!member_subobject || !read(member_subobject, member_vtable) || member_vtable != base + kArmyMemberVtable) {
                error = "member_subobject_vtable_mismatch";
                return false;
            }
            if (member_subobject < kArmyMemberSubobject) {
                error = "member_subobject_base_underflow";
                return false;
            }
            const auto member_base = member_subobject - kArmyMemberSubobject;
            const auto unit_found = unit_index_by_pointer.find(member_base);
            if (unit_found == unit_index_by_pointer.end()) {
                error = "foreign_member_subobject_not_in_current_own_division_array";
                return false;
            }
            if (member_base + kArmyMemberSubobject != member_subobject ||
                !read(member_subobject + 8, backlink) || backlink != group_pointer) {
                error = "member_subobject_parent_backlink_mismatch";
                return false;
            }
            if (!unique_member_bases.insert(member_base).second) {
                error = "duplicate_member_subobject";
                return false;
            }
            const auto& unit = out.units[unit_found->second];
            if (unit.army_handle != group_row.handle) {
                error = "member_subobject_and_CArmy_base_parent_mismatch";
                return false;
            }
            group_row.member_handles.push_back(unit.handle);
        }
        for (const auto& unit : out.units) {
            if (unit.army_handle == group_row.handle && !unique_member_bases.contains(unit.pointer)) {
                error = "CArmy_parent_missing_from_COrdersGroup_member_array";
                return false;
            }
        }
        std::sort(group_row.member_handles.begin(), group_row.member_handles.end());
    }

    std::sort(out.units.begin(), out.units.end(), [](const auto& a, const auto& b) { return a.handle < b.handle; });
    std::sort(out.armies.begin(), out.armies.end(), [](const auto& a, const auto& b) { return a.handle < b.handle; });
    std::sort(out.theatres.begin(), out.theatres.end(), [](const auto& a, const auto& b) { return a.handle < b.handle; });
    return true;
}

}  // namespace iron
