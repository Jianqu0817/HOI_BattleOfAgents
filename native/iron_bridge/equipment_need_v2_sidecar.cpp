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
#ifdef IRON_EQUIPMENT_NEED_V2_TEST_HOST
extern void* EquipmentNeedTestFunction(std::uintptr_t);
#endif
namespace iron::equipment_need_v2 {
std::uintptr_t registered_image{};
template<class T>bool read(std::uintptr_t p,T& v){SIZE_T n{};return ReadProcessMemory(GetCurrentProcess(),reinterpret_cast<void*>(p),&v,sizeof(v),&n)&&n==sizeof(v);}
template<class T>T engine(std::uintptr_t image,std::uintptr_t rva){
#ifdef IRON_EQUIPMENT_NEED_V2_TEST_HOST
 (void)image;return reinterpret_cast<T>(EquipmentNeedTestFunction(rva));
#else
 return reinterpret_cast<T>(image+rva);
#endif
}
std::string error(const char* s){return std::string("{\"ok\":false,\"error\":\"")+s+"\"}";}
bool pins(std::uintptr_t image){return iron::sidecar::pin(image,0x1168ae0,"40534883ec50488bd9488d4c2430e8dd")&&iron::sidecar::pin(image,0xc07690,"48895c2410574883ec30803d707fa802")&&iron::sidecar::pin(image,0xc33e20,"40534883ec20488bd9488b89f0030000")&&iron::sidecar::pin(image,0x1409810,"48895c24084889742418574883ec204533c9498bd8488bf2488bf9e860000000")&&iron::sidecar::pin(image,0x717350,"488b81980f0000c3")&&iron::sidecar::pin(image,0x1df0224,"488d542430e8e29561ff")&&iron::sidecar::pin(image,0x1df052c,"488d159561cf00");}
std::vector<std::string_view> words(std::string_view s){std::vector<std::string_view> r;while(!s.empty()){auto i=s.find_first_not_of(" \r\n\t");if(i==s.npos)break;s.remove_prefix(i);i=s.find_first_of(" \r\n\t");r.push_back(s.substr(0,i));if(i==s.npos)break;s.remove_prefix(i);}return r;}
template<class T>bool number(std::string_view s,T& v,int radix=10){if(s.empty())return false;auto n=std::from_chars(s.data(),s.data()+s.size(),v,radix);return n.ec==std::errc{}&&n.ptr==s.data()+s.size();}
bool key(std::uintptr_t p,std::string& out){std::uint64_t size{},capacity{};std::uintptr_t data=p;if(!read(p+16,size)||!read(p+24,capacity)||!size||size>128||capacity<size||capacity>4096)return false;if(capacity>15&&!read(p,data))return false;out.resize(static_cast<std::size_t>(size));SIZE_T got{};if(!ReadProcessMemory(GetCurrentProcess(),reinterpret_cast<void*>(data),out.data(),out.size(),&got)||got!=out.size())return false;for(char c:out)if(!((c>='a'&&c<='z')||(c>='A'&&c<='Z')||(c>='0'&&c<='9')||c=='_'||c=='-'||c=='.'))return false;return true;}
std::string operation(std::uintptr_t image,std::string_view payload){
 auto a=words(payload);if(a.size()!=4||a[0]!="need"||a[1].size()!=3)return error("expected need TAG date_raw model_handle");for(char c:a[1])if(c<'A'||c>'Z')return error("invalid country TAG");
 unsigned date{};std::uint64_t handle{};auto h=a[3];if(!h.starts_with("0x"))return error("invalid model handle");h.remove_prefix(2);if(!number(a[2],date)||!number(h,handle,16)||static_cast<unsigned>(handle)!=70||!(handle>>32))return error("invalid date or model handle");
 if(!pins(image))return error("equipment need PE witnesses mismatch");
 struct NativeString{char text[16]{};std::uint64_t size{},capacity{15};}tag;memcpy(tag.text,a[1].data(),3);tag.size=3;alignas(8)std::array<unsigned char,16> ref{};
 using Parse=void*(__fastcall*)(void*,const NativeString*);using Lookup=void*(__fastcall*)(const void*);
 if(engine<Parse>(image,0x1168ae0)(ref.data(),&tag)!=ref.data())return error("country parse failed");int index{};memcpy(&index,ref.data(),4);
 std::uintptr_t state{},table{},country{},vt{},manager{},owner{},logistics{},models{},selected{},type{},archetype{};int played{},total{},count{},capacity{},actual{};unsigned current{};
 if(index<=0||!read(image+0x33dd6b0,state)||!state||!read(state+0x468,current)||current!=date||!read(state+0x520,played)||played!=index||!read(state+0x310,table)||!read(state+0x31c,total)||total<1||total>10000||index>=total||!read(table+static_cast<std::uintptr_t>(index)*8,country)||!country||!read(country,vt)||vt!=image+0x2864730||!read(country+8,actual)||actual!=index||engine<Lookup>(image,0xc07690)(ref.data())!=reinterpret_cast<void*>(country))return error("country/date/played identity mismatch");
 if(!read(country+0xf68,manager)||!manager||!read(manager+0x2a8,owner)||owner!=country||!read(manager+0xa0,models)||!read(manager+0xa8,capacity)||!read(manager+0xac,count)||count<0||count>65536||capacity<count||capacity>131072||(count&&!models)||!read(country+0xf98,logistics)||!logistics||!read(logistics,vt)||vt!=image+0x2a2ec48||!read(logistics+0x20,owner)||owner!=country)return error("own production/logistics manager unavailable");
 for(int i=0;i<count;++i){std::uintptr_t p{};std::uint64_t id{};if(!read(models+static_cast<std::uintptr_t>(i)*8,p)||!p||!read(p+8,id))return error("own model pool malformed");if(id==handle){if(selected)return error("duplicate owned model identity");selected=p;}}
 if(!selected)return error("model is not in own production pool");int available{};unsigned char candidate{};using Excluded=bool(__fastcall*)(void*);
 if(!read(selected+0x20,available)||available>0||!read(selected+0x3f0,type)||!type||!read(type,vt)||vt!=image+0x29b5e20||!read(type+0x446,candidate)||!candidate||engine<Excluded>(image,0xc33e20)(reinterpret_cast<void*>(selected)))return error("normal GUI excludes model");
 std::string name;if(!read(type+0x538,archetype)||!archetype)return error("normal equipment archetype pointer unavailable");if(!read(archetype,vt)||vt!=image+0x29b5e20)return error("normal equipment archetype type mismatch");const bool name_known=key(archetype+0xd8,name);
 using Need=std::int64_t*(__fastcall*)(void*,std::int64_t*,void*);std::int64_t value{};
 if(engine<Need>(image,0x1409810)(reinterpret_cast<void*>(logistics),&value,reinterpret_cast<void*>(archetype))!=&value)return error("normal need getter returned unexpected output");
 unsigned after{};if(!read(state+0x468,after)||after!=date)return error("game date changed during read");
 std::ostringstream out;out<<"{\"ok\":true,\"schema\":\"iron.native-equipment-need.v1\",\"country\":\""<<a[1]<<"\",\"date_raw\":"<<date<<",\"model_handle\":\"0x"<<std::hex<<handle<<std::dec<<"\",\"archetype_key\":";if(name_known)out<<'"'<<name<<'"';else out<<"null";out<<",\"normal_production_total_need_raw\":"<<value<<",\"source\":\"normal_production_tooltip_0x1df0229_getter_0x1409810\",\"metric_unit\":\"engine_fixed_point_raw\",\"template_breakdown\":null,\"upgrade_need\":null}";return out.str();
}
const char* __cdecl callback(std::uintptr_t image,const char* payload){static thread_local std::string result;result=image==registered_image?operation(image,payload):error("image base mismatch");return result.c_str();}
DWORD WINAPI initialize(void*){registered_image=reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr));auto b=GetModuleHandleW(L"iron_bridge.dll");auto add=b?reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(b,"IronRegisterOperation")):nullptr;if(!add)return 11;wchar_t p[32768]{};if(!GetModuleFileNameW(nullptr,p,32768)||iron::sidecar::hash_file(p)!="bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037")return 12;if(!pins(registered_image))return 13;return add("native_equipment_need_v2",callback);}
}
#ifndef IRON_EQUIPMENT_NEED_V2_TEST_HOST
BOOL WINAPI DllMain(HINSTANCE module,DWORD reason,LPVOID){if(reason==DLL_PROCESS_ATTACH){DisableThreadLibraryCalls(module);auto t=CreateThread(nullptr,0,iron::equipment_need_v2::initialize,nullptr,0,nullptr);if(!t)return FALSE;CloseHandle(t);}return TRUE;}
#endif
