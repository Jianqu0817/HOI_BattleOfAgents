#include <array>
#include <cstddef>

#include "army_special_plan_stock.hpp"

namespace {
using namespace iron::stock_army_plan;
constexpr char operation[]="native_army_command_ability_v6";
constexpr Address ability_table=0x2a013e8;
constexpr Address command_table=0x2a12f88;
constexpr std::int64_t point_scale=100000;

bool key_at(Address where,std::string& key) {
    Address address=where;
    std::uint64_t length{}, capacity{};
    if (!read(where+0x10,length) || !read(where+0x18,capacity) || !length || length>96 || capacity<length
        || (capacity>15 && (!read(where,address) || !address))) return false;
    SIZE_T copied{};
    key.resize(length);
    if (!ReadProcessMemory(GetCurrentProcess(),reinterpret_cast<void*>(address),key.data(),key.size(),&copied)
        || copied!=key.size()) return false;
    return std::all_of(key.begin(),key.end(),[](char c) {
        return (c>='a' && c<='z') || (c>='A' && c<='Z') || (c>='0' && c<='9') || c=='_';
    });
}

struct Ability {
    Address pointer{};
    std::string key;
    int kind{}, duration{}, cooldown{};
};

bool catalogue(std::vector<Ability>& result) {
    Address registry{};
    std::vector<Address> pointers;
    if (!read(image+0x33dd1e8,registry) || !registry || !list_at(registry+0x28,pointers)) return false;
    for (Address at:pointers) {
        if (!typed(at,ability_table)) continue;
        Ability ability{at};
        unsigned char defined{}, allocated{}, toggle{};
        if (!read(at+0x10,defined) || !read(at+0x90,ability.kind) || !read(at+0x94,allocated)
            || !read(at+0xa8,ability.duration) || !read(at+0xac,ability.cooldown)
            || !read(at+0x2e8,toggle)) return false;
        if (!defined || ability.kind!=0 || allocated || toggle || ability.duration<=0 || !key_at(at+0x70,ability.key)) continue;
        result.push_back(std::move(ability));
    }
    return !result.empty();
}

bool commander(const iron::NativeArmyGroup& army,Address& leader,Handle& handle) {
    if (!read(army.pointer+0x88,leader)) return false;
    if (!leader) {
        handle=0;
        return true;
    }
    using Resolve = Address (__fastcall*)(const Handle*);
    Handle assigned{};
    return typed(leader,0x29d2648) && read(leader+8,handle) && handle
        && reinterpret_cast<Resolve>(image+0x2284870)(&handle)==leader
        && read(leader+0x1048,assigned) && assigned==army.handle;
}

struct Active {
    std::string key;
    Handle leader{};
    int start{};
    std::int64_t duration{}, remaining{};
};

bool active_abilities(Address country,const iron::NativeArmySnapshot& own,std::vector<Active>& result) {
    Address data{};
    int capacity{}, count{};
    if (!read(country+0x15b8,data) || !read(country+0x15c0,capacity) || !read(country+0x15c4,count)
        || capacity<count || count<0 || count>20000 || (count && !data)) return false;
    std::unordered_map<Address,Handle> ids;
    for (const auto& group : own.armies) {
        Address leader{};
        Handle handle{};
        if (!commander(group,leader,handle)) return false;
        if (leader) ids.emplace(leader,handle);
    }
    for (int index=0;index<count;++index) {
        const auto row=data+static_cast<Address>(index)*0x58;
        Address ability{}, target{}, timer{};
        unsigned char cooling{};
        if (!read(row,ability) || !read(row+0x10,target) || !read(row+0x40,timer) || !read(row+0x48,cooling)) return false;
        if (timer || cooling || !ids.contains(target)) continue;
        Active item;
        item.leader=ids.at(target);
        int lifetime{};
        if (!typed(ability,ability_table) || !key_at(ability+0x70,item.key)
            || !read(row+0x30,item.start) || !read(ability+0xa8,lifetime)) return false;
        if (item.start>0 && item.start<=own.date_raw && lifetime>0 && own.date_raw-item.start<lifetime) {
            item.duration=static_cast<std::int64_t>(lifetime)*point_scale;
            item.remaining=static_cast<std::int64_t>(lifetime-(own.date_raw-item.start))*point_scale;
            result.push_back(std::move(item));
        }
    }
    return true;
}

struct Quote {
    bool available{};
    std::int64_t cost{}, duration{};
    const char* reason="available";
};

Quote quote_commander(Address country,const int& tag,const Ability& ability,Address leader) {
    Quote quote;
    if (!leader) {
        quote.reason="no_army_commander";
        return quote;
    }
    alignas(16) std::array<std::byte,0x100> storage{};
    auto* context=storage.data();
    using Init = void* (__fastcall*)(void*);
    using Drop = void (__fastcall*)(void*);
    using SetCountry = void (__fastcall*)(void*,const int*,unsigned char);
    using SetUnit = void (__fastcall*)(void*,Address,unsigned char);
    using GetUnit = Address (__fastcall*)(void*);
    using Allowed = bool (__fastcall*)(Address,void*);
    using CountryGate = bool (__fastcall*)(Address,Address,void*,void*);
    using ActiveGate = bool (__fastcall*)(Address,Address,void*,unsigned char*,int*);
    using Term = std::int64_t* (__fastcall*)(Address,std::int64_t*,void*);
    using FixedPoint = std::int64_t* (__fastcall*)(Address,std::int64_t*,int);
    using InactiveUnit = bool (__fastcall*)(Address);
    reinterpret_cast<Init>(image+0x57bee0)(context);
    reinterpret_cast<SetCountry>(image+0x581970)(context,&tag,1);
    reinterpret_cast<SetUnit>(image+0x582c90)(context,leader,0);
    std::int64_t units_blocked{};
    int elapsed{};
    unsigned char cooldown{};
    // The stock button submits CUnitLeader refs, not the controlled divisions.
    if (reinterpret_cast<GetUnit>(image+0x57cbd0)(context)!=leader)
        quote.reason="native_commander_scope_unavailable";
    else if (!reinterpret_cast<Allowed>(image+0x1090d70)(ability.pointer,context))
        quote.reason="unit_ability_scope";
    else if (reinterpret_cast<ActiveGate>(image+0x747d70)(country,ability.pointer,context,&cooldown,&elapsed))
        quote.reason="already_active";
    else if (cooldown)
        quote.reason="cooldown";
    else if (reinterpret_cast<InactiveUnit>(image+0xc73560)(leader))
        quote.reason="stock_unit_status";
    else if (reinterpret_cast<FixedPoint>(image+0x5a5210)(leader+0x298,&units_blocked,0x169)!=&units_blocked
             || units_blocked)
        quote.reason="unit_modifier_blocks_ability";
    else if (!reinterpret_cast<CountryGate>(image+0x7254d0)(country,ability.pointer,context,nullptr))
        quote.reason="stock_can_execute";
    else {
        quote.duration=static_cast<std::int64_t>(ability.duration)*point_scale;
        quote.available=reinterpret_cast<Term>(image+0x108fd70)(ability.pointer,&quote.cost,context)==&quote.cost
            && quote.cost>=0;
        if (!quote.available) quote.reason="stock_price_unavailable";
    }
    reinterpret_cast<Drop>(image+0x57c5f0)(context);
    return quote;
}

void active_json(std::ostream& out,const std::vector<Active>& active) {
    out << '[';
    for (std::size_t i=0;i<active.size();++i) {
        if (i) out << ',';
        const auto& row=active[i];
        out << "{\"ability\":\"" << row.key << "\",\"leader_handle\":";
        handle_json(out,row.leader);
        out << ",\"started_raw\":" << row.start << ",\"duration_hours_raw\":" << row.duration
            << ",\"remaining_hours_raw\":" << row.remaining << '}';
    }
    out << ']';
}

std::string request(std::string_view wire) {
    const auto args=words(wire);
    if (args.size()==1 && args[0]=="status")
        return "{\"ok\":true,\"operation\":\"native_army_command_ability_v6\",\"ready\":true,\"normal_command_queue\":true}";
    const bool list=args.size()==2 && args[0]=="list";
    const bool quote=args.size()==5 && args[0]=="quote";
    const bool post=!args.empty() && args[0]=="normalPost";
    const bool build=!args.empty() && args[0]=="build";
    if (!list && !quote && !((post || build) && args.size()==8))
        return error("expected list TAG, quote TAG date army ability, or an exact guarded timed command");

    iron::NativeArmySnapshot own;
    Address clock{};
    std::string reason;
    std::int64_t balance{};
    std::vector<Active> active;
    std::vector<Ability> abilities;
    if (!iron::read_native_army_snapshot(image,args[1],own,reason) || !paused_actor(own,clock))
        return error("requires original armies of the current paused country");
    using Country = Address (__fastcall*)(const int*);
    const auto country=reinterpret_cast<Country>(image+0xc07bf0)(&own.country);
    if (!typed(country,0x2864730) || !read(country+0x1f0,balance) || balance<0
        || !catalogue(abilities) || !active_abilities(country,own,active))
        return error("stock ability catalog, timing or command power unavailable");

    std::ostringstream out;
    out << std::boolalpha << "{\"ok\":true,\"operation\":\"" << operation << "\",\"country\":\"" << args[1]
        << "\",\"date_raw\":" << own.date_raw << ",\"played\":true,\"paused\":true,\"command_power_raw\":" << balance
        << ",\"fixed_point_scale\":" << point_scale;
    if (list) {
        out << ",\"memberships\":[";
        for (std::size_t i=0;i<own.units.size();++i) {
            if (i) out << ',';
            out << "{\"unit_handle\":";
            handle_json(out,own.units[i].handle);
            out << ",\"group_handle\":";
            handle_json(out,own.units[i].army_handle);
            out << '}';
        }
        out << "],\"armies\":[";
        for (std::size_t i=0;i<own.armies.size();++i) {
            if (i) out << ',';
            const auto& army=own.armies[i];
            out << "{\"group_handle\":";
            handle_json(out,army.handle);
            out << ",\"member_handles\":";
            handles_json(out,army.member_handles);
            Address leader{};
            Handle handle{};
            if (!commander(army,leader,handle)) return error("current army commander identity changed");
            out << ",\"leader_handle\":";
            if (handle) handle_json(out,handle); else out << "null";
            out << '}';
        }
        out << "],\"timed_abilities\":[";
        for (std::size_t i=0;i<abilities.size();++i) {
            if (i) out << ',';
            out << '"' << abilities[i].key << '"';
        }
        out << "],\"active\":";
        active_json(out,active);
        return out.str()+'}';
    }

    int date{};
    Handle group_id{};
    if (!resolve_number(args[2],date) || date!=own.date_raw || !resolve_number(args[3],group_id,16))
        return error("wrong current date or army handle");
    const auto group=std::find_if(own.armies.begin(),own.armies.end(),[&](const auto& army){return army.handle==group_id;});
    const auto ability=std::find_if(abilities.begin(),abilities.end(),[&](const auto& row){return row.key==args[4];});
    if (group==own.armies.end() || ability==abilities.end()) return error("choose a current ordinary army and original timed ability");
    Address leader{};
    Handle leader_handle{};
    if (!commander(*group,leader,leader_handle)) return error("army commander identity changed");
    const auto offer=quote_commander(country,own.country,*ability,leader);
    out << ",\"group_handle\":";
    handle_json(out,group_id);
    out << ",\"leader_handle\":";
    if (leader_handle) handle_json(out,leader_handle); else out << "null";
    out << ",\"ability\":\"" << ability->key << "\",\"available\":" << offer.available
        << ",\"reason\":\"" << offer.reason << "\",\"command_power_cost_raw\":";
    if (offer.available) out << offer.cost; else out << "null";
    out << ",\"duration_hours_raw\":";
    if (offer.available) out << offer.duration; else out << "null";
    if (quote) return out.str()+'}';

    std::int64_t expected_balance{}, expected_cost{};
    Handle expected_leader{};
    if (!offer.available || !resolve_number(args[5],expected_balance) || expected_balance!=balance
        || !resolve_number(args[6],expected_cost) || expected_cost!=offer.cost || expected_cost>balance
        || !resolve_number(args[7],expected_leader,16) || !expected_leader || expected_leader!=leader_handle
        || !paused_actor(own,clock))
        return error("commander, cost, balance, eligibility or paused player changed");
    const std::vector<Handle> selected{leader_handle};

    using GetQueue = Address (__fastcall*)(Address);
    using Allocate = Address (__fastcall*)(std::size_t);
    const auto queue=reinterpret_cast<GetQueue>(image+0xb8e400)(clock);
    if (!queue) return error("normal command queue unavailable");
    const auto command=reinterpret_cast<Allocate>(image+0x25a01dc)(0x78);
    if (!command) return error("cannot allocate stock timed ability command");
    struct Selection { const Handle* data; int capacity,count; Address allocator; };
    const int n=static_cast<int>(selected.size());
    const Selection units{selected.data(),n,n,0};
    using Construct = Address (__fastcall*)(Address,Address,const int*,const Selection*,unsigned char);
    using Destroy = void* (__fastcall*)(void*,unsigned);
    using Can = bool (__fastcall*)(Address,void*);
    using Post = bool (__fastcall*)(Address,Address,unsigned char);
    const auto built=reinterpret_cast<Construct>(image+0x11d22b0)(command,ability->pointer,&own.country,&units,0);
    const auto drop=reinterpret_cast<Destroy>(image+0x11d3a90);
    int built_country{};
    Address built_scope{};
    unsigned char cancel{};
    std::string built_key;
    std::vector<Handle> built_units;
    if (built!=command || !typed(command,command_table) || !read(command+0x28,built_country) || built_country!=own.country
        || !key_at(command+0x30,built_key) || built_key!=ability->key
        || !list_at(command+0x50,built_units) || built_units!=selected
        || !read(command+0x68,built_scope) || built_scope || !read(command+0x70,cancel) || cancel) {
        drop(reinterpret_cast<void*>(command),1);
        return error("original timed command did not preserve actor, ability and selected commander");
    }
    const bool can=reinterpret_cast<Can>(image+0x11f3f10)(command,nullptr);
    const bool submitted=post && can;
    const bool accepted=submitted && reinterpret_cast<Post>(image+0x22c4250)(queue,command,0);
    if (!submitted) drop(reinterpret_cast<void*>(command),1);
    out << ",\"constructed_verified\":true,\"can_execute\":" << can
        << ",\"posted\":" << submitted << ",\"queue_accepted\":" << accepted;
    return out.str()+",\"ability_effect\":null}";
}

const char* __cdecl callback(Address base,const char* wire) {
    static thread_local std::string out;
    out=base==image ? request(wire) : error("image mismatch");
    return out.c_str();
}

DWORD WINAPI initialize(void*) {
    image=reinterpret_cast<Address>(GetModuleHandleW(nullptr));
    const auto bridge=GetModuleHandleW(L"iron_bridge.dll");
    const auto add=bridge ? reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(bridge,"IronRegisterOperation")) : nullptr;
    if (!add) return 11;
    wchar_t exe[32768]{};
    if (!GetModuleFileNameW(nullptr,exe,32768)
        || iron::game_build::identify(iron::sidecar::hash_file(exe))!=&iron::game_build::v1_19_5_0) return 12;
    if (!(iron::sidecar::pin(image,0xc07bf0,"48895c2410574883ec30803d")
        && iron::sidecar::pin(image,0x57bee0,"33d2488d057f622d02488901")
        && iron::sidecar::pin(image,0x57cbd0,"4883ec284883c15083390075")
        && iron::sidecar::pin(image,0x57c5f0,"40534883ec20488d056b5b2d")
        && iron::sidecar::pin(image,0x581970,"48895c2408574883ec20488b")
        && iron::sidecar::pin(image,0x582c90,"48895c2408574883ec30488b")
        && iron::sidecar::pin(image,0x1090d70,"48895c240848896c24104889")
        && iron::sidecar::pin(image,0x747d70,"48895c241048896c24184889")
        && iron::sidecar::pin(image,0xc73560,"83b9840e0000000f95c0c3cc")
        && iron::sidecar::pin(image,0x5a5210,"48895c241848897424205748")
        && iron::sidecar::pin(image,0x7254d0,"488bc4488958184c89482048")
        && iron::sidecar::pin(image,0x108fd70,"48895c241048896c24184889")
        && iron::sidecar::pin(image,0x108fc50,"48895c241048896c24185657")
        && iron::sidecar::pin(image,0x11d22b0,"48895c241048896c24184889")
        && iron::sidecar::pin(image,0x1da45c0,"e8ebdc42ffeb03488bc74533")
        && iron::sidecar::pin(image,0x73220a,"83bba800000000751983bbac")
        && iron::sidecar::pin(image,0x11e87c0,"48895c241855565741544155")
        && iron::sidecar::pin(image,0xb8e400,"488b8930050000488b0148ff")
        && iron::sidecar::pin(image,0x25a01dc,"40534883ec20488bd9eb0f48")
        && iron::sidecar::pin(image,0x22c4250,"48895c2408555657488dac24"))) return 13;
    if (!typed(image+command_table,0x11d3a90) || !typed(image+command_table+9*8,0x11f3f10)
        || !typed(image+command_table+10*8,0x11e87c0)) return 14;
    return add(operation,callback);
}
}

BOOL WINAPI DllMain(HINSTANCE module,DWORD reason,LPVOID) {
    if (reason==DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(module);
        const HANDLE thread=CreateThread(nullptr,0,initialize,nullptr,0,nullptr);
        if (!thread) return FALSE;
        CloseHandle(thread);
    }
    return TRUE;
}
