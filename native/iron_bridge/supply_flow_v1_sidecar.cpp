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
bool hub_pins(std::uintptr_t image){
 return iron::sidecar::pin(image,0x157d530,"48895c24185556574883ec40498be88bda8bf985d20f")
     && iron::sidecar::pin(image,0x16d6283,"488b5e38482b5e40486380a801000085c0780e4c69f0")
     && iron::sidecar::pin(image,0x12a57b0,"48895c241048896c2418488974242048894c2408574154")
     && iron::sidecar::pin(image,0x129ed20,"48895c24085556574154415541564157488d6c24d94881")
     && iron::sidecar::pin(image,0x12bc140,"48896c241848897c242041564883ec204863690c33ff")
     && iron::sidecar::pin(image,0x16d8c1d,"4883bdf013000000742d488d8df0130000e80d35beff");
}

bool availability_pins(std::uintptr_t image){
 return iron::sidecar::pin(image,0x16d8d70,"4883ec38488b0d8d4dd0014885c97426488b01ff90d0")
     && iron::sidecar::pin(image,0x12b6830,"48895c2410574883ec30488bc2488bda48c1e820488b")
     && iron::sidecar::pin(image,0x157e5b0,"48895c240848896c2410488974241857415641574883")
     && iron::sidecar::pin(image,0x12b6b70,"40534883ec20488d9988010000488bcbe8ab59feff48")
     && iron::sidecar::pin(image,0x157d8f0,"4c894c242048894c240857415441574883ec60498bf8")
     && iron::sidecar::pin(image,0xc085f0,"4889742410574883ec30803d1070a80200488bf14863")
     && iron::sidecar::pin(image,0x16d5091,"488b4df8482b0133c94885c0480f4fc8488b9d900000");
}

bool frozen(std::uintptr_t image,std::uintptr_t state,unsigned date,int actor){
 std::uintptr_t idler{},active{};unsigned now{};int played{};unsigned char paused{};
 return read(image+0x33dd6b0,active)&&active==state&&read(image+0x33ddb10,idler)&&idler
     &&read(idler+0x6c1,paused)&&paused==1&&read(state+0x468,now)&&now==date
     &&read(state+0x520,played)&&played==actor;
}

// The normal hub tooltip builds a short-lived vector with an inline engine
// allocator. Its elements own subarrays; free both levels in tooltip order.
struct alignas(16) HubPath {
 using Construct=void*(__fastcall*)(void*);
 using Clear=void(__fastcall*)(void*);
 using Free=void(__fastcall*)(void*,void*);
 void* rows{};
 int capacity{},count{};
 void* allocator{};
 alignas(8) std::array<unsigned char,0x910> local_allocator{};
 std::uintptr_t image{};
 explicit HubPath(std::uintptr_t base):image(base){engine<Construct>(image,0x12a57b0)(this);}
 ~HubPath(){
  if(!rows)return;
  engine<Clear>(image,0x12bc140)(this);
  const auto* vtable=*reinterpret_cast<const std::uintptr_t* const*>(allocator);
  reinterpret_cast<Free>(vtable[2])(allocator,rows);
 }
 HubPath(const HubPath&)=delete;
 HubPath& operator=(const HubPath&)=delete;
};
static_assert(offsetof(HubPath,local_allocator)==0x18&&offsetof(HubPath,image)==0x928);

struct HubEdge {
 std::int64_t cap{};
 unsigned short from{},to{};
 unsigned char port{},rail{},river{};
};

std::string hub_result(std::uintptr_t image,std::string_view tag,unsigned date,unsigned id,
                       const void* ref,std::uintptr_t state,int actor,std::uintptr_t topology,
                       std::uintptr_t nodes,int count){
 if(!hub_pins(image)||!frozen(image,state,date,actor))return error("hub read requires pinned witnesses and paused played country");
 using Find=int(__fastcall*)(int,unsigned,const void*);
 const auto index=engine<Find>(image,0x157d530)(0,id,ref);
 std::ostringstream out;
 out<<"{\"ok\":true,\"schema\":\"iron.native-own-supply-hub.v1\",\"country\":\""<<tag
    <<"\",\"date_raw\":"<<date<<",\"province_id\":"<<id
    <<",\"source\":\"normal_supply_hub_tooltip_0x16d6050\",\"hub\":";
 if(index==-1){
  if(!frozen(image,state,date,actor))return error("game changed during hub read");
  out<<"null}";return out.str();
 }
 if(index<0||index>=count)return error("hub is not in the played supply topology");
 const auto node=nodes+static_cast<std::uintptr_t>(index)*0xe8;
 const auto kind_name=[](unsigned kind){return kind==2?"rail_hub":kind==3?"naval_base":nullptr;};
 unsigned node_id{},kind{};unsigned char capital{};int capital_index{};
 std::int64_t cap{},connected_raw{},capital_cap{};
 if(!read(node+4,node_id)||node_id!=id||!read(node+8,kind)||!kind_name(kind)
        ||!read(node+0xc,capital)||capital>1||!read(node+0x38,cap)||!read(node+0x98,connected_raw)
        ||!read(topology+0x1a8,capital_index)||capital_index<0||capital_index>=count
        ||(capital!=0)!=(index==capital_index))return error("hub identity or capital unavailable");
 const auto capital_node=nodes+static_cast<std::uintptr_t>(capital_index)*0xe8;
 unsigned capital_id{};unsigned char capital_flag{};
 if(!read(capital_node+4,capital_id)||!capital_id||!read(capital_node+0xc,capital_flag)||capital_flag!=1
        ||!read(capital_node+0x38,capital_cap)||capital_cap<0)return error("native capital supply data unavailable");
 const bool connected=capital||connected_raw>0;
 out<<"{\"kind\":\""<<kind_name(kind)<<"\",\"connection\":\""
    <<(capital?"capital":connected?"connected":"disconnected")<<"\",\"capital_province_id\":"<<capital_id
    <<",\"capital_capacity_raw\":"<<capital_cap<<",\"connection_supply_raw\":";
 if(connected)out<<(cap>0?cap:0);else out<<"null";
 out<<",\"bottlenecks\":";
 if(!connected)out<<"null";
 else{
  out<<'[';
  if(!capital&&cap!=capital_cap){
   using Build=void(__fastcall*)(void*,unsigned,HubPath*);
   HubPath route(image);
   engine<Build>(image,0x129ed20)(reinterpret_cast<void*>(topology),id,&route);
   if(route.count<0||route.count>100||route.count>route.capacity||!route.rows)
      return error("normal hub route unavailable");
   std::array<HubEdge,100> edges{};
   auto minimum=capital_cap;
   for(int i=0;i<route.count;++i){
    auto row=reinterpret_cast<std::uintptr_t>(route.rows)+static_cast<std::uintptr_t>(i)*0x90;
    auto& edge=edges[i];
    if(!read(row+0x70,edge.cap)||!read(row+0x80,edge.from)||!read(row+0x82,edge.to)
        ||!read(row+0x87,edge.port)||!read(row+0x88,edge.rail)||!read(row+0x89,edge.river))
      return error("hub route edge unavailable");
    if(edge.cap<minimum)minimum=edge.cap;
   }
   bool first=true;
   for(int i=0;i<route.count;++i){
    const auto& edge=edges[i];
    if(edge.cap!=minimum)continue;
    const auto emit=[&](const char* name){
     if(!first)out<<',';
     first=false;
     out<<"{\"kind\":\""<<name<<"\",\"from_province_id\":"<<edge.from
        <<",\"to_province_id\":"<<edge.to<<",\"capacity_raw\":"<<edge.cap<<'}';
    };
    if(edge.rail)emit("railway");
    if(edge.river)emit("river");
    if(edge.port)emit("naval");
   }
  }
  out<<']';
 }
 if(!frozen(image,state,date,actor))return error("game changed during hub read");
 out<<"}}";return out.str();
}

std::string availability_result(std::uintptr_t image,std::string_view tag,unsigned date,unsigned id,
                                std::uintptr_t state,int actor,int supply_index,std::uintptr_t province,
                                std::uintptr_t system,std::uintptr_t contexts,int context_count,
                                std::uintptr_t topology,std::uintptr_t nodes,int node_count,
                                std::uintptr_t info,std::uintptr_t sources,int source_count){
 if(!availability_pins(image)||!frozen(image,state,date,actor))
     return error("supply availability requires pinned witnesses and paused played country");
 using View=const int*(__fastcall*)();
 using Equal=bool(__fastcall*)(const int*,int);
 using LocalNode=int(__fastcall*)(const void*,std::uint64_t);
 using StateLocal=std::int64_t*(__fastcall*)(std::int64_t*,int,const void*);
 using Disabled=const unsigned char*(__fastcall*)(const void*,const std::uint64_t*);
 using Allied=std::int64_t*(__fastcall*)(std::int64_t*,unsigned,const int*,int*);
 using Contribution=std::int64_t*(__fastcall*)(const void*,std::int64_t*,const void*,std::int64_t);
 const auto* viewer=engine<View>(image,0x16d8d70)();
 int view_id{},viewer_count{},list_count{},list_capacity{},alias_count{},state_id{};
 std::uintptr_t all_lists{},eligible{},province_state{};
 std::int64_t threshold{},deducted{},local{},province_node{};
 if(!read(reinterpret_cast<std::uintptr_t>(viewer),view_id)||view_id!=actor
        ||!read(state+0x34c,alias_count)||actor>=alias_count||alias_count>10000
        ||!read(system+0x40,all_lists)||!all_lists||!read(system+0x4c,viewer_count)
        ||viewer_count>10000||supply_index>=viewer_count
        ||!read(province+0xc8,province_state)||!province_state||!read(province_state+0x58,state_id)
        ||!read(image+0x33e0190,threshold)||!read(info,deducted))
     return error("normal supply viewpoint or province inputs unavailable");
 const auto list=all_lists+static_cast<std::uintptr_t>(supply_index)*0x78;
 if(!read(list+0x58,eligible)||!read(list+0x60,list_capacity)||!read(list+0x64,list_count)
        ||list_count<0||list_count>list_capacity||list_capacity>10000||(list_count&&!eligible))
     return error("normal supply source eligibility unavailable");
 const auto own_node=engine<LocalNode>(image,0x12b6830)(reinterpret_cast<void*>(topology),id);
 if(own_node!=-1&&(own_node<0||own_node>=node_count
        ||!read(nodes+static_cast<std::uintptr_t>(own_node)*0xe8+0x40,province_node)))
     return error("normal local province supply node unavailable");
 if(engine<StateLocal>(image,0x157e5b0)(&local,state_id,reinterpret_cast<void*>(topology))!=&local)
     return error("normal state supply getter did not return its output");

 // Match the vanilla viewer list and disabled allied sources before accessing
 // contributions; report the eligible aggregate, not additional foreign data.
 const auto equal=engine<Equal>(image,0xc085f0);
 const auto disabled=engine<Disabled>(image,0x12b6b70);
 const auto allied=engine<Allied>(image,0x157d8f0);
 const auto contribution=engine<Contribution>(image,0x19d8eb0);
 auto total=std::int64_t{};
 for(int i=0;i<source_count;++i){
  const auto item=sources+static_cast<std::uintptr_t>(i)*16;
  unsigned short source_index{},node_index{};
  std::uintptr_t ctx{},owner{},vt{};
  int owner_id{};
  if(!read(item+2,source_index)||source_index>=context_count
        ||!read(contexts+static_cast<std::uintptr_t>(source_index)*8,ctx)||!ctx
        ||!read(ctx,vt)||vt!=image+0x2a1ec78||!read(ctx+0x78,owner)||!owner
        ||!read(owner,vt)||vt!=image+0x2864730||!read(owner+8,owner_id)||owner_id<0||owner_id>=alias_count)
     return error("normal supply source identity unavailable");
  bool allowed=false;
  for(int j=0;j<list_count;++j){
   const auto p=eligible+static_cast<std::uintptr_t>(j)*4;
   int eligible_id{};
   if(!read(p,eligible_id)||eligible_id<0||eligible_id>=alias_count)
       return error("normal supply source eligibility malformed");
   if(eligible_id==owner_id||(eligible_id&&owner_id&&equal(reinterpret_cast<const int*>(p),owner_id))){
    allowed=true;break;
   }
  }
  if(!allowed)continue;
  std::uintptr_t own_topology{},own_rows{};int count{};
  if(!read(item,node_index)||!read(ctx+0x80,own_topology)||!own_topology
        ||!read(own_topology+0xb8,own_rows)||!own_rows||!read(own_topology+0xc4,count)
        ||node_index>=count||count>65536)
      return error("normal eligible supply node unavailable");
  const auto node=own_rows+static_cast<std::uintptr_t>(node_index)*0xe8;
  std::uint64_t key{};std::int64_t cap{},raw{},value{};unsigned char closed{};
  if(!read(node+4,key)||!read(node+0x38,cap)||!read(item+8,raw)
        ||!read(reinterpret_cast<std::uintptr_t>(disabled(reinterpret_cast<void*>(ctx),&key)),closed))
      return error("normal supply visibility or allocation unavailable");
  if(closed&&source_index!=supply_index)continue;
  if(cap<=0){
   int ally{};
   if(allied(&value,static_cast<unsigned>(key),viewer,&ally)!=&value)
       return error("normal allied supply getter did not return its output");
   if(value<=0)continue;
  }
  if(contribution(reinterpret_cast<void*>(node),&value,reinterpret_cast<void*>(system),raw)!=&value)
      return error("normal contribution getter did not return its output");
  if(value>threshold)total+=value;
 }
 if(!frozen(image,state,date,actor))return error("game changed during supply availability read");
 const auto net=total>deducted?total-deducted:0;
 std::ostringstream out;
 out<<"{\"ok\":true,\"schema\":\"iron.native-own-supply-availability.v1\",\"country\":\""
    <<tag<<"\",\"date_raw\":"<<date<<",\"province_id\":"<<id
    <<",\"source\":\"normal_supply_province_tooltip_0x16d4a60\",\"state_local_raw\":"<<local
    <<",\"province_local_node_raw\":"<<province_node<<",\"eligible_hub_flow_raw\":"<<total
    <<",\"hub_flow_deduction_raw\":"<<deducted<<",\"remaining_raw\":"<<local+province_node+net<<'}';
 return out.str();
}

enum class ReadMode { flow, hub, availability };
std::string operation(std::uintptr_t image,std::string_view payload,ReadMode mode=ReadMode::flow){
 const char* verb=mode==ReadMode::hub?"hub":mode==ReadMode::availability?"remaining":"province";
 auto a=words(payload);
 if(a.size()!=4||a[0]!=verb||a[1].size()!=3)
    return error(mode==ReadMode::hub?"expected hub TAG date_raw province_id":
       mode==ReadMode::availability?"expected remaining TAG date_raw province_id":"expected province TAG date_raw province_id");
 for(char c:a[1])if(c<'A'||c>'Z')return error("invalid country TAG");
 unsigned date{},id{};if(!number(a[2],date)||!number(a[3],id)||!id)return error("invalid date or province ID");if(!pins(image))return error("supply flow PE witnesses mismatch");
 struct NativeString{char text[16]{};std::uint64_t size{},capacity{15};}tag;memcpy(tag.text,a[1].data(),3);tag.size=3;alignas(8)std::array<unsigned char,16> ref{};
 using Parse=void*(__fastcall*)(void*,const NativeString*);using Lookup=void*(__fastcall*)(const void*);using Index=int(__fastcall*)(const void*);
 if(engine<Parse>(image,0x1168ae0)(ref.data(),&tag)!=ref.data())return error("country parse failed");int index{};memcpy(&index,ref.data(),4);const auto supply_index=engine<Index>(image,0xc08790)(ref.data());
 std::uintptr_t state{},table{},country{},vt{},provinces{},province{},system{},contexts{},context{},owner{},topology{},node_data{},info_data{},sources{};int played{},total{},actual{},context_count{},node_count{},info_count{},source_count{},source_capacity{},province_count{};unsigned current{},pid{};
 if(index<=0||supply_index<=0||!read(image+0x33dd6b0,state)||!state||!read(state+0x468,current)||current!=date||!read(state+0x520,played)||played!=index||!read(state+0x310,table)||!read(state+0x31c,total)||total<1||total>10000||index>=total||!read(table+static_cast<std::uintptr_t>(index)*8,country)||!country||!read(country,vt)||vt!=image+0x2864730||!read(country+8,actual)||actual!=index||engine<Lookup>(image,0xc07690)(ref.data())!=reinterpret_cast<void*>(country))return error("country/date/played identity mismatch");
 if(!read(state+0x2b0,provinces)||!read(state+0x2bc,province_count)||province_count<1||province_count>100000||id>=static_cast<unsigned>(province_count)||!read(provinces+static_cast<std::uintptr_t>(id)*8,province)||!province||!read(province,vt)||vt!=image+0x29ee358||!read(province+0xa4,pid)||pid!=id||engine<Index>(image,0xc08790)(reinterpret_cast<void*>(province+0x188))!=supply_index)return error("province is not currently controlled by the played country");
 if(!read(state+0x3d8,system)||!system||!read(system,vt)||vt!=image+0x29f02b8||!read(system+0x108,contexts)||!read(system+0x114,context_count)||context_count<1||context_count>10000||supply_index>=context_count||!read(contexts+static_cast<std::uintptr_t>(supply_index)*8,context)||!context||!read(context,vt)||vt!=image+0x2a1ec78||!read(context+0x78,owner)||owner!=country||!read(context+0x80,topology)||!topology||!read(topology+0xb8,node_data)||!read(topology+0xc4,node_count)||node_count<0||node_count>65536||(node_count&&!node_data))return error("own supply system or topology unavailable");
 if(mode==ReadMode::hub)return hub_result(image,a[1],date,id,ref.data(),state,index,topology,node_data,node_count);
 if(!read(system+0x138,info_data)||!read(system+0x144,info_count)||info_count<1||info_count>100000||id>=static_cast<unsigned>(info_count))return error("own supply system or topology unavailable");
 const auto info=info_data+static_cast<std::uintptr_t>(id)*0xd8;if(!read(info+0x30,sources)||!read(info+0x38,source_capacity)||!read(info+0x3c,source_count)||source_count<0||source_count>256||source_capacity<source_count||source_capacity>1024||(source_count&&!sources))return error("province supply sources malformed");
 if(mode==ReadMode::availability)
   return availability_result(image,a[1],date,id,state,index,supply_index,province,system,contexts,context_count,
                              topology,node_data,node_count,info,sources,source_count);
 std::ostringstream out;out<<"{\"ok\":true,\"schema\":\"iron.native-own-supply-flow.v1\",\"country\":\""<<a[1]<<"\",\"date_raw\":"<<date<<",\"province_id\":"<<id<<",\"source\":\"normal_supply_tooltip_0x16d4f3e\",\"scope\":\"own_controlled_province_own_country_sources_only\",\"metric_unit\":\"engine_fixed_point_raw\",\"sources\":[";bool first=true;
 using Contribution=std::int64_t*(__fastcall*)(void*,std::int64_t*,void*,std::int64_t);
 for(int i=0;i<source_count;++i){auto p=sources+static_cast<std::uintptr_t>(i)*16;unsigned short node_index{},country_index{};if(!read(p,node_index)||!read(p+2,country_index))return error("source identity unavailable");if(country_index!=supply_index)continue;if(node_index>=node_count)return error("own source node out of range");std::int64_t raw{},value{};auto node=node_data+static_cast<std::uintptr_t>(node_index)*0xe8;unsigned key1{},key2{};if(!read(p+8,raw)||!read(node+4,key1)||!read(node+8,key2))return error("own source data unavailable");if(engine<Contribution>(image,0x19d8eb0)(reinterpret_cast<void*>(node),&value,reinterpret_cast<void*>(system),raw)!=&value)return error("normal contribution getter returned unexpected output");if(!first)out<<',';first=false;out<<"{\"node_index\":"<<node_index<<",\"saved_node_key\":["<<key1<<','<<key2<<"],\"normal_tooltip_contribution_raw\":"<<value<<'}';}
 unsigned after{};if(!read(state+0x468,after)||after!=date)return error("game date changed during read");out<<"],\"route_capacity\":null,\"route_bottleneck\":null}";return out.str();
}
#if defined(IRON_SUPPLY_MODE) && IRON_SUPPLY_MODE==1
constexpr auto module_mode=ReadMode::hub;
constexpr char operation_name[]="native_supply_hub_v1";
#elif defined(IRON_SUPPLY_MODE) && IRON_SUPPLY_MODE==2
constexpr auto module_mode=ReadMode::availability;
constexpr char operation_name[]="native_supply_availability_v1";
#else
constexpr auto module_mode=ReadMode::flow;
constexpr char operation_name[]="native_supply_flow_v1";
#endif
const char* __cdecl callback(std::uintptr_t image,const char* payload){static thread_local std::string result;result=image==registered_image?operation(image,payload,module_mode):error("image base mismatch");return result.c_str();}
DWORD WINAPI initialize(void*){registered_image=reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr));auto b=GetModuleHandleW(L"iron_bridge.dll");auto add=b?reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(b,"IronRegisterOperation")):nullptr;if(!add)return 11;wchar_t p[32768]{};if(!GetModuleFileNameW(nullptr,p,32768)||iron::sidecar::hash_file(p)!="bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037")return 12;
 if(!pins(registered_image)||(module_mode==ReadMode::hub&&!hub_pins(registered_image))
        ||(module_mode==ReadMode::availability&&!availability_pins(registered_image)))return 13;
 return add(operation_name,callback);
}
}
#ifndef IRON_SUPPLY_FLOW_TEST_HOST
BOOL WINAPI DllMain(HINSTANCE module,DWORD reason,LPVOID){if(reason==DLL_PROCESS_ATTACH){DisableThreadLibraryCalls(module);auto t=CreateThread(nullptr,0,iron::supply_flow::initialize,nullptr,0,nullptr);if(!t)return FALSE;CloseHandle(t);}return TRUE;}
#endif
