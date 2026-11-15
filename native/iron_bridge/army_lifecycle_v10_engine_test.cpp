#define IRON_ARMY_ORGANIZATION_TEST_HOST 1
#include "army_lifecycle_exp_v10_sidecar.cpp"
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
void* detach_ctor(void* command,const HandleArray* input,void* group,unsigned char remove,unsigned char from_parent) {
    const A c=reinterpret_cast<A>(command),g=reinterpret_cast<A>(group);
    if (remove!=1||from_parent!=0||!input||input->count<1) std::abort();
    put(c,image+0x2a84da0);put(c+0x40,*reinterpret_cast<std::uint64_t*>(g+8));
    std::vector<A> selected;for(int i=0;i<input->count;++i)selected.push_back(*reinterpret_cast<const std::uint64_t*>(input->data[i]+0x18));
    vector(c,0x28,selected);put(c+0x48,remove);put(c+0x49,from_parent);return command;
}
void* delete_ctor(void* command,void* group) { const A c=reinterpret_cast<A>(command);put(c,image+0x2a84620);put(c+0x28,*reinterpret_cast<std::uint64_t*>(reinterpret_cast<A>(group)+8));return command; }
bool native_can(void*) {return can_result;}
void* destroy_command(void*,unsigned mode) {if(mode!=1)std::abort();++command_destructions;return nullptr;}
void* queue_of(void*) {return reinterpret_cast<void*>(state);}
std::vector<A> array_items(A object,A offset) {const A data=*reinterpret_cast<A*>(object+offset);const int count=*reinterpret_cast<int*>(object+offset+12);std::vector<A> v;for(int i=0;i<count;++i)v.push_back(*reinterpret_cast<A*>(data+i*8));return v;}
void remove_group(A group) {
    for(A offset:{A{0x80},A{0xb0}}) {auto v=array_items(theatre,offset);v.erase(std::remove(v.begin(),v.end(),group),v.end());vector(theatre,offset,v);}
    entities.erase(*reinterpret_cast<std::uint64_t*>(group+8));
}
bool native_post(void*,void* command,unsigned char flag) {
    if(flag)std::abort();++post_calls;
    if(!post_mutates)return true;
    const A c=reinterpret_cast<A>(command),vt=*reinterpret_cast<A*>(c);
    const bool detach=vt==image+0x2a84da0;
    const auto group_handle=*reinterpret_cast<std::uint64_t*>(c+(detach?0x40:0x28));
    const A group=entities.at(group_handle);auto members=array_items(group,0x50);
    std::vector<A> selected;
    if(detach)for(A h:array_items(c,0x28))selected.push_back(entities.at(h)-0x10+0xb8);
    else selected=members;
    for(A sub:selected){members.erase(std::remove(members.begin(),members.end(),sub),members.end());put(sub+8,A{0});}
    vector(group,0x50,members);if(!detach||members.empty())remove_group(group);return true;
}
void setup() {
    image=reinterpret_cast<A>(VirtualAlloc(nullptr,0x4000000,MEM_RESERVE|MEM_COMMIT,PAGE_EXECUTE_READWRITE));
    hook(0x25a01dc,allocate_command);hook(0x18cb040,detach_ctor);hook(0x18c6f30,delete_ctor);
    hook(0x18e0240,native_can);hook(0x18de370,native_can);hook(0x13e06d0,destroy_command);hook(0x244930,destroy_command);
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
int main() {
    setup();
    const char* build="build_detach_members 60793797 GER 2 4 0xb00000035 2 0x100000033 0x200000033 1 0x100000033";
    const char* post="post_detach_members 60793797 GER 2 4 0xb00000035 2 0x100000033 0x200000033 1 0x100000033";
    auto reply=call(build);require(reply.find("\"can_execute\":true")!=reply.npos&&post_calls==0,"construct/Can only and no Post");
    require(command_destructions==command_allocations,"owned probe command is destroyed");
    reply=call("post_detach_members 60793797 GER 2 4 0xb00000035 1 0x100000033 1 0x100000033");
    require(reply.find("membership changed")!=reply.npos&&post_calls==0,"full source guard rejects stale wire");
    can_result=false;reply=call(post);require(reply.find("\"can_execute\":false")!=reply.npos&&post_calls==0,"native rejection no Post");can_result=true;
    post_mutates=false;reply=call(post);require(reply.find("\"queue_accepted\":true")!=reply.npos&&reply.find("\"effect_verified\":false")!=reply.npos,"queue accepted without effect remains unverified");post_mutates=true;
    reply=call(post);require(reply.find("\"effect_verified\":true")!=reply.npos,"normal subset detach complete inventory effect");
    require(entities.contains(0xb00000035),"nonempty source persists");
    reply=call("build_delete_army 60793797 GER 2 4 0xb00000035 1 0x200000033");require(reply.find("\"can_execute\":true")!=reply.npos,"delete normal ctor/Can probe");
    const int before=post_calls;reply=call("post_delete_army 60793797 GER 2 4 0xc00000035 0");require(reply.find("top-level")!=reply.npos&&post_calls==before,"child group deletion is outside enabled contract");
    reply=call("post_delete_army 60793797 GER 2 4 0xb00000035 1 0x200000033");require(reply.find("\"effect_verified\":true")!=reply.npos&&!entities.contains(0xb00000035),"normal deletion detaches all remaining members and unregisters only source");
    // Last-member detach invokes normal empty-source cleanup, rather than preserving a phantom empty army.
    put(unit+0xc0,empty_group);vector(empty_group,0x50,{unit+0xb8});
    reply=call("post_detach_members 60793797 GER 2 3 0xd00000035 1 0x100000033 1 0x100000033");
    require(reply.find("\"effect_verified\":true")!=reply.npos&&!entities.contains(0xd00000035),"last-member detach validates automatic source deletion");
    std::cout<<"{\"included_sidecar\":true,\"detach_and_delete_normal_commands\":true,\"complete_registered_inventory_effect_guards\":true,\"can_reject_and_no_effect_negative\":true,\"last_member_auto_cleanup\":true}\n";
    for(A p:allocated)std::free(reinterpret_cast<void*>(p));VirtualFree(reinterpret_cast<void*>(image),0,MEM_RELEASE);
}
