#define IRON_NAVY_OPERATIONS_TEST_HOST 1
#include "navy_home_v1_sidecar.cpp"
#include <cstdlib>
#include <iostream>
namespace {
using A=std::uintptr_t;A image{},co{},st{},idle{},fleet{},force{},p1{},p2{},port1{},port2{};bool allowed=true;int posts{},allocs{},destroys{};
template<class T>void put(A a,T v){memcpy(reinterpret_cast<void*>(a),&v,sizeof(v));}
A allocate(std::size_t n){return reinterpret_cast<A>(calloc(1,n));}
void vec(A a,std::initializer_list<A> xs){auto p=allocate(xs.size()*8);std::size_t n=0;for(auto x:xs)put(p+n++*8,x);put(a,p);put(a+8,static_cast<int>(n));put(a+12,static_cast<int>(n));}
void hook(A rva,auto f){A target=reinterpret_cast<A>(f);unsigned char b[]{0x48,0xb8,0,0,0,0,0,0,0,0,0xff,0xe0};memcpy(b+2,&target,8);memcpy(reinterpret_cast<void*>(image+rva),b,sizeof(b));}
void* parse(void* out,const void*){put(reinterpret_cast<A>(out),1);return out;}void* lookup(const void*){return reinterpret_cast<void*>(co);}void* queue(void*){return reinterpret_cast<void*>(st);}void* cmdalloc(std::size_t n){++allocs;return reinterpret_cast<void*>(allocate(n));}
void* port_get(void* p){return reinterpret_cast<void*>(reinterpret_cast<A>(p)==p1?port1:reinterpret_cast<A>(p)==p2?port2:0);}bool port_gate(void*,void*){return allowed;}
void* homector(void*c,void*f,void*b,unsigned char flag){if(flag)abort();A a=reinterpret_cast<A>(c);put(a,image+0x2a2b108);put(a+0x28,*reinterpret_cast<std::uint64_t*>(reinterpret_cast<A>(f)+8));put(a+0x30,*reinterpret_cast<unsigned*>(reinterpret_cast<A>(b)+0x10));return c;}
void* reinforcector(void*c,void*t,unsigned char flag){A a=reinterpret_cast<A>(c),h=*reinterpret_cast<std::uint64_t*>(reinterpret_cast<A>(t)+0x18);put(a,image+0x2a2b1c8);vec(a+0x28,{h});put(a+0x40,flag);return c;}
void* movector(void*c,const A* task,int n,int target,unsigned char append){if(n!=1)abort();A a=reinterpret_cast<A>(c);put(a,image+0x2a2ab08);vec(a+0x28,{*reinterpret_cast<std::uint64_t*>(*task+0x18)});put(a+0x40,append);put(a+0x44,target);return c;}
struct PtrArray{const A* data;int capacity,count;void* allocator;};
void* repair_ctor(void*c,const PtrArray* arr,int target,bool mode){if(arr->count!=1)abort();A a=reinterpret_cast<A>(c),h=*reinterpret_cast<std::uint64_t*>(*arr->data+0x18);put(a,image+0x2a2a388);vec(a+0x28,{h});put(a+0x40,static_cast<unsigned char>(mode));put(a+0x44,mode?target:0);put(a+0x48,static_cast<unsigned char>(!mode));put(a+0x49,static_cast<unsigned char>(mode?0:target));return c;}
void* mode_ctor(void*c,const PtrArray*a,int target){return repair_ctor(c,a,target,true);}void* split_ctor(void*c,const PtrArray*a,unsigned char target){return repair_ctor(c,a,target,false);}
bool can(void*,void*){return allowed;}void* destroy(void*,unsigned n){if(n!=1)abort();++destroys;return nullptr;}bool post(void*,void*,unsigned char n){if(n)abort();++posts;return true;}
void require(bool ok,const char* msg){if(!ok){std::cerr<<msg<<'\n';abort();}}std::string call(const char* wire){return callback(image,wire);}
void setup(){image=reinterpret_cast<A>(VirtualAlloc(nullptr,0x4000000,MEM_RESERVE|MEM_COMMIT,PAGE_EXECUTE_READWRITE));registered_image=image;hook(0x1168ae0,parse);hook(0xc07690,lookup);hook(0xb8e400,queue);hook(0x25a01dc,cmdalloc);hook(0xeedae0,port_get);hook(0xdba6e0,port_gate);hook(0x13df410,homector);hook(0x13dfa50,reinforcector);hook(0x13ef810,can);hook(0x11effe0,can);hook(0xe220f0,destroy);hook(0xf012e0,destroy);hook(0x22c4250,post);hook(0x13dbd60,movector);hook(0x13ee1f0,can);hook(0x13de080,mode_ctor);hook(0x13de370,split_ctor);hook(0x13eed70,can);hook(0x13e06d0,destroy);
 co=allocate(0x600);st=allocate(0x800);idle=allocate(0x700);fleet=allocate(0x180);force=allocate(0x800);p1=allocate(0x200);p2=allocate(0x200);port1=allocate(0x80);port2=allocate(0x80);
 put(image+0x33dd6b0,st);put(image+0x33ddb10,idle);put(co,image+0x2864730);put(co+8,1);vec(st+0x310,{0,co});put(st+0x520,1);put(st+0x468,123u);put(idle,image+0x29e58d8);put(idle+0x6c1,static_cast<unsigned char>(1));
 vec(co+0x278,{fleet});put(fleet,image+0x29df3d8);put(fleet+8,std::uint64_t{0x30000003f});put(fleet+0xa8,co);vec(fleet+0xb8,{force});put(fleet+0xd8,p1);put(force,image+0x29df900);put(force+0x18,std::uint64_t{0x50000003d});put(force+0x340,fleet);put(force+0x1f0,p1);put(force+0x360,image+0x29fb658);put(force+0x374,0u);vec(force+0x200,{});vec(fleet+0x48,{});put(p1,image+0x29ee358);put(p2,image+0x29ee358);put(p1+0xa4,1u);put(p2+0xa4,2u);vec(st+0x2b0,{0,p1,p2});put(port1,image+0x29ef8b0);put(port2,image+0x29ef8b0);put(port1+0x10,1u);put(port2+0x10,2u);
}
}
int main(){setup();require(call("status").find("\"live_validated_scope\":\"normal_home_primitive_previous_6b\"")!=std::string::npos,"normal primitive evidence scoped");
auto r=call("build_home ITA 123 0x30000003f 0x50000003d 1 2");require(r.find("\"can_execute\":true")!=r.npos&&posts==0&&destroys==allocs,"normal home build/Can/destroy");
r=call("post_home ITA 123 0x30000003f 0x50000003d 1 2");require(r.find("\"queue_accepted\":true")!=r.npos&&posts==1&&*reinterpret_cast<A*>(fleet+0xd8)==p1,"post not home effect or arrival");
for(auto wire:{"post_home ITA 123 0x30000003f - 1 2","post_home ITA 124 0x30000003f 0x50000003d 1 2","post_home ITA 123 0x30000003f 0x50000003d 2 1","post_reinforce ITA 123 0x30000003f 0x50000003d 0x50000003d 0 1","post_move ITA 123 0x30000003f 0x50000003d 1 0 - 2 0"})require(call(wire).find("\"ok\":false")!=r.npos&&posts==1,"guard/scope rejects before post");
allowed=false;r=call("post_home ITA 123 0x30000003f 0x50000003d 1 2");require(r.find("GUI rejects")!=r.npos&&posts==1,"normal GUI gate");allowed=true;put(idle+0x6c1,static_cast<unsigned char>(0));r=call("post_home ITA 123 0x30000003f 0x50000003d 1 2");require(r.find("paused")!=r.npos&&posts==1,"paused guard");put(idle+0x6c1,static_cast<unsigned char>(1));put(st+0x520,2);require(call("list ITA").find("\"ok\":false")!=r.npos,"foreign inventory unpublished");std::cout<<"navy_home_v1 fakehost passed\n";}
