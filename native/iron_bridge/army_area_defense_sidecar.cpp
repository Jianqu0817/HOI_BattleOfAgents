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

namespace {
using Address = std::uintptr_t;
using Handle = std::uint64_t;
constexpr char operation[] = "native_army_area_defense_v3";
constexpr char scope[] = "played_own_independent_army_single_owned_state";
constexpr unsigned int settings_bits = 0x1fe;
Address image{};

template<class T> bool read(Address address, T& value) {
    SIZE_T received{};
    return address && ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(address),
        &value, sizeof(T), &received) && received == sizeof(T);
}

template<class Fn> Fn engine(Address rva) {
    return reinterpret_cast<Fn>(image + rva);
}

template<class T> bool vector_at(Address address, std::vector<T>& out, int ceiling) {
    Address data{};
    int capacity{}, count{};
    if (!read(address, data) || !read(address + 8, capacity) || !read(address + 12, count)
        || count < 0 || count > ceiling || capacity < count || capacity > 100000) return false;
    out.resize(static_cast<std::size_t>(count));
    SIZE_T received{};
    return !count || (data && ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(data),
        out.data(), out.size() * sizeof(T), &received) && received == out.size() * sizeof(T));
}

template<class T> bool number(std::string_view text, T& value, int base = 10) {
    const auto end = text.data() + text.size();
    const auto result = std::from_chars(text.data(), end, value, base);
    return result.ec == std::errc{} && result.ptr == end;
}

bool handle(std::string_view text, Handle& value, unsigned kind) {
    return text.starts_with("0x") && number(text.substr(2), value, 16)
        && (value >> 32) && static_cast<unsigned>(value) == kind;
}

bool parse_members(std::string_view text, std::vector<Handle>& members) {
    for (;;) {
        const auto comma = text.find(',');
        Handle member{};
        if (!handle(text.substr(0, comma), member, 51) && !handle(text.substr(0, comma), member, 4713))
            return false;
        members.push_back(member);
        if (comma == text.npos) break;
        text.remove_prefix(comma + 1);
    }
    std::sort(members.begin(), members.end());
    return std::adjacent_find(members.begin(), members.end()) == members.end();
}

std::string reject(const char* reason) {
    return std::string("{\"ok\":false,\"error\":\"") + reason + "\"}";
}

void emit_handle(std::ostream& out, Handle value) {
    out << "\"0x" << std::hex << value << std::dec << '"';
}

void emit_handles(std::ostream& out, const std::vector<Handle>& items) {
    out << '[';
    bool first = true;
    for (const auto item : items) {
        if (!first) out << ',';
        first = false;
        emit_handle(out, item);
    }
    out << ']';
}

struct Context {
    Address world{}, idler{}, country{};
    iron::NativeArmyHierarchy hierarchy;
};

bool stable_clock(const Context& ctx) {
    Address world{}, idler{}, type{};
    int date{}, actor{};
    unsigned char paused{};
    const auto& snapshot = ctx.hierarchy.membership;
    return read(image + 0x33dd6b0, world) && world == ctx.world
        && read(image + 0x33ddb10, idler) && idler == ctx.idler
        && read(idler, type) && type == image + 0x29e58d8
        && read(idler + 0x6c1, paused) && paused == 1
        && read(world + 0x468, date) && date == snapshot.date_raw
        && read(world + 0x520, actor) && actor == snapshot.country;
}

bool context(std::string_view country, Context& ctx) {
    std::string reason;
    Address table{}, type{};
    int country_count{};
    return read(image + 0x33dd6b0, ctx.world) && ctx.world
        && read(image + 0x33ddb10, ctx.idler) && ctx.idler
        && iron::read_native_army_hierarchy(image, country, ctx.hierarchy, reason) && stable_clock(ctx)
        && read(ctx.world + 0x310, table) && table
        && read(ctx.world + 0x31c, country_count) && ctx.hierarchy.membership.country < country_count
        && read(table + sizeof(Address) * static_cast<Address>(ctx.hierarchy.membership.country), ctx.country)
        && read(ctx.country, type) && type == image + 0x2864730;
}

bool owned_states(const Context& ctx, std::vector<int>& controlled) {
    std::vector<Address> states;
    if (!vector_at(ctx.country + 0x460, states, 4096)) return false;
    for (const auto state : states) {
        Address type{};
        int id{}, owner{}, controller{};
        if (!read(state, type) || type != image + 0x29b4d58 || !read(state + 0x58, id)
            || !read(state + 0xc8, owner) || !read(state + 0xcc, controller)) return false;
        // Country's construction/state array also carries wartime administered entries.
        // A candidate needs both ownership and control on that exact CState.
        if (id > 0 && owner == ctx.hierarchy.membership.country && controller == owner)
            controlled.push_back(id);
    }
    std::sort(controlled.begin(), controlled.end());
    return std::adjacent_find(controlled.begin(), controlled.end()) == controlled.end();
}

bool current_settings(const Context& ctx, unsigned& settings) {
    // CInGameIdler::GetBattlePlanTool returns +0xa48 (stock virtual +0xc8).
    // The first Area Defense map click supplies the controller's existing filter.
    Address tool{}, idler{};
    return read(ctx.idler + 0xa48, tool) && tool && read(tool + 0x50, idler)
        && idler == ctx.idler && read(tool + 0x240, settings) && (settings & ~settings_bits) == 0;
}

bool members_idle(const Context& ctx, const iron::NativeHierarchyGroup& group) {
    using Controllable = bool (__fastcall*)(void*);
    using AssignedOrder = void* (__fastcall*)(void*);
    const auto& units = ctx.hierarchy.membership.units;
    for (const auto member : group.member_handles) {
        const auto unit = std::find_if(units.begin(), units.end(), [&](const auto& candidate) {
            return candidate.handle == member;
        });
        int path{}, battle{};
        unsigned kind{};
        if (unit == units.end() || unit->army_handle != group.handle
            || !read(unit->pointer + 8, kind) || (kind != 0 && kind != 13)
            || !read(unit->pointer + 0x20c, path) || path
            || !read(unit->pointer + 0x1b4, battle) || battle
            || engine<AssignedOrder>(0xc44d20)(reinterpret_cast<void*>(unit->pointer + 0xb8))
            || engine<AssignedOrder>(0xc45310)(reinterpret_cast<void*>(unit->pointer + 0xb8))
            || !engine<Controllable>(0xc56f50)(reinterpret_cast<void*>(unit->pointer))) return false;
    }
    return !group.member_handles.empty();
}

struct Plan {
    Address pointer{};
    int id{};
    unsigned settings{};
    std::vector<int> states;
    std::vector<Handle> assigned_members;
    bool executing{};
    bool operator==(const Plan&) const = default;
};

struct Snapshot {
    std::vector<Handle> members;
    Plan plan;
    unsigned defaults{};
    bool destination_owned{}, other_orders{}, idle{}, exercise{}, transport{};
    bool operator==(const Snapshot&) const = default;
};

bool read_plan(const Context& ctx, const iron::NativeHierarchyGroup& group, Address object, Plan& plan) {
    constexpr int area_defense_type = 5;
    Address type{}, owner{};
    int kind{};
    unsigned char executing{}, special{}, branch{};
    std::vector<Address> primary, secondary, assigned;
    if (!read(object, type) || type != image + 0x2a026e8 || !read(object + 0x30, kind)
        || kind != area_defense_type || !read(object + 0x38, owner) || owner != group.pointer
        || !read(object + 0x244, plan.id) || plan.id <= 0
        || !read(object + 0x248, executing) || executing > 1
        || !read(object + 0x298, special) || special || !read(object + 0x299, branch) || branch
        || !vector_at(object + 0x1f8, primary, 1024) || !primary.empty()
        || !vector_at(object + 0x2d0, secondary, 1024) || !secondary.empty()
        || !vector_at(object + 0xe0, plan.states, 4096) || plan.states.empty()
        || !read(object + 0xf8, plan.settings) || (plan.settings & ~settings_bits)
        || !vector_at(object + 0x210, assigned, 10000)) return false;
    using Resolve = void* (__fastcall*)(void*, int);
    if (reinterpret_cast<Address>(engine<Resolve>(0xc402a0)(reinterpret_cast<void*>(group.pointer), plan.id))
        != object) return false;

    const auto& units = ctx.hierarchy.membership.units;
    for (const auto member : assigned) {
        const auto unit = std::find_if(units.begin(), units.end(), [&](const auto& candidate) {
            return candidate.pointer + 0xb8 == member;
        });
        if (unit == units.end() || unit->army_handle != group.handle) return false;
        plan.assigned_members.push_back(unit->handle);
    }
    std::sort(plan.assigned_members.begin(), plan.assigned_members.end());
    std::sort(plan.states.begin(), plan.states.end());
    plan.pointer = object;
    plan.executing = executing != 0;
    return true;
}

bool snapshot(const Context& ctx, const iron::NativeHierarchyGroup& group, int state_id, Snapshot& out) {
    unsigned char exercise{};
    Address transport{};
    if (!current_settings(ctx, out.defaults) || !read(group.pointer + 0x19d, exercise) || exercise > 1
        || !read(group.pointer + 0x1b0, transport)) return false;
    if (state_id) {
        std::vector<int> controlled;
        if (!owned_states(ctx, controlled)) return false;
        out.destination_owned = std::binary_search(controlled.begin(), controlled.end(), state_id);
    }
    out.exercise = exercise != 0;
    out.transport = transport != 0;
    out.idle = members_idle(ctx, group);
    out.members = group.member_handles;
    std::sort(out.members.begin(), out.members.end());

    std::vector<Address> roots;
    for (const auto offset : {0x98, 0xb0, 0xc8}) {
        std::vector<Address> orders;
        if (!vector_at(group.pointer + offset, orders, 1024)) return false;
        for (const auto order : orders) {
            if (std::find(roots.begin(), roots.end(), order) == roots.end()) roots.push_back(order);
        }
    }
    if (roots.size() == 1 && read_plan(ctx, group, roots.front(), out.plan)) return true;
    out.plan = {};
    out.other_orders = !roots.empty();
    return true;
}

void emit_snapshot(std::ostream& out, const iron::NativeHierarchyGroup& group,
                   const Snapshot& state, bool destination = true) {
    out << "\"group_handle\":";
    emit_handle(out, group.handle);
    out << ",\"theatre_handle\":";
    emit_handle(out, group.theatre_handle);
    out << ",\"member_handles\":";
    emit_handles(out, state.members);
    if (destination) {
        out << ",\"selected_state_owned_and_controlled\":" << (state.destination_owned ? "true" : "false");
    }
    out << ",\"idle\":" << (state.idle ? "true" : "false")
        << ",\"exercising\":" << (state.exercise ? "true" : "false")
        << ",\"transport\":" << (state.transport ? "true" : "false")
        << ",\"other_orders\":" << (state.other_orders ? "true" : "false")
        << ",\"current_settings\":" << state.defaults << ",\"plan\":";
    const auto& plan = state.plan;
    if (!plan.id) {
        out << "null";
        return;
    }
    out << "{\"order_id\":" << plan.id << ",\"settings\":" << plan.settings
        << ",\"executing\":" << (plan.executing ? "true" : "false") << ",\"state_ids\":[";
    for (std::size_t i = 0; i < plan.states.size(); ++i) {
        if (i) out << ',';
        out << plan.states[i];
    }
    out << "],\"assigned_member_handles\":";
    emit_handles(out, plan.assigned_members);
    out << '}';
}

bool matches_create_command(Address command, int state_id, unsigned settings, Handle group) {
    std::uint64_t actual_group{};
    Address type{};
    int order{};
    unsigned short mode{};
    unsigned command_settings{};
    std::vector<int> states;
    return read(command, type) && type == image + 0x2a861e0
        && read(command + 0x28, actual_group) && actual_group == group
        && read(command + 0x30, order) && order == 0
        && vector_at(command + 0x38, states, 1) && states == std::vector<int>{state_id}
        && read(command + 0x50, mode) && mode == 0x100
        && read(command + 0x54, command_settings) && command_settings == settings;
}

bool matches_cancel_command(Address command, int order_id, Handle group) {
    Address type{};
    std::uint64_t actual_group{};
    int order{};
    return read(command, type) && type == image + 0x2a84c20
        && read(command + 0x28, actual_group) && actual_group == group
        && read(command + 0x30, order) && order == order_id;
}

void header(std::ostream& out, std::string_view country, int date) {
    out << "{\"ok\":true,\"operation\":\"" << operation << "\",\"scope\":\"" << scope
        << "\",\"country\":\"" << country << "\",\"date_raw\":" << date
        << ",\"paused\":true,\"played\":true";
}

bool ordinary_army(const iron::NativeHierarchyGroup& group) {
    return !group.army_group && !group.parent_handle && group.child_handles.empty();
}

std::string list(std::string_view country) {
    Context ctx;
    std::vector<int> controlled;
    if (!context(country, ctx)) return reject("requires current paused own army hierarchy");
    if (!owned_states(ctx, controlled)) return reject("current country state array unavailable");
    std::ostringstream out;
    header(out, country, ctx.hierarchy.membership.date_raw);
    out << ",\"owned_state_ids\":[";
    bool first = true;
    for (const auto id : controlled) {
        if (!first) out << ',';
        first = false;
        out << id;
    }
    out << "],\"groups\":[";
    first = true;
    for (const auto& group : ctx.hierarchy.groups) {
        if (!ordinary_army(group)) continue;
        Snapshot current;
        if (!snapshot(ctx, group, 0, current)) return reject("ordinary army plan inventory unavailable");
        if (!first) out << ',';
        first = false;
        out << '{';
        emit_snapshot(out, group, current, false);
        out << '}';
    }
    if (!stable_clock(ctx)) return reject("clock or player changed during plan inventory capture");
    out << "]}";
    return out.str();
}

std::string request(std::string_view wire) {
    if (wire == "status") {
        return "{\"ok\":true,\"operation\":\"native_army_area_defense_v3\","
            "\"experimental\":false,\"ready\":true,\"abi_ready\":true,\"live_validated\":true,"
            "\"normal_command_queue\":true,\"army_area_defense_create\":true,\"army_area_defense_cancel\":true}";
    }

    std::istringstream in{std::string(wire)};
    std::string verb, country, group_text, members_text, extra;
    Handle group_handle{};
    int state_id{}, date{}, order_id{};
    unsigned settings{};
    std::vector<Handle> members;
    if (!(in >> verb >> country)) return reject("expected action or list TAG");
    if (verb == "list") return (in >> extra) ? reject("expected only list TAG") : list(country);
    if (!(in >> group_text >> state_id) || !handle(group_text, group_handle, 53) || state_id <= 0)
        return reject("expected verb TAG group_handle positive_state_id");
    const bool query = verb == "state";
    const bool cancel = verb == "buildCancel" || verb == "postCancel";
    const bool post = verb == "postCreate" || verb == "postCancel";
    if ((!query && !cancel && verb != "buildCreate" && verb != "postCreate")
        || (!query && (!(in >> date >> settings >> order_id >> members_text) || date <= 0
            || (settings & ~settings_bits) || (cancel ? order_id <= 0 : order_id != 0)
            || !parse_members(members_text, members))) || (in >> extra))
        return reject("invalid exact area-defense selection");

    Context ctx;
    if (!context(country, ctx) || (!query && date != ctx.hierarchy.membership.date_raw))
        return reject("requires current paused own land hierarchy");
    const auto& groups = ctx.hierarchy.groups;
    const auto group = std::find_if(groups.begin(), groups.end(), [&](const auto& candidate) {
        return candidate.handle == group_handle;
    });
    Snapshot prior;
    if (group == groups.end() || !ordinary_army(*group)
        || !snapshot(ctx, *group, state_id, prior) || !stable_clock(ctx))
        return reject("requires current own independent ordinary army");

    std::ostringstream out;
    header(out, country, ctx.hierarchy.membership.date_raw);
    out << ",\"state_id\":" << state_id;
    if (query) {
        out << ',';
        emit_snapshot(out, *group, prior);
        out << '}';
        return out.str();
    }

    if (!prior.destination_owned || prior.other_orders || prior.exercise || prior.transport
        || members.empty() || prior.members != members)
        return reject("requires unchanged own army members and an owned controlled state without conflicting orders");
    if (cancel) {
        if (prior.plan.id != order_id || prior.plan.settings != settings
            || prior.plan.states != std::vector<int>{state_id} || prior.plan.assigned_members != members)
            return reject("ordinary single-state area-defense plan changed before cancel");
    } else if (prior.plan.id || !prior.idle || prior.defaults != settings) {
        return reject("create requires no existing plans, idle members and current stock settings");
    }

    using GetQueue = void* (__fastcall*)(void*);
    using Allocate = void* (__fastcall*)(std::size_t);
    using BuildCreate = void* (__fastcall*)(void*, void*, int, int, unsigned);
    using BuildCancel = void* (__fastcall*)(void*, void*, int);
    using Destroy = void* (__fastcall*)(void*, unsigned);
    using Can = bool (__fastcall*)(void*, void*);
    using Post = bool (__fastcall*)(void*, void*, unsigned char);
    const auto queue = engine<GetQueue>(0xb8e400)(reinterpret_cast<void*>(ctx.idler));
    if (!queue) return reject("normal player command queue unavailable");
    const auto command = engine<Allocate>(0x25a01dc)(cancel ? 0x38 : 0x58);
    if (!command) return reject("stock command allocation failed");
    const auto group_pointer = reinterpret_cast<void*>(group->pointer);
    const auto built = cancel
        ? engine<BuildCancel>(0x18c89d0)(command, group_pointer, order_id)
        : engine<BuildCreate>(0x18c7120)(command, group_pointer, 0, state_id, settings);
    const auto address = reinterpret_cast<Address>(built);
    const auto destroy = engine<Destroy>(cancel ? 0xe220f0 : 0x18cc640);
    const bool verified = built == command
        && (cancel ? matches_cancel_command(address, order_id, group_handle)
                   : matches_create_command(address, state_id, settings, group_handle));
    Snapshot fresh;
    if (!verified || !snapshot(ctx, *group, state_id, fresh) || fresh != prior || !stable_clock(ctx)) {
        destroy(command, 1);
        return reject("command identity or native area-defense baseline changed");
    }
    const bool can = engine<Can>(cancel ? 0x18def50 : 0x18de3e0)(command, nullptr);
    if (post && can) {
        const auto accepted = engine<Post>(0x22c4250)(queue, command, 0);
        out << ",\"posted\":true,\"queue_accepted\":" << (accepted ? "true" : "false");
    } else {
        destroy(command, 1);
        out << ",\"posted\":false,\"queue_accepted\":false";
    }
    out << ",\"constructed_verified\":true,\"can_execute\":" << (can ? "true" : "false")
        << ",\"action\":\"" << (cancel ? "cancel" : "create") << "\",\"order_id\":" << order_id
        << ",\"settings\":" << settings << ",\"applied_result\":null,";
    emit_snapshot(out, *group, prior);
    out << '}';
    return out.str();
}

const char* __cdecl callback(Address base, const char* data) {
    static thread_local std::string result;
    result = base == image && data ? request(data) : reject("image context mismatch");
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
    if (!pin(image, 0xfd556f, "e8ac1b8f00488bd8eb0233dbe9750100")
        || !pin(image, 0xfd3a76, "e8554f8f00eb03498bc64533c0488bd0488bcbe8")
        || !pin(image, 0xe33d70, "488b81480a0000c3")
        || !pin(image, 0x18c7120, "48895c241044894c242048894c24085556574883ec3041")
        || !pin(image, 0x18de3e0, "48895c2408574883ec20488bf94883c128e85ace2dff84")
        || !pin(image, 0x18d3400, "48895c241048896c2418565741564883ec60488bf14883")
        || !pin(image, 0x18cc640, "48895c2408574883ec208bfa488bd9488b51384885d274")
        || !pin(image, 0x18c89d0, "48895c241048894c2408574883ec30418bf8488bd9c641")
        || !pin(image, 0x18def50, "48895c2408574883ec20488bf94883c128e8eac22dff84")
        || !pin(image, 0x18d6050, "48895c241048896c241848897424205741544155415641")
        || !pin(image, 0x22c4250, "48895c2408555657488dac2470ffffff4881ec90010000")
        || !pin(image, 0xc402a0, "48895c240848896c24104889742418574883ec208bea48")
        || !pin(image, 0xc44d20, "48895c2408574883ec20488bf9488d591080792800741f")
        || !pin(image, 0xc45310, "48895c240848896c2410488974241857415641574883ec")
        || !pin(image, 0xc56f50, "4883ec38803db686a3020048")) return 13;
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
