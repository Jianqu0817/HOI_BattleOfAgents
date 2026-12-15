#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <array>
#include <algorithm>
#include <cstring>
#include "bridge_api.h"
#include "game_build.hpp"
#include "sidecar_pins.hpp"
#include "command_politics.hpp"
namespace {
std::uintptr_t image{};
bool snapshot_only{};

template<class T>bool read(std::uintptr_t p,T&v){SIZE_T n{};return ReadProcessMemory(GetCurrentProcess(),reinterpret_cast<void*>(p),&v,sizeof(v),&n)&&n==sizeof(v);}

#ifdef IRON_POLITICS_1195_WRITES
bool writes_1195_match(std::uintptr_t base) {
    constexpr std::uintptr_t vtable = 0x2a11d88;
    constexpr std::array<unsigned, 3> slots{0, 9, 10}; // destructor, CanExecute, Execute
    constexpr std::array<std::uintptr_t, 3> methods{0xe22190, 0x11f1a90, 0x11e3920};
    for (std::size_t index = 0; index < slots.size(); ++index) {
        std::uintptr_t method{};
        if (!read(base + vtable + slots[index] * sizeof(method), method) || method != base + methods[index])
            return false;
    }
    using iron::sidecar::pin;
    return pin(base, 0xe22190, "40534883ec20488d0503d39701488bd9488901") &&
           pin(base, 0x25a01dc, "40534883ec20488bd9eb") &&
           pin(base, 0xb8e400, "488b8930050000488b0148ffa088000000") &&
           pin(base, 0x11e3920, "48895c241848896c2420565741564883ec70488be9") &&
           pin(base, 0x11e395b,
               "e8508ea1ff488bd84c8b4538488d942498000000488bcfe8d98ca1ff488b1b480318488b4d38e84a06e7ff"
               "41b1014c8bc3488d5528488bc8e888f2e6ff41b9ffffffff4c8b4538488b5530488bcfe842eaa1ff");
}
#endif
bool text(std::uintptr_t p,std::string&out){std::uint64_t size{},capacity{};if(!read(p+16,size)||!read(p+24,capacity)||!size||size>127||capacity<size)return false;std::uintptr_t data=p;if(capacity>15&&!read(p,data))return false;out.resize(static_cast<size_t>(size));SIZE_T n{};if(!ReadProcessMemory(GetCurrentProcess(),reinterpret_cast<void*>(data),out.data(),out.size(),&n)||n!=size)return false;for(char c:out)if(!((c>='a'&&c<='z')||(c>='A'&&c<='Z')||(c>='0'&&c<='9')||c=='_'))return false;return true;}
bool native_read(void*,std::string_view tag,iron::PoliticsSnapshot&out){
 struct String{char text[16]{};std::uint64_t size{},capacity=15;}name;memcpy(name.text,tag.data(),tag.size());name.size=tag.size();alignas(8)std::array<unsigned char,16>native_tag{};
 using Parse=void*(__fastcall*)(void*,const String*);reinterpret_cast<Parse>(image+0x1168ae0)(native_tag.data(),&name);memcpy(&out.country,native_tag.data(),4);
 std::uintptr_t state{},table{},country{},vt{},manager{},owner{},idler{},db{},data{},owned{};int count{},capacity{},checked{},owned_count{};unsigned char paused{};
 if(out.country<=0||!read(image+0x33dd6b0,state)||!state||!read(state+0x310,table)||!table||!read(state+0x31c,count)||out.country>=count||!read(table+out.country*8,country)||!country||!read(country,vt)||vt!=image+0x2864730||!read(country+8,checked)||checked!=out.country||!read(state+0x520,out.played)||!read(state+0x468,out.date_raw)||!read(image+0x33ddb10,idler)||!idler||!read(idler,vt)||vt!=image+0x29e58d8||!read(idler+0x6c1,paused)||paused>1||!read(country+0xf90,manager)||!manager||!read(manager+0xc8,owner)||owner!=country||!read(manager+0xe0,out.political_power_raw)||!read(manager+0x50,owned)||!read(manager+0x5c,owned_count)||owned_count<0||owned_count>10000||(owned_count&&!owned)||!read(image+0x33dd370,db)||!db||!read(db,vt)||vt!=image+0x29b9ee0||!read(db+0x68,data)||!data||!read(db+0x70,capacity)||!read(db+0x74,count)||count<1||count>100000||capacity<count)return false;
 out.paused=paused==1;std::vector<std::uintptr_t>owned_ideas;owned_ideas.reserve(owned_count);for(int i=0;i<owned_count;++i){std::uintptr_t idea{};if(!read(owned+i*8,idea)||!idea)return false;owned_ideas.push_back(idea);}
 for(int i=1;i<count;++i){iron::Law law;std::uintptr_t category{};unsigned char valid{};int currency{};
  if(!read(data+i*8,law.pointer)||!law.pointer||!read(law.pointer,vt)||vt!=image+0x29fdaf8||!read(law.pointer+0x38,valid)||valid>1||!read(law.pointer+0xaa0,law.group)||!law.group||!read(law.group,vt)||vt!=image+0x29c36e0||!text(law.group+0x38,law.slot))return false;
  if(law.slot!="economy"&&law.slot!="trade_laws"&&law.slot!="mobilization_laws")continue;
  if(!valid||!text(law.pointer+0x40,law.id)||!read(law.group+0x60,category)||!category||!read(category,vt)||vt!=image+0x29fdb60||!read(category+0x78,currency)||(currency!=0&&currency!=1))return false;
  law.owned=std::find(owned_ideas.begin(),owned_ideas.end(),law.pointer)!=owned_ideas.end();
  using Cost=void*(__fastcall*)(void*,std::int64_t*,void*);reinterpret_cast<Cost>(image+0xbfc650)(reinterpret_cast<void*>(manager),&law.cost_raw,reinterpret_cast<void*>(law.pointer));reinterpret_cast<Cost>(image+0xbfc7b0)(reinterpret_cast<void*>(manager),&law.removal_raw,reinterpret_cast<void*>(law.pointer));
  if(law.owned){for(const auto&previous:out.laws)if(previous.owned&&previous.group==law.group)return false;}
  out.laws.push_back(std::move(law));
 }
 // Every owned law must resolve to one exact live database entry, not a stale ID.
 for(auto pointer:owned_ideas){std::uintptr_t group{};std::string slot;if(!read(pointer+0xaa0,group)||!group||!text(group+0x38,slot))return false;if(slot=="economy"||slot=="trade_laws"||slot=="mobilization_laws"){if(std::count_if(out.laws.begin(),out.laws.end(),[&](auto&l){return l.pointer==pointer&&l.owned;})!=1)return false;}}
 return true;
}
bool native_command(void*,int country,const iron::Law&old,const iron::Law&next,bool post,iron::PoliticsResult&out){
 std::uintptr_t idler{};if(!read(image+0x33ddb10,idler)||!idler)return false;using GetQueue=void*(__fastcall*)(void*);auto queue=reinterpret_cast<GetQueue>(image+0xb8e400)(reinterpret_cast<void*>(idler));if(!queue)return false;
 using Allocate=void*(__fastcall*)(size_t);auto command=reinterpret_cast<Allocate>(image+0x25a01dc)(0x40);if(!command)return false;
 using Ctor=void*(__fastcall*)(void*,const int*,void*,void*);reinterpret_cast<Ctor>(image+0x11d0640)(command,&country,reinterpret_cast<void*>(old.pointer),reinterpret_cast<void*>(next.pointer));
 auto address=reinterpret_cast<std::uintptr_t>(command);std::uintptr_t vt{},oldptr{},newptr{};int tag{};out.constructed_verified=read(address,vt)&&vt==image+0x2a11d88&&read(address+0x28,tag)&&tag==country&&read(address+0x30,oldptr)&&oldptr==old.pointer&&read(address+0x38,newptr)&&newptr==next.pointer;
 using Destroy=void*(__fastcall*)(void*,unsigned);auto destroy=reinterpret_cast<Destroy>(image+0xe22190);if(!out.constructed_verified){destroy(command,1);return false;}
 using CanExecute=bool(__fastcall*)(void*,void*);out.can_execute=reinterpret_cast<CanExecute>(image+0x11f1a90)(command,nullptr);
 if(post&&out.can_execute){using Post=bool(__fastcall*)(void*,void*,unsigned char);out.posted=true;out.queue_accepted=reinterpret_cast<Post>(image+0x22c4250)(queue,command,0);}else destroy(command,1);
 return true;
}
const char* __cdecl callback(std::uintptr_t base,const char* payload) {
    static thread_local std::string result;
    const std::string_view wire = payload ? payload : "";
    if (base != image) result = R"({"ok":false,"error":"image mismatch"})";
    else if (snapshot_only && wire == "status")
        result = R"({"ok":true,"operation":"native_politics_v2","ready":false,"abi_ready":true,"read_only":true,"snapshot_read":true,"law_replace":false})";
    else if (snapshot_only && !wire.starts_with("list "))
        result = R"({"ok":false,"posted":false,"error":"law changes not enabled on this profile"})";
    else {
        iron::PoliticsApi api{nullptr,native_read,native_command};
        result = iron::politics_command(api, wire);
    }
    return result.c_str();
}
DWORD WINAPI initialize(void*) {
    image = reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr));
    const auto bridge = GetModuleHandleW(L"iron_bridge.dll");
    const auto add = bridge ? reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(bridge, "IronRegisterOperation")) : nullptr;
    if (!add) return 11;
    wchar_t path[32768]{};
    if (!GetModuleFileNameW(nullptr, path, 32768)) return 12;
    const auto build = iron::game_build::identify(iron::sidecar::hash_file(path));
#ifdef IRON_POLITICS_VALIDATED_V2
    if (build != &iron::game_build::v1_19_4_2 && build != &iron::game_build::v1_19_5_0) return 12;
    snapshot_only = build == &iron::game_build::v1_19_5_0;
#ifdef IRON_POLITICS_1195_WRITES
    if (snapshot_only && writes_1195_match(image)) snapshot_only = false;
#endif
#else
    if (build != &iron::game_build::v1_19_4_2) return 12;
#endif
 if(!iron::sidecar::pin(image,0x11d0640,"488d0541178401c64108004533d2")||!iron::sidecar::pin(image,0x11f1a90,"48895c24104889742420574883ec20")||!iron::sidecar::pin(image,0xbfc650,"405741574883ec38498bf84c8bfa4c8b")||!iron::sidecar::pin(image,0xbfc7b0,"498b80b00a0000488902488bc2c3")||!iron::sidecar::pin(image,0x7173e0,"488b81900f0000c3")||!iron::sidecar::pin(image,0x22c4250,"48895c2408555657488dac2470ffffff4881ec9001000048"))return 13;
 return add(IRON_POLITICS_OPERATION,callback);
}
}
BOOL WINAPI DllMain(HINSTANCE module,DWORD reason,LPVOID){if(reason==DLL_PROCESS_ATTACH){DisableThreadLibraryCalls(module);auto thread=CreateThread(nullptr,0,initialize,nullptr,0,nullptr);if(!thread)return FALSE;CloseHandle(thread);}return TRUE;}
