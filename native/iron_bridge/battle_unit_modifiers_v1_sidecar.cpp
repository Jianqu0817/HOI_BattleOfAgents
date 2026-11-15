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
#ifdef IRON_BATTLE_UNIT_MODIFIERS_TEST_HOST
extern void* BattleUnitModifiersTestFunction(std::uintptr_t);
#endif
namespace iron::battle_unit_modifiers {
std::uintptr_t registered_image{};
template<class T>bool read(std::uintptr_t p,T& v){SIZE_T n{};return ReadProcessMemory(GetCurrentProcess(),reinterpret_cast<void*>(p),&v,sizeof(v),&n)&&n==sizeof(v);}
template<class T>T engine(std::uintptr_t image,std::uintptr_t rva){
#ifdef IRON_BATTLE_UNIT_MODIFIERS_TEST_HOST
 (void)image;return reinterpret_cast<T>(BattleUnitModifiersTestFunction(rva));
#else
 return reinterpret_cast<T>(image+rva);
#endif
}
std::string error(const char* s){return std::string("{\"ok\":false,\"error\":\"")+s+"\"}";}
bool pins(std::uintptr_t image){return iron::sidecar::pin(image,0x1168ae0,"40534883ec50488bd9488d4c2430e8dd")&&iron::sidecar::pin(image,0xc07690,"48895c2410574883ec30803d707fa802")&&iron::sidecar::pin(image,0x2284870,"4883ec288b013d681200007624488b05")&&iron::sidecar::pin(image,0x133e66d,"488b4928e83a12fefe33db4c8bf04863680c")&&iron::sidecar::pin(image,0xc59970,"8b89b401000085c97e18488b83a8010000483910")&&iron::sidecar::pin(image,0x31f8b0,"488d4120c3")&&iron::sidecar::pin(image,0x166c16a,"4d8bb5700100004963857c010000488d0c40498d1cce")&&iron::sidecar::pin(image,0x166c1a0,"4584e4741949837e08000f8478020000498b4608488945c84c8d65c8eb15498b46104885c00f8458020000488945d04c8d65d0")&&iron::sidecar::pin(image,0x166c2b6,"498b04244889855801000041b9020000004c8d85a0000000488d1533b33e01")&&iron::sidecar::pin(image,0x14eef59,"83fa1d0f87e60200004863c2488d0d9410b1fe8b948160f24e014803d1ffe248")&&iron::sidecar::pin(image,0x14ef2a4,"88f14e01")&&iron::sidecar::pin(image,0x14ef2cc,"98f04e01")&&iron::sidecar::pin(image,0x14ef2d0,"b0f04e01")&&iron::sidecar::pin(image,0x14ef188,"488d15b1d55401")&&iron::sidecar::pin(image,0x14ef098,"488d15e1d55401")&&iron::sidecar::pin(image,0x14ef0b0,"488d15d9d55401");}
std::vector<std::string_view> words(std::string_view s){std::vector<std::string_view> r;while(!s.empty()){auto i=s.find_first_not_of(" \r\n\t");if(i==s.npos)break;s.remove_prefix(i);i=s.find_first_of(" \r\n\t");r.push_back(s.substr(0,i));if(i==s.npos)break;s.remove_prefix(i);}return r;}
template<class T>bool number(std::string_view s,T& v,int radix=10){if(s.empty())return false;auto n=std::from_chars(s.data(),s.data()+s.size(),v,radix);return n.ec==std::errc{}&&n.ptr==s.data()+s.size();}

bool typed(std::uintptr_t image,std::uintptr_t p,std::uintptr_t expected){std::uintptr_t vt{};return p&&read(p,vt)&&vt==image+expected;}
bool array(std::uintptr_t p,std::vector<std::uintptr_t>& out,int limit){std::uintptr_t data{};int count{},capacity{};if(!read(p,data)||!read(p+8,capacity)||!read(p+12,count)||count<0||count>limit||capacity<count||capacity>1000000||(count&&!data))return false;out.resize(count);for(int i=0;i<count;++i)if(!read(data+static_cast<std::uintptr_t>(i)*8,out[i])||!out[i])return false;return true;}
std::string operation(std::uintptr_t image,std::string_view payload){
 if(payload=="status")return "{\"ok\":true,\"operation\":\"native_battle_unit_modifiers_v1\",\"read_only\":true,\"source\":\"normal_unit_combat_tooltip_cached_modifier_rows\",\"requires_played_paused\":true}";
 auto a=words(payload);if(a.size()!=3||a[0]!="list"||a[1].size()!=3)return error("expected status or list TAG fresh_date_raw");for(char c:a[1])if(c<'A'||c>'Z')return error("invalid country TAG");unsigned date{};if(!number(a[2],date))return error("invalid date");if(!pins(image))return error("battle unit modifier PE witnesses mismatch");
 struct NativeString{char text[16]{};std::uint64_t size{},capacity{15};}tag;memcpy(tag.text,a[1].data(),3);tag.size=3;alignas(8)std::array<unsigned char,16> ref{};
 using Parse=void*(__fastcall*)(void*,const NativeString*);using Lookup=void*(__fastcall*)(const void*);using Resolve=void*(__fastcall*)(const std::uint64_t*);
 if(engine<Parse>(image,0x1168ae0)(ref.data(),&tag)!=ref.data())return error("country parse failed");int index{};memcpy(&index,ref.data(),4);
 std::uintptr_t state{},countries{},country{},clock{};int played{},count{},actual{};unsigned now{};unsigned char paused{};
 if(index<=0||!read(image+0x33dd6b0,state)||!state||!read(state+0x468,now)||now!=date||!read(state+0x520,played)||played!=index||!read(state+0x310,countries)||!read(state+0x31c,count)||count<1||count>10000||index>=count||!read(countries+static_cast<std::uintptr_t>(index)*8,country)||!typed(image,country,0x2864730)||!read(country+8,actual)||actual!=index||engine<Lookup>(image,0xc07690)(ref.data())!=reinterpret_cast<void*>(country))return error("country/date/played identity mismatch");
 if(!read(image+0x33ddb10,clock)||!typed(image,clock,0x29e58d8)||!read(clock+0x6c1,paused)||paused!=1)return error("requires paused game");
 std::vector<std::uintptr_t> armies;if(!array(country+0x290,armies,200000))return error("own army inventory malformed");
 std::ostringstream out;out<<"{\"ok\":true,\"schema\":\"iron.native-own-battle-unit-modifiers.v1\",\"country\":\""<<a[1]<<"\",\"date_raw\":"<<date<<",\"paused\":true,\"scope\":\"played_country_own_participating_units_only\",\"fixed_point_scale\":100000,\"source\":\"normal_unit_combat_tooltip_cached_modifier_rows\",\"units\":[";bool first=true;
 for(auto army:armies){std::uint64_t h{};if(!typed(image,army,0x29d6d98)||!read(army+0x18,h)||!(h>>32)||engine<Resolve>(image,0x2284870)(&h)!=reinterpret_cast<void*>(army+0x10)||engine<Lookup>(image,0xc07690)(reinterpret_cast<void*>(army+0x1d8))!=reinterpret_cast<void*>(country))return error("own army identity mismatch");std::vector<std::uintptr_t> refs;if(!array(army+0x1a8,refs,256))return error("own army combat references malformed");
  std::vector<std::uintptr_t> battles;std::vector<std::uint64_t> handles;std::vector<int> roles;
  for(auto battle:refs){bool seen=false;for(auto p:battles)if(p==battle)seen=true;if(seen)continue;if(!typed(image,battle,0x2a237b8))return error("own battle type mismatch");int member_side=-1;int side_number=0;for(auto off:{0x28,0x30}){std::uintptr_t side{};if(!read(battle+off,side)||!typed(image,side,0x2a236a0))return error("own battle side type mismatch");std::vector<std::uintptr_t> members;if(!array(side+0x20,members,4096))return error("battle membership malformed");for(auto p:members)if(p==army){if(member_side!=-1)return error("duplicate own battle side membership");member_side=side_number;}++side_number;}
   if(member_side==-1)return error("own army battle membership mismatch");std::uint64_t bh{};if(!read(battle+0x18,bh)||!(bh>>32)||engine<Resolve>(image,0x2284870)(&bh)!=reinterpret_cast<void*>(battle+0x10))return error("battle native handle mismatch");battles.push_back(battle);handles.push_back(bh);roles.push_back(member_side);
  }
  if(battles.empty())continue;
  struct Modifier{bool present{};std::int64_t attack{},defence{};};Modifier selected[3];const int ids[3]={28,27,17};const char* names[3]={"weather","terrain","supply"};const char* keys[3]={"BM_WEATHER","BM_TERRAIN","BM_SUPPLY"};
  const bool supported=battles.size()==1;
  if(supported){std::uintptr_t data{};int capacity{},count_rows{};if(!read(army+0x170,data)||!read(army+0x178,capacity)||!read(army+0x17c,count_rows)||count_rows<0||count_rows>128||capacity<count_rows||capacity>1024||(count_rows&&!data))return error("own unit tooltip modifier cache malformed");for(int j=0;j<count_rows;++j){const auto row=data+static_cast<std::uintptr_t>(j)*24;int id{};if(!read(row,id))return error("modifier identity unavailable");for(int k=0;k<3;++k)if(id==ids[k]){if(selected[k].present)return error("duplicate selected modifier cache entry");if(!read(row+8,selected[k].attack)||!read(row+16,selected[k].defence))return error("selected modifier cache unavailable");selected[k].present=true;}}}
  for(std::size_t i=0;i<battles.size();++i){std::uintptr_t province{},table{},bound{};int province_count{};unsigned province_id{};if(!read(battles[i]+0x38,province)||!typed(image,province,0x29ee358)||!read(province+0xa4,province_id)||!read(state+0x2b0,table)||!read(state+0x2bc,province_count)||province_count<1||province_count>100000||province_id>=static_cast<unsigned>(province_count)||!read(table+static_cast<std::uintptr_t>(province_id)*8,bound)||bound!=province)return error("battle province identity mismatch");
   if(!first)out<<',';first=false;out<<"{\"unit_handle\":\"0x"<<std::hex<<h<<"\",\"battle_handle\":\"0x"<<handles[i]<<std::dec<<"\",\"province_id\":"<<province_id<<",\"role\":\""<<(roles[i]==0?"attacker":"defender")<<"\",\"cache_attribution\":\""<<(supported?"single_current_battle":"unsupported_multiple_current_battles")<<"\",\"modifiers\":{";
   for(int k=0;k<3;++k){if(k)out<<',';out<<'"'<<names[k]<<"\":";if(!supported||!selected[k].present){out<<"null";continue;}out<<"{\"engine_modifier_id\":"<<ids[k]<<",\"key\":\""<<keys[k]<<"\",\"attack_delta_raw\":"<<selected[k].attack<<",\"defence_delta_raw\":"<<selected[k].defence<<'}';}out<<"}}";
  }
 }
 unsigned after{};int played_after{};if(!read(state+0x468,after)||after!=date||!read(state+0x520,played_after)||played_after!=index||!read(clock+0x6c1,paused)||paused!=1)return error("game context changed during read");out<<"]}";return out.str();
}
const char* __cdecl callback(std::uintptr_t image,const char* payload){static thread_local std::string result;result=image==registered_image?operation(image,payload):error("image base mismatch");return result.c_str();}
DWORD WINAPI initialize(void*){registered_image=reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr));auto b=GetModuleHandleW(L"iron_bridge.dll");auto add=b?reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(b,"IronRegisterOperation")):nullptr;if(!add)return 11;wchar_t p[32768]{};if(!GetModuleFileNameW(nullptr,p,32768)||iron::sidecar::hash_file(p)!="bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037")return 12;if(!pins(registered_image))return 13;return add("native_battle_unit_modifiers_v1",callback);}
}
#ifndef IRON_BATTLE_UNIT_MODIFIERS_TEST_HOST
BOOL WINAPI DllMain(HINSTANCE module,DWORD reason,LPVOID){if(reason==DLL_PROCESS_ATTACH){DisableThreadLibraryCalls(module);auto t=CreateThread(nullptr,0,iron::battle_unit_modifiers::initialize,nullptr,0,nullptr);if(!t)return FALSE;CloseHandle(t);}return TRUE;}
#endif
