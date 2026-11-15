#define IRON_ARMY_ORGANIZATION_TEST_HOST 1
#include "army_root_probe_exp_v28_sidecar.cpp"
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
void* find_order(void* group,int id){if(reinterpret_cast<A>(group)!=first)return nullptr;const auto found=orders.find(id);return found==orders.end()?nullptr:reinterpret_cast<void*>(found->second);}


void* root_ctor(void* command,void* target,const std::uint64_t* front,int section,std::int64_t from,std::int64_t to,const HandleArray* input,unsigned char flag){
 const A c=reinterpret_cast<A>(command);put(c,image+0x2a856a0);put(c+0x28,*reinterpret_cast<std::uint64_t*>(reinterpret_cast<A>(target)+8));put(c+0x48,*front);put(c+0x50,section);put(c+0x58,from);put(c+0x60,to);put(c+0x6c,flag);
 std::vector<A> handles;for(int i=0;i<input->count;++i)handles.push_back(*reinterpret_cast<const std::uint64_t*>(input->data[i]+0x18));vector(c,0x30,handles);return command;
}
int main() {
    setup();hook(0xc402a0,find_order);
    hook(0x18c9b20,root_ctor);hook(0x18df5e0,native_can);hook(0x18cc970,destroy_command);
    const A front=alloc(0x100),section=alloc(0x60),province=alloc(0x100);
    put(front,image+0x29f23b0);put(front+8,std::uint64_t{0x100000042});put(front+0x18,theatre);entities[0x100000042]=front;vector(theatre,0x50,{front});vector(front,0x58,{section});
    put(section,image+0x29f2360);put(section+8,1);put(section+0x10,front);put(province,image+0x29ee358);put(province+0xa4,281);vector(section,0x30,{province});
    const char* wire="probe_new_root 60793797 GER 2 4 0xb00000035 0x100000042 1 0 100000 2 0x100000033 0x200000033 1 281";
    auto probe=call(wire);require(probe.find("\"normal_constructor_verified\":true")!=probe.npos&&probe.find("\"can_execute\":true")!=probe.npos,"exact normal ctor with CArmy pointer array and full front guard");
    require(command_allocations==1&&command_destructions==1&&post_calls==0,"construct/Can/destroy only");
    put(province+0xa4,282);require(call(wire).find("ordered section provinces changed")!=std::string::npos,"stale geometry fails before constructor");put(province+0xa4,281);

    A root=alloc(0x320),child=alloc(0x320),secondary=alloc(0x320);
    for(const auto& row:std::vector<std::pair<A,int>>{{root,3},{child,4},{secondary,5}}){put(row.first,image+0x2a026e8);put(row.first+0x244,row.second);orders[row.second]=row.first;put(row.first+0x38,first);put(row.first+0x270,std::int64_t{100000});}
    put(root+0x258,std::uint64_t{0x100000042});put(root+0x260,8);put(root+0x268,std::int64_t{12000});vector(root,0x210,{unit+0xb8,unit_two+0xb8});
    put(root+0x248,static_cast<unsigned char>(1));vector(root,0x1f8,{child});vector(root,0x2d0,{secondary});vector(first,0x98,{root});
    auto reply=call("list GER");require(reply.find("\"order_id\":3,\"executing\":true")!=reply.npos&&reply.find("\"order_id\":4")!=reply.npos&&reply.find("\"order_id\":5")!=reply.npos,"own group order forest and recursive children ids");
    require(reply.find("\"range_from\":12000,\"range_to\":100000")!=reply.npos && reply.find("\"assigned_unit_handles\":[\"0x100000033\",\"0x200000033\"]")!=reply.npos,"exact geometry and own IUnit bindings");
    require(post_calls==0&&command_allocations==1,"read only no commands or Post");
    vector(child,0x1f8,{root});reply=call("list GER");require(reply.find("cycle invalid")!=reply.npos,"cycle rejected without disclosing foreign graph");vector(child,0x1f8,{});
    put(child+0x248,static_cast<unsigned char>(2));reply=call("list GER");require(reply.find("identity resolver or cycle invalid")!=reply.npos,"unknown execution flag not labelled false");
    std::cout<<"{\"included_sidecar\":true,\"normal_group_order_lookup\":true,\"recursive_order_ids_and_execution\":true,\"read_only\":true}\n";
    for(A p:allocated)std::free(reinterpret_cast<void*>(p));VirtualFree(reinterpret_cast<void*>(image),0,MEM_RELEASE);
}
