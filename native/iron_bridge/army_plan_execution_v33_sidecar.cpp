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
bool array(A object,A offset,std::vector<A>& out) {
    A data{};int cap{},count{};if(!read(object+offset,data)||!read(object+offset+8,cap)||!read(object+offset+12,count)||count<0||cap<count||count>10000||(count&&!data))return false;
    for(int i=0;i<count;++i){A p{};if(!read(data+i*8,p)||!p)return false;out.push_back(p);}return true;
}
std::string read_run(std::string_view payload) {
    const auto args=words(payload);
    if(args.size()==1&&args[0]=="status")return "{\"ok\":true,\"operation\":\"native_army_plan_execution_v33\",\"ready\":true,\"experimental\":false,\"abi_ready\":true,\"live_validated\":true,\"read_only\":true,\"writes\":false,\"own_registered_group_order_graph\":true}";
    if(args.size()!=2||args[0]!="list"||!tag(args[1]))return failure("expected list TAG; own orders read only");
    iron::NativeArmyHierarchy h;std::string error;if(!iron::read_native_army_hierarchy(image,args[1],h,error))return failure(error);
    if(!h.membership.paused)return failure("requires pause");
    struct Node {int id{};bool executing{};std::vector<int> children,secondary;};
    std::ostringstream out;out<<"{\"ok\":true,\"operation\":\"native_army_plan_execution_v33\",\"country\":\""<<args[1]<<"\",\"date_raw\":"<<h.membership.date_raw<<",\"paused\":true,\"source\":\"own_registered_group_arrays_98_b0_c8_then_order_children_1f8_2d0\",\"front_geography_known\":false,\"groups\":[";
    for(std::size_t gi=0;gi<h.groups.size();++gi){if(gi)out<<',';const auto& g=h.groups[gi];
        std::vector<Node> nodes;std::unordered_set<A> seen,active;std::unordered_set<int> ids;
        auto visit=[&](auto&& self,A p,int& id)->bool {
            A vt{};unsigned char executing{};
            if(active.contains(p)||!read(p,vt)||vt!=image+0x2a026e8||!read(p+0x244,id)||id<=0||!read(p+0x248,executing)||executing>1)return false;
            using Find=void* (__fastcall*)(void*,int);
            if(reinterpret_cast<A>(reinterpret_cast<Find>(image+0xc402a0)(reinterpret_cast<void*>(g.pointer),id))!=p)return false;
            if(seen.contains(p))return true;
            if(!ids.insert(id).second)return false;seen.insert(p);active.insert(p);
            Node node;node.id=id;node.executing=executing==1;
            for(const auto offset:{A{0x1f8},A{0x2d0}}){std::vector<A> children;if(!array(p,offset,children))return false;
                for(A child:children){int child_id{};if(!self(self,child,child_id))return false;(offset==0x1f8?node.children:node.secondary).push_back(child_id);}}
            active.erase(p);nodes.push_back(node);return true;
        };
        std::vector<std::vector<int>> roots;
        for(const auto offset:{A{0x98},A{0xb0},A{0xc8}}){std::vector<A> ptrs;std::vector<int> root_ids;if(!array(g.pointer,offset,ptrs))return failure("own group order array invalid");
            for(A p:ptrs){int id{};if(!visit(visit,p,id))return failure("own order graph identity resolver or cycle invalid");root_ids.push_back(id);}roots.push_back(root_ids);}
        auto numbers=[&](const auto& values){out<<'[';bool first=true;for(auto v:values){if(!first)out<<',';first=false;out<<v;}out<<']';};
        out<<"{\"army_handle\":\"0x"<<std::hex<<g.handle<<std::dec<<"\",\"root_ids_98\":";numbers(roots[0]);out<<",\"root_ids_b0\":";numbers(roots[1]);out<<",\"root_ids_c8\":";numbers(roots[2]);out<<",\"orders\":[";
        std::sort(nodes.begin(),nodes.end(),[](const auto& a,const auto& b){return a.id<b.id;});
        for(std::size_t i=0;i<nodes.size();++i){if(i)out<<',';out<<"{\"order_id\":"<<nodes[i].id<<",\"executing\":"<<(nodes[i].executing?"true":"false")<<",\"child_order_ids\":";numbers(nodes[i].children);out<<",\"secondary_child_order_ids\":";numbers(nodes[i].secondary);out<<'}';}
        out<<"]}";
    }
    out<<"]}";return out.str();
}
template<class T> bool number(std::string_view s,T& out,int base=10) {
    if(base==16){if(!s.starts_with("0x"))return false;s.remove_prefix(2);}
    auto r=std::from_chars(s.data(),s.data()+s.size(),out,base);return !s.empty()&&r.ec==std::errc{}&&r.ptr==s.data()+s.size();
}
std::string run(std::string_view payload) {
    if(payload=="status")return "{\"ok\":true,\"operation\":\"native_army_plan_execution_v33\",\"ready\":true,\"experimental\":false,\"abi_ready\":true,\"live_validated\":true,\"normal_command_queue\":true,\"set_all_leaf_plan_execution\":true,\"requires_unparented_ordinary_army\":true,\"front_geography_known\":false}";
    if(payload.starts_with("list "))return read_run(payload);
    const auto args=words(payload);const bool post=!args.empty()&&args[0]=="post_set_plan_execution";
    int date{},unit_count{},group_count{},order_count{},wanted{};std::uint64_t group_handle{};
    if(args.size()<10||(!post&&args[0]!="build_set_plan_execution")||!number(args[1],date)||date<=0||!tag(args[2])||
       !number(args[3],unit_count)||unit_count<0||!number(args[4],group_count)||group_count<0||!number(args[5],group_handle,16)||!group_handle||
       !number(args[6],order_count)||order_count<1||order_count>10000||args.size()!=8+static_cast<std::size_t>(order_count)*2||!number(args.back(),wanted)||(wanted!=0&&wanted!=1))return failure("expected guarded whole-army leaf execution");
    iron::NativeArmyHierarchy before;std::string error;
    if(!iron::read_native_army_hierarchy(image,args[2],before,error))return failure(error);
    if(!before.membership.paused||before.membership.date_raw!=date||before.membership.units.size()!=static_cast<std::size_t>(unit_count)||before.groups.size()!=static_cast<std::size_t>(group_count))return failure("captured date or inventory changed");
    const auto group=std::find_if(before.groups.begin(),before.groups.end(),[&](const auto& g){return g.handle==group_handle;});
    if(group==before.groups.end()||group->army_group||group->parent_handle)return failure("requires an unparented ordinary army");
    const auto baseline=read_run("list "+std::string(args[2]));if(!baseline.starts_with("{\"ok\":true"))return baseline;
    std::vector<std::pair<int,int>> actual,expected;std::unordered_set<A> seen;
    for(A offset:{A{0x98},A{0xb0},A{0xc8}}){std::vector<A> roots;if(!array(group->pointer,offset,roots))return failure("own army orders invalid");
        for(A root:roots){if(!seen.insert(root).second)continue;int id{};unsigned char active{};A owner{};std::vector<A> first,second;
            if(!read(root+0x244,id)||!read(root+0x248,active)||active>1||!read(root+0x38,owner)||owner!=group->pointer||!array(root,0x1f8,first)||!array(root,0x2d0,second)||!first.empty()||!second.empty())return failure("requires own leaf plans with no inherited or child execution effects");
            actual.emplace_back(id,active);}}
    for(int i=0;i<order_count;++i){int id{},active{};if(!number(args[7+i*2],id)||id<1||!number(args[8+i*2],active)||(active!=0&&active!=1))return failure("invalid full order flags");expected.emplace_back(id,active);}
    std::sort(actual.begin(),actual.end());std::sort(expected.begin(),expected.end());
    if(actual!=expected||std::adjacent_find(expected.begin(),expected.end(),[](auto a,auto b){return a.first==b.first;})!=expected.end())return failure("complete own leaf-plan flags changed");
    if(std::all_of(actual.begin(),actual.end(),[&](auto row){return row.second==wanted;}))return failure("plan execution already matches");
    auto desired=baseline;
    for(auto row:expected){const auto old="\"order_id\":"+std::to_string(row.first)+",\"executing\":"+(row.second?"true":"false");
        const auto change="\"order_id\":"+std::to_string(row.first)+",\"executing\":"+(wanted?"true":"false");
        const auto at=desired.find(old);if(at==desired.npos||desired.find(old,at+old.size())!=desired.npos)return failure("ambiguous execution identity across groups");desired.replace(at,old.size(),change);}
    using Allocate=void* (__fastcall*)(std::size_t);using Destroy=void* (__fastcall*)(void*,unsigned);
    A object=reinterpret_cast<A>(reinterpret_cast<Allocate>(image+0x25a01dc)(0x38));if(!object)return failure("native allocation failed");
    using Ctor=void* (__fastcall*)(void*,void*,int,unsigned char,unsigned char);
    reinterpret_cast<Ctor>(image+0x18c8c50)(reinterpret_cast<void*>(object),reinterpret_cast<void*>(group->pointer),0,static_cast<unsigned char>(wanted),0);
    const auto destroy=reinterpret_cast<Destroy>(image+0xe220f0);A vt{};std::uint64_t cmd_group{};int order_id{};unsigned char enabled{},children{};
    bool verified=read(object,vt)&&vt==image+0x2a85d60&&read(object+0x28,cmd_group)&&cmd_group==group_handle&&read(object+0x30,order_id)&&order_id==0&&
        read(object+0x34,enabled)&&enabled==wanted&&read(object+0x35,children)&&children==0;
    if(!verified){destroy(reinterpret_cast<void*>(object),1);return failure("normal plan execution constructor fields mismatch");}
    using Can=bool (__fastcall*)(void*);const bool can=reinterpret_cast<Can>(image+0x18defb0)(reinterpret_cast<void*>(object));
    if(baseline!=read_run("list "+std::string(args[2]))){destroy(reinterpret_cast<void*>(object),1);return failure("own plan graph changed during construct/Can");}
    bool accepted{},effect{};
    if(!post||!can)destroy(reinterpret_cast<void*>(object),1);
    else {
        A idler{};if(!read(image+0x33ddb10,idler)||!idler){destroy(reinterpret_cast<void*>(object),1);return failure("idler unavailable");}
        using Queue=void* (__fastcall*)(void*);using Post=bool (__fastcall*)(void*,void*,unsigned char);const auto queue=reinterpret_cast<Queue>(image+0xb8e400)(reinterpret_cast<void*>(idler));
        if(!queue){destroy(reinterpret_cast<void*>(object),1);return failure("queue unavailable");}
        accepted=reinterpret_cast<Post>(image+0x22c4250)(queue,reinterpret_cast<void*>(object),0);
        if(accepted){iron::NativeArmyHierarchy after;effect=read_run("list "+std::string(args[2]))==desired&&iron::read_native_army_hierarchy(image,args[2],after,error)&&iron::native_army_hierarchy_json(before,args[2])==iron::native_army_hierarchy_json(after,args[2]);}
    }
    std::ostringstream out;out<<"{\"ok\":"<<((can&&(!post||accepted))?"true":"false")<<",\"operation\":\"native_army_plan_execution_v33\",\"ready\":true,\"constructed_verified\":true,\"can_execute\":"<<(can?"true":"false")
      <<",\"posted\":"<<((post&&can)?"true":"false")<<",\"queue_accepted\":"<<(accepted?"true":"false")<<",\"effect_verified\":"<<(effect?"true":"false")<<",\"verified_field\":\"whole_own_leaf_plan_execution_flags\",\"troops_moved_verified\":false}";return out.str();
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
    if (!iron::sidecar::pin(image, 0x10ad8f0, "48895c2418488974242048894c240857") ||
        !iron::sidecar::pin(image, 0x10af270, "48895c2420554883ec208bea488bd93b") ||
        !iron::sidecar::pin(image, 0xc402a0, "48895c240848896c2410488974241857") ||
        !iron::sidecar::pin(image, 0xc402d0, "488b83980000008bd5488b0c06e88eef") ||
        !iron::sidecar::pin(image, 0xc40310, "488b83b00000008bd5488b0c06e84eef") ||
        !iron::sidecar::pin(image, 0xc40341, "488b83c80000008bd5488b0c06e81def") ||
        !iron::sidecar::pin(image, 0x10cd510, "48895c24205556574154415541564157")) return 14;
    if (!iron::sidecar::pin(image, 0xfcf5d0, "48895c240848896c2410488974241857") ||
        !iron::sidecar::pin(image, 0xfcf617, "40887c2420440fb6ce4533c0488b5424") ||
        !iron::sidecar::pin(image, 0x18c8c50, "48895c2410488974241848894c240857") ||
        !iron::sidecar::pin(image, 0x18defb0, "48895c2408574883ec20488bf94883c1") ||
        !iron::sidecar::pin(image, 0x18d64a0, "48895c24104889742418574883ec2048") ||
        !iron::sidecar::pin(image, 0x18e5d50, "48895c24185556574883ec20488b9998") ||
        !iron::sidecar::pin(image, 0xe220f0, "40534883ec20488d05a3d39701488bd9") ||
        !iron::sidecar::pin(image, 0x25a01dc, "40534883ec20488bd9eb0f488bcbe89d") ||
        !iron::sidecar::pin(image, 0xb8e400, "488b8930050000488b0148ffa0880000") ||
        !iron::sidecar::pin(image, 0x22c4250, "48895c2408555657488dac2470ffffff")) return 15;
    return add("native_army_plan_execution_v33", callback);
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
