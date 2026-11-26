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
constexpr char operation[] = "native_scientific_project_stop_restart_v1";
constexpr char scope[] = "played_own_paid_attached_project";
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

bool healthy_facility(const Facility& facility) {
    return facility.controlled && !facility.dismantling && !facility.removal_pending
        && !facility.supporting_count && facility.level == 1
        && facility.healthy_levels == facility.level && facility.partial_health == 0;
}

struct Tree {
    Address head{};
    std::size_t count{};
};

bool token_name(int token, std::string& out) {
    if (token <= 0) return false;
    using TokenName = Address (__fastcall*)(int);
    const Address name = engine<TokenName>(0x253ecd0)(token);
    std::uint64_t size{}, capacity{};
    if (!read(name + 0x10, size) || !read(name + 0x18, capacity)
        || !size || size > 150 || size > capacity) return false;
    Address data = name;
    if (capacity > 15 && !read(name, data)) return false;
    out.assign(static_cast<std::size_t>(size), 0);
    SIZE_T received{};
    if (!ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(data),
        out.data(), out.size(), &received) || received != out.size()) return false;
    return std::all_of(out.begin(), out.end(), [](char letter) {
        return (letter >= 'a' && letter <= 'z') || (letter >= 'A' && letter <= 'Z')
            || (letter >= '0' && letter <= '9') || letter == '_';
    });
}

struct Amount {
    std::string category;
    int value{};
    bool operator==(const Amount&) const = default;
};

bool tree_entries(Address node, Address end, std::vector<Amount>& entries,
                  std::size_t expected, unsigned depth = 0) {
    if (node == end) return true;
    if (entries.size() >= expected || depth > 8) return false;
    Address left{}, right{};
    int token{}, count{};
    Amount entry;
    if (!read(node, left) || !read(node + 0x10, right) || !read(node + 0x1c, token)
        || !read(node + 0x20, count) || count < 0 || !token_name(token, entry.category)
        || !entry.category.starts_with("specialization_")) return false;
    entry.value = count;
    if (!tree_entries(left, end, entries, expected, depth + 1)) return false;
    entries.push_back(std::move(entry));
    return entries.size() <= expected && tree_entries(right, end, entries, expected, depth + 1);
}

bool amounts(const Tree& tree, std::vector<Amount>& entries) {
    Address root{};
    return tree.count <= 16 && read(tree.head + 8, root)
        && tree_entries(root, tree.head, entries, tree.count) && entries.size() == tree.count;
}

void emit_amounts(std::ostream& out, const std::vector<Amount>& values) {
    out << '{';
    bool first = true;
    for (const auto& amount : values) {
        if (!first) out << ',';
        first = false;
        out << '"' << amount.category << "\":" << amount.value;
    }
    out << '}';
}

struct Project {
    Address object{}, definition{};
    Handle handle{}, attached{};
    int token{}, owner{};
    bool started{}, completed{};
    std::string key;
};

bool inspect_project(const Actor& actor, Address object, Project& project) {
    unsigned char started{};
    if (!bound(object, 0x29ff400, 86, project.handle)
        || !read(object + 0x18, project.token) || !token_name(project.token, project.key)
        || !read(object + 0x1c, project.owner) || project.owner != actor.index
        || !read(object + 0x20, project.definition) || !project.definition
        || !read(object + 0x60, project.attached)
        || (project.attached && !typed(project.attached, 83))
        || !read(object + 0x1bc, started) || started > 1) return false;
    using Completed = bool (__fastcall*)(Address);
    project.object = object;
    project.started = started != 0;
    project.completed = engine<Completed>(0x1069550)(object);
    return true;
}

bool owned_lead(const Actor& actor, const Facility& facility) {
    if (!facility.lead || !healthy_facility(facility)) return false;
    Address lead = resolve(facility.lead), scientist{};
    Handle handle{};
    int owner{};
    return bound(lead, 0x29fb0d0, 73, handle) && handle == facility.lead
        && read(lead + 0x68, owner) && owner == actor.index
        && read(lead + 0xc0, scientist) && is(scientist, 0x29fb128);
}

constexpr std::array<int, 4> phase_offsets{0x18, 0xe8, 0x168, 0x1e8};
enum class Phase : unsigned { Prototype, Completed, Stopping, Stopped };
constexpr std::array<const char*, 4> phase_names{"prototype", "completed", "stopping", "stopped"};

struct Activity {
    Project project;
    Phase phase{};
    int remaining_days{};
    std::int64_t stopping_progress{};
    bool can_stop{}, can_restart{};
};

bool activity(const Actor& actor, const Facility& facility, Address pool, Activity& out) {
    using Find = Address (__fastcall*)(Address, int);
    const Address object = engine<Find>(0x151dca0)(pool, facility.project_id);
    Address progress{}, phase{};
    unsigned char variant{};
    if (!inspect_project(actor, object, out.project) || out.project.attached != facility.handle
        || !out.project.started || !read(object + 0x28, progress) || !progress
        || !read(progress + 8, phase) || !read(progress + 0x10, variant)) return false;
    const auto match = std::find(phase_offsets.begin(), phase_offsets.end(), phase - progress);
    if (match == phase_offsets.end()) return false;
    out.phase = static_cast<Phase>(match - phase_offsets.begin());
    if (variant != (out.phase == Phase::Prototype ? 1 : 0)
        || out.project.completed != (out.phase == Phase::Completed)) return false;

    if (out.phase == Phase::Stopping) {
        // The stock stopping panel uses this active ratio and the state-2 duration.
        using Progress = std::int64_t* (__fastcall*)(Address, std::int64_t*);
        using Duration = int (__fastcall*)(Address, int);
        using RoundDays = std::int64_t (__fastcall*)(const std::int64_t*);
        if (engine<Progress>(0x1ac99d0)(progress, &out.stopping_progress) != &out.stopping_progress
            || out.stopping_progress < 0 || out.stopping_progress > 100000) return false;
        const int days = engine<Duration>(0x1ac9c50)(progress, 2);
        if (days <= 0 || days > 3650) return false;
        const auto remaining = (100000 - out.stopping_progress) * days;
        out.remaining_days = static_cast<int>(engine<RoundDays>(0x2572ef0)(&remaining));
    }
    if (!owned_lead(actor, facility)) return true;
    using RestartGate = bool (__fastcall*)(Address, Address, void*);
    out.can_stop = out.phase == Phase::Prototype;
    out.can_restart = out.phase == Phase::Stopping
        && engine<RestartGate>(0x1c89320)(facility.program, object, nullptr);
    return true;
}

void emit_facility(std::ostream& out, const Facility& facility, const Activity* active) {
    out << "{\"program_handle\":";
    write_handle(out, facility.handle);
    out << ",\"scientist_handle\":";
    write_handle(out, facility.lead);
    out << ",\"province_id\":" << facility.province << ",\"controlled\":" << (facility.controlled ? "true" : "false")
        << ",\"level\":" << facility.level << ",\"healthy_levels\":" << facility.healthy_levels
        << ",\"partial_health_raw\":" << facility.partial_health << ",\"active_project\":";
    if (active) {
        out << "{\"project_handle\":";
        write_handle(out, active->project.handle);
        const auto code = static_cast<unsigned>(active->phase);
        out << ",\"project_key\":\"" << active->project.key << "\",\"started\":true"
            << ",\"completed\":" << (active->project.completed ? "true" : "false")
            << ",\"phase\":\"" << phase_names[code] << "\",\"phase_code\":" << code
            << ",\"can_stop\":" << (active->can_stop ? "true" : "false")
            << ",\"can_restart\":" << (active->can_restart ? "true" : "false") << ",\"stop_days_remaining\":";
        if (active->phase == Phase::Stopping) out << active->remaining_days;
        else out << "null";
        out << ",\"stopping_progress_raw\":";
        if (active->phase == Phase::Stopping) out << active->stopping_progress;
        else out << "null";
        out << '}';
    } else out << "null";
    out << '}';
}

std::string request(std::string_view wire) {
    if (wire == "status") {
        return "{\"ok\":true,\"operation\":\"native_scientific_project_stop_restart_v1\","
            "\"ready\":true,\"normal_command_queue\":true,\"stop_research\":true,\"restart_research\":true}";
    }
    std::istringstream input{std::string(wire)};
    std::string verb, country, program_text, project_text, extra;
    int date{}, province{};
    Handle program_handle{}, project_handle{};
    if (!(input >> verb >> country)) return reject("expected list TAG or guarded stock research transition");
    const bool list = verb == "list";
    const bool post = verb == "postStop" || verb == "postRestart";
    const bool stop = verb == "buildStop" || verb == "postStop";
    if ((!list && !stop && verb != "buildRestart" && verb != "postRestart")
        || (!list && (!(input >> date >> program_text >> province >> project_text) || date <= 0 || province <= 0
            || !parse_handle(program_text, 83, program_handle) || !parse_handle(project_text, 86, project_handle)))
        || input >> extra) return reject("invalid guarded project transition");

    Actor actor;
    unsigned char debug_gate{};
    if (!actor_at(country, actor) || (!list && actor.date != date)
        || !read(image + 0x33ddaf3, debug_gate) || debug_gate)
        return reject("requires current paused played country, guarded date and stock project rules");
    Address status{}, pool{};
    Tree balances_tree;
    std::vector<Amount> balances;
    std::vector<Facility> programs;
    if (!read(actor.country + 0xfa8, status) || !is(status, 0x29ee0d8)
        || !read(status + 0x18, pool) || !pool || !read(status + 0x58, balances_tree)
        || !amounts(balances_tree, balances) || !facilities(actor, programs))
        return reject("own facility and breakthrough directory unavailable");

    std::ostringstream out;
    out << "{\"ok\":true,\"operation\":\"" << operation << "\",\"scope\":\"" << scope
        << "\",\"country\":\"" << country << "\",\"date_raw\":" << actor.date << ",\"paused\":true,\"played\":true";
    if (list) {
        out << ",\"breakthrough_balances_raw\":";
        emit_amounts(out, balances);
        out << ",\"programs\":[";
        bool first = true;
        for (const auto& facility : programs) {
            Activity active;
            if (facility.active && !activity(actor, facility, pool, active))
                return reject("own active project link or stock phase unavailable");
            if (!first) out << ',';
            first = false;
            emit_facility(out, facility, facility.active ? &active : nullptr);
        }
        if (!stable(actor)) return reject("clock or player changed during project lifecycle list");
        out << "]}";
        return out.str();
    }

    const auto selected = std::find_if(programs.begin(), programs.end(), [&](const Facility& row) {
        return row.handle == program_handle && row.province == province;
    });
    Activity active;
    if (selected == programs.end() || !selected->active || !activity(actor, *selected, pool, active)
        || active.project.handle != project_handle || (stop ? !active.can_stop : !active.can_restart))
        return reject("requires exact healthy own facility and offered transition of the paid current project");

    using Queue = void* (__fastcall*)(Address);
    using Allocate = void* (__fastcall*)(std::size_t);
    using StopCommand = void* (__fastcall*)(void*, Address);
    using RestartCommand = void* (__fastcall*)(void*, Address, Address);
    using Destroy = void* (__fastcall*)(void*, unsigned);
    using Can = bool (__fastcall*)(void*, void*);
    using Post = bool (__fastcall*)(void*, void*, unsigned char);
    const auto queue = engine<Queue>(0xb8e400)(actor.idler);
    if (!queue) return reject("normal player command queue unavailable");
    const std::size_t command_size = stop ? 0x30 : 0x38;
    void* const command = engine<Allocate>(0x25a01dc)(command_size);
    if (!command) return reject("stock project transition command allocation failed");
    const auto built = stop ? engine<StopCommand>(0x1f6a980)(command, active.project.object)
        : engine<RestartCommand>(0x1f6a810)(command, selected->program, active.project.object);
    const auto address = reinterpret_cast<Address>(built);
    const auto destroy = engine<Destroy>(stop ? 0x244930 : 0xe220f0);
    Handle built_program{}, built_project{};
    Facility fresh;
    Activity fresh_active;
    if (built != command || !is(address, stop ? 0x2b07ec8 : 0x2b07e08)
        || (!stop && (!read(address + 0x28, built_program) || built_program != program_handle))
        || !read(address + (stop ? 0x28 : 0x30), built_project) || built_project != project_handle
        || !stable(actor) || !facility(actor, selected->program, fresh) || fresh != *selected
        || !activity(actor, fresh, pool, fresh_active) || fresh_active.project.handle != project_handle
        || fresh_active.phase != active.phase || (stop ? !fresh_active.can_stop : !fresh_active.can_restart)
        || !read(image + 0x33ddaf3, debug_gate) || debug_gate) {
        destroy(command, 1);
        return reject("constructed command or exact same project phase changed");
    }
    const bool can = engine<Can>(stop ? 0x1f6c0b0 : 0x1f6be80)(command, nullptr);
    const bool submitted = can && post;
    const bool accepted = submitted && engine<Post>(0x22c4250)(queue, command, 0);
    if (!submitted) destroy(command, 1);
    out << ",\"action\":\"" << (stop ? "stop" : "restart") << "\",\"program_handle\":";
    write_handle(out, program_handle);
    out << ",\"project_handle\":";
    write_handle(out, project_handle);
    out << ",\"scientist_handle\":";
    write_handle(out, selected->lead);
    out << ",\"project_key\":\"" << active.project.key << "\",\"province_id\":" << province
        << ",\"previous_phase\":\"" << phase_names[static_cast<unsigned>(active.phase)]
        << "\",\"constructed_verified\":true,\"stock_phase_gate\":true"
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
    const auto register_op = bridge
        ? reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(bridge, "IronRegisterOperation"))
        : nullptr;
    if (!register_op) return 11;
    wchar_t path[32768]{};
    if (!GetModuleFileNameW(nullptr, path, 32768)
        || iron::sidecar::hash_file(path) != "bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037") return 12;
    using iron::sidecar::pin;
    if (!pin(image, 0x14ded20, "40534883ec20488b4148488bd983b8bc020000007e1ae8")
        || !pin(image, 0x151dca0, "4c8b59304c8bc94c63513cb8ffffffff66894424108bc2")
        || !pin(image, 0x1c89320, "488954241048894c240855535657415441554156415748")
        || !pin(image, 0x1f67140, "4c89742440488b49184533ffe8ff2310ff440fb6f084c0")
        || !pin(image, 0x1ac99d0, "40534883ec20480fbe41104c8d4108488bda4883c00174")
        || !pin(image, 0x1ac9c50, "40534883ec40488bd985d20f848d00000083ea01747d83")
        || !pin(image, 0x2572ef0, "4c8b0148b809e1d1c6116bf12949f7e848c1fa0e488bc2")
        || !pin(image, 0x1f6a980, "48894c2408534883ec30488bd9c6410800c7410cffffff")
        || !pin(image, 0x1f6c0b0, "40534883ec304883c128488bdae83e3661fe84c00f8581")
        || !pin(image, 0x1f6a810, "48895c241848894c2408574883ec30498bf8488bd9c641")
        || !pin(image, 0x1f6be80, "48895c241048896c24184889742420574883ec30488be9")
        || !pin(image, 0x22c4250, "48895c2408555657488dac2470ffffff4881ec90010000")) return 13;
    return register_op(operation, callback);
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
