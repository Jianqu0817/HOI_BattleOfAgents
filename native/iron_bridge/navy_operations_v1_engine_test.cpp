#define IRON_NAVY_OPERATIONS_TEST_HOST 1
#include "navy_operations_v1_sidecar.cpp"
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
bool can(void*,void*){return allowed;}void* destroy(void*,unsigned n){if(n!=1)abort();++destroys;return nullptr;}bool post(void*,void*,unsigned char n){if(n)abort();++posts;return true;}
void require(bool ok,const char* msg){if(!ok){std::cerr<<msg<<'\n';abort();}}std::string call(const char* wire){return callback(image,wire);}
void setup(){image=reinterpret_cast<A>(VirtualAlloc(nullptr,0x4000000,MEM_RESERVE|MEM_COMMIT,PAGE_EXECUTE_READWRITE));registered_image=image;hook(0x1168ae0,parse);hook(0xc07690,lookup);hook(0xb8e400,queue);hook(0x25a01dc,cmdalloc);hook(0xeedae0,port_get);hook(0xdba6e0,port_gate);hook(0x13df410,homector);hook(0x13dfa50,reinforcector);hook(0x13ef810,can);hook(0x11effe0,can);hook(0xe220f0,destroy);hook(0xf012e0,destroy);hook(0x22c4250,post);
 co=allocate(0x600);st=allocate(0x800);idle=allocate(0x700);fleet=allocate(0x180);force=allocate(0x800);p1=allocate(0x200);p2=allocate(0x200);port1=allocate(0x80);port2=allocate(0x80);
 put(image+0x33dd6b0,st);put(image+0x33ddb10,idle);put(co,image+0x2864730);put(co+8,1);vec(st+0x310,{0,co});put(st+0x520,1);put(st+0x468,123u);put(idle,image+0x29e58d8);put(idle+0x6c1,static_cast<unsigned char>(1));
 vec(co+0x278,{fleet});put(fleet,image+0x29df3d8);put(fleet+8,std::uint64_t{0x30000003f});put(fleet+0xa8,co);vec(fleet+0xb8,{force});put(fleet+0xd8,p1);put(force,image+0x29df900);put(force+0x18,std::uint64_t{0x50000003d});put(force+0x340,fleet);put(p1,image+0x29ee358);put(p2,image+0x29ee358);put(p1+0xa4,1u);put(p2+0xa4,2u);vec(st+0x2b0,{0,p1,p2});put(port1,image+0x29ef8b0);put(port2,image+0x29ef8b0);put(port1+0x10,1u);put(port2+0x10,2u);
}
}
int main(){setup();auto r=call("list ITA");require(r.find("\"home_province\":1")!=r.npos,"owned fleet and home read");r=call("ports ITA 0x30000003f");require(r.find("\"province_id\":2")!=r.npos,"normal GUI candidate gate");r=call("build_home ITA 123 0x30000003f 0x50000003d 1 2");require(r.find("\"can_execute\":true")!=r.npos&&posts==0&&destroys==allocs,"home ctor can destroy");r=call("post_home ITA 123 0x30000003f 0x50000003d 1 2");require(r.find("\"queue_accepted\":true")!=r.npos&&posts==1&&*reinterpret_cast<A*>(fleet+0xd8)==p1,"queue not applied home or arrival");r=call("post_home ITA 123 0x30000003f - 1 2");require(r.find("membership changed")!=r.npos&&posts==1,"all task membership frozen");r=call("post_reinforce ITA 123 0x30000003f 0x50000003d 0x50000003d 0 1");require(r.find("\"queue_accepted\":true")!=r.npos&&posts==2,"single task reinforce ctor");allowed=false;r=call("post_home ITA 123 0x30000003f 0x50000003d 1 2");require(r.find("GUI rejects")!=r.npos&&posts==2,"GUI gate before post");r=call("post_reinforce ITA 123 0x30000003f 0x50000003d 0x50000003d 0 1");require(r.find("\"can_execute\":false")!=r.npos&&posts==2,"Can false no post");std::cout<<"navy_operations_v1 fakehost passed\n";}
