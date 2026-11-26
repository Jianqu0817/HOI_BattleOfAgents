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
using Raw = std::int64_t;
using iron::military_access_revoke::PairSnapshot;
using iron::military_access_revoke::Relation;
constexpr char operation[] = "native_diplomatic_guarantee_revoke_v1";
constexpr Address guarantee_relation = 0x29dd148;
constexpr Address guarantee_action = 0x2a07e28;
constexpr int guarantee_token = 0x28da;
Address image{};
std::vector<Relation> attempted;

template<class T> bool read(Address address, T& value) {
    SIZE_T received{};
    return address && ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(address),
        &value, sizeof(T), &received) && received == sizeof(T);
}

template<class Fn> Fn engine(Address rva) {
    return reinterpret_cast<Fn>(image + rva);
}

bool typed(Address object, Address vtable) {
    Address value{};
    return read(object, value) && value == image + vtable;
}

bool tag(std::string_view text) {
    return text.size() == 3 && text.find_first_not_of("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789") == text.npos;
}

bool parse_handle(std::string_view text, Address& value) {
    if (!text.starts_with("0x")) return false;
    const auto end = text.data() + text.size();
    const auto parsed = std::from_chars(text.data() + 2, end, value, 16);
    return parsed.ec == std::errc{} && parsed.ptr == end && value;
}

struct PtrVector {
    Address data{};
    int capacity{}, count{};
};

bool vector(Address address, PtrVector& value) {
    return read(address, value) && value.count >= 0 && value.count <= value.capacity
        && value.capacity <= 100000 && (!value.count || value.data);
}

struct Runtime {
    Address world{}, idler{}, actor{}, peer{}, actor_diplomacy{}, peer_diplomacy{}, pair_address{};
    PairSnapshot pair;
    Raw actor_pp{}, peer_pp{}, tension{};
    bool operator==(const Runtime&) const = default;
};

bool country(Address world, std::string_view tag, int& index, Address& pointer) {
    struct NativeString { char text[16]{}; std::uint64_t size{3}, capacity{15}; } name;
    std::memcpy(name.text, tag.data(), tag.size());
    alignas(8) std::array<unsigned char, 16> native_tag{};
    using Parse = void* (__fastcall*)(void*, const NativeString*);
    using Lookup = void* (__fastcall*)(const void*);
    if (engine<Parse>(0x1168ae0)(native_tag.data(), &name) != native_tag.data()) return false;
    std::memcpy(&index, native_tag.data(), sizeof(index));
    Address table{}, entry{};
    int count{}, own_index{};
    pointer = reinterpret_cast<Address>(engine<Lookup>(0xc07690)(native_tag.data()));
    return index > 0 && typed(pointer, 0x2864730) && read(pointer + 8, own_index) && own_index == index
        && read(world + 0x310, table) && table && read(world + 0x31c, count) && index < count
        && read(table + static_cast<Address>(index) * 8, entry) && entry == pointer;
}

bool collect(Address diplomacy, int owner, PairSnapshot& snapshot) {
    PtrVector relations;
    if (!vector(diplomacy + 0x20, relations)) return false;
    for (int i = 0; i < relations.count; ++i) {
        Address relation{}, type{};
        int first{}, second{}, start{};
        if (!read(relations.data + static_cast<Address>(i) * 8, relation)
            || !read(relation, type) || type < image || type >= image + 0x3400000
            || !read(relation + 0x10, first) || !read(relation + 0x14, second)) return false;
        if (!((first == snapshot.actor && second == snapshot.recipient)
            || (first == snapshot.recipient && second == snapshot.actor))) continue;
        if (!read(relation + 0x20, start)) return false;
        snapshot.rows.push_back({relation, type - image, owner, first, second, start});
    }
    return true;
}

bool political_power(Address country, Raw& amount) {
    Address politics{}, owner{};
    return read(country + 0xf90, politics) && politics && read(politics + 0xc8, owner)
        && owner == country && read(politics + 0xe0, amount);
}

bool freeze(std::string_view actor, std::string_view peer, Runtime& out) {
    unsigned char paused{};
    auto& pair = out.pair;
    if (!read(image + 0x33dd6b0, out.world) || !out.world
        || !read(image + 0x33ddb10, out.idler) || !typed(out.idler, 0x29e58d8)
        || !read(out.idler + 0x6c1, paused) || paused > 1
        || !read(out.world + 0x468, pair.date_raw) || !read(out.world + 0x520, pair.played)
        || !country(out.world, actor, pair.actor, out.actor) || !country(out.world, peer, pair.recipient, out.peer)
        || !read(out.actor + 0xf88, out.actor_diplomacy) || !typed(out.actor_diplomacy, 0x29de5e8)
        || !read(out.peer + 0xf88, out.peer_diplomacy) || !typed(out.peer_diplomacy, 0x29de5e8)
        || !collect(out.actor_diplomacy, pair.actor, pair) || !collect(out.peer_diplomacy, pair.recipient, pair)
        || !political_power(out.actor, out.actor_pp) || !political_power(out.peer, out.peer_pp)) return false;
    pair.paused = paused == 1;
    PtrVector peers;
    if (!vector(out.actor_diplomacy + 8, peers) || pair.recipient >= peers.count
        || !read(peers.data + static_cast<Address>(pair.recipient) * 8, out.pair_address)
        || !typed(out.pair_address, 0x29dd490)) return false;
    using WorldThreat = void* (__fastcall*)(void*);
    const auto threat = reinterpret_cast<Address>(engine<WorldThreat>(0x1dd880)(reinterpret_cast<void*>(out.world + 0x6b0)));
    return read(threat + 8, out.tension);
}

const Relation* outgoing(const Runtime& runtime) {
    Address stock_slot{};
    if (!read(runtime.pair_address + 0x290, stock_slot) || !stock_slot) return nullptr;
    const Relation* selected = nullptr;
    const auto& pair = runtime.pair;
    for (const auto& row : pair.rows) {
        if (row.vtable_rva != guarantee_relation || row.first != pair.actor || row.second != pair.recipient
            || row.owner != pair.actor) continue;
        if (selected || row.handle != stock_slot) return nullptr;
        selected = &row;
    }
    return selected;
}

struct ActionDate {
    Address first{};
    int raw{};
    unsigned int padding{};
    Address second{};
};

struct Quote {
    Raw cost{}, tension{};
    bool normal_ui{}, can{};
    bool operator==(const Quote&) const = default;
};

using Destroy = void (__fastcall*)(void*, unsigned);
using Allocate = void* (__fastcall*)(std::size_t);
using CanExecute = bool (__fastcall*)(void*, void*);

void* prepare(const Runtime& runtime, Quote& quote) {
    using ActionCtor = void* (__fastcall*)(void*, const void*, const void*, ActionDate*);
    using CommandCtor = void* (__fastcall*)(void*, void*);
    using StockGate = bool (__fastcall*)(void*, void*, void*);
    using Eligible = bool (__fastcall*)(void*);
    using Cost = void* (__fastcall*)(void*, Raw*, void*);
    using Threat = void* (__fastcall*)(Raw*, const void*, const void*);
    const auto allocate = engine<Allocate>(0x25a01dc);
    const auto action = allocate(0x78);
    if (!action) return nullptr;
    const auto address = reinterpret_cast<Address>(action);
    const auto from = reinterpret_cast<void*>(runtime.actor + 8);
    const auto to = reinterpret_cast<void*>(runtime.peer + 8);
    const auto destroy = engine<Destroy>(0x31b760);
    ActionDate date{image + 0x27963d0, runtime.pair.date_raw, 0, image + 0x2796400};
    int token{}, a{}, b{}, raw{};
    unsigned char mode{}, free_action{}, threat_country{};
    if (engine<ActionCtor>(0x1181490)(action, from, to, &date) != action || !typed(address, guarantee_action)
        || !read(address + 8, token) || token != guarantee_token
        || !read(address + 0x14, a) || a != runtime.pair.actor
        || !read(address + 0x1c, b) || b != runtime.pair.recipient
        || !read(address + 0x30, raw) || raw != runtime.pair.date_raw
        || !read(address + 0x11, free_action) || free_action
        || !read(address + 0x72, mode) || mode != 1
        || !read(runtime.actor + 0x145a, threat_country) || threat_country > 1) {
        destroy(action, 1);
        return nullptr;
    }
    // Normal cancellation selector; only the new temporary command object is edited.
    *reinterpret_cast<unsigned char*>(address + 0x72) = 0;
    Raw grant_tension{};
    if (engine<Cost>(0x11af240)(action, &quote.cost, nullptr) != &quote.cost || quote.cost < 0
        || (threat_country && engine<Threat>(0x1186600)(&grant_tension, from, to) != &grant_tension)) {
        destroy(action, 1);
        return nullptr;
    }
    quote.tension = -grant_tension;
    quote.normal_ui = !engine<Eligible>(0x11b8460)(action)
        && engine<StockGate>(0x11bba00)(action, nullptr, nullptr) && engine<Eligible>(0x11c22b0)(action)
        && runtime.actor_pp >= quote.cost;
    const auto command = allocate(0x30);
    if (!command) {
        destroy(action, 1);
        return nullptr;
    }
    Address attached{};
    if (engine<CommandCtor>(0x1180ee0)(command, action) != command
        || !typed(reinterpret_cast<Address>(command), 0x2a073c8)
        || !read(reinterpret_cast<Address>(command) + 0x28, attached) || attached != address) {
        engine<Destroy>(0x1183a40)(command, 1);
        return nullptr;
    }
    quote.can = engine<CanExecute>(0x11c2420)(command, nullptr);
    return command;
}

std::string reject(const char* text) {
    return std::string("{\"ok\":false,\"error\":\"") + text + "\"}";
}

void emit_quote(std::ostream& out, const Quote& quote) {
    out << "{\"cost_raw\":" << quote.cost << ",\"tension_quote_raw\":" << quote.tension
        << ",\"normal_ui_available\":" << (quote.normal_ui ? "true" : "false")
        << ",\"can_execute\":" << (quote.can ? "true" : "false") << '}';
}

void emit_snapshot(std::ostream& out, const Runtime& runtime) {
    const auto& pair = runtime.pair;
    out << "{\"date_raw\":" << pair.date_raw << ",\"paused\":" << (pair.paused ? "true" : "false")
        << ",\"played_index\":" << pair.played << ",\"actor_index\":" << pair.actor
        << ",\"recipient_index\":" << pair.recipient << ",\"bilateral_inventory_complete\":true"
        << ",\"actor_pp_raw\":" << runtime.actor_pp << ",\"recipient_pp_raw\":" << runtime.peer_pp
        << ",\"world_tension_raw\":" << runtime.tension << ",\"relations\":[";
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
        return "{\"ok\":true,\"operation\":\"native_diplomatic_guarantee_revoke_v1\",\"kind\":\"native_diplomatic_guarantee_revoke_status\","
            "\"ready\":true,\"experimental\":false,\"abi_ready\":true,\"normal_command_queue\":true,\"revoke_outgoing_guarantee\":true}";
    }
    std::istringstream in{std::string(wire)};
    std::string verb, actor, peer, handle_text, extra;
    int date{}, start{};
    Address handle{};
    Raw pp{}, world{}, cost{}, tension{};
    if (!(in >> verb >> date >> actor >> peer) || date <= 0 || !tag(actor) || !tag(peer) || actor == peer)
        return reject("expected current country pair and paused date");
    const bool query = verb == "read_guarantee";
    const bool post = verb == "post_revoke";
    if ((!query && !post && verb != "probe_revoke") || (!query && (
            !(in >> handle_text >> start >> pp >> world >> cost >> tension)
            || !parse_handle(handle_text, handle) || start <= 0 || cost < 0)) || (in >> extra))
        return reject("expected exact existing guarantee and frozen cost and tension quote");
    Runtime runtime;
    if (!freeze(actor, peer, runtime) || !runtime.pair.paused || runtime.pair.date_raw != date)
        return reject("paused current pair inventory unavailable");
    if (runtime.pair.played != runtime.pair.actor && (!query || runtime.pair.played != runtime.pair.recipient))
        return reject("current played actor ownership required");
    const auto existing = outgoing(runtime);
    auto destroy = engine<Destroy>(0x1183a40);
    if (query) {
        std::ostringstream out;
        out << "{\"ok\":true,\"kind\":\"native_diplomatic_guarantee_revoke_read\",\"snapshot\":";
        emit_snapshot(out, runtime);
        out << ",\"quote\":";
        Quote quote;
        const auto command = existing && runtime.pair.played == runtime.pair.actor ? prepare(runtime, quote) : nullptr;
        if (command) {
            emit_quote(out, quote);
            destroy(command, 1);
        } else out << "null";
        out << '}';
        return out.str();
    }
    if (!existing || existing->handle != handle || existing->start_date_raw != start
        || runtime.actor_pp != pp || runtime.tension != world)
        return reject("exact outgoing guarantee, paid balance or world tension changed");
    if (std::find(attempted.begin(), attempted.end(), *existing) != attempted.end())
        return reject("Post already attempted; reconcile independently without resend");
    Quote quote;
    const auto command = prepare(runtime, quote);
    if (!command) return reject("stock revoke command could not be constructed");
    if (quote.cost != cost || quote.tension != tension) {
        destroy(command, 1);
        return reject("original stock cost or world tension quote changed");
    }
    bool submitted = false, accepted = false;
    if (post && quote.normal_ui && quote.can) {
        Runtime fresh;
        if (!freeze(actor, peer, fresh) || fresh != runtime) {
            destroy(command, 1);
            return reject("bilateral inventory or stock resources changed before Post");
        }
        using Queue = void* (__fastcall*)(void*);
        using Post = bool (__fastcall*)(void*, void*, unsigned char);
        const auto queue = engine<Queue>(0xb8e400)(reinterpret_cast<void*>(runtime.idler));
        if (!queue) {
            destroy(command, 1);
            return reject("normal player command queue unavailable");
        }
        attempted.push_back(*existing);
        submitted = true;
        accepted = engine<Post>(0x22c4250)(queue, command, 0);
    } else destroy(command, 1);
    std::ostringstream out;
    out << "{\"ok\":true,\"kind\":\"native_diplomatic_guarantee_revoke_attempt\",\"action\":\"revoke_outgoing_guarantee\","
        << "\"command_created\":true,\"post_attempted\":" << (submitted ? "true" : "false")
        << ",\"queue_accepted\":" << (accepted ? "true" : "false") << ",\"effect_verified\":false,\"quote\":";
    emit_quote(out, quote);
    out << ",\"before\":";
    emit_snapshot(out, runtime);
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
    if (!pin(image, 0x1380b34, "e85709e0ff488bd8e90e030000")
        || !pin(image, 0x1380e5d, "c643720048c7471000e1f505")
        || !pin(image, 0x1181490, "48895c24104c894c242048894c2408574883ec60")
        || !pin(image, 0x11b8460, "48895c2408574883ec30488bd9488b0d94562202")
        || !pin(image, 0x11bba00, "48895c24084c89442418555657415441554156415748")
        || !pin(image, 0x11c22b0, "40534881ec90010000488bd94883c1148b018b531c3b")
        || !pin(image, 0x11c3310, "48895c240848896c24104889742418574883ec40")
        || !pin(image, 0x11af240, "48895c24104c89442418555657415441554156415748")
        || !pin(image, 0x1186600, "48895c2410574883ec20488bd948c70100000000")
        || !pin(image, 0x11c2420, "48895c2410488974241848897c242055488bec4883ec")
        || !pin(image, 0x22c4250, "48895c2408555657488dac2470ffffff4881ec90010000")
        || !pin(image, 0x1dd880, "40534883ec30803d841d4b0300488bd9")) return 13;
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
