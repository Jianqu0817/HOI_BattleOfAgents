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
bool ints(A object,A offset,std::vector<int>& out){A data{};int cap{},count{};if(!read(object+offset,data)||!read(object+offset+8,cap)||!read(object+offset+12,count)||count<0||cap<count||count>100000||(count&&!data))return false;for(int i=0;i<count;++i){int n{};if(!read(data+i*4,n))return false;out.push_back(n);}return true;}
std::string read_run(std::string_view payload) {
    const auto args=words(payload);
    if(args.size()==1&&args[0]=="status")return "{\"ok\":true,\"operation\":\"native_army_offensive_exp_v36\",\"ready\":true,\"experimental\":false,\"read_only\":true,\"writes\":false,\"own_registered_group_order_graph\":true}";
    if(args.size()!=2||args[0]!="list"||!tag(args[1]))return failure("expected list TAG; own orders read only");
    iron::NativeArmyHierarchy h;std::string error;if(!iron::read_native_army_hierarchy(image,args[1],h,error))return failure(error);
    if(!h.membership.paused)return failure("requires pause");
    struct Node {int id{},kind{},section{},source_id{};unsigned char special{},aux{},mode_a{},mode_b{};bool executing{};std::uint64_t front{};std::int64_t from{},to{};std::vector<std::uint64_t> units;std::vector<int> children,secondary,parents,aux_parents,aux_targets,provinces;};
    std::ostringstream out;out<<"{\"ok\":true,\"operation\":\"native_army_offensive_exp_v36\",\"country\":\""<<args[1]<<"\",\"date_raw\":"<<h.membership.date_raw<<",\"paused\":true,\"source\":\"own_registered_group_arrays_98_b0_c8_then_order_children_1f8_2d0\",\"front_reference_and_range_known\":true,\"groups\":[";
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
            if(!read(p+0x38,owner)||owner!=g.pointer||!read(p+0x30,node.kind)||!read(p+0x29c,node.source_id)||!read(p+0x298,node.special)||node.special>1||!read(p+0x299,node.aux)||node.aux>1||!read(p+0x118,node.mode_a)||node.mode_a>1||!read(p+0x119,node.mode_b)||node.mode_b>1||
               !read(p+0x258,node.front)||!read(p+0x260,node.section)||!read(p+0x268,node.from)||!read(p+0x270,node.to)||!array(p,0x210,assigned))return false;
            std::unordered_set<std::uint64_t> unit_ids;
            for(A ptr:assigned){const auto found_unit=std::find_if(h.membership.units.begin(),h.membership.units.end(),[&](const auto& u){return u.pointer+0xb8==ptr;});
                if(found_unit==h.membership.units.end()||!unit_ids.insert(found_unit->handle).second)return false;node.units.push_back(found_unit->handle);}

            if(!ints(p,0x70,node.provinces)||!ints(p,0x2a0,node.aux_targets))return false;
            for(A offset:{A{0x1e0},A{0x2b8}}){std::vector<A> links;if(!array(p,offset,links))return false;for(A link:links){A link_vt{},link_owner{};int link_id{};if(!read(link,link_vt)||link_vt!=image+0x2a026e8||!read(link+0x38,link_owner)||link_owner!=g.pointer||!read(link+0x244,link_id)||link_id<=0||reinterpret_cast<A>(reinterpret_cast<Find>(image+0xc402a0)(reinterpret_cast<void*>(g.pointer),link_id))!=link)return false;(offset==0x1e0?node.parents:node.aux_parents).push_back(link_id);}}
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
        for(std::size_t i=0;i<nodes.size();++i){if(i)out<<',';out<<"{\"order_id\":"<<nodes[i].id<<",\"executing\":"<<(nodes[i].executing?"true":"false")<<",\"child_order_ids\":";numbers(nodes[i].children);out<<",\"secondary_child_order_ids\":";numbers(nodes[i].secondary);const auto& n=nodes[i];out<<",\"order_type_raw\":"<<n.kind<<",\"special\":"<<(n.special?"true":"false")<<",\"is_auxiliary\":"<<(n.aux?"true":"false")<<",\"mode_flags\":["<<int(n.mode_a)<<','<<int(n.mode_b)<<"],\"auxiliary_source_id\":"<<n.source_id<<",\"source_province_ids\":";numbers(n.provinces);out<<",\"parent_order_ids\":";numbers(n.parents);out<<",\"auxiliary_parent_ids\":";numbers(n.aux_parents);out<<",\"auxiliary_target_ids\":";numbers(n.aux_targets);out<<",\"front_handle\":\"0x"<<std::hex<<n.front<<std::dec<<"\",\"section_id\":"<<n.section<<",\"range_from\":"<<n.from<<",\"range_to\":"<<n.to<<",\"assigned_unit_handles\":[";
            for(std::size_t j=0;j<n.units.size();++j){if(j)out<<',';out<<"\"0x"<<std::hex<<n.units[j]<<std::dec<<"\"";}out<<"]}";}
        out<<"]}";
    }
    out<<"]}";return out.str();
}


template<class T> bool number(std::string_view s,T& out,int base=10){if(base==16){if(!s.starts_with("0x"))return false;s.remove_prefix(2);}auto r=std::from_chars(s.data(),s.data()+s.size(),out,base);return !s.empty()&&r.ec==std::errc{}&&r.ptr==s.data()+s.size();}
using Resolve=void* (__fastcall*)(const std::uint64_t*);
using Find=void* (__fastcall*)(void*,int);
struct NativeArray {void* data{};int capacity{},count{};void* allocator{};};
bool geometry_error{};
bool release(NativeArray& a){if(!a.data)return true;A table{},fn{};if(!read(reinterpret_cast<A>(a.allocator),table)||!read(table+0x10,fn)||!fn)return false;using Free=void(__fastcall*)(void*,void*);reinterpret_cast<Free>(fn)(a.allocator,a.data);a.data=nullptr;a.capacity=a.count=0;return true;}
bool split(const std::vector<int>& ids,A parent){
 NativeArray input{const_cast<int*>(ids.data()),static_cast<int>(ids.size()),static_cast<int>(ids.size()),nullptr},output;
 using Init=void(__fastcall*)(void*);reinterpret_cast<Init>(image+0x11f6f0)(&output);
 using Split=void(__fastcall*)(const NativeArray*,NativeArray*,void*,unsigned char);reinterpret_cast<Split>(image+0x10b8620)(&input,&output,reinterpret_cast<void*>(parent),1);
 if(output.count<0||output.count>10000||output.capacity<output.count||(output.count&&!output.data)){geometry_error=true;return false;}
 bool exact=output.count==1;
 for(int i=0;i<output.count;++i){NativeArray row;if(!read(reinterpret_cast<A>(output.data)+i*sizeof(row),row)||row.count<0||row.count>100000||row.capacity<row.count||(row.count&&!row.data)){geometry_error=true;return false;}
  exact=exact&&row.count==static_cast<int>(ids.size());if(exact)for(std::size_t j=0;j<ids.size();++j){int id{};if(!read(reinterpret_cast<A>(row.data)+j*4,id)){geometry_error=true;return false;}if(id!=ids[j])exact=false;}
  if(!release(row)){geometry_error=true;return false;}
 }
 if(!release(output)){geometry_error=true;return false;}return exact;
}
A province(int id){A world_state{},table{},p{},vt{};int count{},actual{};if(id<=0||!read(image+0x33dd6b0,world_state)||!read(world_state+0x2b0,table)||!read(world_state+0x2bc,count)||count<1||count>100000||id>=count||!read(table+static_cast<A>(id)*8,p)||!read(p,vt)||vt!=image+0x29ee358||!read(p+0xa4,actual)||actual!=id)return 0;return p;}
bool ids_at(A p,A off,const std::vector<int>& expected){std::vector<A> nodes;std::vector<int> ids;if(!array(p,off,nodes))return false;for(A node:nodes){int id{};if(!read(node+0x244,id))return false;ids.push_back(id);}return ids==expected;}
bool node_flags(A p,int kind,bool auxiliary){A vt{};int actual{};unsigned char active{},special{},aux{},a{},b{};
 return read(p,vt)&&vt==image+0x2a026e8&&read(p+0x30,actual)&&actual==kind&&read(p+0x248,active)&&active==0&&read(p+0x298,special)&&special==0&&read(p+0x299,aux)&&aux==int(auxiliary)&&read(p+0x118,a)&&a==0&&read(p+0x119,b)&&b==0;
}
bool assigned(A p,const std::vector<A>& units){std::vector<A> actual;if(!array(p,0x210,actual))return false;auto expected=units;for(auto& u:expected)u+=0xb8;std::sort(actual.begin(),actual.end());std::sort(expected.begin(),expected.end());return actual==expected;}
struct Context {iron::NativeArmyHierarchy hierarchy;iron::NativeHierarchyGroup group;A parent{};int parent_id{},section{};std::uint64_t front{};std::int64_t from{},to{};std::vector<A> units;std::vector<int> border;};
bool context(std::string_view tag,int date,std::uint64_t group_id,int parent_id,Context& c,std::string& error){
 if(!iron::read_native_army_hierarchy(image,tag,c.hierarchy,error))return false;
 if(!c.hierarchy.membership.paused||c.hierarchy.membership.date_raw!=date){error="captured paused date changed";return false;}
 auto found=std::find_if(c.hierarchy.groups.begin(),c.hierarchy.groups.end(),[&](const auto& g){return g.handle==group_id;});
 if(found==c.hierarchy.groups.end()||found->army_group||found->parent_handle||found->member_handles.empty()){error="requires own unparented ordinary army and all members";return false;}c.group=*found;c.parent_id=parent_id;
 c.parent=reinterpret_cast<A>(reinterpret_cast<Find>(image+0xc402a0)(reinterpret_cast<void*>(c.group.pointer),parent_id));A owner{};
 if(!c.parent||!node_flags(c.parent,2,false)||!read(c.parent+0x38,owner)||owner!=c.group.pointer||!ids_at(c.group.pointer,0x98,{parent_id})||!ids_at(c.group.pointer,0xb0,{})||!ids_at(c.group.pointer,0xc8,{})){error="requires one own stopped ordinary source front root";return false;}
 if(!read(c.parent+0x258,c.front)||!c.front||!read(c.parent+0x260,c.section)||!read(c.parent+0x268,c.from)||!read(c.parent+0x270,c.to)){error="parent front source invalid";return false;}
 for(const auto& u:c.hierarchy.membership.units)if(u.army_handle==group_id)c.units.push_back(u.pointer);
 if(c.units.size()!=c.group.member_handles.size()||!assigned(c.parent,c.units)){error="parent must contain exactly all current army members";return false;}
 const A front=reinterpret_cast<A>(reinterpret_cast<Resolve>(image+0x2284870)(&c.front));A vt{},front_theatre{};std::vector<A> fronts,sections;
 const A own_theatre=reinterpret_cast<A>(reinterpret_cast<Resolve>(image+0x2284870)(&c.group.theatre_handle));
 if(!read(front,vt)||vt!=image+0x29f23b0||!read(front+0x18,front_theatre)||front_theatre!=own_theatre||!array(front_theatre,0x50,fronts)||std::count(fronts.begin(),fronts.end(),front)!=1||!array(front,0x58,sections)){error="parent source front not registered to own theatre";return false;}
 A selected{};for(A p:sections){int id{};A back{};if(!read(p,vt)||vt!=image+0x29f2360||!read(p+8,id)||!read(p+0x10,back)||back!=front){error="section identity invalid";return false;}if(id==c.section){if(selected){error="duplicate section";return false;}selected=p;}}
 std::vector<A> provinces;if(!selected||!array(selected,0x30,provinces)||provinces.empty()){error="source section unavailable";return false;}
 for(A p:provinces){int id{};if(!read(p+0xa4,id)||province(id)!=p){error="source province identity invalid";return false;}c.border.push_back(id);}return true;
}
bool leaf(const Context& c){return ids_at(c.parent,0x1f8,{})&&ids_at(c.parent,0x2d0,{});}
bool neighbor_targets(const Context& c,std::vector<int>& out){std::unordered_set<int> ids;
 for(int id:c.border){A geometry{},data{};int cap{},count{};const A p=province(id);if(!p||!read(p+0xb8,geometry)||!read(geometry+0x70,data)||!read(geometry+0x78,cap)||!read(geometry+0x7c,count)||count<0||count>64||cap<count)return false;
  for(int i=0;i<count;++i){int other{};if(!read(data+i*0x30+8,other)||!province(other))return false;if(std::find(c.border.begin(),c.border.end(),other)==c.border.end())ids.insert(other);}}
 out.assign(ids.begin(),ids.end());std::sort(out.begin(),out.end());return true;
}
bool legal_target(const Context& c,int id){const A p=province(id);A geometry{};unsigned char flags{};int controller{};
 if(!p||!read(p+0xb8,geometry)||!read(geometry+0xd2,flags)||!(flags&1)||!read(p+0x188,controller)||controller<=0)return false;
 using Theatre=void*(__fastcall*)(void*,void*);const A mapped_theatre=reinterpret_cast<A>(reinterpret_cast<Theatre>(image+0xeeed50)(reinterpret_cast<void*>(p),reinterpret_cast<void*>(c.group.pointer+0x3c)));
 return mapped_theatre==reinterpret_cast<A>(reinterpret_cast<Resolve>(image+0x2284870)(&c.group.theatre_handle))&&split({id},c.parent);
}
bool gui_units(const Context& c){for(A unit_ptr:c.units){A vt{},fn{};if(!read(unit_ptr+0xb8,vt)||vt!=image+0x29d6fe8||!read(vt+0x28,fn)||fn!=image+0xc4f050)return false;
 using Get=void*(__fastcall*)(void*);const A actual=reinterpret_cast<A>(reinterpret_cast<Get>(fn)(reinterpret_cast<void*>(unit_ptr+0xb8)));using Controllable=bool(__fastcall*)(void*);if(actual!=unit_ptr||!reinterpret_cast<Controllable>(image+0xc56f50)(reinterpret_cast<void*>(actual)))return false;}return true;}
std::string run(std::string_view payload){
 geometry_error=false;
 if(payload=="status")return "{\"ok\":true,\"operation\":\"native_army_offensive_exp_v36\",\"ready\":false,\"experimental\":true,\"normal_command_queue\":true,\"ordinary_offensive_create_delete\":true,\"one_adjacent_land_target\":true,\"normal_geometry_segment_gate\":true,\"own_gameplay_source_graph\":true,\"display_geometry_cache_excluded\":true,\"spearhead_airborne_naval\":false}";
 if(payload.starts_with("list "))return read_run(payload);
 const auto w=words(payload);
 if(w.size()==5&&w[0]=="targets"){
  int date{},parent_id{};std::uint64_t group_id{};if(!number(w[1],date)||!tag(w[2])||!number(w[3],group_id,16)||!number(w[4],parent_id))return failure("expected targets DATE TAG GROUP PARENT_ID");Context c;std::string error;if(!context(w[2],date,group_id,parent_id,c,error))return failure(error);if(!leaf(c)||!gui_units(c))return failure("requires ordinary leaf source and normal assigned-unit GUI gate");
  const auto before=read_run("list "+std::string(w[2]));if(!before.starts_with("{\"ok\":true"))return before;std::vector<int> candidates;if(!neighbor_targets(c,candidates))return failure("static border adjacency invalid");
  std::ostringstream out;out<<"{\"ok\":true,\"operation\":\"native_army_offensive_exp_v36\",\"country\":\""<<w[2]<<"\",\"date_raw\":"<<date<<",\"army_handle\":\"0x"<<std::hex<<group_id<<std::dec<<"\",\"parent_order_id\":"<<parent_id<<",\"scope\":\"public_geometry_and_own_normal_offensive_gate_no_force_information\",\"targets\":[";bool first=true;
  for(int id:candidates)if(legal_target(c,id)){if(!first)out<<',';first=false;out<<"{\"province_ids\":["<<id<<"],\"normal_segment_count\":1}";}
  if(geometry_error)return failure("normal geometry splitter array/allocator ABI invalid; no command allocated");
  if(before!=read_run("list "+std::string(w[2])))return failure("gameplay source changed during normal geometry qualification");out<<"]}";return out.str();
 }
 const bool post=!w.empty()&&(w[0]=="post_offensive"||w[0]=="post_delete_offensive");const bool deleting=!w.empty()&&(w[0]=="build_delete_offensive"||w[0]=="post_delete_offensive");
 int date{},unit_count{},group_count{},parent_id{},section{},member_count{},target_count{};std::uint64_t group_id{},front{};std::int64_t from{},to{};
 if(w.size()<15||(!post&&!deleting&&w[0]!="build_offensive")||!number(w[1],date)||!tag(w[2])||!number(w[3],unit_count)||!number(w[4],group_count)||!number(w[5],group_id,16)||!number(w[6],parent_id)||parent_id<=0||!number(w[7],front,16)||!number(w[8],section)||!number(w[9],from)||!number(w[10],to)||!number(w[11],member_count)||member_count<1||member_count>10000)return failure("expected guarded ordinary offensive command");
 const auto cursor=12+static_cast<std::size_t>(member_count);if(w.size()<=cursor||!number(w[cursor],target_count)||target_count!=1||w.size()!=cursor+2+(deleting?3:0))return failure("bounded route requires one target province and explicit child IDs for deletion");int target{};if(!number(w[cursor+1],target)||target<=0)return failure("invalid target province");
 Context c;std::string error;if(!context(w[2],date,group_id,parent_id,c,error))return failure(error);
 if(c.hierarchy.membership.units.size()!=static_cast<std::size_t>(unit_count)||c.hierarchy.groups.size()!=static_cast<std::size_t>(group_count)||c.front!=front||c.section!=section||c.from!=from||c.to!=to)return failure("complete own inventory or parent source geometry changed");
 std::vector<std::uint64_t> members;for(int i=0;i<member_count;++i){std::uint64_t h{};if(!number(w[12+i],h,16))return failure("bad member handle");members.push_back(h);}auto expected=c.group.member_handles;std::sort(members.begin(),members.end());std::sort(expected.begin(),expected.end());if(members!=expected||std::adjacent_find(members.begin(),members.end())!=members.end())return failure("complete army membership changed");
 const auto baseline=read_run("list "+std::string(w[2]));if(!baseline.starts_with("{\"ok\":true"))return baseline;
 A object{};using Allocate=void*(__fastcall*)(std::size_t);using Destroy=void*(__fastcall*)(void*,unsigned);Destroy destroy{};bool verified{},can{};
 if(!deleting){
  if(!leaf(c)||!gui_units(c))return failure("source already has child plans or normal unit GUI gate rejected");std::vector<int> adjacent;if(!neighbor_targets(c,adjacent)||std::find(adjacent.begin(),adjacent.end(),target)==adjacent.end()||!legal_target(c,target))return failure("target not qualified by own theatre land adjacency and normal geometry splitter");
  NativeArray provinces{&target,1,1,nullptr},units{c.units.data(),member_count,member_count,nullptr};object=reinterpret_cast<A>(reinterpret_cast<Allocate>(image+0x25a01dc)(0x70));if(!object)return failure("allocation failed");
  using Ctor=void*(__fastcall*)(void*,void*,const NativeArray*,void*,const NativeArray*,unsigned char,unsigned char,unsigned char,void*);
  reinterpret_cast<Ctor>(image+0x18c9840)(reinterpret_cast<void*>(object),reinterpret_cast<void*>(c.group.pointer),&provinces,reinterpret_cast<void*>(c.parent),&units,0,0,0,reinterpret_cast<void*>(c.group.pointer));destroy=reinterpret_cast<Destroy>(image+0x18cc8f0);
  A vt{};std::uint64_t owner{},selected{};int command_parent_id{};unsigned char a{},b{},special{};std::vector<int> points;std::vector<A> handles;
  verified=read(object,vt)&&vt==image+0x2a853a0&&read(object+0x28,owner)&&owner==group_id&&read(object+0x30,selected)&&selected==group_id&&read(object+0x68,command_parent_id)&&command_parent_id==parent_id&&read(object+0x6c,a)&&a==0&&read(object+0x6d,b)&&b==0&&read(object+0x6e,special)&&special==0&&ints(object,0x50,points)&&points==std::vector<int>{target}&&array(object,0x38,handles);
  std::vector<std::uint64_t> actual(handles.begin(),handles.end());std::sort(actual.begin(),actual.end());verified=verified&&actual==members;using Can=bool(__fastcall*)(void*);can=verified&&reinterpret_cast<Can>(image+0x18df550)(reinterpret_cast<void*>(object));
 }else{
  int aux_id{},arrow_id{},endpoint_id{};if(!number(w[cursor+2],aux_id)||!number(w[cursor+3],arrow_id)||!number(w[cursor+4],endpoint_id)||aux_id<=0||arrow_id<=0||endpoint_id<=0||aux_id==arrow_id||aux_id==endpoint_id||arrow_id==endpoint_id)return failure("exact new child IDs required");
  const auto find=[&](int id){return reinterpret_cast<A>(reinterpret_cast<Find>(image+0xc402a0)(reinterpret_cast<void*>(c.group.pointer),id));};const A aux=find(aux_id),arrow=find(arrow_id),endpoint=find(endpoint_id);A owner{};int source{};std::vector<int> points,links;
  if(!aux||!arrow||!endpoint||!node_flags(aux,2,true)||!node_flags(arrow,1,false)||!node_flags(endpoint,2,false)||!ids_at(c.parent,0x1f8,{arrow_id})||!ids_at(c.parent,0x2d0,{aux_id})||!ids_at(aux,0x2b8,{parent_id})||!ints(aux,0x2a0,links)||links!=std::vector<int>{endpoint_id}||!ids_at(arrow,0x1e0,{parent_id})||!ids_at(arrow,0x1f8,{endpoint_id})||!ids_at(endpoint,0x1e0,{arrow_id})||!ids_at(endpoint,0x1f8,{})||!ints(aux,0x70,points)||points!=std::vector<int>{target}||!ints(endpoint,0x70,points=std::vector<int>{})||points!=std::vector<int>{target}||!read(endpoint+0x29c,source)||source!=aux_id||!assigned(aux,{})||!assigned(arrow,c.units)||!assigned(endpoint,c.units))return failure("exact stopped ordinary offensive child graph or geometry/assignments changed");

  if(!ids_at(aux,0x1e0,{})||!ids_at(aux,0x1f8,{})||!ids_at(aux,0x2d0,{})||!ids_at(arrow,0x2d0,{})||!ids_at(arrow,0x2b8,{})||!ids_at(endpoint,0x2d0,{})||!ids_at(endpoint,0x2b8,{}))return failure("child subtree has extra source relationships");
  std::vector<int> aux_links;if(!ints(arrow,0x2a0,aux_links)||!aux_links.empty()||!ints(endpoint,0x2a0,aux_links=std::vector<int>{})||!aux_links.empty())return failure("child subtree has extra auxiliary target links");
  for(A node:{aux,arrow,endpoint})if(!read(node+0x38,owner)||owner!=c.group.pointer)return failure("foreign child owner");
  object=reinterpret_cast<A>(reinterpret_cast<Allocate>(image+0x25a01dc)(0x38));if(!object)return failure("allocation failed");using Ctor=void*(__fastcall*)(void*,void*,int);reinterpret_cast<Ctor>(image+0x18c89d0)(reinterpret_cast<void*>(object),reinterpret_cast<void*>(c.group.pointer),aux_id);destroy=reinterpret_cast<Destroy>(image+0xe220f0);
  A vt{};std::uint64_t owner_id{};int id{};verified=read(object,vt)&&vt==image+0x2a84c20&&read(object+0x28,owner_id)&&owner_id==group_id&&read(object+0x30,id)&&id==aux_id;using Can=bool(__fastcall*)(void*);can=verified&&reinterpret_cast<Can>(image+0x18def50)(reinterpret_cast<void*>(object));
 }
 if(!verified||baseline!=read_run("list "+std::string(w[2]))){destroy(reinterpret_cast<void*>(object),1);return failure("normal constructor or Can changed gameplay source graph");}
 bool accepted{};if(!post||!can)destroy(reinterpret_cast<void*>(object),1);else{A idler{};if(!read(image+0x33ddb10,idler)||!idler){destroy(reinterpret_cast<void*>(object),1);return failure("idler unavailable");}using Queue=void*(__fastcall*)(void*);using Post=bool(__fastcall*)(void*,void*,unsigned char);auto queue=reinterpret_cast<Queue>(image+0xb8e400)(reinterpret_cast<void*>(idler));if(!queue){destroy(reinterpret_cast<void*>(object),1);return failure("queue unavailable");}accepted=reinterpret_cast<Post>(image+0x22c4250)(queue,reinterpret_cast<void*>(object),0);}
 std::ostringstream out;out<<"{\"ok\":"<<((can&&(!post||accepted))?"true":"false")<<",\"operation\":\"native_army_offensive_exp_v36\",\"experimental\":true,\"constructed_verified\":true,\"can_execute\":"<<(can?"true":"false")<<",\"posted\":"<<(accepted?"true":"false")<<",\"queue_accepted\":"<<(accepted?"true":"false")<<",\"effect_verified\":false,\"verification_mode\":\"independent_followup_source_graph\",\"troops_moved_verified\":false}";return out.str();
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
    if(!iron::sidecar::pin(image,0x18c9840,"48895c241848894c2408555657415441") ||
       !iron::sidecar::pin(image,0x18df550,"48895c2408574883ec2083795c00488b") ||
       !iron::sidecar::pin(image,0x18d9070,"48894c24085553565741544155415641") ||
       !iron::sidecar::pin(image,0x18cc8f0,"48895c24084889742410574883ec208b") ||
       !iron::sidecar::pin(image,0xfd5e81,"b970000000e851a35c014c8bd0488985") ||
       !iron::sidecar::pin(image,0xfd5ec0,"4889542440884c243888442430c64424") ||
       !iron::sidecar::pin(image,0xfd5eed,"e84e398f00904533c0488bd0488bcbe8") ||
       !iron::sidecar::pin(image,0xfd5ccb,"488b01ff5028488bd880780c000f8460") ||
       !iron::sidecar::pin(image,0x10b8620,"4c8bdc49895b204989531049894b0855") ||
       !iron::sidecar::pin(image,0x10b0d90,"48895c2408488974241048897c241841") ||
       !iron::sidecar::pin(image,0x121c610,"498b4500498b0c044963470c8b99a400") ||
       !iron::sidecar::pin(image,0x1f76a1,"48c1e202488b01ff5008488d349d0000") ||
       !iron::sidecar::pin(image,0x11f6f0,"40534883ec208b159c43570333c04889") ||
       !iron::sidecar::pin(image,0xeeed50,"48895c24084889742410574883ec2048") ||
       !iron::sidecar::pin(image,0xc4f050,"488d8148ffffffc3cccccccccccccccc") ||
       !iron::sidecar::pin(image,0xc41bb0,"48895c2408574883ec20488bf9b9c803") ||
       !iron::sidecar::pin(image,0x10cdbf0,"48895c2410574883ec30803d101a5c02") ||
       !iron::sidecar::pin(image,0x10b4ec0,"4889742418574883ec3080b999020000") ||
       !iron::sidecar::pin(image,0x10b5010,"4889742418574883ec3080ba99020000") ||
       !iron::sidecar::pin(image,0x18d1535,"80be99020000000f84b70100004533ff") ||
       !iron::sidecar::pin(image,0x18d158b,"e870db7dff418bff44397d8c0f8e9000") ||
       !iron::sidecar::pin(image,0x18d16df,"488bcee869467eff488b06ba01000000") ||
       !iron::sidecar::pin(image,0xf08070,"498b4608488b4870448b4c31084d8b7e"))return 19;
    return add("native_army_offensive_exp_v36", callback);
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


