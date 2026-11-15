#define IRON_JUSTIFICATION_TEST_HOST
#include "justification_v4_sidecar.cpp"
#include <iostream>
#include <cstdlib>
namespace {
using U=std::uintptr_t;
U base{},table{},actor{},target{},gs{},idler{},queue{},manager{},diplomacy{},db{},type{},states{},taskrows{},task{};
bool ui=true,can=true,accept=true;int posts{},alive{};std::int64_t fee=3500000;
template<class T> void put(U p,T v){std::memcpy(reinterpret_cast<void*>(p),&v,sizeof(v));}
template<class T> T get(U p){T v{};std::memcpy(&v,reinterpret_cast<void*>(p),sizeof(v));return v;}
void check(bool b,const char*m){if(!b){std::cerr<<m<<'\n';std::abort();}}
U block(std::size_t n){auto p=std::calloc(1,n);check(p!=nullptr,"alloc");return reinterpret_cast<U>(p);}
void* alloc(std::size_t n){++alive;return reinterpret_cast<void*>(block(n));}
void* parse(void* dst,const NativeString*s){put(reinterpret_cast<U>(dst),std::memcmp(s->inline_data,"ITA",3)==0?16:28);return dst;}
void* lookup(const void*p){return reinterpret_cast<void*>(get<int>(reinterpret_cast<U>(p))==16?actor:target);}
void* getqueue(void*){return reinterpret_cast<void*>(queue);}
void* ctor(void*p,const void*a,const void*b,void*t,const IntVector*v,const ActionDate*d){U q=reinterpret_cast<U>(p);int first=get<int>(reinterpret_cast<U>(a)),second=get<int>(reinterpret_cast<U>(b));
 put(q,base+kGenerateActionVtable);put(q+8,kGenerateWarGoal);put(q+0x14,first);put(q+0x18,first);put(q+0x1c,second);put(q+0x20,second);put(q+0x30,d->date_raw);put(q+0x72,static_cast<unsigned char>(1));put(q+0x90,reinterpret_cast<U>(t));
 U values=block(4);put(values,get<int>(v->data));put(q+0x78,IntVector{values,1,1,0});return p;}
void* cmd(void*p,void*a){put(reinterpret_cast<U>(p),base+kDiplomaticActionCommandVtable);put(reinterpret_cast<U>(p)+0x28,reinterpret_cast<U>(a));return p;}
bool eligible(void*){return ui;}bool gate(void*,void*,void*){return ui;}bool canfn(void*,void*){return can;}
void* progress(void*,std::int64_t*out){*out=0;return out;}
int remaining(void*){return 20;}
void* enddate(void*,ActionDate*out){out->date_raw=60794335;return out;}
void* quote(std::int64_t*out,const void*,const void*,const IntVector*,void*){*out=fee;return out;}int days(void*){return 125;}
void* freea(void*p,unsigned){std::free(reinterpret_cast<void*>(get<U>(reinterpret_cast<U>(p)+0x78)));std::free(p);--alive;return nullptr;}
void* freec(void*p,unsigned){freea(reinterpret_cast<void*>(get<U>(reinterpret_cast<U>(p)+0x28)),1);std::free(p);--alive;return nullptr;}
bool postfn(void*,void*p,unsigned char flag){check(flag==0,"normal Post flag");++posts;freec(p,1);return accept;}
void hook(U r,auto f){unsigned char b[]={0x48,0xb8,0,0,0,0,0,0,0,0,0xff,0xe0};U v=reinterpret_cast<U>(f);std::memcpy(b+2,&v,8);std::memcpy(reinterpret_cast<void*>(base+r),b,sizeof(b));}
void vec(U p,U rows,int n){put(p,rows);put(p+8,n);put(p+12,n);}
void setup(){base=reinterpret_cast<U>(VirtualAlloc(nullptr,0x3400000,MEM_RESERVE|MEM_COMMIT,PAGE_EXECUTE_READWRITE));check(base!=0,"image");runtime.image=base;
 hook(0x1168ae0,parse);hook(0xc07690,lookup);hook(0xb8e400,getqueue);hook(0x25a01dc,alloc);hook(0x1181120,ctor);hook(0x11c22b0,eligible);hook(0x11bad40,gate);hook(0x1180ee0,cmd);hook(0x11c2420,canfn);hook(0x1183aa0,freea);hook(0x1183a40,freec);hook(0x22c4250,postfn);hook(0xb2cbc0,progress);hook(0xb2adb0,remaining);hook(0xb2a930,enddate);hook(0x1186810,quote);hook(0x1185e20,days);
 gs=block(0x700);idler=block(0x700);table=block(30*8);actor=block(0x1100);target=block(0x1100);queue=block(0x80);manager=block(0x100);diplomacy=block(0x100);db=block(0x80);type=block(0x338);states=block(8);taskrows=block(32);task=block(0x90);
 put(actor,base+kCountryVtable);put(target,base+kCountryVtable);put(actor+8,16);put(target+8,28);put(actor+0xf90,manager);put(actor+0xf88,diplomacy);put(diplomacy,base+kDiplomacyVtable);put(manager+0xc8,actor);put(manager+0xe0,std::int64_t{8000000});vec(manager+8,taskrows,0);put(table+16*8,actor);put(table+28*8,target);put(gs+0x310,table);put(gs+0x31c,30);put(gs+0x520,16);put(gs+0x468,60793855);put(idler,base+kIdlerVtable);put(idler+0x6c1,static_cast<unsigned char>(1));put(base+0x33dd6b0,gs);put(base+0x33ddb10,idler);
 put(db,base+0x29b9ba0);U types=block(16);put(types+8,type);vec(db+0x40,types,2);put(base+0x33dd368,db);put(type,base+kWarGoalTypeVtable);put(type+0x10,static_cast<unsigned char>(1));NativeString key{};std::memcpy(key.inline_data,"annex",5);key.size=5;put(type+0x18,key);
 U state=block(0xd0);put(state,base+0x29b4d58);put(state+0x58,111);put(state+0xc8,28);put(states,state);vec(target+0x460,states,1);
 U tags=block(30*0x20),tagdb=block(0x20);put(base+0x33df288,tagdb);put(tagdb,tags);put(tagdb+0xc,30);NativeString ita{};std::memcpy(ita.inline_data,"ITA",3);ita.size=3;put(tags+16*0x20,ita);
}
bool has(const std::string&s,std::string_view t){return s.find(t)!=s.npos;}
void task_on(){put(task,base+kTimedWargoalVtable);put(task+8,0x3407);put(task+0x10,16);put(task+0x14,28);put(task+0x18,std::int64_t{2000000});put(task+0x20,std::int64_t{100000});put(task+0x38,919791264);put(task+0x50,919791264);put(task+0x60,static_cast<unsigned char>(1));put(task+0x88,std::int64_t{399096});put(task+0x80,type);U v=block(4);put(v,111);put(task+0x68,IntVector{v,1,1,0});put(taskrows,task);vec(manager+8,taskrows,1);}
std::string cancel(std::string verb){return verb+" "+std::to_string(get<int>(gs+0x468))+" ITA FIN "+hex(task)+" 919791264 1 111 4500000";}
}
std::string run(std::string wire){if(wire.starts_with("probe_")||wire.starts_with("post_")){Snapshot b{};check(snapshot("ITA",b),"host snapshot");wire+=" "+baseline_token(b);}return execute(wire);}
int main(){setup();
 check(has(run("status"),"native_justification_v4"),"own operation");
 check(has(run("types 60793855 ITA"),"annex"),"normal CB type db");
 check(has(run("states 60793855 ITA FIN"),"111"),"native owned state list");
 check(has(run("quote_create 60793855 ITA FIN 1 111"),"3500000"),"actual normal PP quote");
 check(has(run("probe_create 60793854 ITA FIN 1 111 8000000 3500000"),"required"),"stale");
 put(gs+0x520,28);check(has(run("list 60793855 ITA"),"required"),"nonowner");put(gs+0x520,16);
 check(has(run("probe_create 60793855 ITA FIN 1 999 8000000 3500000"),"failed"),"invalid state rejected");
 check(has(run("probe_create 60793855 ITA FIN 1 111 8000000 3500001"),"quote changed"),"quote guard");
 can=false;check(has(run("post_create 60793855 ITA FIN 1 111 8000000 3500000"),"posted\":false")&&posts==0,"Can blocks");can=true;
 ui=false;check(has(run("post_create 60793855 ITA FIN 1 111 8000000 3500000"),"posted\":false")&&posts==0,"UI blocks");ui=true;
 task_on();check(has(run("post_create 60793855 ITA FIN 1 111 8000000 3500000"),"already has"),"protect existing task");
 check(has(run("probe_cancel 60793855 ITA FIN "+hex(task)+" 919791264 1 111 8000000"),"can_execute\":true"),"fresh preexisting own instance is cancellable");
 check(has(execute("probe_cancel 60793855 ITA FIN "+hex(task)+" 919791264 1 111 8000000"),"before guard"),"baseline mandatory");vec(manager+8,taskrows,0);
 check(has(run("post_create 60793855 ITA FIN 1 111 8000000 3500000"),"queue_accepted\":true")&&posts==1,"normal create queue");

 put(taskrows,task);vec(manager+8,taskrows,1);put(manager+0xe0,std::int64_t{4500000});
 check(has(run("list 60793855 ITA"),"local_created_handle\":\"0x"),"new instance independently bound");
 check(has(run("list 60793855 ITA"),"start_date_raw\":null")&&has(run("list 60793855 ITA"),"total_cost_raw\":2000000")&&has(run("list 60793855 ITA"),"ui_estimated_end_date_raw\":60794335"),"unset dates and normal estimated end exposed distinctly");
 put(gs+0x468,60793856);put(task+0x28,std::int64_t{4166});created={};
 Snapshot old_snapshot{};check(snapshot("ITA",old_snapshot),"old baseline");const auto stale_baseline=baseline_token(old_snapshot);
 put(task+0x28,std::int64_t{8333});check(has(execute(cancel("probe_cancel")+" "+stale_baseline),"before guard"),"full before detects changed progress at same date");
 put(taskrows+8,task);vec(manager+8,taskrows,2);check(has(run(cancel("probe_cancel")),"ambiguous pairs"),"ambiguous pair rejected");vec(manager+8,taskrows,1);
 check(has(run(cancel("probe_cancel")),"can_execute\":true")&&posts==1,"normal cancel probe");
 accept=false;check(has(run(cancel("post_cancel")),"queue_accepted\":false")&&posts==2,"false queue owned");
 // Unknown is stopped by the RPC consumer; this native host does not invent request IDs or retries.

 accept=true;check(has(run(cancel("post_cancel")),"queue_accepted\":true")&&posts==3,"independent normal cancel queue fixture");
 vec(manager+8,taskrows,0);put(gs+0x468,60793857);
 check(has(run("quote_create 60793857 ITA FIN 1 111"),"3500000"),"successful completed cycle does not permanently block same-input fresh quote");
 check(has(run("post_create 60793857 ITA FIN 1 111 4500000 3500000"),"queue_accepted\":true")&&posts==4,"legitimate new same-input create after observed cancellation");
 check(alive==0,"all candidate objects released or queue-owned");std::cout<<"justification v4 actual-sidecar host passed\n";
}
