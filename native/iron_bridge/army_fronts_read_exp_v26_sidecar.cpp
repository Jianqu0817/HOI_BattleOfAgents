#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <algorithm>
#include <charconv>
#include <sstream>
#include <unordered_set>
#include "bridge_api.h"
#include "sidecar_pins.hpp"
#include "game_build.hpp"
#include "army_hierarchy_native_reader.hpp"
namespace {
using A = std::uintptr_t;
std::uintptr_t image{};
template<class T> bool read(A p,T& value) { SIZE_T n{};return p && ReadProcessMemory(GetCurrentProcess(),reinterpret_cast<void*>(p),&value,sizeof(value),&n)&&n==sizeof(value); }
std::vector<std::string_view> words(std::string_view in) {
    std::vector<std::string_view> out;
    while (!in.empty()) {
        const auto start=in.find_first_not_of(" \t\r\n"); if(start==in.npos)break;in.remove_prefix(start);
        const auto end=in.find_first_of(" \t\r\n");out.push_back(in.substr(0,end));if(end==in.npos)break;in.remove_prefix(end);
    } return out;
}
bool tag(std::string_view s) {return s.size()==3&&s.find_first_not_of("ABCDEFGHIJKLMNOPQRSTUVWXYZ")==s.npos;}
std::string failure(std::string_view e) {return "{\"ok\":false,\"posted\":false,\"effect_verified\":false,\"error\":\""+std::string(e)+"\"}";}
bool array(A object,A offset,std::vector<A>& out) {
    A data{};int cap{},count{};if(!read(object+offset,data)||!read(object+offset+8,cap)||!read(object+offset+12,count)||count<0||cap<count||count>10000||(count&&!data))return false;
    for(int i=0;i<count;++i){A p{};if(!read(data+i*8,p)||!p)return false;out.push_back(p);}return true;
}
bool province_ids(const std::vector<A>& ptrs,std::vector<int>& ids) {
    for(A p:ptrs){A vt{};int id{};if(!read(p,vt)||vt!=image+0x29ee358||!read(p+0xa4,id)||id<=0)return false;ids.push_back(id);}return true;
}
std::string run(std::string_view payload) {
    const auto args=words(payload);
    if(args.size()==1&&args[0]=="status")return "{\"ok\":true,\"operation\":\"native_army_fronts_read_exp_v26\",\"ready\":false,\"experimental\":true,\"read_only\":true,\"writes\":false,\"own_registered_theatre_fronts\":true}";
    if(args.size()!=2||args[0]!="list"||!tag(args[1]))return failure("expected list TAG; own theatre-front geometry read only");
    iron::NativeArmyHierarchy h;std::string error;if(!iron::read_native_army_hierarchy(image,args[1],h,error))return failure(error);
    if(!h.membership.paused)return failure("requires pause");
    std::ostringstream out;out<<"{\"ok\":true,\"operation\":\"native_army_fronts_read_exp_v26\",\"country\":\""<<args[1]<<"\",\"date_raw\":"<<h.membership.date_raw<<",\"paused\":true,\"source\":\"own_registered_theatre_50_fronts_58_sections_30_provinces\",\"fronts\":[";
    bool first=true;std::unordered_set<std::uint64_t> handles;
    auto numbers=[&](const auto& values){out<<'[';bool empty=true;for(auto id:values){if(!empty)out<<',';empty=false;out<<id;}out<<']';};
    using Resolve=void* (__fastcall*)(const std::uint64_t*);
    for(const auto& theatre:h.theatres){const A t=reinterpret_cast<A>(reinterpret_cast<Resolve>(image+0x2284870)(&theatre.handle));std::vector<A> fronts;
        if(!t||!array(t,0x50,fronts))return failure("own theatre front registry invalid");
        for(A front:fronts){A vt{},owner{};std::uint64_t handle{};std::vector<A> provinces,sections;std::vector<int> ids;
            if(!read(front,vt)||vt!=image+0x29f23b0||!read(front+8,handle)||!handle||!handles.insert(handle).second||
                reinterpret_cast<A>(reinterpret_cast<Resolve>(image+0x2284870)(&handle))!=front||!read(front+0x18,owner)||owner!=t||
                !array(front,0x20,provinces)||!province_ids(provinces,ids)||!array(front,0x58,sections))return failure("front identity owner or province arrays invalid");
            if(!first)out<<',';first=false;out<<"{\"front_handle\":\"0x"<<std::hex<<handle<<"\",\"theatre_handle\":\"0x"<<theatre.handle<<std::dec<<"\",\"province_ids\":";numbers(ids);out<<",\"sections\":[";
            std::unordered_set<int> section_ids;
            for(std::size_t i=0;i<sections.size();++i){if(i)out<<',';A section=sections[i];int id{};std::vector<A> points;std::vector<int> section_provinces;
                if(!read(section,vt)||vt!=image+0x29f2360||!read(section+8,id)||id<0||!section_ids.insert(id).second||!read(section+0x10,owner)||owner!=front||
                    !array(section,0x30,points)||!province_ids(points,section_provinces))return failure("front section identity owner or geometry invalid");
                out<<"{\"section_id\":"<<id<<",\"province_ids\":";numbers(section_provinces);out<<'}';}
            out<<"]}";
        }
    }
    out<<"]}";return out.str();
}
const char* __cdecl callback(A base,const char* payload){static thread_local std::string result;result=base==image?run(payload?payload:""):failure("image mismatch");return result.c_str();}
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
    if (!iron::sidecar::pin(image, 0xf7d296, "488d051351a7014889034c897318488d") ||
        !iron::sidecar::pin(image, 0xf7d2f0, "498d4e50488d95a8000000e8604a1aff") ||
        !iron::sidecar::pin(image, 0xf69227, "488d058291a801488901488b49184883") ||
        !iron::sidecar::pin(image, 0xf692cb, "488b7b5848634364488d34c7483bfe74") ||
        !iron::sidecar::pin(image, 0xf68ba0, "40534883ec20488d05b397a801c74108") ||
        !iron::sidecar::pin(image, 0xf80f20, "48895c24204889542410555657415441") ||
        !iron::sidecar::pin(image, 0xf81020, "498b4630488b0c288b89a4000000898c")) return 14;
    return add("native_army_fronts_read_exp_v26", callback);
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
