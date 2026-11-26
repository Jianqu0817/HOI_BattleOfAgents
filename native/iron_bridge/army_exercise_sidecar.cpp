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
constexpr char operation_name[] = "native_army_exercise_v2";
constexpr char scope[] = "played_own_independent_idle_army";
constexpr Address command_type = 0x2a865a0;
Address image{};

template<class T> bool read(Address address, T& value) {
    SIZE_T received{};
    return ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(address), &value, sizeof(T), &received)
        && received == sizeof(T);
}

template<class Fn> Fn engine(Address rva) {
    return reinterpret_cast<Fn>(image + rva);
}

template<class T> bool parse(std::string_view text, T& result, int base = 10) {
    const auto decoded = std::from_chars(text.data(), text.data() + text.size(), result, base);
    return decoded.ec == std::errc{} && decoded.ptr == text.data() + text.size();
}

bool parse_handle(std::string_view text, std::uint64_t& value) {
    return text.starts_with("0x") && parse(text.substr(2), value, 16) && (value >> 32) != 0;
}

bool parse_members(std::string_view text, std::vector<std::uint64_t>& members) {
    for (;;) {
        std::uint64_t member{};
        const auto end = text.find(',');
        if (!parse_handle(text.substr(0, end), member)) return false;
        members.push_back(member);
        if (end == text.npos) break;
        text.remove_prefix(end + 1);
    }
    std::sort(members.begin(), members.end());
    return std::adjacent_find(members.begin(), members.end()) == members.end();
}

std::string reject(const char* reason) {
    return std::string("{\"ok\":false,\"error\":\"") + reason + "\"}";
}

std::string handle(std::uint64_t value) {
    std::ostringstream out;
    out << "\"0x" << std::hex << value << '"';
    return out.str();
}

void handles(std::ostringstream& out, const std::vector<std::uint64_t>& values) {
    out << '[';
    for (std::size_t i = 0; i < values.size(); ++i) {
        if (i) out << ',';
        out << handle(values[i]);
    }
    out << ']';
}

struct Context {
    Address world{}, idler{};
    iron::NativeArmyHierarchy hierarchy;
};

bool stable_clock(const Context& ctx) {
    Address world{}, idler{}, type{};
    int date{}, actor{};
    unsigned char paused{};
    const auto& own = ctx.hierarchy.membership;
    return read(image + 0x33dd6b0, world) && world == ctx.world
        && read(image + 0x33ddb10, idler) && idler == ctx.idler
        && read(idler, type) && type == image + 0x29e58d8 && read(idler + 0x6c1, paused) && paused == 1
        && read(world + 0x468, date) && date == own.date_raw
        && read(world + 0x520, actor) && actor == own.country;
}

struct ExerciseState {
    unsigned char enabled{}, until_trained{};
    bool assigned_orders{}, members_idle{};
    bool operator==(const ExerciseState&) const = default;
};

bool exercise_state(const Context& ctx, const iron::NativeHierarchyGroup& group, ExerciseState& out) {
    if (!read(group.pointer + 0x19d, out.enabled) || out.enabled > 1
        || !read(group.pointer + 0x1a0, out.until_trained) || out.until_trained > out.enabled) return false;
    // The root order inventories are shared with the stock battle-plan reader.
    for (const auto count_offset : {0xa4, 0xbc, 0xd4}) {
        int count{};
        if (!read(group.pointer + count_offset, count) || count < 0 || count > 100000) return false;
        out.assigned_orders = out.assigned_orders || count != 0;
    }
    out.members_idle = !group.army_group && !group.member_handles.empty();
    using Controllable = bool (__fastcall*)(void*);
    using MemberOrder = void* (__fastcall*)(void*);
    Address group_transport{};
    if (!read(group.pointer + 0x1b0, group_transport)) return false;
    out.assigned_orders = out.assigned_orders || group_transport != 0;
    const auto& units = ctx.hierarchy.membership.units;
    for (const auto member : group.member_handles) {
        const auto unit = std::find_if(units.begin(), units.end(), [&](const auto& u) { return u.handle == member; });
        int path_count{}, battle_count{};
        unsigned unit_kind{};
        if (unit == units.end() || unit->army_handle != group.handle
            || !read(unit->pointer + 8, unit_kind)
            || !read(unit->pointer + 0x20c, path_count) || path_count < 0
            || !read(unit->pointer + 0x1b4, battle_count) || battle_count < 0) return false;
        out.members_idle = out.members_idle && (unit_kind == 0 || unit_kind == 13)
            && !path_count && !battle_count
            && !engine<MemberOrder>(0xc44d20)(reinterpret_cast<void*>(unit->pointer + 0xb8))
            && !engine<MemberOrder>(0xc45310)(reinterpret_cast<void*>(unit->pointer + 0xb8))
            && engine<Controllable>(0xc56f50)(reinterpret_cast<void*>(unit->pointer));
    }
    return true;
}

void group_json(std::ostringstream& out, const iron::NativeHierarchyGroup& group, const ExerciseState& state) {
    out << "{\"group_handle\":" << handle(group.handle)
        << ",\"army_group\":" << (group.army_group ? "true" : "false")
        << ",\"theatre_handle\":" << handle(group.theatre_handle)
        << ",\"parent_handle\":" << (group.parent_handle ? handle(group.parent_handle) : "null")
        << ",\"enabled\":" << (state.enabled ? "true" : "false")
        << ",\"until_trained\":" << (state.until_trained ? "true" : "false")
        << ",\"assigned_orders\":" << (state.assigned_orders ? "true" : "false")
        << ",\"members_idle\":" << (state.members_idle ? "true" : "false")
        << ",\"child_handles\":";
    handles(out, group.child_handles);
    out << ",\"member_handles\":";
    handles(out, group.member_handles);
    out << '}';
}

std::string request(std::string_view wire) {
    if (wire == "status")
        return "{\"ok\":true,\"operation\":\"native_army_exercise_v2\",\"experimental\":false,\"ready\":true,\"abi_ready\":true,\"live_validated\":true,\"normal_command_queue\":true,\"army_exercise_set\":true}";
    std::istringstream in{std::string(wire)};
    std::string verb, country, date, group, expected, desired, members, extra;
    if (!(in >> verb >> country)) return reject("expected list TAG or exact build/normalPost");
    const bool list = verb == "list";
    const bool post = verb == "normalPost";
    int wanted_date{};
    std::uint64_t group_id{};
    unsigned before{}, target{};
    std::vector<std::uint64_t> expected_members;
    if ((!list && !post && verb != "build")
        || (!list && (!(in >> date >> group >> expected >> desired >> members)
            || !parse(date, wanted_date) || wanted_date <= 0 || !parse_handle(group, group_id)
            || static_cast<std::uint32_t>(group_id) != 53
            || !parse(expected, before) || before > 1 || !parse(desired, target) || target > 1
            || before == target || !parse_members(members, expected_members)))
        || (in >> extra)) return reject("invalid exact exercise selection");

    Context ctx;
    std::string reason;
    if (!read(image + 0x33dd6b0, ctx.world) || !ctx.world || !read(image + 0x33ddb10, ctx.idler) || !ctx.idler
        || !iron::read_native_army_hierarchy(image, country, ctx.hierarchy, reason)
        || (!list && ctx.hierarchy.membership.date_raw != wanted_date) || !stable_clock(ctx))
        return reject("requires paused current own registered hierarchy");
    std::ostringstream out;
    if (list) {
        out << "{\"ok\":true,\"operation\":\"" << operation_name << "\",\"country\":\"" << country
            << "\",\"date_raw\":" << ctx.hierarchy.membership.date_raw << ",\"paused\":true,\"played\":true,\"scope\":\""
            << scope << "\",\"groups\":[";
        bool first = true;
        for (const auto& g : ctx.hierarchy.groups) {
            ExerciseState state;
            if (!exercise_state(ctx, g, state)) return reject("own army exercise state unavailable");
            if (!first) out << ',';
            first = false;
            group_json(out, g, state);
        }
        if (!stable_clock(ctx)) return reject("clock/controller changed during exercise read");
        out << "]}";
        return out.str();
    }
    const auto& groups = ctx.hierarchy.groups;
    const auto selected = std::find_if(groups.begin(), groups.end(), [&](const auto& g) { return g.handle == group_id; });
    ExerciseState prior;
    if (selected == groups.end() || selected->army_group || selected->parent_handle || !selected->child_handles.empty()
        || !exercise_state(ctx, *selected, prior) || prior.assigned_orders || !prior.members_idle
        || prior.enabled != before || prior.until_trained) return reject("requires a controller-owned independent idle army without assigned orders");
    auto current_members = selected->member_handles;
    std::sort(current_members.begin(), current_members.end());
    if (current_members != expected_members) return reject("frozen exercise members changed");
    using GetQueue = void* (__fastcall*)(void*);
    using Allocate = void* (__fastcall*)(std::size_t);
    using Construct = void* (__fastcall*)(void*, void*, unsigned char, unsigned char);
    using Destroy = void* (__fastcall*)(void*, unsigned);
    using Can = bool (__fastcall*)(void*, void*);
    using Post = bool (__fastcall*)(void*, void*, unsigned char);
    const auto queue = engine<GetQueue>(0xb8e400)(reinterpret_cast<void*>(ctx.idler));
    if (!queue) return reject("normal command queue unavailable");
    const auto command = engine<Allocate>(0x25a01dc)(0x38);
    if (!command) return reject("exercise command allocation failed");
    const auto built = engine<Construct>(0x18caf50)(
        command, reinterpret_cast<void*>(selected->pointer), static_cast<unsigned char>(target), 0);
    const auto address = reinterpret_cast<Address>(built);
    const auto destroy = engine<Destroy>(0xe220f0);
    Address type{};
    std::uint64_t actual_group{};
    unsigned char setting{}, until_trained{};
    ExerciseState fresh;
    if (built != command || !read(address, type) || type != image + command_type
        || !read(address + 0x28, actual_group) || actual_group != group_id
        || !read(address + 0x30, setting) || setting != target
        || !read(address + 0x31, until_trained) || until_trained
        || !exercise_state(ctx, *selected, fresh) || fresh != prior || !stable_clock(ctx)) {
        destroy(command, 1);
        return reject("normal exercise command identity or baseline changed");
    }
    const bool can = engine<Can>(0x18dfff0)(command, nullptr);
    const bool posted = post && can;
    bool accepted = false;
    if (posted) accepted = engine<Post>(0x22c4250)(queue, command, 0);
    else destroy(command, 1);
    out << "{\"ok\":" << (can && (!post || accepted) ? "true" : "false")
        << ",\"operation\":\"" << operation_name << "\",\"country\":\"" << country << "\",\"date_raw\":" << wanted_date
        << ",\"group_handle\":" << handle(group_id) << ",\"previous_enabled\":" << (before ? "true" : "false")
        << ",\"enabled\":" << (target ? "true" : "false") << ",\"until_trained\":false"
        << ",\"constructed_verified\":true,\"can_execute\":" << (can ? "true" : "false")
        << ",\"posted\":" << (posted ? "true" : "false") << ",\"queue_accepted\":" << (accepted ? "true" : "false")
        << ",\"member_handles\":";
    handles(out, current_members);
    out << ",\"exercise_progress\":null}";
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
        || iron::sidecar::hash_file(path) != "bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037")
        return 12;
    using iron::sidecar::pin;
    if (!pin(image, 0x177b1a0, "48895c241048896c2418488974242057415641574883ec")
        || !pin(image, 0x18caf50, "48895c2410488974242048894c2408574883ec30410fb6f9")
        || !pin(image, 0x18dfff0, "48895c24104889742418574883ec30488bf1488bda4883c1")
        || !pin(image, 0x18dafc0, "48895c24104889742418574883ec20488bf933db4883c128")
        || !pin(image, 0xc4bd10, "48895c24084889742418574883ec30803deb38a4020041")
        || !pin(image, 0xc44d20, "48895c2408574883ec20488bf9488d591080792800741f")
        || !pin(image, 0xc45310, "48895c240848896c2410488974241857415641574883ec")
        || !pin(image, 0xc56f50, "4883ec38803db686a3020048")) return 13;
    return add(operation_name, callback);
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
