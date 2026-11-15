#define IRON_ARMY_ORGANIZATION_TEST_HOST 1
#include "army_commanders_exp_v19_sidecar.cpp"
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
void* commander_ctor(void* object,void* leader,void* group,unsigned char flag){A c=reinterpret_cast<A>(object);put(c,image+0x2a85e20);put(c+0x28,leader?*reinterpret_cast<std::uint64_t*>(reinterpret_cast<A>(leader)+8):std::uint64_t{0});put(c+0x30,*reinterpret_cast<std::uint64_t*>(reinterpret_cast<A>(group)+8));put(c+0x38,flag);return object;}
void* quote_leader(void*,std::int64_t* value,void* tooltip){if(tooltip)std::abort();*value=200000;return value;}
bool row_available=true;bool normal_available(void*){return row_available;}
bool normal_special(void*){return false;}
bool commander_post(void*,void* object,unsigned char flag) {
    if(flag)std::abort();++post_calls;if(!post_mutates)return true;
    const A c=reinterpret_cast<A>(object);const auto new_handle=*reinterpret_cast<std::uint64_t*>(c+0x28),group_handle=*reinterpret_cast<std::uint64_t*>(c+0x30);
    const A g=entities.at(group_handle),old=*reinterpret_cast<A*>(g+0x88),next=new_handle?entities.at(new_handle):0;
    if(old)put(old+0x1048,std::uint64_t{0});if(next)put(next+0x1048,group_handle);put(g+0x88,next);
    if(next)put(country+0x1f0,*reinterpret_cast<std::int64_t*>(country+0x1f0)-200000);
    return true;
}
int main() {
    setup();hook(0xc6ad70,quote_leader);hook(0x18cb980,commander_ctor);hook(0x18e0540,native_can);hook(0xe22190,destroy_command);hook(0xc479f0,normal_special);hook(0xc677b0,normal_available);hook(0x22c4250,commander_post);
    A manager=alloc(0x180),character=alloc(0x200),leader=alloc(0x1100),statuses=alloc(16);
    put(country+0xff0,manager);put(country+0x1f0,std::int64_t{10000000});put(manager,image+0x2a06b48);put(manager+8,country);
    put(character,image+0x29fb0d0);put(character+8,std::uint64_t{0x5100000049});put(character+0x68,8);put(character+0xa8,leader);
    put(leader,image+0x29d2648);put(leader+8,std::uint64_t{0x910000005});put(leader+0x120,8);put(leader+0xf48,std::uint64_t{0x5100000049});put(leader+0x1048,std::uint64_t{0xb00000035});
    entities[0x910000005]=leader;put(first+0x88,leader);vector(manager,0x70,{leader});
    put(statuses,character);put(statuses+9,static_cast<unsigned char>(1));put(manager+0x10,statuses);put(manager+0x18,1);put(manager+0x1c,1);
    auto reply=call("list GER");require(reply.find("\"ok\":true")!=reply.npos&&reply.find("\"assignment_cost_raw\":200000")!=reply.npos,"own role binding and normal quote");
    require(post_calls==0&&command_allocations==0,"read only no command allocation or Post");
    reply=call("build_set_commander 60793797 GER 0xb00000035 0x910000005 0x0 10000000 0");
    require(reply.find("\"constructed_verified\":true")!=reply.npos&&post_calls==0,"normal Remove build/Can no Post");
    reply=call("post_set_commander 60793797 GER 0xb00000035 0x910000005 0x0 10000000 0");
    require(reply.find("\"effect_verified\":true")!=reply.npos,"Remove exact full leader/group bindings and unchanged CP");
    row_available=false;const int gated_posts=post_calls;
    reply=call("post_set_commander 60793797 GER 0xb00000035 0x0 0x910000005 10000000 200000");
    require(reply.find("GUI commander row availability rejected")!=reply.npos&&post_calls==gated_posts,"normal GUI gate independent of Can blocks hidden/unavailable commander");row_available=true;
    post_mutates=false;reply=call("post_set_commander 60793797 GER 0xb00000035 0x0 0x910000005 10000000 200000");
    require(reply.find("\"effect_verified\":false")!=reply.npos,"accepted without assignment/fee effect false");post_mutates=true;
    reply=call("post_set_commander 60793797 GER 0xb00000035 0x0 0x910000005 10000000 200000");
    require(reply.find("\"effect_verified\":true")!=reply.npos&&*reinterpret_cast<std::int64_t*>(country+0x1f0)==9800000,"Add exact assignment plus normal quote fee debit");
    can_result=false;const int posts=post_calls;reply=call("post_set_commander 60793797 GER 0xb00000035 0x910000005 0x0 9800000 0");
    require(reply.find("\"can_execute\":false")!=reply.npos&&post_calls==posts,"Can false not posted");can_result=true;
    put(leader+0x120,9);reply=call("list GER");require(reply.find("binding invalid")!=reply.npos,"foreign leader not leaked");put(leader+0x120,8);
    put(leader+0x1048,std::uint64_t{0xc00000035});reply=call("list GER");require(reply.find("backlink mismatch")!=reply.npos,"group/leader backlink mismatch rejected");
    std::cout<<"{\"included_sidecar\":true,\"own_role_binding\":true,\"normal_quote\":true,\"normal_commander_lifecycle\":true}\n";
    for(A p:allocated)std::free(reinterpret_cast<void*>(p));VirtualFree(reinterpret_cast<void*>(image),0,MEM_RELEASE);
}
