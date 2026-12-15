#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <algorithm>
#include <array>
#include <cstring>
#include <mutex>
#include <set>
#include <string>
#include <string_view>
#include <vector>
#include "bridge_api.h"
#include "game_build.hpp"
#include "sidecar_pins.hpp"
#include "command_decision_v4.hpp"

#ifndef IRON_DECISIONS_VERSION
#define IRON_DECISIONS_VERSION 4
#endif
#if IRON_DECISIONS_VERSION == 4
#define IRON_DECISIONS_OPERATION "native_decisions_v4"
#define IRON_DECISIONS_READY "false"
#define IRON_DECISIONS_AVAILABILITY "experimental"
#define IRON_DECISIONS_LIVE_METADATA ""
#elif IRON_DECISIONS_VERSION == 5
// Metadata-only promotion of the root-accepted v4 reader/command core.
#define IRON_DECISIONS_OPERATION "native_decisions_v5"
#define IRON_DECISIONS_READY "true"
#define IRON_DECISIONS_AVAILABILITY "ready"
#define IRON_DECISIONS_LIVE_METADATA "\"live_validated\":true,\"normal_command_queue\":true,\"ordinary_decision_select\":true,"
#else
#error IRON_DECISIONS_VERSION must be 4 or 5
#endif

namespace {
using Address = std::uintptr_t;
Address image{};

template<class T> bool read(Address address, T& value) {
    SIZE_T received{};
    return address && ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(address),
                                        &value, sizeof(value), &received) && received == sizeof(value);
}

bool pointer_is(Address address, Address expected) {
    Address actual{};
    return read(address, actual) && actual == expected;
}

bool native_string(Address address, std::string& value) {
    struct Layout { char inline_data[16]; std::uint64_t size, capacity; } text{};
    if (!read(address, text) || !text.size || text.size > 127 ||
        text.capacity < text.size || text.capacity > 65536) return false;
    value.assign(static_cast<std::size_t>(text.size), '\0');
    if (text.capacity <= 15) {
        std::memcpy(value.data(), text.inline_data, value.size());
    } else {
        Address data{};
        std::memcpy(&data, text.inline_data, sizeof(data));
        SIZE_T received{};
        if (!data || !ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(data),
                                        value.data(), value.size(), &received) || received != value.size()) return false;
    }
    return std::all_of(value.begin(), value.end(), [](char c) {
        return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
               (c >= '0' && c <= '9') || c == '_' || c == '.';
    });
}

bool parse_tag(std::string_view tag, int& country) {
    struct NativeString { char text[16]{}; std::uint64_t size{}, capacity{15}; } native{};
    if (tag.size() != 3 || !std::all_of(tag.begin(), tag.end(), [](char c) { return c >= 'A' && c <= 'Z'; })) return false;
    std::memcpy(native.text, tag.data(), tag.size());
    native.size = tag.size();
    std::array<unsigned char, 16> parsed{};
    using Parse = void*(__fastcall*)(void*, const NativeString*);
    reinterpret_cast<Parse>(image + 0x1168ae0)(parsed.data(), &native);
    std::memcpy(&country, parsed.data(), sizeof(country));
    return country > 0;
}

struct Context {
    Address state{}, idler{}, country{}, manager{}, status{}, database{}, decision_data{};
    int country_index{}, played_index{}, date_raw{}, country_count{}, database_count{};
    int database_capacity{}, taken_count{}, taken_capacity{}, timed_count{}, timed_capacity{};
    std::int64_t political_power_raw{};
    unsigned char paused{};
    std::vector<Address> taken, timed, normal_candidates;
    int normal_capacity{}, normal_count{};
};

struct GateEntry { int country_index{}, date_raw{}, native_id{}; Address decision{}; };
std::vector<GateEntry> posted_decisions;
std::mutex gate_mutex;

bool read_pointer_vector(Address object, int data_offset, int capacity_offset, int count_offset,
                         std::vector<Address>& values, int& capacity, int& count) {
    Address data{};
    if (!read(object + data_offset, data) || !read(object + capacity_offset, capacity) ||
        !read(object + count_offset, count) || capacity < count || count < 0 ||
        capacity > 100000 || (count && !data)) return false;
    values.resize(static_cast<std::size_t>(count));
    SIZE_T received{};
    return !count || ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(data),
        values.data(), values.size() * sizeof(Address), &received) &&
        received == values.size() * sizeof(Address);
}

bool read_context(std::string_view tag, int expected_country, Context& c) {
    Address country_table{}, country_owner{}, status_owner{};
    int parsed_index{};
    if (!parse_tag(tag, parsed_index) || (expected_country && parsed_index != expected_country) ||
        !read(image + 0x33dd6b0, c.state) || !c.state ||
        !read(c.state + 0x310, country_table) || !country_table ||
        !read(c.state + 0x31c, c.country_count) || c.country_count <= parsed_index ||
        c.country_count > 10000 ||
        !read(country_table + static_cast<Address>(parsed_index) * sizeof(Address), c.country) ||
        !c.country || !pointer_is(c.country, image + 0x2864730) ||
        !read(c.country + 8, c.country_index) || c.country_index != parsed_index ||
        !read(c.state + 0x520, c.played_index) || c.played_index != c.country_index ||
        !read(c.state + 0x468, c.date_raw) ||
        !read(image + 0x33ddb10, c.idler) || !c.idler ||
        !pointer_is(c.idler, image + 0x29e58d8) ||
        !read(c.idler + 0x6c1, c.paused) || c.paused != 1 ||
        !read(c.country + 0xf90, c.manager) || !c.manager ||
        !read(c.manager + 0xc8, country_owner) || country_owner != c.country ||
        !read(c.manager + 0xe0, c.political_power_raw) ||
        !read(c.country + 0xfa0, c.status) || !c.status ||
        !pointer_is(c.status, image + 0x2868760) ||
        !read(c.status + 8, status_owner) || status_owner != c.country ||
        !read(image + 0x33dd2c0, c.database) || !c.database ||
        !pointer_is(c.database, image + 0x28687e0) ||
        !read(c.database + 0x28, c.decision_data) || !c.decision_data ||
        !read(c.database + 0x30, c.database_capacity) ||
        !read(c.database + 0x34, c.database_count) || c.database_count <= 1 ||
        c.database_count > 100000 || c.database_capacity < c.database_count ||
        c.database_capacity > 100000) return false;
    c.country_index = parsed_index;
    return read_pointer_vector(c.status, 0x10, 0x18, 0x1c, c.normal_candidates, c.normal_capacity, c.normal_count) &&
        read_pointer_vector(c.status, 0x40, 0x48, 0x4c, c.taken,
                               c.taken_capacity, c.taken_count) &&
        read_pointer_vector(c.status, 0x58, 0x60, 0x64, c.timed,
                            c.timed_capacity, c.timed_count);
}

bool has(const std::vector<Address>& values, Address value) {
    return std::find(values.begin(), values.end(), value) != values.end();
}

bool valid_status_lists(const Context& c) {
    std::set<Address> unique;
    for (const auto decision : c.normal_candidates) {
        unsigned char target{}, mission{};
        if (!decision || !pointer_is(decision, image + 0x2868570) || !unique.insert(decision).second ||
            !read(decision + 0x20, target) || target || !read(decision + 0xb00, mission) || mission) return false;
    }
    unique.clear();
    for (const auto decision : c.taken) {
        if (!decision || !pointer_is(decision, image + 0x2868570) || !unique.insert(decision).second) return false;
    }
    unique.clear();
    for (const auto entry : c.timed) {
        Address decision{};
        if (!entry || !read(entry + 8, decision) || !decision ||
            !pointer_is(decision, image + 0x2868570) || !unique.insert(decision).second) return false;
    }
    return true;
}

bool read_decision_header(Address pointer, int index, int country_index,
                          iron::decision_v4::Item& item) {
    if (index <= 0 || !pointer || !pointer_is(pointer, image + 0x2868570) ||
        !native_string(pointer + 0x120, item.id) ||
        !read(pointer + 0x168, item.native_id) || item.native_id != index) return false;
    unsigned char mission{}, targeted{};
    if (!read(pointer + 0xb00, mission) || mission > 1 ||
        !read(pointer + 0x20, targeted) || targeted > 1) return false;
    item.index = index;
    item.pointer = pointer;
    item.mission = mission == 1;
    item.targeted = targeted == 1;
    using Visible = bool(__fastcall*)(void*, const int*);
    item.visible = reinterpret_cast<Visible>(image + 0x779560)(
        reinterpret_cast<void*>(pointer), &country_index);
    return true;
}

bool read_item(const Context& c, int index, iron::decision_v4::Item& item) {
    if (index <= 0 || index >= c.database_count) return false;
    Address pointer{};
    if (!read(c.decision_data + static_cast<Address>(index) * sizeof(Address), pointer) ||
        !read_decision_header(pointer, index, c.country_index, item)) return false;
    item.country_candidate = has(c.normal_candidates, pointer);
    item.taken = has(c.taken, pointer);
    for (const auto entry : c.timed) {
        Address decision{};
        if (!read(entry + 8, decision)) return false;
        if (decision == pointer) item.timed = true;
    }
    return true;
}

void sweep_posted(const Context& c) {
    std::lock_guard<std::mutex> lock(gate_mutex);
    for (auto it = posted_decisions.begin(); it != posted_decisions.end();) {
        bool resolved = it->country_index != c.country_index || it->date_raw != c.date_raw;
        if (!resolved) resolved = has(c.taken, it->decision);
        if (!resolved) {
            for (const auto entry : c.timed) {
                Address decision{};
                if (read(entry + 8, decision) && decision == it->decision) resolved = true;
            }
        }
        if (resolved) it = posted_decisions.erase(it);
        else ++it;
    }
}

bool native_read(void*, std::string_view tag, iron::decision_v4::Snapshot& out) {
    Context c{};
    if (!read_context(tag, 0, c) || !valid_status_lists(c)) return false;
    sweep_posted(c);
    out.tag.assign(tag);
    out.native_database = c.database;
    out.native_entries = c.decision_data;
    out.native_status = c.status;
    out.country_index = c.country_index;
    out.played_index = c.played_index;
    out.date_raw = c.date_raw;
    out.political_power_raw = c.political_power_raw;
    out.database_count = static_cast<std::size_t>(c.database_count);
    out.paused = c.paused == 1;
    out.decisions.clear();
    out.decisions.reserve(static_cast<std::size_t>(c.database_count - 1));
    std::set<std::string> identifiers;
    for (int index = 1; index < c.database_count; ++index) {
        iron::decision_v4::Item item{};
        if (!read_item(c, index, item) || !identifiers.insert(item.id).second) return false;
        out.decisions.push_back(std::move(item));
    }
    if (static_cast<std::size_t>(std::count_if(out.decisions.begin(), out.decisions.end(),
        [](const auto& item) { return item.country_candidate; })) != c.normal_candidates.size()) return false;
    return true;
}

bool same_item(const Context& c, const iron::decision_v4::Item& expected,
               iron::decision_v4::Item& current) {
    return read_item(c, expected.index, current) && current.pointer == expected.pointer &&
        current.native_id == expected.native_id && current.id == expected.id &&
        current.country_candidate == expected.country_candidate && current.targeted == expected.targeted && current.mission == expected.mission && current.visible == expected.visible &&
        current.taken == expected.taken && current.timed == expected.timed;
}

bool native_cost(Address decision, int country_index, std::int64_t& raw) {
    alignas(16) std::array<unsigned char, 0xb0> scope{};
    using ScopeCtor = void(__fastcall*)(void*, int);
    using ScopeCountry = void(__fastcall*)(void*, const int*, unsigned char);
    using Evaluate = void*(__fastcall*)(void*, std::int64_t*, void*, void*, unsigned char);
    using ScopeDestroy = void(__fastcall*)(void*);
    reinterpret_cast<ScopeCtor>(image + 0x57bee0)(scope.data(), 0);
    const bool scope_valid = pointer_is(reinterpret_cast<Address>(scope.data()), image + 0x2852168);
    if (scope_valid) reinterpret_cast<ScopeCountry>(image + 0x581970)(scope.data(), &country_index, 1);
    int target_country{};
    const bool country_valid = scope_valid && read(reinterpret_cast<Address>(scope.data()) + 8, target_country) &&
        target_country == country_index;
    std::int64_t value{};
    void* returned{};
    if (country_valid) {
        returned = reinterpret_cast<Evaluate>(image + 0x58c100)(
            reinterpret_cast<void*>(decision + 0x510), &value, scope.data(), nullptr, 0);
    }
    reinterpret_cast<ScopeDestroy>(image + 0x57c5f0)(scope.data());
    if (!country_valid || returned != &value) return false;
    raw = value;
    return true;
}

bool native_command(void*, const iron::decision_v4::Snapshot& snapshot,
                    const iron::decision_v4::Item& item, bool post, const std::int64_t* expected_cost_raw,
                    iron::decision_v4::NativeResult& result) {
    if (!item.country_candidate || item.targeted || item.mission) return false;
    Context fresh{};
    if (post && (!read_context(snapshot.tag, snapshot.country_index, fresh) || !valid_status_lists(fresh) ||
        fresh.date_raw != snapshot.date_raw || fresh.played_index != snapshot.played_index ||
        fresh.political_power_raw != snapshot.political_power_raw ||
        fresh.database_count != static_cast<int>(snapshot.database_count) ||
        fresh.database != snapshot.native_database || fresh.decision_data != snapshot.native_entries ||
        fresh.status != snapshot.native_status)) return false;
    iron::decision_v4::Item current{};
    if (post) {
        if (!same_item(fresh, item, current) || current.taken != item.taken ||
            current.timed != item.timed || current.taken || current.timed) return false;
    } else if (!read_decision_header(item.pointer, item.index, snapshot.country_index, current) ||
               current.id != item.id || current.native_id != item.native_id ||
               current.mission != item.mission || current.visible != item.visible) {
        return false;
    }

    using Allocate = void*(__fastcall*)(std::size_t);
    using Ctor = void*(__fastcall*)(void*, const int*, void*);
    using Destroy = void*(__fastcall*)(void*, unsigned int);
    using CanExecute = bool(__fastcall*)(void*, void*);
    using Queue = void*(__fastcall*)(void*);
    using Post = bool(__fastcall*)(void*, void*, unsigned char);
    const auto command = reinterpret_cast<Allocate>(image + 0x25a01dc)(0x38);
    if (!command) return false;
    reinterpret_cast<Ctor>(image + 0x11d07b0)(command, &snapshot.country_index,
                                               reinterpret_cast<void*>(item.pointer));
    const Address address = reinterpret_cast<Address>(command);
    Address vtable{}, decision_pointer{};
    int country_index{};
    result.constructed_verified = read(address, vtable) && vtable == image + 0x2a12d48 &&
        read(address + 0x28, country_index) && country_index == snapshot.country_index &&
        read(address + 0x30, decision_pointer) && decision_pointer == item.pointer;
    if (!result.constructed_verified) {
        reinterpret_cast<Destroy>(image + 0xe220f0)(command, 1);
        return false;
    }
    result.cost_known = native_cost(item.pointer, snapshot.country_index, result.cost_raw);

    if (expected_cost_raw && (!result.cost_known || result.cost_raw != *expected_cost_raw)) {
        reinterpret_cast<Destroy>(image + 0xe220f0)(command, 1);
        result.cost_changed = true;
        return true;
    }
    result.can_execute = reinterpret_cast<CanExecute>(image + 0x11f1dc0)(command, nullptr);
    if (!post || !result.can_execute) {
        reinterpret_cast<Destroy>(image + 0xe220f0)(command, 1);
        return true;
    }
    {
        std::lock_guard<std::mutex> lock(gate_mutex);
        const auto duplicate = std::find_if(posted_decisions.begin(), posted_decisions.end(),
            [&](const GateEntry& entry) {
                return entry.country_index == snapshot.country_index &&
                    entry.date_raw == snapshot.date_raw && entry.native_id == item.native_id &&
                    entry.decision == item.pointer;
            });
        if (duplicate != posted_decisions.end()) {
            reinterpret_cast<Destroy>(image + 0xe220f0)(command, 1);
            result.duplicate_blocked = true;
            return true;
        }
    }
    const auto queue = reinterpret_cast<Queue>(image + 0xb8e400)(reinterpret_cast<void*>(fresh.idler));
    if (!queue) {
        reinterpret_cast<Destroy>(image + 0xe220f0)(command, 1);
        return false;
    }
    result.posted = true;
    result.queue_accepted = reinterpret_cast<Post>(image + 0x22c4250)(queue, command, 0);
    if (result.queue_accepted) {
        std::lock_guard<std::mutex> lock(gate_mutex);
        posted_decisions.push_back({snapshot.country_index, snapshot.date_raw, item.native_id, item.pointer});
    }
    return true;
}

std::string native_status() {
    return "{\"ok\":true,\"operation\":\"" IRON_DECISIONS_OPERATION "\","
        "\"status\":\"normal_decisions\",\"ready\":" IRON_DECISIONS_READY ",\"abi_ready\":true,"
        IRON_DECISIONS_LIVE_METADATA
        "\"normal_decisions\":{\"availability\":\"" IRON_DECISIONS_AVAILABILITY "\",\"ready\":" IRON_DECISIONS_READY ","
        "\"missions\":false,\"fee_known\":true,"
        "\"fee_source\":\"CDecision+0x510 via normal CEventScope expression evaluator\"},"
        "\"decisionCoverage\":{\"native_database_indexed\":true,"
        "\"current_country_visible\":true,\"CanExecute_required\":true,"
        "\"target_type\":\"native_CScriptTargets_flag\",\"target_flag_offset\":32,\"expected_cost_raw_required\":true},"
        "\"queueCompleteness\":{\"native_country_candidate_pool\":true,\"country_candidate_source\":\"CCountry+fa0 normal vector +10/+18/+1c\",\"native_database_complete\":true,\"normal_nonmission_database_complete\":true,\"ordinary_decision_selection\":true,\"list_scope\":\"visible_executable_untaken_untimed_normal_nonmission\",\"missions_included\":false,"
        "\"unverified_target_types_executable\":false},"
        "\"effect_readback_required\":true}";
}

const char* __cdecl callback(Address base, const char* payload) {
    static thread_local std::string result;
    if (base != image) result = "{\"ok\":false,\"error\":\"image mismatch\"}";
    else if (payload && std::string_view(payload) == "status") result = native_status();
    else {
        iron::decision_v4::Api api{nullptr, native_read, native_command};
        result = iron::decision_v4::command(api, payload ? payload : "");
    }
    return result.c_str();
}

DWORD WINAPI initialize(void*) {
    image = reinterpret_cast<Address>(GetModuleHandleW(nullptr));
    const auto bridge = GetModuleHandleW(L"iron_bridge.dll");
    const auto add = bridge ? reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(bridge, "IronRegisterOperation")) : nullptr;
    if (!add) return 11;
    wchar_t path[32768]{};
    if (!GetModuleFileNameW(nullptr, path, 32768)) return 12;
    const auto* build = iron::game_build::identify(iron::sidecar::hash_file(path));
#if IRON_DECISIONS_VERSION == 5
    if (build != &iron::game_build::v1_19_4_2 && build != &iron::game_build::v1_19_5_0) return 12;
#else
    if (build != &iron::game_build::v1_19_4_2) return 12;
#endif
    const auto pin = [](Address rva, std::string_view bytes) { return iron::sidecar::pin(image, rva, bytes); };
    if (!pin(0x77d413, "807b20007409498d8ed0000000eb2f")) return 13;
    if (!pin(0x1168ae0, "40534883ec50488bd9488d4c2430e8dd6efbfe90488d4c24") ||
        !pin(0x11d07b0, "488d0591258401c64108004533c9c7410cffffffff4c8949") ||
        !pin(0x11f1dc0, "48895c2410574881ec00010000488bda488bf94883793000") ||
        !pin(0x11e4b80, "48895c2408488974241848897c242055488d6c24a94881ec") ||
        !pin(0xe220f0, "40534883ec20488d05a3d39701488bd9488901f6c201740a") ||
        !pin(0x779560, "48895c2408574881ece0000000488bfa488bd9488d511833") ||
        !pin(0x7799e0, "48895c240848896c24104889742418574881ec9001000045") ||
        !pin(0x77a020, "0fb681000b0000c3") ||
        !pin(0x57bee0, "33d2488d057f622d02488901895108c7410c01000000c741") ||
        !pin(0x581970, "48895c2408574883ec20488bfa488bd94584c07415e82617") ||
        !pin(0x57c5f0, "40534883ec20488d056b5b2d02488bd9488901488b493048") ||
        !pin(0x58c100, "48895c24104c894c24205556574154415541564157488dac") ||
        !pin(0x25a01dc, "40534883ec20488bd9eb0f488bcbe89dea040085c0741348") ||
        !pin(0xb8e400, "488b8930050000488b0148ffa088000000") ||
        !pin(0x22c4250, "48895c2408555657488dac2470ffffff4881ec9001000048")) return 13;
    Address can_execute{}, execute{};
    if (!pointer_is(image + 0x2a12d48, image + 0xe220f0) ||
        !read(image + 0x2a12d48 + 0x48, can_execute) || can_execute != image + 0x11f1dc0 ||
        !read(image + 0x2a12d48 + 0x50, execute) || execute != image + 0x11e4b80) return 14;
    return add(IRON_DECISIONS_OPERATION, callback);
}
}

BOOL WINAPI DllMain(HINSTANCE module, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(module);
        const auto thread = CreateThread(nullptr, 0, initialize, nullptr, 0, nullptr);
        if (!thread) return FALSE;
        CloseHandle(thread);
    }
    return TRUE;
}
