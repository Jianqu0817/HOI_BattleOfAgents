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
#ifdef IRON_COUNTRY_INTELLIGENCE_TEST_HOST
extern void* CountryIntelligenceTestFunction(std::uintptr_t);
#endif

namespace iron::country_intelligence {
using A=std::uintptr_t;
A registered_image{};
template<class T> bool read(A p,T& value){SIZE_T n{};return ReadProcessMemory(GetCurrentProcess(),reinterpret_cast<void*>(p),&value,sizeof(value),&n)&&n==sizeof(value);}
template<class T> T engine(A image,A rva){
#ifdef IRON_COUNTRY_INTELLIGENCE_TEST_HOST
 (void)image;return reinterpret_cast<T>(CountryIntelligenceTestFunction(rva));
#else
 return reinterpret_cast<T>(image+rva);
#endif
}
bool pins(A image){return
 iron::sidecar::pin(image,0xc08790,"40534883ec3048833d124f7d0200488bd975088b")&&
 iron::sidecar::pin(image,0x1168ae0,"40534883ec50488bd9488d4c2430e8dd6efbfe90")&&
 iron::sidecar::pin(image,0xc07690,"48895c2410574883ec30803d707fa80200488bd9")&&
 iron::sidecar::pin(image,0x14cb760,"48895c240848896c24104889742418574883ec40")&&
 iron::sidecar::pin(image,0x14ceea0,"48895c241048896c241848897424205741564157")&&
 iron::sidecar::pin(image,0x14cef14,"488d5424504533c0488bc8e86c9527ff803d7feb")&&
 iron::sidecar::pin(image,0x14cb070,"895424105541544155488bec4883ec60488b4540")&&
 iron::sidecar::pin(image,0x14cb276,"4c8b353324f101498d8e60040000e86745cbfe41")&&
 iron::sidecar::pin(image,0x14cb38e,"498b7500488b0d1723f10148c1fe0fe8be61d2fe")&&
 iron::sidecar::pin(image,0x1f1560,"8b8120070000c3cccccccccccccccccc48895c24")&&
 iron::sidecar::pin(image,0x1f2c395,"41b9010000004c8d442448488d542450488d4c24")&&
 iron::sidecar::pin(image,0x1f2c3bc,"488d855005000048894424204533c94d8d46e848")&&
 iron::sidecar::pin(image,0x716c40,"488d8190020000c3cccccccccccccccc4883ec38");}
std::string error(const char* message){return std::string("{\"ok\":false,\"error\":\"")+message+"\"}";}
std::vector<std::string_view> words(std::string_view s){std::vector<std::string_view> result;while(!s.empty()){auto at=s.find_first_not_of(" \t\r\n");if(at==s.npos)break;s.remove_prefix(at);at=s.find_first_of(" \t\r\n");result.push_back(s.substr(0,at));if(at==s.npos)break;s.remove_prefix(at);}return result;}
bool tag(std::string_view value){if(value.size()!=3)return false;for(char c:value)if(c<'A'||c>'Z')return false;return true;}
struct NativeString{char text[16]{};std::uint64_t size{},capacity{15};};
struct Tag{alignas(8)std::array<unsigned char,16> bytes{};int index{};A country{};};
bool country(A image,A state,std::string_view name,Tag& out){
 NativeString text;memcpy(text.text,name.data(),3);text.size=3;
 using Parse=void*(__fastcall*)(void*,const NativeString*);using Lookup=void*(__fastcall*)(const void*);
 if(engine<Parse>(image,0x1168ae0)(out.bytes.data(),&text)!=out.bytes.data())return false;
 memcpy(&out.index,out.bytes.data(),4);
 // The UI passes an expanded (native tag, current lookup) pair. ParseTag alone
 // only guarantees its first tag. The cached intel helper indexes the second.
 using LookupIndex=int(__fastcall*)(const void*);
 const int lookup=out.index>0?engine<LookupIndex>(image,0xc08790)(out.bytes.data()):0;
 if(lookup<0)return false;
 memcpy(out.bytes.data()+4,&lookup,4);
 A countries{},vt{};int count{},actual{};
 return out.index>0&&read(state+0x310,countries)&&read(state+0x31c,count)&&count>0&&count<=10000&&out.index<count&&
 read(countries+static_cast<A>(out.index)*8,out.country)&&read(out.country,vt)&&vt==image+0x2864730&&
 read(out.country+8,actual)&&actual==out.index&&engine<Lookup>(image,0xc07690)(out.bytes.data())==reinterpret_cast<void*>(out.country);
}
struct Range{int low{},high{};};
std::string operation(A image,std::string_view payload){
 if(payload=="status")return "{\"ok\":true,\"operation\":\"native_country_intelligence_v2\",\"read_only\":true,\"experimental\":true,\"ready\":false,\"source\":\"normal_country_intel_ledger\",\"scope\":\"played_observer_engine_army_intel_and_permitted_division_count_range\"}";
 auto args=words(payload);unsigned date{};
 if(args.size()!=4||args[0]!="read"||!tag(args[1])||!tag(args[2]))return error("expected status or read OBSERVER TARGET DATE");
 auto parsed=std::from_chars(args[3].data(),args[3].data()+args[3].size(),date);
 if(parsed.ec!=std::errc{}||parsed.ptr!=args[3].data()+args[3].size()||!date)return error("invalid fresh date");
 if(!pins(image))return error("country intelligence PE witnesses mismatch");
 A state{},clock{},vt{};int played{};unsigned now{};unsigned char paused{};
 if(!read(image+0x33dd6b0,state)||!state||!read(image+0x33ddb10,clock)||!read(clock,vt)||vt!=image+0x29e58d8||
 !read(clock+0x6c1,paused)||paused!=1||!read(state+0x468,now)||now!=date||!read(state+0x520,played))return error("requires same paused game date");
 Tag observer,target;
 if(!country(image,state,args[1],observer)||observer.index!=played||!country(image,state,args[2],target))return error("played observer or target country identity mismatch");
 // Match the ordinary army-ledger calls exactly: domain=1, ignore-intel=0.
 // Both helpers use cached intelligence; the range helper uses a date/seed hash,
 // not the simulation RNG. Its UI eligibility flag is authoritative for disclosure.
 using Intel=std::int64_t*(__fastcall*)(std::int64_t*,const void*,const void*,int);
 using Estimate=Range*(__fastcall*)(Range*,const void*,const void*,unsigned char,unsigned char*);
 std::int64_t intel{-1};Range estimate;unsigned char allowed{};
 if(engine<Intel>(image,0x14cb760)(&intel,observer.bytes.data(),target.bytes.data(),1)!=&intel||
 engine<Estimate>(image,0x14ceea0)(&estimate,observer.bytes.data(),target.bytes.data(),0,&allowed)!=&estimate||allowed>1)
 return error("normal ledger getter contract mismatch");
 if(allowed&&(estimate.low<0||estimate.high<estimate.low))return error("normal permitted division range invalid");
 if(!read(state+0x468,now)||now!=date||!read(state+0x520,played)||played!=observer.index||!read(clock+0x6c1,paused)||paused!=1)
 return error("observer or date changed during ledger read");
 std::ostringstream out;out<<"{\"ok\":true,\"schema\":\"iron.native-country-intelligence.v2\",\"operation\":\"native_country_intelligence_v2\",\"country\":\""<<args[1]<<"\",\"target\":\""<<args[2]<<"\",\"date_raw\":"<<date<<",\"paused\":true,\"observer_index\":"<<observer.index<<",\"target_index\":"<<target.index<<",\"source\":\"normal_country_intel_ledger\",\"fixed_point_scale\":100000,\"army_intel_raw\":";
 if(intel<0)out<<"null";else out<<intel;
 out<<",\"division_count\":{\"availability\":\""<<(allowed?"known_range":"unknown_insufficient_intel")<<"\",\"lower\":";
 if(allowed)out<<estimate.low;else out<<"null";
 out<<",\"upper\":";if(allowed)out<<estimate.high;else out<<"null";
 out<<"},\"computed_date_raw\":null,\"scope\":\"engine_permitted_country_aggregate_not_unit_contacts_or_truth\"}";return out.str();
}
const char* __cdecl callback(A image,const char* payload){static thread_local std::string result;result=image==registered_image?operation(image,payload?payload:""):error("image mismatch");return result.c_str();}
DWORD WINAPI initialize(void*){registered_image=reinterpret_cast<A>(GetModuleHandleW(nullptr));auto bridge=GetModuleHandleW(L"iron_bridge.dll");auto add=bridge?reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(bridge,"IronRegisterOperation")):nullptr;if(!add)return 11;wchar_t path[32768]{};if(!GetModuleFileNameW(nullptr,path,32768)||iron::sidecar::hash_file(path)!="bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037")return 12;if(!pins(registered_image))return 13;return add("native_country_intelligence_v2",callback);}
}
#ifndef IRON_COUNTRY_INTELLIGENCE_TEST_HOST
BOOL WINAPI DllMain(HINSTANCE module,DWORD reason,LPVOID){if(reason==DLL_PROCESS_ATTACH){DisableThreadLibraryCalls(module);auto thread=CreateThread(nullptr,0,iron::country_intelligence::initialize,nullptr,0,nullptr);if(!thread)return FALSE;CloseHandle(thread);}return TRUE;}
#endif
