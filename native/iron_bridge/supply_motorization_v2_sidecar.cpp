#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <array>
#include <charconv>
#include <cstdint>
#include <cstring>
#include <sstream>
#include <string>
#include <string_view>
#include <vector>
#include <set>
#include "bridge_api.h"
#include "supply_motorization_pe_witnesses.hpp"
#ifdef IRON_SUPPLY_MOTORIZATION_TEST
extern void* SupplyMotorizationFunction(std::uintptr_t);
#endif
namespace iron::supply_motorization {
using A=std::uintptr_t;
A registered_image{};
template<class T> bool read(A p,T& v){SIZE_T n{};return p&&ReadProcessMemory(GetCurrentProcess(),reinterpret_cast<void*>(p),&v,sizeof(v),&n)&&n==sizeof(v);}
template<class T>T fn(A image,A rva){
#ifdef IRON_SUPPLY_MOTORIZATION_TEST
(void)image;return reinterpret_cast<T>(SupplyMotorizationFunction(rva));
#else
return reinterpret_cast<T>(image+rva);
#endif
}
std::string error(const char* s){return std::string("{\"ok\":false,\"posted\":false,\"effect_verified\":false,\"error\":\"")+s+"\"}";}
std::vector<std::string_view> words(std::string_view s){std::vector<std::string_view> out;while(!s.empty()){auto i=s.find_first_not_of(" \r\n\t");if(i==s.npos)break;s.remove_prefix(i);i=s.find_first_of(" \r\n\t");out.push_back(s.substr(0,i));if(i==s.npos)break;s.remove_prefix(i);}return out;}
bool number(std::string_view s,unsigned& v){auto r=std::from_chars(s.data(),s.data()+s.size(),v);return !s.empty()&&r.ec==std::errc{}&&r.ptr==s.data()+s.size();}
bool array(A p,A& data,int& count,int max){int cap{};return read(p,data)&&read(p+8,cap)&&read(p+12,count)&&count>=0&&count<=max&&cap>=count&&cap<=max&&(count==0||data);}
bool typed(A image,A p,A vt){A v{};return read(p,v)&&v==image+vt;}
struct Node{unsigned first{},kind{},present{},level{},opaque{},effective_present{},effective_level{};A pointer{};};
struct Snapshot{A state{},idler{},owner{},context{};int country{},supply_index{};unsigned date{};std::array<unsigned char,16> ref{};std::vector<Node> nodes;};
bool own_actor(A image,std::string_view tag,unsigned date,Snapshot& s){
 if(tag.size()!=3||tag.find_first_not_of("ABCDEFGHIJKLMNOPQRSTUVWXYZ")!=tag.npos)return false;
 struct NativeString{char text[16]{};std::uint64_t size{},capacity{15};}name;memcpy(name.text,tag.data(),3);name.size=3;
 using Parse=void*(__fastcall*)(void*,const NativeString*);using Lookup=void*(__fastcall*)(const void*);using Index=int(__fastcall*)(const void*);
 if(fn<Parse>(image,0x1168ae0)(s.ref.data(),&name)!=s.ref.data())return false;memcpy(&s.country,s.ref.data(),4);s.supply_index=fn<Index>(image,0xc08790)(s.ref.data());
 A countries{};int country_count{},played{},actual{};unsigned char pause{};
 if(s.country<=0||s.supply_index<=0||!read(image+0x33dd6b0,s.state)||!read(s.state+0x468,s.date)||s.date!=date||!read(s.state+0x520,played)||played!=s.country||!array(s.state+0x310,countries,country_count,10000)||s.country>=country_count||!read(countries+s.country*8,s.owner)||!typed(image,s.owner,0x2864730)||!read(s.owner+8,actual)||actual!=s.country||fn<Lookup>(image,0xc07690)(s.ref.data())!=reinterpret_cast<void*>(s.owner)||!read(image+0x33ddb10,s.idler)||!typed(image,s.idler,0x29e58d8)||!read(s.idler+0x6c1,pause)||pause!=1)return false;
 return true;
}
bool own_context(A image,std::string_view tag,unsigned date,Snapshot& s){
 if(!own_actor(image,tag,date,s))return false;
 A system{},contexts{},backref{};
 int context_count{};
 if(!read(s.state+0x3d8,system)||!typed(image,system,0x29f02b8)||!array(system+0x108,contexts,context_count,10000)||s.supply_index>=context_count||!read(contexts+s.supply_index*8,s.context)||!typed(image,s.context,0x2a1ec78)||!read(s.context+0x78,backref)||backref!=s.owner)return false;
 return true;
}
bool snapshot(A image,std::string_view tag,unsigned date,Snapshot& s,bool allies=false){
 if(!own_context(image,tag,date,s))return false;
 using Index=int(__fastcall*)(const void*);
 A topology{},node_data{},flags{},provinces{};
 int node_count{},province_count{},played{};
 unsigned char flag{},pause{};
 if(!read(s.context+0x80,topology)||!array(topology+0xb8,node_data,node_count,65536)||!read(topology+0xd0,flags)||!read(flags+s.supply_index,flag)||flag!=1||!array(s.state+0x2b0,provinces,province_count,100000))return false;
 if(allies){
  using View=const int*(__fastcall*)();
  const auto* viewer=fn<View>(image,0x16d8d70)();
  int ui_actor{};
  if(!read(reinterpret_cast<A>(viewer),ui_actor)||ui_actor!=s.country)return false;
 }
 std::set<unsigned> ids;
 std::set<std::uint64_t> keys;
 A hub_data{};int hub_count{};
 if(!array(topology+0x2c0,hub_data,hub_count,100000))return false;
 for(int i=0;i<hub_count;++i){unsigned id{};int index{};if(!read(hub_data+i*8,id)||!read(hub_data+i*8+4,index)||index<0||index>=node_count||!id||id>=static_cast<unsigned>(province_count))return false;
  Node n;n.pointer=node_data+static_cast<A>(index)*0xe8;unsigned char capital{};if(!read(n.pointer+4,n.first)||!read(n.pointer+8,n.kind)||!read(n.pointer+0xc,capital))return false;
  // v2 keeps the old capital-only subset. The ordinary map registry
  // has exact hubs and ports; it is not the alternate naval overlay.
  if(n.first!=id||(!allies&&capital!=1)||(allies&&n.kind!=2&&n.kind!=3))continue;
  A province{};unsigned actual_id{};if(!read(provinces+id*8,province)||!typed(image,province,0x29ee358)||!read(province+0xa4,actual_id)||actual_id!=id)return false;
  if(fn<Index>(image,0xc08790)(reinterpret_cast<void*>(province+0x188))!=s.supply_index)continue;
  if((!allies&&!ids.insert(id).second)||!keys.insert((static_cast<std::uint64_t>(n.kind)<<32)|n.first).second)return false;
  std::array<unsigned,2> key{n.first,n.kind};using Settings=void*(__fastcall*)(void*,const void*);using Setting=void*(__fastcall*)(void*,const void*,void*);
  A settings=reinterpret_cast<A>(fn<Settings>(image,0x12b6b70)(reinterpret_cast<void*>(s.context),key.data()));unsigned char zero{},value{},opaque{};
  A setting_data{};int setting_count{};if(!read(settings,opaque)||!array(settings+8,setting_data,setting_count,10000))return false;
  auto value_ptr=reinterpret_cast<A>(fn<Setting>(image,0x1134e80)(reinterpret_cast<void*>(settings+8),s.ref.data(),&zero));
  if(!read(value_ptr,value)||value>2||(allies&&opaque>1))return false;n.opaque=opaque;n.present=value_ptr!=reinterpret_cast<A>(&zero);n.level=value;
  A effective{};int effective_count{};if(!array(n.pointer+0x60,effective,effective_count,10000))return false;
  for(int j=0;j<effective_count;++j){int ci{};unsigned char level{};if(!read(effective+j*8,ci))return false;if(ci!=s.supply_index)continue;if(n.effective_present||!read(effective+j*8+4,level)||level>2)return false;n.effective_present=1;n.effective_level=level;}
  s.nodes.push_back(n);
 }
 unsigned after{};return read(s.state+0x468,after)&&after==date&&read(s.idler+0x6c1,pause)&&pause==1&&read(s.state+0x520,played)&&played==s.country;
}
void json(std::ostringstream& out,const Node& n){out<<"{\"node_key\":["<<n.first<<','<<n.kind<<"],\"override_present\":"<<n.present<<",\"motorization\":"<<n.level<<",\"settings_field0_raw\":"<<n.opaque<<",\"effective_present\":"<<n.effective_present<<",\"effective_motorization\":"<<n.effective_level<<'}';}
const char* submit(A image,const Snapshot& s,const Node& n,std::uint16_t first_arg,
                   std::uint16_t motor_arg,bool post,bool& can,bool& accepted){
 using Alloc=void*(__fastcall*)(std::size_t);using Queue=void*(__fastcall*)(void*);using Ctor=void*(__fastcall*)(void*,const void*,const void*,std::uint16_t,std::uint16_t);using Can=bool(__fastcall*)(void*,void*);using Destroy=void*(__fastcall*)(void*,unsigned);using Post=bool(__fastcall*)(void*,void*,unsigned char);
 auto queue=fn<Queue>(image,0xb8e400)(reinterpret_cast<void*>(s.idler));if(!queue)return "normal queue unavailable";auto command=fn<Alloc>(image,0x25a01dc)(0x38);if(!command)return "allocation failed";
 std::array<unsigned,2> key{n.first,n.kind};auto result=fn<Ctor>(image,0x11d24d0)(command,s.ref.data(),key.data(),first_arg,motor_arg);A c=reinterpret_cast<A>(command),vt{};unsigned country{},key0{},key1{};std::uint16_t first{},motor{};
 bool verified=result==command&&read(c,vt)&&vt==image+0x2a13a58&&read(c+0x28,country)&&country==static_cast<unsigned>(s.country)&&read(c+0x2c,first)&&first==first_arg&&read(c+0x2e,motor)&&motor==motor_arg&&read(c+0x30,key0)&&key0==n.first&&read(c+0x34,key1)&&key1==n.kind;
 if(!verified){fn<Destroy>(image,0xe220f0)(command,1);return "constructed command mismatch";}
 unsigned after_date{};int after_played{};unsigned char after_paused{};
 if(!read(s.state+0x468,after_date)||after_date!=s.date||!read(s.state+0x520,after_played)||after_played!=s.country||!read(s.idler+0x6c1,after_paused)||after_paused!=1){fn<Destroy>(image,0xe220f0)(command,1);return "date played pause changed before normal queue";}
 can=fn<Can>(image,0x11f4920)(command,nullptr);
 if(post&&can)accepted=fn<Post>(image,0x22c4250)(queue,command,0);else fn<Destroy>(image,0xe220f0)(command,1);
 return nullptr;
}

std::string operation(A image,std::string_view payload){
 auto a=words(payload);if(a.size()==1&&a[0]=="status")return "{\"ok\":true,\"operation\":\"native_supply_motorization_v2\",\"experimental\":false,\"ready\":true,\"abi_ready\":true,\"live_validated\":true,\"live_validated_scope\":\"normal_own_controlled_active_hub_setting_restore_exp_v1\",\"validation_basis\":\"runs/full_api_20261112/priority5_20261113/supply_motorization_live/setting_acceptance.json\",\"normal_command_queue\":true,\"supply_motorization_set\":true,\"actual_supply_effect_validated\":false,\"scope\":\"played_own_controlled_active_hubs_only\"}";
 const bool list=a.size()==2&&a[0]=="list",build=a.size()==11&&a[0]=="build",post=a.size()==11&&a[0]=="normalPost";unsigned date{};A state_ptr{};if(list&&(!read(image+0x33dd6b0,state_ptr)||!read(state_ptr+0x468,date)))return error("date unavailable");
 if((!list&&!build&&!post)||(!list&&!number(a[2],date))||!date)return error("expected list TAG or build/normalPost TAG date key0 key1 present level opaque effective_present effective_level target");
 if(!supply_motorization_evidence::pins(image))return error("PE witnesses mismatch");Snapshot s;if(!snapshot(image,a[1],date,s))return error("paused played own hub snapshot validation failed");
 std::ostringstream out;if(list){out<<"{\"ok\":true,\"operation\":\"native_supply_motorization_v2\",\"played\":true,\"country\":\""<<a[1]<<"\",\"date_raw\":"<<date<<",\"paused\":true,\"played_ref\":"<<s.country<<",\"scope\":\"played_own_controlled_active_hubs_only\",\"nodes\":[";for(std::size_t i=0;i<s.nodes.size();++i){if(i)out<<',';json(out,s.nodes[i]);}out<<"],\"cost\":null,\"vehicles_in_use\":null,\"actual_supply_effect\":null}";return out.str();}
 std::array<unsigned,8> v{};for(std::size_t i=0;i<v.size();++i)if(!number(a[i+3],v[i]))return error("invalid integer");if(v[2]>1||v[3]>2||v[4]>255||v[5]>1||v[6]>2||v[7]>2)return error("invalid settings");

 const Node* selected{};for(auto& n:s.nodes)if(n.first==v[0]&&n.kind==v[1])selected=&n;if(!selected)return error("not an active own controlled hub");
 const auto& n=*selected;if(n.present!=v[2]||n.level!=v[3]||n.opaque!=v[4]||n.effective_present!=v[5]||n.effective_level!=v[6])return error("hub settings changed");
 bool can=false,accepted=false;
 if(const auto why=submit(image,s,n,0,static_cast<std::uint16_t>(0x100|v[7]),post,can,accepted))return error(why);
 out<<"{\"ok\":"<<(can&&(!post||accepted)?"true":"false")<<",\"constructed_verified\":true,\"can_execute\":"<<(can?"true":"false")<<",\"posted\":"<<(post&&can?"true":"false")<<",\"queue_accepted\":"<<(accepted?"true":"false")<<",\"country\":\""<<a[1]<<"\",\"date_raw\":"<<date<<",\"target\":"<<v[7]<<",\"before\":";json(out,n);out<<",\"actual_setting_changed\":null,\"actual_supply_effect\":null,\"cost\":null,\"vehicles_in_use\":null,\"experimental\":false,\"ready\":true}";return out.str();
}
#ifdef IRON_SUPPLY_ALLIES
constexpr char operation_name[]="native_supply_allies_v1";
bool allies_pins(A image) {
 using iron::sidecar::pin;
 return pin(image,0x16d8d70,"4883ec38488b0d8d4dd0014885c97426488b01ff90d0")
   &&pin(image,0x1999e67,"e804efd3ff8b088b133bca742085c90f84ec02000085")
   &&pin(image,0x1999ee4,"bad8020000b8c00200004138be381c00000f44d0c745")
   &&pin(image,0x1999fbd,"f6db66451bc9664181c101010fb74d6766894c24204c")
   &&pin(image,0x11e949f,"41807d2d000f8453040000410fb6452c41880741807d");
}
void ally_node(std::ostringstream& out,const Node& node) {
 out<<"{\"node_key\":["<<node.first<<','<<node.kind<<"],\"disabled_for_allies\":"<<(node.opaque?"true":"false")<<'}';
}
std::string operation_allies(A image,std::string_view payload){
 auto a=words(payload);
 if(a.size()==1&&a[0]=="status")return "{\"ok\":true,\"operation\":\"native_supply_allies_v1\",\"experimental\":false,\"ready\":true,\"abi_ready\":true,\"live_validated\":true,\"normal_command_queue\":true,\"supply_allies_set\":true,\"scope\":\"played_own_currently_controlled_hubs_and_ports\"}";
 const bool list=a.size()==2&&a[0]=="list",build=a.size()==7&&a[0]=="build",post=a.size()==7&&a[0]=="normalPost";
 unsigned date{};
 A state_ptr{};
 if(list&&(!read(image+0x33dd6b0,state_ptr)||!read(state_ptr+0x468,date)))return error("date unavailable");
 if((!list&&!build&&!post)||(!list&&!number(a[2],date))||!date)return error("expected list TAG or build/normalPost TAG date province kind expected_disabled target_disabled");
 if(!supply_motorization_evidence::pins(image)||!allies_pins(image))return error("allied supply PE witnesses mismatch");
 Snapshot s;
 if(!snapshot(image,a[1],date,s,true))return error("requires the paused played controller, native supply viewer and exact owned nodes");
 std::ostringstream out;
 if(list){
  out<<"{\"ok\":true,\"operation\":\""<<operation_name<<"\",\"country\":\""<<a[1]
     <<"\",\"date_raw\":"<<date<<",\"paused\":true,\"played\":true,\"scope\":\"played_own_currently_controlled_hubs_and_ports\",\"nodes\":[";
  for(std::size_t i=0;i<s.nodes.size();++i){if(i)out<<',';ally_node(out,s.nodes[i]);}
  out<<"]}";
  return out.str();
 }
 unsigned province{},kind{},before{},target{};
 if(!number(a[3],province)||!number(a[4],kind)||!number(a[5],before)||!number(a[6],target)
      ||before>1||target>1||target==before)return error("invalid unchanged or untyped allied supply setting");
 const Node* found{};
 for(const auto& n:s.nodes)if(n.first==province&&n.kind==kind)found=&n;
 if(!found)return error("not a currently owned selectable supply hub or port");
 if(found->opaque!=before)return error("allied supply setting changed");
 bool can=false,accepted=false;
 if(const auto why=submit(image,s,*found,static_cast<std::uint16_t>(0x100|target),0,post,can,accepted))return error(why);
 out<<"{\"ok\":"<<(can&&(!post||accepted)?"true":"false")
    <<",\"operation\":\""<<operation_name<<"\",\"country\":\""<<a[1]<<"\",\"date_raw\":"<<date
    <<",\"constructed_verified\":true,\"can_execute\":"<<(can?"true":"false")<<",\"posted\":"<<(post&&can?"true":"false")
    <<",\"queue_accepted\":"<<(accepted?"true":"false")<<",\"target_disabled_for_allies\":"<<(target?"true":"false")
    <<",\"actual_setting_changed\":null,\"before\":";
 ally_node(out,*found);
 out<<'}';
 return out.str();
}
#elif defined(IRON_SUPPLY_TRANSPORT_PRIORITY)
#include "supply_transport_priority_impl.hpp"
#elif defined(IRON_COUNTRY_EQUIPMENT_PRIORITY)
#include "country_equipment_priority_impl.hpp"
#elif defined(IRON_LAND_EQUIPMENT_PRIORITY)
#include "land_equipment_priority_impl.hpp"
#else
constexpr char operation_name[]="native_supply_motorization_v2";
#endif
const char* __cdecl callback(A image,const char* payload){
 static thread_local std::string result;
#ifdef IRON_SUPPLY_ALLIES
 result=image==registered_image?operation_allies(image,payload):error("image mismatch");
#elif defined(IRON_SUPPLY_TRANSPORT_PRIORITY)
 result=image==registered_image?operation_transport(image,payload):error("image mismatch");
#elif defined(IRON_COUNTRY_EQUIPMENT_PRIORITY)
 result=image==registered_image?operation_equipment(image,payload):error("image mismatch");
#elif defined(IRON_LAND_EQUIPMENT_PRIORITY)
 result=image==registered_image?operation_land_equipment(image,payload):error("image mismatch");
#else
 result=image==registered_image?operation(image,payload):error("image mismatch");
#endif
 return result.c_str();
}
DWORD WINAPI initialize(void*){
 registered_image=reinterpret_cast<A>(GetModuleHandleW(nullptr));
 auto b=GetModuleHandleW(L"iron_bridge.dll");
 auto add=b?reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(b,"IronRegisterOperation")):nullptr;
 if(!add)return 11;
 wchar_t p[32768]{};
 if(!GetModuleFileNameW(nullptr,p,32768)||sidecar::hash_file(p)!="bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037")return 12;
 if(!supply_motorization_evidence::pins(registered_image))return 13;
#ifdef IRON_SUPPLY_ALLIES
 if(!allies_pins(registered_image))return 13;
#elif defined(IRON_SUPPLY_TRANSPORT_PRIORITY)
 if(!transport_pins(registered_image))return 13;
#elif defined(IRON_COUNTRY_EQUIPMENT_PRIORITY)
 if(!equipment_priority_pins(registered_image))return 13;
#elif defined(IRON_LAND_EQUIPMENT_PRIORITY)
 if(!land_priority_pins(registered_image))return 13;
#endif
 return add(operation_name,callback);
}
}
#ifndef IRON_SUPPLY_MOTORIZATION_TEST
BOOL WINAPI DllMain(HINSTANCE h,DWORD reason,LPVOID){if(reason==DLL_PROCESS_ATTACH){DisableThreadLibraryCalls(h);auto t=CreateThread(nullptr,0,iron::supply_motorization::initialize,nullptr,0,nullptr);if(!t)return FALSE;CloseHandle(t);}return TRUE;}
#endif

