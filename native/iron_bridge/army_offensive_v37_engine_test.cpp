#define IRON_ARMY_ORGANIZATION_TEST_HOST 1
#include "army_offensive_exp_v37_sidecar.cpp"
#include <array>
#include <cstring>
#include <cstdlib>
#include <iostream>
#include <unordered_map>
#include <vector>
namespace {
using A = std::uintptr_t;
std::vector<A> allocated;
std::unordered_map<std::uint64_t, A> entities;
A country{}, theatre{}, state{}, idler{}, first{}, second{}, empty_group{}, parent{}, unit{}, unit_two{};
bool can_result=true, post_mutates=true;
int post_calls{}, command_allocations{}, command_destructions{};
template<class T> void put(A address, T value) { std::memcpy(reinterpret_cast<void*>(address), &value, sizeof(value)); }
A alloc(std::size_t n) { auto p = reinterpret_cast<A>(std::calloc(1,n)); if (!p) std::abort(); allocated.push_back(p); return p; }
void vector(A object, A offset, const std::vector<A>& items) {
    const A data = items.empty() ? 0 : alloc(items.size()*8);
    for (std::size_t i=0;i<items.size();++i) put(data+i*8,items[i]);
    put(object+offset,data); put(object+offset+8,static_cast<int>(items.size()));
    put(object+offset+12,static_cast<int>(items.size())); put(object+offset+16,A{1});
}
struct NativeName { char data[16]; std::uint64_t size, capacity; };
void* parse(void* out, const NativeName* name) { if (name->size!=3 || std::memcmp(name->data,"GER",3)) return nullptr; put(reinterpret_cast<A>(out),8); return out; }
void* country_of(const int* index) { return *index==8 ? reinterpret_cast<void*>(country) : nullptr; }
void* resolve(const std::uint64_t* h) { const auto p=entities.find(*h); return p==entities.end() ? nullptr : reinterpret_cast<void*>(p->second); }
void* theatre_of(void*) { return reinterpret_cast<void*>(theatre); }
void hook(A rva, auto fn) { const A target=reinterpret_cast<A>(fn); unsigned char bytes[]{0x48,0xb8,0,0,0,0,0,0,0,0,0xff,0xe0}; std::memcpy(bytes+2,&target,8); std::memcpy(reinterpret_cast<void*>(image+rva),bytes,sizeof(bytes)); }
A group(std::uint64_t handle, bool super=false) {
    const A p=alloc(0x280); put(p,image+(super ? 0x29cee58 : 0x29cedc0)); put(p+8,handle);
    put(p+0x39,static_cast<unsigned char>(super)); put(p+0x3c,8); put(p+0x40,theatre);
    vector(p,0x50,{}); if (super) vector(p,0x230,{}); entities[handle]=p; return p;
}
void* allocate_command(std::size_t size) { ++command_allocations; return reinterpret_cast<void*>(alloc(size)); }
struct HandleArray { const std::uint64_t* data; int capacity,count; void* allocator; };
void* group_ctor(void* command,const HandleArray* input,void* target_theatre) {
    const A c=reinterpret_cast<A>(command),t=reinterpret_cast<A>(target_theatre);
    if(!input||input->count<1)std::abort();
    put(c,image+0x2a846e0);put(c+0x28,*reinterpret_cast<std::uint64_t*>(t+8));
    std::vector<A> selected;
    // Exact Windows helper18c5241: input is COrdersGroup*, handle at +8.
    for(int i=0;i<input->count;++i)selected.push_back(*reinterpret_cast<const std::uint64_t*>(input->data[i]+8));
    vector(c,0x30,selected);vector(c,0x48,{});put(c+0x60,std::uint64_t{0});put(c+0x68,-1);return command;
}
bool native_can(void*) {return can_result;}
void* destroy_command(void*,unsigned mode) {if(mode!=1)std::abort();++command_destructions;return nullptr;}
void* queue_of(void*) {return reinterpret_cast<void*>(state);}
std::vector<A> array_items(A object,A offset) {const A data=*reinterpret_cast<A*>(object+offset);const int count=*reinterpret_cast<int*>(object+offset+12);std::vector<A> v;for(int i=0;i<count;++i)v.push_back(*reinterpret_cast<A*>(data+i*8));return v;}
void remove_group(A group) {
    for(A offset:{A{0x80},A{0xb0}}) {auto v=array_items(theatre,offset);v.erase(std::remove(v.begin(),v.end(),group),v.end());vector(theatre,offset,v);}
    entities.erase(*reinterpret_cast<std::uint64_t*>(group+8));
}
bool native_post(void*,void* command,unsigned char flag) {
    if(flag)std::abort();++post_calls;if(!post_mutates)return true;
    const A c=reinterpret_cast<A>(command),created=group(0xf00000035,true);
    std::vector<A> children;
    for(A h:array_items(c,0x30)) {const A child=entities.at(h);put(child+0x1b8,created);children.push_back(child);}
    vector(created,0x230,children);
    for(A offset:{A{0x98},A{0xb0}}) {auto values=array_items(theatre,offset);values.push_back(created);vector(theatre,offset,values);}
    return true;
}
void setup() {
    image=reinterpret_cast<A>(VirtualAlloc(nullptr,0x4000000,MEM_RESERVE|MEM_COMMIT,PAGE_EXECUTE_READWRITE));
    hook(0x25a01dc,allocate_command);hook(0x18c6840,group_ctor);
    hook(0x18ddfe0,native_can);hook(0x18cc5a0,destroy_command);
    hook(0xb8e400,queue_of);hook(0x22c4250,native_post);
    hook(0x1168ae0,parse); hook(0xc07690,country_of); hook(0x2284870,resolve); hook(0xc4f0e0,theatre_of);
    country=alloc(0x1100); theatre=alloc(0x1d0); state=alloc(0x700); idler=alloc(0x700);
    const A table=alloc(9*8); put(table+8*8,country); put(image+0x33dd6b0,state); put(image+0x33ddb10,idler);
    put(state+0x310,table); put(state+0x31c,9); put(state+0x520,8); put(state+0x468,60793797);
    put(idler,image+0x29e58d8); put(idler+0x6c1,static_cast<unsigned char>(1));
    put(country,image+0x2864730); put(country+8,8);
    put(theatre,image+0x29f22b8); put(theatre+8,std::uint64_t{0x100000043}); put(theatre+0x48,8); entities[0x100000043]=theatre;
    first=group(0xb00000035); second=group(0xc00000035); empty_group=group(0xd00000035); parent=group(0xe00000035,true);
    put(second+0x1b8,parent); vector(parent,0x230,{second});
    unit=alloc(0x400); put(unit,image+0x29d6d98); put(unit+0x18,std::uint64_t{0x100000033});
    put(unit+0xc0,first); put(unit+0xb8,image+0x29d6fe8); put(unit+0xb8+8,first); put(unit+0x2a0,theatre);
    entities[0x100000033]=unit+0x10;
    unit_two=alloc(0x400);put(unit_two,image+0x29d6d98);put(unit_two+0x18,std::uint64_t{0x200000033});
    put(unit_two+0xc0,first);put(unit_two+0xb8,image+0x29d6fe8);put(unit_two+0xb8+8,first);put(unit_two+0x2a0,theatre);
    entities[0x200000033]=unit_two+0x10;vector(first,0x50,{unit+0xb8,unit_two+0xb8}); vector(country,0x290,{unit,unit_two});
    vector(theatre,0x80,{first,second,empty_group}); vector(theatre,0x98,{parent}); vector(theatre,0xb0,{first,second,empty_group,parent});
    const A unused_theatre=alloc(0x1d0); put(unused_theatre,image+0x29f22b8); put(unused_theatre+8,std::uint64_t{0x200000043}); put(unused_theatre+0x48,8); entities[0x200000043]=unused_theatre;
    vector(unused_theatre,0x80,{}); vector(unused_theatre,0x98,{}); vector(unused_theatre,0xb0,{}); vector(country,0x168,{theatre,unused_theatre});
}
void require(bool yes,const char* text) { if (!yes) {std::cerr<<text<<'\n';std::abort();} }
std::string call(const char* wire) { return callback(image,wire); }
}
std::unordered_map<int,A> orders;
void* find_order(void* owner,int id){const auto found=orders.find(id);if(found==orders.end()||*reinterpret_cast<A*>(found->second+0x38)!=reinterpret_cast<A>(owner))return nullptr;return reinterpret_cast<void*>(found->second);}


void* root_ctor(void* command,void* target,const std::uint64_t* front,int section,std::int64_t from,std::int64_t to,const HandleArray* input,unsigned char flag){
 const A c=reinterpret_cast<A>(command);put(c,image+0x2a856a0);put(c+0x28,*reinterpret_cast<std::uint64_t*>(reinterpret_cast<A>(target)+8));put(c+0x48,*front);put(c+0x50,section);put(c+0x58,from);put(c+0x60,to);put(c+0x6c,flag);
 std::vector<A> handles;for(int i=0;i<input->count;++i)handles.push_back(*reinterpret_cast<const std::uint64_t*>(input->data[i]+0x18));vector(c,0x30,handles);return command;
}

bool gui_allow=true;
bool unit_enabled(void*){return gui_allow;}
bool unit_special(void*){return false;}
void* unit_order(void*){return nullptr;}
bool root_post(void*,void* command,unsigned char flag){
 if(flag)std::abort();++post_calls;if(!post_mutates)return true;
 const A c=reinterpret_cast<A>(command),root=alloc(0x400);put(root,image+0x2a026e8);put(root+0x38,first);put(root+0x244,6);put(root+0x30,2);put(root+0x258,*reinterpret_cast<std::uint64_t*>(c+0x48));put(root+0x260,*reinterpret_cast<int*>(c+0x50));put(root+0x268,*reinterpret_cast<std::int64_t*>(c+0x58));put(root+0x270,*reinterpret_cast<std::int64_t*>(c+0x60));
 std::vector<A> assigned;for(A handle:array_items(c,0x30))assigned.push_back(entities.at(handle)+0xa8);vector(root,0x210,assigned);orders[6]=root;vector(first,0x98,{root});return true;
}

A source_order{},allocator_object{},allocator_vtable{};bool split_good=true,split_bad=false;int geometry_frees{};
void int_vector(A object,A offset,const std::vector<int>& items){const A data=items.empty()?0:alloc(items.size()*4);for(std::size_t i=0;i<items.size();++i)put(data+i*4,items[i]);put(object+offset,data);put(object+offset+8,static_cast<int>(items.size()));put(object+offset+12,static_cast<int>(items.size()));put(object+offset+16,allocator_object);}
void native_free(void*,void*){++geometry_frees;}
void array_init(void* p){auto& a=*static_cast<NativeArray*>(p);a={nullptr,0,0,reinterpret_cast<void*>(allocator_object)};}
void geometry_split(const NativeArray* input,NativeArray* out,void* parent_node,unsigned char normal){
 if(reinterpret_cast<A>(parent_node)!=source_order||normal!=1||input->count!=1)std::abort();if(split_bad){out->count=-1;return;}if(!split_good)return;
 const auto front_handle=*reinterpret_cast<std::uint64_t*>(source_order+0x258);
 const A source_area=*reinterpret_cast<A*>(entities.at(front_handle)+0x70);
 const A target_area=*reinterpret_cast<A*>(province(*static_cast<const int*>(input->data))+0xd0);
 if(!target_area||target_area!=source_area)return;
 const A data=alloc(sizeof(NativeArray)),points=alloc(4);put(points,*static_cast<const int*>(input->data));NativeArray row{reinterpret_cast<void*>(points),1,1,reinterpret_cast<void*>(allocator_object)};put(data,row);*out={reinterpret_cast<void*>(data),1,1,reinterpret_cast<void*>(allocator_object)};
}
void* map_theatre(void*,void*){return nullptr;}
void* own_unit(void* p){return reinterpret_cast<void*>(reinterpret_cast<A>(p)-0xb8);}
void* offensive_ctor(void* command,void* owner,const NativeArray* points,void* parent_node,const NativeArray* selected,unsigned char a,unsigned char b,unsigned char special,void* selected_group){
 const A c=reinterpret_cast<A>(command),g=reinterpret_cast<A>(owner),p=reinterpret_cast<A>(parent_node);if(a||b||special||owner!=selected_group||p!=source_order)std::abort();put(c,image+0x2a853a0);put(c+0x28,*reinterpret_cast<std::uint64_t*>(g+8));put(c+0x30,*reinterpret_cast<std::uint64_t*>(g+8));put(c+0x68,*reinterpret_cast<int*>(p+0x244));std::vector<int> ids;for(int i=0;i<points->count;++i)ids.push_back(static_cast<const int*>(points->data)[i]);int_vector(c,0x50,ids);std::vector<A> handles;
 for(int i=0;i<selected->count;++i){const A army=static_cast<const A*>(selected->data)[i];if(*reinterpret_cast<int*>(army+0x1d8)!=8)std::abort();handles.push_back(*reinterpret_cast<const std::uint64_t*>(army+0x18));}vector(c,0x38,handles);return command;
}
void* offensive_delete_ctor(void* command,void* owner,int id){const A c=reinterpret_cast<A>(command);put(c,image+0x2a84c20);put(c+0x28,*reinterpret_cast<std::uint64_t*>(reinterpret_cast<A>(owner)+8));put(c+0x30,id);return command;}
A order(int id,int type,bool auxiliary=false){const A p=alloc(0x400);put(p,image+0x2a026e8);put(p+0x38,first);put(p+0x244,id);put(p+0x30,type);put(p+0x299,static_cast<unsigned char>(auxiliary));put(p+0x270,std::int64_t{100000});orders[id]=p;return p;}
bool offensive_post(void*,void* command,unsigned char flags){if(flags)std::abort();++post_calls;if(!post_mutates)return true;const A c=reinterpret_cast<A>(command);const A vt=*reinterpret_cast<A*>(c);
 if(vt==image+0x2a853a0){const A aux=order(4,2,true),target_node=order(5,2),arrow=order(6,1);int_vector(aux,0x70,{282});int_vector(aux,0x2a0,{5});vector(aux,0x2b8,{source_order});int_vector(target_node,0x70,{282});put(target_node+0x29c,4);vector(target_node,0x1e0,{arrow});vector(target_node,0x210,{unit+0xb8,unit_two+0xb8});vector(arrow,0x1e0,{source_order});vector(arrow,0x1f8,{target_node});vector(arrow,0x210,{unit+0xb8,unit_two+0xb8});int_vector(arrow,0x70,{281,282});vector(source_order,0x1f8,{arrow});vector(source_order,0x2d0,{aux});}
 else{if(vt!=image+0x2a84c20||*reinterpret_cast<int*>(c+0x30)!=4)std::abort();vector(source_order,0x1f8,{});vector(source_order,0x2d0,{});orders.erase(4);orders.erase(5);orders.erase(6);}return true;
}
int main(){
 setup();hook(0xc402a0,find_order);hook(0x18c9840,offensive_ctor);hook(0x18df550,native_can);hook(0x18cc8f0,destroy_command);hook(0x18c89d0,offensive_delete_ctor);hook(0x18def50,native_can);hook(0xe220f0,destroy_command);hook(0x22c4250,offensive_post);hook(0x11f6f0,array_init);hook(0x10b8620,geometry_split);hook(0xeeed50,map_theatre);hook(0xc4f050,own_unit);hook(0xc56f50,unit_enabled);put(image+0x29d6fe8+0x28,image+0xc4f050);put(unit+0xc,static_cast<unsigned char>(0));put(unit_two+0xc,static_cast<unsigned char>(0));put(unit+0x1d8,8);put(unit_two+0x1d8,8);
 allocator_vtable=alloc(24);allocator_object=alloc(8);put(allocator_object,allocator_vtable);put(allocator_vtable+0x10,reinterpret_cast<A>(native_free));
 const A province_table=alloc(283*8),p1=alloc(0x200),p2=alloc(0x200),geo1=alloc(0x100),geo2=alloc(0x100),edge=alloc(0x30);put(state+0x2b0,province_table);put(state+0x2bc,283);put(province_table+281*8,p1);put(province_table+282*8,p2);put(p1,image+0x29ee358);put(p2,image+0x29ee358);put(p1+0xa4,281);put(p2+0xa4,282);put(p1+0xb8,geo1);put(p2+0xb8,geo2);put(geo1+0xd2,static_cast<unsigned char>(1));put(geo2+0xd2,static_cast<unsigned char>(1));put(p1+0x188,8);put(p2+0x188,7);put(geo1+0x70,edge);put(geo1+0x78,1);put(geo1+0x7c,1);put(edge+8,282);
 const A front=alloc(0x100),section=alloc(0x60);put(front,image+0x29f23b0);put(front+8,std::uint64_t{0x100000042});put(front+0x18,theatre);entities[0x100000042]=front;vector(theatre,0x50,{front});vector(front,0x58,{section});put(section,image+0x29f2360);put(section+8,1);put(section+0x10,front);vector(section,0x30,{p1});
 const A source_area=alloc(0x100),other_area=alloc(0x100);put(front+0x70,source_area);put(p2+0xd0,source_area);vector(theatre,0x18,{other_area});
 source_order=order(3,2);put(source_order+0x258,std::uint64_t{0x100000042});put(source_order+0x260,1);vector(source_order,0x210,{unit+0xb8,unit_two+0xb8});vector(first,0x98,{source_order});
 const auto before=read_run("list GER");require(before.find("\"ok\":true")!=before.npos,"complete source graph");put(source_order+0xec,27);require(before==read_run("list GER"),"display geometry cache not a gameplay stale guard");
 gui_allow=false;require(call("targets 60793797 GER 0xb00000035 3").find("normal assigned-unit GUI gate")!=std::string::npos&&command_allocations==0,"normal controllability still gates explicit API selection");gui_allow=true;
 auto targets=call("targets 60793797 GER 0xb00000035 3");require(targets.find("\"province_ids\":[282]")!=targets.npos&&geometry_frees==2&&command_allocations==0,"foreign connected area outside own theatre accepted via normal segmentation and proper local-array teardown");
 split_bad=true;require(call("targets 60793797 GER 0xb00000035 3").find("ABI invalid")!=std::string::npos&&post_calls==0,"splitter malformed layout fails without native action");split_bad=false;
 put(p2+0xd0,other_area);const auto disconnected=call("targets 60793797 GER 0xb00000035 3");require(disconnected.find("\"targets\":[]")!=std::string::npos&&command_allocations==0,"disconnected target rejected by normal splitter before allocation");put(p2+0xd0,source_area);
 const char* build="build_offensive 60793797 GER 2 4 0xb00000035 3 0x100000042 1 0 100000 2 0x100000033 0x200000033 1 282";
 const char* post="post_offensive 60793797 GER 2 4 0xb00000035 3 0x100000042 1 0 100000 2 0x100000033 0x200000033 1 282";
 auto built=call(build);require(built.find("\"constructed_verified\":true")!=built.npos&&built.find("\"can_execute\":true")!=built.npos&&before==read_run("list GER")&&post_calls==0,"normal ctor/Can accepts explicit full members while UI-selection bits stay zero, no post");
 put(geo2+0xd2,static_cast<unsigned char>(0));require(call(post).find("target not qualified")!=std::string::npos&&post_calls==0,"sea target rejected before command allocation");put(geo2+0xd2,static_cast<unsigned char>(1));
 const auto receipt=call(post);require(receipt.find("\"posted\":true")!=receipt.npos&&receipt.find("\"effect_verified\":false")!=receipt.npos,"normal queue acknowledgement does not claim effect");auto after=read_run("list GER");require(after.find("\"order_id\":4")!=after.npos&&after.find("\"order_id\":5")!=after.npos&&after.find("\"order_id\":6")!=after.npos,"independent followup graph locates three actual new order IDs");
 require(call(post).find("already has child plans")!=std::string::npos&&post_calls==1,"never overwrite/retry into an existing child graph");
 const char* del_build="build_delete_offensive 60793797 GER 2 4 0xb00000035 3 0x100000042 1 0 100000 2 0x100000033 0x200000033 1 282 4 6 5";
 const char* del_post="post_delete_offensive 60793797 GER 2 4 0xb00000035 3 0x100000042 1 0 100000 2 0x100000033 0x200000033 1 282 4 6 5";
 auto deletion=call(del_build);require(deletion.find("\"can_execute\":true")!=deletion.npos&&after==read_run("list GER")&&post_calls==1,"normal same auxiliary-instance Delete build preserves full graph");
 require(call(del_post).find("\"posted\":true")!=std::string::npos&&before==read_run("list GER")&&post_calls==2,"normal Delete of new virtual target removes child subgraph and restores exact original source plan");
 std::cout<<"{\"included_sidecar\":true,\"normal_offensive_ctor\":true,\"ordered_int32_province_geometry\":true,\"normal_splitter_and_local_destruction\":true,\"real_parent_and_auxiliary_graph\":true,\"normal_same_instance_delete\":true,\"display_cache_excluded\":true,\"ui_unselected_explicit_members_allowed\":true,\"normal_controllability_retained\":true}\n";
 for(A ptr:allocated)std::free(reinterpret_cast<void*>(ptr));VirtualFree(reinterpret_cast<void*>(image),0,MEM_RELEASE);
}
