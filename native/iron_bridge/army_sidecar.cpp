#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <string>
#include "bridge_api.h"
#include "game_build.hpp"
#include "sidecar_pins.hpp"
#include "command_move.hpp"
namespace {
std::uintptr_t image{};
bool allow_transport = true;
bool guard_transport = false;
bool allow_strategic = false;
const char* __cdecl callback(std::uintptr_t base, const char* payload) {
    static thread_local std::string result;
    if (base == image && std::string_view(payload) == "status") {
        result = std::string("{\"ok\":true,\"operation\":\"native_army_v1\",\"ready\":true,\"division_stop\":true,\"division_replace\":true,\"division_transport\":") +
            (allow_transport ? "true" : "false") +
            (guard_transport ? ",\"transport_native_gate\":true" : "") +
            (allow_strategic ? ",\"division_strategic_redeployment\":true,\"strategic_full_route_guard\":true" : "") +
            ",\"batch_stop_limit\":64,\"normal_command_queue\":true}";
        return result.c_str();
    }
    result = base == image ? iron::command_army(base, payload, allow_transport, allow_strategic, guard_transport) : "{\"ok\":false,\"error\":\"image mismatch\"}";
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
        if (!GetModuleFileNameW(nullptr, path, 32768)) return 12;
        const auto* build = iron::game_build::identify(iron::sidecar::hash_file(path));
        if (!build) return 12;
        allow_transport = build == &iron::game_build::v1_19_4_2;
        allow_strategic = build == &iron::game_build::v1_19_5_0;
        const bool newer = allow_strategic;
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
        if (newer &&
            (!iron::sidecar::pin(image, 0x13f8610, "48895c24084889742410574883ec208b") ||
             *reinterpret_cast<const std::uintptr_t*>(image + 0x2a2cde0) != image + 0x13f8610 ||
             *reinterpret_cast<const std::uintptr_t*>(image + 0x2a2d020) != image + 0xf012e0)) return 13;
        if (newer) {
            using iron::sidecar::pin;
            const auto transport_command = image + 0x2a2de60;
            const auto transport_action = image + 0x2a1fb98;
            guard_transport =
                pin(image, 0x13f8780, "40534883ec20488d05136d3a01488bd9488901") &&
                pin(image, 0x14022d0, "488b41284883c12833d248ff6050cccc") &&
                pin(image, 0x13fe2c0, "40534883ec20488bd94883c150833900750683790400") &&
                pin(image, 0x12c2f20, "4053565741564883ec384c8bf14883c110e8eac82bff84c0") &&
                pin(image, 0x12c2aa0, "48895c241048897424185557415441564157488bec") &&
                pin(image, 0x12c2c0e, "458b4e18458b461c488d55e0498bcfe8dea3c5ff") &&
                pin(image, 0x156c528, "c644242800c644242000458b8da4000000448b81a4000000") &&
                *reinterpret_cast<const std::uintptr_t*>(transport_command) == image + 0x13f8780 &&
                *reinterpret_cast<const std::uintptr_t*>(transport_command + 0x48) == image + 0x14022d0 &&
                *reinterpret_cast<const std::uintptr_t*>(transport_command + 0x50) == image + 0x13fe2c0 &&
                *reinterpret_cast<const std::uintptr_t*>(transport_action + 0x48) == image + 0x12c2aa0 &&
                *reinterpret_cast<const std::uintptr_t*>(transport_action + 0x50) == image + 0x12c2f20;
            allow_transport = guard_transport;
        }
        if (allow_strategic &&
            (!iron::sidecar::pin(image, 0x13f7ff0, "48894c2408534883ec30488bd9c64108") ||
             !iron::sidecar::pin(image, 0x12c19c0, "48895c240848896c2410488974241857") ||
             !iron::sidecar::pin(image, 0x14022d0, "488b41284883c12833d248ff6050cccc") ||
             !iron::sidecar::pin(image, 0x12c3200, "48895c2410574883ec30488bf9e84e5a") ||
             !iron::sidecar::pin(image, 0x12c1f80, "48895c24188954241055565741544155") ||
             !iron::sidecar::pin(image, 0x13fca00, "488b41284883c12848ff6048cccccccc") ||
             !iron::sidecar::pin(image, 0xc570e0, "0fb681af020000c3") ||
             !iron::sidecar::pin(image, 0xe22120, "40534883ec20488d0573d39701488bd9") ||
             !iron::sidecar::pin(image, 0x156bc12, "4180f101c744242002000000448bc348") ||
             !iron::sidecar::pin(image, 0xc4d770, "48895c241044884c2420555657415441") ||
             !iron::sidecar::pin(image, 0xc4d7dc, "4963b6b401000085f60f8ee701000041") ||
             !iron::sidecar::pin(image, 0xc4da46, "4180be4c020000000f85740100004180") ||
             !iron::sidecar::pin(image, 0xc4dbc8, "498b4500488d5424708b08894c247049") ||
             !iron::sidecar::pin(image, 0xc5a7ca, "80b9ae0200000048") ||
             !iron::sidecar::pin(image, 0xe9ac18, "8b8db8000000394d900f84400700004c") ||
             !iron::sidecar::pin(image, 0xe98190, "4883ec484963400c48896c2458488974") ||
             *reinterpret_cast<const std::uintptr_t*>(image + 0x2a2df20) != image + 0xe22120 ||
             *reinterpret_cast<const std::uintptr_t*>(image + 0x2a2df68) != image + 0x14022d0 ||
             *reinterpret_cast<const std::uintptr_t*>(image + 0x2a1fcb8) != image + 0x12c3200)) return 14;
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

