#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <bcrypt.h>
#include <charconv>
#include <cstdint>
#include <cstring>
#include <sstream>
#include <string>
#include <string_view>
#include <vector>
#include <set>
#include "bridge_api.h"
#include "sidecar_pins.hpp"

namespace iron::information_read {
constexpr char game_hash[] = "bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037";
std::uintptr_t registered_image{};
template<class T> bool read(std::uintptr_t p,T& value) {SIZE_T got{};return ReadProcessMemory(GetCurrentProcess(),reinterpret_cast<void*>(p),&value,sizeof(value),&got)&&got==sizeof(value);}
std::string error(const char* s){return std::string("{\"ok\":false,\"error\":\"")+s+"\"}";}
bool pins(std::uintptr_t image) {
 return iron::sidecar::pin(image,0x705674,"488b05059bcd024885c00f859f00")&&
 iron::sidecar::pin(image,0x70513d,"488d052ce81502488901448979084883")&&
 iron::sidecar::pin(image,0x70519c,"4489be90000000899e98000000")&&
 iron::sidecar::pin(image,0x707d98,"498b5e104963461c488d3cc3")&&
 iron::sidecar::pin(image,0x707f53,"458bc441ffc4488d542430488bc8e8aad1ffff");
}
bool key(std::uintptr_t p,std::string& out){
 std::uint64_t size{},capacity{};std::uintptr_t data=p;
 if(!read(p+16,size)||!read(p+24,capacity)||size==0||size>128||capacity<size||capacity>4096)return false;
 if(capacity>15&&!read(p,data))return false;
 out.resize(static_cast<std::size_t>(size));SIZE_T got{};
 if(!ReadProcessMemory(GetCurrentProcess(),reinterpret_cast<void*>(data),out.data(),out.size(),&got)||got!=out.size())return false;
 for(char c:out)if(!((c>='a'&&c<='z')||(c>='A'&&c<='Z')||(c>='0'&&c<='9')||c=='_'||c=='-'||c=='.'))return false;
 return true;
}
std::string operation(std::uintptr_t image,std::string_view payload){
 constexpr std::string_view prefix="tactics ";if(!payload.starts_with(prefix))return error("expected tactics date_raw");
 payload.remove_prefix(prefix.size());unsigned expected{};auto n=std::from_chars(payload.data(),payload.data()+payload.size(),expected);
 if(payload.empty()||n.ec!=std::errc{}||n.ptr!=payload.data()+payload.size())return error("invalid expected date_raw");
 if(!pins(image))return error("information reader PE witnesses mismatch");
 std::uintptr_t state{},catalog{},data{};unsigned date{};int count{},capacity{};
 if(!read(image+0x33dd6b0,state)||!state||!read(state+0x468,date)||date!=expected)return error("game date changed or unavailable");
 // Do not call the singleton getter: its missing-state branch allocates a registry.
 if(!read(image+0x33df180,catalog)||!catalog||!read(catalog+0x10,data)||!read(catalog+0x18,capacity)||!read(catalog+0x1c,count)||
 count<1||count>1024||capacity<count||capacity>4096||!data)return error("tactic catalog unavailable or malformed");
 std::ostringstream out;out<<"{\"ok\":true,\"schema\":\"iron.native-tactics.v1\",\"date_raw\":"<<date<<",\"scope\":\"public_engine_definitions_not_country_unlocked_choices\",\"rows\":[";
 std::set<unsigned> ids;std::set<std::string> keys;
 for(int i=0;i<count;++i){std::uintptr_t p{},vt{};unsigned id{};std::string name;
 if(!read(data+static_cast<std::uintptr_t>(i)*8,p)||!p||!read(p,vt)||
 (vt!=image+0x2863970&&vt!=image+0x28639d0)||!read(p+0x98,id)||id!=static_cast<unsigned>(i)||!key(p+0x10,name)||
 !ids.insert(id).second||!keys.insert(name).second)return error("tactic row identity or key validation failed");
 if(i)out<<',';out<<"{\"id\":"<<id<<",\"key\":\""<<name<<"\",\"is_null\":"<<(vt==image+0x28639d0?"true":"false")<<'}';}
 unsigned after{};if(!read(state+0x468,after)||after!=date)return error("game date changed during read");
 out<<"]}";return out.str();
}
const char* __cdecl callback(std::uintptr_t image,const char* payload){static thread_local std::string result;result=image==registered_image?operation(image,payload):error("image base mismatch");return result.c_str();}
DWORD WINAPI initialize(void*){registered_image=reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr));auto bridge=GetModuleHandleW(L"iron_bridge.dll");auto add=bridge?reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(bridge,"IronRegisterOperation")):nullptr;if(!add)return 11;wchar_t path[32768]{};if(!GetModuleFileNameW(nullptr,path,32768)||iron::sidecar::hash_file(path)!=game_hash)return 12;if(!pins(registered_image))return 13;return add("native_information_read_v1",callback);}
}
#ifndef IRON_INFORMATION_READ_TEST_HOST
BOOL WINAPI DllMain(HINSTANCE module,DWORD reason,LPVOID){if(reason==DLL_PROCESS_ATTACH){DisableThreadLibraryCalls(module);auto t=CreateThread(nullptr,0,iron::information_read::initialize,nullptr,0,nullptr);if(!t)return FALSE;CloseHandle(t);}return TRUE;}
#endif
