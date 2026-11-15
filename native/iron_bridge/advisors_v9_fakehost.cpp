#define IRON_ADVISORS_HOST
#include "advisors_v9_sidecar.cpp"
#include <cassert>
#include <cstdlib>
#include <iostream>
#include <unordered_map>

namespace {
constexpr U base=0x10000000,state=0x50000000,country=0x50010000,table=0x50013000,idler=0x50014000,political=0x50015000,manager=0x50016000,statuses=0x50017000,available=0x50018000,active=0x50019000,char_a=0x50020000,char_b=0x50021000,adv_a=0x50022000,adv_b=0x50023000,queue=0x50024000;
std::unordered_map<U,unsigned char> memory;
std::unordered_map<U,std::size_t> allocations;
std::string slot="army_chief";
int alloc_count{},destroy_count{},can_count{},post_count{};bool native_can=true,queue_accept=true,corrupt_ctor=false;
constexpr std::uint64_t handle_a=0x0000010000000035,handle_b=0x0000010100000035;
template<class T>void put(U p,const T&v){auto b=reinterpret_cast<const unsigned char*>(&v);for(std::size_t i=0;i<sizeof(v);++i)memory[p+i]=b[i];}
void zero(U p,std::size_t n){for(std::size_t i=0;i<n;++i)memory[p+i]=0;}
void str(U p,std::string_view v){String s;if(v.size()<=15)s=native_string(v);else{U data=0x60000000+p;std::memcpy(s.data,&data,8);s.size=v.size();s.capacity=(v.size()|15);for(std::size_t i=0;i<v.size();++i)put(data+i,v[i]);}put(p,s);}
void vec(U p,U data,int n){put(p,data);put(p+8,n);put(p+12,n);}
template<class T>T get(U p){T v{};assert(IronAdvisorsRead(p,&v,sizeof(v)));return v;}
void* token_getter(void*p){return reinterpret_cast<void*>(reinterpret_cast<U>(p)+0x48);}
void* parse(void*out,const String*s){assert(s->size==3);int tag=1;std::memcpy(out,&tag,4);return out;}
void* resolve(const std::uint64_t*h){return reinterpret_cast<void*>(*h==handle_a?char_a:*h==handle_b?char_b:*h==0x0000010200000035?0x50060000:0);}
std::string_view input_text(const String*r){const char*p=r->data;if(r->capacity>15)std::memcpy(&p,r->data,8);return {p,static_cast<std::size_t>(r->size)};}
void* lookup(void*c,const String*r){assert(input_text(r)==slot);U a=reinterpret_cast<U>(c);return reinterpret_cast<void*>(a==char_a?adv_a:a==char_b?adv_b:0);}
void* pp(void*a,std::int64_t*out){*out=get<std::int64_t>(reinterpret_cast<U>(a)+0xa8);return out;}
void* cp(void*a,std::int64_t*out){*out=get<std::int64_t>(reinterpret_cast<U>(a)+0xc0);return out;}
void* modifier(void*,std::int64_t*out,int index){assert(index==0x14b||index==0x14d);*out=0;return out;}
void* removal_pp(void*a,std::int64_t*out){*out=get<std::int64_t>(reinterpret_cast<U>(a)+0xb0);return out;}
void clone_string(unsigned char*b,const String*r){String copy=*r;if(r->size>15){U data=0x70000000;auto v=input_text(r);for(std::size_t i=0;i<v.size();++i)put(data+i,v[i]);std::memcpy(copy.data,&data,8);}std::memcpy(b,&copy,32);}
void* remove_ctor(void*p,void*c,const String*r);
void* normal_alloc(std::size_t n){assert(n==0x50||n==0x58);auto p=std::calloc(1,n);allocations[reinterpret_cast<U>(p)]=n;++alloc_count;return p;}
void* add_ctor(void*p,void*c,const String*r){auto b=reinterpret_cast<unsigned char*>(p);U vt=base+0x2a11a88;std::memcpy(b,&vt,8);auto h=get<std::uint64_t>(reinterpret_cast<U>(c)+8);if(corrupt_ctor)++h;std::memcpy(b+0x28,&h,8);clone_string(b+0x30,r);return p;}
void* remove_ctor(void*p,void*c,const String*r){add_ctor(p,c,r);U vt=base+0x2a11c08;std::memcpy(p,&vt,8);return p;}
void* replace_ctor(void*p,void*old,void*next,const String*r){auto b=reinterpret_cast<unsigned char*>(p);U vt=base+0x2a11e48;std::memcpy(b,&vt,8);auto h=get<std::uint64_t>(reinterpret_cast<U>(old)+8);std::memcpy(b+0x28,&h,8);h=get<std::uint64_t>(reinterpret_cast<U>(next)+8);if(corrupt_ctor)++h;std::memcpy(b+0x30,&h,8);clone_string(b+0x38,r);return p;}
void* destroy(void*p,unsigned flags){assert(flags==1&&allocations.erase(reinterpret_cast<U>(p))==1);std::free(p);++destroy_count;return nullptr;}
bool can(void*p,void*tooltip){assert(!tooltip&&allocations.count(reinterpret_cast<U>(p)));++can_count;return native_can;}
void* get_queue(void*p){assert(reinterpret_cast<U>(p)==idler);return reinterpret_cast<void*>(queue);}
bool post(void*q,void*p,unsigned char flag){assert(reinterpret_cast<U>(q)==queue&&flag==0);++post_count;destroy(p,1);return queue_accept;}
void init(){memory.clear();assert(allocations.empty());image=base;slot="army_chief";alloc_count=destroy_count=can_count=post_count=0;native_can=queue_accept=true;corrupt_ctor=false;
 zero(state,0xb00);zero(country,0x1200);zero(idler,0x700);zero(political,0x100);zero(manager,0x100);zero(char_a,0x100);zero(char_b,0x100);zero(adv_a,0x300);zero(adv_b,0x300);zero(statuses,32);
 put(base+0x33df9e0,std::int64_t{20000000});put(base+0x33dd6b0,state);put(base+0x33ddb10,idler);put(state+0x310,table);put(state+0x31c,3);put(table+8,country);put(table+16,country);put(state+0x520,1);put(state+0x468,1234);put(country,base+0x2864730);put(country+8,1);put(country+0xf90,political);put(country+0xff0,manager);put(country+0x1f0,std::int64_t{7000000});put(political+0xc8,country);put(political+0xe0,std::int64_t{20000000});put(idler,base+0x29e58d8);put(idler+0x6c1,(unsigned char)1);put(manager+8,country);
 vec(manager+0x10,statuses,2);put(statuses,char_a);put(statuses+9,(unsigned char)1);put(statuses+16,char_b);put(statuses+25,(unsigned char)1);
 vec(manager+0x40,available,2);put(available,adv_a);put(available+8,adv_b);vec(manager+0x58,active,1);put(active,adv_a);
 put(char_a+8,handle_a);put(char_b+8,handle_b);put(char_a+0x68,1);put(char_b+0x68,1);put(char_a,base+0x29fb0d0);put(char_b,base+0x29fb0d0);str(char_a+0x28,"display_a");str(char_b+0x28,"display_b");str(char_a+0x48,"ITA_ugo_cavallero");str(char_b+0x48,"ITA_emilio_de_bono");
 for(U a:{adv_a,adv_b}){put(a,base+0x2a231d0);str(a+0x80,slot);put(a+0xa8,std::int64_t{15000000});put(a+0xc0,std::int64_t{5000000});}put(adv_a+0x10,char_a);put(adv_b+0x10,char_b);
 put(adv_a+0xc0,std::int64_t{0});put(adv_b+0xc0,std::int64_t{0});
 for(U a:{adv_a,adv_b})put(a+0x2b0,std::int64_t{1000000});
 vec(adv_a+0xc8,0x50030000,1);vec(adv_b+0xc8,0x50030008,1);zero(0x50031000,0x300);zero(0x50032000,0x300);put(0x50031000,base+0x28678c8);put(0x50032000,base+0x28678c8);put(0x50031098,base+0x27965d8);put(0x50032098,base+0x27965d8);put(0x50030000,U{0x50031000});put(0x50030008,U{0x50032000});str(0x50031018,"army_chief_organizational_1");str(0x50032018,"army_chief_defensive_1");
}
void contains(const std::string&s,const char*part){if(s.find(part)==std::string::npos){std::cerr<<"Missing "<<part<<" in "<<s<<'\n';std::abort();}}
void rejection(const char*payload,const char*part){int before=alloc_count;contains(command(payload),part);assert(alloc_count==before&&post_count==0);}
}
bool IronAdvisorsRead(U p,void*out,std::size_t n){for(auto&[a,size]:allocations)if(p>=a&&p+n<=a+size){std::memcpy(out,reinterpret_cast<void*>(p),n);return true;}auto b=reinterpret_cast<unsigned char*>(out);for(std::size_t i=0;i<n;++i){auto it=memory.find(p+i);if(it==memory.end())return false;b[i]=it->second;}return true;}
void* IronAdvisorsFunction(U r){switch(r){case 0x5a5210:return reinterpret_cast<void*>(modifier);case 0xd73190:return reinterpret_cast<void*>(token_getter);case 0x1168ae0:return reinterpret_cast<void*>(parse);case 0x2284870:return reinterpret_cast<void*>(resolve);case 0x1023c90:return reinterpret_cast<void*>(lookup);case 0x1332160:return reinterpret_cast<void*>(pp);case 0x1332260:return reinterpret_cast<void*>(removal_pp);case 0x1330770:return reinterpret_cast<void*>(cp);case 0xb8e400:return reinterpret_cast<void*>(get_queue);case 0x25a01dc:return reinterpret_cast<void*>(normal_alloc);case 0x11cfc10:return reinterpret_cast<void*>(remove_ctor);case 0x11cc6d0:return reinterpret_cast<void*>(add_ctor);case 0x11d03f0:return reinterpret_cast<void*>(replace_ctor);case 0x11d3770:case 0x11d2f00:case 0x11d3880:return reinterpret_cast<void*>(destroy);case 0x11f1440:case 0x11ecc20:case 0x11f1910:return reinterpret_cast<void*>(can);case 0x22c4250:return reinterpret_cast<void*>(post);default:std::abort();}}
int main(){
 init();contains(command("status"),"native_advisors_v9");contains(command("status"),"\"ready\":true");contains(command("status"),"\"advisor_change\":true");
 contains(command("list ITA army_chief"),"\"command_power_cap_raw\":20000000");
 const char*q="quote ITA army_chief ITA_ugo_cavallero ITA_emilio_de_bono";
 auto initial=command(q);contains(initial,"\"command_power_cost_raw\":0");contains(initial,"\"new_allocation_debit_raw\":1000000");contains(initial,"\"expected_command_power_after_raw\":6000000");
 const char*b="change_build ITA army_chief 1234 ITA_ugo_cavallero ITA_ugo_cavallero ITA_emilio_de_bono 20000000 7000000 15000000 0 20000000,0,0,0,1000000,0,1000000,6000000,1000000";
 contains(command(b),"\"ok\":true");assert(allocations.empty()&&!post_count);
 std::string posting=b;posting.replace(7,5,"post");contains(command(posting),"\"queue_accepted\":true");assert(post_count==1&&allocations.empty());
 init();put(adv_a+0x2a8,country);put(country+0x1f8,std::int64_t{1000000});auto bound=command(q);contains(bound,"\"old_allocation_refund_raw\":1000000");contains(bound,"\"expected_command_power_after_raw\":7000000");
 rejection(b,"CP lifecycle context changed");
 put(state+0xa3a,(unsigned char)1);contains(command(q),"\"expected_command_power_after_raw\":6000000");contains(command(q),"\"expected_command_power_allocated_after_raw\":2000000");
 init();put(state+0xa35,(unsigned char)1);contains(command(q),"\"new_allocation_debit_raw\":0");contains(command(q),"\"expected_command_power_after_raw\":7000000");
 init();put(country+0x1f0,std::int64_t{500000});rejection(q,"not affordable");
 init();str(0x50032018,"different_trait");contains(command(q),"\"ok\":true");
 init();zero(0x50040000,0x500);put(adv_b+0x18,U{0x50040000});put(0x50040310,base+0x28526e0);put(0x50040368,base+0x28526e0);
 contains(command(q),"\"ok\":true"); // Non-null empty CEffect containers are valid.
 vec(0x50040318,0x50041000,1);rejection(q,"empty applied advisor effects");
 init();put(adv_a+0x2a8,country);put(country+0x1f8,std::int64_t{1000000});
 contains(command("quote ITA army_chief ITA_ugo_cavallero -"),"\"expected_command_power_after_raw\":8000000");
 contains(command("quote ITA army_chief - ITA_emilio_de_bono"),"\"expected_command_power_after_raw\":6000000");
 // Full-cap refund clamps before the subsequent allocation debit.
 put(country+0x1f0,std::int64_t{20000000});contains(command(q),"\"expected_command_power_after_raw\":19000000");
 // One-off CP is distinct from allocation; Replace charges it after allocation.
 init();put(adv_b+0xc0,std::int64_t{2000000});contains(command(q),"\"expected_command_power_after_raw\":4000000");
 // Generic runtime character identities and roles do not form a whitelist.
 init();str(char_a+0x48,"FRA_runtime_old");str(char_b+0x48,"FRA_runtime_new");contains(command("quote FRA army_chief FRA_runtime_old FRA_runtime_new"),"\"ok\":true");
 init();vec(0x500320a8,0x50050000,1);put(0x50050000,std::uint32_t{0x14b});put(0x50050008,std::int64_t{1000000});rejection(q,"resource-neutral");
 init();put(0x500320cc,1);put(0x500320c8,1);put(0x500320c0,U{0x50050000});rejection(q,"resource-neutral");
 // A generated non-advisor general may have a UTF-8 display token rather
 // than an ASCII script id. Resolve identity, then filter by runtime role first.
 init();zero(0x50060000,0x100);put(0x50060000,base+0x29fb0d0);put(0x50060008,std::uint64_t{0x0000010200000035});put(0x50060068,1);str(0x50060048,"斯塔楞 希尔");
 vec(manager+0x10,statuses,3);put(statuses+32,U{0x50060000});put(statuses+41,(unsigned char)1);
 contains(command("list GER army_chief"),"\"non_role_status_handles\":[\"0x10200000035\"]");contains(command(q),"\"ok\":true");
 // A target-role instance without a stable script ID must not disappear.
 str(char_b+0x48,"中文顾问");rejection("list GER army_chief","target advisor role lacks");
 // Native negative allocation increases CP cap; removing it loses balance at
 // the intermediate lower cap even if the replacement restores the same cap.
 init();put(base+0x33df9e0,std::int64_t{7200000});put(country+0x1f8,std::int64_t{-8000000});put(country+0x1f0,std::int64_t{15200000});put(adv_a+0x2a8,country);put(adv_a+0x2b0,std::int64_t{-1000000});put(adv_b+0x2b0,std::int64_t{-1000000});
 auto negative=command(q);contains(negative,"\"expected_command_power_after_raw\":14200000");contains(negative,"\"expected_command_power_allocated_after_raw\":-8000000");contains(negative,"\"command_power_cap_clamp_loss_raw\":1000000");contains(negative,"\"old_allocation_refund_raw\":0");contains(negative,"\"new_allocation_debit_raw\":0");
 contains(command("quote ITA army_chief ITA_ugo_cavallero -"),"\"expected_command_power_allocated_after_raw\":-7000000");
 assert(allocations.empty());std::cout<<"formal9 included-sidecar passed: actual zero-one-off + allocation debit, bound refund, no-refund/no-pay flags, cap clamp, separate one-off cost, scope/context guards, Add/Replace/Remove and normal queue\n";
}
