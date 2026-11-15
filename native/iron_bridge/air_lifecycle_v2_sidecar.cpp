#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <bcrypt.h>
#include <array>
#include <charconv>
#include <cstring>
#include <fstream>
#include <iomanip>
#include <sstream>
#include <vector>
#include "bridge_api.h"
#include "sidecar_pins.hpp"

namespace {
constexpr char game_hash[] = "bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037";
std::uintptr_t registered_image{};
template<class T> bool read(std::uintptr_t p, T& value) {
    SIZE_T got{};
    return ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(p), &value, sizeof(value), &got) && got == sizeof(value);
}
std::string error(const char* message) { return std::string("{\"ok\":false,\"error\":\"") + message + "\"}"; }
std::vector<std::string_view> words(std::string_view text) {
    std::vector<std::string_view> out;
    while (!text.empty()) {
        const auto p = text.find_first_not_of(" \r\n\t"); if (p == text.npos) break;
        text.remove_prefix(p); const auto n = text.find_first_of(" \r\n\t"); out.push_back(text.substr(0, n));
        if (n == text.npos) break; text.remove_prefix(n);
    }
    return out;
}
bool number(std::string_view text, unsigned& out) {
    const auto result = std::from_chars(text.data(), text.data() + text.size(), out);
    return result.ec == std::errc{} && result.ptr == text.data() + text.size();
}
bool array(std::uintptr_t address, std::vector<std::uintptr_t>& out) {
    std::uintptr_t data{}; int capacity{}, count{};
    if (!read(address, data) || !read(address + 8, capacity) || !read(address + 12, count) || count < 0 ||
        count > 200000 || capacity < count || capacity > 1000000 || (count && !data)) return false;
    out.resize(count); SIZE_T got{};
    return !count || (ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(data), out.data(), out.size() * 8, &got) && got == out.size() * 8);
}
bool typed(std::uintptr_t image, std::uintptr_t pointer, std::uintptr_t vtable) {
    std::uintptr_t actual{}; return pointer && read(pointer, actual) && actual == image + vtable;
}
struct Country { std::uintptr_t state{}, pointer{}; int index{}, played{}; };
bool country(std::uintptr_t image, std::string_view tag, Country& result) {
    if (tag.size() != 3) return false;
    for (char c : tag) if (c < 'A' || c > 'Z') return false;
    struct NativeString { char text[16]; std::uint64_t size, capacity; } name{};
    memcpy(name.text, tag.data(), 3); name.size = 3; name.capacity = 15;
    alignas(8) std::array<unsigned char, 16> native_tag{};
    using Parse = void* (__fastcall*)(void*, const NativeString*);
    using Lookup = void* (__fastcall*)(const void*);
    reinterpret_cast<Parse>(image + 0x1168ae0)(native_tag.data(), &name);
    memcpy(&result.index, native_tag.data(), 4);
    std::vector<std::uintptr_t> table;
    if (result.index <= 0 || !read(image + 0x33dd6b0, result.state) || !result.state ||
        !read(result.state + 0x520, result.played) || !array(result.state + 0x310, table) ||
        static_cast<std::size_t>(result.index) >= table.size()) return false;
    result.pointer = table[result.index];
    const auto native = reinterpret_cast<std::uintptr_t>(reinterpret_cast<Lookup>(image + 0xc07690)(native_tag.data()));
    int actual{};
    return native == result.pointer && typed(image, native, 0x2864730) && read(native + 8, actual) && actual == result.index;
}
struct Wing { std::uintptr_t pointer{},pool{}; std::uint64_t handle{},base{},destination{}; unsigned day{},intensity{},split_basis{}; };
bool wings(std::uintptr_t image,const Country& owner,std::vector<Wing>& out) {
    std::uintptr_t manager{}; std::vector<std::uintptr_t> countries,pools;
    if (!read(owner.state+0x690,manager)||!typed(image,manager,0x29d5218)||!array(manager+0x30,countries)||static_cast<std::size_t>(owner.index)>=countries.size()) return false;
    auto strategic=countries[owner.index]; if (!strategic) return true;
    if (!typed(image,strategic,0x29d50f8)||!array(strategic+0x58,pools)) return false;
    for(auto pool:pools) { std::uintptr_t actual{}; std::vector<std::uintptr_t> members; std::uint64_t base{};
        if(!typed(image,pool,0x29f77d8)||!read(pool+0x40,actual)||actual!=strategic||!read(pool+0x18,base)||!array(pool+0x28,members))return false;
        for(auto p:members) { Wing w;w.pointer=p;w.pool=pool;w.base=base; unsigned char day{};
            if(!typed(image,p,0x29f7748)||!read(p+0x18,w.handle)||!w.handle||!read(p+0x38,actual)||actual!=pool||!read(p+0xa8,day)||!read(p+0xac,w.intensity)||!read(p+0x48,w.destination)||!read(p+0x7c,w.split_basis))return false;
            w.day=day;out.push_back(w);
        }
    }return true;
}
struct Base {std::uintptr_t pointer{};std::uint64_t handle{};unsigned region{},kind{};};
bool bases(std::uintptr_t image,const Country& owner,std::vector<Base>& out) {
    std::uintptr_t manager{};std::vector<std::uintptr_t> table;
    if(!read(owner.state+0x690,manager)||!typed(image,manager,0x29d5218)||!array(manager+0x90,table))return false;
    for(std::size_t i=0;i<table.size();++i) {auto p=table[i];if(!p)continue;Base b;b.pointer=p;std::uintptr_t region{};
        if(!typed(image,p,0x29d50a0)||!read(p+8,b.handle)||!b.handle||!read(p+0x68,region)||!typed(image,region,0x29b4d58)||!read(region+0x58,b.region)||b.region!=i||!read(p+0x7c,b.kind)||b.kind!=0)return false;
        out.push_back(b);
    }return true;
}
bool handle(std::string_view s,std::uint64_t& n) {if(s.starts_with("0x"))s.remove_prefix(2);else return false;auto r=std::from_chars(s.data(),s.data()+s.size(),n,16);return !s.empty()&&r.ec==std::errc{}&&r.ptr==s.data()+s.size();}
void wing_json(std::ostringstream& out,const Wing& w) {out<<"{\"handle\":\"0x"<<std::hex<<w.handle<<"\",\"base_handle\":\"0x"<<w.base<<"\",\"destination_handle\":\"0x"<<w.destination<<std::dec<<"\",\"daynight\":"<<w.day<<",\"intensity\":"<<w.intensity<<",\"split_basis\":"<<w.split_basis<<'}';}
std::string base_diagnostic(std::uintptr_t image,const Country& owner) {
    std::uintptr_t manager{};std::vector<std::uintptr_t> table;if(!read(owner.state+0x690,manager)||!typed(image,manager,0x29d5218)||!array(manager+0x90,table))return error("base table unavailable");
    std::ostringstream out;out<<"{\"ok\":true,\"catalog_kind\":\"state_indexed_ground_air_bases\",\"rows\":[";bool first=true;
    for(std::size_t i=0;i<table.size();++i){if(!table[i])continue;auto p=table[i];std::uintptr_t vt{},location{},lv{};std::uint64_t h{};unsigned id{},kind{};
        bool b=read(p,vt)&&read(p+8,h)&&read(p+0x68,location)&&read(p+0x7c,kind);bool l=location&&read(location,lv)&&read(location+0x58,id);
        if(!first)out<<',';first=false;out<<"{\"slot\":"<<i<<",\"base_fields_read\":"<<(b?"true":"false")<<",\"base_typed\":"<<(vt==image+0x29d50a0?"true":"false")<<",\"handle\":\"0x"<<std::hex<<h<<std::dec<<"\",\"kind\":"<<kind<<",\"location_fields_read\":"<<(l?"true":"false")<<",\"location_vtable_rva\":"<<(lv>=image&&lv<image+0x4000000?lv-image:0)<<",\"location_id\":"<<id<<'}';
    }out<<"]}";return out.str();
}
bool handles(std::string_view s,std::vector<std::uint64_t>& out){if(s=="-")return true;while(!s.empty()){auto n=s.find(',');std::uint64_t h{};if(!handle(s.substr(0,n),h)||!h)return false;for(auto prior:out)if(prior==h)return false;out.push_back(h);if(n==s.npos)return true;s.remove_prefix(n+1);}return false;}
std::string lifecycle(std::uintptr_t image,const Country& owner,const std::vector<Wing>& rows,const std::vector<std::string_view>& a){bool split=a[0].ends_with("split"),post=a[0].starts_with("post_");if(a.size()!=(split?8u:7u))return error("invalid air lifecycle payload");unsigned date{},current{},expected{};std::uint64_t base{},wh{};std::vector<std::uint64_t> inventory,selection;
 if(!number(a[2],date)||!read(owner.state+0x468,current)||date!=current)return error("game date changed");if(owner.index!=owner.played)return error("operation requires current played country");if(!handles(a[3],inventory)||inventory.size()!=rows.size())return error("owned wing inventory changed");for(std::size_t i=0;i<rows.size();++i)if(rows[i].handle!=inventory[i])return error("owned wing inventory changed");
 if(!handle(a[4],base))return error("invalid expected base");if(split){if(!handle(a[5],wh)||!number(a[6],expected)||a[7]!="half")return error("invalid split intent");selection.push_back(wh);}else if(!handles(a[5],selection)||selection.size()<2||a[6]!="normal")return error("merge requires unique selected wing handles");
 std::vector<const Wing*> chosen;std::uintptr_t pool{};for(auto h:selection){const Wing* found{};for(auto& w:rows)if(w.handle==h){if(found)return error("ambiguous wing handle");found=&w;}if(!found)return error("selected wing is not owned");if(found->base!=base)return error("selected wing base changed");if(pool&&pool!=found->pool)return error("merge requires same native equipment pool");pool=found->pool;chosen.push_back(found);}if(split&&chosen[0]->split_basis!=expected)return error("split basis changed");
 std::uintptr_t idler{};unsigned char paused{};if(!read(image+0x33ddb10,idler)||!typed(image,idler,0x29e58d8)||!read(idler+0x6c1,paused)||paused!=1)return error("operation requires paused game");using Allocate=void*(__fastcall*)(std::size_t);using Queue=void*(__fastcall*)(void*);using Destroy=void*(__fastcall*)(void*,unsigned);using Can=bool(__fastcall*)(void*,void*);using Post=bool(__fastcall*)(void*,void*,unsigned char);auto queue=reinterpret_cast<Queue>(image+0xb8e400)(reinterpret_cast<void*>(idler));if(!queue)return error("queue unavailable");auto command=reinterpret_cast<Allocate>(image+0x25a01dc)(split?0x38:0x40);if(!command)return error("allocation failed");
 unsigned half=split?expected/2:0;if(split){using Ctor=void*(__fastcall*)(void*,void*,int);reinterpret_cast<Ctor>(image+0x19ccc90)(command,reinterpret_cast<void*>(chosen[0]->pointer),static_cast<int>(half));}else{struct NativeArray{std::uintptr_t data;int capacity,count;std::uintptr_t allocator;};NativeArray input{};using Init=void*(__fastcall*)(void*);using Append=void*(__fastcall*)(void*,const std::uintptr_t*);using Ctor=void*(__fastcall*)(void*,void*);reinterpret_cast<Init>(image+0x11f6f0)(&input);for(auto w:chosen)reinterpret_cast<Append>(image+0x1e25c0)(&input,&w->pointer);reinterpret_cast<Ctor>(image+0x19cc800)(command,&input);}
 auto c=reinterpret_cast<std::uintptr_t>(command);std::uintptr_t vt{},data{};std::uint64_t h{};unsigned value{},count{};bool verified=read(c,vt)&&vt==image+(split?0x2a96e28:0x2a96ee8);if(split)verified=verified&&read(c+0x28,h)&&h==wh&&read(c+0x30,value)&&value==half;else{verified=verified&&read(c+0x28,data)&&data&&read(c+0x34,count)&&count==chosen.size();for(std::size_t i=0;verified&&i<chosen.size();++i)verified=read(data+i*8,h)&&h==chosen[i]->handle;}
 auto destroy=image+(split?0xe220f0:0x13e0570);if(!verified){reinterpret_cast<Destroy>(destroy)(command,1);return error("lifecycle constructed fields failed verification");}bool can=reinterpret_cast<Can>(image+(split?0x19d4c40:0x19d46f0))(command,nullptr),accepted=false;if(post&&can)accepted=reinterpret_cast<Post>(image+0x22c4250)(queue,command,0);else reinterpret_cast<Destroy>(destroy)(command,1);std::ostringstream o;o<<"{\"ok\":"<<(!post||accepted?"true":"false")<<",\"constructed_verified\":true,\"can_execute\":"<<(can?"true":"false")<<",\"posted\":"<<(post&&can?"true":"false")<<",\"queue_accepted\":"<<(accepted?"true":"false")<<",\"scope\":\"same_equipment_pool\",\"effect_status\":\"unknown\",\"cost_status\":\"unknown\",\"before_inventory\":[";for(std::size_t i=0;i<rows.size();++i){if(i)o<<',';wing_json(o,rows[i]);}o<<"]}";return o.str();}
std::string operation(std::uintptr_t image,std::string_view payload) {
    auto a=words(payload);if(a.size()==1&&a[0]=="status")return "{\"ok\":true,\"operation\":\"native_air_lifecycle_v2\",\"ready\":true,\"abi_ready\":true,\"live_validated\":true,\"experimental\":false,\"normal_command_queue\":true,\"air_split_half\":true,\"air_same_pool_consolidate\":true,\"same_date_save_inventory_verification_required\":true}";if(a.size()<2)return error("expected list, bases, build_daynight, post_daynight, build_intensity, post_intensity, build_transfer or post_transfer");
    Country owner;if(!country(image,a[1],owner))return error("country resolver failed");
    if(a[0]=="bases_diag") {if(a.size()!=2)return error("bases_diag takes only country");return base_diagnostic(image,owner);}
    if(a[0]=="bases") {if(a.size()!=2)return error("bases takes only country");std::vector<Base> rows;if(!bases(image,owner,rows))return error("ground air base catalog validation failed");std::ostringstream out;out<<"{\"ok\":true,\"bases\":[";for(std::size_t i=0;i<rows.size();++i){if(i)out<<',';out<<"{\"handle\":\"0x"<<std::hex<<rows[i].handle<<std::dec<<"\",\"state_id\":"<<rows[i].region<<",\"kind\":\"ground\"}";}out<<"]}";return out.str();}
    std::vector<Wing> rows;if(!wings(image,owner,rows))return error("owned air wing validation failed");
    if(a[0]=="build_split"||a[0]=="post_split"||a[0]=="build_merge"||a[0]=="post_merge")return lifecycle(image,owner,rows,a);
    if(a[0]=="list") {unsigned date_raw{};std::uintptr_t clock{};unsigned char paused{};if(!read(owner.state+0x468,date_raw)||!read(image+0x33ddb10,clock)||!typed(image,clock,0x29e58d8)||!read(clock+0x6c1,paused)||paused!=1)return error("list requires paused native clock");if(a.size()!=2)return error("list takes only country");std::ostringstream out;out<<"{\"ok\":true,\"country\":\""<<a[1]<<"\",\"date_raw\":"<<date_raw<<",\"paused\":true,\"played\":"<<(owner.index==owner.played?"true":"false")<<",\"wings\":[";for(std::size_t i=0;i<rows.size();++i){if(i)out<<',';wing_json(out,rows[i]);}out<<"]}";return out.str();}
    bool post=a[0].starts_with("post_");bool build=a[0].starts_with("build_");auto kind=a[0].substr(post?5:6);
    bool transfer=kind=="transfer",day=kind=="daynight",intensity=kind=="intensity";
    if((!post&&!build)||(!transfer&&!day&&!intensity)||a.size()!=(transfer?8u:7u))return error("invalid air operation payload");
    unsigned date{};std::uint64_t wing_handle{},expected_base{},expected_destination{},target_base{};unsigned expected{},target{};
    if(!number(a[2],date)||!handle(a[3],wing_handle)||!handle(a[4],expected_base))return error("invalid date or handles");
    unsigned current_date{};if(!read(owner.state+0x468,current_date)||current_date!=date)return error("game date changed");
    if(owner.index!=owner.played)return error("operation requires current played country");
    const Wing* selected{};for(auto& w:rows)if(w.handle==wing_handle){if(selected)return error("ambiguous wing handle");selected=&w;}
    if(!selected)return error("wing handle is not owned by country");if(selected->base!=expected_base)return error("wing base changed");
    const Base* destination{};std::vector<Base> catalog;
    if(transfer) {if(!handle(a[5],expected_destination)||!handle(a[6],target_base)||a[7]!="normal")return error("invalid transfer target or mode");
        if(selected->destination!=expected_destination)return error("wing destination changed");
        if(!bases(image,owner,catalog))return error("ground air base catalog validation failed");for(auto& b:catalog)if(b.handle==target_base){if(destination)return error("ambiguous base handle");destination=&b;}if(!destination)return error("target is not a registered ground air base");
    }else {if(!number(a[5],expected)||!number(a[6],target)||target>2)return error("invalid expected or target setting");if((day?selected->day:selected->intensity)!=expected)return error("wing setting changed");}
    std::uintptr_t idler{};unsigned char paused{};if(!read(image+0x33ddb10,idler)||!typed(image,idler,0x29e58d8)||!read(idler+0x6c1,paused)||paused!=1)return error("operation requires paused game");
    using Allocate=void*(__fastcall*)(std::size_t);using Queue=void*(__fastcall*)(void*);using Destroy=void*(__fastcall*)(void*,unsigned);using Can=bool(__fastcall*)(void*,void*);using Post=bool(__fastcall*)(void*,void*,unsigned char);
    auto queue=reinterpret_cast<Queue>(image+0xb8e400)(reinterpret_cast<void*>(idler));if(!queue)return error("command queue unavailable");
    auto command=reinterpret_cast<Allocate>(image+0x25a01dc)(transfer?0x48:0x38);if(!command)return error("game allocator returned null");
    if(transfer){using Ctor=void*(__fastcall*)(void*,void*,void*,unsigned char,void*,int);reinterpret_cast<Ctor>(image+0x19cccf0)(command,reinterpret_cast<void*>(selected->pointer),reinterpret_cast<void*>(destination->pointer),0,nullptr,0);}
    else {using Ctor=void*(__fastcall*)(void*,void*,int);reinterpret_cast<Ctor>(image+(day?0x19cc880:0x19cc7a0))(command,reinterpret_cast<void*>(selected->pointer),static_cast<int>(target));}
    auto c=reinterpret_cast<std::uintptr_t>(command);std::uintptr_t vt{};std::uint64_t wh{},bh{};unsigned value{},extra1{},extra2{};unsigned char f1{},f2{};
    bool verified=read(c,vt)&&vt==image+(transfer?0x2a96ca8:day?0x2a97128:0x2a971e8)&&read(c+0x28,wh)&&wh==selected->handle;
    if(transfer)verified=verified&&read(c+0x30,bh)&&bh==target_base&&read(c+0x38,f1)&&!f1&&read(c+0x39,f2)&&!f2&&read(c+0x3c,extra1)&&!extra1&&read(c+0x40,extra2)&&!extra2;
    else verified=verified&&read(c+0x30,value)&&value==target;
    const auto destroy=image+(transfer?0xe220c0:0xe220f0);if(!verified){reinterpret_cast<Destroy>(destroy)(command,1);return error("constructed command field verification failed");}
    bool can=reinterpret_cast<Can>(image+(transfer?0x19d4cc0:0x19d46d0))(command,nullptr),accepted=false;
    if(post&&can)accepted=reinterpret_cast<Post>(image+0x22c4250)(queue,command,0);else reinterpret_cast<Destroy>(destroy)(command,1);
    std::ostringstream out;out<<"{\"ok\":"<<(!post||accepted?"true":"false")<<",\"constructed_verified\":true,\"can_execute\":"<<(can?"true":"false")<<",\"posted\":"<<(post&&can?"true":"false")<<",\"queue_accepted\":"<<(accepted?"true":"false")<<",\"scope\":\"wing\",\"effect_status\":\"unknown\",\"cost_status\":\"unknown\",\"before\":";wing_json(out,*selected);
    if(transfer)out<<",\"target_base_handle\":\"0x"<<std::hex<<target_base<<std::dec<<'\"';else out<<",\"target\":"<<target;out<<'}';return out.str();
}
const char* __cdecl callback(std::uintptr_t image,const char* payload) {static thread_local std::string result;result=image==registered_image?operation(image,payload):error("image base mismatch");return result.c_str();}
DWORD WINAPI initialize(void*) {registered_image=reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr));auto bridge=GetModuleHandleW(L"iron_bridge.dll");auto add=bridge?reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(bridge,"IronRegisterOperation")):nullptr;if(!add)return 11;wchar_t path[32768]{};if(!GetModuleFileNameW(nullptr,path,32768)||iron::sidecar::hash_file(path)!=game_hash)return 12;return add("native_air_lifecycle_v2",callback);}
}
#ifndef IRON_AIR_OPERATIONS_TEST_HOST
BOOL WINAPI DllMain(HINSTANCE module,DWORD reason,LPVOID) {if(reason==DLL_PROCESS_ATTACH){DisableThreadLibraryCalls(module);auto thread=CreateThread(nullptr,0,initialize,nullptr,0,nullptr);if(!thread)return FALSE;CloseHandle(thread);}return TRUE;}
#endif
