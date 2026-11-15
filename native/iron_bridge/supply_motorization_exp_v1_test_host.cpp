#define IRON_SUPPLY_MOTORIZATION_TEST
#include "supply_motorization_exp_v1_sidecar.cpp"
#include <iostream>
#include <stdexcept>
namespace {
using namespace iron::supply_motorization;
A country_ptr{},settings_ptr{},queue_ptr{};int allocations{},destroyed{},posts{};bool allowed=true,accept=true;
template<class T>void put(A p,T v){memcpy(reinterpret_cast<void*>(p),&v,sizeof(v));}
void check(bool ok,const char* name){if(!ok)throw std::runtime_error(name);}
void bytes(A p,std::string_view h){auto digit=[](char c){return c<='9'?c-'0':c-'a'+10;};for(std::size_t i=0;i<h.size();i+=2)put(p+i/2,static_cast<unsigned char>((digit(h[i])<<4)|digit(h[i+1])));}
void* parse(void* out,const void*){put(reinterpret_cast<A>(out),int{1});return out;}
void* lookup(const void*){return reinterpret_cast<void*>(country_ptr);}
int index_of(const void* p){return *reinterpret_cast<const int*>(p);}
void* settings(void*,const void*){return reinterpret_cast<void*>(settings_ptr);}
void* setting(void* p,const void*,void* zero){A data{};int count{};read(reinterpret_cast<A>(p),data);read(reinterpret_cast<A>(p)+12,count);return count?reinterpret_cast<void*>(data+4):zero;}
void* queue(void*){return reinterpret_cast<void*>(queue_ptr);}
void* allocate(std::size_t n){++allocations;return malloc(n);}
void* ctor(void* p,const void* country,const void* key,std::uint16_t a,std::uint16_t b){auto c=reinterpret_cast<A>(p);memset(p,0,0x38);put(c,queue_ptr+0x2a13a58);memcpy(reinterpret_cast<void*>(c+0x28),country,4);put(c+0x2c,a);put(c+0x2e,b);memcpy(reinterpret_cast<void*>(c+0x30),key,8);return p;}
bool can(void*,void*){return allowed;}
void* destroy(void* p,unsigned){++destroyed;free(p);return nullptr;}
bool post(void*,void* p,unsigned char){++posts;free(p);return accept;}
}
void* SupplyMotorizationFunction(A r){switch(r){case 0x1168ae0:return reinterpret_cast<void*>(&parse);case 0xc07690:return reinterpret_cast<void*>(&lookup);case 0xc08790:return reinterpret_cast<void*>(&index_of);case 0x12b6b70:return reinterpret_cast<void*>(&settings);case 0x1134e80:return reinterpret_cast<void*>(&setting);case 0xb8e400:return reinterpret_cast<void*>(&queue);case 0x25a01dc:return reinterpret_cast<void*>(&allocate);case 0x11d24d0:return reinterpret_cast<void*>(&ctor);case 0x11f4920:return reinterpret_cast<void*>(&can);case 0xe220f0:return reinterpret_cast<void*>(&destroy);case 0x22c4250:return reinterpret_cast<void*>(&post);default:throw std::runtime_error("unexpected engine call");}}
int main(){try{using namespace iron::supply_motorization;auto image=reinterpret_cast<A>(VirtualAlloc(nullptr,0x3400000,MEM_RESERVE|MEM_COMMIT,PAGE_READWRITE));check(image!=0,"fake image allocation");queue_ptr=image;
bytes(image+0x199bde2,"488d053f7e0f01");
bytes(image+0x19980d0,"488d8ba8160000");
bytes(image+0x1998139,"488d05f0170000");
bytes(image+0x1999b1b,"e850d091ff");
bytes(image+0x1999b2e,"e84db379ff");
bytes(image+0x1999b33,"0fb638ffc7b8abaaaaaaf7e7d1ea8d04522bf8");
bytes(image+0x1999b70,"400fb6cf6681c9000166894c2420440fb74d674c8d456f488bd6488bc8e83e8983ff");
bytes(image+0x1999b8d,"e83e8983ff");
bytes(image+0x1999b9e,"e8ada69200");
bytes(image+0x11d24d0,"c6410800488d057d158401c7410cffffffff4533d24c895110488901c74118ffff00004c89511c8b028941280fb74424286689412e664489492c498b0048894130488bc1c3");
bytes(image+0x11f4a21,"488b0d888c1e028b57304883c108488b01ff104885c0740d837f28000f9fc04883c4305fc34883c4305fc3");
bytes(image+0x199ab20,"488b4424588b108b4424303bc2741685c0742a85d27426488d4c2430e8afda26ff84c0741880bb391c000000750f488b17806775ef488bceff5278eb15");
bytes(image+0x11e9593,"450fb6652e413ac40f84f9000000");
bytes(image+0x11e9671,"44886304c645e000eb1f");
bytes(image+0x1168ae0,"40534883ec50488bd9488d4c2430e8dd");
bytes(image+0xc07690,"48895c2410574883ec30803d707fa802");
bytes(image+0xc08790,"40534883ec3048833d124f7d0200488b");
bytes(image+0x12b6b70,"40534883ec20488d9988010000488bcbe8ab59fe");
bytes(image+0x1134e80,"48895c241048896c24204c89442418565741544155415648");
bytes(image+0xb8e400,"488b8930050000488b0148ffa0880000");
bytes(image+0x25a01dc,"40534883ec20488bd9eb0f488bcbe89d");
bytes(image+0xe220f0,"40534883ec20488d05a3d39701488bd9488901f6c201740a");
bytes(image+0x22c4250,"48895c2408555657488dac2470ffffff4881ec9001000048");
bytes(image+0x157d780,"496391cc0200004d8b81c0020000");
bytes(image+0x199a6a4,"8b4c24388b4424303bc8745f85c9741885c07414488d4c2430e8cee026ff3944243c74478b442430c68339");
bytes(image+0x199a8d5,"498bcce833d511ff4084ff75204038bb3a1c000074174038bb381c0000750e8b4c2450394840750541b401eb034532e4");
alignas(8) unsigned char state[0x600]{},country[0x20]{},idler[0x700]{},system[0x150]{},context[0x1b0]{},topology[0x300]{},node[0xe8]{},province[0x1a0]{},settings_data[0x28]{};
auto st=reinterpret_cast<A>(state),co=reinterpret_cast<A>(country),id=reinterpret_cast<A>(idler),sy=reinterpret_cast<A>(system),ct=reinterpret_cast<A>(context),tp=reinterpret_cast<A>(topology),nd=reinterpret_cast<A>(node),pr=reinterpret_cast<A>(province);country_ptr=co;settings_ptr=reinterpret_cast<A>(settings_data);A countries[]={0,co},contexts[]={0,ct},provinces[]={0,pr};unsigned char flags[]={0,1};int hubs[]={1,0},effective[]={1,1},overrides[]={1,1};
put(image+0x33dd6b0,st);put(st+0x468,unsigned{123});put(st+0x520,int{1});put(st+0x310,reinterpret_cast<A>(countries));put(st+0x318,int{2});put(st+0x31c,int{2});put(co,image+0x2864730);put(co+8,int{1});put(image+0x33ddb10,id);put(id,image+0x29e58d8);put(id+0x6c1,static_cast<unsigned char>(1));
put(st+0x3d8,sy);put(sy,image+0x29f02b8);put(sy+0x108,reinterpret_cast<A>(contexts));put(sy+0x110,int{2});put(sy+0x114,int{2});put(ct,image+0x2a1ec78);put(ct+0x78,co);put(ct+0x80,tp);put(tp+0xb8,nd);put(tp+0xc0,int{1});put(tp+0xc4,int{1});put(tp+0x2c0,reinterpret_cast<A>(hubs));put(tp+0x2c8,int{1});put(tp+0x2cc,int{1});put(tp+0xd0,reinterpret_cast<A>(flags));
put(st+0x2b0,reinterpret_cast<A>(provinces));put(st+0x2b8,int{2});put(st+0x2bc,int{2});put(pr,image+0x29ee358);put(pr+0xa4,unsigned{1});put(pr+0x188,int{1});put(nd+4,unsigned{1});put(nd+8,unsigned{3});put(nd+0xc,static_cast<unsigned char>(1));put(nd+0x60,reinterpret_cast<A>(effective));put(nd+0x68,int{1});put(nd+0x6c,int{1});put(settings_ptr+8,reinterpret_cast<A>(overrides));put(settings_ptr+16,int{1});put(settings_ptr+20,int{1});
const std::string build="build ITA 123 1 3 1 1 0 1 1 2",posting="normalPost ITA 123 1 3 1 1 0 1 1 2";
check(operation(image,"list ITA 123").find("\"node_key\":[1,3]")!=std::string::npos,"list own hub");check(operation(image,build).find("\"can_execute\":true")!=std::string::npos&&posts==0&&allocations==1&&destroyed==1,"included source build ctor and no queue");
check(operation(image,posting).find("\"queue_accepted\":true")!=std::string::npos&&posts==1,"normal post");
check(operation(image,"build ITA 123 1 2 1 1 0 1 1 2").find("not an active")!=std::string::npos&&allocations==2,"complete key guard");check(operation(image,"build ITA 123 1 3 1 0 0 1 1 2").find("settings changed")!=std::string::npos,"stale override");
put(pr+0x188,int{2});check(operation(image,posting).find("not an active")!=std::string::npos&&posts==1,"foreign controller excluded");put(pr+0x188,int{1});
put(id+0x6c1,static_cast<unsigned char>(0));check(operation(image,posting).find("snapshot validation failed")!=std::string::npos&&posts==1,"paused gate");put(id+0x6c1,static_cast<unsigned char>(1));
put(ct+0x78,A{0});check(operation(image,posting).find("snapshot validation failed")!=std::string::npos,"own context backref");put(ct+0x78,co);
check(operation(image,"list ITA 124").find("snapshot validation failed")!=std::string::npos,"date guard");allowed=false;check(operation(image,posting).find("\"can_execute\":false")!=std::string::npos&&posts==1&&destroyed==2,"normal Can rejection no queue");allowed=true;
accept=false;check(operation(image,posting).find("\"queue_accepted\":false")!=std::string::npos&&posts==2,"queue rejection preserved");
put(settings_ptr+20,int{0});check(operation(image,"list ITA 123").find("\"override_present\":0,\"motorization\":0")!=std::string::npos,"absent override distinct from zero");
check(operation(image,"build ITA 123 1 3 0 0 0 1 1 3").find("invalid settings")!=std::string::npos,"enum guard");
VirtualFree(reinterpret_cast<void*>(image),0,MEM_RELEASE);std::cout<<"supply motorization exp v1 included-source host: 13 checks passed\n";return 0;}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}}
