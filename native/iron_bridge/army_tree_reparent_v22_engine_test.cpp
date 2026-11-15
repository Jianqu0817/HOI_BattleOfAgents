#define IRON_ARMY_ORGANIZATION_TEST_HOST 1
#include "army_tree_reparent_exp_v22_sidecar.cpp"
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
void* assign_ctor(void* command,const HandleArray* input,void* target,int position) {
    const A c=reinterpret_cast<A>(command);put(c,image+0x2a847a0);
    std::vector<A> values;for(int i=0;i<input->count;++i)values.push_back(*reinterpret_cast<const std::uint64_t*>(input->data[i]+8));
    vector(c,0x28,values);put(c+0x40,*reinterpret_cast<const std::uint64_t*>(reinterpret_cast<A>(target)+8));put(c+0x48,position);return command;
}
void* remove_ctor(void* command,const HandleArray* input) {
    const A c=reinterpret_cast<A>(command);put(c,image+0x2a84860);
    std::vector<A> values;for(int i=0;i<input->count;++i)values.push_back(*reinterpret_cast<const std::uint64_t*>(input->data[i]+8));
    vector(c,0x28,values);return command;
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
    const A c=reinterpret_cast<A>(command);const bool assign=*reinterpret_cast<A*>(c)==image+0x2a847a0;
    for(A h:array_items(c,0x28)) {
        const A child=entities.at(h);
        if(assign) {
            const A target=entities.at(*reinterpret_cast<std::uint64_t*>(c+0x40));
            const A old=*reinterpret_cast<A*>(child+0x1b8);
            if(old){auto siblings=array_items(old,0x230);siblings.erase(std::remove(siblings.begin(),siblings.end(),child),siblings.end());vector(old,0x230,siblings);
                if(siblings.empty()){for(A offset:{A{0x98},A{0xb0}}){auto values=array_items(theatre,offset);values.erase(std::remove(values.begin(),values.end(),old),values.end());vector(theatre,offset,values);}entities.erase(*reinterpret_cast<std::uint64_t*>(old+8));}}
            put(child+0x1b8,target);auto children=array_items(target,0x230);children.push_back(child);vector(target,0x230,children);
        } else {
            const A target=*reinterpret_cast<A*>(child+0x1b8);auto children=array_items(target,0x230);
            children.erase(std::remove(children.begin(),children.end(),child),children.end());vector(target,0x230,children);put(child+0x1b8,A{0});
            if(children.empty()) {
                for(A offset:{A{0x98},A{0xb0}}){auto values=array_items(theatre,offset);values.erase(std::remove(values.begin(),values.end(),target),values.end());vector(theatre,offset,values);}
                entities.erase(*reinterpret_cast<std::uint64_t*>(target+8));
            }
        }
    }
    return true;
}
void setup() {
    image=reinterpret_cast<A>(VirtualAlloc(nullptr,0x4000000,MEM_RESERVE|MEM_COMMIT,PAGE_EXECUTE_READWRITE));
    hook(0x25a01dc,allocate_command);hook(0x18c6ae0,assign_ctor);hook(0x18cb590,remove_ctor);
    hook(0x18de2c0,native_can);hook(0x18e0380,native_can);hook(0x13e06d0,destroy_command);hook(0x13e0570,destroy_command);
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
    setup();const A source=group(0xf00000035,true);put(first+0x1b8,source);put(empty_group+0x1b8,source);vector(source,0x230,{first,empty_group});
    for(A offset:{A{0x98},A{0xb0}}){auto values=array_items(theatre,offset);values.push_back(source);vector(theatre,offset,values);}
    const char* build="build_reparent_armies 60793797 GER 2 5 0xe00000035 1 0xc00000035 1 0xb00000035 0xf00000035 2 0x100000033 0x200000033 2 0xb00000035 0xd00000035";
    const char* post="post_reparent_armies 60793797 GER 2 5 0xe00000035 1 0xc00000035 1 0xb00000035 0xf00000035 2 0x100000033 0x200000033 2 0xb00000035 0xd00000035";
    auto reply=call(build);require(reply.find("\"constructed_verified\":true")!=reply.npos&&post_calls==0,"normal reparent build only");
    post_mutates=false;reply=call(post);require(reply.find("\"effect_verified\":false")!=reply.npos,"accepted no reparent effect false");post_mutates=true;
    reply=call(post);require(reply.find("\"effect_verified\":true")!=reply.npos&&entities.contains(0xf00000035),"source retains other child and full directory effect");
    reply=call("post_reparent_armies 60793797 GER 2 5 0xe00000035 2 0xb00000035 0xc00000035 1 0xd00000035 0xf00000035 0 1 0xd00000035");
    require(reply.find("\"effect_verified\":true")!=reply.npos&&!entities.contains(0xf00000035),"last child reparent deletes old empty parent normally");
    std::cout<<"{\"included_sidecar\":true,\"normal_reparent\":true,\"source_full_sibling_guards\":true,\"last_child_old_parent_cleanup\":true}\n";
    for(A p:allocated)std::free(reinterpret_cast<void*>(p));VirtualFree(reinterpret_cast<void*>(image),0,MEM_RELEASE);
}
