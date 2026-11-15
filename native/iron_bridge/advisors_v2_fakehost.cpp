#define IRON_ADVISORS_HOST
#include "advisors_v2_sidecar.cpp"
#include <cassert>
#include <cstdlib>
#include <iostream>
#include <unordered_map>

namespace {
constexpr U base=0x10000000,state=0x50000000,country=0x50010000,table=0x50013000,idler=0x50014000,political=0x50015000,manager=0x50016000,statuses=0x50017000,available=0x50018000,active=0x50019000,char_a=0x50020000,char_b=0x50021000,adv_a=0x50022000,adv_b=0x50023000,queue=0x50024000;
std::unordered_map<U,unsigned char> memory;
std::unordered_map<U,std::size_t> allocations;
int alloc_count{},destroy_count{},can_count{},post_count{};bool native_can=true,queue_accept=true,corrupt_ctor=false;
constexpr std::uint64_t handle_a=0x0000010000000035,handle_b=0x0000010100000035;
template<class T>void put(U p,const T&v){auto b=reinterpret_cast<const unsigned char*>(&v);for(std::size_t i=0;i<sizeof(v);++i)memory[p+i]=b[i];}
void zero(U p,std::size_t n){for(std::size_t i=0;i<n;++i)memory[p+i]=0;}
void str(U p,std::string_view v){String s;if(v.size()<=15)s=native_string(v);else{U data=0x60000000+p;std::memcpy(s.data,&data,8);s.size=v.size();s.capacity=(v.size()|15);for(std::size_t i=0;i<v.size();++i)put(data+i,v[i]);}put(p,s);}
void vec(U p,U data,int n){put(p,data);put(p+8,n);put(p+12,n);}
template<class T>T get(U p){T v{};assert(IronAdvisorsRead(p,&v,sizeof(v)));return v;}
void* token_getter(void*p){return reinterpret_cast<void*>(reinterpret_cast<U>(p)+0x48);}
void* parse(void*out,const String*s){int tag=std::string_view(s->data,s->size)=="GER"?1:2;std::memcpy(out,&tag,4);return out;}
void* resolve(const std::uint64_t*h){return reinterpret_cast<void*>(*h==handle_a?char_a:*h==handle_b?char_b:0);}
void* lookup(void*c,const String*r){assert(std::string_view(r->data,r->size)==slot);U a=reinterpret_cast<U>(c);return reinterpret_cast<void*>(a==char_a?adv_a:a==char_b?adv_b:0);}
void* pp(void*a,std::int64_t*out){*out=get<std::int64_t>(reinterpret_cast<U>(a)+0xa8);return out;}
void* cp(void*a,std::int64_t*out){*out=get<std::int64_t>(reinterpret_cast<U>(a)+0xc0);return out;}
void* normal_alloc(std::size_t n){assert(n==0x50||n==0x58);auto p=std::calloc(1,n);allocations[reinterpret_cast<U>(p)]=n;++alloc_count;return p;}
void* add_ctor(void*p,void*c,const String*r){auto b=reinterpret_cast<unsigned char*>(p);U vt=base+0x2a11a88;std::memcpy(b,&vt,8);auto h=get<std::uint64_t>(reinterpret_cast<U>(c)+8);if(corrupt_ctor)++h;std::memcpy(b+0x28,&h,8);std::memcpy(b+0x30,r,32);return p;}
void* replace_ctor(void*p,void*old,void*next,const String*r){auto b=reinterpret_cast<unsigned char*>(p);U vt=base+0x2a11e48;std::memcpy(b,&vt,8);auto h=get<std::uint64_t>(reinterpret_cast<U>(old)+8);std::memcpy(b+0x28,&h,8);h=get<std::uint64_t>(reinterpret_cast<U>(next)+8);if(corrupt_ctor)++h;std::memcpy(b+0x30,&h,8);std::memcpy(b+0x38,r,32);return p;}
void* destroy(void*p,unsigned flags){assert(flags==1&&allocations.erase(reinterpret_cast<U>(p))==1);std::free(p);++destroy_count;return nullptr;}
bool can(void*p,void*tooltip){assert(!tooltip&&allocations.count(reinterpret_cast<U>(p)));++can_count;return native_can;}
void* get_queue(void*p){assert(reinterpret_cast<U>(p)==idler);return reinterpret_cast<void*>(queue);}
bool post(void*q,void*p,unsigned char flag){assert(reinterpret_cast<U>(q)==queue&&flag==0);++post_count;destroy(p,1);return queue_accept;}
void init(){memory.clear();assert(allocations.empty());image=base;alloc_count=destroy_count=can_count=post_count=0;native_can=queue_accept=true;corrupt_ctor=false;
 zero(state,0x600);zero(country,0x1200);zero(idler,0x700);zero(political,0x100);zero(manager,0x100);zero(char_a,0x100);zero(char_b,0x100);zero(adv_a,0x300);zero(adv_b,0x300);zero(statuses,32);
 put(base+0x33dd6b0,state);put(base+0x33ddb10,idler);put(state+0x310,table);put(state+0x31c,3);put(table+8,country);put(table+16,country);put(state+0x520,1);put(state+0x468,1234);put(country,base+0x2864730);put(country+8,1);put(country+0xf90,political);put(country+0xff0,manager);put(country+0x1f0,std::int64_t{7000000});put(political+0xc8,country);put(political+0xe0,std::int64_t{20000000});put(idler,base+0x29e58d8);put(idler+0x6c1,(unsigned char)1);put(manager+8,country);
 vec(manager+0x10,statuses,2);put(statuses,char_a);put(statuses+9,(unsigned char)1);put(statuses+16,char_b);put(statuses+25,(unsigned char)1);
 vec(manager+0x40,available,2);put(available,adv_a);put(available+8,adv_b);vec(manager+0x58,active,1);put(active,adv_a);
 put(char_a+8,handle_a);put(char_b+8,handle_b);put(char_a+0x68,1);put(char_b+0x68,1);put(char_a,base+0x29fb0d0);put(char_b,base+0x29fb0d0);str(char_a+0x28,"display_a");str(char_b+0x28,"display_b");str(char_a+0x48,"old_chief");str(char_b+0x48,"new_chief");
 for(U a:{adv_a,adv_b}){put(a,base+0x2a231d0);str(a+0x80,slot);put(a+0xa8,std::int64_t{15000000});put(a+0xc0,std::int64_t{5000000});}put(adv_a+0x10,char_a);put(adv_b+0x10,char_b);
}
void contains(const std::string&s,const char*part){if(s.find(part)==std::string::npos){std::cerr<<"Missing "<<part<<" in "<<s<<'\n';std::abort();}}
void rejection(const char*payload,const char*part){int before=alloc_count;contains(command(payload),part);assert(alloc_count==before&&post_count==0);}
}
bool IronAdvisorsRead(U p,void*out,std::size_t n){for(auto&[a,size]:allocations)if(p>=a&&p+n<=a+size){std::memcpy(out,reinterpret_cast<void*>(p),n);return true;}auto b=reinterpret_cast<unsigned char*>(out);for(std::size_t i=0;i<n;++i){auto it=memory.find(p+i);if(it==memory.end())return false;b[i]=it->second;}return true;}
void* IronAdvisorsFunction(U r){switch(r){case 0xd73190:return reinterpret_cast<void*>(token_getter);case 0x1168ae0:return reinterpret_cast<void*>(parse);case 0x2284870:return reinterpret_cast<void*>(resolve);case 0x1023c90:return reinterpret_cast<void*>(lookup);case 0x1332160:return reinterpret_cast<void*>(pp);case 0x1330770:return reinterpret_cast<void*>(cp);case 0xb8e400:return reinterpret_cast<void*>(get_queue);case 0x25a01dc:return reinterpret_cast<void*>(normal_alloc);case 0x11cc6d0:return reinterpret_cast<void*>(add_ctor);case 0x11d03f0:return reinterpret_cast<void*>(replace_ctor);case 0x11d2f00:case 0x11d3880:return reinterpret_cast<void*>(destroy);case 0x11ecc20:case 0x11f1910:return reinterpret_cast<void*>(can);case 0x22c4250:return reinterpret_cast<void*>(post);default:std::abort();}}
int main(){
 init();contains(command("status"),"\"ready\":false");contains(command("list GER"),"new_chief");assert(!alloc_count);
 contains(command("quote GER old_chief new_chief"),"\"native_can_execute\":true");assert(alloc_count==1&&destroy_count==1&&!post_count);
 const char* build="appoint_build GER 1234 old_chief new_chief 20000000 7000000 15000000 5000000";
 const char* posting="appoint_post GER 1234 old_chief new_chief 20000000 7000000 15000000 5000000";
 contains(command(build),"\"posted\":false");assert(allocations.empty());
 rejection("appoint_build GER 1235 old_chief new_chief 20000000 7000000 15000000 5000000","date changed");
 rejection("appoint_build GER 1234 old_chief new_chief 1 7000000 15000000 5000000","resources changed");
 rejection("appoint_build GER 1234 old_chief new_chief 20000000 7000000 1 5000000","cost changed");
 rejection("quote GER - new_chief","slot changed");rejection("quote GER old_chief old_chief","unselected");rejection("quote GER old_chief static_template","own-country");
 put(statuses+25,(unsigned char)0);rejection("quote GER old_chief new_chief","own-country");put(statuses+25,(unsigned char)1);
 put(manager+0x4c,1);rejection("quote GER old_chief new_chief","own-country");put(manager+0x4c,2);
 put(state+0x520,2);rejection("list GER","played country");put(state+0x520,1);
 put(idler+0x6c1,(unsigned char)0);rejection("quote GER old_chief new_chief","paused");put(idler+0x6c1,(unsigned char)1);
 put(char_b+0x68,2);rejection("list GER","snapshot unavailable");put(char_b+0x68,1);
 native_can=false;contains(command(posting),"\"native_can_execute\":false");assert(!post_count&&allocations.empty());native_can=true;
 corrupt_ctor=true;contains(command(build),"fields did not match");assert(allocations.empty());corrupt_ctor=false;
 contains(command(posting),"\"queue_accepted\":true");assert(post_count==1&&allocations.empty());
 init();put(manager+0x64,0);contains(command("quote GER - new_chief"),"\"constructed_verified\":true");contains(command("appoint_build GER 1234 - new_chief 20000000 7000000 15000000 5000000"),"\"ok\":true");assert(allocations.empty()&&!post_count);
 init();put(political+0xe0,std::int64_t{1});contains(command("appoint_post GER 1234 old_chief new_chief 1 7000000 15000000 5000000"),"\"affordable\":false");assert(!post_count&&allocations.empty());
 init();queue_accept=false;contains(command(posting),"\"queue_accepted\":false");assert(post_count==1&&allocations.empty());
 init();str(char_a+0x28,"ITALIAN_display_name_not_ID");str(char_b+0x48,"ITA_army_chief_long_token");contains(command("quote GER old_chief ITA_army_chief_long_token"),"\"constructed_verified\":true");assert(allocations.empty());
 std::cout<<"actual included advisor sidecar fakehost passed: own pool, role instance, old slot, both currencies, add/replace construction, native Can, normal post, rejection and destruction\n";
}
