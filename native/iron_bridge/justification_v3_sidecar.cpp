#define IRON_JUSTIFICATION_OPERATION "native_justification_exp_v3"
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <bcrypt.h>
#include <algorithm>
#include <array>
#include <cstdint>
#include <cstring>
#include <fstream>
#include <string>
#include <string_view>
#include <vector>
#include <sstream>
#include <charconv>
#include "bridge_api.h"

#include "sidecar_pins.hpp"

#ifndef IRON_JUSTIFICATION_OPERATION
#define IRON_JUSTIFICATION_OPERATION "native_justification_exp_v3"
#endif

namespace {
using Address = std::uintptr_t;
constexpr char hash_pin[] = "bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037";
constexpr Address kCountryVtable = 0x2864730;
constexpr Address kDiplomacyVtable = 0x29de5e8;
constexpr Address kWarRelationVtable = 0x29dcc08;
constexpr Address kMilitaryAccessRelationVtable = 0x29dcd88;
constexpr Address kGenerateActionVtable = 0x2a079b8;
constexpr Address kDiplomaticActionCommandVtable = 0x2a073c8;
constexpr Address kIdlerVtable = 0x29e58d8;
constexpr int kGenerateWarGoal = 0x341b;
constexpr Address kTimedWargoalVtable=0x29c1d40;
constexpr Address kWarGoalTypeVtable=0x29b9b20;

struct NativeString {
    char inline_data[16]{};
    std::uint64_t size{};
    std::uint64_t capacity{15};
};

struct ActionDate {
    Address first{};
    int date_raw{};
    unsigned int padding{};
    Address second{};
};

struct PointerVector {
    Address data{};
    int capacity{};
    int count{};
};

struct Runtime {
    Address image{}, state{}, idler{}, queue{};
    Address actor_country{}, recipient_country{}, incoming_manager{};
    int date_raw{}, played{}, actor{}, recipient{};
    unsigned char paused{};
} runtime;

std::vector<std::string> attempted;

template<class T>
bool read(Address address, T& value) {
    if (!address) return false;
    SIZE_T received{};
    return ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(address),
                             &value, sizeof(value), &received) && received == sizeof(value);
}

bool pointer_is(Address address, Address expected) {
    Address actual{};
    return read(address, actual) && actual == expected;
}

bool pointer_vector(Address object, Address offset, PointerVector& out) {
    return read(object + offset, out.data) && read(object + offset + 8, out.capacity) &&
        read(object + offset + 12, out.count) && out.count >= 0 && out.count <= 100000 &&
        out.capacity >= out.count && out.capacity <= 100000 && (!out.count || out.data);
}

bool pointer_entries(const PointerVector& vector, std::vector<Address>& entries) {
    entries.clear();
    entries.resize(static_cast<std::size_t>(vector.count));
    if (!vector.count) return true;
    SIZE_T received{};
    return ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(vector.data),
        entries.data(), entries.size() * sizeof(Address), &received) &&
        received == entries.size() * sizeof(Address);
}

bool capture_global_context() {
    Address idler_vtable{};
    if (!read(runtime.image + 0x33dd6b0, runtime.state) || !runtime.state ||
        !read(runtime.image + 0x33ddb10, runtime.idler) || !runtime.idler ||
        !read(runtime.idler, idler_vtable) || idler_vtable != runtime.image + kIdlerVtable ||
        !read(runtime.idler + 0x6c1, runtime.paused) || runtime.paused > 1 ||
        !read(runtime.state + 0x520, runtime.played) ||
        !read(runtime.state + 0x468, runtime.date_raw)) return false;
    using GetQueue = void* (__fastcall*)(void*);
    runtime.queue = reinterpret_cast<Address>(reinterpret_cast<GetQueue>(runtime.image + 0xb8e400)(
        reinterpret_cast<void*>(runtime.idler)));
    return runtime.queue != 0;
}

bool lookup_country(std::string_view tag, int& index, Address& pointer) {
    if (tag.size() != 3) return false;
    NativeString name{};
    std::memcpy(name.inline_data, tag.data(), tag.size());
    name.size = tag.size();
    alignas(8) std::array<unsigned char, 16> native_tag{};
    using Parse = void* (__fastcall*)(void*, const NativeString*);
    using Lookup = void* (__fastcall*)(const void*);
    reinterpret_cast<Parse>(runtime.image + 0x1168ae0)(native_tag.data(), &name);
    std::memcpy(&index, native_tag.data(), sizeof(index));
    if (index <= 0) return false;
    pointer = reinterpret_cast<Address>(reinterpret_cast<Lookup>(runtime.image + 0xc07690)(native_tag.data()));
    Address table{}, expected{};
    int count{}, own_index{};
    return pointer && pointer_is(pointer, runtime.image + kCountryVtable) &&
        read(pointer + 8, own_index) && own_index == index &&
        read(runtime.state + 0x310, table) && table &&
        read(runtime.state + 0x31c, count) && index < count && count <= 10000 &&
        read(table + static_cast<Address>(index) * sizeof(Address), expected) && expected == pointer;
}


struct IntVector { Address data{}; int capacity{}, count{}; Address allocator{}; };
struct Task {
 Address handle{},vtable{};int type{},actor{},recipient{},start{},end{},cb_index{};
 std::int64_t total_cost{},daily_cost{},points{},threat{},progress_fraction{}; int remaining_days{},estimated_end{}; unsigned char pay_upfront{}; std::vector<int> states;
 bool operator==(const Task&)const=default;
};
struct Goal {Address handle{},object{};int actor{},recipient{},type{};bool available{};bool operator==(const Goal&)const=default;};
struct Snapshot {int date{},actor{};std::int64_t pp{};std::vector<Task>tasks;std::vector<Goal>goals;bool operator==(const Snapshot&)const=default;};
struct Created {int date{},actor{},recipient{},cb{},state{};bool accepted{};std::vector<Address> prior;Address bound{};int start{};} created;

bool string_value(Address at,std::string& value){
 NativeString s{};if(!read(at,s)||s.size>120||s.capacity<s.size)return false;
 value.resize(static_cast<std::size_t>(s.size));Address data=at;
 if(s.capacity>15){if(!read(at,data)||!data)return false;}
 SIZE_T got{};return value.empty()||(ReadProcessMemory(GetCurrentProcess(),reinterpret_cast<void*>(data),value.data(),value.size(),&got)&&got==value.size());
}
bool cb_database(Address& database,PointerVector& types){
 return read(runtime.image+0x33dd368,database)&&database&&pointer_is(database,runtime.image+0x29b9ba0)&&pointer_vector(database,0x40,types)&&types.count>1;
}
bool cb_type(int index,Address& type,bool require_enabled=true){
 Address db{};PointerVector v{};unsigned char enabled{};
 return cb_database(db,v)&&index>0&&index<v.count&&read(v.data+static_cast<Address>(index)*8,type)&&type&&pointer_is(type,runtime.image+kWarGoalTypeVtable)&&read(type+0x10,enabled)&&(!require_enabled||enabled==1);
}
int cb_index(Address type){Address db{};PointerVector v{};if(!cb_database(db,v))return 0;
 for(int i=1;i<v.count;++i){Address p{};if(!read(v.data+static_cast<Address>(i)*8,p))return 0;if(p==type)return i;}return 0;}
bool ints(Address at,std::vector<int>& values){
 IntVector v{};if(!read(at,v)||v.count<0||v.count>4096||v.capacity<v.count||v.capacity>100000||(v.count&&!v.data))return false;
 values.resize(static_cast<std::size_t>(v.count));if(!v.count)return true;
 SIZE_T got{};return ReadProcessMemory(GetCurrentProcess(),reinterpret_cast<void*>(v.data),values.data(),values.size()*4,&got)&&got==values.size()*4;
}
bool snapshot(std::string_view actor,Snapshot& s){
 s={};Address manager{},owner{},diplomacy{};PointerVector vector{};std::vector<Address> entries;
 if(!capture_global_context()||!lookup_country(actor,runtime.actor,runtime.actor_country)||runtime.played!=runtime.actor||!runtime.paused||
  !read(runtime.actor_country+0xf90,manager)||!manager||!read(manager+0xc8,owner)||owner!=runtime.actor_country||!read(manager+0xe0,s.pp)||
  !pointer_vector(manager,8,vector)||!pointer_entries(vector,entries))return false;
 s.date=runtime.date_raw;s.actor=runtime.actor;
 for(Address p:entries){Task t{};t.handle=p;Address vt{};
  if(!read(p,vt)||vt<runtime.image||vt>=runtime.image+0x3400000||!read(p+8,t.type))return false;t.vtable=vt-runtime.image;
  if(t.vtable==kTimedWargoalVtable){Address cb{};
   if(t.type!=0x3407||!read(p+0x10,t.actor)||t.actor!=s.actor||!read(p+0x14,t.recipient)||!read(p+0x18,t.total_cost)||
    !read(p+0x20,t.daily_cost)||!read(p+0x28,t.points)||!read(p+0x38,t.start)||!read(p+0x50,t.end)||!read(p+0x60,t.pay_upfront)||t.pay_upfront>1||!read(p+0x88,t.threat)||!ints(p+0x68,t.states)||!read(p+0x80,cb)||!(t.cb_index=cb_index(cb)))return false;
   t.remaining_days=-1;t.estimated_end=919791264;
   if(t.total_cost>0&&t.daily_cost>0){
    using Progress=void*(__fastcall*)(void*,std::int64_t*);using Remaining=int(__fastcall*)(void*);using End=void*(__fastcall*)(void*,ActionDate*);
    reinterpret_cast<Progress>(runtime.image+0xb2cbc0)(reinterpret_cast<void*>(p),&t.progress_fraction);
    t.remaining_days=reinterpret_cast<Remaining>(runtime.image+0xb2adb0)(reinterpret_cast<void*>(p));
    ActionDate date{};reinterpret_cast<End>(runtime.image+0xb2a930)(reinterpret_cast<void*>(p),&date);t.estimated_end=date.date_raw;
   }
  }
  s.tasks.push_back(t);
 }
 if(!read(runtime.actor_country+0xf88,diplomacy)||!pointer_is(diplomacy,runtime.image+kDiplomacyVtable))return false;
 PointerVector all{},available{};std::vector<Address> goals,ready;
 if(!pointer_vector(diplomacy,0x80,all)||!pointer_entries(all,goals)||!pointer_vector(diplomacy,0x68,available)||!pointer_entries(available,ready))return false;
 for(auto p:goals){Goal g{};g.object=p;
  if(!pointer_is(p,runtime.image+0x2a59250)||!read(p+8,g.handle)||!read(p+0x30,g.type)||!read(p+0x38,g.actor)||!read(p+0x3c,g.recipient))return false;
  g.available=std::find(ready.begin(),ready.end(),p)!=ready.end();s.goals.push_back(g);}
 return true;
}
std::string jsnapshot(const Snapshot&s){std::ostringstream o;
 o<<"{\"date_raw\":"<<s.date<<",\"actor_index\":"<<s.actor<<",\"played_index\":"<<s.actor<<",\"paused\":true,\"political_power_raw\":"<<s.pp<<",\"tasks\":[";bool comma=false;
 for(auto&t:s.tasks){if(comma)o<<',';comma=true;o<<"{\"handle\":\"0x"<<std::hex<<t.handle<<"\",\"vtable_rva\":\"0x"<<t.vtable<<std::dec<<"\",\"type\":"<<t.type;
 if(t.vtable==kTimedWargoalVtable){o<<",\"actor_index\":"<<t.actor<<",\"recipient_index\":"<<t.recipient<<",\"cb_type_index\":"<<t.cb_index<<",\"start_storage_guard_raw\":"<<t.start<<",\"end_storage_raw\":"<<t.end<<",\"start_date_raw\":";
 if(t.start==919791264)o<<"null";else o<<t.start;
 o<<",\"end_date_override_raw\":";if(t.end==919791264)o<<"null";else o<<t.end;
 o<<",\"total_cost_raw\":"<<t.total_cost<<",\"daily_cost_raw\":"<<t.daily_cost<<",\"points_raw\":"<<t.points<<",\"pay_upfront\":"<<(t.pay_upfront?"true":"false")<<",\"threat_raw\":"<<t.threat<<",\"progress_fraction_raw\":";
 if(t.total_cost>0&&t.daily_cost>0)o<<t.progress_fraction;else o<<"null";
 o<<",\"ui_remaining_days\":";if(t.remaining_days<0)o<<"null";else o<<t.remaining_days;
 o<<",\"ui_estimated_end_date_raw\":";if(t.estimated_end==919791264)o<<"null";else o<<t.estimated_end;
 o<<",\"date_semantics\":\"optional_storage_plus_current_engine_estimate_not_completion_evidence\",\"states\":[";
 for(std::size_t i=0;i<t.states.size();++i){if(i)o<<',';o<<t.states[i];}o<<']';}o<<'}';}
 o<<"],\"goals\":[";comma=false;for(auto&g:s.goals){if(comma)o<<',';comma=true;o<<"{\"handle\":\"0x"<<std::hex<<g.handle<<std::dec<<"\",\"actor_index\":"<<g.actor<<",\"recipient_index\":"<<g.recipient<<",\"type_token\":"<<g.type<<",\"available\":"<<(g.available?"true":"false")<<'}';}
 o<<"],\"task_inventory_complete\":true,\"goal_inventory_complete\":true}";return o.str();}
std::string error(std::string_view m){return "{\"ok\":false,\"error\":\""+std::string(m)+"\"}";}
bool valid_tag(std::string_view s){return s.size()==3&&s.find_first_not_of("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")==s.npos;}
bool state_owned(Address country,int sid){PointerVector v{};std::vector<Address>items;int hits{};
 if(!pointer_vector(country,0x460,v)||!pointer_entries(v,items))return false;int index{};if(!read(country+8,index))return false;
 for(auto p:items){int id{},owner{};if(!pointer_is(p,runtime.image+0x29b4d58)||!read(p+0x58,id)||!read(p+0xc8,owner))return false;if(id==sid&&owner==index)++hits;}return hits==1;}
std::string hex(Address p){std::ostringstream o;o<<"0x"<<std::hex<<p;return o.str();}

void bind_created(const Snapshot&s){
 if(!created.accepted||s.actor!=created.actor)return;
 std::vector<const Task*> matches;
 for(auto&t:s.tasks)if(t.vtable==kTimedWargoalVtable&&t.recipient==created.recipient)matches.push_back(&t);
 if(matches.size()!=1)return;const auto&t=*matches[0];
 if(t.cb_index==created.cb&&t.states==std::vector<int>{created.state}&&std::find(created.prior.begin(),created.prior.end(),t.handle)==created.prior.end()){
  if(!created.bound){created.bound=t.handle;created.start=t.start;}
 }
}
// Reversible full-before guard: the complete canonical snapshot, not a digest or gameplay input.
std::string baseline_token(const Snapshot&s){const auto raw=jsnapshot(s);std::string out;out.reserve(raw.size()*2);constexpr char digits[]="0123456789abcdef";
 for(unsigned char c:raw){out+=digits[c>>4];out+=digits[c&15];}return out;}
struct Result {bool constructed{},ui{},can{},posted{},accepted{};std::int64_t quote{};int estimate{};};
bool action(const Snapshot&before,int recipient,int cb,int state,bool cancel,bool post,Result&r,std::int64_t expected_quote=-1,std::string_view attempt_key={}){
 using Allocate=void*(__fastcall*)(std::size_t);
 using Ctor=void*(__fastcall*)(void*,const void*,const void*,void*,const IntVector*,const ActionDate*);
 using CmdCtor=void*(__fastcall*)(void*,void*);using Destroy=void*(__fastcall*)(void*,unsigned);
 using Eligible=bool(__fastcall*)(void*);using Gate=bool(__fastcall*)(void*,void*,void*);using Can=bool(__fastcall*)(void*,void*);
 using Quote=void*(__fastcall*)(std::int64_t*,const void*,const void*,const IntVector*,void*);
 using Days=int(__fastcall*)(void*);using Post=bool(__fastcall*)(void*,void*,unsigned char);
 Address type{},recipient_country{};int actual{};
 Address table{};if(!cb_type(cb,type,!cancel)||!read(runtime.state+0x310,table)||!read(table+static_cast<Address>(recipient)*8,recipient_country)||
  !pointer_is(recipient_country,runtime.image+kCountryVtable)||!read(recipient_country+8,actual)||actual!=recipient||(!cancel&&!state_owned(recipient_country,state)))return false;
 auto alloc=reinterpret_cast<Allocate>(runtime.image+0x25a01dc);auto da=reinterpret_cast<Destroy>(runtime.image+0x1183aa0);auto dc=reinterpret_cast<Destroy>(runtime.image+0x1183a40);
 auto a=alloc(0x98);if(!a)return false;
 IntVector v{reinterpret_cast<Address>(&state),1,1,0};ActionDate date{runtime.image+0x27963d0,before.date,0,runtime.image+0x2796400};
 reinterpret_cast<Ctor>(runtime.image+0x1181120)(a,reinterpret_cast<void*>(runtime.actor_country+8),reinterpret_cast<void*>(recipient_country+8),reinterpret_cast<void*>(type),&v,&date);
 Address addr=reinterpret_cast<Address>(a),cb_actual{};int token{},from{},from2{},to{},to2{},raw{},status{};unsigned char normal{};std::vector<int>states;
 r.constructed=pointer_is(addr,runtime.image+kGenerateActionVtable)&&read(addr+8,token)&&token==kGenerateWarGoal&&
  read(addr+0x14,from)&&from==before.actor&&read(addr+0x18,from2)&&from2==from&&read(addr+0x1c,to)&&to==recipient&&read(addr+0x20,to2)&&to2==to&&
  read(addr+0x30,raw)&&raw==before.date&&read(addr+0x68,status)&&status==0&&read(addr+0x72,normal)&&normal==1&&read(addr+0x90,cb_actual)&&cb_actual==type&&ints(addr+0x78,states)&&states==std::vector<int>{state};
 if(!r.constructed){da(a,1);return false;}
 if(cancel)*reinterpret_cast<unsigned char*>(addr+0x72)=0;
 if(!cancel){reinterpret_cast<Quote>(runtime.image+0x1186810)(&r.quote,reinterpret_cast<void*>(addr+0x18),reinterpret_cast<void*>(addr+0x20),reinterpret_cast<IntVector*>(addr+0x78),reinterpret_cast<void*>(type));r.estimate=reinterpret_cast<Days>(runtime.image+0x1185e20)(a);}
 auto ui=reinterpret_cast<Eligible>(runtime.image+0x11c22b0);auto gate=reinterpret_cast<Gate>(runtime.image+0x11bad40);auto can=reinterpret_cast<Can>(runtime.image+0x11c2420);
 r.ui=ui(a)&&gate(a,nullptr,nullptr);
 auto c=alloc(0x30);if(!c){da(a,1);return false;}reinterpret_cast<CmdCtor>(runtime.image+0x1180ee0)(c,a);Address attached{};
 if(!pointer_is(reinterpret_cast<Address>(c),runtime.image+kDiplomaticActionCommandVtable)||!read(reinterpret_cast<Address>(c)+0x28,attached)||attached!=addr){dc(c,1);return false;}
 r.can=can(c,nullptr);
 if(!cancel&&(r.quote<0||r.quote>before.pp||(expected_quote>=0&&r.quote!=expected_quote)))r.can=false;
 if(!post){dc(c,1);return true;}
 Snapshot fresh{};std::string actor_tag;
 // Resolve exactly the actor TAG from the validated literal table, not localized names.
 Address database{},strings{};int tag_count{};NativeString tag{};
 if(!read(runtime.image+0x33df288,database)||!database||!read(database,strings)||!read(database+0xc,tag_count)||before.actor>=tag_count||
  !read(strings+static_cast<Address>(before.actor)*0x20,tag)||tag.size!=3||tag.capacity!=15){dc(c,1);return false;}
 actor_tag.assign(tag.inline_data,3);
 if(!snapshot(actor_tag,fresh)||fresh!=before){r.ui=false;r.can=false;dc(c,1);return true;}
 r.ui=r.ui&&ui(a)&&gate(a,nullptr,nullptr);r.can=r.can&&can(c,nullptr);
 if(!cancel){std::int64_t quote{};reinterpret_cast<Quote>(runtime.image+0x1186810)(&quote,reinterpret_cast<void*>(addr+0x18),reinterpret_cast<void*>(addr+0x20),reinterpret_cast<IntVector*>(addr+0x78),reinterpret_cast<void*>(type));
  if(quote!=r.quote||quote<0||quote>before.pp){r.can=false;}}
 if(!r.ui||!r.can){dc(c,1);return true;}
 attempted.push_back(std::string(attempt_key));r.posted=true;r.accepted=reinterpret_cast<Post>(runtime.image+0x22c4250)(reinterpret_cast<void*>(runtime.queue),c,0);return true;
}
std::string execute(std::string_view payload){
 if(payload=="status")return R"({"ok":true,"kind":"native_justification_status","operation":"native_justification_exp_v3","ready":false,"abi_ready":true,"experimental":true,"normal_ctor_queue":true,"live_effect_verified":false,"base_create_cancel_live_validated":true,"corrected_date_readback_live_validated":true,"cross_hour_cancel_live_validated":false,"frozen_existing_own_instance_cancel_live_validated":false,"supported_actions":["create_one_state_justification","cancel_fresh_unique_own_one_state_instance"],"pp_scale":100000,"activity_fixedpoint_scale":100000,"date_unset_sentinel":919791264,"long_term_completion":"unknown","cooldown_raw":null})";
 std::istringstream in{std::string(payload)};std::string verb,actor,target,extra,hs,baseline;int date{},cb{},sid{},start{};std::int64_t pp{},quote{};Address handle{};
 if(!(in>>verb>>date>>actor)||date<=0||!valid_tag(actor))return error("typed DATE ACTOR required");
 Snapshot before{};if(!snapshot(actor,before)||before.date!=date)return error("paused current actor/date snapshot required");bind_created(before);
 if(verb=="list"){if(in>>extra)return error("unexpected field");return "{\"ok\":true,\"kind\":\"native_justification_read\",\"snapshot\":"+jsnapshot(before)+",\"baseline_token\":\""+baseline_token(before)+"\",\"local_created_handle\":"+(created.bound?"\""+hex(created.bound)+"\"":"null")+"}";}
 if(verb=="types"){
  if(in>>extra)return error("unexpected field");Address db{};PointerVector v{};if(!cb_database(db,v))return error("cb database unavailable");std::ostringstream o;o<<"{\"ok\":true,\"date_raw\":"<<date<<",\"types\":[";bool comma=false;
  for(int i=1;i<v.count;++i){Address t{};std::string key;if(!cb_type(i,t))continue;if(!string_value(t+0x18,key)||key.find_first_not_of("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_.-")!=key.npos)return error("cb literal identity unavailable");if(comma)o<<',';comma=true;o<<"{\"index\":"<<i<<",\"key\":\""<<key<<"\",\"handle\":\""<<hex(t)<<"\"}";}o<<"]}";return o.str();
 }
 if(!(in>>target)||!valid_tag(target)||target==actor||!lookup_country(target,runtime.recipient,runtime.recipient_country))return error("distinct native recipient required");
 if(verb=="states"){
  if(in>>extra)return error("unexpected field");PointerVector v{};std::vector<Address>items;if(!pointer_vector(runtime.recipient_country,0x460,v)||!pointer_entries(v,items))return error("states unavailable");std::ostringstream o;o<<"{\"ok\":true,\"date_raw\":"<<date<<",\"recipient_index\":"<<runtime.recipient<<",\"states\":[";bool comma=false;
  for(auto p:items){int id{},owner{};if(!pointer_is(p,runtime.image+0x29b4d58)||!read(p+0x58,id)||!read(p+0xc8,owner))return error("state identity unavailable");if(owner!=runtime.recipient)continue;if(comma)o<<',';comma=true;o<<id;}o<<"]}";return o.str();
 }
 bool cancel=verb=="probe_cancel"||verb=="post_cancel";bool post=verb=="post_create"||verb=="post_cancel";
 bool onlyquote=verb=="quote_create";
 if(!cancel&&verb!="probe_create"&&verb!="post_create"&&!onlyquote)return error("unsupported verb");
 if(cancel){if(!(in>>hs>>start>>cb>>sid>>pp)||hs.size()<3||!hs.starts_with("0x"))return error("cancel needs HANDLE START_STORAGE_GUARD CB STATE PP");auto [end,ec]=std::from_chars(hs.data()+2,hs.data()+hs.size(),handle,16);if(ec!=std::errc{}||end!=hs.data()+hs.size()||!handle)return error("invalid handle");}
 else if(!(in>>cb>>sid)||(!onlyquote&&!(in>>pp>>quote)))return error("create needs CB STATE PP QUOTE");
 if(!onlyquote){if(!(in>>baseline)||baseline!=baseline_token(before))return error("exact complete fresh before guard required");}
 if(in>>extra||cb<=0||sid<=0||(!onlyquote&&pp!=before.pp))return error("stale resource or malformed target");
 int matches{};const Task*selected{};
 for(auto&t:before.tasks)if(t.vtable==kTimedWargoalVtable&&t.recipient==runtime.recipient){++matches;selected=&t;}
 if(cancel){if(matches!=1||!selected||selected->actor!=before.actor||selected->handle!=handle||selected->start!=start||selected->cb_index!=cb||selected->states!=std::vector<int>{sid})return error("cancel requires exact unique own frozen instance; ambiguous pairs protected");}
 else if(matches)return error("recipient already has a justification; existing instance protected");
 auto key=std::string(cancel?"cancel/":"create/")+std::to_string(before.actor)+"/"+std::to_string(runtime.recipient)+"/"+std::to_string(cb)+"/"+std::to_string(sid)+(cancel?"/"+hex(handle):"");
 if(std::find(attempted.begin(),attempted.end(),key)!=attempted.end())return error("Post already attempted; reconcile without resend");
 Result probe{};if(!action(before,runtime.recipient,cb,sid,cancel,false,probe))return error("normal constructor identity failed");
 if(!onlyquote&&!cancel&&probe.quote!=quote)return error("normal dynamic PP quote changed");
 Result result=probe;
 if(post&&probe.ui&&probe.can){if(!action(before,runtime.recipient,cb,sid,cancel,true,result,probe.quote,key))return error("normal Post construction or fresh snapshot failed");
  if(!cancel&&result.accepted){created={date,before.actor,runtime.recipient,cb,sid,true,{},0,0};for(auto&t:before.tasks)created.prior.push_back(t.handle);}}
 std::ostringstream o;o<<"{\"ok\":true,\"kind\":\"native_justification_attempt\",\"operation\":\""<<verb<<"\",\"actor\":\""<<actor<<"\",\"recipient\":\""<<target<<"\",\"recipient_index\":"<<runtime.recipient<<",\"cb_type_index\":"<<cb<<",\"state_id\":"<<sid<<",\"constructed_verified\":"<<(result.constructed?"true":"false")<<",\"normal_ui_available\":"<<(result.ui?"true":"false")<<",\"can_execute\":"<<(result.can?"true":"false")<<",\"posted\":"<<(result.posted?"true":"false")<<",\"queue_accepted\":"<<(result.accepted?"true":"false")<<",\"effect_verified\":false,\"cost_raw\":";
 if(cancel)o<<"null";else o<<result.quote;
 o<<",\"cost_semantics\":\""<<(cancel?"unknown_cancel_refund":"normal_engine_dynamic_create_quote")<<"\",\"estimated_duration_days\":";
 if(cancel)o<<"null";else o<<result.estimate;
 o<<",\"long_term_completion\":\"unknown\",\"before\":"<<jsnapshot(before)<<",\"before_token\":\""<<baseline_token(before)<<"\"}";return o.str();
}
const char* __cdecl callback(std::uintptr_t image,const char* payload){static thread_local std::string result;result=image==runtime.image?execute(payload?payload:""):error("image mismatch");return result.c_str();}
DWORD WINAPI initialize(void*){
 runtime.image=reinterpret_cast<Address>(GetModuleHandleW(nullptr));auto bridge=GetModuleHandleW(L"iron_bridge.dll");auto add=bridge?reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(bridge,"IronRegisterOperation")):nullptr;if(!add)return 11;
 wchar_t path[32768]{};if(!GetModuleFileNameW(nullptr,path,32768)||iron::sidecar::hash_file(path)!=hash_pin)return 12;
 const auto pin=[](Address rva,std::string_view bytes){return iron::sidecar::pin(runtime.image,rva,bytes);};
 if(!pin(0x1168ae0,"40534883ec50488bd9488d4c2430e8dd6efbfe90488d4c24") ||
 !pin(0xc07690,"48895c2410574883ec30803d707fa80200488bd90f84dd00") ||
 !pin(0xb8e400,"488b8930050000488b0148ffa088000000cccccccccccccc") ||
 !pin(0x25a01dc,"40534883ec20488bd9eb0f488bcbe89dea040085c0741348") ||
 !pin(0x1181120,"4c8bdc49895b1049894b08565741564883ec60498bf94c8b") ||
 !pin(0x1183aa0,"48895c2408574883ec20488d05073f88018bfa488901488b") ||
 !pin(0x1183a40,"48895c2408574883ec20488d0577398801488bd94889018b") ||
 !pin(0x11c22b0,"40534881ec90010000488bd94883c1148b018b531c3bc274") ||
 !pin(0x11bad40,"48895c24084c894424185556574154415541564157488d6c") ||
 !pin(0x1180ee0,"48894c2408534883ec30488bd9c6410800c7410cffffffff") ||
 !pin(0x11c2420,"48895c2410488974241848897c242055488bec4883ec7048") ||
 !pin(0x22c4250,"48895c2408555657488dac2470ffffff4881ec9001000048") ||
 !pin(0x1186810,"48895c241055565741544155415641574883ec40488bbc24") ||
 !pin(0x1185e20,"4883ec38488b81900000004c8d49784c8d41204889442420") ||
 !pin(0x1d2a34d,"807e72000f8467020000488b815006000048898690000000") ||
 !pin(0x1d2a548,"488bcee8607d49ff84c07422488b064533c033d2488bceff") ||
 !pin(0x118d00b,"4c8d7f20403877720f841d080000488b8f900000004c8d4f") ||
 !pin(0x118d836,"41b807340000498bd7498bcce8a940a7ff488b9c24580100") ||
 !pin(0xa8826d,"83ff017c183b7b4c7d13488b4340488b04f8488b5c244048") ||
 !pin(0xb2cbc0,"48895c2410488974241848897c242041564883ec30803d35") ||
 !pin(0xb2adb0,"48895c24104889742418574883ec30803d4b48b60200488b") ||
 !pin(0xb2a930,"48895c241048896c2418565741564883ec50488bfa4c8bf1") ||
 !pin(0xb2f950,"48895c2408574883ec20488bd9488bfa4883c110e807880d") ||
 !pin(0x1d13eec,"498d4818e8fb3ceffe488bc8e8e334a0fe41b807340000eb"))return 13;
 return add(IRON_JUSTIFICATION_OPERATION,callback);
}
}
#ifndef IRON_JUSTIFICATION_TEST_HOST
BOOL WINAPI DllMain(HINSTANCE m,DWORD reason,LPVOID){if(reason==DLL_PROCESS_ATTACH){DisableThreadLibraryCalls(m);auto t=CreateThread(nullptr,0,initialize,nullptr,0,nullptr);if(!t)return FALSE;CloseHandle(t);}return TRUE;}
#endif
