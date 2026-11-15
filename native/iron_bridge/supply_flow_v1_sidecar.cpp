#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <bcrypt.h>
#include <array>
#include <charconv>
#include <cstdint>
#include <cstring>
#include <sstream>
#include <string>
#include <string_view>
#include <vector>
#include "bridge_api.h"
#include "sidecar_pins.hpp"
#ifdef IRON_SUPPLY_FLOW_TEST_HOST
extern void* SupplyFlowTestFunction(std::uintptr_t);
#endif
namespace iron::supply_flow {
std::uintptr_t registered_image{};
template<class T>bool read(std::uintptr_t p,T& v){SIZE_T n{};return ReadProcessMemory(GetCurrentProcess(),reinterpret_cast<void*>(p),&v,sizeof(v),&n)&&n==sizeof(v);}
template<class T>T engine(std::uintptr_t image,std::uintptr_t rva){
#ifdef IRON_SUPPLY_FLOW_TEST_HOST
 (void)image;return reinterpret_cast<T>(SupplyFlowTestFunction(rva));
#else
 return reinterpret_cast<T>(image+rva);
#endif
}
std::string error(const char* s){return std::string("{\"ok\":false,\"error\":\"")+s+"\"}";}
bool pins(std::uintptr_t image){return iron::sidecar::pin(image,0x1168ae0,"40534883ec50488bd9488d4c2430e8dd")&&iron::sidecar::pin(image,0xc07690,"48895c2410574883ec30803d707fa802")&&iron::sidecar::pin(image,0xc08790,"40534883ec3048833d124f7d0200488b")&&iron::sidecar::pin(image,0x19d8eb0,"405355565741564883ec204863416c33ff498bd9")&&iron::sidecar::pin(image,0x16d4c20,"48638fa40000004869c1d800000049038638010000")&&iron::sidecar::pin(image,0x16d4d10,"0fb74e02498b86080100004c8b04c8")&&iron::sidecar::pin(image,0x16d4da4,"0fb7064c69f0e80000004c03b2b8000000")&&iron::sidecar::pin(image,0x16d4f26,"488b058387d0014c8bcb4c8b80d8030000488d5588498bcee86d3f3000");}
std::vector<std::string_view> words(std::string_view s){std::vector<std::string_view> r;while(!s.empty()){auto i=s.find_first_not_of(" \r\n\t");if(i==s.npos)break;s.remove_prefix(i);i=s.find_first_of(" \r\n\t");r.push_back(s.substr(0,i));if(i==s.npos)break;s.remove_prefix(i);}return r;}
template<class T>bool number(std::string_view s,T& v,int radix=10){if(s.empty())return false;auto n=std::from_chars(s.data(),s.data()+s.size(),v,radix);return n.ec==std::errc{}&&n.ptr==s.data()+s.size();}
bool key(std::uintptr_t p,std::string& out){std::uint64_t size{},capacity{};std::uintptr_t data=p;if(!read(p+16,size)||!read(p+24,capacity)||!size||size>128||capacity<size||capacity>4096)return false;if(capacity>15&&!read(p,data))return false;out.resize(static_cast<std::size_t>(size));SIZE_T got{};if(!ReadProcessMemory(GetCurrentProcess(),reinterpret_cast<void*>(data),out.data(),out.size(),&got)||got!=out.size())return false;for(char c:out)if(!((c>='a'&&c<='z')||(c>='A'&&c<='Z')||(c>='0'&&c<='9')||c=='_'||c=='-'||c=='.'))return false;return true;}
std::string operation(std::uintptr_t image,std::string_view payload){
 auto a=words(payload);if(a.size()!=4||a[0]!="province"||a[1].size()!=3)return error("expected province TAG date_raw province_id");for(char c:a[1])if(c<'A'||c>'Z')return error("invalid country TAG");
 unsigned date{},id{};if(!number(a[2],date)||!number(a[3],id)||!id)return error("invalid date or province ID");if(!pins(image))return error("supply flow PE witnesses mismatch");
 struct NativeString{char text[16]{};std::uint64_t size{},capacity{15};}tag;memcpy(tag.text,a[1].data(),3);tag.size=3;alignas(8)std::array<unsigned char,16> ref{};
 using Parse=void*(__fastcall*)(void*,const NativeString*);using Lookup=void*(__fastcall*)(const void*);using Index=int(__fastcall*)(const void*);
 if(engine<Parse>(image,0x1168ae0)(ref.data(),&tag)!=ref.data())return error("country parse failed");int index{};memcpy(&index,ref.data(),4);const auto supply_index=engine<Index>(image,0xc08790)(ref.data());
 std::uintptr_t state{},table{},country{},vt{},provinces{},province{},system{},contexts{},context{},owner{},topology{},node_data{},info_data{},sources{};int played{},total{},actual{},context_count{},node_count{},info_count{},source_count{},source_capacity{},province_count{};unsigned current{},pid{};
 if(index<=0||supply_index<=0||!read(image+0x33dd6b0,state)||!state||!read(state+0x468,current)||current!=date||!read(state+0x520,played)||played!=index||!read(state+0x310,table)||!read(state+0x31c,total)||total<1||total>10000||index>=total||!read(table+static_cast<std::uintptr_t>(index)*8,country)||!country||!read(country,vt)||vt!=image+0x2864730||!read(country+8,actual)||actual!=index||engine<Lookup>(image,0xc07690)(ref.data())!=reinterpret_cast<void*>(country))return error("country/date/played identity mismatch");
 if(!read(state+0x2b0,provinces)||!read(state+0x2bc,province_count)||province_count<1||province_count>100000||id>=static_cast<unsigned>(province_count)||!read(provinces+static_cast<std::uintptr_t>(id)*8,province)||!province||!read(province,vt)||vt!=image+0x29ee358||!read(province+0xa4,pid)||pid!=id||engine<Index>(image,0xc08790)(reinterpret_cast<void*>(province+0x188))!=supply_index)return error("province is not currently controlled by the played country");
 if(!read(state+0x3d8,system)||!system||!read(system,vt)||vt!=image+0x29f02b8||!read(system+0x108,contexts)||!read(system+0x114,context_count)||context_count<1||context_count>10000||supply_index>=context_count||!read(contexts+static_cast<std::uintptr_t>(supply_index)*8,context)||!context||!read(context,vt)||vt!=image+0x2a1ec78||!read(context+0x78,owner)||owner!=country||!read(context+0x80,topology)||!topology||!read(topology+0xb8,node_data)||!read(topology+0xc4,node_count)||node_count<0||node_count>65536||(node_count&&!node_data)||!read(system+0x138,info_data)||!read(system+0x144,info_count)||info_count<1||info_count>100000||id>=static_cast<unsigned>(info_count))return error("own supply system or topology unavailable");
 const auto info=info_data+static_cast<std::uintptr_t>(id)*0xd8;if(!read(info+0x30,sources)||!read(info+0x38,source_capacity)||!read(info+0x3c,source_count)||source_count<0||source_count>256||source_capacity<source_count||source_capacity>1024||(source_count&&!sources))return error("province supply sources malformed");
 std::ostringstream out;out<<"{\"ok\":true,\"schema\":\"iron.native-own-supply-flow.v1\",\"country\":\""<<a[1]<<"\",\"date_raw\":"<<date<<",\"province_id\":"<<id<<",\"source\":\"normal_supply_tooltip_0x16d4f3e\",\"scope\":\"own_controlled_province_own_country_sources_only\",\"metric_unit\":\"engine_fixed_point_raw\",\"sources\":[";bool first=true;
 using Contribution=std::int64_t*(__fastcall*)(void*,std::int64_t*,void*,std::int64_t);
 for(int i=0;i<source_count;++i){auto p=sources+static_cast<std::uintptr_t>(i)*16;unsigned short node_index{},country_index{};if(!read(p,node_index)||!read(p+2,country_index))return error("source identity unavailable");if(country_index!=supply_index)continue;if(node_index>=node_count)return error("own source node out of range");std::int64_t raw{},value{};auto node=node_data+static_cast<std::uintptr_t>(node_index)*0xe8;unsigned key1{},key2{};if(!read(p+8,raw)||!read(node+4,key1)||!read(node+8,key2))return error("own source data unavailable");if(engine<Contribution>(image,0x19d8eb0)(reinterpret_cast<void*>(node),&value,reinterpret_cast<void*>(system),raw)!=&value)return error("normal contribution getter returned unexpected output");if(!first)out<<',';first=false;out<<"{\"node_index\":"<<node_index<<",\"saved_node_key\":["<<key1<<','<<key2<<"],\"normal_tooltip_contribution_raw\":"<<value<<'}';}
 unsigned after{};if(!read(state+0x468,after)||after!=date)return error("game date changed during read");out<<"],\"route_capacity\":null,\"route_bottleneck\":null}";return out.str();
}
const char* __cdecl callback(std::uintptr_t image,const char* payload){static thread_local std::string result;result=image==registered_image?operation(image,payload):error("image base mismatch");return result.c_str();}
DWORD WINAPI initialize(void*){registered_image=reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr));auto b=GetModuleHandleW(L"iron_bridge.dll");auto add=b?reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(b,"IronRegisterOperation")):nullptr;if(!add)return 11;wchar_t p[32768]{};if(!GetModuleFileNameW(nullptr,p,32768)||iron::sidecar::hash_file(p)!="bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037")return 12;if(!pins(registered_image))return 13;return add("native_supply_flow_v1",callback);}
}
#ifndef IRON_SUPPLY_FLOW_TEST_HOST
BOOL WINAPI DllMain(HINSTANCE module,DWORD reason,LPVOID){if(reason==DLL_PROCESS_ATTACH){DisableThreadLibraryCalls(module);auto t=CreateThread(nullptr,0,iron::supply_flow::initialize,nullptr,0,nullptr);if(!t)return FALSE;CloseHandle(t);}return TRUE;}
#endif
