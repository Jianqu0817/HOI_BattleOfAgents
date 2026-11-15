#define IRON_SUPPLY_FLOW_TEST_HOST
#include "supply_flow_v1_sidecar.cpp"
#include <iostream>
#include <stdexcept>
namespace {
std::uintptr_t country_pointer{};int getter_calls{};
void check(bool x,const char* s){if(!x)throw std::runtime_error(s);}
template<class T>void put(std::uintptr_t p,const T& x){memcpy(reinterpret_cast<void*>(p),&x,sizeof(x));}
void bytes(std::uintptr_t p,std::string_view h){auto d=[](char c){return c<='9'?c-'0':c-'a'+10;};for(std::size_t i=0;i<h.size();i+=2)*reinterpret_cast<unsigned char*>(p+i/2)=static_cast<unsigned char>((d(h[i])<<4)|d(h[i+1]));}
void* parse(void* out,const void*){const int i=1;memcpy(out,&i,4);return out;}
void* lookup(const void*){return reinterpret_cast<void*>(country_pointer);}
int index_of(const void* p){return *static_cast<const int*>(p);}
std::int64_t* flow(void*,std::int64_t* out,void*,std::int64_t raw){++getter_calls;*out=raw+7;return out;}
}
void* SupplyFlowTestFunction(std::uintptr_t rva){switch(rva){case 0x1168ae0:return reinterpret_cast<void*>(&parse);case 0xc07690:return reinterpret_cast<void*>(&lookup);case 0xc08790:return reinterpret_cast<void*>(&index_of);case 0x19d8eb0:return reinterpret_cast<void*>(&flow);default:throw std::runtime_error("unexpected engine call");}}
int main(){try{using namespace iron::supply_flow;auto image=reinterpret_cast<std::uintptr_t>(VirtualAlloc(nullptr,0x3400000,MEM_RESERVE|MEM_COMMIT,PAGE_READWRITE));check(image!=0,"fake image");
bytes(image+0x1168ae0,"40534883ec50488bd9488d4c2430e8dd");
bytes(image+0xc07690,"48895c2410574883ec30803d707fa802");
bytes(image+0xc08790,"40534883ec3048833d124f7d0200488b");
bytes(image+0x19d8eb0,"405355565741564883ec204863416c33ff498bd9");
bytes(image+0x16d4c20,"48638fa40000004869c1d800000049038638010000");
bytes(image+0x16d4d10,"0fb74e02498b86080100004c8b04c8");
bytes(image+0x16d4da4,"0fb7064c69f0e80000004c03b2b8000000");
bytes(image+0x16d4f26,"488b058387d0014c8bcb4c8b80d8030000488d5588498bcee86d3f3000");
alignas(8) unsigned char state[0x600]{},country[0x1000]{},province[0x190]{},system[0x150]{},context[0x88]{},topology[0xc8]{},node[0xe8]{},infos[0x1b0]{},sources[32]{};
auto st=reinterpret_cast<std::uintptr_t>(state),c=reinterpret_cast<std::uintptr_t>(country),p=reinterpret_cast<std::uintptr_t>(province),sy=reinterpret_cast<std::uintptr_t>(system),ct=reinterpret_cast<std::uintptr_t>(context),tp=reinterpret_cast<std::uintptr_t>(topology),nd=reinterpret_cast<std::uintptr_t>(node),inf=reinterpret_cast<std::uintptr_t>(infos),sr=reinterpret_cast<std::uintptr_t>(sources);country_pointer=c;std::uintptr_t countries[]={0,c},provinces[]={0,p},contexts[]={0,ct};
put(image+0x33dd6b0,st);put(st+0x468,unsigned{123});put(st+0x520,int{1});put(st+0x310,reinterpret_cast<std::uintptr_t>(countries));put(st+0x31c,int{2});put(c,image+0x2864730);put(c+8,int{1});put(st+0x2b0,reinterpret_cast<std::uintptr_t>(provinces));put(st+0x2bc,int{2});put(p,image+0x29ee358);put(p+0xa4,unsigned{1});put(p+0x188,int{1});put(st+0x3d8,sy);put(sy,image+0x29f02b8);put(sy+0x108,reinterpret_cast<std::uintptr_t>(contexts));put(sy+0x114,int{2});put(ct,image+0x2a1ec78);put(ct+0x78,c);put(ct+0x80,tp);put(tp+0xb8,nd);put(tp+0xc4,int{1});put(sy+0x138,inf);put(sy+0x144,int{2});put(inf+0xd8+0x30,sr);put(inf+0xd8+0x38,int{2});put(inf+0xd8+0x3c,int{2});put(sr,static_cast<unsigned short>(0));put(sr+2,static_cast<unsigned short>(1));put(sr+8,std::int64_t{12});put(sr+16,static_cast<unsigned short>(999));put(sr+18,static_cast<unsigned short>(2));put(nd+4,unsigned{17});put(nd+8,unsigned{3});
auto result=operation(image,"province ITA 123 1");check(result.find("19")!=result.npos&&getter_calls==1,"own normal flow read and foreign source excluded before node read");
check(operation(image,"province ITA 124 1").find("mismatch")!=std::string::npos&&getter_calls==1,"date guard");
put(p+0x188,int{2});check(operation(image,"province ITA 123 1").find("not currently controlled")!=std::string::npos&&getter_calls==1,"controller gate before sources");put(p+0x188,int{1});
put(ct+0x78,std::uintptr_t{0});check(operation(image,"province ITA 123 1").find("unavailable")!=std::string::npos&&getter_calls==1,"source owner backref");put(ct+0x78,c);
put(sr,static_cast<unsigned short>(3));check(operation(image,"province ITA 123 1").find("out of range")!=std::string::npos&&getter_calls==1,"own node bounds");put(sr,static_cast<unsigned short>(0));
check(operation(image,"province ITA 123 1 extra").find("expected")!=std::string::npos&&getter_calls==1,"payload arity");
VirtualFree(reinterpret_cast<void*>(image),0,MEM_RELEASE);std::cout<<"supply flow v1 fakehost: 6 checks passed\n";return 0;}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}}
