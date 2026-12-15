#define IRON_ARMY_ORGANIZATION_TEST_HOST 1
#include "army_plan_management_v40_sidecar.cpp"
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
A marshal_link_changed_by_can{};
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
bool native_can(void*) {
    if (marshal_link_changed_by_can) put(marshal_link_changed_by_can + 0x378, first);
    return can_result;
}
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

bool assignable_allow=true;
bool assignment_gate(void*,void* target,unsigned char){return assignable_allow&&reinterpret_cast<A>(target)==first;}
void* assign_ctor(void* command,const NativeArray* selected,void* group_node,int id,unsigned char flag){
 const A c=reinterpret_cast<A>(command);if(group_node!=reinterpret_cast<void*>(first)||flag||id!=3)std::abort();put(c,image+0x2a84ce0);put(c+0x40,std::uint64_t{0xb00000035});put(c+0x48,id);put(c+0x4c,flag);std::vector<A> handles;for(int i=0;i<selected->count;++i)handles.push_back(*reinterpret_cast<A*>(static_cast<const A*>(selected->data)[i]+0x18));vector(c,0x28,handles);return command;
}
void* unassign_ctor(void* command,const NativeArray* selected,void* group_node,unsigned char detach,unsigned char parent_flag){
 const A c=reinterpret_cast<A>(command);if(group_node!=reinterpret_cast<void*>(first)||detach||parent_flag!=1)std::abort();put(c,image+0x2a84da0);put(c+0x40,std::uint64_t{0xb00000035});put(c+0x48,detach);put(c+0x49,parent_flag);std::vector<A> handles;for(int i=0;i<selected->count;++i)handles.push_back(*reinterpret_cast<A*>(static_cast<const A*>(selected->data)[i]+0x18));vector(c,0x28,handles);return command;
}
void* execute_ctor(void* command,void* group_node,int id,unsigned char enabled,unsigned char child_groups){const A c=reinterpret_cast<A>(command);if(group_node!=reinterpret_cast<void*>(first)||id||child_groups)std::abort();put(c,image+0x2a85d60);put(c+0x28,std::uint64_t{0xb00000035});put(c+0x30,id);put(c+0x34,enabled);put(c+0x35,child_groups);return command;}
bool manage_post(void*,void* command,unsigned char flag){if(flag)std::abort();++post_calls;if(!post_mutates)return true;const A c=reinterpret_cast<A>(command),vt=*reinterpret_cast<A*>(c);
 if (vt == image + 0x2a85d60) {
    const auto target = entities.at(*reinterpret_cast<std::uint64_t*>(c + 0x28));
    const auto enabled = *reinterpret_cast<unsigned char*>(c + 0x34);
    for (const auto& [id, node] : orders) {
        (void)id;
        if (*reinterpret_cast<A*>(node + 0x38) != target || *reinterpret_cast<unsigned char*>(node + 0x299)) continue;
        put(node + 0x248, enabled);
        if (enabled && *reinterpret_cast<int*>(node + 0x60) == 43808760) put(node + 0x60, 60793797);
    }
    return true;
 }
 auto assigned=array_items(source_order,0x210);for(A handle:array_items(c,0x28)){const A sub=entities.at(handle)+0xa8;if(vt==image+0x2a84da0)assigned.erase(std::remove(assigned.begin(),assigned.end(),sub),assigned.end());else if(std::find(assigned.begin(),assigned.end(),sub)==assigned.end())assigned.push_back(sub);}vector(source_order,0x210,assigned);return true;
}
int main(){
 setup();hook(0xc402a0,find_order);hook(0xc56f50,unit_enabled);hook(0xc50dc0,assignment_gate);hook(0x18c7860,assign_ctor);hook(0x18cb040,unassign_ctor);hook(0x18c8c50,execute_ctor);hook(0x18de970,native_can);hook(0x18e0240,native_can);hook(0x18defb0,native_can);hook(0x13e06d0,destroy_command);hook(0xe220f0,destroy_command);hook(0x22c4250,manage_post);
 source_order=order(3,2);put(source_order+0x258,std::uint64_t{0x100000042});put(source_order+0x260,1);vector(source_order,0x210,{unit+0xb8,unit_two+0xb8});vector(first,0x98,{source_order});
 const auto initial=read_run("list GER");const auto command=[&](const char* verb,const char* mode,int enabled,const std::string& selection){return std::string(verb)+" 60793797 GER 2 4 0xb00000035 "+mode+" 3 "+std::to_string(enabled)+" "+selection+" "+read_run("list GER");};
 auto wire=command("build_manage","unassign",0,"1 0x100000033");auto receipt=run(wire);require(receipt.find("\"constructed_verified\":true")!=receipt.npos&&post_calls==0&&initial==read_run("list GER"),"normal exact unassign ABI/build without mutation");
 const auto allocations=command_allocations;require(run(command("post_manage","unassign",0,"2 0x100000033 0x100000033")).find("duplicate")!=std::string::npos&&command_allocations==allocations,"duplicate before allocation");
 gui_allow=false;require(run(command("post_manage","unassign",0,"1 0x100000033")).find("gate rejected")!=std::string::npos&&command_allocations==allocations,"controllability retained");gui_allow=true;assignable_allow=false;require(run(command("post_manage","unassign",0,"1 0x100000033")).find("gate rejected")!=std::string::npos&&command_allocations==allocations,"normal assignment gate retained");assignable_allow=true;
 require(run(command("post_manage","unassign",0,"1 0x100000033")).find("\"posted\":true")!=std::string::npos&&array_items(source_order,0x210)==std::vector<A>{unit_two+0xb8},"subset unassign keeps source and other member");
 require(run(wire).find("source graph changed")!=std::string::npos,"full frozen graph rejects stale selection baseline");
 require(run(command("build_manage","assign",0,"1 0x100000033")).find("\"constructed_verified\":true")!=std::string::npos,"normal assign ABI and Can");
 require(run(command("post_manage","assign",0,"1 0x100000033")).find("\"posted\":true")!=std::string::npos&&read_run("list GER")==initial,"normal assign restores exact graph");
 const A aux=order(4,2,true),arrow=order(6,1),endpoint=order(5,2);vector(source_order,0x1f8,{arrow});vector(source_order,0x2d0,{aux});vector(arrow,0x1e0,{source_order});vector(arrow,0x1f8,{endpoint});vector(endpoint,0x1e0,{arrow});vector(aux,0x2b8,{source_order});int_vector(aux,0x2a0,{5});put(endpoint+0x29c,4);vector(arrow,0x210,{unit+0xb8,unit_two+0xb8});vector(endpoint,0x210,{unit+0xb8,unit_two+0xb8});const auto stopped=read_run("list GER");
 require(run(command("build_manage","assign",0,"1 0x100000033")).find("bounded real offensive chain")!=std::string::npos,"assignment first slice explicitly leaf only");
 require(run(command("build_manage","execute",1,"0")).find("\"can_execute\":true")!=std::string::npos&&read_run("list GER")==stopped,"whole graph normal execution build");
 require(run(command("post_manage","execute",1,"0")).find("\"posted\":true")!=std::string::npos&&*reinterpret_cast<unsigned char*>(source_order+0x248)&&*reinterpret_cast<unsigned char*>(arrow+0x248)&&*reinterpret_cast<unsigned char*>(endpoint+0x248)&&!*reinterpret_cast<unsigned char*>(aux+0x248),"normal root+offensive children execute excludes auxiliary geometry");
 require(run(command("post_manage","execute",0,"0")).find("\"posted\":true")!=std::string::npos&&read_run("list GER")==stopped,"normal stop restores exact full graph");
 put(source_order+0x60,43808760);require(run(command("post_manage","execute",1,"0")).find("\"posted\":true")!=std::string::npos,"normal activation begin");require(run(command("post_manage","execute",0,"0")).find("\"posted\":true")!=std::string::npos&&*reinterpret_cast<int*>(source_order+0x60)==60793797,"stop retains normal activation date rather than raw rollback");
 // Somebody else's independent plan in the same theatre is not changed.
 put(first + 0x1b8, parent);
 vector(parent, 0x230, {first, second});
 const A sibling_front = order(8, 2);
 put(sibling_front + 0x38, second);
 vector(second, 0x98, {sibling_front});
 const A marshal_front = order(9, 2);
 const A marshal_front_child = order(10, 2);
 put(marshal_front + 0x38, parent);
 put(marshal_front + 0x248, static_cast<unsigned char>(1));
 put(marshal_front_child + 0x38, parent);
 put(marshal_front_child + 0x378, second);  // Stock routes this plan node to the other army.
 vector(parent, 0x98, {marshal_front});
 vector(marshal_front, 0x1f8, {marshal_front_child});
 vector(marshal_front_child, 0x1e0, {marshal_front});

 const auto command_child = [&](const char* verb, int enabled, const char* parent_handle = "0xe00000035") {
     return std::string(verb) + " 60793797 GER 2 4 0xb00000035 execute_child 3 "
         + std::to_string(enabled) + " 0 " + parent_handle + " " + read_run("list GER");
 };
 const auto child_baseline = read_run("list GER");
 const auto before_child_post = post_calls;
 require(run(command_child("build_manage", 1)).find("\"can_execute\":true") != std::string::npos
         && post_calls == before_child_post, "a direct subordinate army builds its own plan without posting");
 require(run(command_child("build_manage", 1, "0xd00000035")).find("recorded direct parent") != std::string::npos
         && post_calls == before_child_post, "a different frozen parent cannot authorize execution");
 require(run(command("build_manage", "execute", 1, "0")).find("recorded direct parent") != std::string::npos
         && post_calls == before_child_post, "old wire cannot drift into subordinate execution");
 require(run(command_child("post_manage", 1)).find("\"posted\":true") != std::string::npos
         && post_calls == before_child_post + 1
         && *reinterpret_cast<unsigned char*>(source_order + 0x248)
         && *reinterpret_cast<unsigned char*>(arrow + 0x248)
         && *reinterpret_cast<unsigned char*>(endpoint + 0x248)
         && !*reinterpret_cast<unsigned char*>(aux + 0x248)
         && !*reinterpret_cast<unsigned char*>(sibling_front + 0x248)
         && *reinterpret_cast<unsigned char*>(marshal_front + 0x248),
         "start changes only the selected army's executable graph");
 require(run(command_child("post_manage", 0)).find("\"posted\":true") != std::string::npos
         && post_calls == before_child_post + 2
         && read_run("list GER") == child_baseline, "stop keeps sibling, parent and the original activation date");

 const auto after_child_post = post_calls;
 vector(sibling_front, 0x210, {unit + 0xb8});
 require(run(command_child("post_manage", 1)).find("shares plan assignments") != std::string::npos
         && post_calls == after_child_post, "a sibling's assignment of the selected member is blocked");
 vector(sibling_front, 0x210, {});
 put(marshal_front_child + 0x378, first);
 require(run(command_child("post_manage", 1)).find("marshal front is linked") != std::string::npos
         && post_calls == after_child_post, "stock propagation to the marshal's routed order is blocked");
 put(marshal_front_child + 0x378, second);
 marshal_link_changed_by_can = marshal_front_child;
 require(run(command_child("post_manage", 1)).find("Can changed source graph or direct parent") != std::string::npos
         && post_calls == after_child_post, "recheck unprojected marshal link after Can");
 marshal_link_changed_by_can = 0;
 put(marshal_front_child + 0x378, second);

 std::cout << "{\"included_sidecar\":true,\"normal_assign_unassign_abi\":true,\"subset_restore\":true,\"whole_graph_execution_stop\":true,\"full_source_stale_guard\":true,\"no_ui_selection_state\":true,\"subordinate_marshal_sibling_isolation\":true}\n";
 for(A ptr:allocated)std::free(reinterpret_cast<void*>(ptr));VirtualFree(reinterpret_cast<void*>(image),0,MEM_RELEASE);
}
