#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <bcrypt.h>
#ifdef IRON_NAVY_EXERCISE
#include <algorithm>
#endif
#include <array>
#include <charconv>
#include <cstring>
#include <fstream>
#include <iomanip>
#include <sstream>
#include <vector>
#include "bridge_api.h"
#include "game_build.hpp"
#include "sidecar_pins.hpp"

namespace {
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
struct Force {std::uintptr_t pointer{};std::uint64_t handle{};unsigned reinforce{},location{},mission{},repair_mode{},split_repair{};std::vector<unsigned> path;};
struct Fleet {std::uintptr_t pointer{};std::uint64_t handle{};unsigned home{};std::vector<Force> forces;std::vector<unsigned> regions;};
bool int_array(std::uintptr_t address,std::vector<unsigned>& out){std::uintptr_t data{};int cap{},count{};if(!read(address,data)||!read(address+8,cap)||!read(address+12,count)||count<0||count>8192||cap<count||(count&&!data))return false;out.resize(count);SIZE_T got{};return !count||(ReadProcessMemory(GetCurrentProcess(),reinterpret_cast<void*>(data),out.data(),out.size()*4,&got)&&got==out.size()*4);}
bool fleets(std::uintptr_t image,const Country& owner,std::vector<Fleet>& out){std::vector<std::uintptr_t> fs;if(!array(owner.pointer+0x278,fs))return false;for(auto p:fs){Fleet f;f.pointer=p;std::uintptr_t own{},port{};std::vector<std::uintptr_t> children;if(!typed(image,p,0x29df3d8)||!read(p+8,f.handle)||!f.handle||!read(p+0xa8,own)||own!=owner.pointer||!read(p+0xd8,port)||!array(p+0xb8,children))return false;if(port&&(!typed(image,port,0x29ee358)||!read(port+0xa4,f.home)))return false;std::vector<std::uintptr_t> regions;if(!array(p+0x48,regions))return false;for(auto region:regions){unsigned id{};if(!typed(image,region,0x29ea078)||!read(region+0x58,id))return false;f.regions.push_back(id);}for(auto t:children){Force r;r.pointer=t;std::uintptr_t parent{};unsigned char reinforce{};if(!typed(image,t,0x29df900)||!read(t+0x18,r.handle)||!r.handle||!read(t+0x340,parent)||parent!=p||!read(t+0x4f7,reinforce)||reinforce>1)return false;std::uintptr_t position{};if(!read(t+0x1f0,position)||!typed(image,position,0x29ee358)||!read(position+0xa4,r.location)||!typed(image,t+0x360,0x29fb658)||!read(t+0x374,r.mission)||!int_array(t+0x200,r.path))return false;unsigned char split_repair{};if(!read(t+0x464,r.repair_mode)||!read(t+0x4f4,split_repair)||split_repair>1)return false;r.split_repair=split_repair;r.reinforce=reinforce;f.forces.push_back(r);}out.push_back(f);}return true;}
bool handle(std::string_view s,std::uint64_t& n){if(!s.starts_with("0x"))return false;s.remove_prefix(2);auto r=std::from_chars(s.data(),s.data()+s.size(),n,16);return !s.empty()&&r.ec==std::errc{}&&r.ptr==s.data()+s.size();}
bool members(std::string_view s,std::vector<std::uint64_t>& out){if(s=="-")return true;while(!s.empty()){auto n=s.find(',');std::uint64_t h{};if(!handle(s.substr(0,n),h)||!h)return false;for(auto previous:out)if(previous==h)return false;out.push_back(h);if(n==s.npos)return true;s.remove_prefix(n+1);}return false;}
void describe(std::ostringstream& o,const Fleet& f){o<<"{\"handle\":\"0x"<<std::hex<<f.handle<<std::dec<<"\",\"home_province\":"<<f.home<<",\"task_forces\":[";for(std::size_t i=0;i<f.forces.size();++i){if(i)o<<',';o<<"{\"handle\":\"0x"<<std::hex<<f.forces[i].handle<<std::dec<<"\",\"auto_reinforce\":"<<f.forces[i].reinforce<<",\"repair_mode\":"<<f.forces[i].repair_mode<<",\"split_repair\":"<<f.forces[i].split_repair<<",\"location_province\":"<<f.forces[i].location<<",\"mission_type\":"<<f.forces[i].mission<<",\"path\":[";for(std::size_t j=0;j<f.forces[i].path.size();++j){if(j)o<<',';o<<f.forces[i].path[j];}o<<"]}";}o<<"],\"regions\":[";for(std::size_t j=0;j<f.regions.size();++j){if(j)o<<',';o<<f.regions[j];}o<<"]}";}
bool port_from_province(std::uintptr_t image,std::uintptr_t p,unsigned id,std::uintptr_t& port){unsigned actual{};if(!typed(image,p,0x29ee358)||!read(p+0xa4,actual)||actual!=id)return false;using Getter=void*(__fastcall*)(void*);port=reinterpret_cast<std::uintptr_t>(reinterpret_cast<Getter>(image+0xeedae0)(reinterpret_cast<void*>(p)));unsigned back{};return typed(image,port,0x29ef8b0)&&read(port+0x10,back)&&back==id;}
bool port_at(std::uintptr_t image,const Country& owner,unsigned id,std::uintptr_t& port){std::vector<std::uintptr_t> provinces;return array(owner.state+0x2b0,provinces)&&id&&id<provinces.size()&&port_from_province(image,provinces[id],id,port);}
bool gate(std::uintptr_t image,const Fleet& fleet,std::uintptr_t port){using Gate=bool(__fastcall*)(void*,void*);return reinterpret_cast<Gate>(image+0xdba6e0)(reinterpret_cast<void*>(fleet.pointer),reinterpret_cast<void*>(port));}
std::string move_command(std::uintptr_t image,const Country& owner,const std::vector<Fleet>& fs,const std::vector<std::string_view>& a){
 if(a.size()!=10)return error("move requires date fleet task expected_location expected_mission expected_path target append");bool post=a[0]=="post_move";unsigned date{},current{},location{},mission{},target{},append{};std::uint64_t fh{},th{};std::vector<unsigned> expected_path;
 if(!number(a[2],date)||!handle(a[3],fh)||!handle(a[4],th)||!number(a[5],location)||!number(a[6],mission)||!number(a[8],target)||!number(a[9],append)||append>1)return error("invalid move arguments");
 auto path=a[7];if(path!="-"){while(!path.empty()){auto n=path.find(',');unsigned id{};if(!number(path.substr(0,n),id)||!id||expected_path.size()>=8192)return error("invalid expected path");expected_path.push_back(id);if(n==path.npos)break;path.remove_prefix(n+1);}}
 if(!read(owner.state+0x468,current)||current!=date)return error("game date changed");if(owner.index!=owner.played)return error("operation requires current played country");const Fleet* fleet{};const Force* force{};for(auto& f:fs)if(f.handle==fh){if(fleet)return error("ambiguous fleet");fleet=&f;for(auto& t:f.forces)if(t.handle==th){if(force)return error("ambiguous task force");force=&t;}}if(!fleet||!force)return error("task force is not in owned fleet");
 if(force->location!=location||force->mission!=mission||force->path!=expected_path)return error("task force movement baseline changed");std::vector<std::uintptr_t> provinces;unsigned actual{};if(!target||!array(owner.state+0x2b0,provinces)||target>=provinces.size()||!typed(image,provinces[target],0x29ee358)||!read(provinces[target]+0xa4,actual)||actual!=target)return error("invalid target province");
 std::uintptr_t idler{};unsigned char paused{};if(!read(image+0x33ddb10,idler)||!typed(image,idler,0x29e58d8)||!read(idler+0x6c1,paused)||paused!=1)return error("operation requires paused game");using Queue=void*(__fastcall*)(void*);using Allocate=void*(__fastcall*)(std::size_t);using Ctor=void*(__fastcall*)(void*,const std::uintptr_t*,int,int,unsigned char);using Can=bool(__fastcall*)(void*,void*);using Destroy=void*(__fastcall*)(void*,unsigned);using Post=bool(__fastcall*)(void*,void*,unsigned char);
 auto queue=reinterpret_cast<Queue>(image+0xb8e400)(reinterpret_cast<void*>(idler));if(!queue)return error("queue unavailable");auto command=reinterpret_cast<Allocate>(image+0x25a01dc)(0x48);if(!command)return error("allocation failed");reinterpret_cast<Ctor>(image+0x13dbd60)(command,&force->pointer,1,static_cast<int>(target),static_cast<unsigned char>(append));auto c=reinterpret_cast<std::uintptr_t>(command);std::uintptr_t vt{},data{};std::uint64_t h{};unsigned count{},value{};unsigned char flag{};bool verified=read(c,vt)&&vt==image+0x2a2ab08&&read(c+0x28,data)&&data&&read(c+0x34,count)&&count==1&&read(data,h)&&h==th&&read(c+0x40,flag)&&flag==append&&read(c+0x44,value)&&value==target;
 if(!verified){reinterpret_cast<Destroy>(image+0xf012e0)(command,1);return error("move constructed field verification failed");}bool can=reinterpret_cast<Can>(image+0x13ee1f0)(command,nullptr),accepted=false;if(post&&can)accepted=reinterpret_cast<Post>(image+0x22c4250)(queue,command,0);else reinterpret_cast<Destroy>(image+0xf012e0)(command,1);std::ostringstream o;o<<"{\"ok\":"<<(!post||accepted?"true":"false")<<",\"constructed_verified\":true,\"can_execute\":"<<(can?"true":"false")<<",\"posted\":"<<(post&&can?"true":"false")<<",\"queue_accepted\":"<<(accepted?"true":"false")<<",\"scope\":\"task_force\",\"effect_status\":\"unknown\",\"cost_status\":\"unknown\",\"target_province\":"<<target<<",\"before_fleet\":";describe(o,*fleet);o<<'}';return o.str();}
std::string repair_command(std::uintptr_t image,const Country& owner,const std::vector<Fleet>& fs,const std::vector<std::string_view>& a){
 if(a.size()!=9)return error("repair setting requires date fleet task expected_mode expected_split target normal");bool mode=a[0].ends_with("repair_mode"),post=a[0].starts_with("post_");unsigned date{},current{},expected_mode{},expected_split{},target{};std::uint64_t fh{},th{};
 if(!number(a[2],date)||!handle(a[3],fh)||!handle(a[4],th)||!number(a[5],expected_mode)||!number(a[6],expected_split)||!number(a[7],target)||target>(mode?3u:1u)||a[8]!="normal")return error("invalid repair setting");if(!read(owner.state+0x468,current)||current!=date)return error("game date changed");if(owner.index!=owner.played)return error("operation requires current played country");const Fleet* fleet{};const Force* force{};for(auto& f:fs)if(f.handle==fh){if(fleet)return error("ambiguous fleet");fleet=&f;for(auto& t:f.forces)if(t.handle==th){if(force)return error("ambiguous task");force=&t;}}if(!fleet||!force)return error("task is not in owned fleet");if(force->repair_mode!=expected_mode||force->split_repair!=expected_split)return error("repair setting changed");
 std::uintptr_t idler{};unsigned char paused{};if(!read(image+0x33ddb10,idler)||!typed(image,idler,0x29e58d8)||!read(idler+0x6c1,paused)||paused!=1)return error("operation requires paused game");using Queue=void*(__fastcall*)(void*);using Allocate=void*(__fastcall*)(std::size_t);using Can=bool(__fastcall*)(void*,void*);using Destroy=void*(__fastcall*)(void*,unsigned);using Post=bool(__fastcall*)(void*,void*,unsigned char);auto queue=reinterpret_cast<Queue>(image+0xb8e400)(reinterpret_cast<void*>(idler));if(!queue)return error("queue unavailable");auto command=reinterpret_cast<Allocate>(image+0x25a01dc)(0x50);if(!command)return error("allocation failed");struct NativeArray{const std::uintptr_t* data;int capacity,count;void* allocator;};NativeArray input{&force->pointer,1,1,nullptr};
 if(mode){using Ctor=void*(__fastcall*)(void*,const NativeArray*,int);reinterpret_cast<Ctor>(image+0x13de080)(command,&input,static_cast<int>(target));}else{using Ctor=void*(__fastcall*)(void*,const NativeArray*,unsigned char);reinterpret_cast<Ctor>(image+0x13de370)(command,&input,static_cast<unsigned char>(target));}
 auto c=reinterpret_cast<std::uintptr_t>(command);std::uintptr_t vt{},data{};std::uint64_t h{};unsigned count{},value{};unsigned char set_mode{},set_split{},split_value{},immediate{};bool verified=read(c,vt)&&vt==image+0x2a2a388&&read(c+0x28,data)&&data&&read(c+0x34,count)&&count==1&&read(data,h)&&h==th&&read(c+0x40,set_mode)&&set_mode==(mode?1:0)&&read(c+0x44,value)&&value==(mode?target:0)&&read(c+0x48,set_split)&&set_split==(mode?0:1)&&read(c+0x49,split_value)&&split_value==(mode?0:target)&&read(c+0x4a,immediate)&&!immediate;
 if(!verified){reinterpret_cast<Destroy>(image+0x13e06d0)(command,1);return error("repair constructed field verification failed");}bool can=reinterpret_cast<Can>(image+0x13eed70)(command,nullptr),accepted=false;if(post&&can)accepted=reinterpret_cast<Post>(image+0x22c4250)(queue,command,0);else reinterpret_cast<Destroy>(image+0x13e06d0)(command,1);std::ostringstream o;o<<"{\"ok\":"<<(!post||accepted?"true":"false")<<",\"constructed_verified\":true,\"can_execute\":"<<(can?"true":"false")<<",\"posted\":"<<(post&&can?"true":"false")<<",\"queue_accepted\":"<<(accepted?"true":"false")<<",\"scope\":\"task_force\",\"effect_status\":\"unknown\",\"cost_status\":\"unknown\",\"target\":"<<target<<",\"immediate_repair_requested\":false,\"before_fleet\":";describe(o,*fleet);o<<'}';return o.str();}
std::string operation(std::uintptr_t image,std::string_view wire){auto a=words(wire);if(a.size()==1&&a[0]=="status")return "{\"ok\":true,\"operation\":\"native_navy_operations_v6b\",\"ready\":true,\"abi_ready\":true,\"live_validated\":true,\"experimental\":false,\"normal_command_queue\":true,\"navy_auto_reinforcement\":true,\"navy_repair_mode\":true,\"navy_split_repair_policy\":true,\"repair_mode_read_semantics\":\"raw_u32_unknown_values_preserved\",\"repair_mode_write_targets\":[0,1,2,3],\"expected_source_repair_raw_u32\":true,\"navy_home_port\":false,\"navy_move\":false}";if(a.size()<2)return error("expected list, ports, build_home, post_home, build_reinforce or post_reinforce");Country owner;if(!country(image,a[1],owner))return error("country resolver failed");std::vector<Fleet> fs;if(!fleets(image,owner,fs))return error("owned navy validation failed");
 if(a[0]=="list"){unsigned date_raw{};std::uintptr_t clock{};unsigned char paused{};if(!read(owner.state+0x468,date_raw)||!read(image+0x33ddb10,clock)||!typed(image,clock,0x29e58d8)||!read(clock+0x6c1,paused)||paused!=1)return error("list requires paused native clock");if(a.size()!=2)return error("list takes country only");std::ostringstream o;o<<"{\"ok\":true,\"country\":\""<<a[1]<<"\",\"date_raw\":"<<date_raw<<",\"paused\":true,\"played\":"<<(owner.index==owner.played?"true":"false")<<",\"fleets\":[";for(std::size_t i=0;i<fs.size();++i){if(i)o<<',';describe(o,fs[i]);}o<<"]}";return o.str();}
 if(a[0]=="build_repair_mode"||a[0]=="post_repair_mode"||a[0]=="build_split_repair"||a[0]=="post_split_repair")return repair_command(image,owner,fs,a);
 if(a[0]=="build_move"||a[0]=="post_move")return move_command(image,owner,fs,a);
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
#if defined(IRON_NAVY_ENGAGEMENT) || defined(IRON_NAVY_REPAIR_ORDER) || defined(IRON_NAVY_MOVEMENT) || defined(IRON_NAVY_SHIP_REPAIR) || defined(IRON_NAVY_DOCK_QUEUE) || defined(IRON_NAVY_EXERCISE)
#include "navy_engagement_v2_impl.hpp"
#endif
#ifdef IRON_NAVY_REPAIR_ORDER
#include "navy_repair_order_impl.hpp"
#endif
#ifdef IRON_NAVY_MOVEMENT
#include "navy_movement_impl.hpp"
#endif
#ifdef IRON_NAVY_REPAIR_PORT
#include "navy_repair_port_impl.hpp"
#endif
#if defined(IRON_NAVY_SHIP_REPAIR) || defined(IRON_NAVY_DOCK_QUEUE) || defined(IRON_NAVY_EXERCISE)
#include "navy_ship_repair_impl.hpp"
#endif
#ifdef IRON_NAVY_DOCK_QUEUE
#include "navy_dock_queue_impl.hpp"
#endif
#ifdef IRON_NAVY_DOCK_RETURN
#include "navy_dock_return_impl.hpp"
#endif
#ifdef IRON_NAVY_EXERCISE
#include "navy_exercise_impl.hpp"
#endif
const char* __cdecl callback(std::uintptr_t image,const char* payload){static thread_local std::string result;
#ifdef IRON_NAVY_ENGAGEMENT
result=image==registered_image?engagement_request(image,payload):error("image base mismatch");
#elif defined(IRON_NAVY_EXERCISE)
result=image==registered_image?exercise_request(image,payload):error("image base mismatch");
#elif defined(IRON_NAVY_REPAIR_PORT)
result=image==registered_image?repair_port_request(image,payload):error("image base mismatch");
#elif defined(IRON_NAVY_REPAIR_ORDER)
result=image==registered_image?repair_order_request(image,payload):error("image base mismatch");
#elif defined(IRON_NAVY_MOVEMENT)
result=image==registered_image?movement_request(image,payload):error("image base mismatch");
#elif defined(IRON_NAVY_SHIP_REPAIR)
result=image==registered_image?ship_repair_request(image,payload):error("image base mismatch");
#elif defined(IRON_NAVY_DOCK_RETURN)
result=image==registered_image?dock_return_request(image,payload):error("image base mismatch");
#elif defined(IRON_NAVY_DOCK_QUEUE)
result=image==registered_image?dock_queue_request(image,payload):error("image base mismatch");
#else
result=image==registered_image?operation(image,payload):error("image base mismatch");
#endif
return result.c_str();}
DWORD WINAPI initialize(void*) {
    registered_image = reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr));
    const auto bridge = GetModuleHandleW(L"iron_bridge.dll");
    const auto add = bridge ? reinterpret_cast<IronRegisterOperationFn>(
        GetProcAddress(bridge, "IronRegisterOperation")) : nullptr;
    if (!add) return 11;
    wchar_t path[32768]{};
    if (!GetModuleFileNameW(nullptr, path, 32768)) return 12;
    const auto* build = iron::game_build::identify(iron::sidecar::hash_file(path));
#if defined(IRON_NAVY_MOVEMENT) || defined(IRON_NAVY_EXERCISE)
    if (build != &iron::game_build::v1_19_4_2 && build != &iron::game_build::v1_19_5_0) return 12;
#else
    if (build != &iron::game_build::v1_19_4_2) return 12;
#endif
#ifdef IRON_NAVY_ENGAGEMENT
if(!engagement_pins(registered_image))return 13;
return add(engagement_operation,callback);
#elif defined(IRON_NAVY_EXERCISE)
exercise_parked_supported = build == &iron::game_build::v1_19_5_0;
if(!exercise_pins(registered_image))return 13;
return add(exercise_operation,callback);
#elif defined(IRON_NAVY_REPAIR_PORT)
if(!repair_port_pins(registered_image))return 13;
return add(repair_port_operation,callback);
#elif defined(IRON_NAVY_REPAIR_ORDER)
if(!repair_order_pins(registered_image))return 13;
return add(repair_operation,callback);
#elif defined(IRON_NAVY_MOVEMENT)
preserve_movement_route_and_mission = build == &iron::game_build::v1_19_5_0;
if(!navy_movement_pins(registered_image))return 13;
return add(movement_operation,callback);
#elif defined(IRON_NAVY_SHIP_REPAIR)
if(!ship_repair_pins(registered_image))return 13;
return add(ship_repair_operation,callback);
#elif defined(IRON_NAVY_DOCK_RETURN)
if(!dock_return_pins(registered_image))return 13;
return add(dock_return_operation,callback);
#elif defined(IRON_NAVY_DOCK_QUEUE)
if(!dock_queue_pins(registered_image))return 13;
return add(dock_queue_operation,callback);
#else
return add("native_navy_operations_v6b",callback);
#endif
}
}
#ifndef IRON_NAVY_OPERATIONS_TEST_HOST
BOOL WINAPI DllMain(HINSTANCE module,DWORD reason,LPVOID){if(reason==DLL_PROCESS_ATTACH){DisableThreadLibraryCalls(module);auto thread=CreateThread(nullptr,0,initialize,nullptr,0,nullptr);if(!thread)return FALSE;CloseHandle(thread);}return TRUE;}
#endif
