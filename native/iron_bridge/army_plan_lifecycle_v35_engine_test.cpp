#define IRON_ARMY_ORGANIZATION_TEST_HOST 1
#include "army_plan_lifecycle_v35_sidecar.cpp"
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
void* find_order(void* group, int id) {
    const auto found = orders.find(id);
    return found == orders.end() || *reinterpret_cast<A*>(found->second + 0x38) != reinterpret_cast<A>(group)
        ? nullptr : reinterpret_cast<void*>(found->second);
}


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

void* delete_ctor(void* command,void* target,int id){const A c=reinterpret_cast<A>(command);put(c,image+0x2a84c20);put(c+0x28,*reinterpret_cast<std::uint64_t*>(reinterpret_cast<A>(target)+8));put(c+0x30,id);return command;}
bool delete_post(void*,void*,unsigned char flag){if(flag)std::abort();++post_calls;if(post_mutates){vector(first,0x98,{});orders.erase(6);}return true;}
int main(){
 setup();hook(0xc402a0,find_order);hook(0x18c9b20,root_ctor);hook(0x18df5e0,native_can);hook(0x18cc970,destroy_command);hook(0xc56f50,unit_enabled);hook(0xce5ff0,unit_special);hook(0xc44d20,unit_order);hook(0xc45310,unit_order);hook(0x22c4250,root_post);
 hook(0x18c89d0,delete_ctor);hook(0x18def50,native_can);hook(0xe220f0,destroy_command);
 const A front=alloc(0x100),section=alloc(0x60),province=alloc(0x100);
 put(front,image+0x29f23b0);put(front+8,std::uint64_t{0x100000042});put(front+0x18,theatre);entities[0x100000042]=front;vector(theatre,0x50,{front});vector(front,0x58,{section});put(section,image+0x29f2360);put(section+8,1);put(section+0x10,front);put(province,image+0x29ee358);put(province+0xa4,281);vector(section,0x30,{province});
 const char* build="build_new_root 60793797 GER 2 4 0xb00000035 0x100000042 1 0 100000 2 0x100000033 0x200000033 1 281";
 const char* post="post_new_root 60793797 GER 2 4 0xb00000035 0x100000042 1 0 100000 2 0x100000033 0x200000033 1 281";
 auto before=read_run("list GER");auto result=call(build);require(result.find("\"normal_constructor_verified\":true")!=result.npos&&result.find("\"gui_eligibility_verified\":true")!=result.npos&&result.find("\"can_execute\":true")!=result.npos,"normal GUI gates and exact CArmy pointer constructor");require(post_calls==0&&before==read_run("list GER"),"build no plan effect");
 gui_allow=false;require(call(post).find("normal GUI unit assignment gate rejected")!=std::string::npos&&post_calls==0,"GUI failure prevents construct/Post");gui_allow=true;
 put(province+0xa4,282);require(call(post).find("ordered section provinces changed")!=std::string::npos&&post_calls==0,"complete geometry guard");put(province+0xa4,281);
 post_mutates=false;result=call(post);require(result.find("\"posted\":true")!=result.npos&&result.find("\"effect_verified\":false")!=result.npos,"queue accept is not creation");post_mutates=true;
 result=call(post);require(result.find("\"effect_verified\":true")!=result.npos&&result.find("\"created_order_id\":6")!=result.npos,"new normal root exact geometry assigned-unit and other-group ledger");
 require(call(post).find("requires no existing plans")!=std::string::npos&&post_calls==2,"cannot overwrite existing root or blindly resend");

 const char* delete_build="build_delete_root 60793797 GER 2 4 0xb00000035 6 0x100000042 1 0 100000 2 0x100000033 0x200000033";
 const char* delete_wire="post_delete_root 60793797 GER 2 4 0xb00000035 6 0x100000042 1 0 100000 2 0x100000033 0x200000033";
 const A new_root=orders.at(6);const auto allocated_before=command_allocations;
 for(int kind:{1,5,6}){put(new_root+0x30,kind);require(call(delete_wire).find("requires exact stopped ordinary leaf front root")!=std::string::npos&&command_allocations==allocated_before&&post_calls==2,"non-live-validated type1/5/6 rejected before allocation/Post");}put(new_root+0x30,2);
 auto del=call(delete_build);require(del.find("\"normal_constructor_verified\":true")!=del.npos&&post_calls==2,"paired normal type2 Delete build no mutation");
 hook(0x22c4250,delete_post);del=call(delete_wire);require(del.find("\"effect_verified\":true")!=del.npos&&before==read_run("list GER"),"same exact new instance normal deletion restores whole own graph");
 auto partial=std::string(build);const auto range=partial.find(" 0 100000 ");partial.replace(range,10," 0 50000 ");require(call(partial.c_str()).find("expected complete guarded new-root probe")!=std::string::npos,"formal slice exposes only live-validated full-section range");

 // Delete's range is a source guard, not a constructor input or full-section eligibility gate.
 put(new_root+0x268,std::int64_t{25000});put(new_root+0x270,std::int64_t{75000});orders[6]=new_root;vector(first,0x98,{new_root});
 const auto partial_before=read_run("list GER");const auto partial_allocations=command_allocations;const auto partial_posts=post_calls;
 require(call(delete_build).find("requires exact stopped ordinary leaf front root")!=std::string::npos&&command_allocations==partial_allocations&&post_calls==partial_posts,"wrong source range rejected before allocation/Post");
 const char* partial_delete_build="build_delete_root 60793797 GER 2 4 0xb00000035 6 0x100000042 1 25000 75000 2 0x100000033 0x200000033";
 const char* partial_delete_post="post_delete_root 60793797 GER 2 4 0xb00000035 6 0x100000042 1 25000 75000 2 0x100000033 0x200000033";
 auto partial_built=call(partial_delete_build);require(partial_built.find("\"normal_constructor_verified\":true")!=partial_built.npos&&partial_built.find("\"can_execute\":true")!=partial_built.npos&&partial_before==read_run("list GER")&&post_calls==partial_posts,"partial stopped type2 exact-range Delete build unchanged");
 auto partial_deleted=call(partial_delete_post);require(partial_deleted.find("\"effect_verified\":true")!=partial_deleted.npos&&before==read_run("list GER"),"partial type2 exact source range Delete restores full graph");
 // Attach the same ordinary army; an unrelated marshal order must remain untouched.
 put(first + 0x1b8, parent);
 vector(parent, 0x230, {first, second});
 const A marshal_order = alloc(0x400);
 put(marshal_order, image + 0x2a026e8);
 put(marshal_order + 0x38, parent);
 put(marshal_order + 0x244, 17);
 put(marshal_order + 0x30, 2);
 orders[17] = marshal_order;
 vector(parent, 0x98, {marshal_order});
 const auto child_before = read_run("list GER");
 const std::string parent_suffix = " 0xe00000035";
 const auto child_create = "post_new_root_child" + std::string(post).substr(std::string_view("post_new_root").size()) + parent_suffix;
 const auto child_remove = "post_delete_root_child" + std::string(delete_wire).substr(std::string_view("post_delete_root").size()) + parent_suffix;
 const auto child_posts = post_calls;
 const auto child_allocations = command_allocations;
 require(call(post).find("requires exact ordinary army, parent") != std::string::npos,
         "legacy creation cannot target a newly parented army");
 auto stale_child = child_create;
 stale_child.replace(stale_child.size() - parent_suffix.size(), parent_suffix.size(), " 0xc00000035");
 require(call(stale_child.c_str()).find("requires exact ordinary army, parent") != std::string::npos &&
         post_calls == child_posts && command_allocations == child_allocations,
         "stale parent rejected before command allocation");
 put(marshal_order + 0x378, first);
 require(call(child_create.c_str()).find("shares a marshal route") != std::string::npos &&
         post_calls == child_posts && command_allocations == child_allocations,
         "marshal route rejected before command allocation even with no common units");
 put(marshal_order + 0x378, A{});
 hook(0x22c4250, root_post);
 require(call(child_create.c_str()).find("\"effect_verified\":true") != std::string::npos,
         "child creation uses stock flag zero and keeps unrelated marshal order");
 vector(marshal_order, 0x210, {unit + 0xb8});
 require(call(child_remove.c_str()).find("shares a marshal route") != std::string::npos &&
         post_calls == child_posts + 1,
         "deletion leaves shared assignments alone");
 vector(marshal_order, 0x210, {});
 hook(0x22c4250, delete_post);
 require(call(child_remove.c_str()).find("\"effect_verified\":true") != std::string::npos &&
         post_calls == child_posts + 2 && child_before == read_run("list GER"),
         "exact child removal restores all groups without rewiring the parent");
 require(run("status").find("\"type5_live_validated\":false")!=std::string::npos,"type5 remains closed despite old synthetic coverage");
 std::cout<<"{\"included_sidecar\":true,\"normal_new_root_constructor\":true,\"gui_unit_gates\":true,\"complete_geometry_guard\":true,\"queue_vs_effect\":true,\"no_existing_plan_overwrite\":true,\"partial_delete_exact_source_range\":true,\"wrong_range_rejected_before_allocation\":true,\"direct_subordinate_front_lifecycle\":true,\"shared_marshal_plan_rejected\":true}\n";
 for(A ptr:allocated)std::free(reinterpret_cast<void*>(ptr));VirtualFree(reinterpret_cast<void*>(image),0,MEM_RELEASE);
}
