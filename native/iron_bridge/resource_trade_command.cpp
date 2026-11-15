#ifdef IRON_RESOURCE_TRADE_HOST
#include <cstdint>
#include <cstddef>
extern bool IronResourceTradeRead(std::uintptr_t,void*,std::size_t);
extern void* IronResourceTradeFunction(std::uintptr_t);
#else
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#endif
#include "resource_trade_command.hpp"
#include <array>
#include <cstring>
#include <sstream>
#include <vector>
#include <limits>
namespace {
using A=std::uintptr_t;
#if IRON_RESOURCE_TRADE_VERSION >= 7
constexpr const char* resource_operation="native_resource_trade_v7";
#else
constexpr const char* resource_operation="native_resource_trade_v6";
#endif
template<class T>bool rd(A a,T& v){
#ifdef IRON_RESOURCE_TRADE_HOST
return IronResourceTradeRead(a,&v,sizeof(v));
#else
SIZE_T n{};return ReadProcessMemory(GetCurrentProcess(),reinterpret_cast<void*>(a),&v,sizeof(v),&n)&&n==sizeof(v);
#endif
}
template<class F>F fn(A b,A r){
#ifdef IRON_RESOURCE_TRADE_HOST
(void)b;return reinterpret_cast<F>(IronResourceTradeFunction(r));
#else
return reinterpret_cast<F>(b+r);
#endif
}
std::string err(const char*s){return std::string("{\"ok\":false,\"error\":\"")+s+"\"}";}
struct Tag {int value{},resolved{};};
struct Context {A country{},manager{};int index{},date{};};
bool context(A b,int own,Context& c){
 A gs{},table{};int count{},played{},check{};
 if(own<=0||!rd(b+0x33dd6b0,gs)||!gs||!rd(gs+0x520,played)||played!=own||
 !rd(gs+0x310,table)||!table||!rd(gs+0x31c,count)||own>=count||
 !rd(table+own*sizeof(A),c.country)||!c.country||!rd(c.country+8,check)||check!=own||
 !rd(c.country+0x11f8,c.manager)||!c.manager||!rd(gs+0x468,c.date))return false;
 A vt{};if(!rd(c.country,vt)||vt!=b+0x2864730)return false;
 c.index=own;return true;
}
struct Contract {A address{},resource{};int exporter{},resource_index{},request_raw{},cic_raw{};std::int64_t delivered_raw{};};
bool contracts(A b,const Context& c,std::vector<Contract>& rows){
 A data{};int n{};
 if(!rd(c.manager+0x740,data)||!rd(c.manager+0x74c,n)||n<0||n>100000||(!data&&n))return false;
 for(int i=0;i<n;++i){
  Contract row{};A route{};unsigned char enabled{};
  if(!rd(data+i*sizeof(A),row.address)||!row.address||!rd(row.address+0x80,route)||!route||
  !rd(route+0x20,row.exporter)||row.exporter<=0||!rd(row.address+0x90,row.resource)||!row.resource||
  !rd(row.resource+0xd8,row.resource_index)||!rd(row.resource+0x10,enabled)||!enabled||
  !rd(row.address+0x98,row.delivered_raw)||!rd(row.address+0xe0,row.request_raw)||!rd(row.address+0xe4,row.cic_raw))return false;
  // Confirm the engine's own incoming-contract lookup resolves this exact row.
  Tag tag{row.exporter,0};tag.resolved=fn<int(*)(const int*)>(b,0xc08790)(&tag.value);
  A found=reinterpret_cast<A>(fn<void*(*)(void*,const Tag*,void*)>(b,0xd10330)(reinterpret_cast<void*>(c.manager),&tag,reinterpret_cast<void*>(row.resource)));
  if(found!=row.address)return false;
  rows.push_back(row);
 }
 return true;
}
#if IRON_RESOURCE_TRADE_VERSION >= 2
std::string candidates(A b,const Context& c){
 A idler{},holder{},view{},vt{},owner{},window{},parent{},resource{},data{};int count{},resource_index{};
 if(!rd(b+0x33ddb10,idler)||!idler||!rd(idler,vt)||vt!=b+0x29e58d8||
 !rd(idler+0x6b8,holder)||!holder||!rd(holder+0x140,view)||!view||
 !rd(view,vt)||vt!=b+0x2a5b550||!rd(view+0x5f0,owner)||owner!=idler||
 !rd(view+0x22e0,window)||!window||!rd(window,vt)||vt!=b+0x2ad8cd8||
 !rd(window+0x1160,parent)||parent!=view||!rd(window+0x1158,owner)||owner!=idler)
 return err("normal country trade view holder binding unavailable");
 if(!rd(view+0x22d8,resource)||!resource)return err("normal trade view has no selected resource; no candidate list is instantiated");
 if(!rd(resource+0xd8,resource_index)||!rd(view+0x22a8,data)||!rd(view+0x22b4,count)||count<0||count>100000||(!data&&count))
 return err("normal trade candidate collection unreadable");
 unsigned char auto_import{};if(!rd(c.manager+0x7d1,auto_import))return err("auto import state unavailable");
 std::ostringstream o;o<<"{\"ok\":true,\"country_native_index\":"<<c.index<<",\"resource_native_index\":"<<resource_index
 <<",\"date_raw\":"<<c.date<<",\"source\":\"normal_country_trade_view_rows\",\"gate_freshness\":\"current_UI_cached_row_fields\",\"auto_import_blocks_manual\":"<<(auto_import?"true":"false")<<",\"candidates\":[";
 for(int i=0;i<count;++i){A row{},exporter{};int index{},available{},imported{};unsigned char route{},has_exports{};
  if(!rd(data+i*sizeof(A),row)||!row||!rd(row+0x5b0,exporter)||!exporter||!rd(exporter+8,index)||
  !rd(row+0x5c0,available)||!rd(row+0x5c4,imported)||!rd(row+0x5d0,route)||!rd(row+0x5d2,has_exports))return err("normal trade row unreadable");
  // The normal gate is read-only but consumes cached availability/route fields.
  bool gate=fn<bool(*)(void*)>(b,0x1d4c720)(reinterpret_cast<void*>(row));
  if(i)o<<',';
  o<<"{\"row_ordinal\":"<<i<<",\"exporter_native_index\":"<<index<<",\"row_5c0_raw\":"<<available<<",\"row_5c4_raw\":"<<imported<<",\"row_5d0_raw\":"<<int(route)<<",\"row_5d2_raw\":"<<int(has_exports)<<",\"normal_ui_gate_cached\":"<<(gate?"true":"false")<<"}";
 }
 o<<"],\"eligible_for_post\":false,\"posted\":false}";return o.str();
}
#endif

#if IRON_RESOURCE_TRADE_VERSION >= 6
// Reuse the ordinary resource-tab callback validated by resource_view_exp_v2.
struct ResourceTab { A tab{},resource{}; int index{}; };
struct ResourceView { A view{},selected{}; int selected_index{}; std::vector<ResourceTab> tabs; };
bool resource_view(A b,ResourceView& v){
 A idler{},holder{},owner{},vt{},data{};int count{},capacity{};unsigned char paused{};
 if(!rd(b+0x33ddb10,idler)||!idler||!rd(idler,vt)||vt!=b+0x29e58d8||!rd(idler+0x6c1,paused)||paused!=1||
 !rd(idler+0x6b8,holder)||!holder||!rd(holder+0x140,v.view)||!v.view||!rd(v.view,vt)||vt!=b+0x2a5b550||
 !rd(v.view+0x5f0,owner)||owner!=idler||!rd(v.view+0x2278,data)||!rd(v.view+0x2280,capacity)||!rd(v.view+0x2284,count)||
 count<1||count>128||capacity<count||capacity>1024||!rd(v.view+0x22d8,v.selected))return false;
 bool found=false;
 for(int i=0;i<count;++i){ResourceTab t;unsigned char tradable{};
  if(!rd(data+A(i)*8,t.tab)||!t.tab||!rd(t.tab,vt)||vt!=b+0x2ad9070||!rd(t.tab+0xb88,owner)||owner!=v.view||
  !rd(t.tab+0x20,t.resource)||!t.resource||!rd(t.resource,vt)||vt!=b+0x29ce150||!rd(t.resource+0xd8,t.index)||t.index<0||
  !rd(t.resource+0x10,tradable)||tradable!=1)return false;
  for(const auto& old:v.tabs)if(old.index==t.index)return false;
  if(t.resource==v.selected){found=true;v.selected_index=t.index;}v.tabs.push_back(t);
 }return found;
}
bool select_resource(A b,const ResourceView& before,int index){
 const ResourceTab* target=nullptr;for(const auto&t:before.tabs)if(t.index==index)target=&t;
 if(!target)return false;
 fn<void(*)(void*)>(b,0x1d4c960)(reinterpret_cast<void*>(target->tab));
 ResourceView after;if(!resource_view(b,after)||after.view!=before.view||after.selected!=target->resource||after.tabs.size()!=before.tabs.size())return false;
 for(std::size_t i=0;i<before.tabs.size();++i)if(before.tabs[i].tab!=after.tabs[i].tab||before.tabs[i].resource!=after.tabs[i].resource)return false;
 return true;
}
std::string restore_result(A b,const Context& c,const ResourceView& initial,std::string result){
 // Even rejected build requests restore presentation, without direct memory writes.
 bool restored=select_resource(b,initial,initial.selected_index);Context current;
 if(!context(b,c.index,current)||current.date!=c.date)restored=false;
 if(!restored)return R"({"ok":false,"error":"normal resource selection restoration needs reconciliation","post_outcome":"inspect_original_result","original_result":)"+result+"}";
 result.pop_back();result+=",\"presentation_resource_restored\":true,\"initial_selected_resource_native_index\":"+std::to_string(initial.selected_index)+"}";return result;
}
std::string all_candidates(A b,const Context& c){
 ResourceView initial;if(!resource_view(b,initial))return err("paused current-country normal resource tabs unavailable");
 std::ostringstream o;o<<"{\"ok\":true,\"operation\":\""<<resource_operation<<"\",\"country_native_index\":"<<c.index<<",\"date_raw\":"<<c.date<<",\"source\":\"normal_resource_tab_callback_and_rows\",\"resource_pools\":[";
 bool first=true;
 for(const auto&t:initial.tabs){
  if(!select_resource(b,initial,t.index))return restore_result(b,c,initial,err("normal resource selection failed"));
  auto pool=candidates(b,c);if(pool.find("\"ok\":true")!=0&&pool.find("{\"ok\":true")!=0)return restore_result(b,c,initial,pool);
  if(!first)o<<',';first=false;o<<pool;
 }
 o<<"],\"resource_indices\":[";for(std::size_t i=0;i<initial.tabs.size();++i){if(i)o<<',';o<<initial.tabs[i].index;}
 o<<"],\"posted\":false,\"gameplay_command_posted\":false}";return restore_result(b,c,initial,o.str());
}
#endif

#if IRON_RESOURCE_TRADE_VERSION >= 3
std::string trade_action(A b,const Context& c,std::istringstream& input,const std::string& op){
 int expected_date{},resource_index{},exporter_index{},quantity{},expected_e0{};std::string extra;
 if(!(input>>expected_date>>resource_index>>exporter_index>>quantity>>expected_e0)||input>>extra||resource_index<0||exporter_index<=0||quantity<0||quantity>922337203||expected_e0< -1)
 return err("expected date resource_index exporter_index quantity expected_contract_e0_raw (-1 means absent)");
#if IRON_RESOURCE_TRADE_VERSION == 4
 if(quantity<=0||expected_e0<0)return err("formal v4 supports existing manual positive-quantity adjustments only");
#endif
 if(c.date!=expected_date)return err("date changed; inspect again");
 A idler{},holder{},view{},vt{},owner{},window{},parent{},resource{},data{};int count{},actual_resource{};unsigned char paused{},automatic{};
 if(!rd(b+0x33ddb10,idler)||!idler||!rd(idler,vt)||vt!=b+0x29e58d8||!rd(idler+0x6c1,paused)||paused!=1||
 !rd(idler+0x6b8,holder)||!holder||!rd(holder+0x140,view)||!view||!rd(view,vt)||vt!=b+0x2a5b550||
 !rd(view+0x5f0,owner)||owner!=idler||!rd(view+0x22e0,window)||!window||!rd(window,vt)||vt!=b+0x2ad8cd8||
 !rd(window+0x1160,parent)||parent!=view||!rd(window+0x1158,owner)||owner!=idler)
 return err("paused normal country trade view binding unavailable");
 if(!rd(c.manager+0x7d1,automatic)||automatic)return err("automatic import blocks manual trade");
 if(!rd(view+0x22d8,resource)||!resource||!rd(resource+0xd8,actual_resource)||actual_resource!=resource_index||
 !rd(view+0x22a8,data)||!rd(view+0x22b4,count)||count<0||count>100000||(!data&&count))return err("normal trade resource selection or candidate collection changed");
 A selected_row{},exporter{};
 for(int i=0;i<count;++i){A row{},country{};int index{};
  if(!rd(data+i*sizeof(A),row)||!row||!rd(row+0x5b0,country)||!country||!rd(country+8,index))return err("normal candidate row unreadable");
  if(index==exporter_index){selected_row=row;exporter=country;break;}
 }
#if IRON_RESOURCE_TRADE_VERSION >= 6
 const bool cancellation=quantity==0;
#else
 const bool cancellation=false;
#endif
 if(!selected_row&&!cancellation)return err("exporter absent from normal country trade candidates");
 A row_window{},exporter_manager{};if(!cancellation&&(!rd(selected_row+0x10,row_window)||!row_window||!rd(exporter,vt)||vt!=b+0x2864730||
 !rd(exporter+0x11f8,exporter_manager)||!exporter_manager))return err("normal trade row is not initialized");
 Tag buyer{c.index,0},seller{exporter_index,0};buyer.resolved=fn<int(*)(const int*)>(b,0xc08790)(&buyer.value);seller.resolved=fn<int(*)(const int*)>(b,0xc08790)(&seller.value);
 A existing=reinterpret_cast<A>(fn<void*(*)(void*,const Tag*,void*)>(b,0xd10330)(reinterpret_cast<void*>(c.manager),&seller,reinterpret_cast<void*>(resource)));
 int existing_e0{},existing_cic{};
 if(existing){if(!rd(existing+0xe0,existing_e0)||!rd(existing+0xe4,existing_cic))return err("existing contract unreadable");}
 if((expected_e0==-1&&existing)||(expected_e0>=0&&(!existing||existing_e0!=expected_e0)))return err("own contract changed; inspect again");
 if(quantity==0&&!existing)return err("no existing own contract to cancel");
#if IRON_RESOURCE_TRADE_VERSION >= 6
 if(cancellation){
  // Normal cancel-all callback 1d49580 enumerates this exact own-contract pool
  // and queues quantity zero, independently of exporter-row gate/max/quote.
  // Narrow that normal route to the explicitly sealed single contract.
  std::vector<Contract> own_rows;if(!contracts(b,c,own_rows))return err("normal cancellation own-contract discovery failed");
  int matches=0;for(const auto&r:own_rows)if(r.address==existing&&r.resource==resource&&r.exporter==exporter_index)++matches;
  if(matches!=1)return err("normal cancellation exact own contract unavailable");
 }
#endif
 // Match the normal view refresh -> gate order. This refreshes only an existing UI row,
 // never opens a window, invents a row or writes a gameplay/effect field.
 bool visible=!cancellation&&fn<bool(*)(void*,const int*,void*)>(b,0x1d4c970)(reinterpret_cast<void*>(selected_row),&buyer.value,reinterpret_cast<void*>(resource));
 bool gate=visible&&fn<bool(*)(void*)>(b,0x1d4c720)(reinterpret_cast<void*>(selected_row));
 if(!gate&&!cancellation)return err("fresh normal UI trade gate rejected candidate");
 std::int64_t maximum_fixed{},existing_fixed{};
 using Max=void(*)(void*,const Tag*,void*,std::int64_t*,std::int64_t*,void*);
 if(!cancellation)fn<Max>(b,0xd0c900)(reinterpret_cast<void*>(exporter_manager),&buyer,reinterpret_cast<void*>(resource),&maximum_fixed,&existing_fixed,nullptr);
 // 0x2572ef0 is the same round-to-nearest used by the normal slider.
 int maximum=cancellation?0:fn<int(*)(const std::int64_t*)>(b,0x2572ef0)(&maximum_fixed);
 if(maximum<0||quantity>maximum)return err("requested quantity exceeds current native normal quote maximum");
 std::int64_t cost{};using Quote=std::int64_t*(*)(std::int64_t*,void*,const Tag*,const Tag*,std::int64_t);
 if(!cancellation&&(fn<Quote>(b,0xd07480)(&cost,reinterpret_cast<void*>(resource),&buyer,&seller,std::int64_t(quantity)*100000)!=&cost||cost<0))return err("native trade cost quote failed");
 auto factories=cost/100000+(cost%100000>0);
 A economy{};if(!cancellation&&(!rd(c.country+0xf68,economy)||!economy))return err("own factory budget unavailable");
 int available=cancellation?0:fn<int(*)(void*)>(b,0xed9640)(reinterpret_cast<void*>(economy));
 if(factories-existing_cic>available)return err("native quote exceeds available civilian factory budget");
 void*cmd=fn<void*(*)(std::size_t)>(b,0x25a01dc)(0x40);if(!cmd)return err("native allocation failed");
 fn<void*(*)(void*,const int*,const int*,void*,int)>(b,0x16d9eb0)(cmd,&buyer.value,&seller.value,reinterpret_cast<void*>(resource),quantity);
 A a=reinterpret_cast<A>(cmd),v{},r{};int from{},to{},q{};
 bool valid=rd(a,v)&&v==b+0x2a5f388&&rd(a+0x28,from)&&from==c.index&&rd(a+0x2c,to)&&to==exporter_index&&rd(a+0x30,r)&&r==resource&&rd(a+0x38,q)&&q==quantity;
 auto destroy=[&](){fn<void*(*)(void*,unsigned)>(b,0xe22190)(cmd,1);};
 if(!valid){destroy();return err("native trade constructor field verification failed");}
 if(!fn<bool(*)(void*)>(b,0x16dabf0)(cmd)){destroy();return err("native structural CanExecute rejected trade");}
 bool post=op=="trade_post",accepted=false;
 if(post){
  void*queue=fn<void*(*)(void*)>(b,0xb8e400)(reinterpret_cast<void*>(idler));
  if(!queue){destroy();return err("native command queue unavailable");}
  // The same queue path as the normal send callback takes command ownership.
  accepted=fn<bool(*)(void*,void*,unsigned char)>(b,0x22c4250)(queue,cmd,0);
 }else destroy();
 std::ostringstream o;o<<"{\"ok\":"<<(!post||accepted?"true":"false")<<",\"operation\":\""
#if IRON_RESOURCE_TRADE_VERSION >= 7
 <<"native_resource_trade_v7"
#elif IRON_RESOURCE_TRADE_VERSION >= 6
 <<"native_resource_trade_v6"
#elif IRON_RESOURCE_TRADE_VERSION == 5
 <<"native_resource_trade_v5"
#elif IRON_RESOURCE_TRADE_VERSION == 4
 <<"native_resource_trade_v4"
#else
 <<"native_resource_trade_exp_v3"
#endif
 <<"\",\"country_native_index\":"<<c.index<<",\"exporter_native_index\":"<<exporter_index
 <<",\"resource_native_index\":"<<resource_index<<",\"date_raw\":"<<c.date<<",\"requested_resource_quantity\":"<<quantity<<",\"maximum_quantity_native\":"<<maximum<<",\"maximum_fixed_raw\":"<<maximum_fixed
 <<",\"factory_cost_fixed_raw\":"<<cost<<",\"factory_cost_fixed_scale\":100000,\"gui_factory_cost_rounded\":"<<factories<<",\"available_factories_native\":";
#if IRON_RESOURCE_TRADE_VERSION >= 7
 if(cancellation)o<<"null";else o<<available;
 o<<",\"quote_source\":\""<<(cancellation?"normal_zero_quantity_cancel":"native_normal_trade_quote")<<"\"";
#else
 o<<available;
#endif
 o<<",\"previous_contract_e0_raw\":";
 if(existing)o<<existing_e0;else o<<"null";
 o<<",\"fresh_normal_ui_gate\":"<<(gate?"true":"false")<<",\"normal_cancel_contract_gate\":"<<(cancellation?"true":"false")<<",\"normal_trade_eligibility_verified\":true,\"constructed_verified\":true,\"engine_structural_can_execute\":true,\"posted\":"<<(post?"true":"false")<<",\"queue_accepted\":"<<(accepted?"true":"false")<<",\"effect_verified\":false}";return o.str();
}
#endif

void describe(std::ostringstream&o,const Contract&r,int ordinal){
 o<<"{\"ordinal\":"<<ordinal<<",\"exporter_native_index\":"<<r.exporter<<",\"resource_native_index\":"<<r.resource_index
 <<",\"contract_e0_raw\":"<<r.request_raw<<",\"contract_e4_raw\":"<<r.cic_raw<<",\"contract_98_raw\":"<<r.delivered_raw<<"}";
}
}
namespace iron {
std::string resource_trade(A b,std::string_view payload){
 if(payload=="status")return R"({"ok":true,"operation":"native_resource_trade_exp_v1","ready":false,"experimental":true,"live_validated":false,"inspect_own_imports":true,"native_quote":true,"build_only":true,"post":false,"new_contract_candidates":false,"missing":"normal UI candidate and eligibility binding"})";
 std::istringstream input{std::string(payload)};std::string op,extra;int own{},ordinal{},quantity{};
 if(!(input>>op>>own))return err("expected inspect, quote or build with own native index");
#if IRON_RESOURCE_TRADE_VERSION >= 3
 if(op=="trade_build"||op=="trade_post"){
  Context c{};if(!context(b,own,c))return err("requested native index is not the currently played country or context unavailable");
#if IRON_RESOURCE_TRADE_VERSION >= 6
  auto original=input.str();std::istringstream check{original};std::string verb;int own_check{},date{},target{};
  if(!(check>>verb>>own_check>>date>>target)||date!=c.date)return err("invalid or stale resource trade request");
  ResourceView initial;if(!resource_view(b,initial))return err("paused current-country normal resource tabs unavailable");
  if(!select_resource(b,initial,target))return restore_result(b,c,initial,err("resource absent or normal tab selection failed"));
  return restore_result(b,c,initial,trade_action(b,c,input,op));
#else
  return trade_action(b,c,input,op);
#endif
 }
#endif
#if IRON_RESOURCE_TRADE_VERSION >= 6
 if(op=="all_candidates"||op=="resources"){
  if(input>>extra)return err("unexpected trailing arguments");
  Context c{};if(!context(b,own,c))return err("current played country unavailable");
  if(op=="all_candidates")return all_candidates(b,c);
  ResourceView v;if(!resource_view(b,v))return err("normal resource tabs unavailable");
  std::ostringstream o;o<<"{\"ok\":true,\"country_native_index\":"<<own<<",\"date_raw\":"<<c.date<<",\"selected_resource_native_index\":"<<v.selected_index<<",\"resource_indices\":[";
  for(std::size_t i=0;i<v.tabs.size();++i){if(i)o<<',';o<<v.tabs[i].index;}o<<"],\"posted\":false}";return o.str();
 }
#endif
 #if IRON_RESOURCE_TRADE_VERSION >= 2
 const bool candidate_action=op=="candidates";
#else
 const bool candidate_action=false;
#endif
 if(!candidate_action&&op!="inspect"&&op!="quote"&&op!="build")return err("unsupported resource trade action; posting is unavailable");
 if(!candidate_action&&op!="inspect"&&(!(input>>ordinal>>quantity)||ordinal<0||quantity<0||quantity>922337203))return err("expected nonnegative own-contract ordinal and requested resource quantity");
 if(input>>extra)return err("unexpected trailing arguments");
 Context c{};if(!context(b,own,c))return err("requested native index is not the currently played country or context unavailable");
#if IRON_RESOURCE_TRADE_VERSION >= 2
 if(candidate_action)return candidates(b,c);
#endif
 std::vector<Contract> rows;if(!contracts(b,c,rows))return err("own incoming contract discovery failed");
 std::ostringstream out;out<<"{\"ok\":true,\"country_native_index\":"<<own<<",\"date_raw\":"<<c.date;
 if(op=="inspect"){
  out<<",\"scope\":\"own_existing_import_contracts\",\"contracts\":[";
  for(std::size_t i=0;i<rows.size();++i){if(i)out<<',';describe(out,rows[i],static_cast<int>(i));}
  out<<"]}";return out.str();
 }
 if(static_cast<std::size_t>(ordinal)>=rows.size())return err("own contract ordinal absent; inspect again");
 const auto&r=rows[ordinal];Tag buyer{own,0},seller{r.exporter,0};
 buyer.resolved=fn<int(*)(const int*)>(b,0xc08790)(&buyer.value);
 seller.resolved=fn<int(*)(const int*)>(b,0xc08790)(&seller.value);
 std::int64_t raw{};using Quote=std::int64_t*(*)(std::int64_t*,void*,const Tag*,const Tag*,std::int64_t);
 auto* result=fn<Quote>(b,0xd07480)(&raw,reinterpret_cast<void*>(r.resource),&buyer,&seller,std::int64_t(quantity)*100000);
 if(result!=&raw||raw<0)return err("native quote returned invalid fixed-point value");
 // Same positive fractional rounding as factories_description in 0x1d46b73..0x1d46bae.
 const auto factories=raw/100000+(raw%100000>0);
 out<<",\"contract\":";describe(out,r,ordinal);
 out<<",\"requested_resource_quantity\":"<<quantity<<",\"factory_cost_fixed_raw\":"<<raw<<",\"factory_cost_fixed_scale\":100000,\"gui_factory_cost_rounded\":"<<factories
 <<",\"convoy_cost\":null,\"eligibility\":\"not_evaluated\",\"posted\":false";
 if(op=="build"){
  using Alloc=void*(*)(std::size_t);void*cmd=fn<Alloc>(b,0x25a01dc)(0x40);if(!cmd)return err("native allocation failed");
  using Ctor=void*(*)(void*,const int*,const int*,void*,int);
  fn<Ctor>(b,0x16d9eb0)(cmd,&own,&r.exporter,reinterpret_cast<void*>(r.resource),quantity);
  const auto a=reinterpret_cast<A>(cmd);A vt{},resource{};int from{},to{},q{};
  bool valid=rd(a,vt)&&vt==b+0x2a5f388&&rd(a+0x28,from)&&from==own&&rd(a+0x2c,to)&&to==r.exporter&&
   rd(a+0x30,resource)&&resource==r.resource&&rd(a+0x38,q)&&q==quantity;
  const bool can=valid&&fn<bool(*)(void*)>(b,0x16dabf0)(cmd);
  fn<void*(*)(void*,unsigned)>(b,0xe22190)(cmd,1);
  if(!valid)return err("native trade constructor field verification failed");
  out<<",\"constructed_verified\":true,\"engine_structural_can_execute\":"<<(can?"true":"false")<<",\"destroyed_without_post\":true";
 }
 out<<"}";return out.str();
}
}

