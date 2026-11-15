#ifndef IRON_RESOURCE_TRADE_HOST
#define IRON_RESOURCE_TRADE_HOST
#endif
#include "resource_trade_sidecar.cpp"
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <stdexcept>
#include <vector>
#include <utility>
using A=std::uintptr_t;
std::vector<std::pair<A,std::size_t>> regions;
A b{},manager{},row{},resource{},trade_view{};int selections{};bool restore_ok=true;int allocs{},deletes{};bool can=true,corrupt=false,exists=true,gate_ok=true,visible=true,accept=true;int posts{};
A mem(std::size_t n){auto a=reinterpret_cast<A>(calloc(1,n));regions.emplace_back(a,n);return a;}
template<class T>void wr(A a,T v){memcpy(reinterpret_cast<void*>(a),&v,sizeof(v));}
bool IronResourceTradeRead(A a,void*out,std::size_t n){for(auto[r,s]:regions)if(a>=r&&a-r<=s&&n<=s-(a-r)){memcpy(out,reinterpret_cast<void*>(a),n);return true;}return false;}
int resolve(const int*t){return *t;}
void*lookup(void*,const void*tag,void*r){return exists&&*reinterpret_cast<const int*>(tag)==42&&reinterpret_cast<A>(r)==resource?reinterpret_cast<void*>(row):nullptr;}
std::int64_t*quote(std::int64_t*out,void*r,const void*buyer,const void*seller,std::int64_t amount){
 if(reinterpret_cast<A>(r)!=resource||*reinterpret_cast<const int*>(buyer)!=7||*reinterpret_cast<const int*>(seller)!=42)throw std::runtime_error("quote ABI direction");
 // Deliberately non-eight rate and fractional factory cost.
 *out=amount/3;return out;
}
void*allocate(std::size_t n){++allocs;return reinterpret_cast<void*>(mem(n));}
void*ctor(void*p,const int*from,const int*to,void*r,int q){A a=reinterpret_cast<A>(p);wr(a,b+0x2a5f388);wr(a+0x28,*from);wr(a+0x2c,*to);wr(a+0x30,reinterpret_cast<A>(r));wr(a+0x38,q+(corrupt?1:0));return p;}
bool gatefn(void*){return gate_ok;}
bool refreshfn(void*,const int* buyer,void*r){if(*buyer!=7||reinterpret_cast<A>(r)!=resource)throw std::runtime_error("refresh ABI");return visible;}
void maxfn(void*,const void*,void*,std::int64_t*out,std::int64_t*existing,void*){*out=2100000;*existing=1600000;}
int roundfn(const std::int64_t*v){return int(*v/100000+(*v%100000>=50000));}
int budgetfn(void*){return 100;}
void*queuefn(void*){return reinterpret_cast<void*>(1);}
bool postfn(void*,void*cmd,unsigned char){++posts;int quantity{};memcpy(&quantity,static_cast<char*>(cmd)+0x38,4);if(accept){exists=quantity!=0;wr(manager+0x74c,exists?1:0);wr(row+0xe0,quantity/3+(quantity%3>0));wr(row+0xe4,quantity/3+(quantity%3>0));}free(cmd);regions.pop_back();return accept;}

void selectfn(void*p){A tab=reinterpret_cast<A>(p),r{};int index{};IronResourceTradeRead(tab+0x20,&r,8);IronResourceTradeRead(r+0xd8,&index,4);++selections;if(restore_ok||index!=4)wr(trade_view+0x22d8,r);}
bool canfn(void*){return can;}
void*destroy(void*p,unsigned){++deletes;free(p);regions.pop_back();return nullptr;}
void*IronResourceTradeFunction(A r){switch(r){case 0x1d4c960:return reinterpret_cast<void*>(selectfn);case 0x1d4c970:return reinterpret_cast<void*>(refreshfn);case 0xd0c900:return reinterpret_cast<void*>(maxfn);case 0x2572ef0:return reinterpret_cast<void*>(roundfn);case 0xed9640:return reinterpret_cast<void*>(budgetfn);case 0xb8e400:return reinterpret_cast<void*>(queuefn);case 0x22c4250:return reinterpret_cast<void*>(postfn);case 0x1d4c720:return reinterpret_cast<void*>(gatefn);case 0xc08790:return reinterpret_cast<void*>(resolve);case 0xd10330:return reinterpret_cast<void*>(lookup);case 0xd07480:return reinterpret_cast<void*>(quote);case 0x25a01dc:return reinterpret_cast<void*>(allocate);case 0x16d9eb0:return reinterpret_cast<void*>(ctor);case 0x16dabf0:return reinterpret_cast<void*>(canfn);case 0xe22190:return reinterpret_cast<void*>(destroy);default:throw std::runtime_error("unexpected engine call");}}
std::string run(const char*p){return resource_trade_callback(b,p);}
void expect(bool v){if(!v)throw std::runtime_error("test failed");}
int main(int argc,char**argv){try{
 b=mem(0x3400000);resource_trade_image=b;
 auto gs=mem(0x600),table=mem(100*sizeof(A)),country=mem(0x1300),route=mem(0x30),data=mem(8);
 manager=mem(0x800);row=mem(0xf0);resource=mem(0x100);
 wr(b+0x33dd6b0,gs);wr(gs+0x520,7);wr(gs+0x310,table);wr(gs+0x31c,100);wr(gs+0x468,12345);
 wr(table+7*sizeof(A),country);wr(country,b+0x2864730);wr(country+8,7);wr(country+0x11f8,manager);
 wr(manager+0x740,data);wr(manager+0x74c,1);wr(data,row);wr(row+0x80,route);wr(route+0x20,42);wr(row+0x90,resource);
 wr(resource+0x10,(unsigned char)1);wr(resource+0xd8,7);wr(row+0x98,std::int64_t(1600000));wr(row+0xe0,0);wr(row+0xe4,2);
#if IRON_RESOURCE_TRADE_VERSION >= 2
 auto idler=mem(0x700),holder=mem(0x200),view=mem(0x3600),window=mem(0x1200),ui_rows=mem(8),ui_row=mem(0x600),exporter=mem(0x1300);
 auto economy=mem(0x400);wr(country+0xf68,economy);wr(idler+0x6c1,(unsigned char)1);
 wr(b+0x33ddb10,idler);wr(idler,b+0x29e58d8);wr(idler+0x6b8,holder);wr(holder+0x140,view);wr(view,b+0x2a5b550);wr(view+0x5f0,idler);
 wr(view+0x22e0,window);wr(window,b+0x2ad8cd8);wr(window+0x1158,idler);wr(window+0x1160,view);wr(view+0x22d8,resource);
 wr(view+0x22a8,ui_rows);wr(view+0x22b4,1);wr(ui_rows,ui_row);wr(ui_row+0x10,exporter);wr(ui_row+0x5b0,exporter);wr(exporter,b+0x2864730);wr(exporter+0x11f8,manager);wr(exporter+8,42);wr(ui_row+0x5c0,25);
#if IRON_RESOURCE_TRADE_VERSION >= 6
 trade_view=view;auto tabs=mem(16),tab7=mem(0xc00),tab4=mem(0xc00),resource4=mem(0x100);
 wr(resource,b+0x29ce150);wr(resource4,b+0x29ce150);wr(resource4+0xd8,4);wr(resource4+0x10,(unsigned char)1);
 wr(view+0x2278,tabs);wr(view+0x2280,2);wr(view+0x2284,2);wr(tabs,tab7);wr(tabs+8,tab4);
 for(auto tab:{tab7,tab4}){wr(tab,b+0x2ad9070);wr(tab+0xb88,view);}wr(tab7+0x20,resource);wr(tab4+0x20,resource4);
#endif
 expect(run("candidates 7").find("normal_ui_gate_cached")!=std::string::npos);
 wr(view+0x22d8,A{});expect(run("candidates 7").find("no selected resource")!=std::string::npos);wr(view+0x22d8,resource);
 wr(holder+0x140,A{});expect(run("candidates 7").find("holder binding unavailable")!=std::string::npos);wr(holder+0x140,view);
#endif
 if(argc==2){std::cout<<run(argv[1])<<"\n";return 0;}
#if IRON_RESOURCE_TRADE_VERSION == 4 || IRON_RESOURCE_TRADE_VERSION == 5 || IRON_RESOURCE_TRADE_VERSION >= 7
 expect(run("status").find("\"ready\":true")!=std::string::npos);
#else
 expect(run("status").find("\"ready\":false")!=std::string::npos);
#endif
 expect(run("inspect 7").find("\"exporter_native_index\":42")!=std::string::npos);
 expect(run("inspect 8").find("\"ok\":false")!=std::string::npos);
 expect(run("quote 7 0 16").find("\"gui_factory_cost_rounded\":6")!=std::string::npos);
 expect(run("build 7 0 0").find("\"constructed_verified\":true")!=std::string::npos);
 expect(run("build 7 0 19").find("\"destroyed_without_post\":true")!=std::string::npos);
 can=false;expect(run("build 7 0 1").find("\"engine_structural_can_execute\":false")!=std::string::npos);
 corrupt=true;expect(run("build 7 0 1").find("\"ok\":false")!=std::string::npos);
 expect(allocs==4&&deletes==4);
 for(const char*p:{"post 7 0 1","build 7 0 -1","build 7 1 2","quote 7 0 999999999999","inspect 7 extra"})expect(run(p).find("\"ok\":false")!=std::string::npos);
#if IRON_RESOURCE_TRADE_VERSION == 3 || IRON_RESOURCE_TRADE_VERSION == 5
 can=true;corrupt=false;
 expect(run("trade_build 7 12345 7 42 16 0").find("fresh_normal_ui_gate")!=std::string::npos);
 for(const char*p:{"trade_post 7 12344 7 42 16 0","trade_post 7 12345 4 42 16 0","trade_post 7 12345 7 43 16 0","trade_post 7 12345 7 42 22 0","trade_post 7 12345 7 42 16 -1"})expect(run(p).find("\"ok\":false")!=std::string::npos);
 gate_ok=false;expect(run("trade_post 7 12345 7 42 16 0").find("fresh normal UI trade gate rejected")!=std::string::npos);gate_ok=true;
 wr(manager+0x7d1,(unsigned char)1);expect(run("trade_post 7 12345 7 42 16 0").find("automatic import blocks")!=std::string::npos);wr(manager+0x7d1,(unsigned char)0);
 expect(posts==0);
 expect(run("trade_post 7 12345 7 42 19 0").find("\"queue_accepted\":true")!=std::string::npos);
 expect(run("inspect 7").find("\"contract_e0_raw\":7")!=std::string::npos);
 expect(run("trade_post 7 12345 7 42 12 7").find("\"queue_accepted\":true")!=std::string::npos);
 expect(run("trade_post 7 12345 7 42 0 4").find("\"queue_accepted\":true")!=std::string::npos);
 expect(run("inspect 7").find("\"contracts\":[]")!=std::string::npos);
 expect(run("trade_post 7 12345 7 42 9 -1").find("\"queue_accepted\":true")!=std::string::npos);
 accept=false;expect(run("trade_post 7 12345 7 42 11 3").find("\"queue_accepted\":false")!=std::string::npos);
 expect(run("inspect 7").find("\"contract_e0_raw\":3")!=std::string::npos);
 expect(posts==5);
#endif
#if IRON_RESOURCE_TRADE_VERSION == 4
 can=true;corrupt=false;
 expect(run("status").find("\"existing_manual_positive_adjust\":true")!=std::string::npos);
 for(const char*p:{"trade_post 7 12345 7 42 0 0","trade_post 7 12345 7 42 16 -1","trade_post 7 12345 4 42 16 0","trade_post 7 12345 7 42 22 0"})expect(run(p).find("\"ok\":false")!=std::string::npos);
 expect(posts==0);
 expect(run("trade_build 7 12345 7 42 16 0").find("\"operation\":\"native_resource_trade_v4\"")!=std::string::npos);
 expect(posts==0);
 expect(run("trade_post 7 12345 7 42 8 0").find("\"queue_accepted\":true")!=std::string::npos);
 expect(run("inspect 7").find("\"contract_e4_raw\":3")!=std::string::npos);
 expect(run("trade_post 7 12345 7 42 16 3").find("\"queue_accepted\":true")!=std::string::npos);
 expect(posts==2);
#endif
#if IRON_RESOURCE_TRADE_VERSION >= 6
 can=true;corrupt=false;accept=true;
 wr(view+0x22d8,resource4);
 auto pools=run("all_candidates 7");expect(pools.find("\"resource_pools\":[")!=std::string::npos);expect(pools.find("\"presentation_resource_restored\":true")!=std::string::npos);
 A selected{};expect(IronResourceTradeRead(view+0x22d8,&selected,8)&&selected==resource4);expect(posts==0);
 expect(run("resources 7").find("[7,4]")!=std::string::npos);
 expect(run("trade_build 7 12345 7 42 16 0").find(std::string("\"operation\":\"")+RESOURCE_TRADE_OPERATION+"\"")!=std::string::npos);expect(posts==0);
 expect(IronResourceTradeRead(view+0x22d8,&selected,8)&&selected==resource4);
 gate_ok=false;visible=false;
 expect(run("trade_build 7 12345 7 42 16 0").find("fresh normal UI trade gate rejected")!=std::string::npos);
 // An unavailable exporter is absent from UI rows; own normal contract still cancels.
 wr(view+0x22b4,0);
 auto cancel=run("trade_build 7 12345 7 42 0 0");expect(cancel.find("\"normal_cancel_contract_gate\":true")!=std::string::npos);expect(posts==0);
 expect(run("trade_post 7 12345 7 42 0 1").find("own contract changed")!=std::string::npos);
 wr(manager+0x7d1,(unsigned char)1);expect(run("trade_post 7 12345 7 42 0 0").find("automatic import blocks")!=std::string::npos);wr(manager+0x7d1,(unsigned char)0);
 expect(run("trade_post 7 12345 7 42 0 0").find("\"queue_accepted\":true")!=std::string::npos);expect(posts==1);
 expect(run("inspect 7").find("\"contracts\":[]")!=std::string::npos);
 expect(IronResourceTradeRead(view+0x22d8,&selected,8)&&selected==resource4);
 wr(view+0x22b4,1);gate_ok=true;visible=true;
 expect(run("trade_post 7 12345 7 42 9 -1").find("\"queue_accepted\":true")!=std::string::npos);expect(posts==2);
 expect(run("trade_build 7 12345 7 42 12 3").find("\"constructed_verified\":true")!=std::string::npos);expect(posts==2);
 restore_ok=false;expect(run("trade_build 7 12345 7 42 12 3").find("restoration needs reconciliation")!=std::string::npos);expect(posts==2);
#endif
 std::cout<<"resource trade actual-sidecar fakehost: PASS (inspect / native quote / zero and positive build / structural reject / constructor mismatch / simulated post lifecycle for v3)\n";
 }catch(const std::exception&e){std::cerr<<e.what()<<'\n';return 1;}return 0;}


