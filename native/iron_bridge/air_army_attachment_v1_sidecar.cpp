#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <algorithm>
#include <charconv>
#include <cstdint>
#include <cstring>
#include <sstream>
#include <string_view>
#include <unordered_map>
#include <vector>
#include "army_hierarchy_native_reader.hpp"
#include "bridge_api.h"
#include "game_build.hpp"
#include "sidecar_pins.hpp"

namespace {
using Address = std::uintptr_t;
using Handle = std::uint64_t;
constexpr auto operation_name = "native_air_army_attachment_v1";
constexpr auto scope = "played_own_ground_wing_ordinary_army";
constexpr Address attach_vtable = 0x2a97728, detach_vtable = 0x2a977e8;
constexpr Address attach_ctor = 0x19cb480, detach_ctor = 0x19cbc70;
constexpr Address attach_can = 0x19d3920, detach_can = 0x19d3bf0;
constexpr Address attach_destroy = 0xf012e0, detach_destroy = 0x13e0570;
Address registered_image{};

template<class T>
bool read(Address address, T& value) {
    SIZE_T count{};
    return address && ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(address),
        &value, sizeof(value), &count) && count == sizeof(value);
}
bool typed(Address image, Address object, Address vtable) {
    Address found{};
    return read(object, found) && found == image + vtable;
}
bool array(Address field, std::vector<Address>& rows) {
    Address data{};
    int capacity{}, count{};
    if (!read(field, data) || !read(field + 8, capacity) || !read(field + 12, count)
            || count < 0 || count > 200000 || capacity < count || capacity > 1000000 || (count && !data))
        return false;
    rows.resize(static_cast<std::size_t>(count));
    SIZE_T bytes{};
    return !count || (ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(data),
        rows.data(), rows.size() * sizeof(Address), &bytes) && bytes == rows.size() * sizeof(Address));
}
bool is_handle(Handle handle, unsigned kind) {
    return static_cast<unsigned>(handle) == kind && handle >> 32;
}
bool parse_handle(std::string_view text, unsigned kind, Handle& value) {
    if (!text.starts_with("0x")) return false;
    text.remove_prefix(2);
    const auto decoded = std::from_chars(text.data(), text.data() + text.size(), value, 16);
    return decoded.ec == std::errc{} && decoded.ptr == text.data() + text.size() && is_handle(value, kind);
}
std::vector<std::string> tokens(std::string_view payload) {
    std::istringstream stream{std::string(payload)};
    std::vector<std::string> parts;
    for (std::string word; stream >> word;) parts.push_back(word);
    return parts;
}
std::string error(const char* message) {
    return std::string(R"({"ok":false,"error":")") + message + R"("})";
}

struct Wing {
    Address pointer{}, army{};
    Handle handle{}, base{}, destination{}, army_handle{};
    unsigned aircraft{};
};
struct Army {
    Address pointer{};
    Handle handle{}, theatre{};
    std::size_t divisions{};
    std::vector<Handle> wings;
};
struct Snapshot {
    int date{};
    std::vector<Wing> wings;
    std::vector<Army> armies;
};

bool inventory(Address image, std::string_view tag, Snapshot& result) {
    iron::NativeArmyHierarchy hierarchy;
    std::string reason;
    if (!iron::read_native_army_hierarchy(image, tag, hierarchy, reason)
            || !hierarchy.membership.paused || hierarchy.membership.date_raw <= 0) return false;
    result.date = hierarchy.membership.date_raw;

    Address state{}, manager{};
    std::vector<Address> countries, pools, ground_bases;
    if (!read(image + 0x33dd6b0, state) || !read(state + 0x690, manager)
            || !typed(image, manager, 0x29d5218) || !array(manager + 0x30, countries)
            || static_cast<std::size_t>(hierarchy.membership.country) >= countries.size()
            || !array(manager + 0x90, ground_bases)) return false;
    std::unordered_map<Handle, Address> known_ground_bases;
    for (Address pointer : ground_bases) {
        if (!pointer) continue;
        Handle handle{};
        unsigned kind{};
        if (!typed(image, pointer, 0x29d50a0) || !read(pointer + 8, handle) || !read(pointer + 0x7c, kind)
                || kind != 0 || !is_handle(handle, 65) || !known_ground_bases.emplace(handle, pointer).second)
            return false;
    }

    Address strategic = countries[hierarchy.membership.country];
    if (strategic && (!typed(image, strategic, 0x29d50f8) || !array(strategic + 0x58, pools)))
        return false;
    std::unordered_map<Address, std::size_t> wing_index;
    std::unordered_map<Handle, Address> wing_ids;
    for (Address pool : pools) {
        Address owner{};
        Handle base{};
        std::vector<Address> members;
        if (!typed(image, pool, 0x29f77d8) || !read(pool + 0x40, owner) || owner != strategic
                || !read(pool + 0x18, base) || !array(pool + 0x28, members)) return false;
        for (Address pointer : members) {
            Wing wing{};
            wing.pointer = pointer;
            wing.base = known_ground_bases.contains(base) ? base : 0;
            Address actual_pool{};
            if (!typed(image, pointer, 0x29f7748) || !read(pointer + 0x18, wing.handle)
                    || !is_handle(wing.handle, 69) || !read(pointer + 0x38, actual_pool) || actual_pool != pool
                    || !read(pointer + 0x48, wing.destination) || !read(pointer + 0x7c, wing.aircraft)
                    || !read(pointer + 0x9b8, wing.army)
                    || !wing_index.emplace(pointer, result.wings.size()).second
                    || !wing_ids.emplace(wing.handle, pointer).second) return false;
            result.wings.push_back(wing);
        }
    }
    // The game writes both the wing backlink and the ordinary army's wing list.
    // A single read of either side alone would not prove a coherent attachment.
    for (const auto& group : hierarchy.groups) {
        if (group.army_group) continue;
        Army army{group.pointer, group.handle, group.theatre_handle, group.member_handles.size(), {}};
        std::vector<Address> attached;
        if (!array(group.pointer + 0x70, attached)) return false;
        for (Address pointer : attached) {
            const auto found = wing_index.find(pointer);
            if (found == wing_index.end()) return false;
            auto& wing = result.wings[found->second];
            if (wing.army != group.pointer || wing.army_handle) return false;
            wing.army_handle = group.handle;
            army.wings.push_back(wing.handle);
        }
        std::sort(army.wings.begin(), army.wings.end());
        result.armies.push_back(std::move(army));
    }
    if (std::any_of(result.wings.begin(), result.wings.end(), [](const Wing& wing) {
            return bool(wing.army) != bool(wing.army_handle);
        })) return false;
    std::sort(result.wings.begin(), result.wings.end(), [](const Wing& a, const Wing& b) {
        return a.handle < b.handle;
    });
    std::sort(result.armies.begin(), result.armies.end(), [](const Army& a, const Army& b) {
        return a.handle < b.handle;
    });
    return true;
}

void handle_json(std::ostream& out, Handle value) {
    out << R"("0x)" << std::hex << value << std::dec << '"';
}
void wing_json(std::ostream& out, const Wing& wing) {
    out << R"({"wing_handle":)";
    handle_json(out, wing.handle);
    out << R"(,"base_handle":)";
    handle_json(out, wing.base);
    out << R"(,"destination_handle":)";
    handle_json(out, wing.destination);
    out << R"(,"army_handle":)";
    handle_json(out, wing.army_handle);
    out << R"(,"aircraft_count":)" << wing.aircraft << '}';
}
std::string list(std::string_view tag, const Snapshot& snapshot) {
    std::ostringstream out;
    out << R"({"ok":true,"operation":")" << operation_name << R"(","scope":")" << scope
        << R"(","country":")" << tag << R"(","date_raw":)" << snapshot.date
        << R"(,"paused":true,"played":true,"wings":[)";
    bool first = true;
    for (const auto& wing : snapshot.wings) {
        if (!first) out << ',';
        first = false;
        wing_json(out, wing);
    }
    out << R"(],"armies":[)";
    first = true;
    for (const auto& army : snapshot.armies) {
        if (!first) out << ',';
        first = false;
        out << R"({"army_handle":)";
        handle_json(out, army.handle);
        out << R"(,"theatre_handle":)";
        handle_json(out, army.theatre);
        out << R"(,"division_count":)" << army.divisions << R"(,"wing_handles":[)";
        for (std::size_t i = 0; i < army.wings.size(); ++i) {
            if (i) out << ',';
            handle_json(out, army.wings[i]);
        }
        out << "]}";
    }
    out << "]}";
    return out.str();
}

std::string command(Address image, const Wing& wing, const Army& army, bool attach, bool post) {
    using Queue = void* (__fastcall*)(void*);
    using Allocate = void* (__fastcall*)(std::size_t);
    using Destroy = void (__fastcall*)(void*, unsigned);
    using Can = bool (__fastcall*)(void*, void*);
    using Post = bool (__fastcall*)(void*, void*, unsigned char);
    Address idler{};
    unsigned char paused{};
    if (!read(image + 0x33ddb10, idler) || !typed(image, idler, 0x29e58d8)
            || !read(idler + 0x6c1, paused) || paused != 1)
        return error("attachment requires paused native clock");
    auto* queue = reinterpret_cast<Queue>(image + 0xb8e400)(reinterpret_cast<void*>(idler));
    if (!queue) return error("command queue unavailable");
    auto* native = reinterpret_cast<Allocate>(image + 0x25a01dc)(attach ? 0x48 : 0x40);
    if (!native) return error("game allocator returned null");

    auto* selected = reinterpret_cast<void*>(wing.pointer);
    if (attach) {
        struct NativeWingArray { void** data; int capacity; int count; void* allocator; };
        NativeWingArray one{&selected, 1, 1, nullptr};
        using Constructor = void* (__fastcall*)(void*, const NativeWingArray*, void*);
        reinterpret_cast<Constructor>(image + attach_ctor)(native, &one, reinterpret_cast<void*>(army.pointer));
    } else {
        using Constructor = void* (__fastcall*)(void*, void*);
        reinterpret_cast<Constructor>(image + detach_ctor)(native, selected);
    }

    const auto address = reinterpret_cast<Address>(native);
    const auto destroy = reinterpret_cast<Destroy>(image + (attach ? attach_destroy : detach_destroy));
    Address data{};
    int count{};
    Handle selected_handle{}, army_handle{};
    const bool verified = typed(image, address, attach ? attach_vtable : detach_vtable)
        && read(address + 0x28, data) && read(address + 0x34, count) && count == 1
        && read(data, selected_handle) && selected_handle == wing.handle
        && (!attach || (read(address + 0x40, army_handle) && army_handle == army.handle));
    if (!verified) {
        destroy(native, 1);
        return error("ordinary attachment constructor fields differ");
    }
    const bool can = reinterpret_cast<Can>(image + (attach ? attach_can : detach_can))(native, nullptr);
    bool accepted = false;
    if (post && can) accepted = reinterpret_cast<Post>(image + 0x22c4250)(queue, native, 0);
    else destroy(native, 1);

    std::ostringstream out;
    out << R"({"ok":)" << (!post || accepted ? "true" : "false")
        << R"(,"operation":")" << operation_name << R"(","scope":")" << scope
        << R"(","constructed_verified":true,"can_execute":)" << (can ? "true" : "false")
        << R"(,"posted":)" << (post && can ? "true" : "false")
        << R"(,"queue_accepted":)" << (accepted ? "true" : "false")
        << R"(,"effect_status":"unknown","before":)";
    wing_json(out, wing);
    out << R"(,"target_army_handle":)";
    handle_json(out, attach ? army.handle : 0);
    out << '}';
    return out.str();
}

std::string dispatch(Address image, std::string_view payload) {
    const auto args = tokens(payload);
    if (args.size() == 1 && args[0] == "status")
        return R"({"ok":true,"operation":"native_air_army_attachment_v1","ready":true,"abi_ready":true,"normal_command_queue":true,"air_army_attach":true,"air_army_detach":true,"live_validated":true,"experimental":false})";
    const bool listing = args.size() == 2 && args[0] == "list";
    if (!listing && args.size() != 6) return error("expected list or one attach/detach command");
    const bool attach = args[0] == "buildAttach" || args[0] == "postAttach";
    const bool detach = args[0] == "buildDetach" || args[0] == "postDetach";
    if (!listing && !attach && !detach) return error("unsupported attachment verb");

    Snapshot snapshot;
    if (!inventory(image, args[1], snapshot))
        return error("own paused ordinary army and wing relationships could not be reconciled");
    if (listing) return list(args[1], snapshot);
    int date{};
    const auto parsed_date = std::from_chars(args[2].data(), args[2].data() + args[2].size(), date);
    Handle wing_handle{}, base_handle{}, army_handle{};
    if (parsed_date.ec != std::errc{} || parsed_date.ptr != args[2].data() + args[2].size()
            || date != snapshot.date || !parse_handle(args[3], 69, wing_handle)
            || !parse_handle(args[4], 65, base_handle) || !parse_handle(args[5], 53, army_handle))
        return error("frozen date or typed attachment handles differ");
    const auto wing = std::find_if(snapshot.wings.begin(), snapshot.wings.end(), [&](const Wing& row) {
        return row.handle == wing_handle;
    });
    const auto army = std::find_if(snapshot.armies.begin(), snapshot.armies.end(), [&](const Army& row) {
        return row.handle == army_handle;
    });
    if (wing == snapshot.wings.end() || army == snapshot.armies.end())
        return error("wing or ordinary army is not currently owned");
    if (wing->base != base_handle || wing->destination || !wing->aircraft
            || (attach && (wing->army_handle || !army->divisions))
            || (detach && wing->army_handle != army_handle))
        return error("same landed wing and requested ordinary attachment baseline required");
    return command(image, *wing, *army, attach, args[0].starts_with("post"));
}

bool native_pins(Address image) {
    using iron::sidecar::pin;
    const auto command_slots = [image](Address table, Address destroy, Address can, Address execute) {
        return typed(image, image + table, destroy)
            && typed(image, image + table + 9 * sizeof(Address), can)
            && typed(image, image + table + 10 * sizeof(Address), execute);
    };
    return pin(image, 0x1168ae0, "40534883ec50488bd9488d4c2430e8dd6efbfe90488d4c24")
        && pin(image, 0xc07690, "48895c2410574883ec30803d707fa80200488bd90f84dd00")
        && pin(image, 0xb8e400, "488b8930050000488b0148ffa0880000")
        && pin(image, 0x25a01dc, "40534883ec20488bd9eb0f488bcbe89dea040085c0741348")
        && pin(image, 0x22c4250, "48895c2408555657488dac2470ffffff4881ec9001000048")
        && pin(image, attach_ctor, "48895c242048894c240855565741544155415641574883ec")
        && pin(image, detach_ctor, "48894c24085356574883ec30488bfa488bd9c6410800c741")
        && pin(image, attach_can, "48895c240848896c2410488974241857415641574883ec30")
        && pin(image, detach_can, "48895c2408574883ec20488b592848634134488d3cc3483b")
        && pin(image, attach_destroy, "48895c2408574883ec208bfa488bd9488b51284885d27420")
        && pin(image, detach_destroy, "48895c2408574883ec208bfa488bd9488b51284885d27420")
        && command_slots(attach_vtable, attach_destroy, attach_can, 0x19d00e0)
        && command_slots(detach_vtable, detach_destroy, detach_can, 0x19d0590);
}
const char* __cdecl callback(Address image, const char* payload) {
    static thread_local std::string out;
    out = image == registered_image ? dispatch(image, payload) : error("image base mismatch");
    return out.c_str();
}
DWORD WINAPI initialize(void*) {
    const auto bridge = GetModuleHandleW(L"iron_bridge.dll");
    const auto add = bridge ? reinterpret_cast<IronRegisterOperationFn>(
        GetProcAddress(bridge, "IronRegisterOperation")) : nullptr;
    if (!add) return 11;
    wchar_t path[32768]{};
    if (!GetModuleFileNameW(nullptr, path, 32768)
            || iron::game_build::identify(iron::sidecar::hash_file(path)) != &iron::game_build::v1_19_5_0)
        return 12;
    registered_image = reinterpret_cast<Address>(GetModuleHandleW(nullptr));
    if (!native_pins(registered_image)) return 13;
    return add(operation_name, callback);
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
