#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <string>
#include "bridge_api.h"
#include "sidecar_pins.hpp"
#include "research_focus_witnesses.hpp"
#include "command_research_focus.hpp"
#ifndef IRON_RESEARCH_REPLACE_VERSION
#define IRON_RESEARCH_REPLACE_VERSION 1
#endif
#if IRON_RESEARCH_REPLACE_VERSION == 2
#define REPLACE_OPERATION "native_research_replace_v2"
#define REPLACE_READY "true"
#define REPLACE_EXPERIMENTAL "false"
#else
#define REPLACE_OPERATION "native_research_replace_exp_v1"
#define REPLACE_READY "false"
#define REPLACE_EXPERIMENTAL "true"
#endif
namespace {
std::uintptr_t image{};
const char* __cdecl callback(std::uintptr_t base,const char* payload) {
    static thread_local std::string result;
    const std::string_view text=payload;
    if(base!=image) result="{\"ok\":false,\"error\":\"image mismatch\"}";
    else if(text=="status") result="{\"ok\":true,\"operation\":\"" REPLACE_OPERATION "\",\"ready\":" REPLACE_READY ",\"abi_ready\":true,\"experimental\":" REPLACE_EXPERIMENTAL ",\"live_validated\":" REPLACE_READY ",\"normal_command_queue\":true,\"research_replace_build\":true,\"research_replace_post\":true,\"research_replace\":" REPLACE_READY "}";
    else if(text.starts_with("inspect ")||text.starts_with("build_research_replace ")||text.starts_with("post_research_replace ")) result=iron::command_research_focus(base,text);
    else result="{\"ok\":false,\"error\":\"expected inspect or research replacement\"}";
    return result.c_str();
}
DWORD WINAPI initialize(void*) {
    auto main=GetModuleHandleW(nullptr);image=reinterpret_cast<std::uintptr_t>(main);
    auto bridge=GetModuleHandleW(L"iron_bridge.dll");
    auto add=bridge?reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(bridge,"IronRegisterOperation")):nullptr;
    if(!add)return 11;
    wchar_t path[32768]{};
    if(!GetModuleFileNameW(nullptr,path,32768)||iron::sidecar::hash_file(path)!="bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037")return 12;
    for(const auto& w:iron::research_focus::witnesses)if(!iron::sidecar::pin(image,w.rva,w.hex))return 13;
    return add(REPLACE_OPERATION,callback);
}
}
BOOL WINAPI DllMain(HINSTANCE module,DWORD reason,LPVOID) {
    if(reason==DLL_PROCESS_ATTACH){DisableThreadLibraryCalls(module);auto thread=CreateThread(nullptr,0,initialize,nullptr,0,nullptr);if(!thread)return FALSE;CloseHandle(thread);}return TRUE;
}
