// Reader helpers adapted from division_template_v3_sidecar.cpp; source remains unchanged.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <algorithm>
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
#ifdef IRON_RECRUITMENT_TEST_HOST
extern void* RecruitmentTestFunction(std::uintptr_t);
#endif
namespace iron::recruitment {
using A = std::uintptr_t;
A registered_image{};
template<class T> T engine(A image, A rva) {
#ifdef IRON_RECRUITMENT_TEST_HOST
    (void)image; return reinterpret_cast<T>(RecruitmentTestFunction(rva));
#else
    return reinterpret_cast<T>(image + rva);
#endif
}
template<class T> bool read(A p, T& value) {
    SIZE_T n{}; return p && ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(p), &value, sizeof(value), &n) && n == sizeof(value);
}
std::string failure(std::string_view message) {
    return "{\"ok\":false,\"posted\":false,\"effect_verified\":false,\"error\":\"" + std::string(message) + "\"}";
}
std::string json_quote(std::string_view s) {
    std::string r = "\""; const char* hex = "0123456789abcdef";
    for (unsigned char c : s) {
        if (c == '"' || c == '\\') { r += '\\'; r += static_cast<char>(c); }
        else if (c < 32) { r += "\\u00"; r += hex[c >> 4]; r += hex[c & 15]; }
        else r += static_cast<char>(c);
    }
    return r + '"';
}
std::string handle(std::uint64_t h) { std::ostringstream o; o << "0x" << std::hex << h; return o.str(); }
std::vector<std::string_view> words(std::string_view s) {
    std::vector<std::string_view> out;
    while (!s.empty()) { auto p = s.find_first_not_of(" \r\n\t"); if (p == s.npos) break; s.remove_prefix(p); p = s.find_first_of(" \r\n\t"); out.push_back(s.substr(0, p)); if (p == s.npos) break; s.remove_prefix(p); }
    return out;
}
template<class T> bool number(std::string_view s, T& v, int base = 10) {
    if (base == 16) { if (!s.starts_with("0x")) return false; s.remove_prefix(2); }
    const auto n = std::from_chars(s.data(), s.data() + s.size(), v, base);
    return !s.empty() && n.ec == std::errc{} && n.ptr == s.data() + s.size();
}
bool typed(A image, A p, A expected) { A vt{}; return read(p, vt) && vt == image + expected; }
bool array(A p, std::vector<A>& out, int limit, bool nulls = false) {
    A data{}; int count{}, capacity{};
    if (!read(p, data) || !read(p + 8, capacity) || !read(p + 12, count) || count < 0 || count > limit || capacity < count || capacity > 1000000 || (count && !data)) return false;
    out.resize(count);
    for (int i = 0; i < count; ++i) if (!read(data + static_cast<A>(i) * 8, out[i]) || (!nulls && !out[i])) return false;
    return true;
}
bool native_string(A p, std::string& out) {
    std::uint64_t size{}, cap{}; A data = p;
    if (!read(p + 16, size) || !read(p + 24, cap) || size > cap || cap > 1048576 || (cap > 15 && !read(p, data))) return false;
    out.resize(static_cast<std::size_t>(size)); SIZE_T n{};
    return !size || (data && ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(data), out.data(), static_cast<SIZE_T>(size), &n) && n == size);
}
struct Grid { short columns{}, rows{}; std::vector<A> cells; bool operator==(const Grid&) const = default; };
bool grid(A p, Grid& out) {
    A data{}; int count{}, cap{};
    if (!read(p, out.columns) || !read(p + 2, out.rows) || out.columns < 0 || out.columns > 100 || out.rows < 0 || out.rows > 100 || !read(p + 8, data) || !read(p + 16, cap) || !read(p + 20, count) || count < 0 || count > 10000 || cap < count || (count && !data)) return false;
    out.cells.resize(count);
    for (int i = 0; i < count; ++i) if (!read(data + static_cast<A>(i) * 8, out.cells[i])) return false;
    return true;
}
struct Template {
    A pointer{}; std::uint64_t id{}; int owner{}; std::string name;
    std::array<unsigned char, 0x260> bytes{}; std::array<Grid, 3> grids;
    bool operator==(const Template&) const = default;
};
struct Unit { std::uint64_t id{}; A primary{}, secondary{}; bool operator==(const Unit&) const = default; };
struct Snapshot { A country{}; int index{}, date{}; std::int64_t xp{}; std::vector<Template> templates; std::vector<Unit> units; };
using Resolve = void* (__fastcall*)(const std::uint64_t*);
using Lookup = void* (__fastcall*)(const void*);
using Void = void (__fastcall*)(void*);
using Destroy = void* (__fastcall*)(void*, unsigned);
using Can = bool (__fastcall*)(void*);
using Allocate = void* (__fastcall*)(std::size_t);
using Quote = std::int64_t* (__fastcall*)(void*, std::int64_t*);
bool snapshot(A image, std::string_view tag, int date, Snapshot& out, std::string& error) {
    struct NativeString { char text[16]{}; std::uint64_t size{}, capacity{15}; } name;
    memcpy(name.text, tag.data(), 3); name.size = 3; alignas(8) std::array<unsigned char, 16> ref{};
    using Parse = void* (__fastcall*)(void*, const NativeString*);
    if (engine<Parse>(image, 0x1168ae0)(ref.data(), &name) != ref.data()) { error = "country parse failed"; return false; }
    int index{}; memcpy(&index, ref.data(), 4);
    A state{}, table{}, country{}, clock{}; int count{}, played{}, owner{}, now{}; unsigned char paused{};
    if (index <= 0 || !read(image + 0x33dd6b0, state) || !read(state + 0x468, now) || now != date || !read(state + 0x520, played) || played != index || !read(state + 0x310, table) || !read(state + 0x31c, count) || count < 1 || count > 10000 || index >= count || !read(table + static_cast<A>(index) * 8, country) || !typed(image, country, 0x2864730) || !read(country + 8, owner) || owner != index || engine<Lookup>(image, 0xc07690)(ref.data()) != reinterpret_cast<void*>(country)) { error = "country/date/played identity mismatch"; return false; }
    if (!read(image + 0x33ddb10, clock) || !typed(image, clock, 0x29e58d8) || !read(clock + 0x6c1, paused) || paused != 1) { error = "requires paused game"; return false; }
    out = {}; out.country = country; out.index = index; out.date = date;
    std::vector<A> templates, units;
    if (!array(country + 0x1b8, templates, 10000) || !array(country + 0x290, units, 200000)) { error = "own template or unit array malformed"; return false; }
    for (A p : templates) {
        Template row; row.pointer = p; SIZE_T n{};
        if (!typed(image, p, 0x29cc350) || !typed(image, p + 0x18, 0x29cc300) || !read(p + 8, row.id) || !(row.id >> 32) || engine<Resolve>(image, 0x2284870)(&row.id) != reinterpret_cast<void*>(p) || !read(p + 0x18 + 0x1d4, row.owner) || row.owner != index || !native_string(p + 0x20, row.name) || !ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(p), row.bytes.data(), row.bytes.size(), &n) || n != row.bytes.size()) { error = "own template identity or data mismatch"; return false; }
        for (int i = 0; i < 3; ++i) if (!grid(p + 0x18 + 0x48 + static_cast<A>(i) * 0x20, row.grids[i])) { error = "template grid malformed"; return false; }
        if (std::any_of(out.templates.begin(), out.templates.end(), [&](const auto& t) { return t.id == row.id || t.pointer == p; })) { error = "duplicate template identity"; return false; }
        out.templates.push_back(row);
    }
    for (A p : units) {
        Unit row;
        if (!typed(image, p, 0x29d6d98) || !read(p + 0x18, row.id) || !(row.id >> 32) || engine<Resolve>(image, 0x2284870)(&row.id) != reinterpret_cast<void*>(p + 0x10) || engine<Lookup>(image, 0xc07690)(reinterpret_cast<void*>(p + 0x1d8)) != reinterpret_cast<void*>(country) || !read(p + 0x3b8, row.primary) || !read(p + 0x3c0, row.secondary)) { error = "own unit template links or identity mismatch"; return false; }
        out.units.push_back(row);
    }
    A xp{}; using Xp = void* (__fastcall*)(void*); using Fixed = std::int64_t* (__fastcall*)(std::int64_t*, const void*);
    xp = reinterpret_cast<A>(engine<Xp>(image, 0x7171e0)(reinterpret_cast<void*>(country)));
    if (!xp || engine<Fixed>(image, 0x2572db0)(&out.xp, reinterpret_cast<void*>(xp + 0x10)) != &out.xp) { error = "native army XP getter failed"; return false; }
    return true;
}
bool same_inventory(const Snapshot& a, const Snapshot& b) { return a.country == b.country && a.index == b.index && a.date == b.date && a.xp == b.xp && a.templates == b.templates && a.units == b.units; }
struct Line {
 A pointer{}, deployment{}; std::uint64_t id{}; int amount{};
 std::array<unsigned char,0x40> bytes{}; std::array<unsigned char,0xc8> progress{};
 std::int64_t training{}, max_training{}; bool deployable{};
 bool operator==(const Line&) const = default;
};
struct Conveyor {
 A pointer{}, source{}; std::uint64_t id{}, template_id{}; int location{}, amount{}; std::string name;
 std::array<unsigned char,0xa0> bytes{}; std::vector<Line> lines;
 bool operator==(const Conveyor&) const = default;
};
struct Recruitment { Snapshot base; std::vector<Conveyor> conveyors; };
bool bytes_at(A p, void* out, std::size_t size) { SIZE_T n{}; return ReadProcessMemory(GetCurrentProcess(),reinterpret_cast<void*>(p),out,size,&n) && n==size; }
bool capture(A image,std::string_view tag,int date,Recruitment& out,std::string& error) {
 if(!snapshot(image,tag,date,out.base,error)) return false;
 A status{};std::vector<A> rows;
 if(!read(out.base.country+0xf70,status)||!status||!array(status+0x48,rows,10000)){error="deployment status inventory malformed";return false;}
 for(A p:rows) {
  Conveyor c;c.pointer=p;
  if(!typed(image,p,0x29daa08)||!read(p+8,c.id)||!(c.id>>32)||engine<Resolve>(image,0x2284870)(&c.id)!=reinterpret_cast<void*>(p)||!read(p+0x20,c.source)||!read(p+0x4c,c.location)||!read(p+0x48,c.amount)||!native_string(p+0x28,c.name)||!bytes_at(p,c.bytes.data(),c.bytes.size())){error="conveyor identity or fields mismatch";return false;}
  auto t=std::find_if(out.base.templates.begin(),out.base.templates.end(),[&](auto& x){return x.pointer==c.source;});
  if(t==out.base.templates.end()){error="conveyor template not in own native inventory";return false;}c.template_id=t->id;
  if(std::any_of(out.conveyors.begin(),out.conveyors.end(),[&](auto& x){return x.id==c.id;})){error="duplicate conveyor handle";return false;}
  std::vector<A> lines;if(!array(p+0x78,lines,10000)){error="line inventory malformed";return false;}
  for(A q:lines){
   Line l;l.pointer=q;A parent{};
   if(!typed(image,q,0x29da9b0)||!read(q+8,l.id)||!(l.id>>32)||engine<Resolve>(image,0x2284870)(&l.id)!=reinterpret_cast<void*>(q)||!read(q+0x38,parent)||parent!=p||!read(q+0x28,l.amount)||!read(q+0x30,l.deployment)||!bytes_at(q,l.bytes.data(),l.bytes.size())){error="line full identity mismatch";return false;}
   if(l.deployment){
    if(!typed(image,l.deployment,0x29da928)||!bytes_at(l.deployment,l.progress.data(),l.progress.size())||!read(l.deployment+0x60,l.training)||!read(l.deployment+0x68,l.max_training)){error="training deployment malformed";return false;}
   }
   using Gate=bool(__fastcall*)(void*,void*);
   l.deployable=engine<Gate>(image,0xd47cb0)(reinterpret_cast<void*>(q),nullptr);
   c.lines.push_back(l);
  }
  out.conveyors.push_back(c);
 }
 return true;
}
bool same(const Recruitment&a,const Recruitment&b){return same_inventory(a.base,b.base)&&a.conveyors==b.conveyors;}
std::string listing(const Recruitment&s,std::string_view tag){
 std::ostringstream o;o<<"{\"ok\":true,\"operation\":\"native_recruitment_v3\",\"schema\":\"iron.native-recruitment.v3\",\"experimental\":false,\"live_validated\":true,\"country\":"<<json_quote(tag)<<",\"date_raw\":"<<s.base.date<<",\"paused\":true,\"training_scale\":100000,\"templates\":[";
 for(std::size_t i=0;i<s.base.templates.size();++i){auto&t=s.base.templates[i];if(i)o<<',';o<<"{\"template_handle\":"<<json_quote(handle(t.id))<<",\"name\":"<<json_quote(t.name)<<'}';}
 o<<"],\"conveyors\":[";
 for(std::size_t i=0;i<s.conveyors.size();++i){auto&c=s.conveyors[i];if(i)o<<',';o<<"{\"conveyor_handle\":"<<json_quote(handle(c.id))<<",\"template_handle\":"<<json_quote(handle(c.template_id))<<",\"name\":"<<json_quote(c.name)<<",\"location\":"<<c.location<<",\"amount\":"<<c.amount<<",\"lines\":[";
 for(std::size_t j=0;j<c.lines.size();++j){auto&l=c.lines[j];if(j)o<<',';o<<"{\"line_handle\":"<<json_quote(handle(l.id))<<",\"amount\":"<<l.amount<<",\"normal_deploy_gate\":"<<(l.deployable?"true":"false")<<",\"training_raw\":"<<(l.deployment?std::to_string(l.training):"null")<<",\"max_training_raw\":"<<(l.deployment?std::to_string(l.max_training):"null")<<",\"manpower\":null,\"equipment\":null,\"logistics_source\":\"matching_save_required\"}";}
 o<<"]}";}
 o<<"],\"units\":[";for(std::size_t i=0;i<s.base.units.size();++i){if(i)o<<',';o<<json_quote(handle(s.base.units[i].id));}o<<"],\"unit_templates\":{";for(std::size_t i=0;i<s.base.units.size();++i){auto&u=s.base.units[i];if(i)o<<',';auto t=std::find_if(s.base.templates.begin(),s.base.templates.end(),[&](auto&v){return v.pointer==u.primary;});o<<json_quote(handle(u.id))<<':'<<(t==s.base.templates.end()?"null":json_quote(handle(t->id)));}return o.str()+"}}";
}
bool pins(A image);
std::string operation(A image,std::string_view payload){
 if(!pins(image))return failure("recruitment PE witnesses mismatch");
 if(payload=="status")return "{\"ok\":true,\"operation\":\"native_recruitment_v3\",\"experimental\":false,\"live_validated\":true,\"ready\":true,\"abi_ready\":true,\"primitive_live_validation_basis\":\"priority5_recruitment_live_native_acceptance_same_hour_full_save\",\"normal_command_queue\":true,\"create\":true,\"set_location\":true,\"remove\":true,\"deploy\":true,\"deploy_gate\":\"each_line_d47cb0_training_equipment_location\"}";
 auto w=words(payload);int date{},count{},location{};std::uint64_t id{};
 bool list=w.size()==3&&w[0]=="list";
 bool create=!w.empty()&&(w[0]=="build_create"||w[0]=="post_create");
 bool remove=!w.empty()&&(w[0]=="build_remove"||w[0]=="post_remove");
 bool deploy=!w.empty()&&(w[0]=="build_deploy"||w[0]=="post_deploy");
 bool loc=!w.empty()&&(w[0]=="build_location"||w[0]=="post_location");
 bool post=!w.empty()&&w[0].starts_with("post_");
 if((!list&&(!create&&!remove&&!deploy&&!loc))||w.size()!=(list?3u:loc?6u:5u)||w[1].size()!=3||!number(w[2],date))return failure("expected list TAG DATE or build/post_create/remove/deploy TAG DATE CONVEYOR_COUNT HANDLE; location adds PROVINCE");
 for(char c:w[1])if(c<'A'||c>'Z')return failure("invalid country tag");
 if(!list&&(!number(w[3],count)||count<0||!number(w[4],id,16)||!(id>>32)||(loc&&(!number(w[5],location)||location<=0))))return failure("invalid exact inventory/handle/location");
 Recruitment before;std::string error;if(!capture(image,w[1],date,before,error))return failure(error);
 if(list)return listing(before,w[1]);
 if(before.conveyors.size()!=static_cast<std::size_t>(count))return failure("conveyor inventory count changed");
 A target{};if(create){auto t=std::find_if(before.base.templates.begin(),before.base.templates.end(),[&](auto&x){return x.id==id;});if(t==before.base.templates.end())return failure("template absent from own inventory");target=t->pointer;}
 else {auto c=std::find_if(before.conveyors.begin(),before.conveyors.end(),[&](auto&x){return x.id==id;});if(c==before.conveyors.end())return failure("conveyor absent from own inventory");target=c->pointer;
 if(deploy&&(c->lines.empty()||std::any_of(c->lines.begin(),c->lines.end(),[](auto&l){return !l.deployable;})))return failure("normal line deployment gate rejected training/equipment/location");}
 A ctor=create?0x1c2ebd0:remove?0x1c2ef50:deploy?0x1c2edb0:0x1c2f1f0;
 A expected_vt=create?0x2abfd10:remove?0x2ac0610:deploy?0x2ac03d0:0x2abff50;
 A command=reinterpret_cast<A>(engine<Allocate>(image,0x25a01dc)(create||loc?0x38:0x30));if(!command)return failure("allocation failed");
 using Ctor=void*(__fastcall*)(void*,void*,int);engine<Ctor>(image,ctor)(reinterpret_cast<void*>(command),reinterpret_cast<void*>(target),loc?location:0);
 A vt{};std::uint64_t actual{};int parameter{};
 bool verified=read(command,vt)&&vt==image+expected_vt&&read(command+0x28,actual)&&actual==id;
 if(create||loc)verified=verified&&read(command+0x30,parameter)&&parameter==(loc?location:0);
 using Gate=bool(__fastcall*)(void*,void*);
 bool can=verified&&engine<Gate>(image,create?0x1c2dd80:loc?0x1c31950:0x1c316e0)(reinterpret_cast<void*>(command),nullptr);
 Recruitment probe;bool unchanged=capture(image,w[1],date,probe,error)&&same(before,probe);
 // All four commands have normal scalar deleting destructors in their vtable.
 A destructor{};read(expected_vt+image,destructor);auto destroy=reinterpret_cast<Destroy>(destructor);
 if(!verified||!unchanged){destroy(reinterpret_cast<void*>(command),1);return failure(!verified?"constructor identity mismatch":"constructor probe changed inventory");}
 bool posted=false;
 if(post&&can){A clock{};read(image+0x33ddb10,clock);using Queue=void*(__fastcall*)(void*);using Post=bool(__fastcall*)(void*,void*,unsigned char);void*q=engine<Queue>(image,0xb8e400)(reinterpret_cast<void*>(clock));if(!q){destroy(reinterpret_cast<void*>(command),1);return failure("normal queue unavailable");}posted=engine<Post>(image,0x22c4250)(q,reinterpret_cast<void*>(command),0);}
 else destroy(reinterpret_cast<void*>(command),1);
 std::ostringstream o;o<<"{\"ok\":true,\"operation\":\"native_recruitment_v3\",\"experimental\":false,\"posted\":"<<(posted?"true":"false")<<",\"can_execute\":"<<(can?"true":"false")<<",\"normal_constructor_verified\":true,\"probe_snapshot_unchanged\":true,\"effect_verified\":false,\"requires_independent_list_and_save\":true,\"target_handle\":"<<json_quote(handle(id))<<",\"action\":"<<json_quote(create?"create":loc?"location":remove?"remove":"deploy")<<",\"country\":"<<json_quote(w[1])<<",\"date_raw\":"<<date<<",\"conveyor_count_before\":"<<count<<",\"location\":"<<location<<'}';return o.str();
}
bool pins(A image){return iron::sidecar::pin(image, 0x1168ae0, "40534883ec50488bd9488d4c2430e8dd6efbfe90") &&
iron::sidecar::pin(image, 0xc07690, "48895c2410574883ec30803d707fa80200488bd9") &&
iron::sidecar::pin(image, 0x2284870, "4883ec288b013d681200007624488b056cb32701") &&
iron::sidecar::pin(image, 0x7171e0, "488b8188150000c3cccccccccccccccc488b4130") &&
iron::sidecar::pin(image, 0x2572db0, "40534883ec304c8b02488bd9498bc048c1f80f48") &&
iron::sidecar::pin(image, 0x25a01dc, "40534883ec20488bd9eb0f488bcbe89dea040085") &&
iron::sidecar::pin(image, 0x1c2ebd0, "48895c241048894c2408574883ec30418bd8488b") &&
iron::sidecar::pin(image, 0x1c2ef50, "48894c2408534883ec30488bd9c6410800c7410c") &&
iron::sidecar::pin(image, 0x1c2edb0, "48894c2408534883ec30488bd9c6410800c7410c") &&
iron::sidecar::pin(image, 0x1c2f1f0, "48895c241048894c2408574883ec30418bf8488b") &&
iron::sidecar::pin(image, 0x1c2dd80, "4883c128e997d0b1fecccccccccccccc48896c24") &&
iron::sidecar::pin(image, 0x1c316e0, "4883c128e917feffffcccccccccccccc40534883") &&
iron::sidecar::pin(image, 0x1c31950, "488bc44889581048897018488978205541544155") &&
iron::sidecar::pin(image, 0xb8e400, "488b8930050000488b0148ffa088000000cccccc") &&
iron::sidecar::pin(image, 0x22c4250, "48895c2408555657488dac2470ffffff4881ec90") &&
iron::sidecar::pin(image, 0xd47cb0, "48895c2410574883ec40488bfa488bd9488b4930") &&
iron::sidecar::pin(image, 0xd477b0, "48895c241048897424205557415441564157488d") &&
iron::sidecar::pin(image, 0xd4a190, "40574883ec3083794c00488bf97f0832c04883c4") &&
iron::sidecar::pin(image, 0xd48ad0, "48895c24085556574154415541564157488d6c24") &&
iron::sidecar::pin(image, 0xd70c90, "48895c24084889742418574883ec20418bd8488b") &&
iron::sidecar::pin(image, 0xd74700, "48895c2408574883ec30803d00af910200488bf9") &&
iron::sidecar::pin(image, 0xd71a10, "48895c2408574883ec30803df0db910200488bf9") &&
iron::sidecar::pin(image, 0xd4b400, "40534883ec20488bd989514ce8afe4ffff4885c0") &&
iron::sidecar::pin(image, 0xe220f0, "40534883ec20488d05a3d39701488bd9488901f6") &&
iron::sidecar::pin(image, 0x244930, "40534883ec20488d0563ab5502488bd9488901f6") &&
iron::sidecar::pin(image, 0x244930, "40534883ec20488d0563ab5502488bd9488901f6") &&
iron::sidecar::pin(image, 0xe220f0, "40534883ec20488d05a3d39701488bd9488901f6");}
const char* __cdecl callback(A image,const char* payload){static thread_local std::string result;result=image==registered_image?operation(image,payload):failure("image base mismatch");return result.c_str();}
DWORD WINAPI initialize(void*){registered_image=reinterpret_cast<A>(GetModuleHandleW(nullptr));auto b=GetModuleHandleW(L"iron_bridge.dll");auto add=b?reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(b,"IronRegisterOperation")):nullptr;if(!add)return 11;if(!pins(registered_image))return 13;return add("native_recruitment_v3",callback);}
}
#ifndef IRON_RECRUITMENT_TEST_HOST
BOOL WINAPI DllMain(HINSTANCE module,DWORD reason,LPVOID){if(reason==DLL_PROCESS_ATTACH){DisableThreadLibraryCalls(module);auto t=CreateThread(nullptr,0,iron::recruitment::initialize,nullptr,0,nullptr);if(!t)return FALSE;CloseHandle(t);}return TRUE;}
#endif
