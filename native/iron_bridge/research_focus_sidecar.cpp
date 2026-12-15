#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <string>
#include "bridge_api.h"
#include "game_build.hpp"
#include "sidecar_pins.hpp"
#include "research_focus_witnesses.hpp"
#include "command_research_focus.hpp"
#ifndef IRON_RESEARCH_FOCUS_VERSION
#define IRON_RESEARCH_FOCUS_VERSION 1
#endif
#ifndef IRON_RESEARCH_FOCUS_FOCUS_VALIDATED
#define IRON_RESEARCH_FOCUS_FOCUS_VALIDATED 0
#endif
#ifndef IRON_RESEARCH_FOCUS_1195_WRITES
#define IRON_RESEARCH_FOCUS_1195_WRITES 0
#endif
namespace {
#if IRON_RESEARCH_FOCUS_VERSION == 2
    constexpr const char* operation = "native_research_focus_v2";
#else
    constexpr const char* operation = "native_research_focus_v1";
#endif
    std::uintptr_t image{};
    bool snapshot_only{};
#if IRON_RESEARCH_FOCUS_VERSION == 2 && IRON_RESEARCH_FOCUS_1195_WRITES
    bool writes_1195_match(std::uintptr_t base) {
        using iron::sidecar::pin;
        if (!pin(base, 0x11e71f0, "48895c241848896c2420565741564883ec30488be94c897c")
                || !pin(base, 0x11e63e0, "40534883ec20488bd94883c128e89e12a2ff488b5330488b"))
            return false;
        constexpr std::uintptr_t tables[][4] = {
            {0x2a11548, 0xe22190, 0x11f3360, 0x11e71f0},
            {0x2a128c8, 0xe220f0, 0x11f2940, 0x11e63e0},
        };
        for (const auto& table : tables) {
            constexpr unsigned slots[] = {0, 9, 10};
            for (unsigned i = 0; i < std::size(slots); ++i) {
                std::uintptr_t method{};
                SIZE_T read{};
                const auto address = base + table[0] + slots[i] * sizeof(method);
                if (!ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(address),
                        &method, sizeof(method), &read) || read != sizeof(method) || method != base + table[i + 1])
                    return false;
            }
        }
        return true;
    }
#endif
    const char* __cdecl callback(std::uintptr_t base,const char* payload) {
        static thread_local std::string r;
        if(base!=image)r="{\"ok\":false,\"error\":\"image mismatch\"}";
        else if(snapshot_only && std::string_view(payload)=="status")
            r=R"({"ok":true,"operation":"native_research_focus_v2","ready":false,"abi_ready":true,"read_only":true,"snapshot_read":true,"research_select":false,"focus_select":false})";
        else if(snapshot_only && !std::string_view(payload).starts_with("inspect "))
            r=R"({"ok":false,"posted":false,"error":"research and focus changes not enabled on this profile"})";
        else if(std::string_view(payload)=="status") {
#if IRON_RESEARCH_FOCUS_VERSION == 2
            r = "{\"ok\":true,\"operation\":\"native_research_focus_v2\",\"ready\":true,"
                "\"abi_ready\":true,\"live_validated\":true,\"normal_command_queue\":true,"
                "\"research_select\":true,\"focus_select\":"
#if IRON_RESEARCH_FOCUS_FOCUS_VALIDATED
                "true}";
#else
                "false}";
#endif
#else
            r = "{\"ok\":true,\"operation\":\"native_research_focus_v1\",\"ready\":false,"
                "\"experimental\":true,\"research_construct\":true,\"research_post\":true,"
                "\"focus_construct\":true,\"focus_post\":true,"
                "\"acceptance_pending\":\"independent game process build/post/readback\",\"normal_command_queue\":true}";
#endif
        }
#if IRON_RESEARCH_FOCUS_VERSION == 2 && !IRON_RESEARCH_FOCUS_FOCUS_VALIDATED
        else if(std::string_view(payload).starts_with("build_focus ") ||
                std::string_view(payload).starts_with("post_focus "))
            r = "{\"ok\":false,\"posted\":false,\"error\":\"focus live validation pending\"}";
#endif
        else r=iron::command_research_focus(base,payload);
        return r.c_str();
    }
    DWORD WINAPI initialize(void*) {
        auto main=GetModuleHandleW(nullptr);
        image=reinterpret_cast<std::uintptr_t>(main);
        auto bridge=GetModuleHandleW(L"iron_bridge.dll");
        auto add=bridge?reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(bridge,"IronRegisterOperation")):nullptr;
        if(!add)return 11;
        wchar_t path[32768]{};
        if (!GetModuleFileNameW(nullptr,path,32768)) return 12;
        const auto build = iron::game_build::identify(iron::sidecar::hash_file(path));
#if IRON_RESEARCH_FOCUS_VERSION == 2
        if (build != &iron::game_build::v1_19_4_2 && build != &iron::game_build::v1_19_5_0) return 12;
        snapshot_only = build == &iron::game_build::v1_19_5_0;
#else
        if (build != &iron::game_build::v1_19_4_2) return 12;
#endif
        for(const auto& w:iron::research_focus::witnesses)if(!iron::sidecar::pin(image,w.rva,w.hex))return 13;
#if IRON_RESEARCH_FOCUS_VERSION == 2 && IRON_RESEARCH_FOCUS_1195_WRITES
        if (build == &iron::game_build::v1_19_5_0 && writes_1195_match(image))
            snapshot_only = false;
#endif
        return add(operation,callback);
    }
}
BOOL WINAPI DllMain(HINSTANCE module,DWORD reason,LPVOID) {
    if(reason==DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(module);
        HANDLE t=CreateThread(nullptr,0,initialize,nullptr,0,nullptr);
        if(!t)return FALSE;
        CloseHandle(t);
    }
    return TRUE;
}

