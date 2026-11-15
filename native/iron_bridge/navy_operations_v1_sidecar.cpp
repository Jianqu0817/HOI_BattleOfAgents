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
struct Force {std::uintptr_t pointer{};std::uint64_t handle{};unsigned reinforce{};};
struct Fleet {std::uintptr_t pointer{};std::uint64_t handle{};unsigned home{};std::vector<Force> forces;};
bool fleets(std::uintptr_t image,const Country& owner,std::vector<Fleet>& out){std::vector<std::uintptr_t> fs;if(!array(owner.pointer+0x278,fs))return false;for(auto p:fs){Fleet f;f.pointer=p;std::uintptr_t own{},port{};std::vector<std::uintptr_t> children;if(!typed(image,p,0x29df3d8)||!read(p+8,f.handle)||!f.handle||!read(p+0xa8,own)||own!=owner.pointer||!read(p+0xd8,port)||!array(p+0xb8,children))return false;if(port&&(!typed(image,port,0x29ee358)||!read(port+0xa4,f.home)))return false;for(auto t:children){Force r;r.pointer=t;std::uintptr_t parent{};unsigned char reinforce{};if(!typed(image,t,0x29df900)||!read(t+0x18,r.handle)||!r.handle||!read(t+0x340,parent)||parent!=p||!read(t+0x4f7,reinforce)||reinforce>1)return false;r.reinforce=reinforce;f.forces.push_back(r);}out.push_back(f);}return true;}
bool handle(std::string_view s,std::uint64_t& n){if(!s.starts_with("0x"))return false;s.remove_prefix(2);auto r=std::from_chars(s.data(),s.data()+s.size(),n,16);return !s.empty()&&r.ec==std::errc{}&&r.ptr==s.data()+s.size();}
bool members(std::string_view s,std::vector<std::uint64_t>& out){if(s=="-")return true;while(!s.empty()){auto n=s.find(',');std::uint64_t h{};if(!handle(s.substr(0,n),h)||!h)return false;for(auto previous:out)if(previous==h)return false;out.push_back(h);if(n==s.npos)return true;s.remove_prefix(n+1);}return false;}
void describe(std::ostringstream& o,const Fleet& f){o<<"{\"handle\":\"0x"<<std::hex<<f.handle<<std::dec<<"\",\"home_province\":"<<f.home<<",\"task_forces\":[";for(std::size_t i=0;i<f.forces.size();++i){if(i)o<<',';o<<"{\"handle\":\"0x"<<std::hex<<f.forces[i].handle<<std::dec<<"\",\"auto_reinforce\":"<<f.forces[i].reinforce<<'}';}o<<"]}";}
bool port_from_province(std::uintptr_t image,std::uintptr_t p,unsigned id,std::uintptr_t& port){unsigned actual{};if(!typed(image,p,0x29ee358)||!read(p+0xa4,actual)||actual!=id)return false;using Getter=void*(__fastcall*)(void*);port=reinterpret_cast<std::uintptr_t>(reinterpret_cast<Getter>(image+0xeedae0)(reinterpret_cast<void*>(p)));unsigned back{};return typed(image,port,0x29ef8b0)&&read(port+0x10,back)&&back==id;}
bool port_at(std::uintptr_t image,const Country& owner,unsigned id,std::uintptr_t& port){std::vector<std::uintptr_t> provinces;return array(owner.state+0x2b0,provinces)&&id&&id<provinces.size()&&port_from_province(image,provinces[id],id,port);}
bool gate(std::uintptr_t image,const Fleet& fleet,std::uintptr_t port){using Gate=bool(__fastcall*)(void*,void*);return reinterpret_cast<Gate>(image+0xdba6e0)(reinterpret_cast<void*>(fleet.pointer),reinterpret_cast<void*>(port));}
std::string operation(std::uintptr_t image,std::string_view wire){auto a=words(wire);if(a.size()<2)return error("expected list, ports, build_home, post_home, build_reinforce or post_reinforce");Country owner;if(!country(image,a[1],owner))return error("country resolver failed");std::vector<Fleet> fs;if(!fleets(image,owner,fs))return error("owned navy validation failed");
 if(a[0]=="list"){if(a.size()!=2)return error("list takes country only");std::ostringstream o;o<<"{\"ok\":true,\"fleets\":[";for(std::size_t i=0;i<fs.size();++i){if(i)o<<',';describe(o,fs[i]);}o<<"]}";return o.str();}
 bool ports=a[0]=="ports",post=a[0].starts_with("post_"),build=a[0].starts_with("build_"),home=a[0].ends_with("home"),reinforce=a[0].ends_with("reinforce");if((ports&&a.size()!=3)||(!ports&&((!post&&!build)||(!home&&!reinforce)||a.size()!=(home?7u:8u))))return error("invalid navy payload");
 if(owner.index!=owner.played)return error("operation requires current played country");std::uint64_t fh{};if(!handle(a[ports?2:3],fh))return error("invalid fleet handle");const Fleet* selected{};for(auto& f:fs)if(f.handle==fh){if(selected)return error("ambiguous fleet handle");selected=&f;}if(!selected)return error("fleet handle is not owned");
 if(ports){std::vector<std::uintptr_t> provinces;if(!array(owner.state+0x2b0,provinces))return error("province catalog unavailable");std::ostringstream o;o<<"{\"ok\":true,\"normal_gui_gate\":true,\"ports\":[";bool first=true;for(unsigned id=1;id<provinces.size();++id){std::uintptr_t port{};if(!port_from_province(image,provinces[id],id,port)||!gate(image,*selected,port))continue;if(!first)o<<',';first=false;o<<"{\"province_id\":"<<id<<'}';}o<<"]}";return o.str();}
 unsigned date{},current_date{},expected{},target{};std::vector<std::uint64_t> expected_members;if(!number(a[2],date)||!read(owner.state+0x468,current_date)||current_date!=date)return error("game date changed");if(!members(a[4],expected_members)||expected_members.size()!=selected->forces.size())return error("fleet membership changed");for(std::size_t i=0;i<expected_members.size();++i)if(expected_members[i]!=selected->forces[i].handle)return error("fleet membership changed");
 const Force* force{};std::uintptr_t target_port{};if(home){if(!number(a[5],expected)||!number(a[6],target)||expected!=selected->home)return error("home province changed or invalid");if(!port_at(image,owner,target,target_port)||!gate(image,*selected,target_port))return error("normal GUI rejects home port");}else{std::uint64_t h{};if(!handle(a[5],h)||!number(a[6],expected)||!number(a[7],target)||target>1)return error("invalid reinforcement target");for(auto& t:selected->forces)if(t.handle==h)force=&t;if(!force)return error("task force not in owned fleet");if(force->reinforce!=expected)return error("reinforcement setting changed");}
 std::uintptr_t idler{};unsigned char paused{};if(!read(image+0x33ddb10,idler)||!typed(image,idler,0x29e58d8)||!read(idler+0x6c1,paused)||paused!=1)return error("operation requires paused game");using Allocate=void*(__fastcall*)(std::size_t);using Queue=void*(__fastcall*)(void*);using Destroy=void*(__fastcall*)(void*,unsigned);using Can=bool(__fastcall*)(void*,void*);using Post=bool(__fastcall*)(void*,void*,unsigned char);
 auto queue=reinterpret_cast<Queue>(image+0xb8e400)(reinterpret_cast<void*>(idler));if(!queue)return error("queue unavailable");auto command=reinterpret_cast<Allocate>(image+0x25a01dc)(home?0x38:0x48);if(!command)return error("allocation failed");
 if(home){using Ctor=void*(__fastcall*)(void*,void*,void*,unsigned char);reinterpret_cast<Ctor>(image+0x13df410)(command,reinterpret_cast<void*>(selected->pointer),reinterpret_cast<void*>(target_port),0);}else{using Ctor=void*(__fastcall*)(void*,void*,unsigned char);reinterpret_cast<Ctor>(image+0x13dfa50)(command,reinterpret_cast<void*>(force->pointer),static_cast<unsigned char>(target));}
 auto c=reinterpret_cast<std::uintptr_t>(command);std::uintptr_t vt{},data{};std::uint64_t h{};unsigned value{},count{};unsigned char flag{};bool verified=read(c,vt)&&vt==image+(home?0x2a2b108:0x2a2b1c8);
 if(home)verified=verified&&read(c+0x28,h)&&h==fh&&read(c+0x30,value)&&value==target&&read(c+0x34,flag)&&!flag;else verified=verified&&read(c+0x28,data)&&data&&read(c+0x34,count)&&count==1&&read(data,h)&&h==force->handle&&read(c+0x40,flag)&&flag==target;
 auto destroy=image+(home?0xe220f0:0xf012e0);if(!verified){reinterpret_cast<Destroy>(destroy)(command,1);return error("constructed field verification failed");}bool can=reinterpret_cast<Can>(image+(home?0x13ef810:0x11effe0))(command,nullptr),accepted=false;if(post&&can)accepted=reinterpret_cast<Post>(image+0x22c4250)(queue,command,0);else reinterpret_cast<Destroy>(destroy)(command,1);
 std::ostringstream o;o<<"{\"ok\":"<<(!post||accepted?"true":"false")<<",\"constructed_verified\":true,\"can_execute\":"<<(can?"true":"false")<<",\"posted\":"<<(post&&can?"true":"false")<<",\"queue_accepted\":"<<(accepted?"true":"false")<<",\"scope\":\""<<(home?"fleet":"task_force")<<"\",\"effect_status\":\"unknown\",\"cost_status\":\"unknown\",\"target\":"<<target<<",\"before\":";describe(o,*selected);o<<'}';return o.str();}
const char* __cdecl callback(std::uintptr_t image,const char* payload){static thread_local std::string result;result=image==registered_image?operation(image,payload):error("image base mismatch");return result.c_str();}
DWORD WINAPI initialize(void*){registered_image=reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr));auto bridge=GetModuleHandleW(L"iron_bridge.dll");auto add=bridge?reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(bridge,"IronRegisterOperation")):nullptr;if(!add)return 11;wchar_t path[32768]{};if(!GetModuleFileNameW(nullptr,path,32768)||iron::sidecar::hash_file(path)!=game_hash)return 12;return add("native_navy_operations_v1",callback);}
}
#ifndef IRON_NAVY_OPERATIONS_TEST_HOST
BOOL WINAPI DllMain(HINSTANCE module,DWORD reason,LPVOID){if(reason==DLL_PROCESS_ATTACH){DisableThreadLibraryCalls(module);auto thread=CreateThread(nullptr,0,initialize,nullptr,0,nullptr);if(!thread)return FALSE;CloseHandle(thread);}return TRUE;}
#endif
