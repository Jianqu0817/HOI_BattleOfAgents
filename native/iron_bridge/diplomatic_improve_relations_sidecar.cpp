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
#include "military_access_revoke.hpp"
#include "sidecar_pins.hpp"

namespace {
using Address = std::uintptr_t;
using Points = std::int64_t;
using iron::military_access_revoke::PairSnapshot;
using iron::military_access_revoke::Relation;
constexpr char operation[] = "native_diplomatic_improve_relations_v1";
constexpr Address improvement_vtable = 0x29dcf08;
constexpr Address action_vtable = 0x2a08940;
constexpr int action_token = 0x2cd7;
Address image{};

struct Attempt {
    int actor{}, recipient{}, date{};
    bool begin{};
    Address outgoing{};
    bool operator==(const Attempt&) const = default;
};
std::vector<Attempt> attempted;

template<class T> bool read(Address address, T& value) {
    SIZE_T received{};
    return address && ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(address),
        &value, sizeof(T), &received) && received == sizeof(T);
}

template<class Fn> Fn stock(Address rva) { return reinterpret_cast<Fn>(image + rva); }

bool typed(Address object, Address vtable) {
    Address value{};
    return read(object, value) && value == image + vtable;
}

bool tag(std::string_view value) {
    return value.size() == 3 && value.find_first_not_of("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789") == value.npos;
}

bool handle(std::string_view value, Address& decoded) {
    if (!value.starts_with("0x")) return false;
    const auto end = value.data() + value.size();
    const auto parsed = std::from_chars(value.data() + 2, end, decoded, 16);
    return parsed.ec == std::errc{} && parsed.ptr == end;
}

struct NativeVector { Address data{}; int capacity{}, count{}; };

bool vector_at(Address address, NativeVector& value) {
    return read(address, value) && value.count >= 0 && value.count <= value.capacity
        && value.capacity <= 100000 && (!value.count || value.data);
}

struct Country {
    Address object{}, diplomacy{};
    int index{};
    bool operator==(const Country&) const = default;
};

bool country(Address world, std::string_view tag_name, Country& out) {
    struct NativeString { char text[16]{}; std::uint64_t size{3}, capacity{15}; } name;
    std::memcpy(name.text, tag_name.data(), tag_name.size());
    alignas(8) std::array<unsigned char, 16> key{};
    using Parse = void* (__fastcall*)(void*, const NativeString*);
    using Lookup = void* (__fastcall*)(const void*);
    if (stock<Parse>(0x1168ae0)(key.data(), &name) != key.data()) return false;
    std::memcpy(&out.index, key.data(), sizeof(out.index));
    NativeVector registry;
    int index{};
    Address entry{};
    out.object = reinterpret_cast<Address>(stock<Lookup>(0xc07690)(key.data()));
    return out.index > 0 && typed(out.object, 0x2864730) && read(out.object + 8, index) && index == out.index
        && vector_at(world + 0x310, registry) && out.index < registry.count
        && read(registry.data + static_cast<Address>(out.index) * 8, entry) && entry == out.object
        && read(out.object + 0xf88, out.diplomacy) && typed(out.diplomacy, 0x29de5e8);
}

bool collect(const Country& owner, PairSnapshot& pair) {
    NativeVector rows;
    if (!vector_at(owner.diplomacy + 0x20, rows)) return false;
    for (int i = 0; i < rows.count; ++i) {
        Address object{}, vtable{};
        int first{}, second{}, start{};
        if (!read(rows.data + static_cast<Address>(i) * 8, object) || !read(object, vtable)
            || vtable < image || vtable >= image + 0x3400000
            || !read(object + 0x10, first) || !read(object + 0x14, second)) return false;
        if (!((first == pair.actor && second == pair.recipient)
            || (first == pair.recipient && second == pair.actor))) continue;
        if (!read(object + 0x20, start)) return false;
        pair.rows.push_back({object, vtable - image, owner.index, first, second, start});
    }
    return true;
}

bool improvement(const Country& from, const Country& to, const PairSnapshot& pair, Relation& observed) {
    NativeVector peers;
    Address cell{}, slot{};
    if (!vector_at(from.diplomacy + 8, peers) || to.index >= peers.count
        || !read(peers.data + static_cast<Address>(to.index) * 8, cell) || !typed(cell, 0x29dd490)
        || !read(cell + 0x1f8, slot)) return false;
    for (const auto& row : pair.rows) {
        if (row.vtable_rva != improvement_vtable || row.owner != from.index
            || row.first != from.index || row.second != to.index) continue;
        if (observed.handle || row.handle != slot || row.start_date_raw <= 0) return false;
        observed = row;
    }
    return observed.handle == slot;
}

struct Current {
    Address idler{};
    Country actor, recipient;
    PairSnapshot pair;
    Relation outgoing, incoming;
    Points pp{};
    bool operator==(const Current&) const = default;
};

bool freeze(std::string_view actor_tag, std::string_view recipient_tag, int date, Current& out) {
    Address world{}, politics{}, owner{};
    unsigned char paused{};
    auto& pair = out.pair;
    if (!read(image + 0x33dd6b0, world) || !typed(world, 0x279f168)
        || !read(image + 0x33ddb10, out.idler) || !typed(out.idler, 0x29e58d8)
        || !read(out.idler + 0x6c1, paused) || paused != 1
        || !read(world + 0x468, pair.date_raw) || pair.date_raw != date
        || !read(world + 0x520, pair.played)
        || !country(world, actor_tag, out.actor) || !country(world, recipient_tag, out.recipient)
        || pair.played != out.actor.index || out.actor == out.recipient
        || !read(out.actor.object + 0xf90, politics) || !read(politics + 0xc8, owner) || owner != out.actor.object
        || !read(politics + 0xe0, out.pp)) return false;
    pair.actor = out.actor.index;
    pair.recipient = out.recipient.index;
    pair.paused = true;
    return collect(out.actor, pair) && collect(out.recipient, pair)
        && improvement(out.actor, out.recipient, pair, out.outgoing)
        && improvement(out.recipient, out.actor, pair, out.incoming);
}

struct ActionDate { Address first{}; int raw{}; unsigned int padding{}; Address second{}; };
struct Quote { Points immediate{}, daily{}; bool normal_ui{}, can{}; };
using Destroy = void (__fastcall*)(void*, unsigned);
using Allocator = void* (__fastcall*)(std::size_t);
using CommandCheck = bool (__fastcall*)(void*, void*);

void* prepare(const Current& current, bool begin, Quote& quote) {
    using ActionCtor = void* (__fastcall*)(void*, const void*, const void*, ActionDate*);
    using CommandCtor = void* (__fastcall*)(void*, void*);
    using Enabled = bool (__fastcall*)(void*);
    using StockGate = bool (__fastcall*)(void*, void*, void*);
    using Pending = bool (__fastcall*)(void*, void*);
    using Cost = Points* (__fastcall*)(void*, Points*, void*);
    using Maintenance = Points* (__fastcall*)(Points*, const void*, const void*, void*);
    const auto allocate = stock<Allocator>(0x25a01dc);
    const auto actor = reinterpret_cast<void*>(current.actor.object + 8);
    const auto recipient = reinterpret_cast<void*>(current.recipient.object + 8);
    const auto action = allocate(0x78);
    if (!action) return nullptr;
    const auto address = reinterpret_cast<Address>(action);
    const auto destroy = stock<Destroy>(0x31b760);
    ActionDate date{image + 0x27963d0, current.pair.date_raw, 0, image + 0x2796400};
    int token{}, first{}, second{}, date_raw{};
    unsigned char mode{}, is_free{};
    if (stock<ActionCtor>(0x1181610)(action, actor, recipient, &date) != action || !typed(address, action_vtable)
        || !read(address + 8, token) || token != action_token
        || !read(address + 0x14, first) || first != current.actor.index
        || !read(address + 0x1c, second) || second != current.recipient.index
        || !read(address + 0x30, date_raw) || date_raw != current.pair.date_raw
        || !read(address + 0x11, is_free) || is_free || !read(address + 0x72, mode) || mode != 1) {
        destroy(action, 1);
        return nullptr;
    }
    // The normal diplomacy menu clears this flag on its transient stop action.
    if (!begin) *reinterpret_cast<unsigned char*>(address + 0x72) = 0;
    if (stock<Cost>(0x11af8f0)(action, &quote.immediate, nullptr) != &quote.immediate || quote.immediate < 0) {
        destroy(action, 1);
        return nullptr;
    }
    // This is the stock daily rate while the relation runs, never an immediate charge.
    stock<Maintenance>(0xd84a80)(&quote.daily, actor, recipient, nullptr);
    if (quote.daily < 0) {
        destroy(action, 1);
        return nullptr;
    }
    quote.normal_ui = !stock<Enabled>(0x11b8460)(action)
        && stock<StockGate>(0x11bc660)(action, nullptr, nullptr)
        && stock<Enabled>(0x11c22b0)(action)
        && !stock<Pending>(0xd98570)(reinterpret_cast<void*>(current.actor.diplomacy), action);
    const auto command = allocate(0x30);
    if (!command) {
        destroy(action, 1);
        return nullptr;
    }
    Address attached{};
    if (stock<CommandCtor>(0x1180ee0)(command, action) != command
        || !typed(reinterpret_cast<Address>(command), 0x2a073c8)
        || !read(reinterpret_cast<Address>(command) + 0x28, attached) || attached != address) {
        stock<Destroy>(0x1183a40)(command, 1);
        return nullptr;
    }
    quote.can = stock<CommandCheck>(0x11c2420)(command, nullptr);
    return command;
}

std::string reject(const char* reason) {
    return std::string("{\"ok\":false,\"error\":\"") + reason + "\"}";
}

const char* boolean(bool value) { return value ? "true" : "false"; }

void emit_quote(std::ostream& out, const Quote& quote) {
    out << "{\"immediate_cost_raw\":" << quote.immediate << ",\"daily_cost_raw\":" << quote.daily
        << ",\"normal_ui_available\":" << boolean(quote.normal_ui)
        << ",\"can_execute\":" << boolean(quote.can) << '}';
}

void emit_snapshot(std::ostream& out, const Current& current) {
    const auto& pair = current.pair;
    out << "{\"date_raw\":" << pair.date_raw << ",\"paused\":true,\"played_index\":" << pair.played
        << ",\"actor_index\":" << pair.actor << ",\"recipient_index\":" << pair.recipient
        << ",\"bilateral_inventory_complete\":true,\"actor_pp_raw\":" << current.pp << ",\"relations\":[";
    bool first = true;
    for (const auto& row : pair.rows) {
        if (!first) out << ',';
        first = false;
        out << "{\"handle\":\"0x" << std::hex << row.handle << "\",\"vtable_rva\":\"0x" << row.vtable_rva << std::dec
            << "\",\"owner_index\":" << row.owner << ",\"first_index\":" << row.first
            << ",\"second_index\":" << row.second << ",\"start_date_raw\":" << row.start_date_raw << '}';
    }
    out << "]}";
}

std::string request(std::string_view wire) {
    if (wire == "status") {
        return "{\"ok\":true,\"operation\":\"native_diplomatic_improve_relations_v1\","
            "\"kind\":\"native_diplomatic_improve_relations_status\",\"ready\":true,\"experimental\":false,"
            "\"abi_ready\":true,\"normal_command_queue\":true,\"start_improve_relations\":true,\"stop_improve_relations\":true}";
    }
    std::istringstream in{std::string(wire)};
    std::string verb, actor, recipient, entity, extra;
    int date{}, guard_start{};
    Address guard_handle{};
    Points guard_pp{}, guard_cost{}, guard_daily{};
    if (!(in >> verb >> date >> actor >> recipient) || date <= 0 || !tag(actor) || !tag(recipient) || actor == recipient)
        return reject("requires distinct current countries and exact paused date");
    const bool query = verb == "read_relations";
    const bool post = verb == "post_start" || verb == "post_stop";
    const bool begin = verb == "post_start" || verb == "probe_start";
    if ((!query && !post && verb != "probe_start" && verb != "probe_stop") || (!query && (
        !(in >> entity >> guard_start >> guard_pp >> guard_cost >> guard_daily)
        || !handle(entity, guard_handle) || (begin ? (guard_handle || guard_start) : (!guard_handle || guard_start <= 0))
        || guard_cost < 0 || guard_daily < 0)) || (in >> extra))
        return reject("requires exact own relation and stock quote");
    Current current;
    if (!freeze(actor, recipient, date, current)) return reject("played actor or complete ordinary bilateral view unavailable");
    auto destroy = stock<Destroy>(0x1183a40);
    Quote quote;
    if (query) {
        const bool next_is_start = !current.outgoing.handle;
        const auto command = prepare(current, next_is_start, quote);
        if (!command) return reject("could not quote ordinary improvement command");
        destroy(command, 1);
        std::ostringstream out;
        out << "{\"ok\":true,\"kind\":\"native_diplomatic_improve_relations_read\",\"snapshot\":";
        emit_snapshot(out, current);
        out << ",\"action\":\"" << (next_is_start ? "start" : "stop") << "\",\"quote\":";
        emit_quote(out, quote);
        out << '}';
        return out.str();
    }
    if (current.outgoing.handle != guard_handle || current.outgoing.start_date_raw != guard_start || current.pp != guard_pp)
        return reject("own outgoing improvement or political power changed");
    const Attempt ident{current.actor.index, current.recipient.index, date, begin, guard_handle};
    if (std::find(attempted.begin(), attempted.end(), ident) != attempted.end())
        return reject("Post already attempted; reconcile without resend");
    const auto command = prepare(current, begin, quote);
    if (!command) return reject("could not build ordinary improvement command");
    if (quote.immediate != guard_cost || quote.daily != guard_daily) {
        destroy(command, 1);
        return reject("stock political-power quote changed");
    }
    bool submitted = false, accepted = false;
    if (post && quote.normal_ui && quote.can) {
        Current fresh;
        if (!freeze(actor, recipient, date, fresh) || fresh != current) {
            destroy(command, 1);
            return reject("bilateral inventory or stock political power changed before Post");
        }
        using Queue = void* (__fastcall*)(void*);
        using Post = bool (__fastcall*)(void*, void*, unsigned char);
        const auto queue = stock<Queue>(0xb8e400)(reinterpret_cast<void*>(current.idler));
        if (!queue) {
            destroy(command, 1);
            return reject("normal player command queue unavailable");
        }
        attempted.push_back(ident);
        submitted = true;
        accepted = stock<Post>(0x22c4250)(queue, command, 0);
    } else destroy(command, 1);
    std::ostringstream out;
    out << "{\"ok\":true,\"kind\":\"native_diplomatic_improve_relations_attempt\",\"action\":\""
        << (begin ? "start" : "stop") << "\",\"command_created\":true,\"post_attempted\":" << boolean(submitted)
        << ",\"queue_accepted\":" << boolean(accepted) << ",\"effect_verified\":false,\"quote\":";
    emit_quote(out, quote);
    out << ",\"before\":";
    emit_snapshot(out, current);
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
    if (!pin(image, 0x1380b95, "e8760ae0ff488bd8e9ad020000b978000000e830")
        || !pin(image, 0x1380e5d, "c643720048c7471000e1f505c644242800c64424")
        || !pin(image, 0x1181610, "48895c24104c894c242048894c2408574883ec60")
        || !pin(image, 0x11af8f0, "48895c2410488974241848897c24205541544155")
        || !pin(image, 0x11bc660, "48895c240848896c241048897424185741564157")
        || !pin(image, 0xd84a80, "48895c2410488974241848897c24205541544155")
        || !pin(image, 0xd85fd0, "4883b9f8010000000f95c0c3cccccccc4883b928")
        || !pin(image, 0x11c22b0, "40534881ec90010000488bd94883c1148b018b53")
        || !pin(image, 0x11b8460, "48895c2408574883ec30488bd9488b0d94562202")
        || !pin(image, 0xd98570, "48895c2408574883ec20837a2000488bf98b5a08")
        || !pin(image, 0x1180ee0, "48894c2408534883ec30488bd9c6410800c7410c")
        || !pin(image, 0x11c2420, "48895c2410488974241848897c242055488bec48")
        || !pin(image, 0xb8e400, "488b8930050000488b0148ffa088000000cccccc")
        || !pin(image, 0x22c4250, "48895c2408555657488dac2470ffffff4881ec90")
        || !pin(image, 0x1168ae0, "40534883ec50488bd9488d4c2430e8dd6efbfe90")
        || !pin(image, 0xc07690, "48895c2410574883ec30803d707fa80200488bd9")) return 13;
    return add(operation, callback);
}
}

BOOL WINAPI DllMain(HINSTANCE library, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(library);
        const auto worker = CreateThread(nullptr, 0, initialize, nullptr, 0, nullptr);
        if (!worker) return FALSE;
        CloseHandle(worker);
    }
    return TRUE;
}
