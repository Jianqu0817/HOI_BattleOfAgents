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
#include "game_build.hpp"
#include "sidecar_pins.hpp"

namespace {
std::uintptr_t registered_image{};
bool disband_ready{};
bool deploy_ready{};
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
std::string disband_wing(std::uintptr_t image, const Country& owner, const std::vector<Wing>& wings,
                         const std::vector<std::string_view>& args) {
    if (!disband_ready) return error("wing disband is unavailable on this build");
    if (args.size() != 7) return error("expected disband TAG DATE OWNED_WINGS WING BASE COUNT");
    unsigned date{}, current{}, expected_count{};
    std::uint64_t wing_handle{}, base_handle{};
    std::vector<std::uint64_t> inventory;
    if (!number(args[2], date) || !read(owner.state + 0x468, current) || date != current ||
        owner.index != owner.played) return error("wing disband requires current played country and matching date");
    if (!handles(args[3], inventory) || inventory.size() != wings.size())
        return error("owned wing inventory changed");
    const Wing* selected{};
    if (!handle(args[4], wing_handle) || !handle(args[5], base_handle) ||
        !number(args[6], expected_count)) return error("invalid frozen wing");
    for (std::size_t i = 0; i < wings.size(); ++i) {
        if (wings[i].handle != inventory[i]) return error("owned wing inventory changed");
        if (wings[i].handle == wing_handle) selected = &wings[i];
    }
    if (!selected || selected->base != base_handle || selected->destination ||
        selected->split_basis != expected_count) return error("selected grounded wing changed");
    std::vector<Base> ground_bases;
    if (!bases(image, owner, ground_bases)) return error("ground air base catalog unavailable");
    bool grounded{};
    for (const auto& base : ground_bases) grounded |= base.handle == base_handle;
    if (!grounded) return error("requires an ordinary ground air base");

    std::uintptr_t idler{};
    unsigned char paused{};
    if (!read(image + 0x33ddb10, idler) || !typed(image, idler, 0x29e58d8) ||
        !read(idler + 0x6c1, paused) || paused != 1) return error("operation requires paused game");
    using Queue = void* (__fastcall*)(void*);
    using Allocate = void* (__fastcall*)(std::size_t);
    using Construct = void* (__fastcall*)(void*, const int*, void*);
    using Destroy = void* (__fastcall*)(void*, unsigned);
    using Can = bool (__fastcall*)(void*, void*);
    using Post = bool (__fastcall*)(void*, void*, unsigned char);
    auto queue = reinterpret_cast<Queue>(image + 0xb8e400)(reinterpret_cast<void*>(idler));
    if (!queue) return error("queue unavailable");
    auto command = reinterpret_cast<Allocate>(image + 0x25a01dc)(0x48);
    if (!command) return error("allocation failed");
    reinterpret_cast<Construct>(image + 0x19cb900)(command, &owner.index, reinterpret_cast<void*>(selected->pointer));
    const auto address = reinterpret_cast<std::uintptr_t>(command);
    std::uintptr_t wing_refs{};
    int count{}, country_tag{};
    std::uint64_t actual_wing{};
    const auto destroy = reinterpret_cast<Destroy>(image + 0xf012e0);
    if (!typed(image, address, 0x2a974e8) || !read(address + 0x28, wing_refs) || !wing_refs ||
        !read(address + 0x34, count) || count != 1 || !read(wing_refs, actual_wing) || actual_wing != wing_handle ||
        !read(address + 0x40, country_tag) || country_tag != owner.index) {
        destroy(command, 1);
        return error("disband command fields failed verification");
    }
    const bool can = reinterpret_cast<Can>(image + 0x19d3aa0)(command, nullptr);
    const bool posted = args[0] == "post_disband" && can;
    bool accepted{};
    if (posted) accepted = reinterpret_cast<Post>(image + 0x22c4250)(queue, command, 0);
    else destroy(command, 1);
    const auto flag = [](bool truth) { return truth ? "true" : "false"; };
    std::ostringstream out;
    out << "{\"ok\":" << flag(args[0] == "build_disband" || accepted)
        << ",\"constructed_verified\":true,\"can_execute\":" << flag(can)
        << ",\"posted\":" << flag(posted) << ",\"queue_accepted\":" << flag(accepted)
        << ",\"scope\":\"own_grounded_wing\",\"effect_status\":\"unknown\",\"cost_status\":\"unknown\",\"before\":";
    wing_json(out, *selected);
    out << '}';
    return out.str();
}

struct AirStock {
    std::uintptr_t definition{};
    std::int64_t quantity{};
    std::string key;
};

bool deployment_key(std::uintptr_t definition, std::string& key) {
    auto string = definition + 0x18;
    std::size_t size{}, capacity{};
    if (!read(string + 0x10, size) || !read(string + 0x18, capacity) ||
        !size || size > 64 || capacity < size || (capacity > 15 && !read(string, string))) return false;
    key.resize(size);
    SIZE_T count{};
    if (!ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(string), key.data(), key.size(), &count) ||
        count != key.size()) return false;
    for (const auto ch : key)
        if (!((ch >= 'a' && ch <= 'z') || (ch >= 'A' && ch <= 'Z') ||
              (ch >= '0' && ch <= '9') || ch == '_' || ch == '-')) return false;
    return true;
}

bool find_air_stock(std::uintptr_t image, const Country& owner, std::uint64_t handle, AirStock& out) {
    if (static_cast<std::uint32_t>(handle) != 70) return false;
    using Resolve = std::uintptr_t (__fastcall*)(const std::uint64_t*);
    const auto variant = reinterpret_cast<Resolve>(image + 0x2284870)(&handle);
    std::uint64_t actual{};
    std::uintptr_t equipment_type{}, archetype{};
    if (!typed(image, variant, 0x29ce250) || !read(variant + 8, actual) || actual != handle ||
        !read(variant + 0x3f0, equipment_type) || !typed(image, equipment_type, 0x29b5e20) ||
        !read(equipment_type + 0x538, archetype) || !typed(image, archetype, 0x29b5e20)) return false;

    // Quick deployment takes a CSubUnitDefinition and pulls from its first equipment archetype.
    // The country's normal unit catalogue supplies the definition, not the equipment object.
    std::uintptr_t technologies{};
    std::vector<std::uintptr_t> definitions;
    if (!read(owner.pointer + 0xf70, technologies) || !technologies ||
        !array(technologies + 0x20, definitions)) return false;
    for (const auto definition : definitions) {
        std::uint64_t categories{};
        unsigned char active{};
        int equipment_count{};
        std::uintptr_t requirements{}, first{};
        if (!typed(image, definition, 0x2807710) || !read(definition + 0x10, active) || active != 1 ||
            !read(definition + 0x5a8, categories) || !(categories & 0x1f0037fc00ULL) ||
            !read(definition + 0x324, equipment_count) || equipment_count != 1 ||
            !read(definition + 0x318, requirements) || !requirements ||
            !read(requirements, first) || first != archetype) continue;
        if (out.definition) return false;
        out.definition = definition;
    }
    if (!out.definition || !deployment_key(out.definition, out.key)) return false;
    std::uintptr_t production{}, stock_owner{};
    if (!read(owner.pointer + 0xf68, production) || !production ||
        !read(production + 0x2a8, stock_owner) || stock_owner != owner.pointer) return false;
    using Stock = std::int64_t* (__fastcall*)(void*, std::int64_t*, void*);
    return reinterpret_cast<Stock>(image + 0x1094990)(reinterpret_cast<void*>(production + 0x200),
        &out.quantity, reinterpret_cast<void*>(variant)) == &out.quantity && out.quantity > 0;
}

std::string deploy_stock(std::uintptr_t image, const Country& owner, const std::vector<std::string_view>& args) {
    std::vector<std::uint64_t> candidates;
    if (!deploy_ready || args.size() != 3 || !handles(args[2], candidates))
        return error("expected deploy_stock TAG OWNED_STOCK_HANDLES");
    std::uintptr_t idler{};
    unsigned char paused{};
    if (!read(image + 0x33ddb10, idler) || !typed(image, idler, 0x29e58d8) ||
        !read(idler + 0x6c1, paused) || paused != 1) return error("operation requires paused game");
    std::ostringstream out;
    out << "{\"ok\":true,\"aircraft\":[";
    bool first = true;
    for (const auto handle : candidates) {
        AirStock stock;
        if (!find_air_stock(image, owner, handle, stock)) continue;
        if (!first) out << ',';
        first = false;
        out << "{\"handle\":\"0x" << std::hex << handle << std::dec << "\",\"quantity_raw\":" << stock.quantity << ",\"wing_definition\":\"" << stock.key << "\"}";
    }
    out << "]}";
    return out.str();
}

std::string deploy_wing(std::uintptr_t image, const Country& owner, const std::vector<Wing>& wings,
                        const std::vector<std::string_view>& args) {
    if (!deploy_ready) return error("wing deployment is unavailable on this build");
    if (args.size() != 7) return error("expected deploy TAG DATE OWNED_WINGS BASE EQUIPMENT STOCK_RAW");
    unsigned date{}, current{};
    std::int64_t expected_stock{};
    std::uint64_t base_handle{}, equipment_handle{};
    std::vector<std::uint64_t> inventory;
    if (!number(args[2], date) || !read(owner.state + 0x468, current) || date != current ||
        owner.index != owner.played) return error("wing deployment requires current played country and matching date");
    if (!handles(args[3], inventory) || inventory.size() != wings.size()) return error("owned wing inventory changed");
    for (std::size_t i = 0; i < wings.size(); ++i)
        if (wings[i].handle != inventory[i]) return error("owned wing inventory changed");
    const auto parsed = std::from_chars(args[6].data(), args[6].data() + args[6].size(), expected_stock);
    if (!handle(args[4], base_handle) || !handle(args[5], equipment_handle) ||
        parsed.ec != std::errc{} || parsed.ptr != args[6].data() + args[6].size() || expected_stock <= 0)
        return error("invalid frozen airport or aircraft stock");
    std::vector<Base> ground_bases;
    if (!bases(image, owner, ground_bases)) return error("ground air base catalog unavailable");
    const Base* base{};
    for (const auto& row : ground_bases) if (row.handle == base_handle) base = &row;
    if (!base) return error("requires an ordinary ground air base");
    std::uintptr_t idler{};
    unsigned char paused{};
    if (!read(image + 0x33ddb10, idler) || !typed(image, idler, 0x29e58d8) ||
        !read(idler + 0x6c1, paused) || paused != 1) return error("operation requires paused game");
    AirStock stock;
    if (!find_air_stock(image, owner, equipment_handle, stock) || stock.quantity != expected_stock)
        return error("own aircraft stock changed");

    using Queue = void* (__fastcall*)(void*);
    using Allocate = void* (__fastcall*)(std::size_t);
    using Construct = void* (__fastcall*)(void*, const int*, const int*, void*, void*, void*, void*, bool, void*);
    using Destroy = void* (__fastcall*)(void*, unsigned);
    using Can = bool (__fastcall*)(void*, void*);
    using Post = bool (__fastcall*)(void*, void*, unsigned char);
    auto queue = reinterpret_cast<Queue>(image + 0xb8e400)(reinterpret_cast<void*>(idler));
    if (!queue) return error("queue unavailable");
    auto command = reinterpret_cast<Allocate>(image + 0x25a01dc)(0xa8);
    if (!command) return error("allocation failed");
    const int normal_option{};
    reinterpret_cast<Construct>(image + 0x11ce180)(command, &owner.index, &normal_option,
        reinterpret_cast<void*>(base->pointer), nullptr, reinterpret_cast<void*>(stock.definition),
        nullptr, true, nullptr);
    const auto address = reinterpret_cast<std::uintptr_t>(command);
    std::uintptr_t type{};
    std::uint64_t actual_base{};
    int country_tag{}, option{};
    unsigned char explicit_stock{}, ground{};
    const auto destroy = reinterpret_cast<Destroy>(image + 0x11d3360);
    if (!typed(image, address, 0x2a11788) || !read(address + 0x28, country_tag) || country_tag != owner.index ||
        !read(address + 0x2c, option) || option != normal_option ||
        !read(address + 0x30, actual_base) || actual_base != base_handle ||
        !read(address + 0x78, explicit_stock) || explicit_stock ||
        !read(address + 0x80, type) || type != stock.definition ||
        !read(address + 0xa0, ground) || ground != 1) {
        destroy(command, 1);
        return error("deploy command fields failed verification");
    }
    const bool can = reinterpret_cast<Can>(image + 0x11eea20)(command, nullptr);
    const bool posted = args[0] == "post_deploy" && can;
    bool accepted{};
    if (posted) accepted = reinterpret_cast<Post>(image + 0x22c4250)(queue, command, 0);
    else destroy(command, 1);
    const auto flag = [](bool truth) { return truth ? "true" : "false"; };
    std::ostringstream out;
    out << "{\"ok\":" << flag(args[0] == "build_deploy" || accepted)
        << ",\"constructed_verified\":true,\"can_execute\":" << flag(can)
        << ",\"posted\":" << flag(posted) << ",\"queue_accepted\":" << flag(accepted)
        << ",\"scope\":\"automatic_own_aircraft_selection\",\"effect_status\":\"unknown\"}";
    return out.str();
}

std::string operation(std::uintptr_t image,std::string_view payload) {
    auto a=words(payload);
    if (a.size() == 1 && a[0] == "status")
        return std::string("{\"ok\":true,\"operation\":\"native_air_lifecycle_v2\",\"ready\":true,\"abi_ready\":true,\"live_validated\":true,\"experimental\":false,\"normal_command_queue\":true,\"air_split_half\":true,\"air_same_pool_consolidate\":true,\"same_date_save_inventory_verification_required\":true,\"air_full_wing_disband\":") + (disband_ready ? "true" : "false") + ",\"air_ground_wing_deploy\":" + (deploy_ready ? "true}" : "false}");
    if(a.size()<2)return error("expected list, bases, or a guarded air wing command");
    Country owner;if(!country(image,a[1],owner))return error("country resolver failed");
    if (a[0] == "deploy_stock") return deploy_stock(image, owner, a);
    if(a[0]=="bases_diag") {if(a.size()!=2)return error("bases_diag takes only country");return base_diagnostic(image,owner);}
    if(a[0]=="bases") {if(a.size()!=2)return error("bases takes only country");std::vector<Base> rows;if(!bases(image,owner,rows))return error("ground air base catalog validation failed");std::ostringstream out;out<<"{\"ok\":true,\"bases\":[";for(std::size_t i=0;i<rows.size();++i){if(i)out<<',';out<<"{\"handle\":\"0x"<<std::hex<<rows[i].handle<<std::dec<<"\",\"state_id\":"<<rows[i].region<<",\"kind\":\"ground\"}";}out<<"]}";return out.str();}
    std::vector<Wing> rows;if(!wings(image,owner,rows))return error("owned air wing validation failed");
    if (a[0] == "build_deploy" || a[0] == "post_deploy") return deploy_wing(image, owner, rows, a);
    if (a[0] == "build_disband" || a[0] == "post_disband") return disband_wing(image, owner, rows, a);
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

constexpr char merge_experience_operation[] = "native_air_merge_experience_v1";

struct WingMergeState {
    int capacity{};
    std::int64_t experience_raw{};
};

bool wing_merge_state(std::uintptr_t image, const Wing& wing, WingMergeState& state) {
    using Capacity = int (__fastcall*)(std::uintptr_t);
    state.capacity = reinterpret_cast<Capacity>(image + 0xfe35d0)(wing.pointer);
    return state.capacity > 0 && read(wing.pointer + 0x218, state.experience_raw) && state.experience_raw >= 0;
}

std::string merge_experience(std::uintptr_t image, const std::vector<std::string_view>& args) {
    if (args.size() == 1 && args[0] == "status")
        return "{\"ok\":true,\"operation\":\"native_air_merge_experience_v1\",\"ready\":true,\"read_only\":true}";
    if (args.size() != 3 || args[0] != "list") return error("expected list TAG DATE");
    Country owner;
    unsigned date{}, current{};
    std::uintptr_t clock{};
    unsigned char paused{};
    if (!country(image, args[1], owner) || owner.played != owner.index || !number(args[2], date)
        || !read(owner.state + 0x468, current) || current != date
        || !read(image + 0x33ddb10, clock) || !typed(image, clock, 0x29e58d8)
        || !read(clock + 0x6c1, paused) || paused != 1)
        return error("requires the current paused country and date");
    std::vector<Wing> own;
    std::vector<Base> ground;
    if (!wings(image, owner, own) || !bases(image, owner, ground))
        return error("original wing or ground airport inventory unavailable");

    std::ostringstream out;
    out << "{\"ok\":true,\"operation\":\"" << merge_experience_operation << "\",\"country\":\"" << args[1]
        << "\",\"date_raw\":" << date << ",\"paused\":true,\"played\":true,\"wings\":[";
    bool first = true;
    for (const auto& wing : own) {
        if (wing.destination || !wing.split_basis) continue;
        bool located = false;
        for (const auto& base : ground) located |= base.handle == wing.base;
        if (!located) continue;
        WingMergeState facts;
        if (!wing_merge_state(image, wing, facts)) return error("stock merge capacity or wing experience unavailable");
        if (!first) out << ',';
        first = false;
        out << "{\"handle\":\"0x" << std::hex << wing.handle << "\",\"base_handle\":\"0x" << wing.base << std::dec
            << "\",\"count\":" << wing.split_basis << ",\"capacity\":" << facts.capacity
            << ",\"experience_raw\":" << facts.experience_raw << '}';
    }
    return out.str() + "]}";
}

const char* __cdecl merge_experience_callback(std::uintptr_t image,const char* payload) {
    static thread_local std::string result;
    result = image == registered_image ? merge_experience(image, words(payload)) : error("image base mismatch");
    return result.c_str();
}

bool lifecycle_abi_matches(std::uintptr_t image) {
    using iron::sidecar::pin;
    constexpr std::uintptr_t can_slot = 9 * sizeof(std::uintptr_t);
    return pin(image, 0x1168ae0, "40534883ec50488bd9488d4c2430e8dd6efbfe90488d4c24")
        && pin(image, 0xc07690, "48895c2410574883ec30803d707fa80200488bd90f84dd00")
        && pin(image, 0xb8e400, "488b8930050000488b0148ffa0880000")
        && pin(image, 0x25a01dc, "40534883ec20488bd9eb0f488bcbe89dea040085c0741348")
        && pin(image, 0x22c4250, "48895c2408555657488dac2470ffffff4881ec9001000048")
        && pin(image, 0x19ccc90, "48895c241048894c2408574883ec20418bd8488bf9c64108")
        && pin(image, 0x19cc800, "48895c24184889742420488954241048894c2408574883ec")
        && pin(image, 0x19d4c40, "48895c2408574883ec20488bf94883c128e8ba7a81ff84c0")
        && pin(image, 0x19d46f0, "48895c2408574883ec20837934007433488b592848634134")
        && pin(image, 0xe220f0, "40534883ec20488d05a3d39701488bd9488901f6c201740a")
        && pin(image, 0x13e0570, "48895c2408574883ec208bfa488bd9488b51284885d27420")
        && pin(image, 0x11f6f0, "40534883ec208b159c43570333c0488901488bd948894108")
        && pin(image, 0x1e25c0, "48896c2418488974242041564883ec204863410c488bf18b")
        && pin(image, 0x19cccf0, "48895c241048894c24085556574883ec30410fb6e9498bf0")
        && pin(image, 0x19d4cc0, "48895c24084889742410574883ec20488bf14883c128e835")
        && pin(image, 0xe220c0, "40534883ec20488d05d3d39701488bd9488901f6c201740a")
        && pin(image, 0x19cc880, "48895c241048894c2408574883ec20418bd8488bf9c64108")
        && pin(image, 0x19cc7a0, "48895c241048894c2408574883ec20418bd8488bf9c64108")
        && pin(image, 0x19d46d0, "4883ec284883c128e8338081ff84c00f95c04883c428c3cc")
        && typed(image, image + 0x2a96e28, 0xe220f0)
        && typed(image, image + 0x2a96e28 + can_slot, 0x19d4c40)
        && typed(image, image + 0x2a96ee8, 0x13e0570)
        && typed(image, image + 0x2a96ee8 + can_slot, 0x19d46f0)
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
    if (build == &iron::game_build::v1_19_5_0 && !lifecycle_abi_matches(registered_image)) return 13;
    if (build == &iron::game_build::v1_19_5_0) {
        using iron::sidecar::pin;
        disband_ready = pin(registered_image, 0x19cb900, "48895c242048894c24085556574883ec30498bf0488bda48")
            && pin(registered_image, 0x19d3aa0, "48895c240848896c2410488974241848897c242041544156")
            && pin(registered_image, 0xf012e0, "48895c2408574883ec208bfa488bd9488b51284885d27420")
            && typed(registered_image, registered_image + 0x2a974e8, 0xf012e0)
            && typed(registered_image, registered_image + 0x2a974e8 + 9 * sizeof(std::uintptr_t), 0x19d3aa0);
        deploy_ready = pin(registered_image, 0x11ce180, "48894c2408534883ec30488bd9c6410800c7410cffffffff")
            && pin(registered_image, 0x11d3360, "48895c24084889742410574883ec20488d0512e483018bf2")
            && pin(registered_image, 0x11eea20, "488bc4488958105556574154415541564157488da848fcff")
            && pin(registered_image, 0x2284870, "4883ec288b013d681200007624488b056cb327014885c074")
            && pin(registered_image, 0x1094990, "48895c241048896c24184889742420574883ec30498b80f0")
            && typed(registered_image, registered_image + 0x2a11788, 0x11d3360)
            && typed(registered_image, registered_image + 0x2a11788 + 9 * sizeof(std::uintptr_t), 0x11eea20);
    }
    const unsigned legacy = add("native_air_lifecycle_v2", callback);
    if (build == &iron::game_build::v1_19_5_0 && iron::sidecar::pin(registered_image, 0xfe35d0, "40534883ec30803d34c06a02004889742448488bf17455")) {
        const unsigned quotes = add(merge_experience_operation, merge_experience_callback);
        if (quotes == 0 && legacy == 2) return 0;
    }
    return legacy;
}
}
#ifndef IRON_AIR_OPERATIONS_TEST_HOST
BOOL WINAPI DllMain(HINSTANCE module,DWORD reason,LPVOID) {if(reason==DLL_PROCESS_ATTACH){DisableThreadLibraryCalls(module);auto thread=CreateThread(nullptr,0,initialize,nullptr,0,nullptr);if(!thread)return FALSE;CloseHandle(thread);}return TRUE;}
#endif
