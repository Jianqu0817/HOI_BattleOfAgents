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

namespace {
using Address = std::uintptr_t;
using Handle = std::uint64_t;
constexpr char operation[] = "native_scientist_assignment_v4";
constexpr char scope[] = "played_own_healthy_idle_lead_scientist";
constexpr Address program_type = 0x29ee080;
constexpr Address character_type = 0x29fb0d0;
constexpr Address scientist_type = 0x29fb128;
Address image{};

template<class T> bool read(Address address, T& out) {
    SIZE_T received{};
    return address && ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(address),
        &out, sizeof(T), &received) && received == sizeof(T);
}

template<class Fn> Fn engine(Address rva) {
    return reinterpret_cast<Fn>(image + rva);
}

bool is(Address object, Address vtable) {
    Address actual{};
    return read(object, actual) && actual == image + vtable;
}

bool typed(Handle value, unsigned kind) {
    return static_cast<unsigned>(value) == kind && value >> 32;
}

bool parse_handle(std::string_view text, unsigned kind, Handle& out) {
    if (!text.starts_with("0x")) return false;
    const auto end = text.data() + text.size();
    const auto result = std::from_chars(text.data() + 2, end, out, 16);
    return result.ec == std::errc{} && result.ptr == end && typed(out, kind);
}

Address resolve(Handle value) {
    using Resolve = void* (__fastcall*)(const Handle*);
    return reinterpret_cast<Address>(engine<Resolve>(0x2284870)(&value));
}

bool bound(Address object, Address vtable, unsigned kind, Handle& handle) {
    return is(object, vtable) && read(object + 8, handle) && typed(handle, kind) && resolve(handle) == object;
}

bool inventory(Address header, Address stride, std::vector<Address>& entries) {
    Address data{};
    int capacity{}, count{};
    if (!read(header, data) || !read(header + 8, capacity) || !read(header + 12, count)
        || count < 0 || count > 10000 || capacity < count || (count && !data)) return false;
    for (int i = 0; i < count; ++i) {
        entries.push_back(data + static_cast<Address>(i)*stride);
    }
    return true;
}

std::string reject(const char* reason) {
    return std::string("{\"ok\":false,\"error\":\"") + reason + "\"}";
}

void write_handle(std::ostream& out, Handle handle) {
    if (!handle) out << "null";
    else out << "\"0x" << std::hex << handle << std::dec << '"';
}

struct Actor {
    Address world{}, idler{}, country{};
    int index{}, date{};
};

bool stable(const Actor& actor) {
    Address world{}, idler{};
    int played{}, date{};
    unsigned char paused{};
    return read(image + 0x33dd6b0, world) && world == actor.world
        && read(image + 0x33ddb10, idler) && idler == actor.idler && is(idler, 0x29e58d8)
        && read(idler + 0x6c1, paused) && paused == 1
        && read(world + 0x468, date) && date == actor.date
        && read(world + 0x520, played) && played == actor.index;
}

bool actor_at(std::string_view tag, Actor& actor) {
    if (tag.size() != 3 || !std::all_of(tag.begin(), tag.end(), [](char ch) { return ch >= 'A' && ch <= 'Z'; }))
        return false;
    struct NativeString { char text[16]{}; std::uint64_t size{3}, capacity{15}; } name;
    std::memcpy(name.text, tag.data(), tag.size());
    using Parse = void* (__fastcall*)(void*, const NativeString*);
    alignas(8) std::array<unsigned char, 16> tag_ref{};
    if (engine<Parse>(0x1168ae0)(tag_ref.data(), &name) != tag_ref.data()) return false;
    std::memcpy(&actor.index, tag_ref.data(), sizeof(actor.index));
    Address table{};
    int count{}, index{};
    return actor.index > 0 && read(image + 0x33dd6b0, actor.world) && actor.world
        && read(actor.world + 0x310, table) && table && read(actor.world + 0x31c, count) && actor.index < count
        && read(table + static_cast<Address>(actor.index)*8, actor.country)
        && is(actor.country, 0x2864730) && read(actor.country + 8, index) && index == actor.index
        && read(image + 0x33ddb10, actor.idler) && actor.idler
        && read(actor.world + 0x468, actor.date) && actor.date > 0 && stable(actor);
}

struct Scientist {
    Address character{};
    Handle handle{};
    bool operator==(const Scientist&) const = default;
};

bool scientists(const Actor& actor, std::vector<Scientist>& out) {
    // The ordinary scientist roster gets the role array, not the advisor status flags.
    using Getter = void* (__fastcall*)(void*);
    using Visible = bool (__fastcall*)(void*);
    const auto manager = engine<Getter>(0x734b40)(reinterpret_cast<void*>(actor.country));
    if (!manager) return false;
    const auto roster = reinterpret_cast<Address>(engine<Getter>(0x6f32f0)(manager));
    std::vector<Address> entries;
    if (!roster || !inventory(roster, 8, entries)) return false;
    for (const auto entry : entries) {
        Address role{}, character{}, backlink{};
        int country{};
        Handle handle{};
        if (!read(entry, role) || !is(role, scientist_type) || !read(role + 8, character)
            || !bound(character, character_type, 73, handle)
            || !read(character + 0xc0, backlink) || backlink != role
            || !read(character + 0x68, country) || country != actor.index) return false;
        if (engine<Visible>(0x14a8210)(reinterpret_cast<void*>(role))) out.push_back({character, handle});
    }
    std::sort(out.begin(), out.end(), [](const Scientist& a, const Scientist& b) { return a.handle < b.handle; });
    return std::adjacent_find(out.begin(), out.end()) == out.end();
}

struct Facility {
    Address program{}, building{};
    Handle handle{}, lead{};
    int province{}, project_id{}, supporting_count{}, template_id{};
    short level{}, healthy_levels{};
    std::int64_t partial_health{};
    bool active{}, dismantling{}, removal_pending{}, controlled{};
    bool operator==(const Facility&) const = default;
};

bool facility(const Actor& actor, Address program, Facility& out) {
    Handle lead{};
    Address province_table{}, place{}, type{};
    int country{}, limit{}, province_id{}, controller{};
    unsigned char project{}, dismantling{}, scheduled{};
    if (!bound(program, program_type, 83, out.handle)
        || !read(program + 0x18, country) || country != actor.index || !read(program + 0x1c, out.province)
        || !read(program + 0x48, type) || !is(type, 0x2861988) || !read(type + 8, out.template_id)
        || !read(program + 0x50, out.project_id) || !read(program + 0x54, project) || project > 1
        || !read(program + 0x58, lead) || (lead && !typed(lead, 73))
        || !read(program + 0x80, scheduled) || scheduled > 1
        || !read(program + 0xa0, dismantling) || dismantling > 1
        || !read(program + 0xbc, out.supporting_count) || out.supporting_count < 0
        || !read(actor.world + 0x2b0, province_table) || !province_table
        || !read(actor.world + 0x2bc, limit) || out.province <= 0 || out.province >= limit
        || !read(province_table + static_cast<Address>(out.province)*8, place) || !is(place, 0x29ee358)
        || !read(place + 0xa4, province_id) || province_id != out.province
        || !read(place + 0x188, controller)) return false;
    out.program = program;
    out.lead = lead;
    out.active = project != 0;
    out.dismantling = dismantling != 0;
    out.removal_pending = scheduled != 0;
    out.controlled = controller == actor.index;
    using ActualBuilding = void* (__fastcall*)(void*);
    out.building = reinterpret_cast<Address>(engine<ActualBuilding>(0x14ded20)(reinterpret_cast<void*>(program)));
    return !out.building || (is(out.building, 0x2a065c8) && read(out.building + 0x40, out.level)
        && read(out.building + 0x42, out.healthy_levels) && read(out.building + 0x48, out.partial_health));
}

bool facilities(const Actor& actor, std::vector<Facility>& out) {
    Address status{};
    std::vector<Address> ptrs;
    if (!read(actor.country + 0xfa8, status) || !is(status, 0x29ee0d8)
        || !inventory(status + 0x20, 8, ptrs)) return false;
    for (const auto address : ptrs) {
        Address program{};
        Facility next;
        if (!read(address, program) || !facility(actor, program, next)) return false;
        out.push_back(next);
    }
    return true;
}

bool healthy_idle(const Facility& facility) {
    return facility.controlled && !facility.active && !facility.dismantling && !facility.removal_pending
        && !facility.supporting_count && facility.level == 1
        && facility.healthy_levels == facility.level && facility.partial_health == 0;
}

bool can_offer(const Facility& facility, const Scientist& scientist) {
    using RosterCan = bool (__fastcall*)(void*, void*, unsigned char, void*);
    return engine<RosterCan>(0x1500dc0)(reinterpret_cast<void*>(facility.program),
        reinterpret_cast<void*>(scientist.character), 1, nullptr);
}

void emit(std::ostream& out, const Facility& facility, const std::vector<Scientist>& scientists) {
    out << "{\"program_handle\":";
    write_handle(out, facility.handle);
    out << ",\"scientist_handle\":";
    write_handle(out, facility.lead);
    const bool available = healthy_idle(facility);
    const bool removable = available && facility.lead && std::any_of(
        scientists.begin(), scientists.end(), [&](const Scientist& scientist) { return scientist.handle == facility.lead; });
    out << ",\"province_id\":" << facility.province << ",\"template_id\":" << facility.template_id
        << ",\"level\":" << facility.level << ",\"healthy_levels\":" << facility.healthy_levels
        << ",\"partial_health_raw\":" << facility.partial_health
        << ",\"controlled\":" << (facility.controlled ? "true" : "false")
        << ",\"active_project\":" << (facility.active ? "true" : "false")
        << ",\"dismantling\":" << (facility.dismantling ? "true" : "false")
        << ",\"removal_pending\":" << (facility.removal_pending ? "true" : "false")
        << ",\"supporting_count\":" << facility.supporting_count
        << ",\"lead_removable\":" << (removable ? "true" : "false") << ",\"eligible_scientists\":[";
    bool first = true;
    if (available && !facility.lead) {
        for (const auto& scientist : scientists) {
            if (!can_offer(facility, scientist)) continue;
            if (!first) out << ',';
            first = false;
            write_handle(out, scientist.handle);
        }
    }
    out << "]}";
}

std::string request(std::string_view wire) {
    if (wire == "status") {
        return "{\"ok\":true,\"operation\":\"native_scientist_assignment_v4\","
            "\"ready\":true,\"experimental\":false,\"abi_ready\":true,\"live_validated\":true,"
            "\"normal_command_queue\":true,\"scientist_assign\":true,\"scientist_remove\":true}";
    }
    std::istringstream in{std::string(wire)};
    std::string verb, country, program_text, scientist_text, extra;
    int date{}, province{};
    Handle program_handle{}, selected{};
    if (!(in >> verb >> country)) return reject("expected list TAG or guarded normal scientist command");
    const bool list = verb == "list";
    const bool remove = verb == "buildRemove" || verb == "postRemove";
    const bool post = verb == "postAssign" || verb == "postRemove";
    if ((!list && !remove && verb != "buildAssign" && verb != "postAssign")
        || (!list && (!(in >> date >> program_text >> province >> scientist_text) || date <= 0 || province <= 0
            || !parse_handle(program_text, 83, program_handle) || !parse_handle(scientist_text, 73, selected)))
        || (in >> extra)) return reject("invalid guarded normal scientist selection");
    Actor actor;
    if (!actor_at(country, actor) || (!list && date != actor.date))
        return reject("requires current paused played country and matching date");
    std::vector<Facility> programs;
    std::vector<Scientist> roster;
    if (!facilities(actor, programs)) return reject("own science program or physical facility inventory unavailable");
    if (!scientists(actor, roster) || !stable(actor)) return reject("own scientist roster unavailable");
    std::ostringstream out;
    out << "{\"ok\":true,\"operation\":\"" << operation << "\",\"scope\":\"" << scope
        << "\",\"country\":\"" << country << "\",\"date_raw\":" << actor.date << ",\"paused\":true,\"played\":true";
    if (list) {
        out << ",\"programs\":[";
        bool first = true;
        for (const auto& facility : programs) {
            if (!first) out << ',';
            first = false;
            emit(out, facility, roster);
        }
        if (!stable(actor)) return reject("clock or player changed during science list");
        out << "]}";
        return out.str();
    }
    const auto program = std::find_if(programs.begin(), programs.end(), [&](const Facility& facility) {
        return facility.handle == program_handle && facility.province == province;
    });
    const auto scientist = std::find_if(roster.begin(), roster.end(), [&](const Scientist& row) {
        return row.handle == selected;
    });
    if (program == programs.end() || scientist == roster.end() || !healthy_idle(*program))
        return reject("requires owned fully operational idle facility and exact own visible scientist");
    if (remove ? program->lead != selected : (program->lead || !can_offer(*program, *scientist)))
        return reject("stock lead assignment gate or current matching lead rejected");

    using Queue = void* (__fastcall*)(void*);
    using Allocate = void* (__fastcall*)(std::size_t);
    using Attach = void* (__fastcall*)(void*, void*, void*, unsigned char);
    using Unattach = void* (__fastcall*)(void*, void*, void*);
    using Destroy = void* (__fastcall*)(void*, unsigned);
    using CanExecute = bool (__fastcall*)(void*, void*);
    using Post = bool (__fastcall*)(void*, void*, unsigned char);
    const auto queue = engine<Queue>(0xb8e400)(reinterpret_cast<void*>(actor.idler));
    if (!queue) return reject("normal player command queue unavailable");
    const auto command = engine<Allocate>(0x25a01dc)(remove ? 0x38 : 0x40);
    if (!command) return reject("stock scientist command allocation failed");
    const auto building = reinterpret_cast<void*>(program->program);
    const auto character = reinterpret_cast<void*>(scientist->character);
    const auto built = remove ? engine<Unattach>(0x1f6aa50)(command, building, character)
                              : engine<Attach>(0x1f6a320)(command, building, character, 1);
    const auto address = reinterpret_cast<Address>(built);
    const auto destroy = engine<Destroy>(remove ? 0xe220f0 : 0xe22190);
    Handle built_program{}, built_scientist{};
    unsigned char lead{};
    Facility fresh;
    const bool matches = built == command && (remove
        ? is(address, 0x2b07d48) && read(address + 0x28, built_scientist) && read(address + 0x30, built_program)
        : is(address, 0x2b07c88) && read(address + 0x28, built_program)
            && read(address + 0x34, built_scientist) && read(address + 0x30, lead) && lead == 1);
    if (!matches || built_program != program_handle || built_scientist != selected
        || !facility(actor, program->program, fresh) || fresh != *program || !stable(actor)
        || (!remove && !can_offer(fresh, *scientist))) {
        destroy(command, 1);
        return reject("stock scientist command or frozen facility changed");
    }
    const bool can = engine<CanExecute>(remove ? 0x1f6c160 : 0x1f6bab0)(command, nullptr);
    const bool submitted = can && post;
    bool accepted{};
    if (submitted) accepted = engine<Post>(0x22c4250)(queue, command, 0);
    else destroy(command, 1);
    out << ",\"action\":\"" << (remove ? "remove" : "assign") << "\",\"program_handle\":";
    write_handle(out, program_handle);
    out << ",\"scientist_handle\":";
    write_handle(out, selected);
    out << ",\"previous_scientist_handle\":";
    write_handle(out, program->lead);
    out << ",\"province_id\":" << province << ",\"constructed_verified\":true,\"stock_roster_gate\":true"
        << ",\"can_execute\":" << (can ? "true" : "false")
        << ",\"posted\":" << (submitted ? "true" : "false")
        << ",\"queue_accepted\":" << (accepted ? "true" : "false")
        << ",\"effect_observed\":null}";
    return out.str();
}

const char* __cdecl callback(Address base, const char* wire) {
    static thread_local std::string result;
    result = base == image && wire ? request(wire) : reject("image context mismatch");
    return result.c_str();
}

DWORD WINAPI initialize(void*) {
    image = reinterpret_cast<Address>(GetModuleHandleW(nullptr));
    const auto bridge = GetModuleHandleW(L"iron_bridge.dll");
    const auto add = bridge ? reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(bridge, "IronRegisterOperation")) : nullptr;
    if (!add) return 11;
    wchar_t path[32768]{};
    if (!GetModuleFileNameW(nullptr, path, 32768)
        || iron::sidecar::hash_file(path) != "bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037") return 12;
    using iron::sidecar::pin;
    if (!pin(image, 0x1cb6760, "48895c2408574883ec204881c178120000498bd8488bfa")
        || !pin(image, 0x1500dc0, "48895c241848897424205557415441564157488d6c24f0")
        || !pin(image, 0x1cb6221, "488b0588747201ba20050000b92405000083b820050000")
        || !pin(image, 0x14a8210, "40534881ece0000000488bd94883790800750b32c04881")
        || !pin(image, 0x1f6a320, "48895c2410488974241848894c2408574883ec30410fb6")
        || !pin(image, 0x1f6aa50, "48895c241848894c2408574883ec30488bfa488bd9c641")
        || !pin(image, 0x1f6bab0, "48895c2410574883ec30488bf9488bda4883c128e8a7da")
        || !pin(image, 0x1f6c160, "48895c2410574883ec30488bf9488bda4883c130e8f7d3")
        || !pin(image, 0x1f6b460, "48895c240848896c24104889742418574883ec20488bd9")
        || !pin(image, 0x1f6b7f0, "48895c24084889742410574883ec20488bf933db4883c1")
        || !pin(image, 0x14ded20, "40534883ec20488b4148488bd983b8bc020000007e1ae8")
        || !pin(image, 0x14de6b0, "40534883ec2080795400488bd9750833c04883c4205bc3")
        || !pin(image, 0x22c4250, "48895c2408555657488dac2470ffffff4881ec90010000")) return 13;
    return add(operation, callback);
}
}

BOOL WINAPI DllMain(HINSTANCE dll, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(dll);
        const auto thread = CreateThread(nullptr, 0, initialize, nullptr, 0, nullptr);
        if (!thread) return FALSE;
        CloseHandle(thread);
    }
    return TRUE;
}
