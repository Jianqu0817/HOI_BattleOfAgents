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
bool read_array(A object,A offset,std::size_t stride,std::vector<A>& rows) {
    A data{};int capacity{},count{};
    if(!read(object+offset,data)||!read(object+offset+8,capacity)||!read(object+offset+12,count)||count<0||capacity<count||count>10000||(count&&!data))return false;
    for(int i=0;i<count;++i)rows.push_back(data+i*stride);return true;
}
std::string list_run(std::string_view payload) {
    const auto args=words(payload);
    if(args.size()==1&&args[0]=="status")return "{\"ok\":true,\"operation\":\"native_army_commanders_v21\",\"ready\":true,\"abi_ready\":true,\"abi_confirmed\":true,\"experimental\":false,\"read_only\":true,\"writes\":false,\"own_character_role_pool\":true,\"normal_assignment_quote\":true}";
    if(args.size()!=2||args[0]!="list"||!tag(args[1]))return failure("expected list TAG; read-only commanders");
    iron::NativeArmyHierarchy hierarchy;std::string error;
    if(!iron::read_native_army_hierarchy(image,args[1],hierarchy,error))return failure(error);
    if(!hierarchy.membership.paused)return failure("requires pause");
    A state{},table{},country{},manager{},owner{},vt{};std::int64_t cp{};
    if(!read(image+0x33dd6b0,state)||!read(state+0x310,table)||!read(table+hierarchy.membership.country*8,country)||
        !read(country+0xff0,manager)||!manager||!read(manager,vt)||vt!=image+0x2a06b48||!read(manager+8,owner)||owner!=country||!read(country+0x1f0,cp))return failure("own character manager identity invalid");
    struct Leader {std::uint64_t character{},handle{},assigned{};A pointer{};unsigned char visible{};bool gui_available{};std::int64_t quote{};};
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
        using Available=bool (__fastcall*)(void*);
        row.gui_available=reinterpret_cast<Available>(image+0xc677b0)(reinterpret_cast<void*>(leader))&&row.quote<=cp;
        row.pointer=leader;leaders.push_back(row);
    }
    std::vector<A> active_cells;if(!read_array(manager,0x70,8,active_cells))return failure("normal own ArmyLeader array invalid");
    std::unordered_set<A> active;
    for(A cell:active_cells){A value{};if(!read(cell,value)||!value||!active.insert(value).second)return failure("normal own ArmyLeader array duplicate or null");}
    if(active.size()!=leaders.size()||std::any_of(leaders.begin(),leaders.end(),[&](const auto& r){return !active.contains(r.pointer);}))return failure("own role pool differs from normal army leader array");
    std::ostringstream out;out<<"{\"ok\":true,\"operation\":\"native_army_commanders_v21\",\"country\":\""<<args[1]<<"\",\"date_raw\":"<<hierarchy.membership.date_raw
        <<",\"paused\":true,\"command_power_raw\":"<<cp<<",\"fixed_point_scale\":100000,\"candidate_source\":\"own_country_characters_army_leaders_0x70_with_character_role_binding\",\"availability_known\":true,\"leaders\":[";
    for(std::size_t i=0;i<leaders.size();++i){if(i)out<<',';const auto& r=leaders[i];
        out<<"{\"character_handle\":\"0x"<<std::hex<<r.character<<"\",\"leader_handle\":\"0x"<<r.handle<<"\",\"assigned_group_handle\":";
        if(r.assigned)out<<"\"0x"<<r.assigned<<'"';else out<<"null";
        out<<std::dec<<",\"status_visible\":"<<(r.visible?"true":"false")<<",\"gui_enabled\":"<<(r.gui_available?"true":"false")<<",\"assignment_cost_raw\":"<<r.quote<<",\"assignment_cp_delta_raw\":"<<-r.quote<<'}';
    }
    out<<"],\"groups\":[";
    for(std::size_t i=0;i<hierarchy.groups.size();++i){if(i)out<<',';const auto& g=hierarchy.groups[i];A leader{};std::uint64_t handle{};
        if(!read(g.pointer+0x88,leader))return failure("group commander getter field unavailable");
        if(leader){const auto found=std::find_if(leaders.begin(),leaders.end(),[&](const auto& r){return r.pointer==leader;});if(found==leaders.end()||found->assigned!=g.handle)return failure("group commander not in own role pool or backlink mismatch");handle=found->handle;}
        out<<"{\"army_handle\":\"0x"<<std::hex<<g.handle<<"\",\"leader_handle\":";if(handle)out<<"\"0x"<<handle<<'"';else out<<"null";out<<std::dec<<'}';
    }
    out<<"]}";return out.str();
}
template<class T> bool number(std::string_view s,T& out,int base=10) {
    if(base==16){if(!s.starts_with("0x"))return false;s.remove_prefix(2);}
    const auto r=std::from_chars(s.data(),s.data()+s.size(),out,base);return !s.empty()&&r.ec==std::errc{}&&r.ptr==s.data()+s.size();
}
std::string run(std::string_view payload) {
    if(payload=="status")return "{\"ok\":true,\"operation\":\"native_army_commanders_v21\",\"ready\":true,\"abi_ready\":true,\"abi_confirmed\":true,\"experimental\":false,\"normal_command_queue\":true,\"set_normal_army_commander\":true,\"normal_gui_row_gate\":true,\"live_validated\":true,\"ordinary_army_only\":true,\"positive_fee_live_validated\":false}";
    if(payload.starts_with("list "))return list_run(payload);
    const auto args=words(payload);const bool post=!args.empty()&&args[0]=="post_set_commander";int date{};std::int64_t expected_cp{},expected_quote{};std::uint64_t group_handle{},old_handle{},new_handle{};
    if(args.size()!=8||(!post&&args[0]!="build_set_commander")||!number(args[1],date)||date<=0||!tag(args[2])||!number(args[3],group_handle,16)||!group_handle||
        !number(args[4],old_handle,16)||!number(args[5],new_handle,16)||new_handle==old_handle||!number(args[6],expected_cp)||!number(args[7],expected_quote)||expected_quote<0)return failure("expected guarded set_commander DATE TAG GROUP OLD NEW CP COST");
    const auto baseline=list_run("list "+std::string(args[2]));
    if(!baseline.starts_with("{\"ok\":true"))return baseline;
    iron::NativeArmyHierarchy hierarchy;std::string error;if(!iron::read_native_army_hierarchy(image,args[2],hierarchy,error))return failure(error);
    if(hierarchy.membership.date_raw!=date)return failure("captured commander date changed");
    const auto group=std::find_if(hierarchy.groups.begin(),hierarchy.groups.end(),[&](const auto& g){return g.handle==group_handle;});
    if(group==hierarchy.groups.end()||group->army_group)return failure("target must be an own ordinary army");
    using Special=bool (__fastcall*)(void*);
    if(reinterpret_cast<Special>(image+0xc479f0)(reinterpret_cast<void*>(group->pointer)))return failure("special commander assignment route not enabled");
    A state{},table{},country{},manager{},old{},new_leader{};std::int64_t cp{},quote{};
    if(!read(image+0x33dd6b0,state)||!read(state+0x310,table)||!read(table+hierarchy.membership.country*8,country)||!read(country+0xff0,manager)||
        !read(country+0x1f0,cp)||cp!=expected_cp||!read(group->pointer+0x88,old))return failure("commander CP or group identity changed");
    std::uint64_t actual_old{};if(old&&!read(old+8,actual_old))return failure("current commander unreadable");
    if(actual_old!=old_handle)return failure("current commander changed");
    if(new_handle){
        std::vector<A> statuses;if(!read_array(manager,0x10,16,statuses))return failure("own status pool unavailable");
        for(A status:statuses){A character{},candidate{};std::uint64_t h{};if(!read(status,character)||!read(character+0xa8,candidate))return failure("candidate role pool changed");
            if(candidate&&read(candidate+8,h)&&h==new_handle){A candidate_vt{};if(!read(candidate,candidate_vt)||candidate_vt!=image+0x29d2648)return failure("target is not an own army commander role");if(new_leader)return failure("duplicate candidate binding");new_leader=candidate;}}
        if(!new_leader)return failure("new commander absent from own army role pool");
        using Quote=void* (__fastcall*)(void*,std::int64_t*,void*);reinterpret_cast<Quote>(image+0xc6ad70)(reinterpret_cast<void*>(new_leader),&quote,nullptr);
    }
    if(new_leader){std::uint64_t assigned{};unsigned char special{};
        if(!read(new_leader+0x1048,assigned)||assigned||!read(new_leader+0x1068,special)||special)return failure("new commander must be unassigned with normal assignment route");}
    if(new_leader){using Available=bool (__fastcall*)(void*);if(!reinterpret_cast<Available>(image+0xc677b0)(reinterpret_cast<void*>(new_leader)))return failure("normal GUI commander row availability rejected");}
    if(quote!=expected_quote||cp<quote)return failure("native quote changed or insufficient CP");
    auto bindings=[&](std::vector<std::pair<std::uint64_t,std::uint64_t>>& leaders,std::vector<std::pair<std::uint64_t,std::uint64_t>>& groups)->bool {
        std::vector<A> rows;if(!read_array(manager,0x10,16,rows))return false;
        for(A row:rows){A character{},candidate{},vt{};std::uint64_t h{},parent{};
            if(!read(row,character)||!read(character+0xa8,candidate))return false;
            if(!candidate)continue;if(!read(candidate,vt))return false;if(vt!=image+0x29d2648)continue;
            if(!read(candidate+8,h)||!read(candidate+0x1048,parent))return false;leaders.emplace_back(h,parent);}
        for(const auto& g:hierarchy.groups){A leader{};std::uint64_t h{};if(!read(g.pointer+0x88,leader)||(leader&&!read(leader+8,h)))return false;groups.emplace_back(g.handle,h);}
        std::sort(leaders.begin(),leaders.end());std::sort(groups.begin(),groups.end());return true;
    };
    std::vector<std::pair<std::uint64_t,std::uint64_t>> before_leaders,before_groups;
    if(!bindings(before_leaders,before_groups))return failure("complete commander bindings unreadable");
    using Allocate=void* (__fastcall*)(std::size_t);using Destroy=void* (__fastcall*)(void*,unsigned);
    A object=reinterpret_cast<A>(reinterpret_cast<Allocate>(image+0x25a01dc)(0x40));if(!object)return failure("native allocation failed");
    using Ctor=void* (__fastcall*)(void*,void*,void*,unsigned char);
    reinterpret_cast<Ctor>(image+0x18cb980)(reinterpret_cast<void*>(object),reinterpret_cast<void*>(new_leader),reinterpret_cast<void*>(group->pointer),0);
    A vt{};std::uint64_t cmd_leader{},cmd_group{};unsigned char flag{};
    const bool verified=read(object,vt)&&vt==image+0x2a85e20&&read(object+0x28,cmd_leader)&&cmd_leader==new_handle&&read(object+0x30,cmd_group)&&cmd_group==group_handle&&read(object+0x38,flag)&&flag==0;
    bool can{};if(verified){using Can=bool (__fastcall*)(void*);can=reinterpret_cast<Can>(image+0x18e0540)(reinterpret_cast<void*>(object));}
    const auto destroy=reinterpret_cast<Destroy>(image+0xe22190);
    bool accepted{},effect{};
    const bool unchanged=baseline==list_run("list "+std::string(args[2]));
    if(!verified||!unchanged){destroy(reinterpret_cast<void*>(object),1);return failure("normal command fields or unchanged snapshot failed");}
    if(!post||!can)destroy(reinterpret_cast<void*>(object),1);
    else {
        A idler{};if(!read(image+0x33ddb10,idler)||!idler){destroy(reinterpret_cast<void*>(object),1);return failure("idler unavailable");}
        using Queue=void* (__fastcall*)(void*);using Post=bool (__fastcall*)(void*,void*,unsigned char);
        const auto queue=reinterpret_cast<Queue>(image+0xb8e400)(reinterpret_cast<void*>(idler));
        if(!queue){destroy(reinterpret_cast<void*>(object),1);return failure("normal queue unavailable");}
        accepted=reinterpret_cast<Post>(image+0x22c4250)(queue,reinterpret_cast<void*>(object),0);
        if(accepted){
            auto wanted_leaders=before_leaders,wanted_groups=before_groups;
            for(auto& r:wanted_leaders){if(r.first==old_handle)r.second=0;if(r.first==new_handle)r.second=group_handle;}
            for(auto& r:wanted_groups)if(r.first==group_handle)r.second=new_handle;
            std::vector<std::pair<std::uint64_t,std::uint64_t>> after_leaders,after_groups;
            iron::NativeArmyHierarchy after;std::int64_t after_cp{};
            effect=bindings(after_leaders,after_groups)&&wanted_leaders==after_leaders&&wanted_groups==after_groups&&
                read(country+0x1f0,after_cp)&&after_cp==cp-quote&&
                iron::read_native_army_hierarchy(image,args[2],after,error)&&iron::native_army_hierarchy_json(after,args[2])==iron::native_army_hierarchy_json(hierarchy,args[2]);
        }
    }
    std::ostringstream out;out<<"{\"ok\":"<<((can&&(!post||accepted))?"true":"false")<<",\"operation\":\"native_army_commanders_v21\",\"ready\":true,\"abi_ready\":true,\"abi_confirmed\":true,\"experimental\":false,\"constructed_verified\":true,\"can_execute\":"<<(can?"true":"false")
        <<",\"posted\":"<<((post&&can)?"true":"false")<<",\"queue_accepted\":"<<(accepted?"true":"false")<<",\"effect_verified\":"<<(effect?"true":"false")
        <<",\"assignment_cost_raw\":"<<quote<<",\"expected_command_power_after_raw\":"<<cp-quote<<",\"independent_readback_required\":true}";return out.str();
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
    if (!iron::sidecar::pin(image, 0x10298f6, "e8757ac3ff488bd848899db800000048") ||
        !iron::sidecar::pin(image, 0x1029905, "488d95b8000000498d8fa8000000e808") ||
        !iron::sidecar::pin(image, 0x1023b8f, "488b014883c4305bc3cccccccccccccc") ||
        !iron::sidecar::pin(image, 0xc7b460, "488987480f0000488bcb48837b20000f") ||
        !iron::sidecar::pin(image, 0xc6ad70, "48895c2410488974241848897c242055") ||
        !iron::sidecar::pin(image, 0x34c290, "488b8188000000c3cccccccccccccccc") ||
        !iron::sidecar::pin(image, 0x18db43e, "488d8b20010000e846c232ff488bf045") ||
        !iron::sidecar::pin(image, 0x2574ba0, "48f7da488bc1488911c3cccccccccccc") ||
        !iron::sidecar::pin(image, 0x117045b, "488d05e6668901488901488951084883")) return 14;
    if (!iron::sidecar::pin(image, 0x18cb980, "48895c2410488974241848894c240857") ||
        !iron::sidecar::pin(image, 0x18e0540, "48895c240848896c2410488974241857") ||
        !iron::sidecar::pin(image, 0x18db330, "48895c2420555657415641574883ec60") ||
        !iron::sidecar::pin(image, 0x1ae8c52, "b940000000e88075ab00488945584885") ||
        !iron::sidecar::pin(image, 0xe22190, "40534883ec20488d0503d39701488bd9") ||
        !iron::sidecar::pin(image, 0x25a01dc, "40534883ec20488bd9eb0f488bcbe89d")) return 15;
    if (!iron::sidecar::pin(image, 0xc479f0, "4883b98800000000750332c0c3488379") ||
        !iron::sidecar::pin(image, 0x18db427, "41b001488bd3488bcfe82b0037ff4885") ||
        !iron::sidecar::pin(image, 0x18db43e, "488d8b20010000e846c232ff488bf045") ||
        !iron::sidecar::pin(image, 0x18db47b, "488d942490000000488bcee825c5e3fe") ||
        !iron::sidecar::pin(image, 0xb8e400, "488b8930050000488b0148ffa0880000") ||
        !iron::sidecar::pin(image, 0x22c4250, "48895c2408555657488dac2470ffffff")) return 16;
    if (!iron::sidecar::pin(image, 0x1b5edc0, "48895c2408574883ec20488b02488bf9") ||
        !iron::sidecar::pin(image, 0x1b5edd6, "ff909800000084c074444533c0488d54") ||
        !iron::sidecar::pin(image, 0x1b5edeb, "e880bf10ff488b8f68060000488bd848") ||
        !iron::sidecar::pin(image, 0x1b5ee0b, "488b88f001000048390b7f0db001488b") ||
        !iron::sidecar::pin(image, 0xc677b0, "48895c2410574883ec20488d99481000") ||
        !iron::sidecar::pin(image, 0xc6780c, "488d8f200100004889742430e8d303fa")) return 17;
    return add("native_army_commanders_v21", callback);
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
