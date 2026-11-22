#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <string>
#include "bridge_api.h"
#include "sidecar_pins.hpp"
#include "command_move.hpp"
namespace {
std::uintptr_t image{};
const char* __cdecl callback(std::uintptr_t base, const char* payload) {
    static thread_local std::string result;
    if (base == image && std::string_view(payload) == "status") {
        result = "{\"ok\":true,\"operation\":\"native_army_v1\",\"ready\":true,\"division_stop\":true,\"division_replace\":true,\"division_transport\":true,\"batch_stop_limit\":64,\"normal_command_queue\":true}";
        return result.c_str();
    }
    result = base == image ? iron::command_army(base, payload) : "{\"ok\":false,\"error\":\"image mismatch\"}";
    return result.c_str();
}
DWORD WINAPI initialize(void*) {
    const auto main = GetModuleHandleW(nullptr); image = reinterpret_cast<std::uintptr_t>(main);
    const auto bridge = GetModuleHandleW(L"iron_bridge.dll");
    const auto add = bridge ? reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(bridge, "IronRegisterOperation")) : nullptr;
    if (!add) return 11;
    const auto marker = reinterpret_cast<unsigned(*)()>(GetProcAddress(main, "IronBridgeTestHostMarker"));
    if (!(marker && marker() == 0x49524F4E)) {
        wchar_t path[32768]{};
        if (!GetModuleFileNameW(nullptr, path, 32768) || iron::sidecar::hash_file(path) != "bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037") return 12;
        if (!iron::sidecar::pin(image, 0x2284870, "4883ec288b013d68120000") ||
            !iron::sidecar::pin(image, 0x13f8300, "48895c241048894c2408574883ec40488bfa488bd9c6410800") ||
            !iron::sidecar::pin(image, 0x13f6030, "48895c242048894c240855565741544155415641574883ec40") ||
            !iron::sidecar::pin(image, 0xf012e0, "48895c2408574883ec208bfa488bd9488b51284885d2") ||
            !iron::sidecar::pin(image, 0x13f6c30, "48894c2408534883ec60488bd9c6410800c7410cffffffff") ||
            !iron::sidecar::pin(image, 0x22c4250, "48895c2408555657488dac2470ffffff4881ec9001000048") ||
            // command_army also calls the clock queue getter and the game
            // allocator; both signatures are already proven on this exact game
            // hash by advisors_v2. The two command destructors it uses
            // (0x13f8610 move, 0x13f8780 transport) still need a live byte
            // capture before they can be pinned here as well.
            !iron::sidecar::pin(image, 0xb8e400, "488b8930050000488b0148ffa0880000") ||
            !iron::sidecar::pin(image, 0x25a01dc, "40534883ec20488bd9eb0f488bcbe89d")) return 13;
    }
    return add("native_army_v1", callback);
}
}
BOOL WINAPI DllMain(HINSTANCE module, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(module);
        HANDLE thread = CreateThread(nullptr, 0, initialize, nullptr, 0, nullptr);
        if (!thread) return FALSE; CloseHandle(thread);
    }
    return TRUE;
}

