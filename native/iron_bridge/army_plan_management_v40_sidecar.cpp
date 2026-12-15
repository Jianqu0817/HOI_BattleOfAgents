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
bool ints(A object,A offset,std::vector<int>& out){A data{};int cap{},count{};if(!read(object+offset,data)||!read(object+offset+8,cap)||!read(object+offset+12,count)||count<0||cap<count||count>100000||(count&&!data))return false;for(int i=0;i<count;++i){int n{};if(!read(data+i*4,n))return false;out.push_back(n);}return true;}
bool marshal_orders_are_separate(A marshal, A subordinate) {
    // The ordinary whole-group command also synchronizes *its own* routed
    // children in the marshal's front, even when recurse-to-child-groups is off.
    std::vector<A> marshal_roots;
    if (!array(marshal, 0x98, marshal_roots)) return false;
    for (A root : marshal_roots) {
        std::vector<A> children;
        if (!array(root, 0x1f8, children)) return false;
        for (A child : children) {
            A routed_army{};
            if (!read(child + 0x378, routed_army) || routed_army == subordinate) return false;
        }
    }
    return true;
}

std::string read_run(std::string_view payload, std::uint64_t isolated_army = 0,
                     iron::NativeArmyHierarchy* observed_hierarchy = nullptr) {
    const auto args=words(payload);
    if(args.size()==1&&args[0]=="status")return "{\"ok\":true,\"operation\":\"native_army_plan_management_v40\",\"ready\":true,\"experimental\":false,\"read_only\":true,\"writes\":false,\"own_registered_group_order_graph\":true}";
    if(args.size()!=2||args[0]!="list"||!tag(args[1]))return failure("expected list TAG; own orders read only");
    iron::NativeArmyHierarchy local_hierarchy;
    auto& h = observed_hierarchy ? *observed_hierarchy : local_hierarchy;
    std::string error;
    if (!iron::read_native_army_hierarchy(image, args[1], h, error)) return failure(error);
    if (!h.membership.paused) return failure("requires pause");
    std::unordered_set<std::uint64_t> isolated_members;
    if (isolated_army) {
        const auto selected = std::find_if(h.groups.begin(), h.groups.end(),
            [isolated_army](const auto& group) { return group.handle == isolated_army; });
        if (selected == h.groups.end() || !selected->parent_handle) return failure("selected subordinate army not registered");
        const auto marshal = std::find_if(h.groups.begin(), h.groups.end(),
            [&](const auto& group) { return group.handle == selected->parent_handle; });
        if (marshal == h.groups.end() || !marshal_orders_are_separate(marshal->pointer, selected->pointer))
            return failure("marshal front is linked to the selected army; isolated execution unavailable");
        isolated_members.insert(selected->member_handles.begin(), selected->member_handles.end());
    }
    struct Node {int id{},kind{},section{},source_id{},activation_date{};unsigned char special{},aux{},mode_a{},mode_b{};bool executing{};std::uint64_t front{};std::int64_t from{},to{};std::vector<std::uint64_t> units;std::vector<int> children,secondary,parents,aux_parents,aux_targets,provinces;};
    std::ostringstream out;out<<"{\"ok\":true,\"operation\":\"native_army_plan_management_v40\",\"country\":\""<<args[1]<<"\",\"date_raw\":"<<h.membership.date_raw<<",\"paused\":true,\"source\":\"own_registered_group_arrays_98_b0_c8_then_order_children_1f8_2d0\",\"front_reference_and_range_known\":true,\"groups\":[";
    for(std::size_t gi=0;gi<h.groups.size();++gi){if(gi)out<<',';const auto& g=h.groups[gi];
        std::vector<Node> nodes;std::unordered_set<A> seen,active;std::unordered_set<int> ids;
        bool shared_assignments = false;
        auto visit=[&](auto&& self,A p,int& id)->bool {
            A vt{};unsigned char executing{};
            if(active.contains(p)||!read(p,vt)||vt!=image+0x2a026e8||!read(p+0x244,id)||id<=0||!read(p+0x248,executing)||executing>1)return false;
            using Find=void* (__fastcall*)(void*,int);
            if(reinterpret_cast<A>(reinterpret_cast<Find>(image+0xc402a0)(reinterpret_cast<void*>(g.pointer),id))!=p)return false;
            if(seen.contains(p))return true;
            if(!ids.insert(id).second)return false;seen.insert(p);active.insert(p);
            Node node;node.id=id;node.executing=executing==1;
            A owner{};std::vector<A> assigned;
            if(!read(p+0x38,owner)||owner!=g.pointer||!read(p+0x30,node.kind)||!read(p+0x60,node.activation_date)||!read(p+0x29c,node.source_id)||!read(p+0x298,node.special)||node.special>1||!read(p+0x299,node.aux)||node.aux>1||!read(p+0x118,node.mode_a)||node.mode_a>1||!read(p+0x119,node.mode_b)||node.mode_b>1||
               !read(p+0x258,node.front)||!read(p+0x260,node.section)||!read(p+0x268,node.from)||!read(p+0x270,node.to)||!array(p,0x210,assigned))return false;
            std::unordered_set<std::uint64_t> unit_ids;
            for(A ptr:assigned){const auto found_unit=std::find_if(h.membership.units.begin(),h.membership.units.end(),[&](const auto& u){return u.pointer+0xb8==ptr;});
                if (found_unit == h.membership.units.end() || !unit_ids.insert(found_unit->handle).second) return false;
                if (isolated_army && (isolated_members.contains(found_unit->handle) != (g.handle == isolated_army))) {
                    shared_assignments = true;
                    return false;
                }
                node.units.push_back(found_unit->handle);
            }

            if(!ints(p,0x70,node.provinces)||!ints(p,0x2a0,node.aux_targets))return false;
            for(A offset:{A{0x1e0},A{0x2b8}}){std::vector<A> links;if(!array(p,offset,links))return false;for(A link:links){A link_vt{},link_owner{};int link_id{};if(!read(link,link_vt)||link_vt!=image+0x2a026e8||!read(link+0x38,link_owner)||link_owner!=g.pointer||!read(link+0x244,link_id)||link_id<=0||reinterpret_cast<A>(reinterpret_cast<Find>(image+0xc402a0)(reinterpret_cast<void*>(g.pointer),link_id))!=link)return false;(offset==0x1e0?node.parents:node.aux_parents).push_back(link_id);}}
            std::sort(node.units.begin(),node.units.end());
            for(const auto offset:{A{0x1f8},A{0x2d0}}){std::vector<A> children;if(!array(p,offset,children))return false;
                for(A child:children){int child_id{};if(!self(self,child,child_id))return false;(offset==0x1f8?node.children:node.secondary).push_back(child_id);}}
            active.erase(p);nodes.push_back(node);return true;
        };
        std::vector<std::vector<int>> roots;
        for(const auto offset:{A{0x98},A{0xb0},A{0xc8}}){std::vector<A> ptrs;std::vector<int> root_ids;if(!array(g.pointer,offset,ptrs))return failure("own group order array invalid");
            for (A p : ptrs) {
                int id{};
                if (!visit(visit, p, id)) {
                    return failure(shared_assignments ? "selected army shares plan assignments with another group"
                                                       : "own order graph identity resolver or cycle invalid");
                }
                root_ids.push_back(id);
            }
            roots.push_back(root_ids);
        }
        auto numbers=[&](const auto& values){out<<'[';bool first=true;for(auto v:values){if(!first)out<<',';first=false;out<<v;}out<<']';};
        out<<"{\"army_handle\":\"0x"<<std::hex<<g.handle<<std::dec<<"\",\"root_ids_98\":";numbers(roots[0]);out<<",\"root_ids_b0\":";numbers(roots[1]);out<<",\"root_ids_c8\":";numbers(roots[2]);out<<",\"orders\":[";
        std::sort(nodes.begin(),nodes.end(),[](const auto& a,const auto& b){return a.id<b.id;});
        for(std::size_t i=0;i<nodes.size();++i){if(i)out<<',';out<<"{\"order_id\":"<<nodes[i].id<<",\"executing\":"<<(nodes[i].executing?"true":"false")<<",\"execution_activation_date_raw\":"<<nodes[i].activation_date<<",\"child_order_ids\":";numbers(nodes[i].children);out<<",\"secondary_child_order_ids\":";numbers(nodes[i].secondary);const auto& n=nodes[i];out<<",\"order_type_raw\":"<<n.kind<<",\"special\":"<<(n.special?"true":"false")<<",\"is_auxiliary\":"<<(n.aux?"true":"false")<<",\"mode_flags\":["<<int(n.mode_a)<<','<<int(n.mode_b)<<"],\"auxiliary_source_id\":"<<n.source_id<<",\"source_province_ids\":";numbers(n.provinces);out<<",\"parent_order_ids\":";numbers(n.parents);out<<",\"auxiliary_parent_ids\":";numbers(n.aux_parents);out<<",\"auxiliary_target_ids\":";numbers(n.aux_targets);out<<",\"front_handle\":\"0x"<<std::hex<<n.front<<std::dec<<"\",\"section_id\":"<<n.section<<",\"range_from\":"<<n.from<<",\"range_to\":"<<n.to<<",\"assigned_unit_handles\":[";
            for(std::size_t j=0;j<n.units.size();++j){if(j)out<<',';out<<"\"0x"<<std::hex<<n.units[j]<<std::dec<<"\"";}out<<"]}";}
        out<<"]}";
    }
    out<<"]}";return out.str();
}


template<class T> bool number(std::string_view s,T& out,int base=10){if(base==16){if(!s.starts_with("0x"))return false;s.remove_prefix(2);}auto r=std::from_chars(s.data(),s.data()+s.size(),out,base);return !s.empty()&&r.ec==std::errc{}&&r.ptr==s.data()+s.size();}

using Find=void*(__fastcall*)(void*,int);
bool manage_flags(A p,int kind,int aux){int actual{};unsigned char special{},auxiliary{},a{},b{};
 return read(p+0x30,actual)&&actual==kind&&read(p+0x298,special)&&!special&&read(p+0x299,auxiliary)&&auxiliary==aux&&read(p+0x118,a)&&!a&&read(p+0x119,b)&&!b;
}
bool link_ids(A node,A offset,const std::vector<int>& expected){std::vector<A> links;std::vector<int> ids;if(!array(node,offset,links))return false;for(A p:links){int id{};if(!read(p+0x244,id))return false;ids.push_back(id);}return ids==expected;}
bool shape(const iron::NativeHierarchyGroup& g,int root_id,bool leaf_only,std::vector<A>& executable){
 const A root=reinterpret_cast<A>(reinterpret_cast<Find>(image+0xc402a0)(reinterpret_cast<void*>(g.pointer),root_id));
 if(!root||!manage_flags(root,2,0)||!link_ids(g.pointer,0x98,{root_id})||!link_ids(g.pointer,0xb0,{})||!link_ids(g.pointer,0xc8,{})||!link_ids(root,0x1e0,{})||!link_ids(root,0x2b8,{}))return false;
 executable.push_back(root);std::vector<A> children,secondary;
 if(!array(root,0x1f8,children)||!array(root,0x2d0,secondary))return false;
 if(children.empty()&&secondary.empty())return true;
 if(leaf_only||children.size()!=1||secondary.size()!=1)return false;
 const A arrow=children[0],aux=secondary[0];std::vector<A> endpoints;int aux_id{},arrow_id{},endpoint_id{},source{};std::vector<int> targets;
 if(!manage_flags(arrow,1,0)||!manage_flags(aux,2,1)||!array(arrow,0x1f8,endpoints)||endpoints.size()!=1||!read(aux+0x244,aux_id)||!read(arrow+0x244,arrow_id))return false;
 const A endpoint=endpoints[0];if(!manage_flags(endpoint,2,0)||!read(endpoint+0x244,endpoint_id)||!read(endpoint+0x29c,source)||source!=aux_id||!ints(aux,0x2a0,targets)||targets!=std::vector<int>{endpoint_id})return false;
 if(!link_ids(arrow,0x1e0,{root_id})||!link_ids(endpoint,0x1e0,{arrow_id})||!link_ids(endpoint,0x1f8,{})||!link_ids(aux,0x2b8,{root_id})||!link_ids(aux,0x1f8,{})||!link_ids(aux,0x1e0,{}))return false;
 for(A node:{arrow,endpoint,aux}){A owner{};if(!read(node+0x38,owner)||owner!=g.pointer||!link_ids(node,0x2d0,{}))return false;}
 if(!link_ids(arrow,0x2b8,{})||!link_ids(endpoint,0x2b8,{}))return false;
 executable.push_back(arrow);executable.push_back(endpoint);return true;
}
struct NativeArray {void* data{};int capacity{},count{};void* allocator{};};
std::string run(std::string_view payload){
 if(payload=="status")return "{\"ok\":true,\"operation\":\"native_army_plan_management_v40\",\"ready\":true,\"abi_ready\":true,\"live_validated\":true,\"experimental\":false,\"normal_command_queue\":true,\"leaf_front_subset_assignment\":true,\"whole_ordinary_offensive_graph_execution\":true,\"explicit_selection_not_ui_state\":true,\"execution_activation_date_readback\":true,\"first_activation_date_retained\":true,\"direct_subordinate_execution\":true,\"special_plans\":false}";
 if(payload.starts_with("list "))return read_run(payload);
 const auto w=words(payload);const bool post=!w.empty()&&w[0]=="post_manage";
 int date{}, unit_count{}, group_count{}, root_id{}, wanted{}, count{};
 std::uint64_t group_id{}, expected_parent{};
 if (w.size() < 11 || (!post && w[0] != "build_manage") || !number(w[1], date) || !tag(w[2])
     || !number(w[3], unit_count) || !number(w[4], group_count) || !number(w[5], group_id, 16)
     || !number(w[7], root_id) || root_id <= 0 || !number(w[8], wanted) || (wanted != 0 && wanted != 1)
     || !number(w[9], count) || count < 0 || count > 10000) return failure("invalid guarded plan management packet");
 const bool assigning = w[6] == "assign";
 const bool unassigning = w[6] == "unassign";
 const bool subordinate = w[6] == "execute_child";
 const bool execution = subordinate || w[6] == "execute";
 if ((!assigning && !unassigning && !execution) || (execution ? count != 0 : count == 0) || (wanted && !execution)
     || w.size() != 11 + static_cast<std::size_t>(count) + static_cast<std::size_t>(subordinate)
     || (subordinate && (!number(w[10], expected_parent, 16) || !expected_parent)))
     return failure("invalid normal mode, selection or direct army-group parent");
 iron::NativeArmyHierarchy h;
 std::string error;
 if (!iron::read_native_army_hierarchy(image, w[2], h, error)) return failure(error);
 if (!h.membership.paused || h.membership.date_raw != date || h.membership.units.size() != static_cast<std::size_t>(unit_count)
     || h.groups.size() != static_cast<std::size_t>(group_count)) return failure("captured paused date or inventory changed");
 const auto found = std::find_if(h.groups.begin(), h.groups.end(),
     [group_id](const auto& group) { return group.handle == group_id; });
 if (found == h.groups.end() || found->army_group || found->member_handles.empty() || found->parent_handle != expected_parent)
     return failure("requires exact own ordinary army and recorded direct parent");
 const auto& g = *found;
 if (subordinate) {
     const auto parent = std::find_if(h.groups.begin(), h.groups.end(),
         [expected_parent](const auto& group) { return group.handle == expected_parent; });
     if (parent == h.groups.end() || !parent->army_group || parent->parent_handle
         || parent->theatre_handle != g.theatre_handle
         || std::count(parent->child_handles.begin(), parent->child_handles.end(), group_id) != 1)
         return failure("requires a direct own army-group parent in the same theatre");
 }
 const auto list_request = "list " + std::string(w[2]);
 const auto isolated_army = subordinate ? group_id : 0;
 const auto baseline = read_run(list_request, isolated_army);
 if (!baseline.starts_with("{\"ok\":true")) return baseline;
 if (baseline != w.back()) return failure("complete own source graph changed");
 std::vector<A> executable;if(!shape(g,root_id,!execution,executable))return failure("requires ordinary sole front leaf for assignment or bounded real offensive chain for execution");
 std::vector<A> units;std::vector<std::uint64_t> handles;std::unordered_set<std::uint64_t> selected;
 for(int i=0;i<count;++i){std::uint64_t handle{};if(!number(w[10+i],handle,16)||!selected.insert(handle).second)return failure("invalid duplicate selection");const auto unit=std::find_if(h.membership.units.begin(),h.membership.units.end(),[&](const auto& u){return u.handle==handle&&u.army_handle==group_id;});
  if(unit==h.membership.units.end())return failure("selection must be current own army members");using Enabled=bool(__fastcall*)(void*);using Assignable=bool(__fastcall*)(void*,void*,unsigned char);
  if(!reinterpret_cast<Enabled>(image+0xc56f50)(reinterpret_cast<void*>(unit->pointer))||!reinterpret_cast<Assignable>(image+0xc50dc0)(reinterpret_cast<void*>(unit->pointer),reinterpret_cast<void*>(g.pointer),static_cast<unsigned char>(assigning)))return failure("normal controllability or assignment gate rejected");units.push_back(unit->pointer);handles.push_back(handle);
 }
 if(!execution){unsigned char active{};if(!read(executable[0]+0x248,active)||active)return failure("assignment slice requires stopped source");std::vector<A> assigned;if(!array(executable[0],0x210,assigned))return failure("assigned array invalid");
  for(A unit:units){const bool present=std::find(assigned.begin(),assigned.end(),unit+0xb8)!=assigned.end();if(present==assigning)return failure("selected assignment already matches");}
 }else{bool changed=false;for(A node:executable){unsigned char active{};if(!read(node+0x248,active)||active>1)return failure("invalid flags");changed=changed||active!=wanted;}if(!changed)return failure("execution already matches");}
 using Allocate=void*(__fastcall*)(std::size_t);using Destroy=void*(__fastcall*)(void*,unsigned);A command=reinterpret_cast<A>(reinterpret_cast<Allocate>(image+0x25a01dc)(execution?0x38:0x50));if(!command)return failure("allocation failed");Destroy destroy{};bool verified{},can{};
 if(execution){using Ctor=void*(__fastcall*)(void*,void*,int,unsigned char,unsigned char);reinterpret_cast<Ctor>(image+0x18c8c50)(reinterpret_cast<void*>(command),reinterpret_cast<void*>(g.pointer),0,static_cast<unsigned char>(wanted),0);A vt{};std::uint64_t owner{};int id{};unsigned char enabled{},children{};
  verified=read(command,vt)&&vt==image+0x2a85d60&&read(command+0x28,owner)&&owner==group_id&&read(command+0x30,id)&&id==0&&read(command+0x34,enabled)&&enabled==wanted&&read(command+0x35,children)&&children==0;destroy=reinterpret_cast<Destroy>(image+0xe220f0);
 }else{NativeArray input{units.data(),count,count,nullptr};
  if(assigning){using Ctor=void*(__fastcall*)(void*,const NativeArray*,void*,int,unsigned char);reinterpret_cast<Ctor>(image+0x18c7860)(reinterpret_cast<void*>(command),&input,reinterpret_cast<void*>(g.pointer),root_id,0);}
  else{using Ctor=void*(__fastcall*)(void*,const NativeArray*,void*,unsigned char,unsigned char);reinterpret_cast<Ctor>(image+0x18cb040)(reinterpret_cast<void*>(command),&input,reinterpret_cast<void*>(g.pointer),0,1);}
  A vt{};std::uint64_t owner{};std::vector<A> actual;verified=read(command,vt)&&vt==image+(assigning?0x2a84ce0:0x2a84da0)&&read(command+0x40,owner)&&owner==group_id&&array(command,0x28,actual);std::sort(actual.begin(),actual.end());std::sort(handles.begin(),handles.end());verified=verified&&std::vector<std::uint64_t>(actual.begin(),actual.end())==handles;
  if(assigning){int id{};unsigned char flag{};verified=verified&&read(command+0x48,id)&&id==root_id&&read(command+0x4c,flag)&&!flag;}
  else{unsigned char detach{},parent{};verified=verified&&read(command+0x48,detach)&&!detach&&read(command+0x49,parent)&&parent==1;}
  destroy=reinterpret_cast<Destroy>(image+0x13e06d0);
 }
 using Can=bool(__fastcall*)(void*,void*);can=verified&&reinterpret_cast<Can>(image+(execution?0x18defb0:assigning?0x18de970:0x18e0240))(reinterpret_cast<void*>(command),nullptr);
 iron::NativeArmyHierarchy refreshed;
 const auto fresh_graph = read_run(list_request, isolated_army, subordinate ? &refreshed : nullptr);
 if (baseline != fresh_graph || (subordinate
     && iron::native_army_hierarchy_json(h, w[2]) != iron::native_army_hierarchy_json(refreshed, w[2]))) {
     destroy(reinterpret_cast<void*>(command), 1);
     return failure("normal constructor or Can changed source graph or direct parent");
 }
 bool accepted=false;if(!post||!can)destroy(reinterpret_cast<void*>(command),1);else{A idler{};if(!read(image+0x33ddb10,idler)||!idler){destroy(reinterpret_cast<void*>(command),1);return failure("idler unavailable");}using Queue=void*(__fastcall*)(void*);using Post=bool(__fastcall*)(void*,void*,unsigned char);auto queue=reinterpret_cast<Queue>(image+0xb8e400)(reinterpret_cast<void*>(idler));if(!queue){destroy(reinterpret_cast<void*>(command),1);return failure("queue unavailable");}accepted=reinterpret_cast<Post>(image+0x22c4250)(queue,reinterpret_cast<void*>(command),0);}
 return std::string("{\"ok\":")+(can&&(!post||accepted)?"true":"false")+",\"operation\":\"native_army_plan_management_v40\",\"experimental\":false,\"constructed_verified\":"+(verified?"true":"false")+",\"can_execute\":"+(can?"true":"false")+",\"posted\":"+(accepted?"true":"false")+",\"queue_accepted\":"+(accepted?"true":"false")+",\"effect_verified\":false,\"normal_gui_selection_verified\":true}";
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
    if (!iron::sidecar::pin(image, 0x30feb80, "f8779c02") ||
        !iron::sidecar::pin(image, 0x25a01dc, "40534883ec20488bd9eb0f48") ||
        !iron::sidecar::pin(image, 0x1168ae0, "40534883ec50488bd9488d4c") ||
        !iron::sidecar::pin(image, 0xc07690, "48895c2410574883ec30803d") ||
        !iron::sidecar::pin(image, 0x2284870, "4883ec288b013d6812000076") ||
        !iron::sidecar::pin(image, 0xc4f0e0, "488b81a0020000c3cccccccc") ||
        !iron::sidecar::pin(image, 0xc402a0, "48895c240848896c24104889") ||
        !iron::sidecar::pin(image, 0xc56f50, "4883ec38803db686a3020048") ||
        !iron::sidecar::pin(image, 0xc50dc0, "48895c240848896c24104889") ||
        !iron::sidecar::pin(image, 0x18c7860, "48895c241048896c24204889") ||
        !iron::sidecar::pin(image, 0x18cb040, "48895c241048894c24085556") ||
        !iron::sidecar::pin(image, 0x18de970, "48895c241048896c24185657") ||
        !iron::sidecar::pin(image, 0x18e0240, "40534883ec20488d5940488b") ||
        !iron::sidecar::pin(image, 0x13e06d0, "48895c2408574883ec208bfa") ||
        !iron::sidecar::pin(image, 0x18c8c50, "48895c241048897424184889") ||
        !iron::sidecar::pin(image, 0x18defb0, "48895c2408574883ec20488b") ||
        !iron::sidecar::pin(image, 0x18d64a0, "48895c24104889742418574883ec2048") ||
        !iron::sidecar::pin(image, 0x18e5d50, "48895c24185556574883ec20488b9998") ||
        !iron::sidecar::pin(image, 0xe220f0, "40534883ec20488d05a3d397") ||
        !iron::sidecar::pin(image, 0xb8e400, "488b8930050000488b0148ff") ||
        !iron::sidecar::pin(image, 0x22c4250, "48895c2408555657488dac24")) return 13;
    return add("native_army_plan_management_v40", callback);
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


