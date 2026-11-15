#define IRON_BATTLE_UNIT_MODIFIERS_TEST_HOST
#include "battle_unit_modifiers_v1_sidecar.cpp"
#include <iostream>
#include <stdexcept>
#include <map>
namespace {
std::uintptr_t country_pointer{},state_pointer{};int getter_calls{};bool drift{},foreign_owner{};std::uintptr_t own_tag_pointer{};std::map<std::uint64_t,std::uintptr_t> resolved;
void check(bool x,const char* s){if(!x)throw std::runtime_error(s);}
template<class T>void put(std::uintptr_t p,const T& x){memcpy(reinterpret_cast<void*>(p),&x,sizeof(x));}
void bytes(std::uintptr_t p,std::string_view h){auto d=[](char c){return c<='9'?c-'0':c-'a'+10;};for(std::size_t i=0;i<h.size();i+=2)*reinterpret_cast<unsigned char*>(p+i/2)=static_cast<unsigned char>((d(h[i])<<4)|d(h[i+1]));}
void* parse(void* out,const void*){const int i=1;memcpy(out,&i,4);return out;}
void* lookup(const void* p){return foreign_owner&&reinterpret_cast<std::uintptr_t>(p)==own_tag_pointer?nullptr:reinterpret_cast<void*>(country_pointer);}
void* resolve(const std::uint64_t* h){auto it=resolved.find(*h);return it==resolved.end()?nullptr:reinterpret_cast<void*>(it->second);}
void arr(std::uintptr_t at,std::vector<std::uintptr_t>& items){put(at,reinterpret_cast<std::uintptr_t>(items.data()));put(at+8,static_cast<int>(items.size()));put(at+12,static_cast<int>(items.size()));}
}
void* BattleUnitModifiersTestFunction(std::uintptr_t rva){switch(rva){case 0x1168ae0:return reinterpret_cast<void*>(&parse);case 0xc07690:return reinterpret_cast<void*>(&lookup);case 0x2284870:return reinterpret_cast<void*>(&resolve);default:throw std::runtime_error("unexpected engine call");}}
int main(){try{using namespace iron::battle_unit_modifiers;auto image=reinterpret_cast<std::uintptr_t>(VirtualAlloc(nullptr,0x3400000,MEM_RESERVE|MEM_COMMIT,PAGE_READWRITE));check(image!=0,"fake image");
bytes(image+0x1168ae0,"40534883ec50488bd9488d4c2430e8dd");
bytes(image+0xc07690,"48895c2410574883ec30803d707fa802");
bytes(image+0x2284870,"4883ec288b013d681200007624488b05");
bytes(image+0x133e66d,"488b4928e83a12fefe33db4c8bf04863680c");
bytes(image+0xc59970,"8b89b401000085c97e18488b83a8010000483910");
bytes(image+0x31f8b0,"488d4120c3");
bytes(image+0x166c16a,"4d8bb5700100004963857c010000488d0c40498d1cce");
bytes(image+0x166c1a0,"4584e4741949837e08000f8478020000498b4608488945c84c8d65c8eb15498b46104885c00f8458020000488945d04c8d65d0");
bytes(image+0x166c2b6,"498b04244889855801000041b9020000004c8d85a0000000488d1533b33e01");
bytes(image+0x14eef59,"83fa1d0f87e60200004863c2488d0d9410b1fe8b948160f24e014803d1ffe248");
bytes(image+0x14ef2a4,"88f14e01");
bytes(image+0x14ef2cc,"98f04e01");
bytes(image+0x14ef2d0,"b0f04e01");
bytes(image+0x14ef188,"488d15b1d55401");
bytes(image+0x14ef098,"488d15e1d55401");
bytes(image+0x14ef0b0,"488d15d9d55401");
alignas(8) unsigned char state[0x600]{},country[0x1000]{},clock[0x700]{},army[0x700]{},battle[0x100]{},side_a[0x500]{},side_b[0x500]{},province[0x200]{};
auto st=reinterpret_cast<std::uintptr_t>(state),c=reinterpret_cast<std::uintptr_t>(country),cl=reinterpret_cast<std::uintptr_t>(clock),ar=reinterpret_cast<std::uintptr_t>(army),bt=reinterpret_cast<std::uintptr_t>(battle),sa=reinterpret_cast<std::uintptr_t>(side_a),sb=reinterpret_cast<std::uintptr_t>(side_b),pr=reinterpret_cast<std::uintptr_t>(province);country_pointer=c;state_pointer=st;own_tag_pointer=ar+0x1d8;
std::uintptr_t countries[]={0,c},provinces[]={0,pr};std::vector<std::uintptr_t> armies{ar},refs{bt,bt},members{ar},empty;
put(image+0x33dd6b0,st);put(image+0x33ddb10,cl);put(st+0x468,unsigned{123});put(st+0x520,int{1});put(st+0x310,reinterpret_cast<std::uintptr_t>(countries));put(st+0x31c,int{2});put(c,image+0x2864730);put(c+8,int{1});put(cl,image+0x29e58d8);put(cl+0x6c1,static_cast<unsigned char>(1));put(ar,image+0x29d6d98);const auto ah=std::uint64_t{0x100001269},bh=std::uint64_t{0x200000044};put(ar+0x18,ah);put(bt,image+0x2a237b8);put(bt+0x18,bh);put(bt+0x28,sa);put(bt+0x30,sb);put(sa,image+0x2a236a0);put(sb,image+0x2a236a0);arr(c+0x290,armies);arr(ar+0x1a8,refs);arr(sa+0x20,members);arr(sb+0x20,empty);resolved[ah]=ar+0x10;resolved[bh]=bt+0x10;put(bt+0x38,pr);put(pr,image+0x29ee358);put(pr+0xa4,unsigned{1});put(st+0x2b0,reinterpret_cast<std::uintptr_t>(provinces));put(st+0x2bc,int{2});put(image+0x2a237b8+0xd0,image+0x133dc00);

struct CacheRow{int id{};int pad{};std::int64_t attack{},defence{};};CacheRow cache[]={{28,0,-12500,-5000},{27,0,-25000,0},{17,0,-10000,-20000}};
put(ar+0x170,reinterpret_cast<std::uintptr_t>(cache));put(ar+0x178,int{3});put(ar+0x17c,int{3});
auto result=operation(image,"list ITA 123");check(result.find("-12500")!=result.npos&&result.find("BM_SUPPLY")!=result.npos&&result.find("defence_delta_raw\":0")!=result.npos,"normal UI cached fields with zero retained");
check(operation(image,"list ITA 124").find("identity mismatch")!=std::string::npos,"fresh date guard");
put(st+0x520,int{2});check(operation(image,"list ITA 123").find("identity mismatch")!=std::string::npos,"played guard");put(st+0x520,int{1});
put(cl+0x6c1,static_cast<unsigned char>(0));check(operation(image,"list ITA 123").find("paused")!=std::string::npos,"pause guard");put(cl+0x6c1,static_cast<unsigned char>(1));
foreign_owner=true;check(operation(image,"list ITA 123").find("army identity mismatch")!=std::string::npos,"foreign country lookup");foreign_owner=false;
resolved[ah]=0;check(operation(image,"list ITA 123").find("army identity mismatch")!=std::string::npos,"native resolver guard for alias");resolved[ah]=ar+0x10;
arr(sa+0x20,empty);check(operation(image,"list ITA 123").find("membership mismatch")!=std::string::npos,"nonparticipant cannot read cache");arr(sa+0x20,members);
put(bt,image+0x1234);check(operation(image,"list ITA 123").find("type mismatch")!=std::string::npos,"battle type guard");put(bt,image+0x2a237b8);
put(ar+0x17c,int{129});check(operation(image,"list ITA 123").find("cache malformed")!=std::string::npos,"bounded modifier cache");put(ar+0x17c,int{3});
cache[2].id=28;check(operation(image,"list ITA 123").find("duplicate selected")!=std::string::npos,"duplicate selected ID rejected");cache[2].id=17;
cache[0].id=99;check(operation(image,"list ITA 123").find("\"weather\":null")!=std::string::npos,"absent modifier stays null rather than zero");cache[0].id=28;
alignas(8) unsigned char battle2[0x100]{};auto bt2=reinterpret_cast<std::uintptr_t>(battle2);memcpy(battle2,battle,sizeof(battle));const auto bh2=std::uint64_t{0x40000003e};put(bt2+0x18,bh2);resolved[bh2]=bt2+0x10;refs.push_back(bt2);arr(ar+0x1a8,refs);put(ar+0x170,std::uintptr_t{1});result=operation(image,"list ITA 123");check(result.find("unsupported_multiple_current_battles")!=result.npos&&result.find("\"supply\":null")!=result.npos,"ambiguous multi battle does not dereference cache");put(ar+0x170,reinterpret_cast<std::uintptr_t>(cache));
arr(ar+0x1a8,empty);check(operation(image,"list ITA 123").find("\"units\":[]")!=std::string::npos,"no own battle units empty result");
check(operation(image,"status").find("read_only")!=std::string::npos&&operation(image,"list ITA 123 extra").find("expected")!=std::string::npos,"strict payload/status");
VirtualFree(reinterpret_cast<void*>(image),0,MEM_RELEASE);std::cout<<"battle unit modifiers v1 fakehost: 14 checks passed\n";return 0;}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}}
