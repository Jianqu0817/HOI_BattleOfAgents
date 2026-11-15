#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <algorithm>
#include <charconv>
#include <sstream>
#include <unordered_set>
#include "bridge_api.h"
#include "sidecar_pins.hpp"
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
bool read_array(A object,A offset,std::size_t stride,std::vector<A>& rows) {
    A data{};int capacity{},count{};
    if(!read(object+offset,data)||!read(object+offset+8,capacity)||!read(object+offset+12,count)||count<0||capacity<count||count>10000||(count&&!data))return false;
    for(int i=0;i<count;++i)rows.push_back(data+i*stride);return true;
}
std::string run(std::string_view payload) {
    const auto args=words(payload);
    if(args.size()==1&&args[0]=="status")return "{\"ok\":true,\"operation\":\"native_army_commanders_read_exp_v16\",\"ready\":false,\"experimental\":true,\"read_only\":true,\"writes\":false,\"own_character_role_pool\":true,\"normal_assignment_quote\":true}";
    if(args.size()!=2||args[0]!="list"||!tag(args[1]))return failure("expected list TAG; read-only commanders");
    iron::NativeArmyHierarchy hierarchy;std::string error;
    if(!iron::read_native_army_hierarchy(image,args[1],hierarchy,error))return failure(error);
    if(!hierarchy.membership.paused)return failure("requires pause");
    A state{},table{},country{},manager{},owner{},vt{};std::int64_t cp{};
    if(!read(image+0x33dd6b0,state)||!read(state+0x310,table)||!read(table+hierarchy.membership.country*8,country)||
        !read(country+0xff0,manager)||!manager||!read(manager,vt)||vt!=image+0x2a06b48||!read(manager+8,owner)||owner!=country||!read(country+0x1f0,cp))return failure("own character manager identity invalid");
    struct Leader {std::uint64_t character{},handle{},assigned{};A pointer{};unsigned char visible{};std::int64_t quote{};};
    std::vector<A> statuses;if(!read_array(manager,0x10,16,statuses))return failure("own character status pool invalid");
    std::vector<Leader> leaders;std::unordered_set<std::uint64_t> unique;
    for(A status:statuses) {
        A character{},leader{},resolved{};int character_owner{},leader_owner{};Leader row;
        if(!read(status,character)||!character||!read(character,vt)||vt!=image+0x29fb0d0||!read(character+0x68,character_owner)||character_owner!=hierarchy.membership.country||
            !read(character+8,row.character)||!read(character+0xa8,leader)||!read(status+9,row.visible)||row.visible>1)return failure("own character status identity invalid");
        if(!leader)continue;
        if(!read(leader,vt)||vt!=image+0x29d2648)continue; // Naval/other role objects are not army commanders.
        if(!read(leader+8,row.handle)||!row.handle||!unique.insert(row.handle).second||!read(leader+0x120,leader_owner)||leader_owner!=hierarchy.membership.country||
            !read(leader+0xf48,owner)||owner!=row.character||!read(leader+0x1048,row.assigned))return failure("own army leader role binding invalid");
        using Resolve=void* (__fastcall*)(const std::uint64_t*);
        resolved=reinterpret_cast<A>(reinterpret_cast<Resolve>(image+0x2284870)(&row.handle));
        if(resolved!=leader)return failure("army leader typed handle resolver mismatch");
        using Quote=void* (__fastcall*)(void*,std::int64_t*,void*);
        reinterpret_cast<Quote>(image+0xc6ad70)(reinterpret_cast<void*>(leader),&row.quote,nullptr);
        row.pointer=leader;leaders.push_back(row);
    }
    std::ostringstream out;out<<"{\"ok\":true,\"operation\":\"native_army_commanders_read_exp_v16\",\"country\":\""<<args[1]<<"\",\"date_raw\":"<<hierarchy.membership.date_raw
        <<",\"paused\":true,\"command_power_raw\":"<<cp<<",\"fixed_point_scale\":100000,\"candidate_source\":\"own_country_character_status_role_0xa8\",\"availability_known\":false,\"leaders\":[";
    for(std::size_t i=0;i<leaders.size();++i){if(i)out<<',';const auto& r=leaders[i];
        out<<"{\"character_handle\":\"0x"<<std::hex<<r.character<<"\",\"leader_handle\":\"0x"<<r.handle<<"\",\"assigned_group_handle\":";
        if(r.assigned)out<<"\"0x"<<r.assigned<<'"';else out<<"null";
        out<<std::dec<<",\"status_visible\":"<<(r.visible?"true":"false")<<",\"assignment_cost_raw\":"<<r.quote<<",\"assignment_cp_delta_raw\":"<<-r.quote<<'}';
    }
    out<<"],\"groups\":[";
    for(std::size_t i=0;i<hierarchy.groups.size();++i){if(i)out<<',';const auto& g=hierarchy.groups[i];A leader{};std::uint64_t handle{};
        if(!read(g.pointer+0x88,leader))return failure("group commander getter field unavailable");
        if(leader){const auto found=std::find_if(leaders.begin(),leaders.end(),[&](const auto& r){return r.pointer==leader;});if(found==leaders.end()||found->assigned!=g.handle)return failure("group commander not in own role pool or backlink mismatch");handle=found->handle;}
        out<<"{\"army_handle\":\"0x"<<std::hex<<g.handle<<"\",\"leader_handle\":";if(handle)out<<"\"0x"<<handle<<'"';else out<<"null";out<<std::dec<<'}';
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
    if (!GetModuleFileNameW(nullptr, path, 32768) || iron::sidecar::hash_file(path) !=
        "bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037") return 12;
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
    if (!iron::sidecar::pin(image, 0x10298f6, "e8757ac3ff488bd848899db800000048") ||
        !iron::sidecar::pin(image, 0x1029905, "488d95b8000000498d8fa8000000e808") ||
        !iron::sidecar::pin(image, 0x1023b8f, "488b014883c4305bc3cccccccccccccc") ||
        !iron::sidecar::pin(image, 0xc7b460, "488987480f0000488bcb48837b20000f") ||
        !iron::sidecar::pin(image, 0xc6ad70, "48895c2410488974241848897c242055") ||
        !iron::sidecar::pin(image, 0x34c290, "488b8188000000c3cccccccccccccccc") ||
        !iron::sidecar::pin(image, 0x18db43e, "488d8b20010000e846c232ff488bf045") ||
        !iron::sidecar::pin(image, 0x2574ba0, "48f7da488bc1488911c3cccccccccccc") ||
        !iron::sidecar::pin(image, 0x117045b, "488d05e6668901488901488951084883")) return 14;
    return add("native_army_commanders_read_exp_v16", callback);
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
