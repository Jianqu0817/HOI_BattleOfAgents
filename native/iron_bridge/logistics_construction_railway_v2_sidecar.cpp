// Independent railway edge upgrade; reuse the accepted complete queue and target reader.
#define DllMain LogisticsProvinceUnusedDllMain
#define initialize province_initialize
#define callback province_callback
#include "logistics_construction_sidecar.cpp"
#undef callback
#undef initialize
#undef DllMain
#include <sstream>
#include <charconv>
#include <algorithm>

namespace {
using A = std::uintptr_t;
struct RailwayRow { std::uint64_t handle{}; int from{},to{}; std::vector<int> path; };
struct RailwaySnapshot { iron::ConstructionSnapshot queue; std::vector<RailwayRow> railways; std::string seal; };
A own_province(int id, int country) {
    A gs{},data{},p{},vt{},state{};int count{},actual{},owner{},control{};
    if(id<=0||!read(image+0x33dd6b0,gs)||!read(gs+0x2b0,data)||!data||!read(gs+0x2bc,count)||count<1||count>100000||id>=count||
       !read(data+static_cast<A>(id)*8,p)||!p||!read(p,vt)||vt!=image+0x29ee358||!read(p+0xa4,actual)||actual!=id||
       !read(p+0x188,control)||control!=country||!read(p+0xc0,state)||!state||!read(state,vt)||vt!=image+0x29b4d58||
       !read(state+0xc8,owner)||owner!=country||!read(state+0xcc,control)||control!=country)return 0;
    return p;
}
bool edge_level(int a,int b,int& level) {
    A gs{},manager{},vt{},table{},info{},entries{};int capacity{},count{};
    if(!read(image+0x33dd6b0,gs)||!read(gs+0x3e0,manager)||!manager||!read(manager,vt)||vt!=image+0x29ef450||
       !read(manager+8,table)||!table||!read(table+static_cast<A>(a)*8,info)||!info||!read(info,vt)||vt!=image+0x29ef400||
       !read(info+0x38,entries)||!read(info+0x40,capacity)||!read(info+0x44,count)||count<0||count>256||capacity<count||capacity>1024||(count&&!entries))return false;
    int previous=-1;level=0;
    for(int i=0;i<count;++i){int neighbor{},value{};if(!read(entries+static_cast<A>(i)*8,neighbor)||neighbor<=previous||!read(entries+static_cast<A>(i)*8+4,value)||value<0||value>100)return false;previous=neighbor;if(neighbor==b)level=value;}
    return true;
}
bool rail_snapshot(std::string_view tag,RailwaySnapshot& s) {
    if(!native_read(nullptr,tag,s.queue)||s.queue.country!=s.queue.played||!s.queue.paused)return false;
    std::vector<iron::ConstructionLineTarget> targets;std::string e;
    if(!native_targets(nullptr,s.queue,targets,e))return false;
    iron::ConstructionAddApi api{{nullptr,native_read,nullptr},native_add,native_catalog,native_targets};
    s.seal=iron::construction_add_command(api,std::string("line_targets ")+std::string(tag));
    s.railways.clear();
    for(const auto& line:s.queue.lines){if(line.kind!=iron::GeneralLineKind::railway)continue;
        RailwayRow r;r.handle=line.handle;A data{};int count{},cap{};
        if(!read(line.pointer+0x78,r.from)||!read(line.pointer+0x7c,r.to)||r.from<0||r.to<0||
           !read(line.pointer+0x88,data)||!read(line.pointer+0x90,cap)||!read(line.pointer+0x94,count)||count<2||count>65536||cap<count||cap>65536||!data)return false;
        s.seal+='|'+std::to_string(r.handle)+':'+std::to_string(r.from)+':'+std::to_string(r.to);
        for(int i=0;i<count;++i){int p{};if(!read(data+static_cast<A>(i)*4,p)||p<=0)return false;r.path.push_back(p);s.seal+=','+std::to_string(p);}
        s.railways.push_back(std::move(r));
    }
    return true;
}
std::int64_t aggregate(const RailwaySnapshot& s,int a,int b){std::int64_t n{};for(const auto& r:s.railways)if(r.path==std::vector<int>{a,b}||r.path==std::vector<int>{b,a})n+=r.to;return n;}
std::string rail_error(const char* s){return std::string("{\"ok\":false,\"posted\":false,\"effect_verified\":false,\"error\":\"")+s+"\"}";}
std::string railway_operation(std::string_view payload){
    std::istringstream in{std::string(payload)};std::string verb,tag,extra;in>>verb;
    if(verb=="status")return "{\"ok\":true,\"operation\":\"native_logistics_railway_exp_v2\",\"ready\":false,\"live_validated\":false,\"normal_command_queue\":true,\"scope\":\"own_existing_single_edge_upgrade\",\"completed\":false}";
    in>>tag;if(tag.size()!=3||!std::all_of(tag.begin(),tag.end(),[](char c){return c>='A'&&c<='Z';}))return rail_error("invalid country tag");
    RailwaySnapshot before;if(!rail_snapshot(tag,before))return rail_error("complete paused own queue unavailable");
    if(verb=="railway_cancel_build"||verb=="railway_cancel_post"){
        int expected_date{},expected_count{},from{},to{},a{},b{};std::string handle_text;
        if(!(in>>expected_date>>expected_count>>handle_text>>from>>to>>a>>b)||in>>extra||expected_date!=before.queue.date_raw||expected_count<0||static_cast<size_t>(expected_count)!=before.queue.lines.size()||from<1||to!=from+1||a==b)return rail_error("cancel requires matching one-level railway quote");
        std::uint64_t h{};std::string_view text=handle_text;if(text.starts_with("0x"))text.remove_prefix(2);auto parsed=std::from_chars(text.data(),text.data()+text.size(),h,16);if(text.empty()||parsed.ec!=std::errc{}||parsed.ptr!=text.data()+text.size())return rail_error("invalid complete railway handle");
        auto row=std::find_if(before.railways.begin(),before.railways.end(),[&](const auto& r){return r.handle==h;});
        if(row==before.railways.end()||row->from!=from||row->to!=to||row->path!=std::vector<int>{a,b}||!own_province(a,before.queue.country)||!own_province(b,before.queue.country))return rail_error("cancel railway identity or levels changed");
        auto line=std::find_if(before.queue.lines.begin(),before.queue.lines.end(),[&](const auto& r){return r.handle==h;});if(line==before.queue.lines.end())return rail_error("railway line unavailable");
        using Alloc=void*(__fastcall*)(size_t);using Ctor=void*(__fastcall*)(void*,void*,int);using Can=bool(__fastcall*)(void*,void*);using Destroy=void*(__fastcall*)(void*,unsigned);
        auto command=reinterpret_cast<Alloc>(image+0x25a01dc)(0x38);if(!command)return rail_error("cancel allocation failed");
        auto result=reinterpret_cast<Ctor>(image+0x11cdba0)(command,reinterpret_cast<void*>(line->pointer),-1);
        A address=reinterpret_cast<A>(command),vt{};std::uint64_t copied{};int delta{};auto destroy=reinterpret_cast<Destroy>(image+0xe220f0);
        if(result!=command||!read(address,vt)||vt!=image+0x2a13998||!read(address+0x28,copied)||copied!=h||!read(address+0x30,delta)||delta!=-1){destroy(command,1);return rail_error("normal railway cancellation constructor mismatch");}
        bool can=reinterpret_cast<Can>(image+0x11ee6e0)(command,nullptr);RailwaySnapshot after;bool unchanged=rail_snapshot(tag,after)&&after.seal==before.seal&&own_province(a,before.queue.country)&&own_province(b,before.queue.country);
        bool post=verb=="railway_cancel_post",posted=false,accepted=false;
        if(post&&can&&unchanged){A idler{};using Queue=void*(__fastcall*)(void*);using Post=bool(__fastcall*)(void*,void*,unsigned char);if(!read(image+0x33ddb10,idler)||!idler){destroy(command,1);return rail_error("normal queue unavailable");}auto queue=reinterpret_cast<Queue>(image+0xb8e400)(reinterpret_cast<void*>(idler));if(!queue){destroy(command,1);return rail_error("normal queue unavailable");}posted=true;accepted=reinterpret_cast<Post>(image+0x22c4250)(queue,command,0);}else destroy(command,1);
        std::ostringstream o;o<<"{\"ok\":"<<((can&&unchanged&&(!post||accepted))?"true":"false")<<",\"operation\":\"native_logistics_railway_exp_v2\",\"country\":\""<<tag<<"\",\"date_raw\":"<<expected_date<<",\"handle\":\"0x"<<std::hex<<h<<std::dec<<"\",\"delta\":-1,\"normal_constructor_verified\":true,\"probe_snapshot_unchanged\":"<<(unchanged?"true":"false")<<",\"can_execute\":"<<(can?"true":"false")<<",\"posted\":"<<(posted?"true":"false")<<",\"queue_accepted\":"<<(accepted?"true":"false")<<",\"effect_verified\":false,\"readback_required\":true}";return o.str();
    }
    if(verb=="railway_targets"){
        if(in>>extra)return rail_error("unexpected arguments");std::ostringstream o;
        o<<"{\"ok\":true,\"country\":\""<<tag<<"\",\"date_raw\":"<<before.queue.date_raw<<",\"paused\":true,\"queue_count\":"<<before.queue.lines.size()<<",\"railways\":[";
        bool first=true;for(const auto& r:before.railways){if(!first)o<<',';first=false;o<<"{\"handle\":\"0x"<<std::hex<<r.handle<<std::dec<<"\",\"from_level\":"<<r.from<<",\"to_level\":"<<r.to<<",\"path\":[";for(size_t i=0;i<r.path.size();++i){if(i)o<<',';o<<r.path[i];}o<<"]}";}o<<"],\"railway_targets_complete\":true}";return o.str();
    }
    int date{},count{},a{},b{},expected_level{},target{};std::int64_t expected_aggregate{};
    if(verb!="railway_build"&&verb!="railway_post"&&verb!="railway_quote")return rail_error("expected railway_quote/build/post/targets");
    if(verb=="railway_quote"){
        if(!(in>>a>>b)||in>>extra||a==b||!own_province(a,before.queue.country)||!own_province(b,before.queue.country))return rail_error("requires two owned controlled provinces");
        int level{},reverse{};if(!edge_level(a,b,level)||!edge_level(b,a,reverse)||level!=reverse||level<=0)return rail_error("existing symmetric railway edge unavailable");
        std::ostringstream o;o<<"{\"ok\":true,\"country\":\""<<tag<<"\",\"date_raw\":"<<before.queue.date_raw<<",\"paused\":true,\"queue_count\":"<<before.queue.lines.size()<<",\"province_a\":"<<a<<",\"province_b\":"<<b<<",\"level\":"<<level<<",\"target_level\":"<<level+1<<",\"target_aggregate\":"<<aggregate(before,a,b)<<",\"source\":\"native_CRailwayManager_existing_symmetric_edge\",\"cost\":null,\"completion_time\":null}";return o.str();
    }
    if(!(in>>date>>count>>expected_aggregate>>a>>b>>expected_level>>target)||in>>extra||date!=before.queue.date_raw||count<0||static_cast<size_t>(count)!=before.queue.lines.size()||a==b||expected_level<1||target!=expected_level+1||expected_aggregate<0||aggregate(before,a,b)!=expected_aggregate||!own_province(a,before.queue.country)||!own_province(b,before.queue.country))return rail_error("railway quote or owned identity changed");
    // A queued overlapping edge is already being upgraded; another CBuild can be accepted but no-op.
    for(const auto& r:before.railways)for(size_t i=1;i<r.path.size();++i)if((r.path[i-1]==a&&r.path[i]==b)||(r.path[i-1]==b&&r.path[i]==a))return rail_error("edge already has a queued railway upgrade");
    int level{},reverse{};if(!edge_level(a,b,level)||!edge_level(b,a,reverse)||level!=expected_level||reverse!=expected_level)return rail_error("existing railway level changed");
    int path[2]{a,b};struct Array{int*data;int cap;int size;void*allocator;}array{path,2,2,nullptr};
    using Alloc=void*(__fastcall*)(size_t);using Ctor=void*(__fastcall*)(void*,const int*,void*,int,unsigned char);using Destroy=void*(__fastcall*)(void*,unsigned);using Can=bool(__fastcall*)(void*,void*);
    auto command=reinterpret_cast<Alloc>(image+0x25a01dc)(0x50);if(!command)return rail_error("allocation failed");
    auto returned=reinterpret_cast<Ctor>(image+0x11cd870)(command,&before.queue.country,&array,target,0);
    A addr=reinterpret_cast<A>(command),vt{},copied{};int owner{},n{},a2{},b2{},to{};unsigned char mode{};
    bool verified=returned==command&&read(addr,vt)&&vt==image+0x2a138d8&&read(addr+0x28,owner)&&owner==before.queue.country&&read(addr+0x30,copied)&&copied&&read(addr+0x3c,n)&&n==2&&read(copied,a2)&&a2==a&&read(copied+4,b2)&&b2==b&&read(addr+0x48,to)&&to==target&&read(addr+0x4c,mode)&&mode==0;
    auto destroy=reinterpret_cast<Destroy>(image+0x11d3200);if(!verified){destroy(command,1);return rail_error("normal CBuildRailwayCommand identity mismatch");}
    bool can=reinterpret_cast<Can>(image+0x11ee2e0)(command,nullptr);
    RailwaySnapshot after;bool unchanged=rail_snapshot(tag,after)&&after.seal==before.seal&&own_province(a,before.queue.country)&&own_province(b,before.queue.country)&&edge_level(a,b,level)&&level==expected_level&&edge_level(b,a,reverse)&&reverse==expected_level;
    bool post=verb=="railway_post",accepted=false,posted=false;
    if(post&&can&&unchanged){A idler{};using Queue=void*(__fastcall*)(void*);using Post=bool(__fastcall*)(void*,void*,unsigned char);if(!read(image+0x33ddb10,idler)||!idler){destroy(command,1);return rail_error("normal queue idler unavailable");}auto queue=reinterpret_cast<Queue>(image+0xb8e400)(reinterpret_cast<void*>(idler));if(!queue){destroy(command,1);return rail_error("normal queue unavailable");}posted=true;accepted=reinterpret_cast<Post>(image+0x22c4250)(queue,command,0);}else destroy(command,1);
    std::ostringstream o;o<<"{\"ok\":"<<((can&&unchanged&&(!post||accepted))?"true":"false")<<",\"operation\":\"native_logistics_railway_exp_v2\",\"country\":\""<<tag<<"\",\"date_raw\":"<<date<<",\"province_a\":"<<a<<",\"province_b\":"<<b<<",\"before_level\":"<<expected_level<<",\"target_level\":"<<target<<",\"expected_target_aggregate\":"<<expected_aggregate<<",\"normal_constructor_verified\":true,\"probe_snapshot_unchanged\":"<<(unchanged?"true":"false")<<",\"can_execute\":"<<(can?"true":"false")<<",\"posted\":"<<(posted?"true":"false")<<",\"queue_accepted\":"<<(accepted?"true":"false")<<",\"effect_verified\":false,\"completed\":false,\"cost\":null,\"completion_time\":null}";return o.str();
}
const char* __cdecl railway_callback(A base,const char* payload){static thread_local std::string r;r=base==image?railway_operation(payload?payload:""):rail_error("image mismatch");return r.c_str();}
DWORD WINAPI railway_initialize(void*){
    image=reinterpret_cast<A>(GetModuleHandleW(nullptr));auto bridge=GetModuleHandleW(L"iron_bridge.dll");auto add=bridge?reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(bridge,"IronRegisterOperation")):nullptr;if(!add)return 11;
    wchar_t path[32768]{};if(!GetModuleFileNameW(nullptr,path,32768)||iron::sidecar::hash_file(path)!="bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037")return 12;
    if(!iron::sidecar::pin(image,0x11cdba0,"48895c241048894c2408574883ec30418bf8")||
       !iron::sidecar::pin(image,0x11ee6e0,"4883c128e917e4ffff")||
       !iron::sidecar::pin(image,0x11df815,"488bc8e8c3448b00837b4800")||
       !iron::sidecar::pin(image,0x1a93ce0,"448b417c4403c28b51784489417c")||
       !iron::sidecar::pin(image,0x11cd870,"48895c241048896c2418488974242048894c240857415641574883ec30")||
       !iron::sidecar::pin(image,0x11ee2e0,"837928007f0332c0c3488d51304883c128e9")||
       !iron::sidecar::pin(image,0x11d3200,"48895c2408574883ec208bfa488bd9488b5130")||
       !iron::sidecar::pin(image,0x157b2d7,"4c8b72080f1f4400004d631a")||
       !iron::sidecar::pin(image,0x1a96145,"44897e78896e7c")||
       !iron::sidecar::pin(image,0x2284870,"4883ec288b013d681200007624")||
       !iron::sidecar::pin(image,0x11632b0,"40534883ec204c8b81e0010000488bda488b89d8010000e8")||
       !iron::sidecar::pin(image,0xb8e400,"488b8930050000488b0148ffa088000000")||
       !iron::sidecar::pin(image,0x22c4250,"48895c2408555657488dac2470ffffff4881ec9001000048"))return 13;
    return add("native_logistics_railway_exp_v2",railway_callback);
}
}
BOOL WINAPI DllMain(HINSTANCE module,DWORD reason,LPVOID){if(reason==DLL_PROCESS_ATTACH){DisableThreadLibraryCalls(module);auto t=CreateThread(nullptr,0,railway_initialize,nullptr,0,nullptr);if(!t)return FALSE;CloseHandle(t);}return TRUE;}

