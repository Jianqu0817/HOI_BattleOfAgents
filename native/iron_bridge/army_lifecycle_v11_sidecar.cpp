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
template<class T> bool integer(std::string_view s,T& out,int base=10) {
    if(base==16) {if(!s.starts_with("0x"))return false;s.remove_prefix(2);}
    const auto r=std::from_chars(s.data(),s.data()+s.size(),out,base);return !s.empty()&&r.ec==std::errc{}&&r.ptr==s.data()+s.size();
}
bool handle(std::string_view s,std::uint64_t& out) { return integer(s,out,16)&&out&&(out>>32); }
bool tag(std::string_view s) {return s.size()==3&&s.find_first_not_of("ABCDEFGHIJKLMNOPQRSTUVWXYZ")==s.npos;}
std::string failure(std::string_view e) {return "{\"ok\":false,\"posted\":false,\"effect_verified\":false,\"error\":\""+std::string(e)+"\"}";}
bool equal(const iron::NativeArmyHierarchy& a,const iron::NativeArmyHierarchy& b,std::string_view country) {
    if(iron::native_army_hierarchy_json(a,country)!=iron::native_army_hierarchy_json(b,country)||
        a.membership.country!=b.membership.country||a.membership.played!=b.membership.played||
        a.membership.units.size()!=b.membership.units.size())return false;
    for(std::size_t i=0;i<a.membership.units.size();++i){const auto& x=a.membership.units[i];const auto& y=b.membership.units[i];
        if(x.handle!=y.handle||x.army_handle!=y.army_handle||x.theatre_handle!=y.theatre_handle)return false;}
    return true;
}
std::string run(std::string_view payload) {
    const auto args=words(payload);
    if(args.size()==1&&args[0]=="status")return "{\"ok\":true,\"operation\":\"native_army_lifecycle_v11\",\"ready\":true,\"abi_ready\":true,\"abi_confirmed\":true,\"experimental\":false,\"normal_command_queue\":true,\"registered_inventory_guards\":true,\"detach_members\":true,\"delete_normal_top_level_army\":true,\"delete_army_group\":false,\"detach_empty_source_auto_deleted\":true,\"live_validated\":true}";
    if(args.size()==2&&args[0]=="list"&&tag(args[1])) {
        iron::NativeArmyHierarchy state;std::string error;
        if(!iron::read_native_army_hierarchy(image,args[1],state,error))return failure(error);
        if(!state.membership.paused)return failure("requires pause");
        return iron::native_army_hierarchy_json(state,args[1]);
    }
    const bool detach=!args.empty()&&(args[0]=="build_detach_members"||args[0]=="post_detach_members");
    const bool deletion=!args.empty()&&(args[0]=="build_delete_army"||args[0]=="post_delete_army");
    const bool post=!args.empty()&&(args[0]=="post_detach_members"||args[0]=="post_delete_army");
    if((!detach&&!deletion)||args.size()<7||!tag(args[2]))return failure("expected status, list, or guarded detach/delete action");
    int date{},unit_count{},group_count{},member_count{};std::uint64_t source{};
    if(!integer(args[1],date)||date<=0||!integer(args[3],unit_count)||unit_count<0||
        !integer(args[4],group_count)||group_count<0||!handle(args[5],source)||
        static_cast<std::uint32_t>(source)!=53||!integer(args[6],member_count)||member_count<0||member_count>10000||
        args.size()<7+static_cast<std::size_t>(member_count))return failure("invalid lifecycle guards");
    iron::NativeArmyHierarchy before;std::string error;
    if(!iron::read_native_army_hierarchy(image,args[2],before,error))return failure(error);
    if(!before.membership.paused||before.membership.date_raw!=date||
        before.membership.units.size()!=static_cast<std::size_t>(unit_count)||before.groups.size()!=static_cast<std::size_t>(group_count))
        return failure("captured paused date or complete unit/group inventory changed");
    const auto found=std::find_if(before.groups.begin(),before.groups.end(),[&](const auto& g){return g.handle==source;});
    if(found==before.groups.end()||found->army_group||found->parent_handle||!found->child_handles.empty())
        return failure("source must be a registered normal top-level army");
    std::vector<std::uint64_t> expected;
    for(int i=0;i<member_count;++i){std::uint64_t h{};if(!handle(args[7+i],h))return failure("invalid expected member handle");expected.push_back(h);}
    std::sort(expected.begin(),expected.end());
    if(expected!=found->member_handles)return failure("complete source membership changed");
    std::vector<std::uint64_t> selected;
    std::size_t cursor=7+static_cast<std::size_t>(member_count);
    if(detach) {
        int count{};if(cursor>=args.size()||!integer(args[cursor++],count)||count<=0||
            args.size()!=cursor+static_cast<std::size_t>(count))return failure("detach requires selected count and exact native handles");
        std::unordered_set<std::uint64_t> unique;
        for(int i=0;i<count;++i){std::uint64_t h{};if(!handle(args[cursor++],h)||!unique.insert(h).second||
            !std::binary_search(expected.begin(),expected.end(),h))return failure("selected member is duplicate or not in source army");selected.push_back(h);}
    } else {if(args.size()!=cursor)return failure("delete accepts only exact source membership guards");selected=expected;}
    using Allocate=void* (__fastcall*)(std::size_t);using Destroy=void* (__fastcall*)(void*,unsigned);
    const auto object=reinterpret_cast<A>(reinterpret_cast<Allocate>(image+0x25a01dc)(detach?0x50:0x30));
    if(!object)return failure("native allocation failed");
    const auto destroy=reinterpret_cast<Destroy>(image+(detach?0x13e06d0:0x244930));
    if(detach) {
        // 18cb040 consumes CArmy* and extracts each native handle at +0x18.
        // Passing the handle itself (v9) crashed at 18cb260 [rbx+0x18].
        std::vector<A> selected_units;
        for (const auto h : selected) {
            const auto unit = std::find_if(before.membership.units.begin(), before.membership.units.end(),
                [&](const auto& value) { return value.handle == h; });
            if (unit == before.membership.units.end()) {
                return failure("selected CArmy pointer absent");
            }
            selected_units.push_back(unit->pointer);
        }
        struct Array {const A* data;int capacity,count;void* allocator;} input{selected_units.data(),static_cast<int>(selected_units.size()),static_cast<int>(selected_units.size()),nullptr};
        using Ctor=void* (__fastcall*)(void*,const Array*,void*,unsigned char,unsigned char);
        reinterpret_cast<Ctor>(image+0x18cb040)(reinterpret_cast<void*>(object),&input,reinterpret_cast<void*>(found->pointer),1,0);
    } else {
        using Ctor=void* (__fastcall*)(void*,void*);
        reinterpret_cast<Ctor>(image+0x18c6f30)(reinterpret_cast<void*>(object),reinterpret_cast<void*>(found->pointer));
    }
    A vt{},data{},allocator{};std::uint64_t command_source{};int count{},capacity{};unsigned char remove{},parent{};
    bool verified=read(object,vt)&&vt==image+(detach?0x2a84da0:0x2a84620);
    if(detach) {
        verified=verified&&read(object+0x28,data)&&data&&read(object+0x30,capacity)&&read(object+0x34,count)&&
            count==static_cast<int>(selected.size())&&capacity>=count&&read(object+0x38,allocator)&&allocator&&
            read(object+0x40,command_source)&&command_source==source&&read(object+0x48,remove)&&remove==1&&
            read(object+0x49,parent)&&parent==0;
        for(std::size_t i=0;verified&&i<selected.size();++i){std::uint64_t h{};verified=read(data+i*8,h)&&h==selected[i];}
    } else verified=verified&&read(object+0x28,command_source)&&command_source==source;
    if(!verified){destroy(reinterpret_cast<void*>(object),1);return failure("normal lifecycle constructor fields failed verification");}
    using Can=bool (__fastcall*)(void*);
    const bool can=reinterpret_cast<Can>(image+(detach?0x18e0240:0x18de370))(reinterpret_cast<void*>(object));
    bool posted{},accepted{},effect{};std::string readback_error;
    if(!post||!can)destroy(reinterpret_cast<void*>(object),1);
    else {
        iron::NativeArmyHierarchy fresh;
        if(!iron::read_native_army_hierarchy(image,args[2],fresh,error)||!equal(before,fresh,args[2])) {
            destroy(reinterpret_cast<void*>(object),1);return failure("complete hierarchy changed before normal Post");
        }
        A idler{};if(!read(image+0x33ddb10,idler)||!idler){destroy(reinterpret_cast<void*>(object),1);return failure("idler unavailable");}
        using GetQueue=void* (__fastcall*)(void*);using Post=bool (__fastcall*)(void*,void*,unsigned char);
        const auto queue=reinterpret_cast<GetQueue>(image+0xb8e400)(reinterpret_cast<void*>(idler));
        if(!queue){destroy(reinterpret_cast<void*>(object),1);return failure("normal queue unavailable");}
        posted=true;accepted=reinterpret_cast<Post>(image+0x22c4250)(queue,reinterpret_cast<void*>(object),0);
        if(accepted) {
            auto desired=before;
            std::unordered_set<std::uint64_t> selected_set(selected.begin(),selected.end());
            for(auto& u:desired.membership.units)if(selected_set.contains(u.handle))u.army_handle=0;
            const bool remove_group=deletion||selected.size()==expected.size();
            if(remove_group) {
                desired.groups.erase(std::remove_if(desired.groups.begin(),desired.groups.end(),[&](const auto& g){return g.handle==source;}),desired.groups.end());
                for(auto& t:desired.theatres)t.registered_group_handles.erase(std::remove(t.registered_group_handles.begin(),t.registered_group_handles.end(),source),t.registered_group_handles.end());
            } else {
                auto& members=std::find_if(desired.groups.begin(),desired.groups.end(),[&](const auto& g){return g.handle==source;})->member_handles;
                members.erase(std::remove_if(members.begin(),members.end(),[&](auto h){return selected_set.contains(h);}),members.end());
            }
            iron::NativeArmyHierarchy after;
            if(iron::read_native_army_hierarchy(image,args[2],after,readback_error))effect=equal(desired,after,args[2]);
        }
    }
    std::ostringstream out;
    out<<"{\"ok\":"<<((verified&&can&&(!post||accepted))?"true":"false")
        <<",\"operation\":\"native_army_lifecycle_v11\",\"ready\":true,\"abi_ready\":true,\"abi_confirmed\":true,\"kind\":\""<<(detach?"detach_army_members":"delete_normal_top_level_army")
        <<"\",\"constructed_verified\":true,\"can_execute\":"<<(can?"true":"false")
        <<",\"posted\":"<<(posted?"true":"false")<<",\"queue_accepted\":"<<(accepted?"true":"false")
        <<",\"effect_verified\":"<<(effect?"true":"false")<<",\"readback_required\":"<<(post?"true":"false")
        <<",\"source_army_handle\":\"0x"<<std::hex<<source<<std::dec<<"\",\"empty_source_auto_deleted\":true"
        <<",\"before_registered_group_count\":"<<before.groups.size()<<",\"selected_member_count\":"<<selected.size();
    if(!can)out<<",\"error\":\"normal native CanExecute rejected lifecycle action\"";
    if(!readback_error.empty())out<<",\"readback_error\":\""<<readback_error<<"\"";
    out<<'}';return out.str();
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
    if (!iron::sidecar::pin(image, 0x18cb1d0, "498b0424488b1ce8") ||
        !iron::sidecar::pin(image, 0x18cb260, "488b4318488904d1") ||
        !iron::sidecar::pin(image, 0x18cb040, "48895c241048894c240855565741544155415641") ||
        !iron::sidecar::pin(image, 0x18e0240, "40534883ec20488d5940488bcbe8feaf2dff84c0") ||
        !iron::sidecar::pin(image, 0x18db0c0, "48895c2410574883ec20488bf94883c140833900") ||
        !iron::sidecar::pin(image, 0x18e7880, "48896c24185741544155415641574883ec30448b6134") ||
        !iron::sidecar::pin(image, 0x1d976b4, "c64424200041b1014d8bc4488d55c0488bc8e8d53bb3") ||
        !iron::sidecar::pin(image, 0x18c6f30, "48894c2408534883ec30488bd9c6410800c7410cffff") ||
        !iron::sidecar::pin(image, 0x18de370, "40534883ec20488d5928488bcbe8cece2dff84c0744f") ||
        !iron::sidecar::pin(image, 0x18d3370, "4883ec284883c1288339007506837904007478e8e8149b00") ||
        !iron::sidecar::pin(image, 0xc3f949, "e892d00000488b8b880100004885c9740a488b01") ||
        !iron::sidecar::pin(image, 0xc4c9e0, "40534883ec50803d7c398b0200488bd948896c24") ||
        !iron::sidecar::pin(image, 0xf70840, "4883ec284885c9746083795c00755a") ||
        !iron::sidecar::pin(image, 0x13e06d0, "48895c2408574883ec208bfa488bd9488b51284885d27420") ||
        !iron::sidecar::pin(image, 0x244930, "40534883ec20488d0563ab5502488bd9488901f6") ||
        !iron::sidecar::pin(image, 0x25a01dc, "40534883ec20488bd9eb0f") ||
        !iron::sidecar::pin(image, 0xb8e400, "488b8930050000488b0148") ||
        !iron::sidecar::pin(image, 0x22c4250, "48895c2408555657488dac2470ffffff4881ec9001000048")) return 14;
    return add("native_army_lifecycle_v11", callback);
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
