#define IRON_EQUIPMENT_NEED_V2_TEST_HOST
#include "equipment_need_v2_sidecar.cpp"
#include <iostream>
#include <stdexcept>
namespace {
std::uintptr_t country_pointer{};bool excluded{};int getter_calls{};
void check(bool x,const char* s){if(!x)throw std::runtime_error(s);}
template<class T>void put(std::uintptr_t p,const T& x){memcpy(reinterpret_cast<void*>(p),&x,sizeof(x));}
void bytes(std::uintptr_t p,std::string_view h){auto d=[](char c){return c<='9'?c-'0':c-'a'+10;};for(std::size_t i=0;i<h.size();i+=2)*reinterpret_cast<unsigned char*>(p+i/2)=static_cast<unsigned char>((d(h[i])<<4)|d(h[i+1]));}
void* parse(void* out,const void*){const int i=1;memcpy(out,&i,4);return out;}
void* lookup(const void*){return reinterpret_cast<void*>(country_pointer);}
bool filter(void*){return excluded;}
std::int64_t* need(void*,std::int64_t* out,void*){++getter_calls;*out=2456789;return out;}
}
void* EquipmentNeedTestFunction(std::uintptr_t rva){switch(rva){case 0x1168ae0:return reinterpret_cast<void*>(&parse);case 0xc07690:return reinterpret_cast<void*>(&lookup);case 0xc33e20:return reinterpret_cast<void*>(&filter);case 0x1409810:return reinterpret_cast<void*>(&need);default:throw std::runtime_error("unexpected engine call");}}
int main(){try{using namespace iron::equipment_need_v2;auto image=reinterpret_cast<std::uintptr_t>(VirtualAlloc(nullptr,0x3400000,MEM_RESERVE|MEM_COMMIT,PAGE_READWRITE));check(image!=0,"fake image");
bytes(image+0x1168ae0,"40534883ec50488bd9488d4c2430e8dd");
bytes(image+0xc07690,"48895c2410574883ec30803d707fa802");
bytes(image+0xc33e20,"40534883ec20488bd9488b89f0030000");
bytes(image+0x1409810,"48895c24084889742418574883ec204533c9498bd8488bf2488bf9e860000000");
bytes(image+0x717350,"488b81980f0000c3");
bytes(image+0x1df0224,"488d542430e8e29561ff");
bytes(image+0x1df052c,"488d159561cf00");
alignas(8) unsigned char state[0x600]{},country[0x1000]{},manager[0x300]{},logistics[0x28]{},variant[0x400]{},type[0x540]{};
auto st=reinterpret_cast<std::uintptr_t>(state),c=reinterpret_cast<std::uintptr_t>(country),m=reinterpret_cast<std::uintptr_t>(manager),l=reinterpret_cast<std::uintptr_t>(logistics),v=reinterpret_cast<std::uintptr_t>(variant),t=reinterpret_cast<std::uintptr_t>(type);country_pointer=c;std::uintptr_t countries[]={0,c},models[]={v};
put(image+0x33dd6b0,st);put(st+0x468,unsigned{123});put(st+0x520,int{1});put(st+0x310,reinterpret_cast<std::uintptr_t>(countries));put(st+0x31c,int{2});put(c,image+0x2864730);put(c+8,int{1});put(c+0xf68,m);put(c+0xf98,l);put(m+0x2a8,c);put(m+0xa0,reinterpret_cast<std::uintptr_t>(models));put(m+0xa8,int{1});put(m+0xac,int{1});put(l,image+0x2a2ec48);put(l+0x20,c);put(v+8,std::uint64_t{0x100000046});put(v+0x3f0,t);put(t,image+0x29b5e20);put(t+0x446,static_cast<unsigned char>(1));put(t+0x538,t);memcpy(type+0xd8,"infantry",8);put(t+0xd8+16,std::uint64_t{8});put(t+0xd8+24,std::uint64_t{15});
auto result=operation(image,"need ITA 123 0x100000046");check(result.find("2456789")!=result.npos&&getter_calls==1,"own normal need read");
check(operation(image,"need ITA 124 0x100000046").find("mismatch")!=std::string::npos&&getter_calls==1,"date guard");
check(operation(image,"need ITA 123 0x200000046").find("not in own")!=std::string::npos&&getter_calls==1,"own model membership before getter");
excluded=true;check(operation(image,"need ITA 123 0x100000046").find("GUI excludes")!=std::string::npos&&getter_calls==1,"GUI filter before getter");excluded=false;
put(l+0x20,std::uintptr_t{0});check(operation(image,"need ITA 123 0x100000046").find("manager unavailable")!=std::string::npos&&getter_calls==1,"logistics owner backref");put(l+0x20,c);
check(operation(image,"need ITA 123 0x100000046 extra").find("expected")!=std::string::npos&&getter_calls==1,"payload arity");
put(t+0xd8+16,std::uint64_t{0});auto unnamed=operation(image,"need ITA 123 0x100000046");check(unnamed.find("\"archetype_key\":null")!=unnamed.npos&&getter_calls==2,"nullable label is not model qualification");
VirtualFree(reinterpret_cast<void*>(image),0,MEM_RELEASE);std::cout<<"equipment need v2 fakehost: 7 checks passed\n";return 0;}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}}
