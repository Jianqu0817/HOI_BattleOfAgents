// Experimental actor-owned occupied-country law command. Test in a private game.
#include "bridge_api.h"
#include "sidecar_pins.hpp"
#include <algorithm>
#include <cstdint>
#include <cstring>
#include <sstream>
#include <string>
#include <vector>
#include <windows.h>

namespace {
using U = std::uintptr_t;
using iron::sidecar::pin;
#if defined(IRON_OCCUPATION_MANAGEMENT)
constexpr auto operation = "native_occupation_v1";
#elif defined(IRON_RELEASE_OPTIONS)
constexpr auto operation = "native_occupation_policy_exp_v7";
#elif defined(IRON_AUTONOMY_PROMOTION)
constexpr auto operation = "native_occupation_policy_exp_v6";
#elif defined(IRON_RELEASE_COUNTRY)
constexpr auto operation = "native_occupation_policy_exp_v5";
#elif defined(IRON_GARRISON_TEMPLATE)
constexpr auto operation = "native_occupation_policy_exp_v4";
#elif defined(IRON_STATE_POLICY)
constexpr auto operation = "native_occupation_policy_exp_v3";
#elif defined(IRON_GARRISON_PRIORITY)
constexpr auto operation = "native_occupation_policy_exp_v2";
#else
constexpr auto operation = "native_occupation_policy_exp_v1";
#endif
constexpr auto game_hash = "bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037";
U image{};

template <class T> bool read(U addr, T& out) {
    SIZE_T got{};
    return ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(addr), &out, sizeof(out), &got)
        && got == sizeof(out);
}

template <class F> F fn(U rva) { return reinterpret_cast<F>(image + rva); }

struct GameString {
    union Data { char text[16]; const char* pointer; } data{};
    std::uint64_t size{}, capacity{15};
};
static_assert(sizeof(GameString) == 32);

bool law_key(const std::string& key) {
    return !key.empty() && key.size() <= 64 &&
        key.find_first_not_of("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_0123456789") == key.npos;
}

bool name_of(U ptr, std::string& key, U type=0x29bc290, U offset=0x10) {
    if (!ptr) {
        key = "-";  // No explicit law in this occupied-country row.
        return true;
    }
    GameString name;
    U vt{};
    if (!read(ptr, vt) || vt != image + type || !read(ptr + offset, name) ||
            !name.size || name.size > 64 || name.size > name.capacity) return false;
    if (name.capacity == 15) key.assign(name.data.text, static_cast<std::size_t>(name.size));
    else {
        struct Buffer { char text[65]; } buffer{};
        SIZE_T got{};
        if (!name.data.pointer ||
                !ReadProcessMemory(GetCurrentProcess(), name.data.pointer, buffer.text,
                                   static_cast<std::size_t>(name.size), &got) || got != name.size) return false;
        key.assign(buffer.text, static_cast<std::size_t>(name.size));
    }
    return law_key(key);
}

bool bound_country(U state, int index, U& country) {
    U table{}, vt{};
    int count{}, identity{};
    return index > 0 && read(state+0x310, table) && table && read(state+0x31c, count) &&
        index < count && count <= 4096 && read(table + 8*static_cast<U>(index), country) && country &&
        read(country, vt) && vt == image + 0x2864730 && read(country+8, identity) && identity == index;
}

U lookup_law(const std::string& law) {
    using Database = void* (__fastcall*)();
    using FindLaw = U (__fastcall*)(void*, const GameString*);
    auto* db = fn<Database>(0x3b6610)();
    GameString key;
    key.size = law.size();
    if (law.size() <= 15) std::memcpy(key.data.text, law.data(), law.size());
    else {
        key.data.pointer = law.c_str();
        key.capacity = law.size();
    }
    U vt{};
    if (!db || !read(reinterpret_cast<U>(db), vt) || vt != image+0x2798c28) return 0;
    const U law_ptr = fn<FindLaw>(0xac1e90)(db, &key);
    std::string found;
    return law_ptr && name_of(law_ptr, found) && found == law ? law_ptr : 0;
}

std::string reject(const char* reason) {
    return std::string("{\"ok\":false,\"posted\":false,\"error\":\"") + reason + "\"}";
}

struct Context { U state{}, idler{}, occupation{}; };

bool context(Context& c, int date, int actor) {
    U vt{}, country{};
    int frozen{}, played{};
    unsigned char paused{};
    return read(image+0x33dd6b0, c.state) && c.state && read(image+0x33ddb10, c.idler) && c.idler &&
        read(c.idler, vt) && vt == image+0x29e58d8 && read(c.idler+0x6c1, paused) && paused == 1 &&
        read(c.state+0x468, frozen) && frozen == date && read(c.state+0x520, played) && played == actor &&
        bound_country(c.state, actor, country) && read(country+0xfd0, c.occupation) && c.occupation &&
        read(c.occupation, vt) && vt == image+0x2a00e18;
}

using Allocate = void* (__fastcall*)(std::size_t);
using Can = bool (__fastcall*)(void*, void*);
using Queue = void* (__fastcall*)(void*);
using Post = bool (__fastcall*)(void*, void*, unsigned char);
using Destroy = void* (__fastcall*)(void*, unsigned);

struct Receipt { bool can{}, posted{}, accepted{}; };

Receipt dispatch(const Context& context, void* cmd, bool can, bool submit, U dtor) {
    Receipt result{can};
    if (can && submit) {
        auto* queue = fn<Queue>(0xb8e400)(reinterpret_cast<void*>(context.idler));
        if (queue) {
            result.posted = true;
            result.accepted = fn<Post>(0x22c4250)(queue, cmd, 0);
        }
    }
    if (!result.posted) fn<Destroy>(dtor)(cmd, 1);
    return result;
}

void write_receipt(std::ostringstream& out, const Receipt& receipt) {
    out << ",\"can_execute\":" << (receipt.can ? "true" : "false")
#ifdef IRON_OCCUPATION_MANAGEMENT
        << ",\"constructed_verified\":" << (receipt.can ? "true" : "false")
#endif
        << ",\"posted\":" << (receipt.posted ? "true" : "false")
        << ",\"queue_accepted\":" << (receipt.accepted ? "true" : "false") << ",\"effect_verified\":false}";
}

#ifdef IRON_GARRISON_PRIORITY
std::string garrison_priority(std::istringstream& in, const std::string& verb) {
    const bool submit = verb == "set_priority", quote = verb == "quote_priority";
    int date{}, actor{}, priority{-1}, expected{-1}, old{};
    std::string extra;
    if (!(in >> date >> actor) || date <= 0 || actor <= 0 ||
            ((submit || quote) && (!(in >> priority) || priority < 0 || priority > 2)) ||
            (submit && (!(in >> expected) || expected < 0 || expected > 2)) || (in >> extra))
        return reject("invalid own garrison priority payload");
    Context c;
    if (!context(c, date, actor) || !read(c.occupation+8, old) || old < 0 || old > 2)
        return reject("paused controller or own priority differs");
    if ((submit && expected != old) || old == priority)
        return reject("own garrison priority changed after quote or is already selected");
    Receipt result{};
    if (submit || quote) {
        using Construct = void* (__fastcall*)(void*, const int*, int);
        auto* cmd = fn<Allocate>(0x25a01dc)(0x30);
        if (!cmd) return reject("normal garrison priority command allocation failed");
        fn<Construct>(0x11d0a00)(cmd, &actor, priority);
        U adr = reinterpret_cast<U>(cmd), vt{};
        int ca{}, cp{};
        const bool can = read(adr, vt) && vt == image+0x27abb20 && read(adr+0x28, ca) && ca == actor &&
            read(adr+0x2c, cp) && cp == priority && fn<Can>(0x11f2710)(cmd, nullptr);
        result = dispatch(c, cmd, can, submit, 0x244930);
    }
    std::ostringstream out;
    out << "{\"ok\":true,\"kind\":\"garrison_priority\",\"date_raw\":" << date
        << ",\"played_index\":" << actor << ",\"current_priority\":" << old;
    if (priority >= 0) out << ",\"priority\":" << priority;
    write_receipt(out, result);
    return out.str();
}
#endif

#ifdef IRON_STATE_POLICY
// Same Robin-Hood lookup used by the normal per-state policy setter's removal path.
bool state_override_value(U map, int state, U& value) {
    U buckets{};
    std::uint32_t mask{}, count{};
    if (!read(map+8,buckets) || !read(map+0x10,count) || !read(map+0x14,mask) ||
            mask > 65535 || (mask & (mask+1)) != 0 || (count && !buckets) || count > mask+1) return false;
    if (!count) return true;
    constexpr std::uint32_t factor = 0x45d9f3b;
    std::uint32_t hash = static_cast<std::uint32_t>(state);
    hash = (hash ^ (hash >> 16))*factor;
    hash = (hash ^ (hash >> 16))*factor;
    U idx = (hash ^ (hash >> 16)) & mask;
    for (unsigned distance=1; distance < 255; ++distance, ++idx) {
        const U bucket = buckets + 0x18*idx;
        unsigned char occupied{};
        int key{};
        if (!read(bucket+4, occupied)) return false;
        if (occupied < distance || occupied == 255) return true;
        if (!read(bucket+8, key)) return false;
        if (key == state) return read(bucket+0x10, value) && value;
    }
    return false;
}

bool state_in_scope(const Context& c, int actor, int target, int sid, U& province_state) {
    U states{}, vt{};
    int size{}, resolved{}, controller{}, original_country{};
    return sid > 0 && read(c.state+0x2c8,states) && states && read(c.state+0x2d4,size) &&
        sid < size && size <= 4096 && read(states+8*static_cast<U>(sid),province_state) && province_state &&
        read(province_state,vt) && vt == image+0x29b4d58 &&
        read(province_state+0x58,resolved) && resolved == sid && read(province_state+0xcc,controller) &&
        controller == actor && read(province_state+0x2b8,original_country) && original_country == target;
}

std::string state_policy(std::istringstream& in, const std::string& verb) {
    const bool quote = verb == "quote_state", submit = verb == "set_state";
    int date{}, actor{}, target{}, sid{};
    std::string law, expected, extra;
#ifdef IRON_OCCUPATION_MANAGEMENT
    int expected_count{};
#endif
    if (!(in >> date >> actor >> target >> sid) || date <= 0 || actor <= 0 || target <= 0 || actor == target ||
            sid <= 0 || ((quote || submit) && (!(in >> law) || (law != "-" && !law_key(law)))) ||
            (submit && (!(in >> expected) || (expected != "-" && !law_key(expected)))) ||
#ifdef IRON_OCCUPATION_MANAGEMENT
            (submit && (!(in >> expected_count) || expected_count < 1 || expected_count > 4096)) ||
#endif
            (in >> extra))
        return reject("invalid state occupation identity or law");
    Context c;
    U province_state{}, occupied{}, vt{};
    if (!context(c,date,actor) || !bound_country(c.state,target,occupied) ||
            !state_in_scope(c, actor, target, sid, province_state))
        return reject("state is not currently occupied by this country from this origin");
    using FindRecord = U (__fastcall*)(void*,const int*);
    const U record = fn<FindRecord>(0x1079bc0)(reinterpret_cast<void*>(c.occupation), &target);
    U current{};
    int active_states{};
    std::string old;
    if (!record || !read(record,vt) || vt != image+0x2a00dc8 ||
            !read(record+0x2c,active_states) || active_states <= 0 || active_states > 4096 ||
            !state_override_value(record+0xa8, sid, current) || !name_of(current,old))
        return reject("target state has no verified occupation policy history");
#ifdef IRON_OCCUPATION_MANAGEMENT
    if (submit && expected_count != active_states) return reject("active occupied state count changed after quote");
#endif
    if ((submit && expected != old) || ((quote || submit) && law == old))
        return reject("state policy changed after quote or is already selected");
    Receipt result{};
    if (quote || submit) {
        const U selected = law == "-" ? 0 : lookup_law(law);
        if (!selected && law != "-") return reject("requested state policy is unknown");
        using Construct = void* (__fastcall*)(void*,void*,const int*,void*);
        auto* cmd = fn<Allocate>(0x25a01dc)(0x50);
        if (!cmd) return reject("normal state occupation command allocation failed");
        fn<Construct>(0x11d2000)(cmd,reinterpret_cast<void*>(province_state),&actor,reinterpret_cast<void*>(selected));
        U adr = reinterpret_cast<U>(cmd);
        int ca{}, cs{};
        const bool can = read(adr,vt) && vt == image+0x2a12088 &&
            read(adr+0x28,ca) && ca == actor && read(adr+0x2c,cs) && cs == sid && fn<Can>(0x11f3bd0)(cmd,nullptr);
        result = dispatch(c,cmd,can,submit,0xf01350);
    }
    std::ostringstream out;
    out << "{\"ok\":true,\"kind\":\"occupied_state_override\",\"date_raw\":" << date
        << ",\"played_index\":" << actor << ",\"occupied_index\":" << target
        << ",\"active_states\":" << active_states << ",\"state_id\":" << sid << ",\"current_explicit_law\":";
    if (old == "-") out << "null";
    else out << '"' << old << '"';
    if (law == "-") out << ",\"law\":null";
    else if (!law.empty()) out << ",\"law\":\"" << law << '"';
    write_receipt(out,result);
    return out.str();
}
#endif

#ifdef IRON_GARRISON_TEMPLATE
constexpr std::uint32_t template_type = 52;
using Handle = std::uint64_t;
using Resolve = U (__fastcall*)(const Handle*);

bool template_handle(U ptr, int actor, Handle& handle) {
    if (!ptr) {
        handle = 0;
        return true;
    }
    U vt{};
    int owner{};
    return read(ptr,vt) && vt == image+0x29cc350 && read(ptr+0x18,vt) && vt == image+0x29cc300 &&
        read(ptr+8,handle) && (handle >> 32) && static_cast<std::uint32_t>(handle)==template_type &&
        read(ptr+0x1ec,owner) && owner==actor && fn<Resolve>(0x2284870)(&handle)==ptr;
}

void write_template_handle(std::ostringstream& out, const char* key, Handle handle) {
    out << ",\"" << key << "\":";
    if (!handle) out << "null";
    else out << "{\"type\":" << static_cast<std::uint32_t>(handle) << ",\"id\":" << (handle >> 32) << "}";
}

std::string garrison_template(std::istringstream& in, const std::string& verb) {
    const bool quote = verb == "quote_template", submit = verb == "set_template";
    int date{}, actor{}, target{}, state{};
    std::uint32_t type{}, id{}, prior_type{}, prior_id{};
    std::string extra;
    if (!(in >> date >> actor >> target >> state) || date <= 0 || actor <= 0 ||
            target < 0 || target == actor || state < 0 || (state && !target) ||
            ((quote || submit) && (!(in >> type >> id) || (id ? type != template_type : type || !target))) ||
            (submit && (!(in >> prior_type >> prior_id) || (prior_id ? prior_type != template_type : prior_type))) ||
            (in >> extra)) return reject("invalid scoped garrison template payload");
    Context c;
    U province_state{}, occupied{}, vt{}, current{};
    if (!context(c,date,actor)) return reject("paused controller changed");
    if (target) {
        if (!bound_country(c.state,target,occupied) || (state && !state_in_scope(c,actor,target,state,province_state)))
            return reject("garrison target does not match current occupation");
        using FindRecord = U (__fastcall*)(void*,const int*);
        const U record = fn<FindRecord>(0x1079bc0)(reinterpret_cast<void*>(c.occupation),&target);
        int count{};
        if (!record || !read(record,vt) || vt!=image+0x2a00dc8 || !read(record+0x2c,count) ||
                count<1 || count>4096 || (state ? !state_override_value(record+0xf0,state,current)
                                               : !read(record+0xc8,current)))
            return reject("occupied country has no active garrison record");
    } else if (!read(c.occupation+0x78,current)) {
        return reject("own default garrison template is unavailable");
    }
    Handle old{};
    if (!template_handle(current,actor,old)) return reject("current garrison template identity is not owned");
    const Handle requested = (static_cast<Handle>(id) << 32) | type;
    const Handle expected = (static_cast<Handle>(prior_id) << 32) | prior_type;
    if ((submit && expected!=old) || ((quote || submit) && requested==old))
        return reject("garrison template changed since quote or is already selected");
    Receipt result{};
    if (quote || submit) {
        U candidate = requested ? fn<Resolve>(0x2284870)(&requested) : 0;
        Handle witnessed{};
        if (!template_handle(candidate,actor,witnessed) || witnessed!=requested)
            return reject("template is not an owned native division template");
        auto* cmd = fn<Allocate>(0x25a01dc)(0x38);
        if (!cmd) return reject("normal garrison template command allocation failed");
        auto* candidate_ptr = reinterpret_cast<void*>(candidate);
        U command_vt{}, can_fn{};
        if (!target) {
            using Construct = void* (__fastcall*)(void*,const int*,void*);
            fn<Construct>(0x11d0ce0)(cmd,&actor,candidate_ptr);
            command_vt=0x2a12148;
            can_fn=0x11f2910;
        } else if (!state) {
            using Construct = void* (__fastcall*)(void*,const int*,const int*,void*);
            fn<Construct>(0x11d0a40)(cmd,&actor,&target,candidate_ptr);
            command_vt=0x2a12208;
            can_fn=0x11f2730;
        } else {
            using Construct = void* (__fastcall*)(void*,const int*,void*,void*);
            fn<Construct>(0x11d1f20)(cmd,&actor,reinterpret_cast<void*>(province_state),candidate_ptr);
            command_vt=0x2a122c8;
            can_fn=0x11f3a60;
        }
        const U adr = reinterpret_cast<U>(cmd);
        int actual_actor{}, actual_target{};
        Handle actual{};
        const bool can = read(adr,vt) && vt==image+command_vt && read(adr+0x28,actual_actor) && actual_actor==actor &&
            (!target || (read(adr+0x2c,actual_target) && actual_target==(state ? state : target))) &&
            read(adr+(target ? 0x30 : 0x2c),actual) && actual==requested && fn<Can>(can_fn)(cmd,nullptr);
        result=dispatch(c,cmd,can,submit,0xe220f0);
    }
    std::ostringstream out;
    out << "{\"ok\":true,\"kind\":\"garrison_template\",\"date_raw\":" << date
        << ",\"played_index\":" << actor << ",\"occupied_index\":" << target << ",\"state_id\":" << state;
    write_template_handle(out,"current_template",old);
    if (quote || submit) write_template_handle(out,"template",requested);
    write_receipt(out,result);
    return out.str();
}
#endif

#ifdef IRON_RELEASE_COUNTRY
bool releasable_cores(const Context& c, int actor, U target, bool retain_cores, std::vector<int>& ids,
                      std::vector<int>& kept) {
#ifndef IRON_RELEASE_OPTIONS
    if (retain_cores) return false;  // Only the new ABI verifies exclusion of retained territory.
#endif
    // The same target-core directory used by CReleaseCountryCommand's normal
    // release path. Leave partial/third-party control to its own workflow.
    U core_list{};
    int core_count{}, owned_count{};
    if (!read(target+0x484,owned_count) || owned_count != 0 ||
            !read(target+0x4a8,core_list) || !core_list || !read(target+0x4b4,core_count) ||
            core_count < 1 || core_count > 4096) return false;
    for (int i=0; i<core_count; ++i) {
        U state{}, vt{};
        int owner{}, controller{}, id{};
        if (!read(core_list+8*static_cast<U>(i),state) || !state ||
                !read(state,vt) || vt!=image+0x29b4d58 ||
                !read(state+0xc8,owner) || !read(state+0xcc,controller) || !read(state+0x58,id) || id<=0)
            return false;
        if (owner!=actor && controller!=actor) continue;
        if (owner!=actor || controller!=actor || ids.size()+kept.size()>=64) return false;
        U registry{}, same_state{};
        int count{};
        if (!read(c.state+0x2c8,registry) || !registry || !read(c.state+0x2d4,count) || id>=count ||
                !read(registry+8*static_cast<U>(id),same_state) || same_state!=state) return false;
#ifdef IRON_RELEASE_OPTIONS
        using IsCore = bool (__fastcall*)(const void*,const int*);
        // CReleaseCountryCommand's transfer helper calls this membership test on CState+0xb0.
        if (retain_cores && fn<IsCore>(0x1bd5a0)(reinterpret_cast<const void*>(state+0xb0),&actor))
            kept.push_back(id);
        else
#endif
            ids.push_back(id);
    }
    std::sort(ids.begin(),ids.end());
    std::sort(kept.begin(),kept.end());
    return !ids.empty() && std::adjacent_find(ids.begin(),ids.end())==ids.end() &&
        std::adjacent_find(kept.begin(),kept.end())==kept.end();
}

#ifdef IRON_RELEASE_OPTIONS
bool release_master(U country, int& master) {
    U diplomacy{}, vt{};
    return read(country+0xf88,diplomacy) && diplomacy &&
        read(diplomacy,vt) && vt==image+0x29de5e8 && read(diplomacy+0x188,master) && master>=0;
}

std::string own_subject(std::istringstream& in) {
    int date{}, actor{}, peer{}, master{};
    Context c;
    U country{}, parent{};
    std::string extra;
    if (!(in >> date >> actor >> peer) || (in >> extra) || actor==peer || !context(c,date,actor) ||
            !bound_country(c.state,actor,country) || !bound_country(c.state,peer,parent) || !release_master(country,master))
        return reject("own subject scope is not bound to the paused government and overlord");
    return "{\"ok\":true,\"kind\":\"own_subject\",\"date_raw\":" + std::to_string(date) +
        ",\"played_index\":" + std::to_string(actor) + ",\"overlord_index\":" + std::to_string(peer) +
        ",\"is_subject_of_peer\":" + (master==peer ? "true" : "false") + "}";
}

std::string release_overlord(std::istringstream& in) {
    int date{}, actor{}, target{}, master{};
    std::string extra;
    Context c;
    U country{};
    if (!(in >> date >> actor >> target) || (in >> extra) || actor==target || !context(c,date,actor) ||
            !bound_country(c.state,target,country) || !release_master(country,master) ||
            (master!=0 && master!=actor))
        return reject("released country's relationship is outside this government or unavailable");
    return "{\"ok\":true,\"date_raw\":" + std::to_string(date) + ",\"played_index\":" +
        std::to_string(actor) + ",\"released_index\":" + std::to_string(target) +
        ",\"overlord_index\":" + std::to_string(master) + "}";
}
#endif

bool release_state_ids(std::istringstream& in, int count, std::vector<int>& ids) {
    for (int i=0; i<count; ++i) {
        int id{};
        if (!(in >> id) || id<=0 || (!ids.empty() && id<=ids.back())) return false;
        ids.push_back(id);
    }
    return true;
}

#ifdef IRON_RELEASE_OPTIONS
std::string release_scope(std::istringstream& in) {
    int date{}, actor{}, target{}, master{};
    std::string extra;
    Context c;
    U country{};
    if (!(in >> date >> actor >> target) || (in >> extra) || actor==target ||
            !context(c,date,actor) || !bound_country(c.state,target,country) || !release_master(country,master))
        return reject("release scope is not bound to the paused government and target");
    std::vector<int> offered, transferred, retained;
    if (master==0 && releasable_cores(c,actor,country,false,offered,retained)) {
        releasable_cores(c,actor,country,true,transferred,retained);
        auto partition = transferred;
        partition.insert(partition.end(),retained.begin(),retained.end());
        std::sort(partition.begin(),partition.end());
        if (partition!=offered) return reject("release core partition differs from its territory");
    } else offered.clear();
    const auto write_ids = [](std::ostringstream& stream, const std::vector<int>& ids) {
        stream << '[';
        for (std::size_t i=0; i<ids.size(); ++i) stream << (i ? "," : "") << ids[i];
        stream << ']';
    };
    std::ostringstream out;
    out << "{\"ok\":true,\"kind\":\"release_scope\",\"date_raw\":" << date << ",\"played_index\":" << actor
        << ",\"released_index\":" << target << ",\"state_ids\":";
    write_ids(out,offered);
    out << ",\"state_ids_retaining_cores\":";
    write_ids(out,transferred);
    out << ",\"retained_state_ids\":";
    write_ids(out,retained);
    out << '}';
    return out.str();
}

std::string release_effect(std::istringstream& in) {
    int date{}, actor{}, target{}, count{}, master{}, size{};
    std::vector<int> ids;
    std::string extra;
    Context c;
    U country{}, registry{};
    if (!(in >> date >> actor >> target >> count) || count<=0 || count>64 ||
            !release_state_ids(in,count,ids) || (in >> extra) || actor==target || !context(c,date,actor) ||
            !bound_country(c.state,target,country) || !release_master(country,master) || (master && master!=actor) ||
            !read(c.state+0x2c8,registry) || !registry || !read(c.state+0x2d4,size) ||
            size<1 || size>4096 || ids.back()>=size)
        return reject("invalid paused release effect scope");
    std::vector<int> own;
    std::ostringstream observed;
    std::size_t selected{};
    for (int i=1; i<size; ++i) {
        U state{}, vt{};
        int owner{}, controller{}, id{};
        const bool wanted = selected<ids.size() && ids[selected]==i;
        if (!read(registry+8*static_cast<U>(i),state)) return reject("release state registry is unavailable");
        if (!state) {
            if (wanted) return reject("release state identity disappeared");
            continue;
        }
        if (!read(state,vt) || vt!=image+0x29b4d58 || !read(state+0x58,id) || id!=i ||
                !read(state+0xc8,owner) || !read(state+0xcc,controller))
            return reject("release state registry shape differs");
        if (owner==target) own.push_back(i);
        if (wanted) {
            if ((owner!=actor && owner!=target) || (controller!=actor && controller!=target))
                return reject("release result is outside the acting and receiving governments");
            observed << (selected ? "," : "") << "{\"id\":" << id << ",\"owner_index\":" << owner
                     << ",\"controller_index\":" << controller << '}';
            ++selected;
        }
    }
    if (selected!=ids.size()) return reject("release state observations are incomplete");
    std::ostringstream out;
    out << "{\"ok\":true,\"kind\":\"release_effect\",\"date_raw\":" << date << ",\"played_index\":" << actor
        << ",\"released_index\":" << target << ",\"overlord_index\":" << master << ",\"owned_states\":[";
    for (std::size_t i=0; i<own.size(); ++i) out << (i ? "," : "") << own[i];
    out << "],\"states\":[" << observed.str() << "]}";
    return out.str();
}
#endif

std::string release_country(std::istringstream& in, bool submit, bool options=false) {
    int date{}, actor{}, target{}, puppet_flag{}, retain_cores{}, count{}, kept_count{};
    std::string extra;
    std::vector<int> expected, expected_kept;
    if (!(in >> date >> actor >> target) || date<=0 || actor<=0 || target<=0 || actor==target ||
            (options && (!(in >> puppet_flag) || puppet_flag<0 || puppet_flag>1)) ||
            !(in >> retain_cores) || retain_cores<0 || retain_cores>1 || (!options && retain_cores!=0) ||
            (submit && (!(in >> count) || count<1 || count>64 || !release_state_ids(in,count,expected))) ||
            (options && submit && (!(in >> kept_count) || kept_count<0 || kept_count>64-count ||
                                   !release_state_ids(in,kept_count,expected_kept))) || (in >> extra))
        return reject("invalid release identities or options");
    Context c;
    U country{};
    std::vector<int> ids, kept;
    if (!context(c,date,actor) || !bound_country(c.state,target,country) ||
            !releasable_cores(c,actor,country,retain_cores==1,ids,kept) ||
            (submit && (expected!=ids || expected_kept!=kept)))
        return reject("current owner, controller, target or release territory differs");
#ifdef IRON_RELEASE_OPTIONS
    int master{};
    if (options && (!release_master(country,master) || master!=0))
        return reject("release target already has an overlord or its relationship is unavailable");
#endif
    using Construct = void* (__fastcall*)(void*,const int*,const int*);
    auto* cmd = fn<Allocate>(0x25a01dc)(0x38);
    if (!cmd) return reject("normal release command allocation failed");
    fn<Construct>(0x11cfb40)(cmd,&actor,&target);
    const U adr = reinterpret_cast<U>(cmd);
    U vt{};
    int release_actor{}, release_target{}, play_as{};
    unsigned char mode{}, puppet{}, retain{};
    bool can = read(adr,vt) && vt==image+0x2a12688 &&
        read(adr+0x28,release_actor) && release_actor==actor && read(adr+0x2c,release_target) && release_target==target &&
        read(adr+0x30,mode) && mode==0 && read(adr+0x31,puppet) && puppet==0 &&
        read(adr+0x32,retain) && retain==0 && read(adr+0x34,play_as) && play_as==0;
    if (can && options) {
        // Bind the same two arguments as the Release dialog; never select "play as".
        static_cast<unsigned char*>(cmd)[0x31] = static_cast<unsigned char>(puppet_flag);
        static_cast<unsigned char*>(cmd)[0x32] = static_cast<unsigned char>(retain_cores);
    }
    can = can && fn<Can>(0x11f13c0)(cmd,nullptr);
    const auto result = dispatch(c,cmd,can,submit,0xe220f0);
    std::ostringstream out;
    out << "{\"ok\":true,\"kind\":\"" << (options ? "country_release" : "independent_release") << "\",\"date_raw\":" << date
        << ",\"played_index\":" << actor << ",\"released_index\":" << target
        << ",\"retain_cores\":" << (retain_cores ? "true" : "false");
    if (options) {
        out << ",\"puppet\":" << (puppet_flag ? "true" : "false") << ",\"retained_state_ids\":[";
        for (std::size_t i=0; i<kept.size(); ++i) out << (i ? "," : "") << kept[i];
        out << "]";
    }
    out << ",\"state_ids\":[";
    for (std::size_t i=0; i<ids.size(); ++i) out << (i ? "," : "") << ids[i];
    out << "]";
    write_receipt(out,result);
    return out.str();
}
#endif

#ifdef IRON_AUTONOMY_PROMOTION
bool political_balance(U country, std::int64_t& pp) {
    U politics{}, owner{};
    return read(country+0xf90,politics) && politics && read(politics+0xc8,owner) &&
           owner==country && read(politics+0xe0,pp);
}

std::string autonomy_promotion(std::istringstream& in, const std::string& verb) {
    const bool submit = verb == "promote", quote = verb == "quote_promote";
    int date{}, actor{}, overlord{};
    std::int64_t expected_progress{}, expected_pp{}, expected_cost{};
    std::string expected_level, expected_next, extra;
    if (!(in >> date >> actor >> overlord) || date<=0 || actor<=0 || overlord<=0 || actor==overlord ||
            (submit && (!(in >> expected_level >> expected_next >> expected_progress >> expected_pp >> expected_cost) ||
                        !law_key(expected_level) || !law_key(expected_next) || expected_cost<0)) ||
            (in >> extra)) return reject("invalid autonomy promotion payload");
    Context c;
    U country{}, diplomacy{}, overlord_country{}, autonomy{}, owner{}, level{}, next{}, vt{};
    int current_master{};
    std::int64_t progress{}, pp{}, cost{};
    std::string level_key, next_key;
    if (!context(c,date,actor) || !bound_country(c.state,actor,country) ||
            !bound_country(c.state,overlord,overlord_country) || !read(country+0xf88,diplomacy) || !diplomacy ||
            !read(diplomacy,vt) || vt!=image+0x29de5e8 ||
            !read(diplomacy+0x188,current_master) || !political_balance(country,pp))
        return reject("native own political balance is unavailable");
#ifdef IRON_AUTONOMY_TRANSITIONS
    if (!current_master && !submit && !quote) {
        std::ostringstream out;
        out << "{\"ok\":true,\"kind\":\"autonomy_promote\",\"date_raw\":" << date
            << ",\"played_index\":" << actor << ",\"overlord_index\":" << overlord
            << ",\"current_level\":\"independent\",\"actual_overlord_index\":0,\"next_level\":null,\"cost_raw\":null"
            << ",\"progress_raw\":null,\"political_power_raw\":" << pp;
        write_receipt(out,Receipt{});
        return out.str();
    }
#endif
    if (current_master!=overlord ||
            !read(diplomacy+0x3b8,autonomy) || !autonomy || !read(autonomy,vt) || vt!=image+0x2861030 ||
            !read(autonomy+0x50,owner) || owner!=country || !read(autonomy+8,progress) ||
            !read(autonomy+0x28,level) || !level || !name_of(level,level_key,0x2860f30,8) ||
            !read(autonomy+0x40,next) || !name_of(next,next_key,0x2860f30,8) ||
            (next && (!read(next+0x618,cost) || cost<0)))
        return reject("native own autonomy state is unavailable");
    bool eligible_level=next && next!=level;
#ifdef IRON_AUTONOMY_TRANSITIONS
    if (!next) {
        // CPromoteAutonomyCommand quotes the engine's terminal liberation cost
        // when no next subject level exists (0x6c19d0).
        next_key="independent";
        eligible_level=read(image+0x33e2530,cost) && cost>=0;
        if (!eligible_level) return reject("native terminal autonomy price is unavailable");
    }
#endif
    if ((submit || quote) && !eligible_level) return reject("no next subject level to promote to");
    if (submit && (expected_level!=level_key || expected_next!=next_key ||
                   expected_progress!=progress || expected_pp!=pp || expected_cost!=cost))
        return reject("autonomy or political balance changed after quote");
    Receipt result{};
    if (submit || quote) {
        using Construct = void* (__fastcall*)(void*,const int*);
        auto* cmd = fn<Allocate>(0x25a01dc)(0x30);
        if (!cmd) return reject("normal autonomy promotion allocation failed");
        fn<Construct>(0x1c1b8a0)(cmd,&actor);
        U adr = reinterpret_cast<U>(cmd);
        int actual_actor{};
        const bool can = read(adr,vt) && vt==image+0x2a26698 &&
            read(adr+0x28,actual_actor) && actual_actor==actor && fn<Can>(0x1c1bad0)(cmd,nullptr);
        result = dispatch(c,cmd,can,submit,0x244930);
    }
    std::ostringstream out;
    out << "{\"ok\":true,\"kind\":\"autonomy_promote\",\"date_raw\":" << date
        << ",\"played_index\":" << actor << ",\"overlord_index\":" << overlord
        << ",\"current_level\":\"" << level_key << "\",\"next_level\":";
    if (next || eligible_level) out << '"' << next_key << '"';
    else out << "null";
    out << ",\"progress_raw\":" << progress << ",\"political_power_raw\":" << pp << ",\"cost_raw\":";
    if (next || eligible_level) out << cost;
    else out << "null";
    write_receipt(out,result);
    return out.str();
}
#endif

#ifdef IRON_AUTONOMY_TRANSITIONS
std::string autonomy_reduction(std::istringstream& in, const std::string& verb) {
    const bool submit=verb=="demote", quote=verb=="quote_demote", effect=verb=="demote_effect";
    int date{}, actor{}, subject{}, master{};
    std::int64_t expected_progress{}, expected_pp{}, expected_cost{}, progress{}, pp{}, cost{};
    std::string expected_level, expected_target, level_key, target_key, extra;
    std::vector<int> expected_states;
    int sealed_count{};
    if (!(in>>date>>actor>>subject) || date<=0 || actor<=0 || subject<=0 || actor==subject ||
            (submit && (!(in>>expected_level>>expected_target>>expected_progress>>expected_pp>>expected_cost>>sealed_count) ||
                        !law_key(expected_level) || !law_key(expected_target) || expected_cost<0 ||
                        sealed_count<1 || sealed_count>4096 || !release_state_ids(in,sealed_count,expected_states))) ||
            (effect && (!(in>>sealed_count) || sealed_count<1 || sealed_count>4096 ||
                        !release_state_ids(in,sealed_count,expected_states))) ||
            (in>>extra)) return reject("invalid overlord reduction payload");
    Context c;
    U parent{}, country{}, diplomacy{}, autonomy{}, owner{}, level{}, previous{}, vt{}, list{};
    int count{}, capacity{};
    if (!context(c,date,actor) || !bound_country(c.state,actor,parent) || !bound_country(c.state,subject,country) ||
            !political_balance(parent,pp) || !release_master(country,master) ||
            !read(country+0x478,list) || !read(country+0x480,capacity) || !read(country+0x484,count) ||
            count<0 || count>capacity || capacity>4096 || (count && !list))
        return reject("overlord or subject state cannot be bound");
    std::vector<int> owned;
    for (int i=0;i<count;++i) {
        U state{};
        int id{}, state_owner{};
        if (!read(list+8*static_cast<U>(i),state) || !state ||
                !read(state,vt) || vt!=image+0x29b4d58 || !read(state+0x58,id) || id<=0 ||
                !read(state+0xc8,state_owner) || state_owner!=subject)
            return reject("subject owned-state directory is inconsistent");
        owned.push_back(id);
    }
    std::sort(owned.begin(),owned.end());
    if (std::adjacent_find(owned.begin(),owned.end())!=owned.end())
        return reject("subject owned-state directory contains duplicates");
    Receipt result{};
    if (master==actor) {
        if (!read(country+0xf88,diplomacy) || !diplomacy ||
                !read(diplomacy+0x3b8,autonomy) || !autonomy || !read(autonomy,vt) || vt!=image+0x2861030 ||
                !read(autonomy+0x50,owner) || owner!=country || !read(autonomy+8,progress) ||
                !read(autonomy+0x28,level) || !level || !name_of(level,level_key,0x2860f30,8) ||
                !read(autonomy+0x30,previous) || !name_of(previous,target_key,0x2860f30,8) || previous==level)
            return reject("subject previous autonomy level is unavailable");
        if (!previous) target_key="annexed";
        using Price=std::int64_t* (__fastcall*)(void*,std::int64_t*);
        if (fn<Price>(0x6be9d0)(reinterpret_cast<void*>(autonomy),&cost)!=&cost || cost<0)
            return reject("normal reduction price is unavailable");
        if (submit && (expected_level!=level_key || expected_target!=target_key || expected_progress!=progress ||
                       expected_pp!=pp || expected_cost!=cost || expected_states!=owned))
            return reject("autonomy reduction territories, disposition, progress, balance or price changed");
        if (quote || submit) {
            using Construct=void* (__fastcall*)(void*,const int*);
            auto* cmd=fn<Allocate>(0x25a01dc)(0x30);
            if (!cmd) return reject("normal autonomy reduction allocation failed");
            fn<Construct>(0x1c1b8d0)(cmd,&subject);
            const auto address=reinterpret_cast<U>(cmd);
            int actual{};
            const bool can=read(address,vt) && vt==image+0x2a26758 &&
                read(address+0x28,actual) && actual==subject && fn<Can>(0x1c1bb10)(cmd,nullptr);
            result=dispatch(c,cmd,can,submit,0x244930);
        }
    } else if (submit || quote || (effect && (master!=0 || !owned.empty()))) {
        return reject("only the current overlord can reduce this subject's autonomy");
    } else if (master==0 && owned.empty()) {
        level_key="annexed";
    } else {
        owned.clear();
    }

    std::ostringstream out;
    out << "{\"ok\":true,\"kind\":\"autonomy_reduce\",\"date_raw\":" << date << ",\"played_index\":" << actor
        << ",\"subject_index\":" << subject << ",\"actual_overlord_index\":" << master << ",\"current_level\":";
    if (level_key.empty()) out << "null";
    else out << '"' << level_key << '"';
    out << ",\"political_power_raw\":" << pp << ",\"next_level\":";
    if (master==actor) out << '"' << target_key << '"';
    else out << "null";
    out << ",\"progress_raw\":";
    if (master==actor) out << progress;
    else out << "null";
    out << ",\"cost_raw\":";
    if (master==actor) out << cost;
    else out << "null";
    out << ",\"owned_states\":[";
    for (std::size_t i=0;i<owned.size();++i) out << (i?",":"") << owned[i];
    out << ']';
    if (effect) {
        U registry{};
        int state_count{};
        if (!read(c.state+0x2c8,registry) || !registry || !read(c.state+0x2d4,state_count))
            return reject("normal state registry is unavailable for reduction readback");
        out << ",\"affected_states\":[";
        bool first=true;
        for (int id:expected_states) {
            U state{};
            int actual{}, state_owner{};
            if (id>=state_count || !read(registry+8*static_cast<U>(id),state) || !state ||
                    !read(state,vt) || vt!=image+0x29b4d58 || !read(state+0x58,actual) || actual!=id ||
                    !read(state+0xc8,state_owner))
                return reject("normal state could not be bound for reduction readback");
            if (!first) out << ',';
            first=false;
            out << "{\"id\":" << id << ",\"owner_index\":" << state_owner << '}';
        }
        out << ']';
    }
    write_receipt(out,result);
    return out.str();
}
#endif

#if defined(IRON_OCCUPATION_MANAGEMENT) && defined(IRON_GARRISON_TEMPLATE)
std::string own_templates(std::istringstream& in) {
    int date{}, actor{};
    U country{}, items{}, base_templates{}, ptr{};
    int count{}, capacity{};
    Context c;
    std::string extra;
    if (!(in >> date >> actor) || (in >> extra) || !context(c,date,actor) || !bound_country(c.state,actor,country) ||
            !read(country+0x1b8,items) || !read(country+0x1c0,capacity) || !read(country+0x1c4,count) ||
            count<0 || count>capacity || capacity>10000 || (count && !items) ||
            !read(c.occupation+0x78,ptr)) return reject("own native garrison template catalogue is unavailable");
    Handle current{};
    if (!template_handle(ptr,actor,current)) return reject("main garrison template identity is not owned");
    std::vector<Handle> handles;
    for (int i=0;i<count;++i) {
        Handle handle{};
        if (!read(items+8*static_cast<U>(i),base_templates) || !base_templates ||
                !template_handle(base_templates,actor,handle))
            return reject("unresolved own division template");
        handles.push_back(handle);
    }
    std::sort(handles.begin(),handles.end());
    if (std::adjacent_find(handles.begin(),handles.end())!=handles.end() ||
            (current && !std::binary_search(handles.begin(),handles.end(),current)))
        return reject("garrison template catalogue does not match the controlled country");
    std::ostringstream out;
    out << "{\"ok\":true,\"kind\":\"garrison_template_catalog\",\"date_raw\":" << date << ",\"played_index\":" << actor;
    write_template_handle(out,"current_template",current);
    out << ",\"template_ids\":[";
    for (std::size_t i=0;i<handles.size();++i) out << (i ? "," : "") << (handles[i]>>32);
    out << "]}";
    return out.str();
}
#endif

#if defined(IRON_OCCUPATION_MANAGEMENT) && defined(IRON_STATE_POLICY)
std::string scoped_states(std::istringstream& in) {
    int date{}, actor{}, target{};
    Context c;
    U occupied{}, record{}, vt{}, states{}, current_template{};
    int count{}, capacity{};
    std::string extra;
    if (!(in >> date >> actor >> target) || (in >> extra) || actor==target ||
            !context(c,date,actor) || !bound_country(c.state,target,occupied))
        return reject("state catalogue requires the paused occupant and exact origin");
    using FindRecord = U (__fastcall*)(void*,const int*);
    record=fn<FindRecord>(0x1079bc0)(reinterpret_cast<void*>(c.occupation),&target);
    if (record && (!read(record,vt) || vt!=image+0x2a00dc8 || !read(record+0x20,states) ||
                   !read(record+0x28,capacity) || !read(record+0x2c,count) ||
                   count<0 || count>capacity || capacity>4096 || (count && !states)))
        return reject("native active occupation state directory differs");
    std::ostringstream out;
    out << "{\"ok\":true,\"kind\":\"occupation_state_catalog\",\"date_raw\":" << date << ",\"played_index\":" << actor
        << ",\"occupied_index\":" << target << ",\"active_states\":" << count;
#ifdef IRON_GARRISON_TEMPLATE
    Handle current{};
    if (count && (!read(record+0xc8,current_template) || !template_handle(current_template,actor,current)))
        return reject("occupied-country template identity differs");
    write_template_handle(out,"current_template",current);
#else
    (void)current_template;
#endif
    std::vector<int> seen;
    out << ",\"states\":[";
    for (int i=0;i<count;++i) {
        U pointer{}, resolved{}, law{};
        int state{};
        std::string name;
        if (!read(states+8*static_cast<U>(i),pointer) || !pointer || !read(pointer+0x58,state) ||
                !state_in_scope(c,actor,target,state,resolved) || resolved!=pointer ||
                std::find(seen.begin(),seen.end(),state)!=seen.end() ||
                !state_override_value(record+0xa8,state,law) || !name_of(law,name))
            return reject("unresolved active state or law in the occupation directory");
        seen.push_back(state);
        out << (i ? "," : "") << "{\"state_id\":" << state << ",\"law\":";
        if (law) out << '"' << name << '"';
        else out << "null";
#ifdef IRON_GARRISON_TEMPLATE
        U assigned{};
        Handle template_id{};
        if (!state_override_value(record+0xf0,state,assigned) || !template_handle(assigned,actor,template_id))
            return reject("unresolved state garrison template");
        write_template_handle(out,"template",template_id);
#endif
        out << "}";
    }
    out << "]}";
    return out.str();
}
#endif

#ifdef IRON_OCCUPATION_MANAGEMENT
std::string law_catalog(std::istringstream& in) {
    int date{}, actor{};
    std::string extra;
    Context c;
    if (!(in >> date >> actor) || date <= 0 || actor <= 0 || (in >> extra) || !context(c,date,actor))
        return reject("occupation catalog requires the verified current paused government");
    using Database = U (__fastcall*)();
    const U db = fn<Database>(0x3b6610)();
    U vt{}, buckets{};
    std::uint32_t count{}, mask{};
    unsigned char tail{};
    if (!db || !read(db,vt) || vt!=image+0x2798c28 || !read(db+0x30,buckets) || !buckets ||
            !read(db+0x38,count) || !read(db+0x3c,mask) || !read(db+0x40,tail) ||
            !count || count>mask+1 || mask>4095 || (mask & (mask+1))!=0 || !tail || tail>32)
        return reject("native occupation catalogue layout differs");
    std::vector<std::string> keys;
    for (U i=0; i < mask+1U+tail; ++i) {
        const U bucket = buckets+0x30*i;
        unsigned char probe{};
        if (!read(bucket+4,probe)) return reject("native occupation catalogue bucket is unavailable");
        if (!probe || probe==255) continue;
        U law{};
        std::string key;
        if (!read(bucket+0x28,law) || !law || !name_of(law,key) || lookup_law(key)!=law)
            return reject("unresolved native occupation catalogue entry");
        keys.push_back(std::move(key));
    }
    std::sort(keys.begin(),keys.end());
    if (keys.size()!=count || std::adjacent_find(keys.begin(),keys.end())!=keys.end())
        return reject("native occupation catalogue completeness mismatch");
    std::ostringstream out;
    out << "{\"ok\":true,\"kind\":\"occupation_law_catalog\",\"date_raw\":" << date
        << ",\"played_index\":" << actor << ",\"policy_keys\":[";
    for (std::size_t i=0; i<keys.size(); ++i) out << (i ? "," : "") << '"' << keys[i] << '"';
    out << "]}";
    return out.str();
}
#endif

std::string execute(std::string_view payload) {
    if (payload == "status") return std::string("{\"ok\":true,\"operation\":\"")+operation+
#ifdef IRON_OCCUPATION_MANAGEMENT
        "\",\"abi_ready\":true,\"ready\":true,\"live_validated\":true,\"normal_command_queue\":true,"
        "\"occupied_country_law\":true,\"garrison_priority\":true"
#ifdef IRON_STATE_POLICY
        ",\"occupied_state_override\":true"
#endif
#ifdef IRON_GARRISON_TEMPLATE
        ",\"garrison_template\":true"
#endif
#ifdef IRON_RELEASE_OPTIONS
        ",\"country_release\":true,\"autonomy_promote\":true"
#endif
#ifdef IRON_AUTONOMY_TRANSITIONS
        ",\"autonomy_reduce\":true,\"autonomy_independence\":true"
#endif
        "}";
#else
        "\",\"abi_ready\":true,\"ready\":false}";
#endif
    std::istringstream in{std::string(payload)};
    int date{}, actor{}, target{};
    std::string command, law, expected, extra;
    in >> command;
#ifdef IRON_OCCUPATION_MANAGEMENT
    if (command == "policies") return law_catalog(in);
#ifdef IRON_STATE_POLICY
    if (command == "scoped_states") return scoped_states(in);
#endif
#ifdef IRON_GARRISON_TEMPLATE
    if (command == "own_templates") return own_templates(in);
#endif
#endif
#ifdef IRON_AUTONOMY_PROMOTION
    if (command == "read_autonomy" || command == "quote_promote" || command == "promote")
        return autonomy_promotion(in,command);
#endif
#ifdef IRON_AUTONOMY_TRANSITIONS
    if (command=="read_demote" || command=="quote_demote" || command=="demote" || command=="demote_effect")
        return autonomy_reduction(in,command);
#endif
#ifdef IRON_RELEASE_OPTIONS
    if (command == "own_subject") return own_subject(in);
    if (command == "read_release_overlord") return release_overlord(in);
    if (command == "release_scope") return release_scope(in);
    if (command == "release_effect") return release_effect(in);
    if (command == "quote_release_options" || command == "release_options")
        return release_country(in,command=="release_options",true);
#endif
#ifdef IRON_RELEASE_COUNTRY
    if (command == "quote_release" || command == "release")
        return release_country(in,command=="release");
#endif
#ifdef IRON_GARRISON_TEMPLATE
    if (command == "read_template" || command == "quote_template" || command == "set_template")
        return garrison_template(in, command);
#endif
#ifdef IRON_STATE_POLICY
    if (command == "read_state" || command == "quote_state" || command == "set_state")
        return state_policy(in, command);
#endif
#ifdef IRON_GARRISON_PRIORITY
    if (command == "read_priority" || command == "quote_priority" || command == "set_priority")
        return garrison_priority(in, command);
#endif
    if (!(in >> date >> actor >> target) || date <= 0 || actor <= 0 || actor == target || target <= 0 ||
            (command != "read" && command != "quote" && command != "set"))
        return reject("expected read/quote/set date actor occupied_country [law [expected_law]]");
    const bool quote = command == "quote", submit = command == "set";
#ifdef IRON_OCCUPATION_MANAGEMENT
    int expected_count{};
    if (((quote || submit) && (!(in >> law) || !law_key(law))) ||
            (submit && (!(in >> expected >> expected_count) || (expected != "-" && !law_key(expected))
                        || expected_count <= 0 || expected_count > 4096)) || (in >> extra))
#else
    if (((quote || submit) && (!(in >> law) || !law_key(law))) ||
            (submit && (!(in >> expected) || (expected != "-" && !law_key(expected)))) || (in >> extra))
#endif
        return reject("invalid law reference or comparison payload");
    Context c;
    U occupied{}, vt{};
    if (!context(c, date, actor) || !bound_country(c.state, target, occupied))
        return reject("paused government identity differs from the request");
    using FindRecord = U (__fastcall*)(void*, const int*);
    const U record = fn<FindRecord>(0x1079bc0)(reinterpret_cast<void*>(c.occupation), &target);
    int active_states{};
    U current{};
    std::string old;
    if (record && (!read(record, vt) || vt != image+0x2a00dc8 || !read(record+0x2c, active_states) ||
                   active_states < 0 || active_states > 4096))
        return reject("native occupation record identity is unavailable");
#ifdef IRON_OCCUPATION_MANAGEMENT
    if (!active_states && command == "read") {
        std::ostringstream empty;
        empty << "{\"ok\":true,\"kind\":\"occupied_country_law\",\"date_raw\":" << date
              << ",\"played_index\":" << actor << ",\"occupied_index\":" << target
              << ",\"active_states\":0,\"available\":false}";
        return empty.str();
    }
#endif
    if (!active_states || !read(record+0xa0, current) || !name_of(current, old))
        return reject("target has no verified active occupation record and policy");
#ifdef IRON_OCCUPATION_MANAGEMENT
    if (submit && expected_count != active_states) return reject("active occupation scope changed after quote");
#endif
    if (submit && expected != old) return reject("occupied-country law changed after quote");
    Receipt result{};
    if (quote || submit) {
        const U selected = lookup_law(law);
        if (!selected || selected == current)
            return reject("requested policy is unknown or already assigned");
        using Construct = void* (__fastcall*)(void*, const int*, const int*, void*);
        auto* cmd = fn<Allocate>(0x25a01dc)(0x50);
        if (!cmd) return reject("normal occupation command allocation failed");
        fn<Construct>(0x11d13a0)(cmd, &target, &actor, reinterpret_cast<void*>(selected));
        const U adr = reinterpret_cast<U>(cmd);
        int ca{}, ct{};
        const bool can = read(adr, vt) && vt == image+0x2a11fc8 && read(adr+0x28, ct) && ct == target &&
            read(adr+0x2c, ca) && ca == actor && fn<Can>(0x11f2ad0)(cmd, nullptr);
        result = dispatch(c, cmd, can, submit, 0xf01350);
    }
    std::ostringstream out;
    out << "{\"ok\":true,\"kind\":\"occupied_country_law\",\"date_raw\":" << date
        << ",\"played_index\":" << actor << ",\"occupied_index\":" << target
        << ",\"active_states\":" << active_states << ",\"current_explicit_law\":";
    if (old == "-") out << "null";
    else out << '"' << old << '"';
    if (!law.empty()) out << ",\"law\":\"" << law << '"';
    write_receipt(out, result);
    return out.str();
}

const char* __cdecl callback(U base, const char* payload) {
    static thread_local std::string result;
    result = base == image ? execute(payload) : reject("image base mismatch");
    return result.c_str();
}

DWORD WINAPI initialize(void*) {
    image = reinterpret_cast<U>(GetModuleHandleW(nullptr));
    const auto bridge = GetModuleHandleW(L"iron_bridge.dll");
    auto add = bridge ? reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(bridge, "IronRegisterOperation")) : nullptr;
    if (!add) return 11;
    wchar_t path[32768]{};
    if (!GetModuleFileNameW(nullptr, path, 32768) || iron::sidecar::hash_file(path) != game_hash) return 12;
    if (!pin(image, 0x1079bc0, "48895c2410574883ec20488bd9488bcae81be0b8ff488bc8") ||
        !pin(image, 0x3b6610, "4883ec38803df68f2d0300488b05be6d02037459803d4a79") ||
        !pin(image, 0xac1e90, "4883ec284883c128e8f3ecffff4885c07408488b004883c4") ||
        !pin(image, 0x11d13a0, "48894c2408534883ec20488bd9c6410800c7410cffffffff") ||
        !pin(image, 0x11f2ad0, "48895c2408574883ec2083792800488bd97e5e4883c12c83") ||
        !pin(image, 0xf01350, "48895c2408574883ec208bfa488bd9488b51484883fa0f76") ||
        !pin(image, 0xb8e400, "488b8930050000488b0148ffa088000000cccccccccccccc") ||
        !pin(image, 0x22c4250, "48895c2408555657488dac2470ffffff4881ec9001000048") ||
        !pin(image, 0x25a01dc, "40534883ec20488bd9eb0f488bcbe89dea040085c0741348")) return 13;
#ifdef IRON_GARRISON_PRIORITY
    if (!pin(image, 0x11d0a00, "488d0519b15d01c64108004533c9c7410cffffffff4c8949") ||
        !pin(image, 0x11f2710, "837928007e0983792c027703b001c332c0c3") ||
        !pin(image, 0x244930, "40534883ec20488d0563ab5502488bd9488901f6c201740a")) return 14;
#endif
#ifdef IRON_STATE_POLICY
    if (!pin(image, 0x11d2000, "48895c2418488974242048894c2408574883ec60488bf933") ||
        !pin(image, 0x11f3bd0, "48895c2418574883ec30803d30ba490200488bf90f84dd00") ||
        !pin(image, 0x1084340, "48895c24104c89442418574883ec40448b5258410fb6d944")) return 15;
#endif
#ifdef IRON_GARRISON_TEMPLATE
    if (!pin(image,0x11d0ce0,"48894c2408534883ec30488bd9c6410800c7410cffffffff") ||
        !pin(image,0x11d0a40,"48894c2408534883ec30488bd9c6410800c7410cffffffff") ||
        !pin(image,0x11d1f20,"48894c2408534883ec30488bd9c6410800c7410cffffffff") ||
        !pin(image,0x11f2910,"4883ec28837928007e134883c12ce8fd8455ff84c00f95c0") ||
        !pin(image,0x11f2730,"837928007e0883792c000f9fc0c332c0c3") ||
        !pin(image,0x11f3a60,"40534883ec3083792800488bd90f8e55010000803d97bb49") ||
        !pin(image,0xe220f0,"40534883ec20488d05a3d39701488bd9488901f6c201740a") ||
        !pin(image,0x2284870,"4883ec288b013d681200007624488b056cb327014885c074")) return 16;
#endif
#ifdef IRON_RELEASE_COUNTRY
    if (!pin(image,0x11cfb40,"48894c2408534883ec304c8bca488bd9c6410800c7410cff") ||
        !pin(image,0x11f13c0,"48895c24084889742410574883ec208b4128488bd985c07e") ||
        !pin(image,0x11e20e0,"48895c2410488974241848897c24205541554156488dac24") ||
        !pin(image,0x1ccc920,"48895c241048896c24184889742420574883ec30488bd948") ||
        !pin(image,0x754c30,"40565741574883ec40803dd1a9f30200450fb6f8488bfa48")) return 17;
#endif
#ifdef IRON_AUTONOMY_PROMOTION
    if (!pin(image,0x1c1b8a0,"488d05f1ade000c64108004533c0c7410cffffffff4c8941") ||
        !pin(image,0x1c1bad0,"4883ec284883c1288339007e2ce80ec1fefe488b88880f00") ||
        !pin(image,0x1c1b900,"48895c2410574883ec20488d7928488bcfe87abdfefe488b") ||
        !pin(image,0x6bc870,"488bc4488958105556574154415541564157488da878feff")) return 18;
#endif
#ifdef IRON_RELEASE_OPTIONS
    if (!pin(image,0x754d40,"4053554154415541564883ec304c8be9488bea488d8ac800") ||
        !pin(image,0x1bd5a0,"48895c2408488974241048897c241841564883ec2033db4c")) return 19;
#endif
#ifdef IRON_AUTONOMY_TRANSITIONS
    if (!pin(image,0x1c1b8d0,"488d0581aee000c64108004533c0c7410cffffffff4c8941") ||
        !pin(image,0x1c1bb10,"4883ec284883c1288339007e2ce8cec0fefe488b88880f00") ||
        !pin(image,0x6be9d0,"48895c24104889742418574883ec20488b4130488bfa4885") ||
        !pin(image,0x6c19d0,"48895c24085556574154415541564157488dac2450ffffff")) return 20;
#endif
    return add(operation, callback);
}
}

BOOL WINAPI DllMain(HINSTANCE module, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(module);
        auto thread = CreateThread(nullptr, 0, initialize, nullptr, 0, nullptr);
        if (!thread) return FALSE;
        CloseHandle(thread);
    }
    return TRUE;
}
