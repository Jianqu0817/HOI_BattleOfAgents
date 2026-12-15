#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>

#include <algorithm>
#include <string>
#include <vector>

#include "bridge_api.h"
#include "sidecar_pins.hpp"
#include "game_build.hpp"
#include "command_army_reassignment_v7.hpp"
#include "army_organization_native_reader.hpp"

namespace {

constexpr std::uintptr_t kGameState = 0x33dd6b0;
constexpr std::uintptr_t kIdler = 0x33ddb10;
constexpr std::uintptr_t kIdlerVtable = 0x29e58d8;
constexpr std::uintptr_t kOrderAssignCommandVtable = 0x2a84ce0;

std::uintptr_t image{};
bool roster_only{};

template <class T>
bool read(std::uintptr_t address, T& value) {
    SIZE_T received{};
    return ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(address),
                             &value, sizeof(value), &received) && received == sizeof(value);
}

bool native_read(void*, std::string_view tag, iron::ArmyOrganizationSnapshot& out) {
    iron::NativeArmySnapshot native;
    std::string error;
    if (!iron::read_native_army_snapshot(image, tag, native, error)) return false;
    out = {};
    out.country = native.country;
    out.played = native.played;
    out.date_raw = native.date_raw;
    out.paused = native.paused;
    out.units.reserve(native.units.size());
    for (const auto& unit : native.units)
        out.units.push_back({unit.pointer, unit.handle, unit.army_handle, unit.theatre_handle});
    out.armies.reserve(native.armies.size());
    for (const auto& army : native.armies)
        out.armies.push_back({army.pointer, army.handle, army.theatre_handle, army.member_handles});
    out.theatres.reserve(native.theatres.size());
    for (const auto& theatre : native.theatres)
        out.theatres.push_back({theatre.pointer, theatre.handle});
    return true;
}

bool paused_date_is_current(int expected_date) {
    std::uintptr_t game_state{}, idler{}, idler_vtable{};
    unsigned char paused{};
    int current_date{};
    return read(image + kGameState, game_state) && game_state &&
        read(game_state + 0x468, current_date) && current_date == expected_date &&
        read(image + kIdler, idler) && idler && read(idler, idler_vtable) &&
        idler_vtable == image + kIdlerVtable && read(idler + 0x6c1, paused) && paused == 1;
}

struct NativeString {
    union { char small[16]; char* pointer; } storage{};
    std::uint64_t size{};
    std::uint64_t capacity{15};
    const char* data() const { return capacity > 15 ? storage.pointer : storage.small; }
};

void release_native_string(const NativeString& reason) {
    std::uint64_t capacity_value{};
    if (!read(reinterpret_cast<std::uintptr_t>(&reason) + 24, capacity_value) || capacity_value <= 15) return;
    std::uint64_t allocation_size = capacity_value + 1;
    auto data = reinterpret_cast<std::uintptr_t>(reason.data());
    auto free_pointer = data;
    if (allocation_size >= 0x1000) {
        allocation_size += 0x27;
        if (!read(data - 8, free_pointer) || free_pointer > data || data - free_pointer - 8 > 0x1f) return;
    }
    using Free = void* (__fastcall*)(void*, std::size_t);
    reinterpret_cast<Free>(image + 0x25a0218)(reinterpret_cast<void*>(free_pointer), allocation_size);
}

void set_reason(iron::ArmyOrganizationExpActionResult& out, const NativeString& reason,
                const char* fallback) {
    if (reason.size) {
        out.error.assign(reason.data(), static_cast<std::size_t>(std::min<std::uint64_t>(reason.size, 65536)));
    } else if (out.error.empty()) {
        out.error = fallback;
    }
}

bool normal_post(std::uintptr_t command, iron::ArmyOrganizationExpActionResult& out) {
    std::uintptr_t idler{};
    if (!read(image + kIdler, idler) || !idler) {
        out.error = "normal command queue idler unavailable";
        return false;
    }
    using GetQueue = void* (__fastcall*)(void*);
    using Post = bool (__fastcall*)(void*, void*, unsigned char);
    const auto queue = reinterpret_cast<GetQueue>(image + 0xb8e400)(reinterpret_cast<void*>(idler));
    if (!queue) {
        out.error = "normal command queue unavailable";
        return false;
    }
    out.posted = true;
    out.queue_accepted = reinterpret_cast<Post>(image + 0x22c4250)(queue, reinterpret_cast<void*>(command), 0);
    return true;
}

bool native_reassign_members(void*, const iron::ArmyOrganizationSnapshot& snapshot,
                             const iron::ArmyOrganizationArmy& target,
                             const std::vector<const iron::ArmyOrganizationUnit*>& selected,
                             bool post, iron::ArmyOrganizationExpActionResult& out) {
    if (!paused_date_is_current(snapshot.date_raw)) {
        out.error = "paused date or idler changed before construction";
        return false;
    }
    const auto theatre = std::find_if(snapshot.theatres.begin(), snapshot.theatres.end(), [&](const auto& row) {
        return row.handle == target.theatre_handle;
    });
    if (selected.empty() || !target.pointer || !target.handle ||
        theatre == snapshot.theatres.end() || !theatre->pointer ||
        selected.size() > snapshot.units.size()) {
        out.error = "target army, theatre or selected divisions are invalid";
        return false;
    }
    std::vector<void*> division_pointers;
    division_pointers.reserve(selected.size());
    for (const auto* unit : selected) {
        if (!unit || !unit->pointer || !unit->handle || unit->theatre_handle != target.theatre_handle ||
            unit->army_handle == target.handle) {
            out.error = "selected division is not a current same-theatre member outside the target army";
            return false;
        }
        division_pointers.push_back(reinterpret_cast<void*>(unit->pointer));
    }

    struct PdxArray { void** data; int capacity; int count; void* allocator; } divisions{
        division_pointers.data(), static_cast<int>(division_pointers.size()),
        static_cast<int>(division_pointers.size()), nullptr};
    using Allocate = void* (__fastcall*)(std::size_t);
    using ReassignCtor = void* (__fastcall*)(void*, const PdxArray*, void*, int, unsigned char);
    using CanExecute = bool (__fastcall*)(void*, void*);
    using DeleteCommand = void* (__fastcall*)(void*, unsigned);
    unsigned char target_group_kind{};
    if (!read(target.pointer + 0x39, target_group_kind) || target_group_kind != 0) {
        out.error = "target is not a normal army group kind";
        return false;
    }
    const auto command = reinterpret_cast<std::uintptr_t>(reinterpret_cast<Allocate>(image + 0x25a01dc)(0x60));
    if (!command) {
        out.error = "game allocator returned null";
        return false;
    }
    // COrderAssignCommand is the normal existing-group membership command.
    // order_id=0 / flag=false is established by normal GUI single-unit calls;
    // the vector overload retains the same target/order fields and filters each CArmy.
    reinterpret_cast<ReassignCtor>(image + 0x18c7860)(reinterpret_cast<void*>(command), &divisions,
        reinterpret_cast<void*>(target.pointer), 0, 0);

    const auto destroy = reinterpret_cast<DeleteCommand>(image + 0x13e06d0);
    std::uintptr_t vtable{}, command_divisions{}, command_allocator{};
    unsigned char command_flag{};
    int capacity{}, count{}, command_order{};
    std::uint64_t command_target{};
    out.constructed_verified = read(command, vtable) && vtable == image + kOrderAssignCommandVtable &&
        read(command + 0x28, command_divisions) && read(command + 0x30, capacity) &&
        read(command + 0x34, count) && count == static_cast<int>(selected.size()) && capacity >= count &&
        read(command + 0x38, command_allocator) && command_allocator && command_divisions &&
        read(command + 0x40, command_target) && command_target == target.handle &&
        read(command + 0x48, command_order) && command_order == 0 &&
        read(command + 0x4c, command_flag) && command_flag == 0;
    for (std::size_t i = 0; out.constructed_verified && i < selected.size(); ++i) {
        std::uint64_t member{};
        out.constructed_verified = read(command_divisions + i * sizeof(member), member) && member == selected[i]->handle;
    }
    if (!out.constructed_verified) {
        destroy(reinterpret_cast<void*>(command), 1);
        out.error = "COrderAssignCommand target/order/flag or selected native handles failed verification";
        return false;
    }

    NativeString reason;
    out.can_execute = reinterpret_cast<CanExecute>(image + 0x18de970)(reinterpret_cast<void*>(command), &reason);
    if (!out.can_execute) set_reason(out, reason, "COrderAssignCommand::CanExecute rejected the reassignment");
    release_native_string(reason);
    if (!out.can_execute || !post) {
        destroy(reinterpret_cast<void*>(command), 1);
        return true;
    }
    if (!normal_post(command, out)) {
        if (!out.posted) destroy(reinterpret_cast<void*>(command), 1);
        return false;
    }
    return true;
}

const char* __cdecl callback(std::uintptr_t base, const char* payload) {
    static thread_local std::string result;
    iron::ArmyOrganizationExpApi api{nullptr, native_read, native_reassign_members, nullptr};
    result = base == image && payload ? iron::army_reassignment_v7_command(api, payload, roster_only)
                                     : "{\"ok\":false,\"ready\":false,\"error\":\"image mismatch or null payload\"}";
    return result.c_str();
}

DWORD WINAPI initialize(void*) {
    image = reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr));
    const auto bridge = GetModuleHandleW(L"iron_bridge.dll");
    const auto add = bridge ? reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(bridge, "IronRegisterOperation")) : nullptr;
    if (!add) return 11;
    wchar_t path[32768]{};
    if (!GetModuleFileNameW(nullptr, path, 32768)) return 12;
    const auto* profile = iron::game_build::identify(iron::sidecar::hash_file(path));
    if (profile != &iron::game_build::v1_19_4_2 && profile != &iron::game_build::v1_19_5_0) return 12;

    if (!iron::sidecar::pin(image, 0x18c7860, "48895c241048896c242048894c2408565741544156415748") ||
        !iron::sidecar::pin(image, 0x18de970, "48895c241048896c2418565741564883ec3048634134488b") ||
        !iron::sidecar::pin(image, 0x18d4220, "48894c2408555356574154415541564157488d6c24e14881") ||
        !iron::sidecar::pin(image, 0x13e06d0, "48895c2408574883ec208bfa488bd9488b51284885d27420") ||
        !iron::sidecar::pin(image, 0x1ae02ea, "4533c94c8b442460488d5598488bcbe8f272deffeb03498b") ||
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
    if (profile == &iron::game_build::v1_19_5_0) {
        const auto vtable = image + kOrderAssignCommandVtable;
        std::uintptr_t destroy{}, can{}, execute{};
        roster_only = !read(vtable, destroy) || destroy != image + 0x13e06d0 ||
            !read(vtable + 9 * sizeof(std::uintptr_t), can) || can != image + 0x18de970 ||
            !read(vtable + 10 * sizeof(std::uintptr_t), execute) || execute != image + 0x18d4220;
    }
    return add("native_army_reassignment_v7", callback);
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
