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
    if(args.size()==1&&args[0]=="status") return "{\"ok\":true,\"operation\":\"native_army_tree_delete_exp_v20\",\"ready\":false,\"experimental\":true,\"normal_command_queue\":true,\"delete_army_group\":true,\"requires_no_parent_commander_or_plans\":true,\"live_validated\":false}";
    if(args.size()==2&&args[0]=="list"&&tag(args[1])) {
        iron::NativeArmyHierarchy value;std::string error;
        if(!iron::read_native_army_hierarchy(image,args[1],value,error))return failure(error);
        if(!value.membership.paused)return failure("requires pause");
        return iron::native_army_hierarchy_json(value,args[1]);
    }
    const bool post=!args.empty()&&args[0]=="post_delete_army_group";
    if(args.size()<7||(!post&&args[0]!="build_delete_army_group")||!tag(args[2]))return failure("expected guarded delete_army_group");
    int date{},unit_count{},group_count{},selected_count{};std::uint64_t theatre{};
    if(!integer(args[1],date)||date<=0||!integer(args[3],unit_count)||unit_count<0||
        !integer(args[4],group_count)||group_count<0||!handle(args[5],theatre)||static_cast<unsigned>(theatre)!=53||
        !integer(args[6],selected_count)||selected_count<0||selected_count>group_count)return failure("invalid tree guards");
    iron::NativeArmyHierarchy before;std::string error;
    if(!iron::read_native_army_hierarchy(image,args[2],before,error))return failure(error);
    if(!before.membership.paused||before.membership.date_raw!=date||before.membership.units.size()!=static_cast<std::size_t>(unit_count)||before.groups.size()!=static_cast<std::size_t>(group_count))return failure("captured date or inventory changed");
    const auto source=std::find_if(before.groups.begin(),before.groups.end(),[&](const auto& g){return g.handle==theatre;});
    if(source==before.groups.end()||!source->army_group||source->parent_handle||!source->member_handles.empty()||source->child_handles.size()!=static_cast<std::size_t>(selected_count))return failure("source must be a top-level ArmyGroup with exact children");
    A commander{};int source_orders{};
    if(!read(source->pointer+0x88,commander)||commander||!read(source->pointer+0xa4,source_orders)||source_orders)return failure("delete slice requires uncommanded parent and no parent plans");
    std::vector<std::uint64_t> selected;
    std::vector<A> pointers;std::size_t cursor=7;
    for(int i=0;i<selected_count;++i) {
        std::uint64_t h{};int members{};
        if(cursor+2>args.size()||!handle(args[cursor++],h)||!integer(args[cursor++],members)||members<0||
            cursor+static_cast<std::size_t>(members)>args.size()||std::find(selected.begin(),selected.end(),h)!=selected.end())return failure("invalid selected army guards");
        const auto row=std::find_if(before.groups.begin(),before.groups.end(),[&](const auto& g){return g.handle==h;});
        if(row==before.groups.end()||row->army_group||row->parent_handle!=theatre||!row->child_handles.empty()||row->theatre_handle!=source->theatre_handle)return failure("selected armies must be normal top-level groups in one theatre");
        std::vector<std::uint64_t> expected;
        for(int j=0;j<members;++j){std::uint64_t member{};if(!handle(args[cursor++],member))return failure("invalid expected member");expected.push_back(member);}
        std::sort(expected.begin(),expected.end());
        if(expected!=row->member_handles)return failure("selected army complete membership changed");
        int child_orders{};if(!read(row->pointer+0xa4,child_orders)||child_orders)return failure("child plans require separate lifecycle accounting");
        selected.push_back(h);pointers.push_back(row->pointer);
    }
    if(cursor!=args.size())return failure("extra tree guards");
    auto full_children=selected;std::sort(full_children.begin(),full_children.end());
    if(full_children!=source->child_handles)return failure("full source child list changed");
    using Allocate=void* (__fastcall*)(std::size_t);using Destroy=void* (__fastcall*)(void*,unsigned);
    const auto object=reinterpret_cast<A>(reinterpret_cast<Allocate>(image+0x25a01dc)(0x30));
    if(!object)return failure("native allocation failed");
    using Ctor=void* (__fastcall*)(void*,void*);
    reinterpret_cast<Ctor>(image+0x18c6f30)(reinterpret_cast<void*>(object),reinterpret_cast<void*>(source->pointer));
    const auto destroy=reinterpret_cast<Destroy>(image+0x244930);
    A vt{};std::uint64_t command_source{};
    const bool verified=read(object,vt)&&vt==image+0x2a84620&&read(object+0x28,command_source)&&command_source==theatre;
    if(!verified){destroy(reinterpret_cast<void*>(object),1);return failure("normal delete ArmyGroup constructor fields failed verification");}
    using Can=bool (__fastcall*)(void*);
    const bool can=reinterpret_cast<Can>(image+0x18de370)(reinterpret_cast<void*>(object));
    bool accepted{},effect{};std::string after_json;
    if(!post||!can)destroy(reinterpret_cast<void*>(object),1);
    else {
        iron::NativeArmyHierarchy fresh;
        if(!iron::read_native_army_hierarchy(image,args[2],fresh,error)||!equal(before,fresh,args[2])) {
            destroy(reinterpret_cast<void*>(object),1);return failure("complete hierarchy changed before normal Post");
        }
        A idler{};
        if(!read(image+0x33ddb10,idler)||!idler){destroy(reinterpret_cast<void*>(object),1);return failure("idler unavailable");}
        using Queue=void* (__fastcall*)(void*);using Post=bool (__fastcall*)(void*,void*,unsigned char);
        const auto queue=reinterpret_cast<Queue>(image+0xb8e400)(reinterpret_cast<void*>(idler));
        if(!queue){destroy(reinterpret_cast<void*>(object),1);return failure("normal queue unavailable");}
        accepted=reinterpret_cast<Post>(image+0x22c4250)(queue,reinterpret_cast<void*>(object),0);
        if(accepted) {
            iron::NativeArmyHierarchy after;
            if(iron::read_native_army_hierarchy(image,args[2],after,error)) {
                after_json=iron::native_army_hierarchy_json(after,args[2]);
                auto desired=before;
                desired.groups.erase(std::remove_if(desired.groups.begin(),desired.groups.end(),[&](const auto& g){return g.handle==theatre;}),desired.groups.end());
                for(auto& g:desired.groups)if(std::find(selected.begin(),selected.end(),g.handle)!=selected.end())g.parent_handle=0;
                for(auto& t:desired.theatres)t.registered_group_handles.erase(std::remove(t.registered_group_handles.begin(),t.registered_group_handles.end(),theatre),t.registered_group_handles.end());
                effect=equal(desired,after,args[2]);
            }
        }
    }
    std::ostringstream out;
    out<<"{\"ok\":"<<((can&&(!post||accepted))?"true":"false")<<",\"operation\":\"native_army_tree_delete_exp_v20\",\"ready\":false,\"experimental\":true,\"constructed_verified\":true,\"can_execute\":"<<(can?"true":"false")
       <<",\"posted\":"<<((post&&can)?"true":"false")<<",\"queue_accepted\":"<<(accepted?"true":"false")<<",\"effect_verified\":"<<(effect?"true":"false")<<",\"source_group_handle\":\"0x"<<std::hex<<theatre<<std::dec<<'"';
    if(!after_json.empty())out<<",\"after\":"<<after_json;
    out<<'}';return out.str();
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
    if (!iron::sidecar::pin(image, 0x18c6f30, "48894c2408534883ec30488bd9c64108") ||
        !iron::sidecar::pin(image, 0x18de370, "40534883ec20488d5928488bcbe8cece") ||
        !iron::sidecar::pin(image, 0x18d3370, "4883ec284883c1288339007506837904") ||
        !iron::sidecar::pin(image, 0x18d339b, "807839007427488bc84889442430e802") ||
        !iron::sidecar::pin(image, 0xc497b0, "48895c241048896c2418488974242057") ||
        !iron::sidecar::pin(image, 0xc49820, "488b9d30020000488b1cf3488b8bb801") ||
        !iron::sidecar::pin(image, 0x244930, "40534883ec20488d0563ab5502488bd9") ||
        !iron::sidecar::pin(image, 0x25a01dc, "40534883ec20488bd9eb0f488bcbe89d") ||
        !iron::sidecar::pin(image, 0xb8e400, "488b8930050000488b0148ffa0880000") ||
        !iron::sidecar::pin(image, 0x22c4250, "48895c2408555657488dac2470ffffff")) return 14;
    return add("native_army_tree_delete_exp_v20", callback);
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
