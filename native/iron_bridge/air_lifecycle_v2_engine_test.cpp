#define IRON_AIR_OPERATIONS_TEST_HOST 1
#include "air_lifecycle_v2_sidecar.cpp"
#include <cstdlib>
#include <iostream>
namespace {
using A=std::uintptr_t;A image{},co{},st{},idle{},wing{},base1{},base2{};bool allowed=true;int posts{},allocs{},destroys{};
template<class T>void put(A a,T v){memcpy(reinterpret_cast<void*>(a),&v,sizeof(v));}
A allocate(std::size_t n){return reinterpret_cast<A>(calloc(1,n));}
void vec(A a,std::initializer_list<A> xs){auto p=allocate(xs.size()*8);std::size_t n=0;for(auto x:xs)put(p+n++*8,x);put(a,p);put(a+8,static_cast<int>(n));put(a+12,static_cast<int>(n));}
void hook(A rva,auto f){A target=reinterpret_cast<A>(f);unsigned char b[]{0x48,0xb8,0,0,0,0,0,0,0,0,0xff,0xe0};memcpy(b+2,&target,8);memcpy(reinterpret_cast<void*>(image+rva),b,sizeof(b));}
void* parse(void* out,const void*){put(reinterpret_cast<A>(out),1);return out;}
void* lookup(const void*){return reinterpret_cast<void*>(co);}
void* queue(void*){return reinterpret_cast<void*>(st);}
void* cmdalloc(std::size_t n){++allocs;return reinterpret_cast<void*>(allocate(n));}
void* ctor_setting(void* c,void* w,int n,bool day){auto a=reinterpret_cast<A>(c);put(a,image+(day?0x2a97128:0x2a971e8));put(a+0x28,*reinterpret_cast<std::uint64_t*>(reinterpret_cast<A>(w)+0x18));put(a+0x30,n);return c;}
struct PtrArray{A data;int capacity,count;A allocator;};
void* array_init(void* a){memset(a,0,sizeof(PtrArray));return a;}
void* array_append(void* a,const A* item){auto v=static_cast<PtrArray*>(a);auto p=static_cast<A*>(realloc(reinterpret_cast<void*>(v->data),static_cast<std::size_t>(v->count+1)*8));if(!p)abort();p[v->count++]=*item;v->data=reinterpret_cast<A>(p);v->capacity=v->count;return a;}
void* mergector(void* c,void* source){auto v=static_cast<PtrArray*>(source);A a=reinterpret_cast<A>(c),p=allocate(static_cast<std::size_t>(v->count)*8);put(a,image+0x2a96ee8);for(int i=0;i<v->count;++i){A w=*reinterpret_cast<A*>(v->data+static_cast<std::size_t>(i)*8);put(p+static_cast<std::size_t>(i)*8,*reinterpret_cast<std::uint64_t*>(w+0x18));}put(a+0x28,p);put(a+0x30,v->count);put(a+0x34,v->count);free(reinterpret_cast<void*>(v->data));memset(v,0,sizeof(*v));return c;}
void* splitctor(void*c,void*w,int n){auto a=reinterpret_cast<A>(c);put(a,image+0x2a96e28);put(a+0x28,*reinterpret_cast<std::uint64_t*>(reinterpret_cast<A>(w)+0x18));put(a+0x30,n);return c;}
void* dayctor(void*c,void*w,int n){return ctor_setting(c,w,n,true);}void* intensityctor(void*c,void*w,int n){return ctor_setting(c,w,n,false);}
void* transferctor(void*c,void*w,void*b,unsigned char f,void* army,int extra){if(f||army||extra)abort();A a=reinterpret_cast<A>(c);put(a,image+0x2a96ca8);put(a+0x28,*reinterpret_cast<std::uint64_t*>(reinterpret_cast<A>(w)+0x18));put(a+0x30,*reinterpret_cast<std::uint64_t*>(reinterpret_cast<A>(b)+8));return c;}
bool can(void*,void*){return allowed;}void* destroy(void*,unsigned n){if(n!=1)abort();++destroys;return nullptr;}
bool post(void*,void*,unsigned char n){if(n)abort();++posts;return true;}
void require(bool ok,const char* msg){if(!ok){std::cerr<<msg<<'\n';abort();}}
std::string call(const char* wire){return callback(image,wire);}
void setup(){image=reinterpret_cast<A>(VirtualAlloc(nullptr,0x4000000,MEM_RESERVE|MEM_COMMIT,PAGE_EXECUTE_READWRITE));registered_image=image;
 hook(0x1168ae0,parse);hook(0xc07690,lookup);hook(0xb8e400,queue);hook(0x25a01dc,cmdalloc);hook(0x19cc880,dayctor);hook(0x19cc7a0,intensityctor);hook(0x19cccf0,transferctor);hook(0x19d4cc0,can);hook(0x19d46d0,can);hook(0xe220c0,destroy);hook(0xe220f0,destroy);hook(0x22c4250,post);hook(0x19ccc90,splitctor);hook(0x19d4c40,can);hook(0x11f6f0,array_init);hook(0x1e25c0,array_append);hook(0x19cc800,mergector);hook(0x19d46f0,can);hook(0x13e0570,destroy);
 co=allocate(0x600);st=allocate(0x800);idle=allocate(0x700);auto manager=allocate(0x120),strategic=allocate(0x100),pool=allocate(0x80),r1=allocate(0xc0),r2=allocate(0xc0);wing=allocate(0x100);base1=allocate(0x90);base2=allocate(0x90);
 put(image+0x33dd6b0,st);put(image+0x33ddb10,idle);put(co,image+0x2864730);put(co+8,1);vec(st+0x310,{0,co});put(st+0x520,1);put(st+0x468,123u);put(st+0x690,manager);put(idle,image+0x29e58d8);put(idle+0x6c1,static_cast<unsigned char>(1));
 put(manager,image+0x29d5218);vec(manager+0x30,{0,strategic});put(strategic,image+0x29d50f8);vec(strategic+0x58,{pool});put(pool,image+0x29f77d8);put(pool+0x40,strategic);put(pool+0x18,std::uint64_t{0x100000041});vec(pool+0x28,{wing});
 put(wing,image+0x29f7748);put(wing+0x18,std::uint64_t{0x500000045});put(wing+0x38,pool);put(wing+0xa8,static_cast<unsigned char>(1));put(wing+0xac,2u);put(wing+0x7c,100u);
 put(base1,image+0x29d50a0);put(base2,image+0x29d50a0);put(base1+8,std::uint64_t{0x100000041});put(base2+8,std::uint64_t{0x200000041});put(base1+0x68,r1);put(base2+0x68,r2);put(r1,image+0x29b4d58);put(r2,image+0x29b4d58);put(r1+0x58,1u);put(r2+0x58,2u);vec(manager+0x90,{0,base1,base2});
}
}
int main(){setup();require(call("status").find("\"experimental\":false")!=std::string::npos,"formal capability metadata");auto s=call("list ITA");require(s.find("\"daynight\":1")!=s.npos,"read actual setting");s=call("bases ITA");require(s.find("0x200000041")!=s.npos,"typed catalog");
 s=call("build_transfer ITA 123 0x500000045 0x100000041 0x0 0x200000041 normal");require(s.find("\"can_execute\":true")!=s.npos&&posts==0&&destroys==allocs,"transfer constructor can destroy");
 s=call("post_transfer ITA 123 0x500000045 0x100000041 0x0 0x200000041 normal");require(s.find("\"queue_accepted\":true")!=s.npos&&posts==1&&*reinterpret_cast<std::uint64_t*>(wing+0x48)==0,"queue is not arrival or applied destination");
 s=call("post_transfer ITA 123 0x500000045 0x100000041 0x123 0x200000041 normal");require(s.find("destination changed")!=s.npos&&posts==1,"destination stale guard");
 s=call("post_daynight ITA 123 0x500000045 0x100000041 1 2");require(s.find("\"queue_accepted\":true")!=s.npos&&posts==2,"daynight normal queue");
 s=call("build_intensity ITA 123 0x500000045 0x100000041 2 0");require(s.find("\"can_execute\":true")!=s.npos,"intensity normal constructor");
 allowed=false;s=call("post_transfer ITA 123 0x500000045 0x100000041 0x0 0x200000041 normal");require(s.find("\"can_execute\":false")!=s.npos&&posts==2,"Can false no post");
 allowed=true;s=call("build_split ITA 123 0x500000045 0x100000041 0x500000045 100 half");require(s.find("\"can_execute\":true")!=s.npos,"half split constructor can only");s=call("post_split ITA 123 - 0x100000041 0x500000045 100 half");require(s.find("inventory changed")!=s.npos&&posts==2,"split whole inventory baseline");auto before=allocs;s=call("post_daynight ITA 124 0x500000045 0x100000041 1 2");require(s.find("date changed")!=s.npos&&allocs==before,"date guard before allocate");s=call("post_daynight ITA 123 0x600000045 0x100000041 1 2");require(s.find("not owned")!=s.npos,"full handle guard");s=call("post_daynight ITA 123 0x500000045 0x100000041 1 3");require(s.find("invalid expected")!=s.npos,"enum guard");
 put(idle+0x6c1,static_cast<unsigned char>(0));s=call("build_daynight ITA 123 0x500000045 0x100000041 1 2");require(s.find("paused")!=s.npos,"paused contract");put(idle+0x6c1,static_cast<unsigned char>(1));auto second=allocate(0x100);memcpy(reinterpret_cast<void*>(second),reinterpret_cast<void*>(wing),0x100);put(second+0x18,std::uint64_t{0x600000045});auto pool=*reinterpret_cast<A*>(wing+0x38);vec(pool+0x28,{wing,second});s=call("build_merge ITA 123 0x500000045,0x600000045 0x100000041 0x500000045,0x600000045 normal");require(s.find("\"can_execute\":true")!=s.npos&&posts==2,"same-pool merge refs ctor and Can only");s=call("post_merge ITA 123 0x500000045,0x600000045 0x100000041 0x500000045,0x500000045 normal");require(s.find("merge requires unique")!=s.npos&&posts==2,"duplicate merge rejected before construct");std::cout<<"air_lifecycle_v2 fakehost passed\n";
}
