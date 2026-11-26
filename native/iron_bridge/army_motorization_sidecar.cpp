#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>

#include <algorithm>
#include <charconv>
#include <cstdint>
#include <sstream>
#include <string>
#include <string_view>
#include <vector>

#include "army_hierarchy_native_reader.hpp"
#include "bridge_api.h"
#include "sidecar_pins.hpp"

namespace iron::army_motorization {
using A=std::uintptr_t;
constexpr char operation_name[]="native_army_motorization_v1";
constexpr char scope[]="played_own_registered_army_or_army_group";
A image{};
template<class T> bool read(A address,T& value) {
    SIZE_T size{};
    return ReadProcessMemory(GetCurrentProcess(),reinterpret_cast<void*>(address),&value,sizeof(T),&size)&&size==sizeof(T);
}
template<class Fn> Fn fn(A rva) { return reinterpret_cast<Fn>(image+rva); }
bool pins(A b) {
    using iron::sidecar::pin;
    return pin(b,0x174c030,"48895c24104889742418574883ec20488bf94881c1f8")
        &&pin(b,0x18cbf70,"48895c241048894c2408574883ec30410fb6f8488bd9")
        &&pin(b,0x18db840,"40574883ec30488bf948897424584883c12883390075")
        &&pin(b,0x18de360,"4883c128e9e7ce2dff")
        &&pin(b,0xbbb250,"40534883ec30488bd9e802da78018b0b84c0742b85c9");
}
std::string reject(const char* reason){return std::string("{\"ok\":false,\"error\":\"")+reason+"\"}";}
template<class T> bool number(std::string_view word,T& value,int base=10) {
    const auto result=std::from_chars(word.data(),word.data()+word.size(),value,base);
    return result.ec==std::errc{}&&result.ptr==word.data()+word.size();
}
std::string handle(std::uint64_t value) {
    std::ostringstream out;out<<'"'<<"0x"<<std::hex<<value<<'"';return out.str();
}
void handles(std::ostringstream& out,const std::vector<std::uint64_t>& ids) {
    out<<'[';
    for(std::size_t i=0;i<ids.size();++i){if(i)out<<',';out<<handle(ids[i]);}
    out<<']';
}
std::vector<std::string> words(std::string_view wire) {
    std::istringstream in(std::string{wire});
    std::vector<std::string> tokens;
    for(std::string token;in>>token;)tokens.push_back(std::move(token));
    return tokens;
}
bool level(const NativeHierarchyGroup& group,unsigned char& value) {
    return read(group.pointer+0x38,value)&&value<=2;
}
bool stable_clock(const NativeArmyHierarchy& h,A world,A idler) {
    A w{},i{},type{}; int date{},actor{}; unsigned char paused{};
    return read(image+0x33dd6b0,w)&&w==world&&read(image+0x33ddb10,i)&&i==idler
        &&read(i,type)&&type==image+0x29e58d8&&read(i+0x6c1,paused)&&paused==1
        &&read(w+0x468,date)&&date==h.membership.date_raw
        &&read(w+0x520,actor)&&actor==h.membership.country;
}
void group_json(std::ostringstream& out,const NativeHierarchyGroup& g,unsigned char current) {
    out<<"{\"group_handle\":"<<handle(g.handle)<<",\"army_group\":"<<(g.army_group?"true":"false")
       <<",\"theatre_handle\":"<<handle(g.theatre_handle)<<",\"parent_handle\":";
    if(g.parent_handle)out<<handle(g.parent_handle);else out<<"null";
    out<<",\"level\":"<<static_cast<unsigned>(current)<<",\"child_handles\":";
    handles(out,g.child_handles);
    out<<",\"member_handles\":";
    handles(out,g.member_handles);
    out<<'}';
}

std::string operation(std::string_view wire) {
    if(wire=="status")return "{\"ok\":true,\"operation\":\"native_army_motorization_v1\",\"experimental\":false,\"ready\":true,\"abi_ready\":true,\"live_validated\":true,\"normal_command_queue\":true,\"army_motorization_set\":true,\"scope\":\"played_own_registered_army_or_army_group\"}";
    const auto a=words(wire);
    const bool list=a.size()==2&&a[0]=="list",build=a.size()==6&&a[0]=="build",post=a.size()==6&&a[0]=="normalPost";
    int date{};
    std::uint64_t id{};
    unsigned expected{},target{};
    if((!list&&!build&&!post)||(!list&&(!number(a[2],date)||date<=0||!a[3].starts_with("0x")
       ||!number(std::string_view(a[3]).substr(2),id,16)||static_cast<std::uint32_t>(id)!=53||!(id>>32)
       ||!number(a[4],expected)||!number(a[5],target)||expected>2||target>2||expected==target)))
        return reject("expected list TAG or build/normalPost TAG date group_handle expected_level target_level");
    if(!pins(image))return reject("army motorization PE witnesses differ");
    NativeArmyHierarchy h;
    std::string why;
    A world{},idler{};
    if(!read(image+0x33dd6b0,world)||!world||!read(image+0x33ddb10,idler)||!idler
       ||!read_native_army_hierarchy(image,a[1],h,why)||!h.membership.paused
       ||(!list&&h.membership.date_raw!=date)||!stable_clock(h,world,idler))
        return reject("requires current paused own registered army hierarchy");
    std::ostringstream out;
    if(list){
        out<<"{\"ok\":true,\"operation\":\""<<operation_name<<"\",\"country\":\""<<a[1]
           <<"\",\"date_raw\":"<<h.membership.date_raw<<",\"paused\":true,\"played\":true,\"scope\":\""<<scope<<"\",\"groups\":[";
        for(std::size_t i=0;i<h.groups.size();++i){
            unsigned char current{};
            if(!level(h.groups[i],current))return reject("native army motorization level unavailable");
            if(i)out<<',';
            group_json(out,h.groups[i],current);
        }
        if(!stable_clock(h,world,idler))return reject("clock or controller changed during group read");
        out<<"]}"; return out.str();
    }
    const auto x=std::find_if(h.groups.begin(),h.groups.end(),[&](const auto& g){return g.handle==id;});
    unsigned char current{},last{};
    if(x==h.groups.end()||!level(*x,current)||current!=expected)return reject("exact own group or motorization baseline differs");
    using Queue=void*(__fastcall*)(void*);
    using Alloc=void*(__fastcall*)(std::size_t);
    using Construct=void*(__fastcall*)(void*,void*,unsigned char);
    using Discard=void*(__fastcall*)(void*,unsigned);
    using Can=bool(__fastcall*)(void*,void*);
    using Post=bool(__fastcall*)(void*,void*,unsigned char);
    const auto queue=fn<Queue>(0xb8e400)(reinterpret_cast<void*>(idler));
    if(!queue)return reject("normal queue unavailable");
    const auto command=fn<Alloc>(0x25a01dc)(0x38);
    if(!command)return reject("motorization command allocation failed");
    const auto built=fn<Construct>(0x18cbf70)(command,reinterpret_cast<void*>(x->pointer),static_cast<unsigned char>(target));
    const auto at=reinterpret_cast<A>(built);
    A vt{};
    std::uint64_t group{};
    unsigned char desired{};
    if(built!=command||!read(at,vt)||vt!=image+0x2a841a0||!read(at+0x28,group)||group!=id
       ||!read(at+0x30,desired)||desired!=target||!level(*x,last)||last!=current||!stable_clock(h,world,idler)){
        fn<Discard>(0xe220f0)(command,1);
        return reject("normal motorization command identity changed");
    }
    const auto can=fn<Can>(0x18de360)(command,nullptr);
    bool accepted=false;
    if(post&&can)accepted=fn<Post>(0x22c4250)(queue,command,0);else fn<Discard>(0xe220f0)(command,1);
    out<<"{\"ok\":"<<(can&&(!post||accepted)?"true":"false")
       <<",\"operation\":\""<<operation_name<<"\",\"country\":\""<<a[1]<<"\",\"date_raw\":"<<date
       <<",\"constructed_verified\":true,\"can_execute\":"<<(can?"true":"false")
       <<",\"posted\":"<<(post&&can?"true":"false")<<",\"queue_accepted\":"<<(accepted?"true":"false")
       <<",\"group_handle\":"<<handle(id)<<",\"previous_level\":"<<expected<<",\"target_level\":"<<target
       <<",\"group_child_handles\":";
    handles(out,x->child_handles);
    out<<",\"actual_setting_changed\":null}";
    return out.str();
}
const char* __cdecl callback(A base,const char* payload){
    static thread_local std::string result;
    result=base==image?operation(payload?payload:""):reject("image mismatch");
    return result.c_str();
}
DWORD WINAPI initialize(void*){
    image=reinterpret_cast<A>(GetModuleHandleW(nullptr));
    const auto bridge=GetModuleHandleW(L"iron_bridge.dll");
    const auto add=bridge?reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(bridge,"IronRegisterOperation")):nullptr;
    if(!add)return 11;
    wchar_t path[32768]{};
    if(!GetModuleFileNameW(nullptr,path,32768)||
       iron::sidecar::hash_file(path)!="bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037")return 12;
    if(!pins(image))return 13;
    return add(operation_name,callback);
}
}
BOOL WINAPI DllMain(HINSTANCE dll,DWORD reason,LPVOID){
    if(reason==DLL_PROCESS_ATTACH){
        DisableThreadLibraryCalls(dll);
        const auto t=CreateThread(nullptr,0,iron::army_motorization::initialize,nullptr,0,nullptr);
        if(!t)return FALSE;
        CloseHandle(t);
    }
    return TRUE;
}
