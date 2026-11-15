#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include "army_hierarchy_native_reader.hpp"
#include <algorithm>
#include <sstream>
#include <unordered_map>
#include <unordered_set>

namespace iron {
namespace {
using A = std::uintptr_t;
template<class T> bool take(A address, T& value) {
    SIZE_T n{};
    return address && ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(address),
        &value, sizeof(value), &n) && n == sizeof(value);
}
bool vector_at(A owner, A offset, std::vector<A>& out) {
    A data{}; int capacity{}, count{};
    if (!take(owner + offset, data) || !take(owner + offset + 8, capacity) ||
        !take(owner + offset + 12, count) || count < 0 || count > 10000 ||
        capacity < count || capacity > 100000 || (count && !data)) return false;
    out.resize(static_cast<std::size_t>(count));
    SIZE_T n{};
    if (count && (!ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(data), out.data(),
        out.size() * sizeof(A), &n) || n != out.size() * sizeof(A))) return false;
    std::unordered_set<A> unique;
    return std::all_of(out.begin(), out.end(), [&](A item) { return item && unique.insert(item).second; });
}
void handles(std::ostream& out, const std::vector<std::uint64_t>& values) {
    out << '[';
    for (std::size_t i = 0; i < values.size(); ++i) {
        if (i) out << ',';
        out << "\"0x" << std::hex << values[i] << std::dec << '"';
    }
    out << ']';
}
}

bool read_native_army_hierarchy(A image, std::string_view tag, NativeArmyHierarchy& out,
                               std::string& error) {
    out = {};
    if (!read_native_army_snapshot(image, tag, out.membership, error)) return false;
    const auto fail = [&](const char* message) { error = message; return false; };
    A state{}, table{}, country{};
    if (!take(image + 0x33dd6b0, state) || !take(state + 0x310, table) ||
        !take(table + static_cast<A>(out.membership.country) * 8, country))
        return fail("own_country_pointer_unavailable");
    std::vector<A> theatres;
    if (!vector_at(country, 0x168, theatres)) return fail("country_registered_theatres_invalid");
    using Resolve = void* (__fastcall*)(const std::uint64_t*);
    const auto resolve = reinterpret_cast<Resolve>(image + 0x2284870);
    std::unordered_map<A, std::size_t> group_index;
    std::unordered_map<A, A> parents;
    std::unordered_map<A, std::vector<A>> children;
    std::unordered_map<A, const NativeArmyUnit*> units;
    for (const auto& unit : out.membership.units) units.emplace(unit.pointer, &unit);
    std::unordered_set<std::uint64_t> theatre_handles;
    std::unordered_set<std::uint64_t> group_handles;
    for (const A theatre : theatres) {
        A vtable{}; std::uint64_t handle{}; int owner{};
        if (!take(theatre, vtable) || vtable != image + 0x29f22b8 ||
            !take(theatre + 8, handle) || static_cast<std::uint32_t>(handle) != 67 ||
            !(handle >> 32) || !theatre_handles.insert(handle).second ||
            resolve(&handle) != reinterpret_cast<void*>(theatre) ||
            !take(theatre + 0x48, owner) || owner != out.membership.country)
            return fail("registered_theatre_identity_or_owner_mismatch");
        std::vector<A> ordinary, army_groups, all;
        if (!vector_at(theatre, 0x80, ordinary) || !vector_at(theatre, 0x98, army_groups) ||
            !vector_at(theatre, 0xb0, all)) return fail("theatre_registered_group_arrays_invalid");
        std::unordered_set<A> normal_set(ordinary.begin(), ordinary.end()),
            super_set(army_groups.begin(), army_groups.end()), all_set(all.begin(), all.end());
        if (ordinary.size() + army_groups.size() != all.size())
            return fail("theatre_all_group_union_count_mismatch");
        for (const A value : ordinary)
            if (!all_set.contains(value) || super_set.contains(value)) return fail("theatre_group_union_mismatch");
        for (const A value : army_groups)
            if (!all_set.contains(value)) return fail("theatre_group_union_mismatch");
        NativeHierarchyTheatre theatre_row{handle, {}};
        for (const A group : all) {
            NativeHierarchyGroup row{};
            row.pointer = group; row.theatre_handle = handle;
            A group_theatre{}, parent{}; unsigned char kind{}; int group_owner{};
            if (!take(group, vtable) || !take(group + 8, row.handle) ||
                static_cast<std::uint32_t>(row.handle) != 53 || !(row.handle >> 32) ||
                !group_handles.insert(row.handle).second ||
                resolve(&row.handle) != reinterpret_cast<void*>(group) ||
                !take(group + 0x39, kind) || kind > 1 ||
                vtable != image + (kind ? 0x29cee58 : 0x29cedc0) ||
                normal_set.contains(group) != (kind == 0) || super_set.contains(group) != (kind == 1) ||
                !take(group + 0x40, group_theatre) || group_theatre != theatre ||
                !take(group + 0x3c, group_owner) || group_owner != out.membership.country ||
                !take(group + 0x1b8, parent)) return fail("registered_group_identity_kind_or_owner_mismatch");
            row.army_group = kind != 0;
            parents.emplace(group, parent);
            std::vector<A> members;
            if (!vector_at(group, 0x50, members)) return fail("registered_group_member_array_invalid");
            for (const A subobject : members) {
                if (subobject < 0xb8) return fail("invalid_member_subobject");
                const auto found = units.find(subobject - 0xb8);
                A backlink{}, member_vtable{};
                if (found == units.end() || found->second->army_handle != row.handle ||
                    !take(subobject, member_vtable) || member_vtable != image + 0x29d6fe8 ||
                    !take(subobject + 8, backlink) || backlink != group)
                    return fail("registered_group_member_not_exact_own_unit");
                row.member_handles.push_back(found->second->handle);
            }
            if (kind && !members.empty()) return fail("army_group_has_direct_division_members");
            if (kind && !vector_at(group, 0x230, children[group])) return fail("army_group_children_invalid");
            group_index.emplace(group, out.groups.size());
            theatre_row.registered_group_handles.push_back(row.handle);
            std::sort(row.member_handles.begin(), row.member_handles.end());
            out.groups.push_back(std::move(row));
        }
        std::sort(theatre_row.registered_group_handles.begin(), theatre_row.registered_group_handles.end());
        out.theatres.push_back(std::move(theatre_row));
    }
    for (const auto& [pointer, index] : group_index) {
        auto& row = out.groups[index];
        const A parent = parents.at(pointer);
        if (parent) {
            const auto found = group_index.find(parent);
            if (found == group_index.end() || !out.groups[found->second].army_group ||
                out.groups[found->second].theatre_handle != row.theatre_handle)
                return fail("registered_group_parent_not_same_theatre_army_group");
            row.parent_handle = out.groups[found->second].handle;
            const auto& child_list = children.at(parent);
            if (std::count(child_list.begin(), child_list.end(), pointer) != 1)
                return fail("parent_child_backlink_mismatch");
        }
        if (row.army_group) {
            for (const A child : children.at(pointer)) {
                const auto found = group_index.find(child);
                if (found == group_index.end() || parents.at(child) != pointer)
                    return fail("child_not_registered_or_parent_mismatch");
                row.child_handles.push_back(out.groups[found->second].handle);
            }
            std::sort(row.child_handles.begin(), row.child_handles.end());
        }
        std::unordered_set<A> ancestry;
        A current = pointer;
        while (current) {
            if (!ancestry.insert(current).second) return fail("registered_group_parent_cycle");
            const auto next = parents.find(current);
            if (next == parents.end()) return fail("registered_group_parent_not_registered");
            current = next->second;
        }
    }
    for (const auto& army : out.membership.armies) {
        const auto found = group_index.find(army.pointer);
        if (found == group_index.end() || out.groups[found->second].member_handles != army.member_handles)
            return fail("division_derived_group_missing_from_registered_inventory");
    }
    for (const auto& theatre : out.membership.theatres)
        if (!theatre_handles.contains(theatre.handle)) return fail("division_theatre_not_registered");
    std::sort(out.theatres.begin(), out.theatres.end(), [](const auto& a, const auto& b) { return a.handle < b.handle; });
    std::sort(out.groups.begin(), out.groups.end(), [](const auto& a, const auto& b) { return a.handle < b.handle; });
    return true;
}

std::string native_army_hierarchy_json(const NativeArmyHierarchy& state, std::string_view tag) {
    std::ostringstream out;
    out << "{\"ok\":true,\"kind\":\"own_registered_army_hierarchy\",\"country\":\"" << tag
        << "\",\"country_index\":" << state.membership.country << ",\"date_raw\":" << state.membership.date_raw
        << ",\"paused\":" << (state.membership.paused ? "true" : "false")
        << ",\"inventory_source\":\"country+168_theatre+80_98_b0_registered_union\""
        << ",\"complete_for_country_registered_groups\":true,\"empty_groups_included\":true"
        << ",\"unit_count\":" << state.membership.units.size() << ",\"theatres\":[";
    for (std::size_t i = 0; i < state.theatres.size(); ++i) {
        if (i) out << ',';
        out << "{\"theatre_handle\":\"0x" << std::hex << state.theatres[i].handle << std::dec
            << "\",\"registered_group_handles\":";
        handles(out, state.theatres[i].registered_group_handles); out << '}';
    }
    out << "],\"groups\":[";
    for (std::size_t i = 0; i < state.groups.size(); ++i) {
        if (i) out << ',';
        const auto& g = state.groups[i];
        out << "{\"army_handle\":\"0x" << std::hex << g.handle << "\",\"theatre_handle\":\"0x" << g.theatre_handle
            << "\",\"parent_army_group_handle\":";
        if (g.parent_handle) out << "\"0x" << g.parent_handle << '"'; else out << "null";
        out << std::dec << ",\"kind\":\"" << (g.army_group ? "army_group" : "army") << "\",\"member_handles\":";
        handles(out, g.member_handles); out << ",\"child_handles\":"; handles(out, g.child_handles); out << '}';
    }
    out << "]}";
    return out.str();
}
} // namespace iron
