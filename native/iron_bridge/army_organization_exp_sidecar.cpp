#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>

#include <algorithm>
#include <array>
#include <charconv>
#include <cstring>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>

#include "bridge_api.h"
#include "sidecar_pins.hpp"
#include "command_army_organization.hpp"

namespace {

constexpr std::uintptr_t kGameState = 0x33dd6b0;
constexpr std::uintptr_t kIdler = 0x33ddb10;
constexpr std::uintptr_t kArmyVtable = 0x29d6d98;
constexpr std::uintptr_t kOrderGroupVtable = 0x29cedc0;
constexpr std::uintptr_t kTheatreVtable = 0x29f22b8;
constexpr std::uintptr_t kCountryVtable = 0x2864730;
constexpr std::uintptr_t kIdlerVtable = 0x29e58d8;
constexpr std::uintptr_t kOrderGroupCommandVtable = 0x2a84560;
constexpr std::uint32_t kOrderGroupHandleType = 53;
constexpr std::uint32_t kTheatreHandleType = 67;

std::uintptr_t image{};

template <class T>
bool read(std::uintptr_t address, T& value) {
    SIZE_T received{};
    return ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(address),
                             &value, sizeof(value), &received) && received == sizeof(value);
}

template <class T>
bool read_array(std::uintptr_t address, T* values, std::size_t count) {
    if (!count) return true;
    SIZE_T received{};
    const auto bytes = count * sizeof(T);
    return ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(address), values,
                             bytes, &received) && received == bytes;
}

bool native_tag(std::string_view tag, int& index, std::array<unsigned char, 16>& native_tag_value) {
    if (tag.size() != 3) return false;
    for (const char c : tag) if (c < 'A' || c > 'Z') return false;
    struct NativeString { char text[16]{}; std::uint64_t size{}, capacity{15}; } name;
    std::memcpy(name.text, tag.data(), tag.size());
    name.size = tag.size();
    native_tag_value.fill(0);
    using ParseTag = void* (__fastcall*)(void*, const NativeString*);
    auto* parsed = reinterpret_cast<ParseTag>(image + 0x1168ae0)(native_tag_value.data(), &name);
    std::memcpy(&index, native_tag_value.data(), sizeof(index));
    return parsed == native_tag_value.data() && index > 0;
}

struct UnitSource {
    std::uintptr_t pointer{};
    std::uint64_t handle{};
    std::uintptr_t group{};
    std::uintptr_t theatre{};
};

bool read_tagged_country(std::uintptr_t base, std::string_view tag, int& index,
                         std::uintptr_t& country) {
    alignas(8) std::array<unsigned char, 16> native_tag_value{};
    if (!native_tag(tag, index, native_tag_value)) return false;
    std::uintptr_t state{}, table{}, vtable{};
    int count{}, played{}, owner_index{};
    if (!read(base + kGameState, state) || !state ||
        !read(state + 0x310, table) || !table || !read(state + 0x31c, count) ||
        index >= count || !read(state + 0x520, played) || played != index ||
        !read(table + static_cast<std::uintptr_t>(index) * sizeof(void*), country) || !country ||
        !read(country, vtable) || vtable != base + kCountryVtable ||
        !read(country + 8, owner_index) || owner_index != index) return false;
    using CountryOf = void* (__fastcall*)(const void*);
    const auto resolved_country = reinterpret_cast<CountryOf>(base + 0xc07690)(native_tag_value.data());
    return resolved_country == reinterpret_cast<void*>(country);
}

bool read_native_snapshot(std::uintptr_t base, std::string_view tag, iron::ArmyOrganizationSnapshot& out) {
    int country_index{};
    std::uintptr_t country{};
    if (!read_tagged_country(base, tag, country_index, country)) return false;

    std::uintptr_t state{}, idler{}, idler_vtable{}, army_data{};
    int played{}, date_raw{}, country_capacity{}, army_count{};
    unsigned char paused{};
    if (!read(base + kGameState, state) || !state ||
        !read(state + 0x520, played) || !read(state + 0x468, date_raw) ||
        !read(base + kIdler, idler) || !idler || !read(idler, idler_vtable) ||
        idler_vtable != base + kIdlerVtable || !read(idler + 0x6c1, paused) || paused > 1 ||
        !read(country + 0x290, army_data) || !read(country + 0x298, country_capacity) ||
        !read(country + 0x29c, army_count) || army_count < 0 || army_count > 200000 ||
        country_capacity < army_count || (army_count && !army_data)) return false;

    out = {};
    out.country = country_index;
    out.played = played;
    out.date_raw = date_raw;
    out.paused = paused == 1;

    std::vector<std::uintptr_t> army_pointers(static_cast<std::size_t>(army_count));
    if (!read_array(army_data, army_pointers.data(), army_pointers.size())) return false;

    std::unordered_set<std::uintptr_t> unique_units;
    std::unordered_map<std::uintptr_t, std::size_t> unit_index_by_pointer;
    std::unordered_map<std::uintptr_t, std::size_t> army_index_by_pointer;
    std::unordered_map<std::uintptr_t, std::size_t> theatre_index_by_pointer;
    using ResolveHandle = void* (__fastcall*)(const std::uint64_t*);
    using TheatreOf = void* (__fastcall*)(void*);
    const auto resolve = reinterpret_cast<ResolveHandle>(base + 0x2284870);
    const auto theatre_of = reinterpret_cast<TheatreOf>(base + 0xc4f0e0);

    out.units.reserve(army_pointers.size());
    for (const auto army : army_pointers) {
        std::uintptr_t vtable{}, group{};
        std::uint64_t handle{};
        if (!army || !unique_units.insert(army).second || !read(army, vtable) ||
            vtable != base + kArmyVtable || !read(army + 0x18, handle) ||
            static_cast<std::uint32_t>(handle >> 32) == 0 ||
            resolve(&handle) != reinterpret_cast<void*>(army + 0x10) || !read(army + 0xc0, group)) return false;

        const auto theatre = reinterpret_cast<std::uintptr_t>(theatre_of(reinterpret_cast<void*>(army)));
        std::uintptr_t theatre_vtable{};
        std::uint64_t theatre_handle{};
        if (!theatre || !read(theatre, theatre_vtable) || theatre_vtable != base + kTheatreVtable ||
            !read(theatre + 8, theatre_handle) || static_cast<std::uint32_t>(theatre_handle) != kTheatreHandleType ||
            resolve(&theatre_handle) != reinterpret_cast<void*>(theatre)) return false;

        iron::ArmyOrganizationUnit row;
        row.pointer = army;
        row.handle = handle;
        row.theatre_handle = theatre_handle;
        if (group) {
            std::uintptr_t group_vtable{}, group_theatre{};
            std::uint64_t group_handle{};
            unsigned char army_group_marker{};
            if (!read(group, group_vtable) || group_vtable != base + kOrderGroupVtable ||
                !read(group + 8, group_handle) || static_cast<std::uint32_t>(group_handle) != kOrderGroupHandleType ||
                resolve(&group_handle) != reinterpret_cast<void*>(group) ||
                !read(group + 0x39, army_group_marker) || army_group_marker != 0 ||
                !read(group + 0x40, group_theatre) || group_theatre != theatre) return false;
            row.army_handle = group_handle;
            auto [it, inserted] = army_index_by_pointer.emplace(group, out.armies.size());
            if (inserted) {
                iron::ArmyOrganizationArmy army_row;
                army_row.pointer = group;
                army_row.handle = group_handle;
                army_row.theatre_handle = theatre_handle;
                out.armies.push_back(std::move(army_row));
            } else if (out.armies[it->second].handle != group_handle) return false;
        }
        auto [theatre_it, theatre_inserted] = theatre_index_by_pointer.emplace(theatre, out.theatres.size());
        if (theatre_inserted) out.theatres.push_back({theatre, theatre_handle});
        else if (out.theatres[theatre_it->second].handle != theatre_handle) return false;
        unit_index_by_pointer.emplace(army, out.units.size());
        out.units.push_back(row);
    }

    for (const auto& [group_pointer, group_index] : army_index_by_pointer) {
        std::uintptr_t data{}, allocator{};
        int capacity{}, count{};
        if (!read(group_pointer + 0x50, data) || !read(group_pointer + 0x58, capacity) ||
            !read(group_pointer + 0x5c, count) || !read(group_pointer + 0x60, allocator) ||
            count < 0 || count > army_count || capacity < count || (count && !data) || !allocator) return false;
        std::vector<std::uintptr_t> members(static_cast<std::size_t>(count));
        if (!read_array(data, members.data(), members.size())) return false;
        std::unordered_set<std::uintptr_t> unique_members;
        auto& group_row = out.armies[group_index];
        for (const auto member : members) {
            const auto unit_found = unit_index_by_pointer.find(member);
            if (!member || unit_found == unit_index_by_pointer.end() || !unique_members.insert(member).second ||
                out.units[unit_found->second].army_handle != group_row.handle) return false;
            group_row.member_handles.push_back(out.units[unit_found->second].handle);
        }
        for (const auto& unit : out.units) {
            if (unit.army_handle == group_row.handle && !unique_members.contains(unit.pointer)) return false;
        }
        std::sort(group_row.member_handles.begin(), group_row.member_handles.end());
    }

    std::sort(out.units.begin(), out.units.end(), [](const auto& a, const auto& b) { return a.handle < b.handle; });
    std::sort(out.armies.begin(), out.armies.end(), [](const auto& a, const auto& b) { return a.handle < b.handle; });
    std::sort(out.theatres.begin(), out.theatres.end(), [](const auto& a, const auto& b) { return a.handle < b.handle; });
    return true;
}

bool native_read(void*, std::string_view tag, iron::ArmyOrganizationSnapshot& out) {
    return read_native_snapshot(image, tag, out);
}

bool native_create_army(void*, const iron::ArmyOrganizationSnapshot& snapshot,
                        const std::vector<const iron::ArmyOrganizationUnit*>& selected,
                        const iron::ArmyOrganizationTheatre& theatre, bool post,
                        iron::ArmyOrganizationCreateResult& out) {
    std::uintptr_t idler{}, idler_vtable{};
    unsigned char paused{};
    int current_date{};
    std::uintptr_t game_state{};
    if (!read(image + kGameState, game_state) || !game_state || !read(game_state + 0x468, current_date) ||
        !read(image + kIdler, idler) || !idler || !read(idler, idler_vtable) ||
        idler_vtable != image + kIdlerVtable || !read(idler + 0x6c1, paused) || paused != 1 ||
        current_date != snapshot.date_raw) {
        out.error = "paused date or idler changed before construction";
        return false;
    }
    if (selected.empty() || selected.size() > snapshot.units.size() || !theatre.pointer || !theatre.handle) {
        out.error = "invalid selected divisions or theatre";
        return false;
    }
    std::vector<void*> division_pointers;
    division_pointers.reserve(selected.size());
    for (const auto* unit : selected) {
        if (!unit || !unit->pointer || unit->army_handle || unit->theatre_handle != theatre.handle) {
            out.error = "create_army input is not a current unassigned division in the theatre";
            return false;
        }
        division_pointers.push_back(reinterpret_cast<void*>(unit->pointer));
    }

    struct PdxArray { void** data; int capacity; int count; void* allocator; } divisions{
        division_pointers.data(), static_cast<int>(division_pointers.size()),
        static_cast<int>(division_pointers.size()), nullptr};
    using Allocate = void* (__fastcall*)(std::size_t);
    using CreateArmyCtor = void* (__fastcall*)(void*, const PdxArray*, void*, void*);
    using CanExecute = bool (__fastcall*)(void*, void*);
    using DeleteCommand = void* (__fastcall*)(void*, unsigned);
    using GetQueue = void* (__fastcall*)(void*);
    using Post = bool (__fastcall*)(void*, void*, unsigned char);

    const auto command = reinterpret_cast<std::uintptr_t>(reinterpret_cast<Allocate>(image + 0x25a01dc)(0x60));
    if (!command) {
        out.error = "game allocator returned null";
        return false;
    }
    reinterpret_cast<CreateArmyCtor>(image + 0x18c8f70)(reinterpret_cast<void*>(command), &divisions,
        reinterpret_cast<void*>(theatre.pointer), nullptr);

    const auto destroy = reinterpret_cast<DeleteCommand>(image + 0x18cc730);
    std::uintptr_t vtable{}, command_divisions{}, command_allocator{};
    unsigned char command_flag{};
    int capacity{}, count{};
    std::uint64_t command_theatre{}, command_army_group{}, command_source_group{};
    out.constructed_verified = read(command, vtable) && vtable == image + kOrderGroupCommandVtable &&
        read(command + 0x28, command_flag) && command_flag == 0 &&
        read(command + 0x30, command_divisions) && read(command + 0x38, capacity) &&
        read(command + 0x3c, count) && count == static_cast<int>(selected.size()) && capacity >= count &&
        read(command + 0x40, command_allocator) && command_allocator &&
        command_divisions && read(command + 0x48, command_theatre) && command_theatre == theatre.handle &&
        read(command + 0x50, command_army_group) && command_army_group == 0 &&
        read(command + 0x58, command_source_group) && command_source_group == 0;
    for (std::size_t i = 0; out.constructed_verified && i < selected.size(); ++i) {
        std::uint64_t member{};
        out.constructed_verified = read(command_divisions + i * sizeof(member), member) && member == selected[i]->handle;
    }
    out.command_theatre_handle = command_theatre;
    out.command_member_count = count;
    if (!out.constructed_verified) {
        destroy(reinterpret_cast<void*>(command), 1);
        out.error = "COrderGroupCommand fields or selected native handles failed verification";
        return false;
    }

    struct NativeString {
        union { char small[16]; char* pointer; } storage{};
        std::uint64_t size{};
        std::uint64_t capacity{15};
        const char* data() const { return capacity > 15 ? storage.pointer : storage.small; }
    } reason;
    using Free = void* (__fastcall*)(void*, std::size_t);
    auto free_native_string = [&]() {
        std::uint64_t capacity_value{};
        if (!read(reinterpret_cast<std::uintptr_t>(&reason) + 16, capacity_value) || capacity_value <= 15) return;
        std::uint64_t allocation_size = capacity_value + 1;
        auto data = reinterpret_cast<std::uintptr_t>(reason.data());
        auto free_pointer = data;
        if (allocation_size >= 0x1000) {
            allocation_size += 0x27;
            if (!read(data - 8, free_pointer) || free_pointer > data || data - free_pointer - 8 > 0x1f) return;
        }
        reinterpret_cast<Free>(image + 0x25a0218)(reinterpret_cast<void*>(free_pointer), allocation_size);
    };

    out.can_execute = reinterpret_cast<CanExecute>(image + 0x18df050)(reinterpret_cast<void*>(command), &reason);
    if (!out.can_execute && reason.size) out.error.assign(reason.data(), static_cast<std::size_t>(std::min<std::uint64_t>(reason.size, 65536)));
    free_native_string();
    if (!out.can_execute) {
        destroy(reinterpret_cast<void*>(command), 1);
        if (out.error.empty()) out.error = "COrderGroupCommand::CanExecute rejected the normal create-army request";
        return true;
    }
    if (!post) {
        destroy(reinterpret_cast<void*>(command), 1);
        return true;
    }

    const auto queue = reinterpret_cast<GetQueue>(image + 0xb8e400)(reinterpret_cast<void*>(idler));
    if (!queue) {
        destroy(reinterpret_cast<void*>(command), 1);
        out.error = "normal command queue unavailable";
        return false;
    }
    out.posted = true;
    // Normal Post owns the command object after the call, including rejection.
    out.queue_accepted = reinterpret_cast<Post>(image + 0x22c4250)(queue, reinterpret_cast<void*>(command), 0);
    return true;
}

const char* __cdecl callback(std::uintptr_t base, const char* payload) {
    static thread_local std::string result;
    iron::ArmyOrganizationApi api{nullptr, native_read, native_create_army};
    result = base == image && payload ? iron::army_organization_command(api, payload)
                                     : "{\"ok\":false,\"ready\":false,\"error\":\"image mismatch or null payload\"}";
    return result.c_str();
}

DWORD WINAPI initialize(void*) {
    image = reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr));
    const auto bridge = GetModuleHandleW(L"iron_bridge.dll");
    const auto add = bridge ? reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(bridge, "IronRegisterOperation")) : nullptr;
    if (!add) return 11;
    const auto marker = reinterpret_cast<unsigned(*)()>(GetProcAddress(reinterpret_cast<HMODULE>(image), "IronBridgeTestHostMarker"));
    if (!(marker && marker() == 0x49524F4E)) {
        wchar_t path[32768]{};
        if (!GetModuleFileNameW(nullptr, path, 32768) ||
            iron::sidecar::hash_file(path) != "bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037") return 12;
        if (!iron::sidecar::pin(image, 0x18c8f70, "48895c241048894c24085556574883") ||
            !iron::sidecar::pin(image, 0x18df050, "48895c241048896c24185657415441564157") ||
            !iron::sidecar::pin(image, 0x18cc730, "48895c2408574883ec208bfa488bd9488b") ||
            !iron::sidecar::pin(image, 0x18e0810, "4d85c00f8406010000415641574883ec28") ||
            !iron::sidecar::pin(image, 0x11f6f0, "40534883ec208b159c43570333c04889") ||
            !iron::sidecar::pin(image, 0xc4f0e0, "488b81a0020000c3") ||
            !iron::sidecar::pin(image, 0xc50dc0, "48895c240848896c24104889742418574883ec20488b99c0000000") ||
            !iron::sidecar::pin(image, 0x2284870, "4883ec288b013d68120000") ||
            !iron::sidecar::pin(image, 0x25a01dc, "40534883ec20488bd9eb0f") ||
            !iron::sidecar::pin(image, 0x25a0218, "e943eec8ffcccccc498bd0e9c8") ||
            !iron::sidecar::pin(image, 0x22c4250, "48895c2408555657488dac2470ffffff4881ec9001000048") ||
            !iron::sidecar::pin(image, 0xb8e400, "488b8930050000488b0148") ||
            !iron::sidecar::pin(image, 0x1168ae0, "40534883ec50488bd9488d4c") ||
            !iron::sidecar::pin(image, 0xc07690, "48895c2410574883ec") ||
            !iron::sidecar::pin(image, 0x10f1480, "40534883ec30488bd9e8d2")) return 13;
    }
    return add("native_army_organization_exp_v1", callback);
}

}  // namespace

#ifndef IRON_ARMY_ORGANIZATION_TEST_HOST
BOOL WINAPI DllMain(HINSTANCE module, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(module);
        HANDLE thread = CreateThread(nullptr, 0, initialize, nullptr, 0, nullptr);
        if (!thread) return FALSE;
        CloseHandle(thread);
    }
    return TRUE;
}
#endif
