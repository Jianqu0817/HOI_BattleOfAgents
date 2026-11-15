#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <string>
#include "bridge_api.h"
#include "sidecar_pins.hpp"
#include "research_focus_witnesses.hpp"
#include "command_research_focus.hpp"
#ifndef IRON_RESEARCH_FOCUS_VERSION
#define IRON_RESEARCH_FOCUS_VERSION 1
#endif
#ifndef IRON_RESEARCH_FOCUS_FOCUS_VALIDATED
#define IRON_RESEARCH_FOCUS_FOCUS_VALIDATED 0
#endif
namespace {
#if IRON_RESEARCH_FOCUS_VERSION == 2
    constexpr const char* operation = "native_research_focus_v2";
#else
    constexpr const char* operation = "native_research_focus_v1";
#endif
    std::uintptr_t image{};
    const char* __cdecl callback(std::uintptr_t base,const char* payload) {
        static thread_local std::string r;
        if(base!=image)r="{\"ok\":false,\"error\":\"image mismatch\"}";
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
        if(!GetModuleFileNameW(nullptr,path,32768)||iron::sidecar::hash_file(path)!="bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037")return 12;
        for(const auto& w:iron::research_focus::witnesses)if(!iron::sidecar::pin(image,w.rva,w.hex))return 13;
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

