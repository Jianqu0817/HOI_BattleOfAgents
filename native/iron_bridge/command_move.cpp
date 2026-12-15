#include "command_move.hpp"
#include <Windows.h>
#include <array>
#include <charconv>
#include <cstring>
#include <sstream>
#include <vector>

namespace iron {
namespace {
constexpr std::uintptr_t kArmyVtable = 0x29d6d98;
constexpr std::uintptr_t kIdlerRoot = 0x33ddb10;
constexpr std::uintptr_t kIdlerVtable = 0x29e58d8;
constexpr std::uintptr_t kGetQueue = 0xb8e400;
constexpr std::uintptr_t kNew = 0x25a01dc;
constexpr std::uintptr_t kMoveCtor = 0x13f6c30;
constexpr std::uintptr_t kMoveVtable = 0x2a2cde0;
constexpr std::uintptr_t kMoveActionVtable = 0x2a1fac8;
constexpr std::uintptr_t kMoveDelete = 0x13f8610;
constexpr std::uintptr_t kPost = 0x22c4250;
constexpr std::uintptr_t kStrategicCtor = 0x13f7ff0;
constexpr std::uintptr_t kStrategicCommandVtable = 0x2a2df20;
constexpr std::uintptr_t kStrategicActionVtable = 0x2a1fc68;
constexpr std::uintptr_t kStrategicCan = 0x14022d0;
constexpr std::uintptr_t kStrategicDelete = 0xe22120;
constexpr std::uintptr_t kReadStrategicMode = 0xc570e0;

using Allocate = void* (__fastcall*)(std::size_t);
using MoveCtor = void* (__fastcall*)(void*, void*, int, unsigned char, int,
    unsigned char, unsigned char, unsigned char, unsigned char, unsigned char);
using DeleteMove = void* (__fastcall*)(void*, unsigned int);
using GetQueue = void* (__fastcall*)(void*);
using Post = bool (__fastcall*)(void*, void*, unsigned char);

template<typename T> bool read(std::uintptr_t address, T& value) {
    SIZE_T received = 0;
    return ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(address),
        &value, sizeof(value), &received) && received == sizeof(value);
}
std::string error(const char* message) {
    return std::string("{\"ok\":false,\"error\":\"") + message + "\"}";
}
bool number(std::string_view text, std::uint64_t& value, int radix) {
    if (radix == 16 && text.size() > 2 && text.substr(0, 2) == "0x") text.remove_prefix(2);
    if (text.empty()) return false;
    auto result = std::from_chars(text.data(), text.data() + text.size(), value, radix);
    return result.ec == std::errc{} && result.ptr == text.data() + text.size();
}
std::vector<std::string_view> split(std::string_view value) {
    std::vector<std::string_view> result;
    while (!value.empty()) {
        const auto first = value.find_first_not_of(" \t\r\n");
        if (first == std::string_view::npos) break;
        value.remove_prefix(first);
        const auto end = value.find_first_of(" \t\r\n");
        result.push_back(value.substr(0, end));
        if (end == std::string_view::npos) break;
        value.remove_prefix(end);
    }
    return result;
}
struct Snapshot {
    std::uint64_t handle{};
    int province{};
    std::vector<int> path;
};
bool snapshot(std::uintptr_t base, std::uintptr_t army, Snapshot& result) {
    std::uintptr_t vtable{}, province{}, path{};
    int count{};
    if (!read(army, vtable) || vtable != base + kArmyVtable ||
        !read(army + 0x18, result.handle) || !read(army + 0x1f0, province) ||
        !province || !read(province + 0xa4, result.province) ||
        !read(army + 0x200, path) || !read(army + 0x20c, count) ||
        count < 0 || count > 8192 || (count && !path)) return false;
    result.path.resize(count);
    if (count) {
        SIZE_T received{};
        if (!ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(path),
            result.path.data(), count * sizeof(int), &received) ||
            received != count * sizeof(int)) return false;
    }
    return true;
}
struct StrategicRouteScope {
    int division_kind{};
    int linked_count{};
    unsigned char first_hop_flag{}, linked_first_hop_flag{}, route_transition_flag{};
    bool full_route_eligible() const {
        return division_kind == 0 && linked_count == 0 &&
            !first_hop_flag && !linked_first_hop_flag && !route_transition_flag;
    }
    bool operator==(const StrategicRouteScope&) const = default;
};

bool read_strategic_scope(std::uintptr_t army, StrategicRouteScope& scope) {
    // The stock route setter 0xc4d770 can create a lead-step flag from linked
    // units, and 0xc4dbc8 copies only the first province if either flag is set.
    return read(army + 8, scope.division_kind) &&
        read(army + 0x1b4, scope.linked_count) && scope.linked_count >= 0 &&
        read(army + 0x24c, scope.first_hop_flag) && scope.first_hop_flag <= 1 &&
        read(army + 0x24d, scope.linked_first_hop_flag) && scope.linked_first_hop_flag <= 1 &&
        read(army + 0x2ae, scope.route_transition_flag) && scope.route_transition_flag <= 1;
}

void append_snapshot(std::ostringstream& out, const Snapshot& state) {
    out << "\"handle\":\"0x" << std::hex << state.handle << std::dec
        << "\",\"province\":" << state.province << ",\"path\":[";
    for (std::size_t i = 0; i < state.path.size(); ++i) {
        if (i) out << ',';
        out << state.path[i];
    }
    out << ']';
}
// Semantic resolution uses the game's tag lookup, then its current owned-division array.
bool own_armies(std::uintptr_t base, std::string_view tag, std::vector<std::uintptr_t>& armies) {
    if (tag.size() != 3) return false;
    for (const auto c : tag) if (c < 'A' || c > 'Z') return false;
    struct NativeString { char text[16]; std::uint64_t size; std::uint64_t capacity; };
    NativeString name{};
    std::memcpy(name.text, tag.data(), tag.size());
    name.size = tag.size();
    name.capacity = 15;
    alignas(8) std::array<unsigned char, 16> native_tag{};
    using ParseTag = void* (__fastcall*)(void*, const NativeString*);
    using CountryOf = void* (__fastcall*)(const void*);
    reinterpret_cast<ParseTag>(base + 0x1168ae0)(native_tag.data(), &name);
    int index{};
    std::memcpy(&index, native_tag.data(), sizeof(index));
    std::uintptr_t state{}, country{}, table{}, vtable{}, army_data{};
    int played{}, country_count{}, country_index{}, count{}, capacity{};
    if (index <= 0 || !read(base + 0x33dd6b0, state) || !state ||
        !read(state + 0x520, played) || played != index ||
        !read(state + 0x310, table) || !read(state + 0x31c, country_count) ||
        index >= country_count || !read(table + index * sizeof(void*), country)) return false;
    const auto native_country = reinterpret_cast<std::uintptr_t>(
        reinterpret_cast<CountryOf>(base + 0xc07690)(native_tag.data()));
    if (!country || country != native_country || !read(country, vtable) || vtable != base + 0x2864730 ||
        !read(country + 8, country_index) || country_index != index ||
        !read(country + 0x290, army_data) || !read(country + 0x298, capacity) ||
        !read(country + 0x29c, count) || count < 0 || count > 200000 ||
        capacity < count || (count && !army_data)) return false;
    armies.resize(count);
    if (count) {
        SIZE_T received{};
        if (!ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(army_data), armies.data(),
            count * sizeof(void*), &received) || received != count * sizeof(void*)) return false;
    }
    return true;
}
}

std::string command_move(std::uintptr_t base, std::string_view payload) {
    const auto words = split(payload);
    if (words.empty()) return error("expected inspect, build or post");
    if (words[0] == "units" || words[0] == "inspect_unit" ||
        words[0] == "build_unit" || words[0] == "post_unit") {
        const bool list = words[0] == "units";
        const bool inspect_unit = words[0] == "inspect_unit";
        if (words.size() != (list ? 2u : inspect_unit ? 3u : 5u)) return error("invalid semantic move payload");
        std::vector<std::uintptr_t> armies;
        if (!own_armies(base, words[1], armies)) return error("tag is not the current played country or army table unavailable");
        std::uint64_t unit_id{};
        if (!list && (!number(words[2], unit_id, 10) || unit_id > UINT32_MAX)) return error("invalid unit id");
        std::ostringstream out;
        if (list) out << "{\"ok\":true,\"country\":\"" << words[1] << "\",\"units\":[";
        bool first = true;
        for (const auto army : armies) {
            Snapshot current;
            if (!snapshot(base, army, current)) return error("owned division failed snapshot validation");
            const auto id = static_cast<std::uint32_t>(current.handle >> 32);
            if (list) {
                if (!first) out << ',';
                first = false;
                out << "{\"unit_id\":" << id << ',';
                append_snapshot(out, current);
                out << '}';
            } else if (id == unit_id) {
                std::ostringstream raw;
                raw << (inspect_unit ? "inspect" : words[0] == "build_unit" ? "build" : "post")
                    << ' ' << std::hex << army;
                if (!inspect_unit) raw << ' ' << current.handle << std::dec << ' ' << words[3] << ' ' << words[4];
                return command_move(base, raw.str());
            }
        }
        if (list) { out << "]}"; return out.str(); }
        return error("unit is not owned by the current played country");
    }
    const bool inspect = words[0] == "inspect";
    const bool build = words[0] == "build";
    const bool post = words[0] == "post";
    if ((!inspect && !build && !post) || words.size() != (inspect ? 2u : 5u))
        return error("invalid move payload");
    std::uint64_t army_value{}, expected_handle{}, from{}, target{};
    if (!number(words[1], army_value, 16)) return error("invalid division pointer");
    const auto army = static_cast<std::uintptr_t>(army_value);
    Snapshot before;
    if (!snapshot(base, army, before)) return error("division snapshot unavailable or wrong RTTI");
    if (inspect) {
        std::ostringstream out;
        out << "{\"ok\":true,\"kind\":\"move_snapshot\",\"division\":\"0x" << std::hex << army
            << std::dec << "\",";
        append_snapshot(out, before);
        out << '}';
        return out.str();
    }
    if (!number(words[2], expected_handle, 16) || !number(words[3], from, 10) ||
        !number(words[4], target, 10) || from > 1000000 || !target || target > 1000000)
        return error("invalid handle or province");
    if (before.handle != expected_handle || before.province != static_cast<int>(from))
        return error("division handle or source province changed");
    // Handle kind 51 is the CArmy kind; the full pair must match the caller's snapshot.
    if (static_cast<std::uint32_t>(before.handle) != 51) return error("wrong division handle kind");
    if (!before.path.empty()) return error("division already has a movement path");
    if (before.province == static_cast<int>(target)) return error("target equals source");
    std::uintptr_t idler{}, idler_vtable{};
    if (!read(base + kIdlerRoot, idler) || !idler || !read(idler, idler_vtable) ||
        idler_vtable != base + kIdlerVtable) return error("in-game idler unavailable");
    auto queue = reinterpret_cast<GetQueue>(base + kGetQueue)(reinterpret_cast<void*>(idler));
    if (!queue) return error("command queue unavailable");
    auto command = reinterpret_cast<Allocate>(base + kNew)(0x88);
    if (!command) return error("game allocator returned null");
    // Exact MSVC constructor ABI and allocation size recovered from the game's UI caller.
    reinterpret_cast<MoveCtor>(base + kMoveCtor)(command, reinterpret_cast<void*>(army),
        static_cast<int>(target), 1, 2, 1, 0, 0, 0, 0);
    const auto address = reinterpret_cast<std::uintptr_t>(command);
    std::uintptr_t command_vtable{}, action_vtable{}, target_path{};
    std::uint64_t command_handle{};
    int token{}, capacity{}, count{}, first{};
    const bool verified = read(address, command_vtable) && command_vtable == base + kMoveVtable &&
        read(address + 0x28, action_vtable) && action_vtable == base + kMoveActionVtable &&
        read(address + 0x30, token) && token == 0x3648 &&
        read(address + 0x38, command_handle) && command_handle == before.handle &&
        read(address + 0x40, target_path) && target_path &&
        read(address + 0x48, capacity) && read(address + 0x4c, count) &&
        count == 1 && capacity >= count && read(target_path, first) && first == static_cast<int>(target);
    if (!verified) {
        reinterpret_cast<DeleteMove>(base + kMoveDelete)(command, 1);
        return error("constructed command failed field verification");
    }
    bool accepted = false;
    if (post) {
        // Post owns the object on both success and rejection. Never read it afterwards.
        accepted = reinterpret_cast<Post>(base + kPost)(queue, command, 0);
    } else {
        reinterpret_cast<DeleteMove>(base + kMoveDelete)(command, 1);
    }
    std::ostringstream out;
    out << "{\"ok\":" << ((!post || accepted) ? "true" : "false")
        << ",\"kind\":\"native_move\",\"constructed_verified\":true,\"posted\":"
        << (post ? "true" : "false") << ",\"queue_accepted\":" << (accepted ? "true" : "false")
        << ",\"division\":\"0x" << std::hex << army << "\",\"queue\":\"0x"
        << reinterpret_cast<std::uintptr_t>(queue) << std::dec << "\",\"target\":" << target
        << ",\"before\":{";
    append_snapshot(out, before);
    out << "}}";
    return out.str();
}
}
// Guarded army orders use the same native constructors and queue as the game UI.
// All expected fields are checked on the main thread before allocation/posting.
namespace iron {
std::string command_army(std::uintptr_t base, std::string_view payload, bool allow_transport,
                         bool allow_strategic, bool guard_transport) {
    const auto words = split(payload);
    const bool stop = !words.empty() && (words[0] == "build_stop" || words[0] == "post_stop");
    const bool transport = !words.empty() && (words[0] == "build_transport" || words[0] == "post_transport");
    if (transport && !allow_transport) return error("division transport is not enabled for this game build");
    const bool strategic = !words.empty() && (words[0] == "build_strategic" || words[0] == "post_strategic");
    const bool inspect_strategic = !words.empty() && words[0] == "inspect_strategic";
    if ((strategic || inspect_strategic) && !allow_strategic)
        return error("strategic redeployment is not enabled for this game build");
    const bool replace = !words.empty() &&
        (words[0] == "build_replace" || words[0] == "post_replace" || transport || strategic);
    const bool post = !words.empty() && words[0].starts_with("post_");
    const bool bad_stop = stop && (words.size() < 6 || (words.size() - 3) % 3 || words.size() > 195);
    if ((!stop && !replace && !inspect_strategic) || bad_stop ||
        (replace && words.size() != 7) || (inspect_strategic && words.size() != 4))
        return error("expected build/post_stop DATE TAG ID SOURCE PATH ...; build/post_replace, transport or strategic DATE TAG ID SOURCE PATH TARGET; inspect_strategic DATE TAG ID");
    std::uint64_t date{};
    if (!number(words[1], date, 10) || date > INT32_MAX) return error("invalid expected date");
    std::uintptr_t state{}, idler{}, idler_vtable{};
    int actual_date{}; unsigned char paused{};
    if (!read(base + 0x33dd6b0, state) || !state || !read(state + 0x468, actual_date) ||
        !read(base + 0x33ddb08, idler) || !idler || !read(idler, idler_vtable) || idler_vtable != base + kIdlerVtable ||
        !read(idler + 0x6c1, paused) || paused != 1 || actual_date != static_cast<int>(date))
        return error("expected paused date changed or unavailable");
    std::vector<std::uintptr_t> owned, selected;
    std::vector<Snapshot> before;
    if (!own_armies(base, words[2], owned)) return error("tag is not the current played country or army table unavailable");
    const auto read_strategic = reinterpret_cast<unsigned char (__fastcall*)(void*)>(base + kReadStrategicMode);
    const std::size_t requested = replace || inspect_strategic ? 1 : (words.size() - 3) / 3;
    for (std::size_t i = 0; i < requested; ++i) {
        std::uint64_t id{}, source{};
        if (!number(words[3 + i*3], id, 10) || !id || id > UINT32_MAX ||
            (!inspect_strategic &&
             (!number(words[4 + i*3], source, 10) || !source || source > 1000000)))
            return error("invalid unit or source");
        std::vector<int> expected;
        auto path = inspect_strategic ? std::string_view("-") : words[5 + i*3];
        if (path != "-") {
            while (!path.empty()) {
                const auto comma = path.find(','); std::uint64_t province{};
                if (!number(path.substr(0, comma), province, 10) || !province || province > 1000000 || expected.size() >= 8192)
                    return error("invalid expected path");
                expected.push_back(static_cast<int>(province));
                if (comma == path.npos) break;
                path.remove_prefix(comma + 1); if (path.empty()) return error("invalid expected path");
            }
        }
        bool found = false;
        for (auto army : owned) {
            Snapshot current;
            if (!snapshot(base, army, current)) return error("owned division snapshot unavailable");
            if (static_cast<std::uint32_t>(current.handle >> 32) != id) continue;
            // The low 32 bits select the engine handle registry and are not a
            // fixed CArmy kind: newly trained armies use the dynamic registry.
            using ResolveHandle = void* (__fastcall*)(const std::uint64_t*);
            const auto resolved = reinterpret_cast<std::uintptr_t>(reinterpret_cast<ResolveHandle>(base + 0x2284870)(&current.handle));
            if (resolved != army + 0x10) return error("complete division handle no longer resolves to owned army");
            if (inspect_strategic) {
                const unsigned char mode = read_strategic(reinterpret_cast<void*>(army));
                StrategicRouteScope scope;
                if (mode > 1 || !read_strategic_scope(army, scope))
                    return error("native strategic mode or route scope invalid");
                std::ostringstream out;
                out << "{\"ok\":true,\"kind\":\"native_army_strategic_state\",\"country\":\"" << words[2]
                    << "\",\"unit_id\":" << id << ",\"date_raw\":" << actual_date
                    << ",\"strategic_redeployment\":" << (mode ? "true" : "false")
                    << ",\"full_route_eligible\":" << (scope.full_route_eligible() ? "true" : "false")
                    << ",\"linked_count\":" << scope.linked_count
                    << ",\"first_hop_limited\":"
                    << ((scope.first_hop_flag || scope.linked_first_hop_flag) ? "true" : "false") << ',';
                append_snapshot(out, current);
                out << '}';
                return out.str();
            }
            if (current.province != static_cast<int>(source) || current.path != expected)
                return error("division source or expected path changed");
            for (auto existing : selected) if (existing == army) return error("duplicate unit");
            selected.push_back(army); before.push_back(current); found = true; break;
        }
        if (!found) return error("unit is not owned by the current played country");
    }
    std::uint64_t target{};
    if (replace && (!number(words[6], target, 10) || !target || target > 1000000 || target == static_cast<std::uint64_t>(before[0].province)))
        return error("invalid replacement target");
    auto queue = reinterpret_cast<GetQueue>(base + kGetQueue)(reinterpret_cast<void*>(idler));
    if (!queue) return error("command queue unavailable");
    if (transport && !before[0].path.empty()) return error("stop existing orders before transport");
    unsigned char strategic_mode_before{};
    StrategicRouteScope strategic_scope_before;
    if (strategic) {
        strategic_mode_before = read_strategic(reinterpret_cast<void*>(selected[0]));
        if (strategic_mode_before > 1 || !read_strategic_scope(selected[0], strategic_scope_before))
            return error("native strategic mode or route scope invalid");
        if (!strategic_scope_before.full_route_eligible())
            return error("stock strategic full route requires an ordinary land division without transport or linked assignments");
    }
    const std::size_t command_size = stop ? 0x48 : transport ? 0x58 : strategic ? 0x50 : 0x88;
    auto command = reinterpret_cast<Allocate>(base + kNew)(command_size);
    if (!command) return error("game allocator returned null");
    std::uintptr_t destructor{};
    bool verified{};
    const auto address = reinterpret_cast<std::uintptr_t>(command);
    if (stop) {
        // CPdxArray<CArmy*> layout is read by the vanilla multi-unit ctor.
        struct ArmyArray { std::uintptr_t* data; int capacity; int count; void* allocator; };
        ArmyArray armies{selected.data(), static_cast<int>(selected.size()), static_cast<int>(selected.size()), nullptr};
        using CancelCtor = void* (__fastcall*)(void*, const ArmyArray*);
        reinterpret_cast<CancelCtor>(base + 0x13f6030)(command, &armies);
        std::uintptr_t vtable{}, handles{}; int capacity{}, count{}; unsigned char flag{};
        verified = read(address, vtable) && vtable == base + 0x2a2d020 &&
            read(address + 0x28, handles) && handles && read(address + 0x30, capacity) &&
            read(address + 0x34, count) && count == static_cast<int>(selected.size()) && capacity >= count &&
            read(address + 0x40, flag) && flag == 0;
        for (std::size_t i=0; verified && i<before.size(); ++i) {
            std::uint64_t handle{}; verified = read(handles + i*8, handle) && handle == before[i].handle;
        }
        destructor = 0xf012e0;
    } else if (transport) {
        using TransportCtor = void* (__fastcall*)(void*, void*, int, int, unsigned char, unsigned char);
        reinterpret_cast<TransportCtor>(base + 0x13f8300)(command, reinterpret_cast<void*>(selected[0]), before[0].province, static_cast<int>(target), 0, 0);
        std::uintptr_t vt{}, action{}; std::uint64_t handle{}; int token{}, source{}, destination{}; unsigned char flag{};
        verified = read(address, vt) && vt == base + 0x2a2de60 && read(address + 0x28, action) && action == base + 0x2a1fb98 &&
            read(address + 0x30, token) && token == 0x3649 && read(address + 0x38, handle) && handle == before[0].handle &&
            read(address + 0x40, destination) && destination == target && read(address + 0x44, source) && source == before[0].province &&
            read(address + 0x48, flag) && flag == 0;
        destructor = 0x13f8780;
    } else if (strategic) {
        // Stock map's non-queued strategic click replaces the path, at priority 2.
        using StrategicCtor = void* (__fastcall*)(void*, void*, int, unsigned char, int);
        reinterpret_cast<StrategicCtor>(base + kStrategicCtor)(
            command, reinterpret_cast<void*>(selected[0]), static_cast<int>(target), 1, 2);
        std::uintptr_t vtable{}, action{};
        std::uint64_t handle{};
        int token{}, destination{}, priority{};
        unsigned char replace_path{};
        verified = read(address, vtable) && vtable == base + kStrategicCommandVtable &&
            read(address + 0x28, action) && action == base + kStrategicActionVtable &&
            read(address + 0x30, token) && token == 0x364a &&
            read(address + 0x38, handle) && handle == before[0].handle &&
            read(address + 0x40, destination) && destination == static_cast<int>(target) &&
            read(address + 0x44, replace_path) && replace_path == 1 &&
            read(address + 0x48, priority) && priority == 2;
        destructor = kStrategicDelete;
    } else {
        reinterpret_cast<MoveCtor>(base + kMoveCtor)(command, reinterpret_cast<void*>(selected[0]), static_cast<int>(target), 1, 2, 1, 0, 0, 0, 0);
        std::uintptr_t vt{}, action{}, path{}; std::uint64_t handle{}; int count{}, first{}, token{};
        verified = read(address, vt) && vt == base + kMoveVtable && read(address + 0x28, action) && action == base + kMoveActionVtable &&
            read(address + 0x30, token) && token == 0x3648 && read(address + 0x38, handle) && handle == before[0].handle &&
            read(address + 0x40, path) && path && read(address + 0x4c, count) && count == 1 && read(path, first) && first == target;
        destructor = kMoveDelete;
    }
    if (!verified) { reinterpret_cast<DeleteMove>(base + destructor)(command, 1); return error("constructed army command failed field verification"); }
    bool can_execute = true;
    if (strategic) {
        // This is the exact normal strategic route probe, not the ordinary Move Can slot.
        using StrategicCan = bool (__fastcall*)(void*, void*);
        can_execute = reinterpret_cast<StrategicCan>(base + kStrategicCan)(command, nullptr);
        Snapshot current;
        StrategicRouteScope scope;
        if (!snapshot(base, selected[0], current) || !read_strategic_scope(selected[0], scope) ||
            current.handle != before[0].handle || current.province != before[0].province ||
            current.path != before[0].path || scope != strategic_scope_before ||
            read_strategic(reinterpret_cast<void*>(selected[0])) != strategic_mode_before) {
            reinterpret_cast<DeleteMove>(base + destructor)(command, 1);
            return error("strategic path probe changed the owned division snapshot");
        }
    }
    if (transport && guard_transport) {
        // The normal command Can thunk calls the embedded Transport action guard.
        using TransportCan = bool (__fastcall*)(void*, void*);
        can_execute = reinterpret_cast<TransportCan>(base + 0x14022d0)(command, nullptr);
        Snapshot current;
        if (!snapshot(base, selected[0], current) || current.handle != before[0].handle ||
            current.province != before[0].province || current.path != before[0].path) {
            reinterpret_cast<DeleteMove>(base + destructor)(command, 1);
            return error("transport eligibility probe changed the owned division snapshot");
        }
    }
    const bool posted = post && can_execute;
    const bool accepted = posted && reinterpret_cast<Post>(base + kPost)(queue, command, 0);
    if (!posted) reinterpret_cast<DeleteMove>(base + destructor)(command, 1);
    std::ostringstream out;
    out << "{\"ok\":" << ((can_execute && (!post || accepted)) ? "true" : "false")
        << ",\"kind\":\"native_army_" << (stop ? "stop" : transport ? "transport" : strategic ? "strategic" : "replace")
        << "\",\"constructed_verified\":true";
    if (strategic)
        out << ",\"can_execute\":" << (can_execute ? "true" : "false")
            << ",\"full_route_preflight_verified\":" << (can_execute ? "true" : "false")
            << ",\"probe_snapshot_unchanged\":true,\"target\":" << target;
    if (transport && guard_transport)
        out << ",\"can_execute\":" << (can_execute ? "true" : "false")
            << ",\"probe_snapshot_unchanged\":true,\"target\":" << target;
    out << ",\"posted\":" << (posted ? "true" : "false") << ",\"queue_accepted\":" << (accepted ? "true" : "false")
        << ",\"effect_verified\":false,\"date_raw\":" << actual_date << ",\"before\":[";
    for (std::size_t i=0; i<before.size(); ++i) { if (i) out << ','; out << '{'; append_snapshot(out, before[i]); out << '}'; }
    out << "]}"; return out.str();
}
}
