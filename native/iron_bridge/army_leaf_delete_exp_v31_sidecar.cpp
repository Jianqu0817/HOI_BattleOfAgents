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
    if(args.size()==1&&args[0]=="status")return "{\"ok\":true,\"operation\":\"native_army_leaf_delete_exp_v31\",\"ready\":false,\"experimental\":true,\"read_only\":true,\"writes\":false,\"own_registered_group_order_graph\":true}";
    if(args.size()!=2||args[0]!="list"||!tag(args[1]))return failure("expected list TAG; own orders read only");
    iron::NativeArmyHierarchy h;std::string error;if(!iron::read_native_army_hierarchy(image,args[1],h,error))return failure(error);
    if(!h.membership.paused)return failure("requires pause");
    struct Node {int id{},kind{},delete_gate{},section{};bool executing{};std::uint64_t front{};std::int64_t from{},to{};std::vector<std::uint64_t> units;std::vector<int> children,secondary;};
    std::ostringstream out;out<<"{\"ok\":true,\"operation\":\"native_army_leaf_delete_exp_v31\",\"country\":\""<<args[1]<<"\",\"date_raw\":"<<h.membership.date_raw<<",\"paused\":true,\"source\":\"own_registered_group_arrays_98_b0_c8_then_order_children_1f8_2d0\",\"front_reference_and_range_known\":true,\"groups\":[";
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
            A owner{};std::vector<A> assigned;
            if(!read(p+0x38,owner)||owner!=g.pointer||!read(p+0x30,node.kind)||!read(p+0xec,node.delete_gate)||
               !read(p+0x258,node.front)||!read(p+0x260,node.section)||!read(p+0x268,node.from)||!read(p+0x270,node.to)||!array(p,0x210,assigned))return false;
            std::unordered_set<std::uint64_t> unit_ids;
            for(A ptr:assigned){const auto found_unit=std::find_if(h.membership.units.begin(),h.membership.units.end(),[&](const auto& u){return u.pointer+0xb8==ptr;});
                if(found_unit==h.membership.units.end()||!unit_ids.insert(found_unit->handle).second)return false;node.units.push_back(found_unit->handle);}
            std::sort(node.units.begin(),node.units.end());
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
        for(std::size_t i=0;i<nodes.size();++i){if(i)out<<',';out<<"{\"order_id\":"<<nodes[i].id<<",\"executing\":"<<(nodes[i].executing?"true":"false")<<",\"child_order_ids\":";numbers(nodes[i].children);out<<",\"secondary_child_order_ids\":";numbers(nodes[i].secondary);const auto& n=nodes[i];out<<",\"order_type_raw\":"<<n.kind<<",\"delete_gui_gate_raw\":"<<n.delete_gate<<",\"front_handle\":\"0x"<<std::hex<<n.front<<std::dec<<"\",\"section_id\":"<<n.section<<",\"range_from\":"<<n.from<<",\"range_to\":"<<n.to<<",\"assigned_unit_handles\":[";
            for(std::size_t j=0;j<n.units.size();++j){if(j)out<<',';out<<"\"0x"<<std::hex<<n.units[j]<<std::dec<<"\"";}out<<"]}";}
        out<<"]}";
    }
    out<<"]}";return out.str();
}

template<class T> bool number(std::string_view s,T& value,int base=10){if(base==16){if(!s.starts_with("0x"))return false;s.remove_prefix(2);}auto r=std::from_chars(s.data(),s.data()+s.size(),value,base);return !s.empty()&&r.ec==std::errc{}&&r.ptr==s.data()+s.size();}
std::string run(std::string_view payload){
 if(payload=="status")return "{\"ok\":true,\"operation\":\"native_army_leaf_delete_exp_v31\",\"ready\":false,\"experimental\":true,\"normal_command_queue\":true,\"delete_single_leaf_root_types_2_5\":true}";
 if(payload.starts_with("list "))return read_run(payload);
 const auto w=words(payload);const bool post=!w.empty()&&w[0]=="post_delete_leaf_root";
 int date{},unit_count{},group_count{},order_id{},expected_kind{},section{},member_count{};std::uint64_t group_id{},front_id{};std::int64_t from{},to{};
 if(w.size()<14||(!post&&w[0]!="build_delete_leaf_root")||!number(w[1],date)||!tag(w[2])||!number(w[3],unit_count)||!number(w[4],group_count)||!number(w[5],group_id,16)||!number(w[6],order_id)||!number(w[7],expected_kind)||(expected_kind!=2&&expected_kind!=5)||!number(w[8],front_id,16)||!number(w[9],section)||!number(w[10],from)||!number(w[11],to)||!number(w[12],member_count)||member_count<1||member_count>10000||w.size()!=13+static_cast<std::size_t>(member_count))return failure("expected complete guarded single front-root deletion");
 iron::NativeArmyHierarchy before;std::string error;if(!iron::read_native_army_hierarchy(image,w[2],before,error))return failure(error);
 if(!before.membership.paused||before.membership.date_raw!=date||before.membership.units.size()!=static_cast<std::size_t>(unit_count)||before.groups.size()!=static_cast<std::size_t>(group_count))return failure("captured date or inventory changed");
 const auto group=std::find_if(before.groups.begin(),before.groups.end(),[&](const auto& g){return g.handle==group_id;});if(group==before.groups.end()||group->army_group||group->parent_handle)return failure("requires unparented ordinary army");
 std::vector<A> roots,other,children,secondary,assigned;if(!array(group->pointer,0x98,roots)||roots.size()!=1||!array(group->pointer,0xb0,other)||!other.empty()||!array(group->pointer,0xc8,other)||!other.empty())return failure("requires exactly one direct root and no other plans");
 const A root=roots[0];A vt{},owner{};int actual_id{},kind{},sid{};std::uint64_t fh{};std::int64_t l{},r{};unsigned char active{},special{},branch{};
 if(!read(root,vt)||vt!=image+0x2a026e8||!read(root+0x38,owner)||owner!=group->pointer||!read(root+0x244,actual_id)||actual_id!=order_id||!read(root+0x30,kind)||kind!=expected_kind||!read(root+0x258,fh)||fh!=front_id||!read(root+0x260,sid)||sid!=section||!read(root+0x268,l)||l!=from||!read(root+0x270,r)||r!=to||!read(root+0x248,active)||active!=0||!read(root+0x298,special)||special!=0||!read(root+0x299,branch)||branch!=0||!array(root,0x1f8,children)||!children.empty()||!array(root,0x2d0,secondary)||!secondary.empty()||!array(root,0x210,assigned)||assigned.size()!=static_cast<std::size_t>(member_count))return failure("requires exact stopped non-special leaf root type2 or5");
 std::vector<std::uint64_t> expected,actual;for(int i=0;i<member_count;++i){std::uint64_t id{};if(!number(w[13+i],id,16))return failure("bad complete assigned units");expected.push_back(id);}
 for(A ptr:assigned){const auto found=std::find_if(before.membership.units.begin(),before.membership.units.end(),[&](const auto& u){return u.pointer+0xb8==ptr&&u.army_handle==group_id;});if(found==before.membership.units.end())return failure("assigned unit not current own army member");actual.push_back(found->handle);}
 std::sort(actual.begin(),actual.end());std::sort(expected.begin(),expected.end());auto members=group->member_handles;std::sort(members.begin(),members.end());if(actual!=expected||actual!=members||std::adjacent_find(expected.begin(),expected.end())!=expected.end())return failure("complete root/army assigned units changed");
 const auto baseline=read_run("list "+std::string(w[2]));if(!baseline.starts_with("{\"ok\":true"))return baseline;
 std::ostringstream key;key<<"{\"army_handle\":\"0x"<<std::hex<<group_id<<"\"";const auto begin=baseline.find(key.str());auto end=baseline.find("},{\"army_handle\":",begin+1);if(end==baseline.npos)end=baseline.size()-2;else ++end;
 const auto desired=baseline.substr(0,begin)+key.str()+",\"root_ids_98\":[],\"root_ids_b0\":[],\"root_ids_c8\":[],\"orders\":[]}"+baseline.substr(end);
 using Allocate=void* (__fastcall*)(std::size_t);const A object=reinterpret_cast<A>(reinterpret_cast<Allocate>(image+0x25a01dc)(0x38));if(!object)return failure("allocation failed");
 using Ctor=void* (__fastcall*)(void*,void*,int);reinterpret_cast<Ctor>(image+0x18c89d0)(reinterpret_cast<void*>(object),reinterpret_cast<void*>(group->pointer),order_id);
 std::uint64_t cg{};int ci{};const bool verified=read(object,vt)&&vt==image+0x2a84c20&&read(object+0x28,cg)&&cg==group_id&&read(object+0x30,ci)&&ci==order_id;
 using Can=bool (__fastcall*)(void*);const bool can=verified&&reinterpret_cast<Can>(image+0x18def50)(reinterpret_cast<void*>(object));using Destroy=void* (__fastcall*)(void*,unsigned);const auto destroy=reinterpret_cast<Destroy>(image+0xe220f0);
 iron::NativeArmyHierarchy after;const bool unchanged=baseline==read_run("list "+std::string(w[2]))&&iron::read_native_army_hierarchy(image,w[2],after,error)&&iron::native_army_hierarchy_json(before,w[2])==iron::native_army_hierarchy_json(after,w[2]);
 if(!verified||!unchanged){destroy(reinterpret_cast<void*>(object),1);return failure("normal delete constructor or no-change build mismatch");}
 bool accepted{},effect{};if(!post||!can)destroy(reinterpret_cast<void*>(object),1);else{
  A idler{};if(!read(image+0x33ddb10,idler)||!idler){destroy(reinterpret_cast<void*>(object),1);return failure("idler unavailable");}
  using Queue=void* (__fastcall*)(void*);using Post=bool (__fastcall*)(void*,void*,unsigned char);const auto queue=reinterpret_cast<Queue>(image+0xb8e400)(reinterpret_cast<void*>(idler));if(!queue){destroy(reinterpret_cast<void*>(object),1);return failure("queue unavailable");}
  accepted=reinterpret_cast<Post>(image+0x22c4250)(queue,reinterpret_cast<void*>(object),0);if(accepted)effect=desired==read_run("list "+std::string(w[2]))&&iron::read_native_army_hierarchy(image,w[2],after,error)&&iron::native_army_hierarchy_json(before,w[2])==iron::native_army_hierarchy_json(after,w[2]);
 }
 std::ostringstream out;out<<"{\"ok\":true,\"operation\":\"native_army_leaf_delete_exp_v31\",\"posted\":"<<(accepted?"true":"false")<<",\"normal_constructor_verified\":true,\"probe_snapshot_unchanged\":true,\"can_execute\":"<<(can?"true":"false")<<",\"effect_verified\":"<<(effect?"true":"false")<<"}";return out.str();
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
    if (!iron::sidecar::pin(image, 0x10ce370, "33c04c8bc9b9a08601004885d27904") ||
        !iron::sidecar::pin(image, 0x18d9a94, "418b5650498b4e4849898f58020000") ||
        !iron::sidecar::pin(image, 0xfc5e6b, "83b9ec00000000754f") ||
        !iron::sidecar::pin(image, 0xc453d7, "488b8710020000")) return 15;
    if(!iron::sidecar::pin(image,0x18c89d0,"48895c241048894c2408574883ec3041") ||
       !iron::sidecar::pin(image,0x18def50,"48895c2408574883ec20488bf94883c1") ||
       !iron::sidecar::pin(image,0xe220f0,"40534883ec20488d05a3d39701488bd9") ||
       !iron::sidecar::pin(image,0xb8e400,"488b8930050000488b0148ffa0880000") ||
       !iron::sidecar::pin(image,0x22c4250,"48895c2408555657488dac2470ffffff") ||
       !iron::sidecar::pin(image,0xfd3a13,"498b4f384883c13c8b168b013bc2741d") ||
       !iron::sidecar::pin(image,0xfd3a55,"b938000000e87dc75c01488945574885") ||
       !iron::sidecar::pin(image,0xfd3a76,"e8554f8f00eb03498bc64533c0488bd0") ||
       !iron::sidecar::pin(image,0x18d6050,"48895c241048896c2418488974242057"))return 17;
    return add("native_army_leaf_delete_exp_v31", callback);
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

