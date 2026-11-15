#define IRON_BATTLE_INFORMATION_TEST_HOST
#include "battle_information_v2_sidecar.cpp"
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
std::int64_t* width(void*,std::int64_t* out){++getter_calls;*out=7654321;if(drift)put(state_pointer+0x468,unsigned{124});return out;}
void arr(std::uintptr_t at,std::vector<std::uintptr_t>& items){put(at,reinterpret_cast<std::uintptr_t>(items.data()));put(at+8,static_cast<int>(items.size()));put(at+12,static_cast<int>(items.size()));}
}
void* BattleInformationTestFunction(std::uintptr_t rva){switch(rva){case 0x1168ae0:return reinterpret_cast<void*>(&parse);case 0xc07690:return reinterpret_cast<void*>(&lookup);case 0x2284870:return reinterpret_cast<void*>(&resolve);case 0x133dc00:return reinterpret_cast<void*>(&width);default:throw std::runtime_error("unexpected engine call");}}
int main(){try{using namespace iron::battle_information;auto image=reinterpret_cast<std::uintptr_t>(VirtualAlloc(nullptr,0x3400000,MEM_RESERVE|MEM_COMMIT,PAGE_READWRITE));check(image!=0,"fake image");
bytes(image+0x1168ae0,"40534883ec50488bd9488d4c2430e8dd");
bytes(image+0xc07690,"48895c2410574883ec30803d707fa802");
bytes(image+0x2284870,"4883ec288b013d681200007624488b05");
bytes(image+0x133dc00,"48895c240848896c24104889742418574883ec20488bf2488bd9e85197a0ff48");
bytes(image+0x167651b,"498b0e488d5577488bd84c8b81d0000000498bce41ffd0");
bytes(image+0x133e66d,"488b4928e83a12fefe33db4c8bf04863680c");
bytes(image+0xc59970,"8b89b401000085c97e18488b83a8010000483910");
bytes(image+0x31f8b0,"488d4120c3");
alignas(8) unsigned char state[0x600]{},country[0x1000]{},clock[0x700]{},army[0x700]{},battle[0x100]{},side_a[0x500]{},side_b[0x500]{},province[0x200]{};
auto st=reinterpret_cast<std::uintptr_t>(state),c=reinterpret_cast<std::uintptr_t>(country),cl=reinterpret_cast<std::uintptr_t>(clock),ar=reinterpret_cast<std::uintptr_t>(army),bt=reinterpret_cast<std::uintptr_t>(battle),sa=reinterpret_cast<std::uintptr_t>(side_a),sb=reinterpret_cast<std::uintptr_t>(side_b),pr=reinterpret_cast<std::uintptr_t>(province);country_pointer=c;state_pointer=st;own_tag_pointer=ar+0x1d8;
std::uintptr_t countries[]={0,c},provinces[]={0,pr};std::vector<std::uintptr_t> armies{ar},refs{bt,bt},members{ar},empty;
put(image+0x33dd6b0,st);put(image+0x33ddb10,cl);put(st+0x468,unsigned{123});put(st+0x520,int{1});put(st+0x310,reinterpret_cast<std::uintptr_t>(countries));put(st+0x31c,int{2});put(c,image+0x2864730);put(c+8,int{1});put(cl,image+0x29e58d8);put(cl+0x6c1,static_cast<unsigned char>(1));put(ar,image+0x29d6d98);const auto ah=std::uint64_t{0x100001269},bh=std::uint64_t{0x200000044};put(ar+0x18,ah);put(bt,image+0x2a237b8);put(bt+0x18,bh);put(bt+0x28,sa);put(bt+0x30,sb);put(sa,image+0x2a236a0);put(sb,image+0x2a236a0);arr(c+0x290,armies);arr(ar+0x1a8,refs);arr(sa+0x20,members);arr(sb+0x20,empty);resolved[ah]=ar+0x10;resolved[bh]=bt+0x10;put(bt+0x38,pr);put(pr,image+0x29ee358);put(pr+0xa4,unsigned{1});put(st+0x2b0,reinterpret_cast<std::uintptr_t>(provinces));put(st+0x2bc,int{2});put(image+0x2a237b8+0xd0,image+0x133dc00);
auto result=operation(image,"list ITA 123");check(result.find("7654321")!=result.npos&&getter_calls==1,"normal actual width and duplicate battle collapse");
const auto legacy=std::uint64_t{0x300000033};put(ar+0x18,legacy);resolved[legacy]=ar+0x10;check(operation(image,"list ITA 123").find("7654321")!=std::string::npos&&getter_calls==2,"legacy low32 and alias both use real resolver");put(ar+0x18,ah);getter_calls=1;
foreign_owner=true;check(operation(image,"list ITA 123").find("army identity mismatch")!=std::string::npos&&getter_calls==1,"foreign country lookup rejected before getter");foreign_owner=false;
put(ar+0x18,std::uint64_t{0x1269});check(operation(image,"list ITA 123").find("army identity mismatch")!=std::string::npos&&getter_calls==1,"generation missing rejected before resolver");put(ar+0x18,ah);
check(operation(image,"list ITA 124").find("identity mismatch")!=std::string::npos&&getter_calls==1,"fresh date guard before getter");
put(st+0x520,int{2});check(operation(image,"list ITA 123").find("identity mismatch")!=std::string::npos&&getter_calls==1,"played country guard");put(st+0x520,int{1});
put(cl+0x6c1,static_cast<unsigned char>(0));check(operation(image,"list ITA 123").find("paused")!=std::string::npos&&getter_calls==1,"pause guard");put(cl+0x6c1,static_cast<unsigned char>(1));
arr(sa+0x20,empty);check(operation(image,"list ITA 123").find("membership mismatch")!=std::string::npos&&getter_calls==1,"reject foreign battle before width read");arr(sa+0x20,members);
resolved[ah]=0;check(operation(image,"list ITA 123").find("army identity mismatch")!=std::string::npos&&getter_calls==1,"own army native handle guard");resolved[ah]=ar+0x10;
put(bt,image+0x1234);check(operation(image,"list ITA 123").find("type mismatch")!=std::string::npos&&getter_calls==1,"battle vtable guard");put(bt,image+0x2a237b8);
put(image+0x2a237b8+0xd0,std::uintptr_t{0});check(operation(image,"list ITA 123").find("getter identity")!=std::string::npos&&getter_calls==1,"normal virtual target guard");put(image+0x2a237b8+0xd0,image+0x133dc00);
drift=true;check(operation(image,"list ITA 123").find("changed during read")!=std::string::npos&&getter_calls==2,"post read date guard");drift=false;put(st+0x468,unsigned{123});
arr(ar+0x1a8,empty);check(operation(image,"list ITA 123").find("\"battles\":[]")!=std::string::npos&&getter_calls==2,"empty own combat inventory");
check(operation(image,"status").find("read_only")!=std::string::npos&&operation(image,"list ITA 123 extra").find("expected")!=std::string::npos,"status and strict payload");
VirtualFree(reinterpret_cast<void*>(image),0,MEM_RELEASE);std::cout<<"battle information v2 fakehost: 14 checks passed\n";return 0;}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}}
