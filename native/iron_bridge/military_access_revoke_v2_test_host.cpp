#define IRON_MILITARY_ACCESS_REVOKE_TEST_HOST
#include "military_access_revoke_v2_sidecar.cpp"
#include <iostream>
#include <cstdlib>
#include <unordered_set>
namespace {
using U=std::uintptr_t;
U base{},table{},actor{},target{},state{},idler{},queue{},ad{},td{},arows{},trows{},relation{},reverse{},other{};
bool ui=true,can=true,accept=true,mutate=false;int posts{},alive{};
U pair_index{}, peer_indices{};
int stock_token = kAskMilitaryAccess;
U stock_selected{};
template<class T> void put(U p,T v){std::memcpy(reinterpret_cast<void*>(p),&v,sizeof(v));}
template<class T> T get(U p){T v{};std::memcpy(&v,reinterpret_cast<void*>(p),sizeof(v));return v;}
void check(bool b,const char* m){if(!b){std::cerr<<m<<'\n';std::abort();}}
U block(std::size_t n){return reinterpret_cast<U>(std::calloc(1,n));}
void* alloc(std::size_t n){++alive;return reinterpret_cast<void*>(block(n));}
void* parse(void* dst,const NativeString* s){put(reinterpret_cast<U>(dst),std::memcmp(s->inline_data,"ITA",3)==0?16:1);return dst;}
void* lookup(const void* p){return reinterpret_cast<void*>(get<int>(reinterpret_cast<U>(p))==16?actor:target);}
void* getqueue(void*){return reinterpret_cast<void*>(queue);}
void* ctor(void* p,const void* a,const void* b,const ActionDate* d){U q=reinterpret_cast<U>(p);
 put(q,base+action_vtable);put(q+8,default_token);put(q+0x14,get<int>(reinterpret_cast<U>(a)));put(q+0x18,get<int>(reinterpret_cast<U>(a)));
 put(q+0x1c,get<int>(reinterpret_cast<U>(b)));put(q+0x20,get<int>(reinterpret_cast<U>(b)));put(q+0x30,d->date_raw);put(q+0x72,static_cast<unsigned char>(1));return p;}
void refresh_token(void* action) {
    put(reinterpret_cast<U>(action) + 8, stock_token);
}
void* resolve_grant(void* peer, int token) {
    check(reinterpret_cast<U>(peer) == pair_index, "grant must use current actor's exact per-peer relation registry");
    return token == stock_token ? reinterpret_cast<void*>(stock_selected) : nullptr;
}
bool eligible(void* p){check(get<unsigned char>(reinterpret_cast<U>(p)+0x72)==0,"normal cancellation flag");return ui;}
bool gate(void* p,void*,void*){return eligible(p);}
void* cmd(void* p,void* a){put(reinterpret_cast<U>(p),base+kDiplomaticActionCommandVtable);put(reinterpret_cast<U>(p)+0x28,reinterpret_cast<U>(a));return p;}
bool canfn(void*,void*){if(mutate){put(relation+0x20,60793791);mutate=false;}return can;}
void* free_action(void* p,unsigned){std::free(p);--alive;return nullptr;}
void* free_cmd(void* p,unsigned){free_action(reinterpret_cast<void*>(get<U>(reinterpret_cast<U>(p)+0x28)),1);return free_action(p,1);}
bool postfn(void*,void* p,unsigned char f){check(f==0,"normal post flag");++posts;free_cmd(p,1);return accept;}
void hook(U r,auto f){unsigned char b[]={0x48,0xb8,0,0,0,0,0,0,0,0,0xff,0xe0};U v=reinterpret_cast<U>(f);std::memcpy(b+2,&v,8);std::memcpy(reinterpret_cast<void*>(base+r),b,sizeof(b));}
void vec(U p,U rows,int n){put(p+0x20,rows);put(p+0x28,n);put(p+0x2c,n);}
void row(U r,U vt,int a,int b,int start){put(r,base+vt);put(r+0x10,a);put(r+0x14,b);put(r+0x20,start);}
void setup(){base=reinterpret_cast<U>(VirtualAlloc(nullptr,0x3400000,MEM_RESERVE|MEM_COMMIT,PAGE_EXECUTE_READWRITE));check(base!=0,"fakeimage");runtime.image=base;
 hook(0x1168ae0,parse);hook(0xc07690,lookup);hook(0xb8e400,getqueue);hook(0x25a01dc,alloc);hook(revokes_granted_access ? 0x1181d30 : 0x1181a30, ctor);
 if constexpr (revokes_granted_access) {
     hook(0x11cadd0, refresh_token);
     hook(0xd7aac0, resolve_grant);
 }hook(0x11c22b0,eligible);hook(revokes_granted_access ? 0x11bdc60 : 0x11bd630, gate);hook(0x1180ee0,cmd);hook(0x11c2420,canfn);hook(revokes_granted_access ? 0x31b760 : 0x1183a00, free_action);hook(0x1183a40,free_cmd);hook(0x22c4250,postfn);
 state=block(0x700);idler=block(0x700);table=block(17*8);actor=block(0x1100);target=block(0x1100);queue=block(0x80);ad=block(0x80);td=block(0x80);arows=block(32);trows=block(32);relation=block(0x80);reverse=block(0x80);other=block(0x80);
 put(actor,base+kCountryVtable);put(target,base+kCountryVtable);put(actor+8,16);put(target+8,1);put(actor+0xf88,ad);put(target+0xf88,td);put(ad,base+kDiplomacyVtable);put(td,base+kDiplomacyVtable);put(table+16*8,actor);put(table+8,target);put(state+0x310,table);put(state+0x31c,17);put(state+0x520,16);put(state+0x468,60793795);put(idler,base+kIdlerVtable);put(idler+0x6c1,static_cast<unsigned char>(1));put(base+0x33dd6b0,state);put(base+0x33ddb10,idler);
 row(other,kWarRelationVtable,16,1,60793788);
 if constexpr (revokes_granted_access) {
     pair_index = block(0x180);
     peer_indices = block(17 * sizeof(U));
     put(pair_index, base + kCountryRelationVtable);
     put(peer_indices + sizeof(U), pair_index);
     put(ad + 8, peer_indices);
     put(ad + 0x10, 17);
     put(ad + 0x14, 17);
     row(relation, kMilitaryAccessRelationVtable, 1, 16, 60793790);
     row(reverse, kMilitaryAccessRelationVtable, 16, 1, 60793789);
     put(arows, reverse);
     put(trows, relation);
     stock_selected = relation;
 } else {
     row(relation,kMilitaryAccessRelationVtable,16,1,60793790);
     row(reverse,kMilitaryAccessRelationVtable,1,16,60793789);
     put(arows,relation);
     put(trows,reverse);
 }
 put(arows+8,other);vec(ad,arows,2);vec(td,trows,1);
}
std::string payload(std::string v){std::ostringstream o;o<<v<<" 60793795 ITA GER 0x"<<std::hex<<relation<<" 60793790";return o.str();}
bool has(std::string s,std::string_view t){return s.find(t)!=s.npos;}
}
int main(){setup();
 check(has(execute("status"),IRON_MILITARY_ACCESS_REVOKE_OPERATION)&&has(execute("status"),"ready\":true"),"operation identity");
 auto read=execute("read_access 60793795 ITA GER");check(has(read,"bilateral_inventory_complete\":true")&&has(read,"start_date_raw\":60793790"),"complete directional inventory");
 check(has(execute(payload("probe_revoke")),"can_execute\":true")&&posts==0&&alive==0,"probe disposes objects");
 check(has(execute("probe_revoke 60793795 ITA GER 0x1 60793790"),"mismatch"),"handle guard");
 check(has(execute("read_access 60793794 ITA GER"),"stale"),"stale");
 put(state+0x520,1);check(has(execute(payload("post_revoke")),"ownership"),"nonowner");put(state+0x520,16);
 const U owner_rows = revokes_granted_access ? trows : arows;
 put(owner_rows, reverse);
 check(has(execute(payload("post_revoke")), "mismatch"), "opposite permission cannot satisfy");
 put(owner_rows, relation);
 if constexpr (revokes_granted_access) {
     stock_selected = reverse;
     check(has(execute(payload("post_revoke")), "construction failed") && posts == 0 && alive == 0,
           "stock cancel resolves different relation");
     stock_selected = relation;

     stock_token = kOfferMilitaryAccess;
     row(relation, kOfferAccessRelationVtable, 16, 1, 60793790);
     put(arows, relation);
     check(has(execute(payload("probe_revoke")), "mismatch") && posts == 0 && alive == 0,
           "only the live-verified peer-request-backed grant is supported");
     U duplicate = block(0x80);
     row(duplicate, kMilitaryAccessRelationVtable, 1, 16, 60793785);
     put(trows, duplicate);
     check(has(execute(payload("probe_revoke")), "mismatch"), "two representations of one permission are ambiguous");
     stock_token = kAskMilitaryAccess;
     row(relation, kMilitaryAccessRelationVtable, 1, 16, 60793790);
     put(arows, reverse);
     put(trows, relation);
 }
 ui=false;check(has(execute(payload("post_revoke")),"post_attempted\":false")&&posts==0&&alive==0,"UI false blocks post");ui=true;
 can=false;check(has(execute(payload("post_revoke")),"post_attempted\":false")&&posts==0&&alive==0,"Can false blocks post");can=true;
 mutate=true;check(has(execute(payload("post_revoke")),"post_attempted\":false")&&posts==0&&alive==0,"fresh relation mutation blocks post");put(relation+0x20,60793790);
 accept=false;check(has(execute(payload("post_revoke")),"queue_accepted\":false")&&posts==1&&alive==0,"queue rejection");
 check(has(execute(payload("post_revoke")),"already attempted")&&posts==1,"unknown no retry");
 attempted_relations.clear();accept=true;check(has(execute(payload("post_revoke")),"queue_accepted\":true")&&posts==2&&alive==0,"normal Post");
 check(has(execute("read_access 60793795 ITA GER"),"start_date_raw\":60793790"),"Post is not effect");
 std::cout << IRON_MILITARY_ACCESS_REVOKE_OPERATION << " actual-sidecar host passed\n";
}
