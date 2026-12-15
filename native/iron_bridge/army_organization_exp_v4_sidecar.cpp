#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>

#include <algorithm>
#include <string>
#include <vector>

#include "bridge_api.h"
#include "sidecar_pins.hpp"
#include "game_build.hpp"
#include "command_army_organization_v4.hpp"
#include "army_organization_native_reader.hpp"

namespace {

constexpr std::uintptr_t kGameState = 0x33dd6b0;
constexpr std::uintptr_t kIdler = 0x33ddb10;
constexpr std::uintptr_t kIdlerVtable = 0x29e58d8;
constexpr std::uintptr_t kOrderGroupCommandVtable = 0x2a84560;

std::uintptr_t image{};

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
    result = base == image && payload ? iron::army_organization_v4_command(api, payload)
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
        if (!GetModuleFileNameW(nullptr, path, 32768)) return 12;
        const auto* profile = iron::game_build::identify(iron::sidecar::hash_file(path));
        if (profile != &iron::game_build::v1_19_4_2 && profile != &iron::game_build::v1_19_5_0) return 12;
        if (!iron::sidecar::pin(image, 0x18c8f70, "48895c241048894c24085556574883") ||
            !iron::sidecar::pin(image, 0x18df050, "48895c241048896c24185657415441564157") ||
            !iron::sidecar::pin(image, 0x18cc730, "48895c2408574883ec208bfa488bd9488b") ||
            !iron::sidecar::pin(image, 0x18e0810, "4d85c00f8406010000415641574883ec28") ||
            !iron::sidecar::pin(image, 0x11f6f0, "40534883ec208b159c43570333c04889") ||
            !iron::sidecar::pin(image, 0xc4f0e0, "488b81a0020000c3") ||
            !iron::sidecar::pin(image, 0xc50dc0, "48895c240848896c24104889742418574883ec20488b99c0000000") ||
            !iron::sidecar::pin(image, 0x18d6560, "48895c2410574883ec4083793c00488bd97f61") ||
            !iron::sidecar::pin(image, 0xc417a0, "44884c24204c8944241848894c2408535556574154415541") ||
            !iron::sidecar::pin(image, 0xc45630, "405355565741564883ec30803dcf9fa40200410fb6e9410f") ||
            !iron::sidecar::pin(image, 0x2284870, "4883ec288b013d68120000") ||
            !iron::sidecar::pin(image, 0x25a01dc, "40534883ec20488bd9eb0f") ||
            !iron::sidecar::pin(image, 0x25a0218, "e943eec8ffcccccc498bd0e9c8") ||
            !iron::sidecar::pin(image, 0x22c4250, "48895c2408555657488dac2470ffffff4881ec9001000048") ||
            !iron::sidecar::pin(image, 0xb8e400, "488b8930050000488b0148") ||
            !iron::sidecar::pin(image, 0x1168ae0, "40534883ec50488bd9488d4c") ||
            !iron::sidecar::pin(image, 0xc07690, "48895c2410574883ec") ||
            !iron::sidecar::pin(image, 0x10f1480, "40534883ec30488bd9e8d2")) return 13;
    }
    return add("native_army_organization_v4", callback);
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
