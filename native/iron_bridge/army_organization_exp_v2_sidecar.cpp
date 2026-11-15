#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>

#include <string>

#include "bridge_api.h"
#include "sidecar_pins.hpp"
#include "command_army_organization_readback_v2.hpp"
#include "army_organization_native_reader.hpp"

namespace {

std::uintptr_t image{};

bool read_adapter(void*, std::string_view tag, iron::ArmyReadbackSnapshotV2& out, std::string& error) {
    iron::NativeArmySnapshot native;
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

const char* __cdecl callback(std::uintptr_t base, const char* payload) {
    static thread_local std::string result;
    iron::ArmyReadbackApiV2 api{nullptr, read_adapter};
    result = base == image && payload
        ? iron::army_organization_readback_v2_command(api, payload)
        : "{\"ok\":false,\"operation\":\"native_army_organization_exp_v2\",\"ready\":false,\"error\":\"image mismatch or null payload\"}";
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
        if (!iron::sidecar::pin(image, 0x1168ae0, "40534883ec50488bd9488d4c") ||
            !iron::sidecar::pin(image, 0xc07690, "48895c2410574883ec") ||
            !iron::sidecar::pin(image, 0x2284870, "4883ec288b013d68120000") ||
            !iron::sidecar::pin(image, 0xc4f0e0, "488b81a0020000c3") ||
            !iron::sidecar::pin(image, 0x18d6560, "48895c2410574883ec4083793c00488bd97f61") ||
            !iron::sidecar::pin(image, 0xc417a0, "44884c24204c8944241848894c2408535556574154415541") ||
            !iron::sidecar::pin(image, 0xc45630, "405355565741564883ec30803dcf9fa40200410fb6e9410f")) return 13;
    }
    return add("native_army_organization_exp_v2", callback);
}

}  // namespace

#ifndef IRON_ARMY_ORGANIZATION_V2_TEST_HOST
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
