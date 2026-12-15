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
#include "air_v6_inventory.hpp"
#include "bridge_api.h"
#include "game_build.hpp"
#include "sidecar_pins.hpp"

namespace {
std::uintptr_t registered_image{};
using namespace iron::air_v6_inventory;
bool stock_capacity_supported{};
#include "air_base_load_impl.hpp"
std::string base_diagnostic(std::uintptr_t image,const Country& owner) {
    std::uintptr_t manager{};std::vector<std::uintptr_t> table;if(!read(owner.state+0x690,manager)||!typed(image,manager,0x29d5218)||!array(manager+0x90,table))return error("base table unavailable");
    std::ostringstream out;out<<"{\"ok\":true,\"catalog_kind\":\"state_indexed_ground_air_bases\",\"rows\":[";bool first=true;
    for(std::size_t i=0;i<table.size();++i){if(!table[i])continue;auto p=table[i];std::uintptr_t vt{},location{},lv{};std::uint64_t h{};unsigned id{},kind{};
        bool b=read(p,vt)&&read(p+8,h)&&read(p+0x68,location)&&read(p+0x7c,kind);bool l=location&&read(location,lv)&&read(location+0x58,id);
        if(!first)out<<',';first=false;out<<"{\"slot\":"<<i<<",\"base_fields_read\":"<<(b?"true":"false")<<",\"base_typed\":"<<(vt==image+0x29d50a0?"true":"false")<<",\"handle\":\"0x"<<std::hex<<h<<std::dec<<"\",\"kind\":"<<kind<<",\"location_fields_read\":"<<(l?"true":"false")<<",\"location_vtable_rva\":"<<(lv>=image&&lv<image+0x4000000?lv-image:0)<<",\"location_id\":"<<id<<'}';
    }out<<"]}";return out.str();
}
std::string operation(std::uintptr_t image,std::string_view payload) {
    auto a=words(payload);if(a.size()==1&&a[0]=="status")return std::string("{\"ok\":true,\"operation\":\"native_air_operations_v6\",\"ready\":true,\"abi_ready\":true,\"live_validated\":true,\"experimental\":false,\"normal_command_queue\":true,\"air_period_set\":true,\"air_intensity_set\":false,\"air_base_transfer\":true,\"transfer_order_live_validated\":true,\"transfer_arrival_live_validated\":true,\"in_transit_cancel\":false")+(stock_capacity_supported ? ",\"air_base_load\":true}" : "}");if(a.size()<2)return error("expected list, bases, build_daynight, post_daynight, build_intensity, post_intensity, build_transfer or post_transfer");
    Country owner;if(!country(image,a[1],owner))return error("country resolver failed");
    if(a[0]=="bases_diag") {if(a.size()!=2)return error("bases_diag takes only country");return base_diagnostic(image,owner);}
    if(a[0]=="bases") {if(a.size()!=2)return error("bases takes only country");std::vector<Base> rows;if(!bases(image,owner,rows))return error("ground air base catalog validation failed");std::ostringstream out;out<<"{\"ok\":true,\"bases\":[";for(std::size_t i=0;i<rows.size();++i){if(i)out<<',';out<<"{\"handle\":\"0x"<<std::hex<<rows[i].handle<<std::dec<<"\",\"state_id\":"<<rows[i].region<<",\"kind\":\"ground\"}";}out<<"]}";return out.str();}
    std::vector<Wing> rows;if(!wings(image,owner,rows))return error("owned air wing validation failed");
    if (a[0]=="base_load") {
        unsigned date{};
        if (!stock_capacity_supported || a.size()!=3 || !number(a[2],date)) return error("original airport load unavailable");
        return airport_catalogue(image,owner,a[1],date,rows);
    }
    if(a[0]=="list") {unsigned date_raw{};std::uintptr_t clock{};unsigned char paused{};if(!read(owner.state+0x468,date_raw)||!read(image+0x33ddb10,clock)||!typed(image,clock,0x29e58d8)||!read(clock+0x6c1,paused)||paused!=1)return error("list requires paused native clock");if(a.size()!=2)return error("list takes only country");std::ostringstream out;out<<"{\"ok\":true,\"operation\":\"native_air_operations_v6\",\"country\":\""<<a[1]<<"\",\"date_raw\":"<<date_raw<<",\"paused\":true,\"played\":"<<(owner.index==owner.played?"true":"false")<<",\"wings\":[";for(std::size_t i=0;i<rows.size();++i){if(i)out<<',';wing_json(out,rows[i]);}out<<"]}";return out.str();}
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
    AirportLoad destination_load;
    if(transfer) {if(!handle(a[5],expected_destination)||!handle(a[6],target_base)||a[7]!="normal")return error("invalid transfer target or mode");
        if(selected->destination!=expected_destination)return error("wing destination changed");
        if(!bases(image,owner,catalog))return error("ground air base catalog validation failed");for(auto& b:catalog)if(b.handle==target_base){if(destination)return error("ambiguous base handle");destination=&b;}if(!destination)return error("target is not a registered ground air base");
        if (stock_capacity_supported && !airport_load(image,owner,*destination,rows,destination_load))
            return error("original target airport load changed");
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
    if (transfer) {
        out << ",\"target_base_handle\":\"0x" << std::hex << target_base << std::dec << '\"';
        if (stock_capacity_supported && destination_load.controlled) {
            out << ",\"target_airport_load\":";
            airport_json(out,*destination,destination_load);
        }
    } else out << ",\"target\":" << target;
    out << '}';
    return out.str();
}
const char* __cdecl callback(std::uintptr_t image,const char* payload) {static thread_local std::string result;result=image==registered_image?operation(image,payload):error("image base mismatch");return result.c_str();}
bool air_abi_matches(std::uintptr_t image) {
    using iron::sidecar::pin;
    constexpr std::uintptr_t can_slot = 9 * sizeof(std::uintptr_t);
    return pin(image, 0x1168ae0, "40534883ec50488bd9488d4c2430e8dd6efbfe90488d4c24")
        && pin(image, 0xc07690, "48895c2410574883ec30803d707fa80200488bd90f84dd00")
        && pin(image, 0xb8e400, "488b8930050000488b0148ffa0880000")
        && pin(image, 0x25a01dc, "40534883ec20488bd9eb0f488bcbe89dea040085c0741348")
        && pin(image, 0x22c4250, "48895c2408555657488dac2470ffffff4881ec9001000048")
        && pin(image, 0x19cccf0, "48895c241048894c24085556574883ec30410fb6e9498bf0")
        && pin(image, 0x19d4cc0, "48895c24084889742410574883ec20488bf14883c128e835")
        && pin(image, 0xe220c0, "40534883ec20488d05d3d39701488bd9488901f6c201740a")
        && pin(image, 0x19cc880, "48895c241048894c2408574883ec20418bd8488bf9c64108")
        && pin(image, 0x19cc7a0, "48895c241048894c2408574883ec20418bd8488bf9c64108")
        && pin(image, 0x19d46d0, "4883ec284883c128e8338081ff84c00f95c04883c428c3cc")
        && pin(image, 0xe220f0, "40534883ec20488d05a3d39701488bd9488901f6c201740a")
        && typed(image, image + 0x2a96ca8, 0xe220c0)
        && typed(image, image + 0x2a96ca8 + can_slot, 0x19d4cc0)
        && typed(image, image + 0x2a97128, 0xe220f0)
        && typed(image, image + 0x2a97128 + can_slot, 0x19d46d0)
        && typed(image, image + 0x2a971e8, 0xe220f0)
        && typed(image, image + 0x2a971e8 + can_slot, 0x19d46d0);
}
DWORD WINAPI initialize(void*) {
    registered_image = reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr));
    const auto bridge = GetModuleHandleW(L"iron_bridge.dll");
    const auto add = bridge ? reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(bridge, "IronRegisterOperation")) : nullptr;
    if (!add) return 11;
    wchar_t path[32768]{};
    if (!GetModuleFileNameW(nullptr, path, 32768)) return 12;
    const auto build = iron::game_build::identify(iron::sidecar::hash_file(path));
    if (build != &iron::game_build::v1_19_4_2 && build != &iron::game_build::v1_19_5_0) return 12;
    if (build == &iron::game_build::v1_19_5_0) {
        if (!air_abi_matches(registered_image) || !air_capacity_pins(registered_image)) return 13;
        stock_capacity_supported = true;
    }
    return add("native_air_operations_v6", callback);
}
}
#ifndef IRON_AIR_OPERATIONS_TEST_HOST
BOOL WINAPI DllMain(HINSTANCE module,DWORD reason,LPVOID) {if(reason==DLL_PROCESS_ATTACH){DisableThreadLibraryCalls(module);auto thread=CreateThread(nullptr,0,initialize,nullptr,0,nullptr);if(!thread)return FALSE;CloseHandle(thread);}return TRUE;}
#endif
