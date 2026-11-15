#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <cstdint>
#include <cstring>
#include <string>
#include <string_view>
#include <vector>
#include "bridge_api.h"
#include "sidecar_pins.hpp"
#ifdef IRON_TOOLTIP_TEST_HOST
void* TooltipTestFunction(std::uintptr_t);
#endif
namespace iron::tooltip {
struct NativeString { char data[16]{}; std::uint64_t size{}, capacity = 15; };
struct Result { unsigned char flag{}; unsigned char pad[7]{}; NativeString message{}; };
static_assert(sizeof(Result)==40);
struct Snapshot { bool paused{},enabled{},hud_hidden{}; int date{}; std::uintptr_t gui{},idler{},state{}; };
template<class T> bool read(std::uintptr_t p,T& v) { SIZE_T n{}; return ReadProcessMemory(GetCurrentProcess(),reinterpret_cast<void*>(p),&v,sizeof(v),&n)&&n==sizeof(v); }
template<class T> T function(std::uintptr_t image,std::uintptr_t rva) {
#ifdef IRON_TOOLTIP_TEST_HOST
    (void)image; return reinterpret_cast<T>(TooltipTestFunction(rva));
#else
    return reinterpret_cast<T>(image+rva);
#endif
}
bool pins(std::uintptr_t image) {
    using iron::sidecar::pin;
    return pin(image,0x2666b0,"48895c2410488974241848894c240857415641574883ec304c8bf133ff897c24") &&
        pin(image,0x2666f8,"e8d3a7faff488bc8e85bb0faff0fb6501084d20f94c188481084d20f8579010000") &&
        pin(image,0x210ed0,"488b05a1c91c03c3") && pin(image,0x211760,"488d8178010000c3") &&
        pin(image,0x2bb5d7,"4533ed418bdd899db80a0000e8e858f5ff488bc8e87061f5ff443868100f840c210000") &&
        pin(image,0x120530,"40534883ec20488b5118488bd94883fa0f762c488b0948ff") &&
        pin(image,0xe33a10,"488b8160070000c3");
}
bool snapshot(std::uintptr_t image,Snapshot& s) {
    std::uintptr_t vtable{}, getter{}; unsigned char paused{},enabled{},hidden{};
    // Read only the locations evidenced by the normal getters and existing view-v3 contract.
    if (!read(image+0x33dd878,s.gui)||!s.gui || !read(image+0x33ddb08,s.idler)||!s.idler ||
        !read(s.idler,vtable)||vtable!=image+0x29e58d8 || !read(vtable+0x130,getter)||getter!=image+0xe33a10 ||
        !read(s.idler+0x6c1,paused)||paused>1 || !read(s.gui+0x188,enabled)||enabled>1 ||
        !read(image+0x33ddb19,hidden)||hidden>1 || !read(image+0x33dd6b0,s.state)||!s.state || !read(s.state+0x468,s.date)) return false;
    s.paused=paused!=0;s.enabled=enabled!=0;s.hud_hidden=hidden!=0;return true;
}
std::string error(const char* e){return "{\"ok\":false,\"error\":\""+std::string(e)+"\"}";}
std::string state_json(const Snapshot& s){return "{\"paused\":"+std::string(s.paused?"true":"false")+",\"tooltip_enabled\":"+(s.enabled?"true":"false")+",\"hud_hidden\":"+(s.hud_hidden?"true":"false")+",\"date_raw\":"+std::to_string(s.date)+"}";}
std::vector<std::string_view> split(std::string_view t){std::vector<std::string_view> a;while(!t.empty()){auto i=t.find_first_not_of(" \t");if(i==t.npos)break;t.remove_prefix(i);i=t.find_first_of(" \t");a.push_back(t.substr(0,i));if(i==t.npos)break;t.remove_prefix(i);}return a;}
std::string operation(std::uintptr_t image,std::string_view payload) {
    auto a=split(payload); const bool status=a.size()==1&&a[0]=="status";
    if(!status && !(a.size()==3&&a[0]=="set"&&(a[1]=="0"||a[1]=="1")&&(a[2]=="0"||a[2]=="1")))return error("expected status or set EXPECTED_ENABLED DESIRED_ENABLED (0 or 1)");
    if(!pins(image))return error("native tooltip method pins mismatch");
    Snapshot before;if(!snapshot(image,before))return error("native tooltip snapshot unavailable");
    if(status)return "{\"ok\":true,\"operation\":\"native_tooltip_v1\",\"state\":"+state_json(before)+"}";
    if(!before.paused)return error("pause the game before changing tooltip visibility");
    const bool expected=a[1]=="1",desired=a[2]=="1";
    if(before.enabled!=expected)return error("expected tooltip state mismatch");
    const bool already=before.enabled==desired;
    if(!already){
        Result result;
        // Invoke the vanilla debug_tooltip method directly on the bridge tick thread.
        // No console dispatch, patch, hook or process-memory write is performed.
        function<Result*(__fastcall*)(Result*)>(image,0x2666b0)(&result);
        function<void(__fastcall*)(NativeString*)>(image,0x120530)(&result.message);
        if(result.flag!=1)return error("normal tooltip toggle handler failed");
    }
    Snapshot after;if(!snapshot(image,after)||!after.paused||after.date!=before.date||after.gui!=before.gui||after.idler!=before.idler||after.state!=before.state)return error("tooltip change lost stable paused state");
    if(after.hud_hidden!=before.hud_hidden)return error("HUD state changed during tooltip operation");
    if(after.enabled!=desired)return error("tooltip enabled-state effect was not observed");
    return "{\"ok\":true,\"already_desired\":"+std::string(already?"true":"false")+",\"enabled_state_verified\":true,\"state\":"+state_json(after)+"}";
}
}
#ifndef IRON_TOOLTIP_TEST_HOST
namespace {
std::uintptr_t image{};
const char* __cdecl callback(std::uintptr_t base,const char* payload){static thread_local std::string out;out=base==image?iron::tooltip::operation(image,payload):iron::tooltip::error("image mismatch");return out.c_str();}
DWORD WINAPI initialize(void*){
    image=reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr));
    auto bridge=GetModuleHandleW(L"iron_bridge.dll");auto add=bridge?reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(bridge,"IronRegisterOperation")):nullptr;if(!add)return 11;
    const auto dos=reinterpret_cast<const IMAGE_DOS_HEADER*>(image);if(dos->e_magic!=IMAGE_DOS_SIGNATURE)return 12;
    const auto nt=reinterpret_cast<const IMAGE_NT_HEADERS64*>(image+dos->e_lfanew);
    wchar_t path[32768]{};WIN32_FILE_ATTRIBUTE_DATA file{};
    if(nt->Signature!=IMAGE_NT_SIGNATURE||nt->FileHeader.TimeDateStamp!=0x6ae9f874||nt->OptionalHeader.SizeOfImage!=0x38a3000||
       !GetModuleFileNameW(nullptr,path,32768)||!GetFileAttributesExW(path,GetFileExInfoStandard,&file)||file.nFileSizeHigh||file.nFileSizeLow!=0x35ea878||!iron::tooltip::pins(image))return 12;
    return add("native_tooltip_v1",callback);
}
}
BOOL WINAPI DllMain(HINSTANCE module,DWORD reason,LPVOID){if(reason==DLL_PROCESS_ATTACH){DisableThreadLibraryCalls(module);auto t=CreateThread(nullptr,0,initialize,nullptr,0,nullptr);if(!t)return FALSE;CloseHandle(t);}return TRUE;}
#endif
