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
#include "bridge_api.h"
#include "sidecar_pins.hpp"

namespace iron::visible_contacts {
using Address=std::uintptr_t;
constexpr char Operation[]="native_visible_contacts_v1";
Address registered_image{};
template<class T> bool read(Address a,T& v) {
    SIZE_T size{};
    return ReadProcessMemory(GetCurrentProcess(),reinterpret_cast<void*>(a),&v,sizeof(v),&size)&&size==sizeof(v);
}
template<class T> T engine(Address image,Address rva){return reinterpret_cast<T>(image+rva);}
bool pins(Address image) {
    using iron::sidecar::pin;
    return pin(image,0x1168ae0,"40534883ec50488bd9488d4c2430e8dd") &&
           pin(image,0xc07690,"48895c2410574883ec30803d707fa802") &&
           pin(image,0x2b6270,"488b8930050000e96495ecff") &&
           pin(image,0x17f7e0,"488b8170030000c3") &&
           pin(image,0x16b2eb0,"405355564883ec30803debabd20100488be90f84b102") &&
           pin(image,0x16b30a8,"488bcd4c8bb0f0060000e8392d5aff84c0740a488bcd") &&
           pin(image,0x195fa72,"488bcbe83634d5ff3cfa0f82c30200008b430885c00f") &&
           pin(image,0xc55df0,"48895c2410574883ec2083b90c020000000fb6fa488b") &&
           pin(image,0xc52e90,"40574883ec3083b90c02000000488bf90f8e1a010000");
}
std::string error(const char* why){return std::string("{\"ok\":false,\"error\":\"")+why+"\"}";}
bool number(std::string_view v,int& n){
    const auto p=std::from_chars(v.data(),v.data()+v.size(),n);
    return p.ec==std::errc{}&&p.ptr==v.data()+v.size()&&n>0;
}
std::vector<std::string_view> fields(std::string_view v) {
    std::vector<std::string_view> out;
    while(!v.empty()) {
        const auto nonspace=v.find_first_not_of(" \t");
        if(nonspace==v.npos)break;
        v.remove_prefix(nonspace);
        const auto at=v.find_first_of(" \t");
        out.push_back(v.substr(0,at));
        if(at==v.npos)break;
        v.remove_prefix(at);
    }
    return out;
}
struct Vector { Address data{}; int capacity{},count{}; };
bool vector(Address p,Vector& v,int limit) {
    return read(p,v)&&v.count>=0&&v.count<=v.capacity&&v.capacity<=limit&&(!v.count||v.data);
}
bool typed(Address p,Address vtable) {
    Address type{};
    return p&&read(p,type)&&type==vtable;
}

bool frozen(Address image,Address state,Address idler,int date,int actor) {
    Address active{},ui{},clock{};
    int played{},now{};
    unsigned char paused{};
    return read(image+0x33dd6b0,active)&&active==state&&read(image+0x33ddb08,ui)&&ui==idler
        &&read(image+0x33ddb10,clock)&&clock==idler&&read(idler+0x6c1,paused)&&paused==1
        &&read(state+0x468,now)&&now==date&&read(state+0x520,played)&&played==actor;
}
struct Fog { Address map{},cache{},bytes{}; };
bool actor_fog(Address image,Address idler,int actor,int province_count,int province,Fog& fog,unsigned char& shade) {
    Address context{};
    int count{},viewer{};
    unsigned char enabled{},debug{};
    return read(image+0x33ddaaa,enabled)&&enabled==1&&read(image+0x33dda92,debug)&&debug==0
        &&read(idler+0x530,context)&&context&&read(context+0x370,fog.map)&&typed(fog.map,image+0x29c7b48)
        &&read(fog.map+0x6f0,fog.cache)&&fog.cache&&read(fog.cache,fog.bytes)&&fog.bytes
        &&read(fog.cache+0x10,count)&&province<count&&count<=province_count
        &&read(fog.cache+0x14,viewer)&&viewer==actor&&read(fog.bytes+static_cast<Address>(province),shade);
}

struct TagText { char text[16]{}; std::uint64_t size{3},capacity{15}; };
std::string operation(Address image,std::string_view wire) {
    const auto a=fields(wire);
    int date{},id{};
    if(a.size()!=4||a[0]!="province"||a[1].size()!=3||a[1].find_first_not_of("ABCDEFGHIJKLMNOPQRSTUVWXYZ")!=a[1].npos
           ||!number(a[2],date)||!number(a[3],id))return error("expected province TAG date_raw province_id");
    if(!pins(image))return error("visible contact PE witnesses mismatch");

    using Parse=void*(__fastcall*)(void*,const TagText*);
    using Lookup=void*(__fastcall*)(const void*);
    TagText label;
    alignas(8) std::array<unsigned char,16> tag{};
    std::memcpy(label.text,a[1].data(),3);
    if(engine<Parse>(image,0x1168ae0)(tag.data(),&label)!=tag.data())return error("country lookup failed");
    int actor{},verified{};
    std::memcpy(&actor,tag.data(),4);
    Address state{},idler{},own{},province{};
    Vector countries,provinces;
    if(actor<=0||!read(image+0x33dd6b0,state)||!state||!read(image+0x33ddb08,idler)
        ||!typed(idler,image+0x29e58d8)||!frozen(image,state,idler,date,actor)
        ||!vector(state+0x310,countries,10000)||actor>=countries.count
        ||!read(countries.data+static_cast<Address>(actor)*8,own)||!typed(own,image+0x2864730)
        ||!read(own+8,verified)||verified!=actor||engine<Lookup>(image,0xc07690)(tag.data())!=reinterpret_cast<void*>(own))
        return error("visible contacts require the paused played country and matching date");
    if(!vector(state+0x2b0,provinces,100000)||id>=provinces.count
        ||!read(provinces.data+static_cast<Address>(id)*8,province)||!typed(province,image+0x29ee358)
        ||!read(province+0xa4,verified)||verified!=id)return error("invalid map province");
    Fog fog;
    unsigned char shade{};
    if(!actor_fog(image,idler,actor,provinces.count,id,fog,shade))
        return error("a current played-country fog-of-war view is required");

    int seen=0;
    // The published province must itself be visible. A high alpha from army intel
    // alone can identify a counter without authorizing its exact province here.
    if(shade>=250) {
        Address diplomacy{};
        Vector relations,land;
        if(!read(own+0xf88,diplomacy)||!typed(diplomacy,image+0x29de5e8)
            ||!vector(diplomacy+0x20,relations,10000)||!vector(province+0x110,land,4096))
            return error("own wars or province land counters unavailable");
        std::vector<int> enemies;
        for(int n=0;n<relations.count;++n) {
            Address relation{},type{};
            int first{},second{};
            if(!read(relations.data+static_cast<Address>(n)*8,relation)||!read(relation,type))
                return error("own war relationship unavailable");
            if(type!=image+0x29dcc08)continue;
            if(!read(relation+0x10,first)||!read(relation+0x14,second))return error("own war endpoint unavailable");
            if(first==actor&&second>0)enemies.push_back(second);
            if(second==actor&&first>0)enemies.push_back(first);
        }
        using Alpha=unsigned char(__fastcall*)(const void*);
        using Alternate=bool(__fastcall*)(const void*,unsigned char);
        using Location=const void*(__fastcall*)(const void*);
        const auto alpha=engine<Alpha>(image,0x16b2eb0);
        const auto alternate=engine<Alternate>(image,0xc55df0);
        const auto location=engine<Location>(image,0xc52e90);
        for(int n=0;n<land.count;++n) {
            Address unit{},current{};
            int side{},kind{};
            if(!read(land.data+static_cast<Address>(n)*8,unit)||!typed(unit,image+0x29d6d98)
                ||!read(unit+8,kind)||!read(unit+0x1d8,side)||!read(unit+0x1f0,current))
                return error("native land counter unavailable");
            if(kind!=0||current!=province)continue;
            bool enemy=false;
            for(const int target:enemies)if(side==target){enemy=true;break;}
            if(!enemy)continue;
            const auto* counter=reinterpret_cast<void*>(unit);
            if((!alternate(counter,0)||location(counter)==reinterpret_cast<void*>(province))&&alpha(counter)>=250)
                ++seen;
        }
    }
    Fog after;
    unsigned char after_shade{};
    if(!frozen(image,state,idler,date,actor)||!actor_fog(image,idler,actor,provinces.count,id,after,after_shade)
           ||after.map!=fog.map||after.cache!=fog.cache||after.bytes!=fog.bytes||after_shade!=shade)
        return error("province visibility changed during read");

    std::ostringstream out;
    out<<"{\"ok\":true,\"schema\":\"iron.native-visible-land-contacts.v1\",\"country\":\""
       <<a[1]<<"\",\"date_raw\":"<<date<<",\"province_id\":"<<id
       <<",\"source\":\"visible_province_and_normal_known_land_counters\",\"confirmed_visible_divisions_lower_bound\":";
    if(seen)out<<seen;else out<<"null";
    out<<'}';
    return out.str();
}
const char* __cdecl callback(Address image,const char* wire) {
    static thread_local std::string result;
    result=image==registered_image?operation(image,wire?wire:""):error("image base mismatch");
    return result.c_str();
}
DWORD WINAPI initialize(void*) {
    registered_image=reinterpret_cast<Address>(GetModuleHandleW(nullptr));
    const auto dll=GetModuleHandleW(L"iron_bridge.dll");
    const auto add=dll?reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(dll,"IronRegisterOperation")):nullptr;
    if(!add)return 11;
    wchar_t path[32768]{};
    if(!GetModuleFileNameW(nullptr,path,32768)||
        iron::sidecar::hash_file(path)!="bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037")return 12;
    if(!pins(registered_image))return 13;
    return add(Operation,callback);
}
}
BOOL WINAPI DllMain(HINSTANCE dll,DWORD reason,LPVOID) {
    if(reason==DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(dll);
        const auto thread=CreateThread(nullptr,0,iron::visible_contacts::initialize,nullptr,0,nullptr);
        if(!thread)return FALSE;
        CloseHandle(thread);
    }
    return TRUE;
}
