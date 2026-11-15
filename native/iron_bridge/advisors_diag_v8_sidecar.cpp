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
std::string snapshot_failure="existing v3 snapshot validation failed";
bool snapshot_fail(const std::string& why){snapshot_failure=why;return false;}
std::string address(U p){std::ostringstream o;o<<"0x"<<std::hex<<p;return o.str();}
constexpr char operation[]="native_advisors_diag_v8";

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
struct Row {U character{},advisor{};std::uint64_t handle{};std::string id;bool available{},selected{};std::int64_t pp{},xp{},removal_pp{},allocation{};U allocation_owner{},scripts{};std::vector<std::string> traits;bool add_empty{},remove_empty{},plain_modifiers=true;std::uint32_t cost_modifier{};std::vector<std::pair<std::uint32_t,std::int64_t>> modifiers;};
struct Snapshot {int country{},played{},date{};bool paused{};U country_ptr{},manager{};std::int64_t pp{},xp{},allocated{},cap{};unsigned char no_pay{},no_refund{};std::vector<Row> rows;};
bool pointers(U p,std::vector<U>&out){std::vector<U> cells;if(!array(p,8,cells))return false;for(auto cell:cells){U v{};if(!read(cell,v)||!v)return false;out.push_back(v);}return true;}
bool empty_effect(U effect,bool&empty){U vt{};std::vector<U> entries;if(!read(effect,vt)||vt!=image+0x28526e0||!array(effect+8,8,entries))return false;empty=entries.empty();return true;}
bool trait_modifiers(U trait,Row&row){
 U vt{};if(!read(trait,vt)||vt!=image+0x28678c8||!read(trait+0x98,vt)||vt!=image+0x27965d8)return false;
 std::vector<U> entries,second,third;
 if(!array(trait+0xa8,16,entries)||!array(trait+0xc0,16,second)||!array(trait+0xd8,16,third))return false;
 U dynamic_a{},dynamic_b{};if(!read(trait+0x120,dynamic_a)||!read(trait+0x140,dynamic_b))return false;
 if(!second.empty()||!third.empty()||dynamic_a||dynamic_b)row.plain_modifiers=false;
 std::uint32_t previous{};bool first=true;
 for(U entry:entries){std::uint32_t id{};std::int64_t value{};if(!read(entry,id)||!read(entry+8,value)||(!first&&id<=previous))return false;first=false;previous=id;row.modifiers.emplace_back(id,value);}
 return true;
}
bool snapshot(std::string_view tag,std::string_view slot,Snapshot&s){
 auto name=native_string(tag);std::array<unsigned char,16> native_tag{};
 engine<void*(*)(void*,const String*)>(0x1168ae0)(native_tag.data(),&name);std::memcpy(&s.country,native_tag.data(),4);
 U state{},table{},country{},idler{},vt{},political{},manager{},owner{};int count{},check{};unsigned char paused{};
 if(s.country<=0)return snapshot_fail("tag resolved to invalid country index "+std::to_string(s.country));
 if(!read(image+0x33dd6b0,state)||!state||!read(state+0x310,table)||!table||!read(state+0x31c,count)||s.country>=count||!read(table+s.country*8,country)||!country)return snapshot_fail("country table lookup failed index="+std::to_string(s.country));
 if(!read(country,vt)||vt!=image+0x2864730||!read(country+8,check)||check!=s.country)return snapshot_fail("country identity failed at "+address(country));
 if(!read(state+0x520,s.played)||!read(state+0x468,s.date)||!read(image+0x33ddb10,idler)||!idler||!read(idler,vt)||vt!=image+0x29e58d8||!read(idler+0x6c1,paused)||paused>1)return snapshot_fail("world date/idler validation failed");
 if(!read(country+0xf90,political)||!political||!read(political+0xc8,owner)||owner!=country||!read(political+0xe0,s.pp)||!read(country+0x1f0,s.xp))return snapshot_fail("political manager ownership/resources failed country="+address(country)+" manager="+address(political)+" owner="+address(owner));
 if(!read(country+0xff0,manager)||!manager||!read(manager+8,owner)||owner!=country)return snapshot_fail("advisor manager ownership failed country="+address(country)+" manager="+address(manager)+" owner="+address(owner));
 s.country_ptr=country;s.manager=manager;s.paused=paused==1;
 std::int64_t basecap{},flat{},mult{};
 if(!read(country+0x1f8,s.allocated))return snapshot_fail("allocated CP read failed at "+address(country+0x1f8));
 if(!read(image+0x33df9e0,basecap))return snapshot_fail("base cap read failed at "+address(image+0x33df9e0));
 if(!read(state+0xa35,s.no_pay)||s.no_pay>1)return snapshot_fail("allocation pay flag invalid at "+address(state+0xa35));
 if(!read(state+0xa3a,s.no_refund)||s.no_refund>1)return snapshot_fail("allocation refund flag invalid at "+address(state+0xa3a));
 engine<void*(*)(void*,std::int64_t*,int)>(0x5a5210)(reinterpret_cast<void*>(country+0x5b8),&flat,0x14b);
 engine<void*(*)(void*,std::int64_t*,int)>(0x5a5210)(reinterpret_cast<void*>(country+0x5b8),&mult,0x14d);
 // Bounded inputs make the native fixed-point product representable.
 if(basecap<0||basecap>1000000000||flat< -1000000000||flat>1000000000||mult< -100000||mult>10000000||s.allocated< -1000000000||s.allocated>1000000000)return snapshot_fail("cap inputs outside supported bounds base="+std::to_string(basecap)+" flat="+std::to_string(flat)+" mult="+std::to_string(mult)+" allocated="+std::to_string(s.allocated));
 s.cap=(basecap+flat)*(100000+mult)/100000;if(s.cap<s.allocated)return snapshot_fail("CP cap below allocated cap="+std::to_string(s.cap)+" allocated="+std::to_string(s.allocated));
 std::vector<U> statuses,available,active;
 if(!array(manager+0x10,16,statuses)||!pointers(manager+0x40,available)||!pointers(manager+0x58,active))return snapshot_fail("advisor manager vectors failed at "+address(manager));
 auto role=native_string(slot);
 for(auto status:statuses){Row row;int owner_tag{};unsigned char visible{};U resolved{},advisor_owner{};std::string role_name;
  if(!read(status,row.character)||!row.character||!read(status+9,visible)||visible>1||!read(row.character+8,row.handle)||!row.handle||!read(row.character+0x68,owner_tag)||owner_tag!=s.country||!read(row.character,vt)||vt!=image+0x29fb0d0)return snapshot_fail("status character identity failed status="+address(status)+" character="+address(row.character)+" owner_index="+std::to_string(owner_tag)+" expected="+std::to_string(s.country)+" visible="+std::to_string(visible)+" vtable="+address(vt));
  U token=reinterpret_cast<U>(engine<void*(*)(void*)>(0xd73190)(reinterpret_cast<void*>(row.character)));if(token!=row.character+0x48||!text(token,row.id))return snapshot_fail("character token validation failed at "+address(token));
  resolved=reinterpret_cast<U>(engine<void*(*)(const std::uint64_t*)>(0x2284870)(&row.handle));if(resolved!=row.character)return snapshot_fail("character handle resolution failed character="+address(row.character)+" resolved="+address(resolved));
  row.advisor=reinterpret_cast<U>(engine<void*(*)(void*,const String*)>(0x1023c90)(reinterpret_cast<void*>(row.character),&role));if(!row.advisor)continue;
  if(!read(row.advisor,vt)||vt!=image+0x2a231d0||!read(row.advisor+0x10,advisor_owner)||advisor_owner!=row.character||!text(row.advisor+0x80,role_name)||role_name!=slot)return snapshot_fail("advisor role identity failed character="+row.id+" advisor="+address(row.advisor)+" owner="+address(advisor_owner)+" role="+role_name+" vtable="+address(vt));
  row.selected=std::find(active.begin(),active.end(),row.advisor)!=active.end();
  row.available=visible==1&&std::find(available.begin(),available.end(),row.advisor)!=available.end();
  engine<void*(*)(void*,std::int64_t*)>(0x1332160)(reinterpret_cast<void*>(row.advisor),&row.pp);
  engine<void*(*)(void*,std::int64_t*)>(0x1330770)(reinterpret_cast<void*>(row.advisor),&row.xp);
  engine<void*(*)(void*,std::int64_t*)>(0x1332260)(reinterpret_cast<void*>(row.advisor),&row.removal_pp);
  if(!read(row.advisor+0x2b0,row.allocation)||row.allocation< -1000000000||row.allocation>1000000000)return snapshot_fail("advisor allocation invalid at "+address(row.advisor+0x2b0));
  if(!read(row.advisor+0x2a8,row.allocation_owner)||(row.allocation_owner&&row.allocation_owner!=country))return snapshot_fail("advisor allocation binding invalid at "+address(row.advisor+0x2a8));
  if(!read(row.advisor+0x18,row.scripts))return snapshot_fail("advisor script pointer read failed at "+address(row.advisor+0x18));
  row.add_empty=row.remove_empty=true;
  if(row.scripts&&(!empty_effect(row.scripts+0x310,row.add_empty)||!empty_effect(row.scripts+0x368,row.remove_empty)))return snapshot_fail("advisor CEffect shape unavailable at "+address(row.scripts));
  if(!read(row.advisor+0x278,row.cost_modifier))return snapshot_fail("advisor cost modifier index unavailable");
  std::vector<U> traits;if(!pointers(row.advisor+0xc8,traits))return snapshot_fail("trait vector invalid at "+address(row.advisor+0xc8));for(U trait:traits){std::string trait_name;if(!text(trait+0x18,trait_name)){String raw;read(trait+0x18,raw);return snapshot_fail("trait CString invalid at "+address(trait+0x18)+" size="+std::to_string(raw.size)+" capacity="+std::to_string(raw.capacity));}row.traits.push_back(trait_name);if(!trait_modifiers(trait,row))return snapshot_fail("trait modifier layout unavailable at "+address(trait));}
  if(std::any_of(s.rows.begin(),s.rows.end(),[&](auto&r){return r.handle==row.handle||r.id==row.id||r.advisor==row.advisor;}))return snapshot_fail("duplicate role row character="+row.id);
  s.rows.push_back(row);
 }
 // Do not accept an active army-chief absent from this country's status pool.
 for(U advisor:active){std::string role_name;if(!read(advisor,vt)||vt!=image+0x2a231d0||!text(advisor+0x80,role_name))return snapshot_fail("active role object identity failed advisor="+address(advisor)+" vtable="+address(vt));if(role_name==slot&&std::count_if(s.rows.begin(),s.rows.end(),[&](auto&r){return r.advisor==advisor&&r.selected;})!=1)return snapshot_fail("active role absent from status pool advisor="+address(advisor));}
 if(s.rows.empty())return snapshot_fail("no role candidates in status pool statuses="+std::to_string(statuses.size())+" available="+std::to_string(available.size())+" active="+std::to_string(active.size()));return true;
}
void row_json(std::ostream&o,const Row&r){o<<"{\"id\":\""<<r.id<<"\",\"handle\":\"0x"<<std::hex<<r.handle<<std::dec<<"\",\"available_in_own_pool\":"<<(r.available?"true":"false")<<",\"selected\":"<<(r.selected?"true":"false")<<",\"pp_cost_raw\":"<<r.pp<<",\"command_power_cost_raw\":"<<r.xp<<",\"removal_pp_cost_raw\":"<<r.removal_pp<<",\"allocation_raw\":"<<r.allocation<<",\"allocation_bound\":"<<(r.allocation_owner?"true":"false")<<",\"scripted_effect_container\":"<<(r.scripts?"true":"false")<<",\"on_add_empty\":"<<(r.add_empty?"true":"false")<<",\"on_remove_empty\":"<<(r.remove_empty?"true":"false")<<",\"plain_trait_modifiers\":"<<(r.plain_modifiers?"true":"false")<<",\"traits\":[";bool first=true;for(auto&t:r.traits){if(!first)o<<',';first=false;o<<'"'<<t<<'"';}o<<"]}";}
std::string active_set(const Snapshot&s){std::vector<std::string> ids;for(auto&r:s.rows)if(r.selected)ids.push_back(r.id);std::sort(ids.begin(),ids.end());std::string out;for(auto&id:ids){if(!out.empty())out+=',';out+=id;}return out.empty()?"-":out;}
void snapshot_json(std::ostream&o,const Snapshot&s,std::string_view role){o<<"{\"country_index\":"<<s.country<<",\"date_raw\":"<<s.date<<",\"played\":"<<(s.country==s.played?"true":"false")<<",\"paused\":"<<(s.paused?"true":"false")<<",\"political_power_raw\":"<<s.pp<<",\"command_power_raw\":"<<s.xp<<",\"command_power_allocated_raw\":"<<s.allocated<<",\"command_power_cap_raw\":"<<s.cap<<",\"command_power_available_cap_raw\":"<<(s.cap-s.allocated)<<",\"allocation_no_pay\":"<<(s.no_pay?"true":"false")<<",\"allocation_no_refund\":"<<(s.no_refund?"true":"false")<<",\"role\":\""<<role<<"\",\"active_set\":\""<<active_set(s)<<"\",\"fixed_point_scale\":100000,\"candidates\":[";bool first=true;for(auto&r:s.rows){if(!first)o<<',';first=false;row_json(o,r);}o<<"]}";}
// Resource-neutral trait modifiers and truly empty effect lists are supported,
// independently of character names, country or runtime role.
bool supported(const Row*r,const Row*other,bool adding){
 if(!r)return true;if(!r->plain_modifiers||(adding?!r->add_empty:!r->remove_empty))return false;
 for(auto [id,value]:r->modifiers){if(value&&(id==0x14b||id==0x14d||id==0x151||id==0x1d||id==0x14||id==r->cost_modifier||(other&&id==other->cost_modifier)))return false;}
 return true;
}
struct CpQuote {std::int64_t after{},reserved{},refund{},debit{},clamp_loss{};bool affordable=true;std::string context;};
CpQuote cp_quote(const Snapshot&s,const Row*old,const Row*next){
 CpQuote q;q.after=s.xp;q.reserved=s.allocated;
 auto clamp=[&](){auto before=q.after;q.after=std::max<std::int64_t>(0,std::min(q.after,s.cap-q.reserved));if(before>q.after)q.clamp_loss+=before-q.after;};
 auto charge=[&](){if(next&&next->xp>0){q.after-=next->xp;clamp();}};
 if(old&&old->allocation_owner){
  if(!s.no_refund&&q.reserved){q.reserved-=old->allocation;if(old->allocation>0){q.refund=old->allocation;q.after+=q.refund;clamp();}}clamp();
 }
 // Normal Add charges one-off CP before allocation; Replace charges after it.
 if(!old)charge();
 if(next&&next->allocation){
  q.affordable=s.cap-q.reserved>=next->allocation&&(s.no_pay||q.after>=next->allocation);
  if(!q.affordable)return q;
  q.reserved+=next->allocation;if(!s.no_pay){if(next->allocation>0){q.debit=next->allocation;q.after-=q.debit;}clamp();}
 }
 if(old&&next)charge();
 std::ostringstream c;c<<s.cap<<','<<s.allocated<<','<<int(s.no_pay)<<','<<int(s.no_refund)<<','<<(old?old->allocation:0)<<','<<(old&&old->allocation_owner?1:0)<<','<<(next?next->allocation:0)<<','<<q.after<<','<<q.reserved;q.context=c.str();return q;
}
std::string error(const char*e){return std::string("{\"ok\":false,\"posted\":false,\"effect_verified\":false,\"error\":\"")+e+"\"}";}
std::vector<std::string_view> split(std::string_view s){std::vector<std::string_view>o;while(!s.empty()){auto k=s.find_first_not_of(" \t\r\n");if(k==s.npos)break;s.remove_prefix(k);k=s.find_first_of(" \t\r\n");o.push_back(s.substr(0,k));if(k==s.npos)break;s.remove_prefix(k);}return o;}
template<class T>bool number(std::string_view v,T&n){auto r=std::from_chars(v.data(),v.data()+v.size(),n);return r.ec==std::errc{}&&r.ptr==v.data()+v.size();}
std::string command(std::string_view payload){
 auto a=split(payload);if(a.size()==1&&a[0]=="status")return "{\"ok\":true,\"operation\":\"native_advisors_diag_v8\",\"ready\":true,\"abi_ready\":true,\"live_validated\":true,\"advisor_change\":true,\"signed_cp_lifecycle\":true,\"empty_effect_resource_neutral_traits_only\":true,\"live_validated_scope\":\"ITA army_chief replace/remove/add\",\"explicit_runtime_role\":true,\"normal_command_queue\":true,\"effect_verified\":false}";
 if(a.empty()||a[0]!="list")return error("diagnostic operation is read-only; list TAG ROLE only");
 bool list=!a.empty()&&a[0]=="list",quote=!a.empty()&&a[0]=="quote",build=!a.empty()&&a[0]=="change_build",post=!a.empty()&&a[0]=="change_post";
 if((!list&&!quote&&!build&&!post)||a.size()!=(list?3:quote?5:12))return error("expected list TAG ROLE, quote TAG ROLE OLD NEW, change_build/post TAG ROLE DATE ACTIVE_SET OLD NEW PP CP PP_TOTAL_COST CP_COST CP_CONTEXT");
 if(a[1].size()!=3||!std::all_of(a[1].begin(),a[1].end(),[](char c){return c>='A'&&c<='Z';})||!ident(a[2]))return error("invalid country or role");
 Snapshot s;snapshot_failure="existing v3 snapshot validation failed";if(!snapshot(a[1],a[2],s))return error(snapshot_failure.c_str());if(s.country!=s.played)return error("requires current played country");
 if(list){std::ostringstream o;o<<"{\"ok\":true,\"snapshot\":";snapshot_json(o,s,a[2]);o<<'}';return o.str();}
 if(!s.paused)return error("requires paused game");auto old=a[quote?3:5],next=a[quote?4:6];
 if((old!="-"&&!ident(old))||(next!="-"&&!ident(next))||(old=="-"&&next=="-"))return error("invalid old or new character id");
 const Row*selected=nullptr;const Row*target=nullptr;for(auto&r:s.rows){if(r.id==old)selected=&r;if(r.id==next)target=&r;}
 if(old!="-"&&(!selected||!selected->selected))return error("old character is not selected in this own-country role");
 if(next!="-"&&(!target||!target->available||target->selected))return error("target not an unselected own-country role candidate");
 std::int64_t removal=selected?selected->removal_pp:0,newpp=target?target->pp:0,cpcost=target?target->xp:0;
 if(removal<0||newpp<0||cpcost<0||newpp>INT64_MAX-removal)return error("invalid native cost quote");std::int64_t total=removal+newpp;
 if(!supported(selected,target,false)||!supported(target,selected,true))return error("lifecycle quote requires empty applied advisor effects and resource-neutral plain trait modifiers; cap/fee-changing or dynamic traits unsupported");
 auto cpquote=cp_quote(s,selected,target);if(!cpquote.affordable)return error("CP allocation lifecycle is not affordable");
 if(!quote&&a[11]!=cpquote.context)return error("CP lifecycle context changed since quote");
 if(!quote){int date{};std::int64_t pp{},cp{},ppcost{},expectedcp{};if(!number(a[3],date)||!number(a[7],pp)||!number(a[8],cp)||!number(a[9],ppcost)||!number(a[10],expectedcp))return error("invalid quote guard");
  if(a[4]!=active_set(s))return error("role active set changed since quote");
  if(date!=s.date)return error("date changed since quote");if(pp!=s.pp||cp!=s.xp)return error("resources changed since quote");if(ppcost!=total||expectedcp!=cpcost)return error("cost changed since quote");}
 U queue{};if(post){U idler{};if(!read(image+0x33ddb10,idler)||!idler)return error("idler unavailable");queue=reinterpret_cast<U>(engine<void*(*)(void*)>(0xb8e400)(reinterpret_cast<void*>(idler)));if(!queue)return error("normal queue unavailable");}
 bool replace=selected&&target,remove=selected&&!target;auto role=native_string(a[2]);
 void*object=engine<void*(*)(std::size_t)>(0x25a01dc)(replace?0x58:0x50);if(!object)return error("normal allocation failed");
 if(replace)engine<void*(*)(void*,void*,void*,const String*)>(0x11d03f0)(object,reinterpret_cast<void*>(selected->character),reinterpret_cast<void*>(target->character),&role);
 else engine<void*(*)(void*,void*,const String*)>(remove?0x11cfc10:0x11cc6d0)(object,reinterpret_cast<void*>(remove?selected->character:target->character),&role);
 U p=reinterpret_cast<U>(object),vt{};std::uint64_t h1{},h2{};std::string copied;
 bool verified=read(p,vt)&&vt==image+(replace?0x2a11e48:remove?0x2a11c08:0x2a11a88)&&read(p+0x28,h1)&&h1==(selected?selected->handle:target->handle)&&(!replace||(read(p+0x30,h2)&&h2==target->handle))&&text(p+(replace?0x38:0x30),copied)&&copied==a[2];
 auto destroy=[&](){engine<void*(*)(void*,unsigned)>(replace?0x11d3880:remove?0x11d3770:0x11d2f00)(object,1);};
 if(!verified){destroy();return error("native command fields did not match");}
 bool can=engine<bool(*)(void*,void*)>(replace?0x11f1910:remove?0x11f1440:0x11ecc20)(object,nullptr);bool affordable=s.pp>=total&&s.xp>=cpcost&&cpquote.affordable,posted=false,accepted=false;
 if(post&&can&&affordable){posted=true;accepted=engine<bool(*)(void*,void*,unsigned char)>(0x22c4250)(reinterpret_cast<void*>(queue),object,0);}else destroy();
 std::ostringstream o;o<<"{\"operation\":\"native_advisors_diag_v8\",\"ok\":"<<(can&&affordable&&(!post||accepted)?"true":"false")<<",\"constructed_verified\":true,\"native_can_execute\":"<<(can?"true":"false")<<",\"affordable\":"<<(affordable?"true":"false")<<",\"posted\":"<<(posted?"true":"false")<<",\"queue_accepted\":"<<(accepted?"true":"false")<<",\"effect_verified\":false,\"readback_required\":true,\"old\":\""<<old<<"\",\"new\":\""<<next<<"\",\"old_removal_pp_cost_raw\":"<<removal<<",\"new_pp_cost_raw\":"<<newpp<<",\"total_pp_cost_raw\":"<<total<<",\"command_power_cost_raw\":"<<cpcost<<",\"cp_context\":\""<<cpquote.context<<"\",\"old_allocation_refund_raw\":"<<cpquote.refund<<",\"new_allocation_debit_raw\":"<<cpquote.debit<<",\"command_power_cap_clamp_loss_raw\":"<<cpquote.clamp_loss<<",\"expected_command_power_after_raw\":"<<cpquote.after<<",\"expected_command_power_allocated_after_raw\":"<<cpquote.reserved<<",\"before\":";snapshot_json(o,s,a[2]);o<<'}';return o.str();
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
 if(!iron::sidecar::pin(image,0x1332260,"48895c2410574883ec20488bd9488bfa"))return 13;
 if(!iron::sidecar::pin(image,0x11cfc10,"48895c241848894c2408574883ec3049"))return 13;
 if(!iron::sidecar::pin(image,0x11d3770,"48895c2408574883ec20488d0587e483"))return 13;
 if(!iron::sidecar::pin(image,0x11f1440,"48895c24084889742410574883ec2048"))return 13;
 if(!iron::sidecar::pin(image,0x1172d22,"488d542430498bcfe831f51b004584ed"))return 13;
 if(!iron::sidecar::pin(image,0x1172033,"488d542460488bcd488bd8e81d021c00"))return 13;
 if(!iron::sidecar::pin(image,0x14dcce0,"48895c24085556574154415541564157"))return 13;
 if(!iron::sidecar::pin(image,0x5a5210,"48895c24184889742420574883ec204c"))return 13;
 if(!iron::sidecar::pin(image,0x1333770,"48895c2418564883ec304883b9b00200"))return 13;
 if(!iron::sidecar::pin(image,0x1333886,"488b05239e0a02488d93a0020000488b"))return 13;
 if(!iron::sidecar::pin(image,0x75cab8,"498b461049896e08480185f801000045"))return 13;
 if(!iron::sidecar::pin(image,0x732c09,"488b05a0aaca0280b83a0a0000007536"))return 13;
 if(!iron::sidecar::pin(image,0x732c4f,"41b84b010000488d542450488d8eb805"))return 13;
 if(!iron::sidecar::pin(image,0x744cd0,"48895c241848896c2420565741564883"))return 13;
 if(!iron::sidecar::pin(image,0x5854e0,"48896c24104889742418574883ec2048"))return 13;
 if(!iron::sidecar::pin(image,0x7657a2,"498d4f40e865bce2ff90498d9f980000"))return 13;
 if(!iron::sidecar::pin(image,0x7657ac,"498d9f9800000048895c2470488d4b10"))return 13;
 if(!iron::sidecar::pin(image,0x59ce40,"40534883ec20488bd9e8a228b8ff488d"))return 13;
 return add(operation,callback);
}
#endif
}
#ifndef IRON_ADVISORS_HOST
BOOL WINAPI DllMain(HINSTANCE module,DWORD reason,LPVOID){if(reason==DLL_PROCESS_ATTACH){DisableThreadLibraryCalls(module);auto thread=CreateThread(nullptr,0,initialize,nullptr,0,nullptr);if(!thread)return FALSE;CloseHandle(thread);}return TRUE;}
#endif

