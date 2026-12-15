// Experimental army-chief appointment through the normal character command.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <cstdint>
#include <cstring>
#include <string>
#include <string_view>
#include <vector>
#include <array>
#include <algorithm>
#include <charconv>
#include <sstream>
#ifdef IRON_ADVISORS_HOST
extern bool IronAdvisorsRead(std::uintptr_t,void*,std::size_t);
extern void* IronAdvisorsFunction(std::uintptr_t);
#else
#include <windows.h>
#include "bridge_api.h"
#include "sidecar_pins.hpp"
#endif

namespace {
using U=std::uintptr_t;
U image{};
constexpr char operation[]="native_advisors_exp_v2";
constexpr char slot[]="army_chief";
template<class T>bool read(U p,T&v){
#ifdef IRON_ADVISORS_HOST
 return IronAdvisorsRead(p,&v,sizeof(v));
#else
 SIZE_T n{};return ReadProcessMemory(GetCurrentProcess(),reinterpret_cast<void*>(p),&v,sizeof(v),&n)&&n==sizeof(v);
#endif
}
template<class F> F engine(U rva){
#ifdef IRON_ADVISORS_HOST
 return reinterpret_cast<F>(IronAdvisorsFunction(rva));
#else
 return reinterpret_cast<F>(image+rva);
#endif
}
struct String {char data[16]{};std::uint64_t size{},capacity=15;};
String native_string(std::string_view v){String s;if(v.size()<=15)std::memcpy(s.data,v.data(),v.size());else{const char* p=v.data();std::memcpy(s.data,&p,8);s.capacity=v.size();}s.size=v.size();return s;}
bool ident(std::string_view v){return !v.empty()&&v.size()<=127&&std::all_of(v.begin(),v.end(),[](char c){return (c>='a'&&c<='z')||(c>='A'&&c<='Z')||(c>='0'&&c<='9')||c=='_';});}
bool text(U p,std::string&out){String s;if(!read(p,s)||s.size>127||s.capacity<s.size||s.capacity>65536)return false;U data=p;if(s.capacity>15)std::memcpy(&data,s.data,8);else if(s.size>15)return false;out.clear();for(U i=0;i<s.size;++i){char c{};if(!read(data+i,c))return false;out+=c;}return ident(out);}
bool array(U p,std::size_t stride,std::vector<U>&out){U data{};int cap{},count{};if(!read(p,data)||!read(p+8,cap)||!read(p+12,count)||count<0||count>4096||cap<count||(count&&!data))return false;for(int i=0;i<count;++i)out.push_back(data+i*stride);return true;}
struct Row {U character{},advisor{};std::uint64_t handle{};std::string id;bool available{},selected{};std::int64_t pp{},xp{};};
struct Snapshot {int country{},played{},date{};bool paused{};U country_ptr{},manager{};std::int64_t pp{},xp{};std::vector<Row> rows;};
bool pointers(U p,std::vector<U>&out){std::vector<U> cells;if(!array(p,8,cells))return false;for(auto cell:cells){U v{};if(!read(cell,v)||!v)return false;out.push_back(v);}return true;}
bool snapshot(std::string_view tag,Snapshot&s){
 auto name=native_string(tag);std::array<unsigned char,16> native_tag{};
 engine<void*(*)(void*,const String*)>(0x1168ae0)(native_tag.data(),&name);std::memcpy(&s.country,native_tag.data(),4);
 U state{},table{},country{},idler{},vt{},political{},manager{},owner{};int count{},check{};unsigned char paused{};
 if(s.country<=0||!read(image+0x33dd6b0,state)||!state||!read(state+0x310,table)||!table||!read(state+0x31c,count)||s.country>=count||!read(table+s.country*8,country)||!country||!read(country,vt)||vt!=image+0x2864730||!read(country+8,check)||check!=s.country||!read(state+0x520,s.played)||!read(state+0x468,s.date)||!read(image+0x33ddb10,idler)||!idler||!read(idler,vt)||vt!=image+0x29e58d8||!read(idler+0x6c1,paused)||paused>1||!read(country+0xf90,political)||!political||!read(political+0xc8,owner)||owner!=country||!read(political+0xe0,s.pp)||!read(country+0x1f0,s.xp)||!read(country+0xff0,manager)||!manager||!read(manager+8,owner)||owner!=country)return false;
 s.country_ptr=country;s.manager=manager;s.paused=paused==1;
 std::vector<U> statuses,available,active;
 if(!array(manager+0x10,16,statuses)||!pointers(manager+0x40,available)||!pointers(manager+0x58,active))return false;
 auto role=native_string(slot);
 for(auto status:statuses){Row row;int owner_tag{};unsigned char visible{};U resolved{},advisor_owner{};std::string role_name;
  if(!read(status,row.character)||!row.character||!read(status+9,visible)||visible>1||!read(row.character+8,row.handle)||!row.handle||!read(row.character+0x68,owner_tag)||owner_tag!=s.country||!read(row.character,vt)||vt!=image+0x29fb0d0)return false;
  U token=reinterpret_cast<U>(engine<void*(*)(void*)>(0xd73190)(reinterpret_cast<void*>(row.character)));if(token!=row.character+0x48||!text(token,row.id))return false;
  resolved=reinterpret_cast<U>(engine<void*(*)(const std::uint64_t*)>(0x2284870)(&row.handle));if(resolved!=row.character)return false;
  row.advisor=reinterpret_cast<U>(engine<void*(*)(void*,const String*)>(0x1023c90)(reinterpret_cast<void*>(row.character),&role));if(!row.advisor)continue;
  if(!read(row.advisor,vt)||vt!=image+0x2a231d0||!read(row.advisor+0x10,advisor_owner)||advisor_owner!=row.character||!text(row.advisor+0x80,role_name)||role_name!=slot)return false;
  row.selected=std::find(active.begin(),active.end(),row.advisor)!=active.end();
  row.available=visible==1&&std::find(available.begin(),available.end(),row.advisor)!=available.end();
  engine<void*(*)(void*,std::int64_t*)>(0x1332160)(reinterpret_cast<void*>(row.advisor),&row.pp);
  engine<void*(*)(void*,std::int64_t*)>(0x1330770)(reinterpret_cast<void*>(row.advisor),&row.xp);
  if(std::any_of(s.rows.begin(),s.rows.end(),[&](auto&r){return r.handle==row.handle||r.id==row.id||r.advisor==row.advisor;}))return false;
  s.rows.push_back(row);
 }
 // Do not accept an active army-chief absent from this country's status pool.
 for(U advisor:active){std::string role_name;if(!read(advisor,vt)||vt!=image+0x2a231d0||!text(advisor+0x80,role_name))return false;if(role_name==slot&&std::count_if(s.rows.begin(),s.rows.end(),[&](auto&r){return r.advisor==advisor&&r.selected;})!=1)return false;}
 return std::count_if(s.rows.begin(),s.rows.end(),[](auto&r){return r.selected;})<=1;
}
void row_json(std::ostream&o,const Row&r){o<<"{\"id\":\""<<r.id<<"\",\"handle\":\"0x"<<std::hex<<r.handle<<std::dec<<"\",\"available_in_own_pool\":"<<(r.available?"true":"false")<<",\"selected\":"<<(r.selected?"true":"false")<<",\"pp_cost_raw\":"<<r.pp<<",\"command_power_cost_raw\":"<<r.xp<<'}';}
void snapshot_json(std::ostream&o,const Snapshot&s){o<<"{\"country_index\":"<<s.country<<",\"date_raw\":"<<s.date<<",\"played\":"<<(s.country==s.played?"true":"false")<<",\"paused\":"<<(s.paused?"true":"false")<<",\"political_power_raw\":"<<s.pp<<",\"command_power_raw\":"<<s.xp<<",\"slot\":\"army_chief\",\"fixed_point_scale\":100000,\"candidates\":[";bool first=true;for(auto&r:s.rows){if(!first)o<<',';first=false;row_json(o,r);}o<<"]}";}
std::string error(const char*e){return std::string("{\"ok\":false,\"posted\":false,\"effect_verified\":false,\"error\":\"")+e+"\"}";}
std::vector<std::string_view> split(std::string_view s){std::vector<std::string_view>o;while(!s.empty()){auto k=s.find_first_not_of(" \t\r\n");if(k==s.npos)break;s.remove_prefix(k);k=s.find_first_of(" \t\r\n");o.push_back(s.substr(0,k));if(k==s.npos)break;s.remove_prefix(k);}return o;}
template<class T>bool number(std::string_view v,T&n){auto r=std::from_chars(v.data(),v.data()+v.size(),n);return r.ec==std::errc{}&&r.ptr==v.data()+v.size();}
std::string command(std::string_view payload){
 auto a=split(payload);if(a.size()==1&&a[0]=="status")return "{\"ok\":true,\"operation\":\"native_advisors_exp_v2\",\"ready\":false,\"live_validated\":false,\"slot\":\"army_chief\",\"normal_command_queue\":true,\"effect_verified\":false}";
 bool list=!a.empty()&&a[0]=="list",quote=!a.empty()&&a[0]=="quote",build=!a.empty()&&a[0]=="appoint_build",post=!a.empty()&&a[0]=="appoint_post";
 if((!list&&!quote&&!build&&!post)||a.size()!=(list?2:quote?4:9))return error("expected list TAG, quote TAG OLD NEW, appoint_build/post TAG DATE OLD NEW PP CP PP_COST CP_COST");
 if(a[1]!="GER"&&a[1]!="ITA")return error("experimental country scope is GER or ITA");
 Snapshot s;if(!snapshot(a[1],s))return error("validated own-country advisor snapshot unavailable");if(s.country!=s.played)return error("requires current played country");
 if(list){std::ostringstream o;o<<"{\"ok\":true,\"snapshot\":";snapshot_json(o,s);o<<'}';return o.str();}
 if(!s.paused)return error("requires paused game");auto old=a[quote?2:3],next=a[quote?3:4];
 if((old!="-"&&!ident(old))||!ident(next))return error("invalid character id");
 const Row*selected=nullptr;const Row*target=nullptr;for(auto&r:s.rows){if(r.selected)selected=&r;if(r.id==next)target=&r;}
 if((selected?selected->id:std::string("-"))!=old)return error("army_chief slot changed since quote");
 if(!target||!target->available||target->selected)return error("target not an unselected own-country army_chief candidate");
 if(target->pp<0||target->xp<0)return error("negative native quote unsupported");
 if(!quote){int date{};std::int64_t pp{},xp{},ppcost{},xpcost{};if(!number(a[2],date)||!number(a[5],pp)||!number(a[6],xp)||!number(a[7],ppcost)||!number(a[8],xpcost))return error("invalid quote guard");if(date!=s.date)return error("date changed since quote");if(pp!=s.pp||xp!=s.xp)return error("resources changed since quote");if(ppcost!=target->pp||xpcost!=target->xp)return error("cost changed since quote");}
 // The normal Can is still called when unaffordable, but nothing is posted.
 U queue{};if(post){U idler{};if(!read(image+0x33ddb10,idler)||!idler)return error("idler unavailable");queue=reinterpret_cast<U>(engine<void*(*)(void*)>(0xb8e400)(reinterpret_cast<void*>(idler)));if(!queue)return error("normal queue unavailable");}
 auto role=native_string(slot);void*object=engine<void*(*)(std::size_t)>(0x25a01dc)(selected?0x58:0x50);if(!object)return error("normal allocation failed");
 if(selected)engine<void*(*)(void*,void*,void*,const String*)>(0x11d03f0)(object,reinterpret_cast<void*>(selected->character),reinterpret_cast<void*>(target->character),&role);
 else engine<void*(*)(void*,void*,const String*)>(0x11cc6d0)(object,reinterpret_cast<void*>(target->character),&role);
 U p=reinterpret_cast<U>(object),vt{};std::uint64_t h1{},h2{};std::string copied;
 bool verified=read(p,vt)&&vt==image+(selected?0x2a11e48:0x2a11a88)&&read(p+0x28,h1)&&h1==(selected?selected->handle:target->handle)&&(!selected||(read(p+0x30,h2)&&h2==target->handle))&&text(p+(selected?0x38:0x30),copied)&&copied==slot;
 // A constructor owns its CString; always use its native deleting destructor.
 auto destroy=[&](){U expected=image+(selected?0x11d3880:0x11d2f00);engine<void*(*)(void*,unsigned)>(expected-image)(object,1);};
 if(!verified){destroy();return error("native command fields did not match");}
 bool can=engine<bool(*)(void*,void*)>(selected?0x11f1910:0x11ecc20)(object,nullptr);bool affordable=s.pp>=target->pp&&s.xp>=target->xp,posted=false,accepted=false;
 if(post&&can&&affordable){posted=true;accepted=engine<bool(*)(void*,void*,unsigned char)>(0x22c4250)(reinterpret_cast<void*>(queue),object,0);}else destroy();
 std::ostringstream o;o<<"{\"ok\":"<<(can&&affordable&&(!post||accepted)?"true":"false")<<",\"constructed_verified\":true,\"native_can_execute\":"<<(can?"true":"false")<<",\"affordable\":"<<(affordable?"true":"false")<<",\"posted\":"<<(posted?"true":"false")<<",\"queue_accepted\":"<<(accepted?"true":"false")<<",\"effect_verified\":false,\"readback_required\":true,\"old\":\""<<old<<"\",\"target\":";row_json(o,*target);o<<",\"before\":";snapshot_json(o,s);o<<'}';return o.str();
}
#ifndef IRON_ADVISORS_HOST
const char* __cdecl callback(U base,const char*payload){static thread_local std::string result;result=base==image?command(payload):error("image mismatch");return result.c_str();}
DWORD WINAPI initialize(void*){image=reinterpret_cast<U>(GetModuleHandleW(nullptr));auto bridge=GetModuleHandleW(L"iron_bridge.dll");auto add=bridge?reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(bridge,"IronRegisterOperation")):nullptr;if(!add)return 11;wchar_t path[32768]{};if(!GetModuleFileNameW(nullptr,path,32768)||iron::sidecar::hash_file(path)!="bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037")return 12;
 if(!iron::sidecar::pin(image,0x1168ae0,"40534883ec50488bd9488d4c2430e8dd"))return 13;
 if(!iron::sidecar::pin(image,0x2284870,"4883ec288b013d681200007624488b05"))return 13;
 if(!iron::sidecar::pin(image,0x1023c90,"40534883ec6048837a180f488bd9488b"))return 13;
 if(!iron::sidecar::pin(image,0x1332160,"48895c241048896c2418488974242057"))return 13;
 if(!iron::sidecar::pin(image,0x1330770,"48895c241048896c2418488974242057"))return 13;
 if(!iron::sidecar::pin(image,0xb8e400,"488b8930050000488b0148ffa0880000"))return 13;
 if(!iron::sidecar::pin(image,0x25a01dc,"40534883ec20488bd9eb0f488bcbe89d"))return 13;
 if(!iron::sidecar::pin(image,0x11d03f0,"48895c241848894c24085556574883ec"))return 13;
 if(!iron::sidecar::pin(image,0x11cc6d0,"48895c241848894c2408574883ec3049"))return 13;
 if(!iron::sidecar::pin(image,0x11d3880,"48895c2408574883ec20488d05b7e583"))return 13;
 if(!iron::sidecar::pin(image,0x11d2f00,"48895c2408574883ec20488d0577eb83"))return 13;
 if(!iron::sidecar::pin(image,0x11f1910,"48895c240848896c2410488974241848"))return 13;
 if(!iron::sidecar::pin(image,0x11ecc20,"48895c24104889742418574883ec3048"))return 13;
 if(!iron::sidecar::pin(image,0x22c4250,"48895c2408555657488dac2470ffffff"))return 13;
 if(!iron::sidecar::pin(image,0x716da0,"40534883ec30803d6488f70200488bd9"))return 13;
 if(!iron::sidecar::pin(image,0x734b40,"4881c1f00f0000e9a40afeffcccccccc"))return 13;
 if(!iron::sidecar::pin(image,0x23a020,"488d4110c3cccccccccccccccccccccc"))return 13;
 if(!iron::sidecar::pin(image,0x707c40,"488d4130c3cccccccccccccccccccccc"))return 13;
 if(!iron::sidecar::pin(image,0xabc290,"488d4168c3cccccccccccccccccccccc"))return 13;
 if(!iron::sidecar::pin(image,0x1003220,"488d8180000000c3cccccccccccccccc"))return 13;
 if(!iron::sidecar::pin(image,0x1b2ff50,"40534883ec20488bd9488b094885c974"))return 13;
 if(!iron::sidecar::pin(image,0x1793f7f,"488b052a97c401b924050000ba200500"))return 13;
 if(!iron::sidecar::pin(image,0x179afa6,"b920050000bb2405000083b820050000"))return 13;
 if(!iron::sidecar::pin(image,0x1171b3e,"488b4c243848398fe00000007d094885"))return 13;
 if(!iron::sidecar::pin(image,0x1171c95,"498bcce88315e9ff488bd0498d8db800"))return 13;
 if(!iron::sidecar::pin(image,0xd73190,"488d4148c3cccccccccccccccccccccc"))return 13;
 if(!iron::sidecar::pin(image,0x1172f95,"488b0b4885c9744ce8ee01c0ff488d54"))return 13;
 if(!iron::sidecar::pin(image,0x102322b,"488d79280f57c00f110748896f1048c7"))return 13;
 if(!iron::sidecar::pin(image,0x1023244,"4c8d7148498bcee820c50fff9048896e"))return 13;
 return add(operation,callback);
}
#endif
}
#ifndef IRON_ADVISORS_HOST
BOOL WINAPI DllMain(HINSTANCE module,DWORD reason,LPVOID){if(reason==DLL_PROCESS_ATTACH){DisableThreadLibraryCalls(module);auto thread=CreateThread(nullptr,0,initialize,nullptr,0,nullptr);if(!thread)return FALSE;CloseHandle(thread);}return TRUE;}
#endif

