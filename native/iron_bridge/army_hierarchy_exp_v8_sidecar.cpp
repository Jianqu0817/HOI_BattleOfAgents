#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <string>
#include "bridge_api.h"
#include "sidecar_pins.hpp"
#include "game_build.hpp"
#include "army_hierarchy_native_reader.hpp"
namespace {
std::uintptr_t image{};
const char* __cdecl callback(std::uintptr_t base, const char* payload) {
    static thread_local std::string result;
    const std::string command = payload ? payload : "";
    if (base != image) result = "{\"ok\":false,\"error\":\"image mismatch\"}";
    else if (command == "status") result = "{\"ok\":true,\"operation\":\"native_army_hierarchy_exp_v8\",\"ready\":false,\"experimental\":true,\"read_only\":true,\"registered_theatres_and_groups\":true,\"empty_groups_included\":true,\"writes\":false}";
    else if (command.size() == 8 && command.substr(0, 5) == "list " &&
        command.substr(5).find_first_not_of("ABCDEFGHIJKLMNOPQRSTUVWXYZ") == std::string::npos) {
        iron::NativeArmyHierarchy state;
        std::string error;
        if (!iron::read_native_army_hierarchy(image, command.substr(5), state, error))
            result = "{\"ok\":false,\"error\":\"" + error + "\"}";
        else if (!state.membership.paused) result = "{\"ok\":false,\"error\":\"complete hierarchy read requires pause\"}";
        else result = iron::native_army_hierarchy_json(state, command.substr(5));
    } else result = "{\"ok\":false,\"error\":\"expected status or list TAG; read-only operation\"}";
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
    if (!iron::sidecar::pin(image, 0x1168ae0, "40534883ec50488bd9488d4c") ||
        !iron::sidecar::pin(image, 0xc07690, "48895c2410574883ec") ||
        !iron::sidecar::pin(image, 0x2284870, "4883ec288b013d68120000") ||
        !iron::sidecar::pin(image, 0xc4f0e0, "488b81a0020000c3") ||
        !iron::sidecar::pin(image, 0xf68bf0, "48895c241848897424208954241048894c2408574883") ||
        !iron::sidecar::pin(image, 0x74f66b, "49638774010000418b8f700100003bc10f8596000000") ||
        !iron::sidecar::pin(image, 0xf702d0, "48895c241848896c2420565741564883ec204d8bf149") ||
        !iron::sidecar::pin(image, 0xf70110, "48895c241855565741544155415641574883ec20498b") ||
        !iron::sidecar::pin(image, 0xc3f430, "89542410534883ec20488d542438488bd9e83a000000") ||
        !iron::sidecar::pin(image, 0xf7f930, "48895c24084889542410574883ec20488bd9488d5424") ||
        !iron::sidecar::pin(image, 0xf7f360, "48895c24084889742410574883ec20488bd94533c98b")) return 13;
    return add("native_army_hierarchy_exp_v8", callback);
}
}
#ifndef IRON_ARMY_ORGANIZATION_TEST_HOST
BOOL WINAPI DllMain(HINSTANCE module, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(module);
        const HANDLE thread = CreateThread(nullptr, 0, initialize, nullptr, 0, nullptr);
        if (!thread) return FALSE;
        CloseHandle(thread);
    }
    return TRUE;
}
#endif
