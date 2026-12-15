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
bool direct_parent_matches(const iron::NativeArmyHierarchy& hierarchy,
                           const iron::NativeHierarchyGroup& army, std::uint64_t expected_parent) {
    if (army.army_group || army.parent_handle != expected_parent) return false;
    if (!expected_parent) return true;
    const auto parent = std::find_if(hierarchy.groups.begin(), hierarchy.groups.end(),
        [expected_parent](const auto& row) { return row.handle == expected_parent; });
    return parent != hierarchy.groups.end() && parent->army_group && !parent->parent_handle &&
           parent->theatre_handle == army.theatre_handle &&
           std::count(parent->child_handles.begin(), parent->child_handles.end(), army.handle) == 1;
}

std::string read_run(std::string_view payload, const iron::NativeHierarchyGroup* isolated_army = nullptr) {
    const auto args=words(payload);
    if(args.size()==1&&args[0]=="status")return "{\"ok\":true,\"operation\":\"native_army_plan_lifecycle_v35\",\"ready\":true,\"experimental\":false,\"read_only\":true,\"writes\":false,\"own_registered_group_order_graph\":true}";
    if(args.size()!=2||args[0]!="list"||!tag(args[1]))return failure("expected list TAG; own orders read only");
    iron::NativeArmyHierarchy h;std::string error;if(!iron::read_native_army_hierarchy(image,args[1],h,error))return failure(error);
    if(!h.membership.paused)return failure("requires pause");
    struct Node {int id{},kind{},delete_gate{},section{};bool executing{};std::uint64_t front{};std::int64_t from{},to{};std::vector<std::uint64_t> units;std::vector<int> children,secondary;};
    std::ostringstream out;out<<"{\"ok\":true,\"operation\":\"native_army_plan_lifecycle_v35\",\"country\":\""<<args[1]<<"\",\"date_raw\":"<<h.membership.date_raw<<",\"paused\":true,\"source\":\"own_registered_group_arrays_98_b0_c8_then_order_children_1f8_2d0\",\"front_reference_and_range_known\":true,\"direct_subordinate_front_lifecycle\":true,\"groups\":[";
    for(std::size_t gi=0;gi<h.groups.size();++gi){if(gi)out<<',';const auto& g=h.groups[gi];
        std::vector<Node> nodes;std::unordered_set<A> seen,active;std::unordered_set<int> ids;
        const bool other_group = isolated_army && g.handle != isolated_army->handle;
        bool shared_plan = false;
        auto visit=[&](auto&& self,A p,int& id)->bool {
            A vt{};unsigned char executing{};
            if(active.contains(p)||!read(p,vt)||vt!=image+0x2a026e8||!read(p+0x244,id)||id<=0||!read(p+0x248,executing)||executing>1)return false;
            using Find=void* (__fastcall*)(void*,int);
            if(reinterpret_cast<A>(reinterpret_cast<Find>(image+0xc402a0)(reinterpret_cast<void*>(g.pointer),id))!=p)return false;
            if(seen.contains(p))return true;
            // The stock marshal planner routes children through the order owner at +0x378.
            if (other_group && g.handle == isolated_army->parent_handle) {
                A routed_army{};
                if (!read(p + 0x378, routed_army)) return false;
                shared_plan |= routed_army == isolated_army->pointer;
            }
            if(!ids.insert(id).second)return false;seen.insert(p);active.insert(p);
            Node node;node.id=id;node.executing=executing==1;
            A owner{};std::vector<A> assigned;
            if(!read(p+0x38,owner)||owner!=g.pointer||!read(p+0x30,node.kind)||!read(p+0xec,node.delete_gate)||
               !read(p+0x258,node.front)||!read(p+0x260,node.section)||!read(p+0x268,node.from)||!read(p+0x270,node.to)||!array(p,0x210,assigned))return false;
            std::unordered_set<std::uint64_t> unit_ids;
            for(A ptr:assigned){const auto found_unit=std::find_if(h.membership.units.begin(),h.membership.units.end(),[&](const auto& u){return u.pointer+0xb8==ptr;});
                if(found_unit==h.membership.units.end()||!unit_ids.insert(found_unit->handle).second)return false;
                if (other_group &&
                    std::find(isolated_army->member_handles.begin(), isolated_army->member_handles.end(),
                              found_unit->handle) != isolated_army->member_handles.end()) shared_plan = true;
                node.units.push_back(found_unit->handle);
            }
            std::sort(node.units.begin(),node.units.end());
            for(const auto offset:{A{0x1f8},A{0x2d0}}){std::vector<A> children;if(!array(p,offset,children))return false;
                for(A child:children){int child_id{};if(!self(self,child,child_id))return false;(offset==0x1f8?node.children:node.secondary).push_back(child_id);}}
            active.erase(p);nodes.push_back(node);return true;
        };
        std::vector<std::vector<int>> roots;
        for(const auto offset:{A{0x98},A{0xb0},A{0xc8}}){std::vector<A> ptrs;std::vector<int> root_ids;if(!array(g.pointer,offset,ptrs))return failure("own group order array invalid");
            for(A p:ptrs){int id{};if(!visit(visit,p,id))return failure("own order graph identity resolver or cycle invalid");root_ids.push_back(id);}roots.push_back(root_ids);}
        if (shared_plan) return failure("selected army shares a marshal route or unit assignments with another plan");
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
std::string create_root(std::string_view payload){
    if(payload=="status")return "{\"ok\":true,\"operation\":\"native_army_plan_lifecycle_v35\",\"experimental\":false,\"ready\":true,\"normal_command_queue\":true,\"writes\":true,\"normal_new_root_constructor\":true}";
    if(payload.starts_with("list "))return read_run(payload);
    const auto w=words(payload);int date{},units{},groups{},section{},member_count{},province_count{};std::uint64_t group_id{},front_id{};std::int64_t from{},to{};
    const bool child = !w.empty() && (w[0] == "build_new_root_child" || w[0] == "post_new_root_child");
    const bool post = !w.empty() && (w[0] == "post_new_root" || w[0] == "post_new_root_child");
    if(w.size()<14||(!post&&!child&&w[0]!="build_new_root")||!number(w[1],date)||!tag(w[2])||!number(w[3],units)||!number(w[4],groups)||!number(w[5],group_id,16)||!number(w[6],front_id,16)||!number(w[7],section)||!number(w[8],from)||!number(w[9],to)||from!=0||to!=100000||!number(w[10],member_count)||member_count<1||member_count>10000)return failure("expected complete guarded new-root probe");
    const auto next=11+static_cast<std::size_t>(member_count);if(w.size()<=next||!number(w[next],province_count)||province_count<1||w.size()!=next+1+static_cast<std::size_t>(province_count)+static_cast<std::size_t>(child))return failure("complete section geometry required");
    std::uint64_t parent_id{};
    if (child && (!number(w.back(), parent_id, 16) || !parent_id))
        return failure("exact direct parent handle required");
    iron::NativeArmyHierarchy h;std::string error;if(!iron::read_native_army_hierarchy(image,w[2],h,error))return failure(error);
    if(!h.membership.paused||h.membership.date_raw!=date||h.membership.units.size()!=static_cast<std::size_t>(units)||h.groups.size()!=static_cast<std::size_t>(groups))return failure("captured date or complete inventory changed");
    const auto group=std::find_if(h.groups.begin(),h.groups.end(),[&](const auto& g){return g.handle==group_id;});
    if (group == h.groups.end() || !direct_parent_matches(h, *group, parent_id) ||
        group->member_handles.size() != static_cast<std::size_t>(member_count))
        return failure("requires exact ordinary army, parent and all members");
    const auto* isolated_army = child ? &*group : nullptr;
    for(A offset:{A{0x98},A{0xb0},A{0xc8}}){std::vector<A> roots;if(!array(group->pointer,offset,roots)||!roots.empty())return failure("requires no existing plans; normal new-root clears old roots");}
    std::vector<std::uint64_t> expected;std::vector<A> selected;
    for(int i=0;i<member_count;++i){std::uint64_t id{};if(!number(w[11+i],id,16))return failure("bad member handle");expected.push_back(id);
        const auto row=std::find_if(h.membership.units.begin(),h.membership.units.end(),[&](const auto& u){return u.handle==id&&u.army_handle==group_id;});if(row==h.membership.units.end())return failure("own army member changed");selected.push_back(row->pointer);}
    auto actual=group->member_handles;std::sort(actual.begin(),actual.end());std::sort(expected.begin(),expected.end());if(actual!=expected)return failure("complete own members changed");
    using Resolve=void* (__fastcall*)(const std::uint64_t*);const A front=reinterpret_cast<A>(reinterpret_cast<Resolve>(image+0x2284870)(&front_id));A vt{},theatre{};
    const auto own_theatre=std::find_if(h.theatres.begin(),h.theatres.end(),[&](const auto& t){return t.handle==group->theatre_handle;});std::vector<A> fronts,sections;
    if(own_theatre==h.theatres.end()||!read(front,vt)||vt!=image+0x29f23b0||!read(front+0x18,theatre)||theatre!=reinterpret_cast<A>(reinterpret_cast<Resolve>(image+0x2284870)(&own_theatre->handle))||!array(theatre,0x50,fronts)||std::count(fronts.begin(),fronts.end(),front)!=1||!array(front,0x58,sections))return failure("front not registered to own army theatre");
    A selected_section{};for(A ptr:sections){int id{};A owner{};if(!read(ptr,vt)||vt!=image+0x29f2360||!read(ptr+8,id)||!read(ptr+0x10,owner)||owner!=front)return failure("front section identity invalid");if(id==section){if(selected_section)return failure("duplicate section id");selected_section=ptr;}}
    std::vector<A> provinces;if(!selected_section||!array(selected_section,0x30,provinces)||provinces.size()!=static_cast<std::size_t>(province_count))return failure("section geometry changed");
    for(int i=0;i<province_count;++i){int id{},wanted{};if(!read(provinces[i],vt)||vt!=image+0x29ee358||!read(provinces[i]+0xa4,id)||!number(w[next+1+i],wanted)||id!=wanted)return failure("ordered section provinces changed");}
    // Exact normal GUI selected-unit gates fd06fe..fd079a, not NativeCan alone.
    using UnitEnabled=bool (__fastcall*)(void*);using UnitOrder=void* (__fastcall*)(void*);
    for(A ptr:selected){int kind{};A assigned{},transport{};
        if(!read(ptr+8,kind)||(kind!=0&&kind!=13)||!reinterpret_cast<UnitEnabled>(image+0xc56f50)(reinterpret_cast<void*>(ptr))||
           reinterpret_cast<UnitEnabled>(image+0xce5ff0)(reinterpret_cast<void*>(ptr))||
           reinterpret_cast<UnitOrder>(image+0xc44d20)(reinterpret_cast<void*>(ptr+0xb8))!=nullptr||
           reinterpret_cast<UnitOrder>(image+0xc45310)(reinterpret_cast<void*>(ptr+0xb8))!=nullptr||
           !read(ptr+0xc0,assigned)||assigned!=group->pointer||!read(group->pointer+0x1b0,transport)||transport)return failure("normal GUI unit assignment gate rejected");}
    const auto baseline=read_run("list "+std::string(w[2]), isolated_army);if(!baseline.starts_with("{\"ok\":true"))return baseline;
    using Allocate=void* (__fastcall*)(std::size_t);const A object=reinterpret_cast<A>(reinterpret_cast<Allocate>(image+0x25a01dc)(0x70));if(!object)return failure("allocation failed");
    struct Array{const A* data;int capacity,count;void* allocator;} input{selected.data(),member_count,member_count,nullptr};
    using Ctor=void* (__fastcall*)(void*,void*,const std::uint64_t*,int,std::int64_t,std::int64_t,const Array*,unsigned char);
    reinterpret_cast<Ctor>(image+0x18c9b20)(reinterpret_cast<void*>(object),reinterpret_cast<void*>(group->pointer),&front_id,section,from,to,&input,0);
    std::uint64_t command_group{},command_front{};int command_section{},count{};std::int64_t left{},right{};unsigned char flag{};A data{};std::vector<std::uint64_t> handles;
    bool verified=read(object,vt)&&vt==image+0x2a856a0&&read(object+0x28,command_group)&&command_group==group_id&&read(object+0x48,command_front)&&command_front==front_id&&read(object+0x50,command_section)&&command_section==section&&read(object+0x58,left)&&left==from&&read(object+0x60,right)&&right==to&&read(object+0x6c,flag)&&flag==0&&read(object+0x30,data)&&read(object+0x3c,count)&&count==member_count;
    if(verified)for(int i=0;i<count;++i){std::uint64_t id{};if(!read(data+i*8,id)){verified=false;break;}handles.push_back(id);}std::sort(handles.begin(),handles.end());verified=verified&&handles==expected;
    using Can=bool (__fastcall*)(void*);const bool can=verified&&reinterpret_cast<Can>(image+0x18df5e0)(reinterpret_cast<void*>(object));
    using Destroy=void* (__fastcall*)(void*,unsigned);const auto destroy=reinterpret_cast<Destroy>(image+0x18cc970);
    iron::NativeArmyHierarchy after;const bool unchanged=baseline==read_run("list "+std::string(w[2]), isolated_army)&&iron::read_native_army_hierarchy(image,w[2],after,error)&&iron::native_army_hierarchy_json(h,w[2])==iron::native_army_hierarchy_json(after,w[2]);
    if(!verified||!unchanged){destroy(reinterpret_cast<void*>(object),1);return failure("normal constructor identities or no-change probe mismatch");}
    bool accepted{},effect{};int created_id{};
    if(!post||!can)destroy(reinterpret_cast<void*>(object),1);
    else{
        A idler{};if(!read(image+0x33ddb10,idler)||!idler){destroy(reinterpret_cast<void*>(object),1);return failure("idler unavailable");}
        using Queue=void* (__fastcall*)(void*);using Post=bool (__fastcall*)(void*,void*,unsigned char);const auto queue=reinterpret_cast<Queue>(image+0xb8e400)(reinterpret_cast<void*>(idler));
        if(!queue){destroy(reinterpret_cast<void*>(object),1);return failure("queue unavailable");}
        accepted=reinterpret_cast<Post>(image+0x22c4250)(queue,reinterpret_cast<void*>(object),0);
        if(accepted){
            std::vector<A> roots,other,children,secondary,assigned;bool exact=array(group->pointer,0x98,roots)&&roots.size()==1&&array(group->pointer,0xb0,other)&&other.empty()&&array(group->pointer,0xc8,other)&&other.empty();
            if(exact){const A root=roots[0];A owner{};int kind{},sid{};std::uint64_t fh{};std::int64_t l{},r{};unsigned char executing{};
                exact=read(root,vt)&&vt==image+0x2a026e8&&read(root+0x38,owner)&&owner==group->pointer&&read(root+0x244,created_id)&&created_id>0&&read(root+0x30,kind)&&kind==2&&read(root+0x258,fh)&&fh==front_id&&read(root+0x260,sid)&&sid==section&&read(root+0x268,l)&&l==from&&read(root+0x270,r)&&r==to&&read(root+0x248,executing)&&executing==0&&array(root,0x1f8,children)&&children.empty()&&array(root,0x2d0,secondary)&&secondary.empty()&&array(root,0x210,assigned)&&assigned.size()==selected.size();
                std::sort(assigned.begin(),assigned.end());auto wanted=selected;for(auto& p:wanted)p+=0xb8;std::sort(wanted.begin(),wanted.end());exact=exact&&assigned==wanted;
            }
            // Compare every other group's full order geometry and binding ledger, without guessing new ID.
            const auto after_graph=read_run("list "+std::string(w[2]), isolated_army);
            std::ostringstream key;key<<"{\"army_handle\":\"0x"<<std::hex<<group_id<<"\"";
            auto omit=[&](const std::string& graph){const auto begin=graph.find(key.str());if(begin==graph.npos)return std::string{};auto end=graph.find("},{\"army_handle\":",begin+1);if(end==graph.npos)end=graph.size()-2;else ++end;return graph.substr(0,begin)+graph.substr(end);};
            effect=exact&&after_graph.starts_with("{\"ok\":true")&&!omit(baseline).empty()&&omit(baseline)==omit(after_graph)&&iron::read_native_army_hierarchy(image,w[2],after,error)&&iron::native_army_hierarchy_json(h,w[2])==iron::native_army_hierarchy_json(after,w[2]);
        }
    }
    std::ostringstream result;result<<"{\"ok\":true,\"operation\":\"native_army_plan_lifecycle_v35\",\"posted\":"<<(accepted?"true":"false")<<",\"normal_constructor_verified\":true,\"probe_snapshot_unchanged\":true,\"can_execute\":"<<(can?"true":"false")<<",\"gui_eligibility_verified\":true,\"effect_verified\":"<<(effect?"true":"false")<<",\"created_order_id\":"<<created_id<<",\"troops_moved_verified\":false}";return result.str();
}
std::string delete_root(std::string_view payload){
 if(payload=="status")return "{\"ok\":true,\"operation\":\"native_army_plan_lifecycle_v35\",\"ready\":true,\"experimental\":false,\"normal_command_queue\":true,\"delete_single_leaf_front_root\":true}";
 if(payload.starts_with("list "))return read_run(payload);
 const auto w = words(payload);
 const bool child = !w.empty() && (w[0] == "build_delete_root_child" || w[0] == "post_delete_root_child");
 const bool post = !w.empty() && (w[0] == "post_delete_root" || w[0] == "post_delete_root_child");
 int date{},unit_count{},group_count{},order_id{},section{},member_count{};std::uint64_t group_id{},front_id{};std::int64_t from{},to{};
 if(w.size()<13||(!post&&!child&&w[0]!="build_delete_root")||!number(w[1],date)||!tag(w[2])||!number(w[3],unit_count)||!number(w[4],group_count)||!number(w[5],group_id,16)||!number(w[6],order_id)||!number(w[7],front_id,16)||!number(w[8],section)||!number(w[9],from)||!number(w[10],to)||!number(w[11],member_count)||member_count<1||member_count>10000||w.size()!=12+static_cast<std::size_t>(member_count)+static_cast<std::size_t>(child))return failure("expected complete guarded single front-root deletion");
 std::uint64_t parent_id{};
 if (child && (!number(w.back(), parent_id, 16) || !parent_id))
     return failure("exact direct parent handle required");
 iron::NativeArmyHierarchy before;std::string error;if(!iron::read_native_army_hierarchy(image,w[2],before,error))return failure(error);
 if(!before.membership.paused||before.membership.date_raw!=date||before.membership.units.size()!=static_cast<std::size_t>(unit_count)||before.groups.size()!=static_cast<std::size_t>(group_count))return failure("captured date or inventory changed");
 const auto group=std::find_if(before.groups.begin(),before.groups.end(),[&](const auto& g){return g.handle==group_id;});if (group == before.groups.end() || !direct_parent_matches(before, *group, parent_id))
     return failure("requires exact ordinary army and parent");
 const auto* isolated_army = child ? &*group : nullptr;
 std::vector<A> roots,other,children,secondary,assigned;if(!array(group->pointer,0x98,roots)||roots.size()!=1||!array(group->pointer,0xb0,other)||!other.empty()||!array(group->pointer,0xc8,other)||!other.empty())return failure("requires exactly one direct root and no other plans");
 const A root=roots[0];A vt{},owner{};int actual_id{},kind{},sid{};std::uint64_t fh{};std::int64_t l{},r{};unsigned char active{},special{},branch{};
 if(!read(root,vt)||vt!=image+0x2a026e8||!read(root+0x38,owner)||owner!=group->pointer||!read(root+0x244,actual_id)||actual_id!=order_id||!read(root+0x30,kind)||kind!=2||!read(root+0x258,fh)||fh!=front_id||!read(root+0x260,sid)||sid!=section||!read(root+0x268,l)||l!=from||!read(root+0x270,r)||r!=to||!read(root+0x248,active)||active!=0||!read(root+0x298,special)||special!=0||!read(root+0x299,branch)||branch!=0||!array(root,0x1f8,children)||!children.empty()||!array(root,0x2d0,secondary)||!secondary.empty()||!array(root,0x210,assigned)||assigned.size()!=static_cast<std::size_t>(member_count))return failure("requires exact stopped ordinary leaf front root");
 std::vector<std::uint64_t> expected,actual;for(int i=0;i<member_count;++i){std::uint64_t id{};if(!number(w[12+i],id,16))return failure("bad complete assigned units");expected.push_back(id);}
 for(A ptr:assigned){const auto found=std::find_if(before.membership.units.begin(),before.membership.units.end(),[&](const auto& u){return u.pointer+0xb8==ptr&&u.army_handle==group_id;});if(found==before.membership.units.end())return failure("assigned unit not current own army member");actual.push_back(found->handle);}
 std::sort(actual.begin(),actual.end());std::sort(expected.begin(),expected.end());auto members=group->member_handles;std::sort(members.begin(),members.end());if(actual!=expected||actual!=members||std::adjacent_find(expected.begin(),expected.end())!=expected.end())return failure("complete root/army assigned units changed");
 const auto baseline=read_run("list "+std::string(w[2]), isolated_army);if(!baseline.starts_with("{\"ok\":true"))return baseline;
 std::ostringstream key;key<<"{\"army_handle\":\"0x"<<std::hex<<group_id<<"\"";const auto begin=baseline.find(key.str());auto end=baseline.find("},{\"army_handle\":",begin+1);if(end==baseline.npos)end=baseline.size()-2;else ++end;
 const auto desired=baseline.substr(0,begin)+key.str()+",\"root_ids_98\":[],\"root_ids_b0\":[],\"root_ids_c8\":[],\"orders\":[]}"+baseline.substr(end);
 using Allocate=void* (__fastcall*)(std::size_t);const A object=reinterpret_cast<A>(reinterpret_cast<Allocate>(image+0x25a01dc)(0x38));if(!object)return failure("allocation failed");
 using Ctor=void* (__fastcall*)(void*,void*,int);reinterpret_cast<Ctor>(image+0x18c89d0)(reinterpret_cast<void*>(object),reinterpret_cast<void*>(group->pointer),order_id);
 std::uint64_t cg{};int ci{};const bool verified=read(object,vt)&&vt==image+0x2a84c20&&read(object+0x28,cg)&&cg==group_id&&read(object+0x30,ci)&&ci==order_id;
 using Can=bool (__fastcall*)(void*);const bool can=verified&&reinterpret_cast<Can>(image+0x18def50)(reinterpret_cast<void*>(object));using Destroy=void* (__fastcall*)(void*,unsigned);const auto destroy=reinterpret_cast<Destroy>(image+0xe220f0);
 iron::NativeArmyHierarchy after;const bool unchanged=baseline==read_run("list "+std::string(w[2]), isolated_army)&&iron::read_native_army_hierarchy(image,w[2],after,error)&&iron::native_army_hierarchy_json(before,w[2])==iron::native_army_hierarchy_json(after,w[2]);
 if(!verified||!unchanged){destroy(reinterpret_cast<void*>(object),1);return failure("normal delete constructor or no-change build mismatch");}
 bool accepted{},effect{};if(!post||!can)destroy(reinterpret_cast<void*>(object),1);else{
  A idler{};if(!read(image+0x33ddb10,idler)||!idler){destroy(reinterpret_cast<void*>(object),1);return failure("idler unavailable");}
  using Queue=void* (__fastcall*)(void*);using Post=bool (__fastcall*)(void*,void*,unsigned char);const auto queue=reinterpret_cast<Queue>(image+0xb8e400)(reinterpret_cast<void*>(idler));if(!queue){destroy(reinterpret_cast<void*>(object),1);return failure("queue unavailable");}
  accepted=reinterpret_cast<Post>(image+0x22c4250)(queue,reinterpret_cast<void*>(object),0);if(accepted)effect=desired==read_run("list "+std::string(w[2]), isolated_army)&&iron::read_native_army_hierarchy(image,w[2],after,error)&&iron::native_army_hierarchy_json(before,w[2])==iron::native_army_hierarchy_json(after,w[2]);
 }
 std::ostringstream out;out<<"{\"ok\":true,\"operation\":\"native_army_plan_lifecycle_v35\",\"posted\":"<<(accepted?"true":"false")<<",\"normal_constructor_verified\":true,\"probe_snapshot_unchanged\":true,\"can_execute\":"<<(can?"true":"false")<<",\"effect_verified\":"<<(effect?"true":"false")<<"}";return out.str();
}

std::string run(std::string_view payload){
 if(payload=="status")return "{\"ok\":true,\"operation\":\"native_army_plan_lifecycle_v35\",\"ready\":true,\"abi_ready\":true,\"live_validated\":true,\"experimental\":false,\"normal_command_queue\":true,\"create_full_section_front_root\":true,\"delete_single_stopped_leaf_front_root\":true,\"requires_unparented_ordinary_army\":false,\"direct_subordinate_front_lifecycle\":true,\"requires_all_members\":true,\"new_root_requires_no_existing_plans\":true,\"type2_only\":true,\"full_section_only\":true,\"type5_live_validated\":false,\"verification_mode\":\"independent_followup_rpc\"}";
 if (payload.starts_with("build_delete_root ") || payload.starts_with("post_delete_root ") ||
     payload.starts_with("build_delete_root_child ") || payload.starts_with("post_delete_root_child "))
     return delete_root(payload);
 return create_root(payload);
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
    if(!iron::sidecar::pin(image,0x18c9b20,"48895c241048894c2408555657415441")||
       !iron::sidecar::pin(image,0x18df5e0,"40534883ec20488bd94883c128e85ebc")||
       !iron::sidecar::pin(image,0x18cc970,"48895c2408574883ec20"))return 16;
    if(!iron::sidecar::pin(image,0xc56f50,"4883ec38803db686a3020048897c2430") ||
       !iron::sidecar::pin(image,0xce5ff0,"488b81c00000004885c0740d4883b8b0") ||
       !iron::sidecar::pin(image,0xc44d20,"48895c2408574883ec20488bf9488d59") ||
       !iron::sidecar::pin(image,0xc45310,"48895c240848896c2410488974241857") ||
       !iron::sidecar::pin(image,0xb8e400,"488b8930050000488b0148ffa0880000") ||
       !iron::sidecar::pin(image,0x22c4250,"48895c2408555657488dac2470ffffff") ||
       !iron::sidecar::pin(image,0xfd0895,"b970000000e83df95c0148894540488d") ||
       !iron::sidecar::pin(image,0xfd08f8,"e823928f00eb03498bc74533c0488bd0") ||
       !iron::sidecar::pin(image,0xc40500,"48895c24184889742420488954241057") ||
       !iron::sidecar::pin(image,0x18d9a30,"48895c24185556574154415541564157"))return 17;
    if(!iron::sidecar::pin(image,0x18c89d0,"48895c241048894c2408574883ec3041") ||
       !iron::sidecar::pin(image,0x18def50,"48895c2408574883ec20488bf94883c1") ||
       !iron::sidecar::pin(image,0xe220f0,"40534883ec20488d05a3d39701488bd9") ||
       !iron::sidecar::pin(image,0xfd3a13,"498b4f384883c13c8b168b013bc2741d") ||
       !iron::sidecar::pin(image,0xfd3a55,"b938000000e87dc75c01488945574885") ||
       !iron::sidecar::pin(image,0xfd3a76,"e8554f8f00eb03498bc64533c0488bd0") ||
       !iron::sidecar::pin(image,0x18d6050,"48895c241048896c2418488974242057"))return 18;
    if (!iron::sidecar::pin(image, 0xfd0771, "488b83c0000000493bc6741541807e") ||
        !iron::sidecar::pin(image, 0xfd081d, "80783900741d488b05ded24002488b") ||
        !iron::sidecar::pin(image, 0x18e5df3, "4839b178030000750c4533c0400fb6")) return 19;
    return add("native_army_plan_lifecycle_v35", callback);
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


